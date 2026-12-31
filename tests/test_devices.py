"""Letting an agent in from the browser, and ending what is signed in."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

from memkit import auth, config, devices
from memkit.db import connect, transaction
from memkit.http import SESSION_COOKIE
from tests.httpharness import ApiTestCase

DEVICE = "/v1/auth/device"


class DeviceTestCase(ApiTestCase):
    def ask(self, name: str = "studio-mac") -> dict:
        response = self.client.post(DEVICE, json={"name": name})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def collect(self, asked: dict):
        return self.client.post(f"{DEVICE}/token", json={"device_secret": asked["device_secret"]})

    def decide(self, asked: dict, verb: str = "approve", headers=None):
        return self.client.post(
            f"{DEVICE}/{verb}",
            headers=headers or self.browser,
            json={"code": asked["user_code"]},
        )

    def setUp(self) -> None:
        super().setUp()
        self.browser = self.login()

    def whoami(self, token: str) -> int:
        return self.client.get("/v1/auth/me", headers={"X-API-Key": token}).status_code


class DeviceLoginTest(DeviceTestCase):
    def test_an_approved_machine_collects_a_key_of_its_approver_once(self) -> None:
        asked = self.ask()
        self.assertEqual(self.collect(asked).json()["status"], "pending")
        typed = asked["user_code"].replace("-", "").lower()
        shown = self.client.post(
            f"{DEVICE}/lookup", headers=self.browser, json={"code": typed}
        ).json()
        self.assertEqual((shown["name"], shown["user_code"]), ("studio-mac", asked["user_code"]))
        self.assertEqual(self.decide(asked).status_code, 200)

        collected = self.collect(asked).json()
        self.assertEqual((collected["status"], collected["handle"]), ("approved", "alice"))
        self.assertEqual(self.whoami(collected["token"]), 200)
        self.assertEqual(self.collect(asked).status_code, 404)
        self.assertEqual(self.decide(asked).status_code, 404)

    def test_a_refused_machine_gets_nothing_and_cannot_be_approved_after(self) -> None:
        asked = self.ask()
        self.assertEqual(self.decide(asked, "deny").status_code, 200)
        self.assertEqual(self.collect(asked).json(), {"status": "denied"} | EMPTY)
        self.assertEqual(self.decide(asked).status_code, 404)

    def test_an_expired_login_can_be_neither_approved_nor_collected(self) -> None:
        waiting, approved = self.ask(), self.ask()
        self.decide(approved)
        with transaction(self.db):
            self.db.execute("UPDATE device_logins SET expires_at=now() - interval '1 second'")
        self.assertEqual(self.decide(waiting).status_code, 404)
        self.assertEqual(self.collect(approved).status_code, 404)

    def test_an_approver_disabled_before_collection_lets_nobody_in(self) -> None:
        asked = self.ask()
        self.decide(asked)
        with transaction(self.db):
            self.db.execute("UPDATE users SET disabled_at=now() WHERE id=%s", (self.team.alice_id,))
        self.assertEqual(self.collect(asked).status_code, 404)

    def test_the_short_code_is_not_enough_to_collect(self) -> None:
        asked = self.ask()
        self.decide(asked)
        self.assertEqual(self.collect({"device_secret": asked["user_code"]}).status_code, 404)

    def test_a_key_can_neither_approve_a_machine_nor_make_another_key(self) -> None:
        asked = self.ask()
        self.client.cookies.clear()
        for verb in ("lookup", "approve", "deny"):
            self.assertEqual(self.decide(asked, verb, headers=self.auth).status_code, 403, verb)
        made = self.client.post("/v1/api-keys", headers=self.auth, json={"name": "successor"})
        self.assertEqual(made.status_code, 403)
        self.assertEqual(self.client.get("/v1/auth/sessions", headers=self.auth).status_code, 403)

    def test_wrong_codes_and_new_logins_are_both_limited(self) -> None:
        for _ in range(5):
            self.assertEqual(self.decide({"user_code": "BCDF-GHJK"}).status_code, 404)
        self.assertEqual(self.decide({"user_code": "BCDF-GHJK"}).status_code, 429)
        for _ in range(5):
            self.ask()
        self.assertEqual(self.client.post(DEVICE, json={"name": "one more"}).status_code, 429)

    def test_many_collectors_get_one_key_between_them(self) -> None:
        url = config.get_settings().database_url
        with transaction(self.db):
            started = devices.start(self.db, name="raced", address=None)
            devices.answer(self.db, code=started.code, user_id=self.team.alice_id, approve=True)

        def collect(_: int) -> bool:
            conn = connect(url)
            try:
                with conn.transaction():
                    return devices.claim(conn, started.secret).key is not None
            except devices.LoginUnusable:
                return False
            finally:
                conn.close()

        with ThreadPoolExecutor(12) as pool:
            won = list(pool.map(collect, range(12)))
        self.assertEqual(won.count(True), 1)
        self.assertEqual(self.scalar("SELECT count(*) FROM api_keys WHERE name='raced'"), 1)

    def test_a_device_key_lapses_when_unused_and_other_keys_do_not(self) -> None:
        asked = self.ask()
        self.decide(asked)
        token = self.collect(asked).json()["token"]
        age = "UPDATE api_keys SET created_at=now()-%s::interval, last_used_at=now()-%s::interval"
        with transaction(self.db):
            self.db.execute(age, ("400 days", "89 days"))
        self.assertEqual(self.whoami(token), 200)
        with transaction(self.db):
            self.db.execute(age, ("400 days", "91 days"))
        self.assertEqual(self.whoami(token), 401)
        self.assertEqual(self.whoami(self.team.alice_key), 200)


class SignedInTest(DeviceTestCase):
    def test_nobody_sees_or_ends_another_persons_session(self) -> None:
        mine = self.client.get("/v1/auth/sessions").json()["items"]
        self.assertEqual([item["current"] for item in mine], [True])
        self.client.cookies.clear()
        as_bob = self.login("bob")
        listed = self.client.get("/v1/auth/sessions").json()["items"]
        self.assertNotIn(mine[0]["id"], [item["id"] for item in listed])
        ended = self.client.delete(f"/v1/auth/sessions/{mine[0]['id']}", headers=as_bob)
        self.assertEqual(ended.status_code, 404)
        self.client.post("/v1/auth/sign-out-others", headers=as_bob, json={"devices": True})
        self.assertIsNone(
            self.scalar("SELECT revoked_at FROM auth_sessions WHERE id=%s", mine[0]["id"])
        )

    def test_signing_out_the_others_keeps_this_browser_and_permanent_keys(self) -> None:
        asked = self.ask()
        self.decide(asked)
        token = self.collect(asked).json()["token"]
        with transaction(self.db):
            other = auth.start_session(self.db, user_id=self.team.alice_id, ttl_days=1)
        self.client.post("/v1/auth/sign-out-others", headers=self.browser, json={})
        self.assertEqual(self.whoami(token), 200)
        self.assertIsNone(auth.resolve_session(self.db, other, ttl_days=1))
        uncollected = self.ask()
        self.decide(uncollected)
        self.client.post("/v1/auth/sign-out-others", headers=self.browser, json={"devices": True})
        self.assertEqual(self.whoami(token), 401)
        self.assertEqual(self.collect(uncollected).status_code, 404)
        self.assertEqual(self.whoami(self.team.alice_key), 200)
        self.assertEqual(self.client.get("/v1/auth/me").status_code, 200)

    def test_opening_the_dashboard_renews_the_cookie_but_a_key_sets_none(self) -> None:
        renewed = self.client.get("/v1/auth/me").headers["set-cookie"]
        self.assertIn(f"{SESSION_COOKIE}={self.client.cookies[SESSION_COOKIE]}", renewed)
        self.assertIn("HttpOnly", renewed)
        self.assertIn(f"Max-Age={config.get_settings().session_ttl_days * 86_400}", renewed)
        self.assertNotIn("set-cookie", self.client.get("/v1/auth/me", headers=self.auth).headers)


EMPTY = {"token": None, "key_id": None, "handle": None}
