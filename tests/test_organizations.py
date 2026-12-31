"""Creating an organization, and the ways into and out of it.

The races are run for real, with several connections against Postgres. Each of
these rules is a read followed by a write, which passes every sequential test
and fails the first time two people act together.
"""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

import pytest

from memkit import auth, config, entities, organizations, users
from memkit.db import connect, transaction
from memkit.http import SESSION_COOKIE, WORKSPACE_HEADER
from tests.fixtures import PASSWORD, seed_team
from tests.httpharness import ApiTestCase

NEW_PASSWORD = "a long enough password"


class OrganizationTestCase(ApiTestCase):
    """Dave starts alone; Alice owns the test team and Bob is a member of it."""

    def setUp(self) -> None:
        super().setUp()
        with self.db.transaction():
            dave = users.create(
                self.db, handle="dave", display_name="Dave Novak", password=PASSWORD
            )
            key = auth.mint_api_key(self.db, user_id=str(dave["id"]), name="test")
        self.dave_id = str(dave["id"])
        self.as_dave = {"X-API-Key": key.token}

    def invite(self, headers=None, organization: str = "test-team", **body) -> dict:
        response = self.client.post(
            f"/v1/organizations/{organization}/invites", headers=headers or self.auth, json=body
        )
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def accept(self, token: str, headers=None):
        return self.client.post(
            "/v1/invites/accept", headers=headers or self.as_dave, json={"token": token}
        )

    def register(self, token: str, handle: str = "erin"):
        return self.client.post(
            "/v1/invites/register",
            json={
                "token": token,
                "handle": handle,
                "display_name": "Erin Vale",
                "password": NEW_PASSWORD,
            },
        )

    def member(self, method: str, user_id: str, headers=None, **kw):
        return self.client.request(
            method,
            f"/v1/organizations/test-team/members/{user_id}",
            headers=headers or self.auth,
            **kw,
        )

    def roles(self) -> dict[str, str]:
        return {r["handle"]: r["role"] for r in entities.members(self.db, self.team.team_id)}


class CreateTest(OrganizationTestCase):
    def test_anyone_can_create_one_and_owns_it(self) -> None:
        created = self.client.post(
            "/v1/organizations", headers=self.as_dave, json={"name": "Студия"}
        )
        self.assertEqual(created.status_code, 201, created.text)
        body = created.json()
        self.assertEqual(
            (body["slug"], body["kind"], body["role"]),
            ("studiya", "organization", "owner"),
        )
        listed = self.client.get("/v1/auth/me", headers=self.as_dave).json()["workspaces"]
        self.assertEqual([w["slug"] for w in listed], ["dave-novak", "studiya"])
        # Nobody else learns of it, the administrator included.
        others = self.client.get("/v1/auth/me", headers=self.auth).json()["workspaces"]
        self.assertNotIn("studiya", [w["slug"] for w in others])

    def test_a_taken_or_reserved_address_is_refused(self) -> None:
        for slug, status in (("test-team", 409), ("personal", 422), ("Not A Slug", 422)):
            with self.subTest(slug=slug):
                response = self.client.post(
                    "/v1/organizations", headers=self.as_dave, json={"name": "X", "slug": slug}
                )
                self.assertEqual(response.status_code, status, response.text)


class InviteTest(OrganizationTestCase):
    def test_a_signed_in_person_joins_and_reads_what_is_there(self) -> None:
        shared = self.seed_memory(text="We ship on Fridays", scope="test-team")
        path = f"/v1/memories/{shared}"
        self.assertEqual(self.client.get(path, headers=self.as_dave).status_code, 404)
        joined = self.accept(self.invite()["token"])
        self.assertEqual(joined.status_code, 200, joined.text)
        self.assertEqual(joined.json()["slug"], "test-team")
        self.assertEqual(self.client.get(path, headers=self.as_dave).status_code, 200)

    def test_a_new_person_registers_and_is_signed_in(self) -> None:
        response = self.register(self.invite(role="viewer")["token"])
        self.assertEqual(response.status_code, 201, response.text)
        cookie = response.headers["set-cookie"].lower()
        self.assertIn("httponly", cookie)
        user = response.json()["user"]
        self.assertEqual(user["role"], "member")
        self.assertEqual(
            {(w["kind"], w["role"]) for w in user["workspaces"]},
            {("personal", "owner"), ("organization", "viewer")},
        )
        self.assertIn(SESSION_COOKIE, self.client.cookies)
        self.assertEqual(self.client.get("/v1/auth/me").json()["handle"], "erin")

    def test_the_preview_says_who_and_where_and_nothing_more(self) -> None:
        invite = self.invite(label="for Erin")
        shown = self.client.post("/v1/invites/preview", json={"token": invite["token"]})
        self.assertEqual(shown.status_code, 200, shown.text)
        self.assertEqual(set(shown.json()), {"organization", "invited_by", "role", "expires_at"})

    def test_the_secret_is_returned_once_and_stored_as_a_hash(self) -> None:
        invite = self.invite()
        listed = self.client.get("/v1/organizations/test-team/invites", headers=self.auth)
        self.assertEqual([i["id"] for i in listed.json()["items"]], [invite["id"]])
        self.assertNotIn(invite["token"], listed.text)
        stored = str(dict(self.sql("SELECT * FROM organization_invites")[0]))
        self.assertNotIn(invite["token"], stored)

    def test_a_link_works_once(self) -> None:
        token = self.invite()["token"]
        self.assertEqual(self.accept(token).status_code, 200)
        self.assertEqual(self.register(token).status_code, 404)
        self.assertIsNone(users.by_handle(self.db, "erin"))

    def assert_dead(self, invite: dict) -> None:
        for refused in (
            self.client.post("/v1/invites/preview", json={"token": invite["token"]}),
            self.accept(invite["token"]),
            self.register(invite["token"]),
        ):
            self.assertEqual(refused.status_code, 404, refused.text)
        self.assertEqual(organizations.open_invites(self.db, self.team.team_id), [])
        self.assertNotIn("dave", self.roles())

    def test_an_expired_link_is_refused(self) -> None:
        invite = self.invite()
        self.db.execute("UPDATE organization_invites SET expires_at=now() - interval '1 second'")
        self.assert_dead(invite)

    def test_a_revoked_link_is_refused(self) -> None:
        invite = self.invite()
        path = f"/v1/organizations/test-team/invites/{invite['id']}"
        self.assertEqual(self.client.delete(path, headers=self.auth).status_code, 200)
        self.assert_dead(invite)
        self.assertEqual(self.client.delete(path, headers=self.auth).status_code, 404)

    def test_a_link_from_an_owner_who_no_longer_is_one_is_refused(self) -> None:
        invite = self.invite()
        entities.set_member(
            self.db, entity_id=self.team.team_id, user_id=self.team.bob_id, role="owner"
        )
        demoted = self.member("PATCH", self.team.alice_id, json={"role": "member"})
        self.assertEqual(demoted.status_code, 200, demoted.text)
        self.assert_dead(invite)

    def test_a_link_from_a_disabled_account_is_refused(self) -> None:
        invite = self.invite()
        self.db.execute("UPDATE users SET disabled_at=now() WHERE handle='alice'")
        self.assert_dead(invite)

    def test_a_removed_owner_cannot_let_themselves_back_in(self) -> None:
        kept = self.invite()["token"]
        entities.set_member(
            self.db, entity_id=self.team.team_id, user_id=self.team.bob_id, role="owner"
        )
        removed = self.member("DELETE", self.team.alice_id, headers=self.as_bob)
        self.assertEqual(removed.status_code, 200, removed.text)
        self.assertEqual(self.accept(kept, headers=self.auth).status_code, 404)

    def test_an_owner_opening_a_link_keeps_their_role_and_the_link(self) -> None:
        token = self.invite(role="viewer")["token"]
        self.assertEqual(self.accept(token, headers=self.auth).status_code, 409)
        self.assertEqual(self.roles()["alice"], "owner")
        self.assertEqual(self.accept(token).status_code, 200)
        self.assertEqual(self.roles()["dave"], "viewer")

    def test_a_taken_handle_leaves_the_link_usable_and_nobody_half_made(self) -> None:
        token = self.invite()["token"]
        refused = self.register(token, handle="BOB")
        self.assertEqual(refused.status_code, 409, refused.text)
        self.assertNotIn("set-cookie", refused.headers)
        self.assertEqual(self.register(token).status_code, 201)

    def test_guessing_is_slowed_down(self) -> None:
        limit = auth.RateLimiter().limit
        for _ in range(limit):
            guess = self.client.post("/v1/invites/preview", json={"token": "guess"})
            self.assertEqual(guess.status_code, 404)
        good = self.invite()["token"]
        blocked = self.client.post("/v1/invites/preview", json={"token": good})
        self.assertEqual(blocked.status_code, 429, blocked.text)

    def test_only_owners_invite_and_no_link_makes_an_owner(self) -> None:
        for method, path in (
            ("GET", "/v1/organizations/test-team/invites"),
            ("POST", "/v1/organizations/test-team/invites"),
            ("DELETE", f"/v1/organizations/test-team/invites/{uuid.uuid4()}"),
        ):
            with self.subTest(method=method):
                response = self.client.request(
                    method, path, headers=self.as_bob, json={} if method == "POST" else None
                )
                self.assertEqual(response.status_code, 403, response.text)
        owner = self.client.post(
            "/v1/organizations/test-team/invites", headers=self.auth, json={"role": "owner"}
        )
        self.assertEqual(owner.status_code, 422)

    def test_an_invitation_goes_with_the_person_it_names(self) -> None:
        self.accept(self.invite(label="for Dave Novak")["token"])
        self.db.execute("DELETE FROM users WHERE id=%s", (self.dave_id,))
        self.assertEqual(self.scalar("SELECT count(*) FROM organization_invites"), 0)


class MemberTest(OrganizationTestCase):
    def test_members_are_listed_without_email(self) -> None:
        self.db.execute("UPDATE users SET email='alice@example.com' WHERE handle='alice'")
        listed = self.client.get("/v1/organizations/test-team/members", headers=self.as_bob)
        self.assertEqual({m["handle"] for m in listed.json()["items"]}, {"alice", "bob"})
        self.assertNotIn("example.com", listed.text)

    def test_an_owner_changes_and_removes_and_a_member_does_neither(self) -> None:
        role = {"role": "viewer"}
        refused = self.member("PATCH", self.team.alice_id, headers=self.as_bob, json=role)
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(
            self.member("DELETE", self.team.alice_id, headers=self.as_bob).status_code, 403
        )
        self.assertEqual(self.member("PATCH", self.team.bob_id, json=role).status_code, 200)
        self.assertEqual(self.roles()["bob"], "viewer")
        self.assertEqual(self.member("DELETE", self.team.bob_id).status_code, 200)
        self.assertEqual(self.roles(), {"alice": "owner"})

    def test_nobody_is_added_without_accepting(self) -> None:
        response = self.member("PATCH", self.dave_id, json={"role": "member"})
        self.assertEqual(response.status_code, 404, response.text)
        self.assertNotIn("dave", self.roles())

    def test_a_member_may_leave_and_the_last_owner_may_not(self) -> None:
        self.assertEqual(
            self.member("DELETE", self.team.bob_id, headers=self.as_bob).status_code, 200
        )
        for method, kw in (("DELETE", {}), ("PATCH", {"json": {"role": "member"}})):
            response = self.member(method, self.team.alice_id, **kw)
            self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.roles(), {"alice": "owner"})

    def test_an_owner_who_cannot_sign_in_does_not_count(self) -> None:
        entities.set_member(
            self.db, entity_id=self.team.team_id, user_id=self.team.bob_id, role="owner"
        )
        self.db.execute("UPDATE users SET disabled_at=now() WHERE handle='bob'")
        self.assertEqual(self.member("DELETE", self.team.alice_id).status_code, 409)

    def test_another_selected_workspace_hides_the_organization(self) -> None:
        response = self.client.get(
            "/v1/organizations/test-team/members",
            headers={**self.auth, WORKSPACE_HEADER: "personal"},
        )
        self.assertEqual(response.status_code, 404)


def _together(actions: list[Callable]) -> list[object]:
    """Run each action on its own connection, all released at the same instant."""
    barrier = threading.Barrier(len(actions))

    def run(action: Callable) -> object:
        conn = connect(config.get_settings().database_url)
        try:
            barrier.wait(timeout=10)
            try:
                with transaction(conn):
                    return action(conn)
            except (ValueError, LookupError) as exc:
                return exc
        finally:
            conn.close()

    with ThreadPoolExecutor(len(actions)) as pool:
        return list(pool.map(run, actions))


@pytest.fixture
def crowd(clean_database):
    conn = clean_database
    team = seed_team(conn)
    with transaction(conn):
        people = [
            str(
                users.create(
                    conn, handle=f"person{i}", display_name=f"Person {i}", password=PASSWORD
                )["id"]
            )
            for i in range(8)
        ]
    return conn, team, people


def test_one_link_lets_in_one_of_many_who_use_it_together(crowd) -> None:
    conn, team, people = crowd
    before = len(entities.members(conn, team.team_id))
    invite = organizations.create_invite(
        conn, organization_id=team.team_id, created_by=team.alice_id
    )
    results = _together(
        [
            lambda c, who=who: organizations.accept_invite(c, token=invite.token, user_id=who)
            for who in people
        ]
    )
    assert sum(isinstance(r, str) for r in results) == 1, results
    assert sum(isinstance(r, organizations.InviteUnusable) for r in results) == 7
    assert len(entities.members(conn, team.team_id)) == before + 1


def test_owners_leaving_together_always_leave_one_behind(crowd) -> None:
    conn, _team, people = crowd
    with transaction(conn):
        org = entities.create_organization(conn, name="Crowded", owner_user_id=people[0])
        for who in people[1:]:
            entities.set_member(conn, entity_id=str(org["id"]), user_id=who, role="owner")
    organization_id = str(org["id"])

    def leave(who: str) -> Callable:
        return lambda c: organizations.remove(c, organization_id=organization_id, user_id=who)

    def demote(who: str) -> Callable:
        return lambda c: organizations.set_role(
            c, organization_id=organization_id, user_id=who, role="member"
        )

    results = _together([(leave if i % 2 else demote)(who) for i, who in enumerate(people)])
    assert sum(isinstance(r, organizations.LastOwner) for r in results) == 1, results
    owners = [m for m in entities.members(conn, organization_id) if m["role"] == "owner"]
    assert len(owners) == 1
