# Organizations, workspace switching and agent login

Status: approved 31 December 2026. Step 1 (schema and authorization) is in progress.

## Goal

One person signs in once and moves between their personal memory and every
organization they belong to. Members of an organization share all of it. Nothing
crosses from one workspace into another. Agents are approved once and keep working.

## Workspaces

A workspace is a root entity: a `user` entity (personal) or a `team` entity (an
organization). Every entity carries `workspace_id`; a root points at itself, and a
project, product, company, person or custom entity points at its root.

- Personal: readable and writable by its owner only. Every account has one.
- Organization: any user may create one and becomes its owner. Members read and write
  everything in it, including other members' memories and conversations. Owners also
  invite, remove and delete.
- New accounts join nothing automatically.
- The server administrator keeps health, backup, reindex and account management. The
  role no longer reads other people's transcripts, model runs or memories, and no
  longer mints keys for them.

The existing scope model stays. `scope_id` remains the authorization boundary and
`subject_id` remains attribution. A workspace determines which scopes a member holds.

## Schema v4

- Drop the one-team index.
- `entities.workspace_id`, not null, referencing `entities`.
- Slugs are unique within a workspace; root slugs are unique across the instance,
  because they appear in dashboard URLs.
- Aliases are unique within a workspace.
- A memory's subject must belong to the memory's workspace or be a member of it. A
  personal memory may also be about anything or anyone in an organization its owner
  belongs to. The database enforces this, not only the application.

### Migrating an existing instance

The current team becomes the first organization, with its current members.
Administrators become its owners. Projects move into it.

Projects marked `members` today are visible only to their listed members. Applying the
new rule to them would publish them, so the migration leaves them restricted. New
projects are visible to the whole organization by default. `members` remains available
for a restricted project. An organization owner manages a restricted project's members
without being able to read it unless they add themselves, which its members can see.

Full transcripts of conversations already held in shared scopes stay with their author,
because nobody but an administrator could open them when they were written.

## Rules that close today's leaks

| Today | After |
| --- | --- |
| A fact about someone else goes to the one team | It goes to the conversation's own workspace, or stays in the restricted project it was said in; a personal conversation never publishes |
| The extractor sees every user on the instance | It sees the conversation's workspace: its projects and its members |
| `GET /v1/users` lists everyone, with email | It lists people who share an organization with the caller; email is for administrators and the person themselves |
| Every request re-adds the user to the team | Membership changes only by creating, accepting an invite, or removal |
| Any writer may widen a project's visibility | Only a project owner or organization owner may |
| One monthly model budget | An optional cap per workspace under the instance ceiling, off until set |
| A repository name matches an alias in any project the user can see | It is matched only in the selected workspace, or the personal one |

## Selecting a workspace

The API accepts a workspace slug. Without one, reads cover everything the caller can
reach, as today, and a write goes to the personal workspace. A project slug that exists
in several of the caller's workspaces is refused as ambiguous until one is named.

The dashboard puts the workspace in the URL (`/w/acme/memories`), with a switcher at the
top of the sidebar. The command palette searches memories, people and projects in the
selected workspace, with a toggle for all workspaces.

## Login

People sign in with handle and password. The session slides 30 days on each use.

Agents use device approval:

1. `memos login` requests a code and opens the dashboard.
2. The signed-in person compares and confirms the code.
3. The CLI exchanges its private device secret for a token and stores it with mode 0600.

The code is single use and expires after 10 minutes. Attempts to enter codes are rate
limited. The token reaches everything its person can reach, which was chosen over
per-workspace tokens for convenience. To contain a leak, each device has its own token,
visible with its last use, revocable, and expired after 90 days without use. Membership
is read on every request, so leaving an organization ends access at once.

A repository names its workspace in `.memkit.toml`. Otherwise capture goes to Personal.

## Invites

Accounts are invite-only. An owner creates a single-use link that expires after 7 days
and sends it themselves; the project has no mail server. A signed-in person accepts it
directly. A new person sets a handle and password first.

## Order of work

1. Schema and authorization, with cross-organization isolation tests on every route.
2. Organization, invite and member endpoints; the switcher.
3. Device login and the devices page.
4. Fast find.

## Not included

Single sign-on, two-factor authentication, public sign-up, email delivery, and
database row-level security (decisions/0062 still applies).
