# 0090 — An organization is joined by a single-use link its owner sends

    Status:        accepted
    Date:          2026-12-31
    Supersedes:    —
    Superseded by: —
    Evidence:      tests/test_organizations.py (including two people spending one link at the same moment)
    Code:          src/memkit/organizations.py, src/memkit/routers/organizations.py, src/memkit/db.py (DDL_V5)
    Contract:      ../03-api.md#groups

## Decision

Anyone with an account may create an organization and owns it. An owner lets somebody in by creating a link and sending it themselves. The link lets one person in, once, within 7 days. Somebody without an account chooses a handle and password on the same page.

- The secret follows the `#` in the address. Browsers do not send that part, so it stays out of access logs, proxies and referrers. It reaches the service only in a request body, and only its SHA-256 is stored.
- A link works only while the owner who made it is still an enabled owner. Removing somebody also withdraws the ways in that they left behind.
- A link grants `member` or `viewer`, never `owner`. An owner promotes somebody after seeing who arrived.
- Opening a link while already a member changes nothing and leaves it unspent.
- An unusable link is `404` with one message, whether it was spent, revoked, expired or never existed.
- The last enabled owner cannot leave or be demoted. Every change to membership takes the organization's row lock first, so two owners leaving at once cannot both succeed.

## Alternatives and why not

**Adding people by handle.** Simpler, and it tells the owner which handles exist on the instance. It would also put somebody into an organization without their agreement, where their agents could start filing memories.

**Invitations by email.** The project has no mail server. An address would also have to be verified, or whoever typed it could be impersonated.

**A reusable join link.** One forwarded message would let any number of strangers read everything the organization has saved.

## Consequences

Two routes accept a request without a credential: `POST /v1/invites/preview` and `POST /v1/invites/register`. Both need the link's secret and are rate limited by address. There is still no public sign-up.

A leaked link is usable by whoever opens it first. The owner sees who joined, and can revoke an open link or remove the person.

An organization cannot be deleted yet, so its only owner cannot leave it.
