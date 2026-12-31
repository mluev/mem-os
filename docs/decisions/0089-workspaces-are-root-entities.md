# 0089 — A workspace is a root entity, and nothing crosses between workspaces

    Status:        accepted
    Date:          2026-12-31
    Supersedes:    —
    Superseded by: —
    Evidence:      tests/test_workspace_isolation.py (every served route, asked by people outside the organization)
    Code:          src/memkit/db.py (DDL_V4), src/memkit/principal.py, src/memkit/entities.py (_REACHABLE)
    Contract:      ../01-architecture.md#ownership-and-trust

## Decision

One instance holds several organizations and one personal workspace for each user. A workspace is an entity that is its own root: a `user` entity (personal) or a `team` entity (an organization). Every other entity carries the `workspace_id` of its root. `scope_id` is still the authorization boundary and `subject_id` is still attribution ([0061](0061-scope-is-authorization-subject-is-attribution.md)); the workspace decides which scopes a person holds.

- A personal workspace answers to its owner alone, whatever memberships exist in it.
- An organization's members read and write everything in it. A project may be restricted to the people listed on it, and an explicit `viewer` listing stays read-only.
- Leaving an organization ends access to everything in it, including projects the person was listed on.
- The administrator runs the instance. The role reads nobody's memories, transcripts, model calls or job results, and creates no key for anybody else.

A request may select one workspace with `X-Memkit-Workspace`. That narrows what it can reach and becomes the place unaddressed writes go. Without it a read covers every workspace the caller is in and a write is personal.

## Alternatives and why not

**A `workspaces` table beside `entities`.** The more usual shape, and it would give every organization two identities: a row that people join and an entity that memories live in. Each query would need both to agree. The roots already existed as entities, had members, and were scopes.

**One database or instance for each organization.** The strongest isolation, and it breaks the case this is for: one person, signed in once, with one agent token, working in several organizations and searching across them.

**Row-level security.** Still declined for the reasons in [0062](0062-application-scope-predicates-not-rls.md). One rule was worth putting in the database all the same: a trigger refuses a memory about something outside its workspace, because that mistake would be invisible afterwards.

## Consequences

This narrows [0063](0063-a-fact-about-a-teammate-is-a-team-fact.md). A fact about a colleague is shared with the organization the conversation was held in. In a personal conversation it stays personal, and the model is not shown any organization it could file into.

A repository name is matched only in the selected workspace, or in the personal one when none is selected. Project aliases are chosen by whoever is in an organization, so matching all of them would let a colleague's alias publish somebody's private repository.

Something in a workspace the caller is not in does not exist for them, so naming it is `404`. A restricted project inside a shared organization is `403`, as is a colleague's personal scope: the caller already knows those exist.
