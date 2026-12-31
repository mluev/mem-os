"""Two organizations on one instance, and nothing crossing between them.

The cast: Alice and Bob share the test team, and Alice administers the
instance. Carol owns a second organization, Rival, whose every row carries a
marker word. Dave belongs to nothing.

The sweeps walk the routes the app really serves rather than a list written
here, and refuse to run with one unaccounted for. A new endpoint therefore has
to say how it behaves towards an outsider before the suite passes again.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from types import SimpleNamespace
from typing import ClassVar
from unittest.mock import patch

import psycopg
from psycopg.types.json import Jsonb

from memkit import auth, config, entities, jobs, organizations, principal, privacy, store, users
from memkit.http import WORKSPACE_HEADER
from tests.fixtures import PASSWORD, make_judge_run, make_session
from tests.httpharness import ApiTestCase, guarded_operations

MARK = "zebrafish"


class TwoOrganizations(ApiTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.team = replace(self.team, conn=self.db)
        self.headers = {"alice": self.auth, "bob": self.as_bob}
        self.user_ids = {"alice": self.team.alice_id, "bob": self.team.bob_id}
        for handle, name in (("carol", "Carol Reyes"), ("dave", "Dave Novak")):
            with self.db.transaction():
                user = users.create(self.db, handle=handle, display_name=name, password=PASSWORD)
                key = auth.mint_api_key(self.db, user_id=str(user["id"]), name="test")
            self.user_ids[handle] = str(user["id"])
            self.headers[handle] = {"X-API-Key": key.token}
        self.rival = self._seed_rival()

    def _seed_rival(self) -> SimpleNamespace:
        """An organization in which every readable thing says the marker word."""
        carol = self.user_ids["carol"]
        with self.db.transaction():
            org = entities.create_organization(
                self.db, name=f"Rival {MARK}", slug="rival", owner_user_id=carol
            )
            org_id = str(org["id"])
            project = entities.create(
                self.db,
                kind="project",
                name=f"Launch {MARK}",
                slug="launch",
                description=f"the {MARK} launch",
                workspace_id=org_id,
                created_by=carol,
                aliases=[f"{MARK}-repo"],
            )
            project_id = str(project["id"])
            session_id = f"{MARK}-session"
            message_id, _, _ = store.add_message(
                self.db,
                session_id=session_id,
                user_id=carol,
                scope_id=project_id,
                agent_id="chat",
                role="user",
                content=f"We launch {MARK} in March, tell nobody",
                context={"source_workspace": f"{MARK}-repo"},
            )
            memory_id = store.add_memory(
                self.db,
                scope_id=project_id,
                author_id=carol,
                text=f"The {MARK} launch is in March",
                kind="decision",
                source_role="user",
                tags=[MARK],
            )
            self.db.execute(
                "INSERT INTO memory_sources (memory_id,message_id) VALUES (%s,%s)",
                (memory_id, message_id),
            )
            job_id = jobs.create(
                self.db,
                kind="extraction",
                user_id=carol,
                input_data={"session_id": session_id, "note": MARK},
            )
            self.db.execute(
                "UPDATE jobs SET status='failed',error=%s,result=%s WHERE id=%s",
                (f"could not store {MARK}", Jsonb({"quote": MARK}), job_id),
            )
            run_id = make_judge_run(self.db, user_id=carol)
            self.db.execute(
                "UPDATE judge_runs SET workspace_id=%s,input=%s,output=%s,error=%s WHERE id=%s",
                (org_id, Jsonb({"t": MARK}), Jsonb({"t": MARK}), f"bad {MARK}", run_id),
            )
            auth.start_session(self.db, user_id=carol, ttl_days=1)
            browser_id = str(
                self.db.execute(
                    "SELECT id FROM auth_sessions WHERE user_id=%s", (carol,)
                ).fetchone()["id"]
            )
            item_id = str(uuid.uuid4())
            self.db.execute(
                """INSERT INTO needs_attention (id,user_id,scope_id,kind,ref_memory_id,payload)
                   VALUES (%s,%s,%s,'unresolved_mention',%s,%s)""",
                (
                    item_id,
                    carol,
                    project_id,
                    memory_id,
                    Jsonb({"name": f"Mister {MARK}", "workspace_id": org_id}),
                ),
            )
            self.db.execute(
                """INSERT INTO policies (id,scope_id,kind,name,version,config)
                   VALUES (%s,%s,'retention',%s,1,'{}'::jsonb)""",
                (f"{MARK}-policy", project_id, f"{MARK} policy"),
            )
            invite = organizations.create_invite(
                self.db, organization_id=org_id, created_by=carol, label=f"for {MARK}"
            )
            key_id = str(
                self.db.execute("SELECT id FROM api_keys WHERE user_id=%s", (carol,)).fetchone()[
                    "id"
                ]
            )
        return SimpleNamespace(
            org=org_id,
            project=project_id,
            session=session_id,
            memory=memory_id,
            job=job_id,
            run=run_id,
            item=item_id,
            key=key_id,
            invite=str(invite.row["id"]),
            browser=browser_id,
        )

    def join(self, who: str, role: str = "member") -> None:
        entities.set_member(
            self.db, entity_id=self.rival.org, user_id=self.user_ids[who], role=role
        )

    def call(self, who: str, method: str, path: str, *, workspace: str | None = None, **kw):
        headers = dict(self.headers[who])
        if workspace:
            headers[WORKSPACE_HEADER] = workspace
        return self.client.request(method, path, headers=headers, **kw)


class RouteSweepTest(TwoOrganizations):
    """Every guarded route, asked for Rival's things by people outside it."""

    def fill(self, path: str) -> str:
        values = {
            "{memory_id}": self.rival.memory,
            "{session_id}": self.rival.session,
            "{job_id}": self.rival.job,
            "{run_id}": str(self.rival.run),
            "{retrieval_id}": str(uuid.uuid4()),
            "{item_id}": self.rival.item,
            "{key_id}": self.rival.key,
            "{user_id}": self.user_ids["carol"],
            "{slug}": self.rival.project,
            "{alias}": f"{MARK}-repo",
            "{organization}": self.rival.org,
            "{invite_id}": self.rival.invite,
            "{browser_id}": self.rival.browser,
        }
        for name, value in values.items():
            path = path.replace(name, value)
        self.assertNotIn("{", path, "a new path parameter needs one of Rival's values here")
        return path

    def test_no_read_shows_an_outsider_anything_of_the_organization(self) -> None:
        reads = [path for method, path in guarded_operations() if method == "GET"]
        seen_inside = set()
        for path in reads:
            url = self.fill(path)
            if MARK in self.call("carol", "GET", url).text:
                seen_inside.add(path)
            for who in ("alice", "bob", "dave"):
                with self.subTest(path=path, who=who):
                    response = self.call(who, "GET", url)
                    self.assertLess(response.status_code, 500, response.text)
                    self.assertNotIn(MARK, response.text)
        # Without this the sweep would also pass against an empty database.
        self.assertGreaterEqual(len(seen_inside), 15, sorted(seen_inside))

    # What each mutation is sent. None marks a route that names nothing of
    # Rival's: it acts on the caller, or on the instance as its administrator.
    BODIES: ClassVar[dict[str, dict | None]] = {
        "POST /v1/evidence/events": {
            "session_id": "{session}",
            "role": "user",
            "content": "a sentence long enough to be stored",
        },
        "POST /v1/evidence/events:batch": {
            "events": [
                {
                    "session_id": "new",
                    "role": "user",
                    "content": "a sentence long enough to be stored",
                    "scope": "{project}",
                }
            ]
        },
        "POST /v1/sessions/{session_id}/close": {},
        "POST /v1/auth/password": None,
        "POST /v1/auth/device/lookup": {"code": "BCDF-GHJK"},
        "POST /v1/auth/device/approve": {"code": "BCDF-GHJK"},
        "POST /v1/auth/device/deny": {"code": "BCDF-GHJK"},
        "DELETE /v1/auth/sessions/{browser_id}": {},
        "POST /v1/auth/sign-out-others": {"devices": True},
        "POST /v1/api-keys": {"name": "stolen", "user_id": "{carol}"},
        "DELETE /v1/api-keys/{key_id}": {},
        "POST /v1/users": None,
        "PATCH /v1/users/{user_id}": None,
        "POST /v1/users/{user_id}/erase": None,
        "POST /v1/organizations": None,
        "PATCH /v1/organizations/{organization}/members/{user_id}": {"role": "viewer"},
        "DELETE /v1/organizations/{organization}/members/{user_id}": {},
        "POST /v1/organizations/{organization}/invites": {"role": "member"},
        "DELETE /v1/organizations/{organization}/invites/{invite_id}": {},
        "POST /v1/invites/accept": {"token": "guessed"},
        "POST /v1/entities": None,
        "PATCH /v1/entities/{slug}": {"name": "Taken over"},
        "POST /v1/entities/{slug}/archive": {},
        "POST /v1/entities/{slug}/aliases": {"alias": "mine now"},
        "DELETE /v1/entities/{slug}/aliases/{alias}": {},
        "PUT /v1/entities/{slug}/members/{user_id}": {"role": "viewer"},
        "DELETE /v1/entities/{slug}/members/{user_id}": {},
        "POST /v1/entities/resolve": {"name": f"{MARK}-repo"},
        "POST /v1/memories": {
            "text": "planted",
            "kind": "fact",
            "source_role": "manual",
            "scope": "{project}",
        },
        "PATCH /v1/memories/{memory_id}": {"expected_revision": 1, "text": "rewritten"},
        "DELETE /v1/memories/{memory_id}": {},
        "POST /v1/memories/{memory_id}/restore": {},
        "POST /v1/memories/{memory_id}/review": {"decision": "decline"},
        "POST /v1/memories/search": {"query": MARK, "scopes": ["{project}"]},
        "POST /v1/memories/forget": {"ids": ["{memory}"], "dry_run": False},
        "POST /v1/retrieval-feedback": {"memory_id": "{memory}", "query": "x", "useful": True},
        "POST /v1/retrieval-runs/{retrieval_id}/feedback": {
            "memory_id": "{memory}",
            "useful": True,
        },
        "POST /v1/attention/{item_id}/resolve": {"action": "dismiss"},
        "POST /v1/profiles/render": {"workspace": f"{MARK}-repo"},
        "POST /v1/policies": {
            "kind": "retention",
            "name": "planted",
            "version": 1,
            "config": {},
            "scope": "{project}",
        },
        "POST /v1/export": None,
        "POST /v1/dream": {"scope": "{project}"},
        "POST /v1/admin/reindex": None,
        "POST /v1/admin/consolidate": None,
        "POST /v1/admin/reextract": None,
        "POST /v1/jobs/{job_id}/cancel": {},
    }
    # The administrator runs accounts and jobs for everyone, and these say so.
    ADMINISTRATIVE: ClassVar[set[str]] = {
        "DELETE /v1/api-keys/{key_id}",
        "POST /v1/jobs/{job_id}/cancel",
    }
    # Answered with nothing found rather than an error.
    EMPTY: ClassVar[set[str]] = {
        "POST /v1/entities/resolve",
        "POST /v1/memories/forget",
        "POST /v1/profiles/render",
    }

    def snapshot(self) -> list:
        tables = (
            "SELECT id,name,archived_at,visibility FROM entities WHERE workspace_id=%s ORDER BY id",
            """SELECT m.id,m.text,m.status,m.revision,m.review_status FROM memories m
                 JOIN entities e ON e.id=m.scope_id WHERE e.workspace_id=%s ORDER BY m.id""",
            """SELECT s.id,s.ended_at,(SELECT count(*) FROM messages g WHERE g.session_id=s.id)
                 FROM sessions s JOIN entities e ON e.id=s.scope_id
                WHERE e.workspace_id=%s ORDER BY s.id""",
            "SELECT alias FROM entity_aliases WHERE workspace_id=%s ORDER BY alias",
            """SELECT b.entity_id,b.user_id,b.role FROM memberships b
                 JOIN entities e ON e.id=b.entity_id WHERE e.workspace_id=%s ORDER BY 1,2""",
            """SELECT p.id FROM policies p JOIN entities e ON e.id=p.scope_id
                WHERE e.workspace_id=%s ORDER BY 1""",
            "SELECT id,revoked_at,accepted_at FROM organization_invites WHERE organization_id=%s",
            "SELECT status FROM needs_attention WHERE payload->>'workspace_id'=%s",
            """SELECT s.id,s.revoked_at FROM auth_sessions s JOIN entities e
                 ON e.created_by=s.user_id WHERE e.id=%s""",
        )
        return [
            [tuple(map(str, dict(row).values())) for row in self.sql(query, self.rival.org)]
            for query in tables
        ]

    def test_no_write_reaches_into_the_organization(self) -> None:
        served = {f"{method} {path}" for method, path in guarded_operations() if method != "GET"}
        self.assertEqual(served, set(self.BODIES), "say what an outsider gets from this route")
        names = {
            "{session}": self.rival.session,
            "{project}": self.rival.project,
            "{memory}": self.rival.memory,
            "{carol}": self.user_ids["carol"],
        }
        before = self.snapshot()
        for route, body in self.BODIES.items():
            if body is None:
                continue
            method, path = route.split(" ", 1)
            encoded = json.dumps(body)
            for name, value in names.items():
                encoded = encoded.replace(name, value)
            for who in ("dave", "bob", "alice"):
                if who == "alice" and route in self.ADMINISTRATIVE:
                    continue
                with self.subTest(route=route, who=who):
                    response = self.call(
                        who, method, self.fill(path), json=json.loads(encoded) or None
                    )
                    self.assertNotIn(MARK, response.text)
                    if route in self.EMPTY:
                        self.assertLess(response.status_code, 300, response.text)
                    else:
                        self.assertIn(response.status_code, (403, 404, 409), response.text)
                    self.assertEqual(self.snapshot(), before)

    def test_naming_the_organization_in_any_way_finds_nothing(self) -> None:
        """404 and not 403: the second would confirm that Rival exists."""
        for reference in (self.rival.org, "rival", self.rival.project, "launch", "rival/launch"):
            for who in ("alice", "dave"):
                with self.subTest(reference=reference, who=who):
                    for query in ({"scope": reference}, {"subject": reference}):
                        response = self.call(who, "GET", "/v1/memories", params=query)
                        self.assertEqual(response.status_code, 404, response.text)
        for reference in (self.rival.org, "rival"):
            response = self.call("alice", "GET", "/v1/memories", workspace=reference)
            self.assertEqual(response.status_code, 404, response.text)

    def test_an_administrator_sees_that_work_ran_and_not_what_it_said(self) -> None:
        listed = self.call("alice", "GET", "/v1/jobs").json()["items"]
        job = next(row for row in listed if row["id"] == self.rival.job)
        self.assertEqual((job["status"], job["error"], job["result"]), ("failed", None, None))
        run = self.call("alice", "GET", f"/v1/admin/judge-runs/{self.rival.run}")
        self.assertEqual(run.status_code, 404)

    def test_strangers_are_not_listed_and_colleagues_show_no_email(self) -> None:
        self.db.execute("UPDATE users SET email='alice@example.com' WHERE handle='alice'")
        people = {
            row["handle"]: row for row in self.call("bob", "GET", "/v1/users").json()["items"]
        }
        self.assertEqual(set(people), {"alice", "bob"})
        self.assertIsNone(people["alice"]["email"])
        alone = self.call("dave", "GET", "/v1/users").json()["items"]
        self.assertEqual([row["handle"] for row in alone], ["dave"])


class SelectedWorkspaceTest(TwoOrganizations):
    """Bob is in both organizations, so one request has to mean one of them."""

    def setUp(self) -> None:
        super().setUp()
        self.join("bob")

    def texts(self, workspace: str | None) -> set[str]:
        page = self.call("bob", "GET", "/v1/memories", workspace=workspace).json()
        return {item["text"] for item in page["items"]}

    def save(self, text: str, *, workspace: str | None = None, **body):
        return self.call(
            "bob",
            "POST",
            "/v1/memories",
            workspace=workspace,
            json={"text": text, "kind": "fact", "source_role": "manual", **body},
        )

    def scope_of(self, response) -> str:
        self.assertEqual(response.status_code, 201, response.text)
        return str(self.scalar("SELECT scope_id FROM memories WHERE id=%s", response.json()["id"]))

    def test_selecting_one_narrows_reads_and_places_writes(self) -> None:
        self.assertEqual(self.scope_of(self.save("Mine")), self.team.scope_of("bob"))
        self.assertEqual(self.scope_of(self.save("Ours", workspace="test-team")), self.team.team_id)
        self.assertEqual(self.scope_of(self.save("Theirs", workspace="rival")), self.rival.org)
        launch = f"The {MARK} launch is in March"
        self.assertEqual(self.texts("personal"), {"Mine"})
        self.assertEqual(self.texts("test-team"), {"Ours"})
        self.assertEqual(self.texts("rival"), {"Theirs", launch})
        self.assertEqual(self.texts(None), {"Mine", "Ours", "Theirs", launch})

    def test_a_selected_workspace_cannot_reach_another(self) -> None:
        response = self.save("x", workspace="test-team", scope=self.rival.project)
        self.assertEqual(response.status_code, 404, response.text)
        got = self.call("bob", "GET", f"/v1/memories/{self.rival.memory}", workspace="test-team")
        self.assertEqual(got.status_code, 404)

    def test_a_name_used_in_both_is_refused_until_qualified(self) -> None:
        with self.db.transaction():
            entities.create(
                self.db,
                kind="project",
                name="Launch",
                slug="launch",
                workspace_id=self.team.team_id,
                created_by=self.team.alice_id,
            )
        refused = self.save("x", scope="launch")
        self.assertEqual(refused.status_code, 409, refused.text)
        self.assertIn("rival/launch", refused.text)
        self.assertEqual(self.scope_of(self.save("one", scope="rival/launch")), self.rival.project)
        self.assertEqual(
            self.scope_of(self.save("two", scope="launch", workspace="rival")), self.rival.project
        )

    def test_the_word_team_needs_one_to_mean(self) -> None:
        self.assertEqual(self.save("x", scope="team").status_code, 409)
        self.assertEqual(
            self.scope_of(self.save("y", scope="team", workspace="rival")), self.rival.org
        )

    def test_a_memory_cannot_be_about_somebody_outside_its_organization(self) -> None:
        alice = self.team.scope_of("alice")
        refused = self.save("Alice is away", scope="rival", subject=alice)
        self.assertEqual(refused.status_code, 422, refused.text)
        allowed = self.save("Alice is away", scope="test-team", subject=alice)
        self.assertEqual(allowed.status_code, 201, allowed.text)
        with self.assertRaises(psycopg.errors.CheckViolation), self.db.transaction():
            self.db.execute(
                "UPDATE memories SET subject_id=%s WHERE id=%s", (alice, self.rival.memory)
            )

    def test_a_nickname_stays_in_the_organization_that_gave_it(self) -> None:
        alice = self.team.scope_of("alice")
        given = self.call(
            "bob",
            "POST",
            f"/v1/entities/{alice}/aliases",
            workspace="test-team",
            json={"alias": "Big A"},
        )
        self.assertEqual(given.status_code, 201, given.text)
        entities.set_member(
            self.db, entity_id=self.rival.org, user_id=self.team.alice_id, role="member"
        )
        for workspace, expected in (("test-team", True), ("rival", False)):
            view = self.call("bob", "GET", f"/v1/entities/{alice}", workspace=workspace)
            self.assertEqual("Big A" in view.json()["aliases"], expected, workspace)
        shown = self.call("carol", "GET", "/v1/entities").text
        self.assertNotIn("Big A", shown)


class InsideAnOrganizationTest(TwoOrganizations):
    """Shared by default; restricted and personal things stay so."""

    def test_a_member_reads_what_colleagues_put_in(self) -> None:
        self.join("dave")
        self.assertEqual(
            self.call("dave", "GET", f"/v1/memories/{self.rival.memory}").status_code, 200
        )
        messages = self.call("dave", "GET", f"/v1/admin/sessions/{self.rival.session}/messages")
        self.assertIn(MARK, messages.text)

    def test_a_colleagues_personal_workspace_stays_closed(self) -> None:
        own = self.team.scope_of("alice")
        with self.db.transaction():
            store.add_memory(
                self.db,
                scope_id=own,
                author_id=self.team.alice_id,
                text=f"private {MARK}",
                kind="fact",
            )
        # Not even a membership row on it opens it.
        entities.set_member(self.db, entity_id=own, user_id=self.team.bob_id, role="owner")
        response = self.call("bob", "GET", "/v1/memories", params={"scope": own})
        self.assertEqual(response.status_code, 403, response.text)
        self.assertNotIn(MARK, self.call("bob", "GET", "/v1/memories").text)
        self.assertNotIn(MARK, self.call("bob", "GET", f"/v1/entities/{own}/profile").text)

    def test_a_conversation_from_before_sharing_stays_with_its_author(self) -> None:
        self.join("dave")
        self.db.execute("UPDATE sessions SET author_only=true WHERE id=%s", (self.rival.session,))
        path = f"/v1/admin/sessions/{self.rival.session}/messages"
        self.assertEqual(self.call("dave", "GET", path).status_code, 404)
        self.assertEqual(self.call("carol", "GET", path).status_code, 200)

    def test_leaving_ends_access_to_everything_inside_at_once(self) -> None:
        self.join("dave")
        entities.set_member(
            self.db, entity_id=self.rival.project, user_id=self.user_ids["dave"], role="owner"
        )
        with self.db.transaction():
            entities.leave_organization(
                self.db, organization_id=self.rival.org, user_id=self.user_ids["dave"]
            )
        for path in (f"/v1/memories/{self.rival.memory}", f"/v1/entities/{self.rival.project}"):
            self.assertEqual(self.call("dave", "GET", path).status_code, 404)
        # Being let back in does not restore the listing nobody re-granted.
        self.db.execute(
            "UPDATE entities SET visibility='members' WHERE id=%s", (self.rival.project,)
        )
        self.join("dave")
        response = self.call("dave", "GET", f"/v1/entities/{self.rival.project}")
        self.assertEqual(response.status_code, 403)

    def test_a_viewer_reads_and_cannot_write(self) -> None:
        self.join("dave", role="viewer")
        self.assertEqual(
            self.call("dave", "GET", f"/v1/memories/{self.rival.memory}").status_code, 200
        )
        memory = f"/v1/memories/{self.rival.memory}"
        for method, path, body in (
            ("DELETE", memory, None),
            ("PATCH", memory, {"expected_revision": 1, "text": "rewritten"}),
            ("POST", f"{memory}/restore", None),
            ("POST", f"{memory}/review", {"decision": "confirm"}),
        ):
            with self.subTest(method=method, path=path):
                response = self.call("dave", method, path, json=body)
                self.assertEqual(response.status_code, 403, response.text)


class WorkspaceLifecycleTest(TwoOrganizations):
    def test_one_workspace_cannot_spend_anothers_share(self) -> None:
        settings = config.get_settings().model_copy(
            update={"workspace_monthly_cost_limit_usd": 0.5}
        )
        period = store.utcnow().strftime("%Y-%m")

        def reserve(scope_id: str, amount: float) -> None:
            jobs.reserve_budget(
                self.db, period=period, amount_usd=amount, limit_usd=10.0, scope_id=scope_id
            )

        with patch.object(config, "_settings", settings):
            # Any scope inside counts against the organization it is in.
            reserve(self.rival.project, 0.3)
            with self.assertRaises(jobs.BudgetExceeded):
                reserve(self.rival.org, 0.3)
            reserve(self.team.team_id, 0.4)

    def test_the_only_owner_is_not_erased_from_under_colleagues(self) -> None:
        with self.db.transaction():
            org = entities.create_organization(
                self.db, name="Duo", owner_user_id=self.user_ids["dave"]
            )
        entities.set_member(self.db, entity_id=str(org["id"]), user_id=self.user_ids["bob"])
        with self.assertRaisesRegex(ValueError, "only owner of .duo."):
            self.erase("dave")
        self.assertIsNotNone(users.by_handle(self.db, "dave"))

    def test_an_empty_organization_goes_with_its_only_member(self) -> None:
        with self.db.transaction():
            org = entities.create_organization(
                self.db, name="Solo", owner_user_id=self.user_ids["dave"]
            )
        self.erase("dave")
        self.assertIsNone(entities.by_id(self.db, str(org["id"])))

    def test_replaying_an_erasure_ignores_ownership_in_an_older_backup(self) -> None:
        """A dump may predate the promotion that let the owner be erased.

        Refusing there would leave a person who was erased back in the store,
        so the replay goes ahead and the organization is left for the doctor to
        report as having no owner.
        """
        own = str(entities.own_entity(self.db, self.team.alice_id)["id"])
        receipt = {"user_id": self.team.alice_id, "private_scope_id": own}
        with patch.object(privacy, "erasure_manifest", lambda _path: [receipt]):
            result = privacy.replay_erasure_manifest(self.db, config.get_settings().backup_dir)
        self.assertEqual(result["reapplied"], 1)
        self.assertIsNone(users.by_handle(self.db, "alice"))
        self.assertIsNotNone(entities.by_id(self.db, self.team.team_id))

    def erase(self, who: str) -> None:
        user_id = self.user_ids[who]
        privacy.erase_user(
            self.db,
            self.qdrant,
            user_id=user_id,
            private_scope_id=str(entities.own_entity(self.db, user_id)["id"]),
        )

    def test_a_conversation_stays_in_the_workspace_it_began_in(self) -> None:
        self.join("bob")
        make_session(self.db, self.team, session_id="bobs", who="bob", scope=self.team.team_id)
        response = self.call(
            "bob",
            "POST",
            "/v1/evidence/events",
            workspace="rival",
            json={"session_id": "bobs", "role": "user", "content": "a sentence long enough"},
        )
        self.assertEqual(response.status_code, 409, response.text)
        self.assertEqual(self.scalar("SELECT count(*) FROM messages WHERE session_id='bobs'"), 0)
        closed = self.call("bob", "POST", "/v1/sessions/bobs/close", workspace="rival")
        self.assertEqual(closed.status_code, 409, closed.text)

    def test_a_principal_never_holds_a_scope_outside_its_workspaces(self) -> None:
        """The invariant every query relies on, checked for everyone at once."""
        self.join("bob")
        for user_id in self.user_ids.values():
            for workspace in (None, "personal"):
                caller = principal.load(self.db, user_id, workspace=workspace)
                roots = {
                    str(row["workspace_id"])
                    for row in self.sql(
                        "SELECT workspace_id FROM entities WHERE id = ANY(%s::uuid[])",
                        caller.scopes(),
                    )
                }
                self.assertLessEqual(roots, set(caller.active_workspace_ids))
                self.assertLessEqual(caller.writable_scope_ids, caller.allowed_scope_ids)
