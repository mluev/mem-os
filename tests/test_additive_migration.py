"""Upgrade a populated v1 schema without inventing or losing provenance."""

import hashlib
import uuid

import pytest

from memkit import db, entities, store
from tests.fixtures import downgrade_to_v2, downgrade_to_v3, seed_team


def test_v1_data_and_migration_checksum_survive_upgrade(database_url, clean_database):
    conn = clean_database
    team = seed_team(conn)
    scope = team.scope_of("alice")
    downgrade_to_v2(conn)
    conn.execute("DROP TABLE memory_revision_evidence")
    conn.execute("ALTER TABLE jobs DROP COLUMN available_at")
    conn.execute("DELETE FROM schema_migrations WHERE version=2")
    # This insert models a stored v1 row, before the new write helpers exist.
    memory_id = "00000000-0000-4000-8000-000000000001"
    conn.execute(
        """INSERT INTO memories(id,scope_id,author_id,kind,text,importance,confidence,
             status,valid_from,extraction_version,source_role,content_hash)
           VALUES (%s,%s,%s,'fact','Preserve the original claim',0.6,0.9,
             'active',now(),'manual','manual',%s)""",
        (
            memory_id,
            scope,
            team.alice_id,
            store.content_hash("Preserve the original claim"),
        ),
    )
    original = dict(conn.execute("SELECT * FROM memories WHERE id=%s", (memory_id,)).fetchone())
    before = conn.execute("SELECT checksum FROM schema_migrations WHERE version=1").fetchone()[
        "checksum"
    ]
    db.init_db(database_url)
    upgraded = dict(conn.execute("SELECT * FROM memories WHERE id=%s", (memory_id,)).fetchone())
    assert {key: upgraded[key] for key in original} == original
    # v3 backfills: a row with no evidence was said when it was written, once.
    assert upgraded["document_date"] == original["created_at"]
    assert upgraded["source_count"] == 1
    assert upgraded["event_dates"] == []
    assert before == hashlib.sha256(db.DDL_V1.encode()).hexdigest()
    assert conn.execute("SELECT count(*) AS n FROM memory_revision_evidence").fetchone()["n"] == 0
    db.init_db(database_url)  # Repeated startup is idempotent.
    assert [
        r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")
    ] == [1, 2, 3, 4, 5, 6]


def test_v2_evidence_backfills_document_date_and_mentions(database_url, clean_database):
    conn = clean_database
    team = seed_team(conn)
    scope = team.scope_of("alice")
    downgrade_to_v2(conn)
    conn.execute(
        """INSERT INTO sessions(id,user_id,scope_id,agent_id,started_at)
           VALUES ('s1',%s,%s,'test','2025-01-02T00:00:00Z'),
                  ('s2',%s,%s,'test','2025-03-04T00:00:00Z')""",
        (team.alice_id, scope, team.alice_id, scope),
    )
    ids = [
        conn.execute(
            """INSERT INTO messages(session_id,user_id,role,content,created_at)
               VALUES (%s,%s,'user','I prefer tea',%s) RETURNING id""",
            (session, team.alice_id, when),
        ).fetchone()["id"]
        for session, when in (("s1", "2025-01-02T10:00:00Z"), ("s2", "2025-03-04T10:00:00Z"))
    ]
    memory_id = "00000000-0000-4000-8000-000000000002"
    conn.execute(
        """INSERT INTO memories(id,scope_id,author_id,kind,text,importance,confidence,
             status,valid_from,extraction_version,source_role,content_hash)
           VALUES (%s,%s,%s,'preference','Prefers tea',0.6,0.9,
             'active',now(),'v10','user',%s)""",
        (memory_id, scope, team.alice_id, store.content_hash("Prefers tea")),
    )
    for message_id in ids:
        conn.execute(
            """INSERT INTO memory_evidence(memory_id,message_id,start_char,end_char,excerpt_sha256)
               VALUES (%s,%s,2,12,'x')""",
            (memory_id, message_id),
        )
    db.init_db(database_url)
    row = conn.execute(
        "SELECT document_date,source_count FROM memories WHERE id=%s", (memory_id,)
    ).fetchone()
    assert db.iso(row["document_date"]) == "2025-01-02T10:00:00Z"
    assert row["source_count"] == 2


def _v3_entity(conn, team, *, name, visibility, created_by):
    entity_id = str(uuid.uuid4())
    conn.execute(
        """INSERT INTO entities(id,kind,name,slug,visibility,created_by)
           VALUES (%s,'project',%s,%s,%s,%s)""",
        (entity_id, name, name.lower(), visibility, created_by),
    )
    conn.execute(
        "INSERT INTO entity_aliases(entity_id,alias_norm,alias) VALUES (%s,%s,%s)",
        (entity_id, name.lower(), name),
    )
    conn.execute(
        "INSERT INTO memberships(entity_id,user_id,role) VALUES (%s,%s,'owner')",
        (entity_id, created_by),
    )
    return entity_id


def test_v3_team_becomes_an_organization_without_showing_anyone_more(database_url, clean_database):
    conn = clean_database
    team = seed_team(conn)
    alice_scope, bob_scope = team.scope_of("alice"), team.scope_of("bob")
    downgrade_to_v3(conn)
    # v3 had no owners: every user was joined to the team as a member.
    conn.execute("UPDATE memberships SET role='member' WHERE entity_id=%s", (team.team_id,))
    secret = _v3_entity(conn, team, name="Secret", visibility="members", created_by=team.alice_id)
    shared = _v3_entity(conn, team, name="Shared", visibility="team", created_by=team.alice_id)
    for session, scope in (("private", alice_scope), ("shared", team.team_id)):
        conn.execute(
            """INSERT INTO sessions(id,user_id,scope_id,agent_id,started_at)
               VALUES (%s,%s,%s,'chat',now())""",
            (session, team.alice_id, scope),
        )

    db.init_db(database_url)

    roots = {
        str(row["id"]): str(row["workspace_id"])
        for row in conn.execute("SELECT id,workspace_id FROM entities")
    }
    assert roots[alice_scope] == alice_scope
    assert roots[bob_scope] == bob_scope
    assert {roots[secret], roots[shared], roots[team.project_id]} == {team.team_id}
    roles = {row["handle"]: row["role"] for row in entities.members(conn, team.team_id)}
    assert roles == {"alice": "owner", "bob": "member"}

    bob_reads = {str(row["id"]) for row in entities.visible_to(conn, team.bob_id)}
    assert secret not in bob_reads
    assert alice_scope not in bob_reads
    assert {shared, team.team_id, team.project_id, bob_scope} <= bob_reads

    # Said when only its author could open it, so it stays that way.
    author_only = {
        row["id"]: row["author_only"] for row in conn.execute("SELECT id,author_only FROM sessions")
    }
    assert author_only == {"private": False, "shared": True}
    for name in ("secret", "shared"):
        found = entities.resolve_alias(conn, name, user_id=team.alice_id, workspace_id=team.team_id)
        assert found is not None


def test_the_database_refuses_a_subject_from_another_organization(clean_database):
    """The last line of defence: application code is not trusted to remember."""
    conn = clean_database
    team = seed_team(conn)
    other = entities.create_organization(conn, name="Elsewhere", owner_user_id=team.bob_id)
    foreign = entities.create(
        conn,
        kind="project",
        name="Foreign",
        workspace_id=str(other["id"]),
        created_by=team.bob_id,
    )
    insert = """INSERT INTO memories(id,scope_id,subject_id,author_id,kind,text,importance,
                  confidence,status,valid_from,extraction_version,source_role,content_hash)
                VALUES (%s,%s,%s,%s,'fact','x',0.6,0.9,'active',now(),'manual','manual','h')"""
    with pytest.raises(Exception, match="outside the workspace"), conn.transaction():
        conn.execute(insert, (str(uuid.uuid4()), team.team_id, foreign["id"], team.bob_id))
    # Bob belongs to both, so his own memory may be about either.
    conn.execute(insert, (str(uuid.uuid4()), team.scope_of("bob"), foreign["id"], team.bob_id))
    with pytest.raises(Exception, match="outside the workspace"), conn.transaction():
        conn.execute(
            insert, (str(uuid.uuid4()), team.scope_of("alice"), foreign["id"], team.alice_id)
        )


def test_a_project_cannot_be_nested_under_another_project(clean_database):
    conn = clean_database
    team = seed_team(conn)
    with pytest.raises(Exception, match="not a user or an organization"), conn.transaction():
        entities.create(conn, kind="project", name="Nested", workspace_id=team.project_id)
