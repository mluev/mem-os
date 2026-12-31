import { expect, test, type Page, type Route } from "@playwright/test";
import type { components } from "../src/api/schema";
import { me, memory, reviewStats, scope } from "./fixtures";

type Schema = components["schemas"];
type Person = Schema["PrincipalView"];

const personal = { id: scope.id, slug: "alice", name: "Alice", kind: "personal", role: "owner" } satisfies Schema["WorkspaceView"];
const acme = { id: "acme-id", slug: "acme", name: "Acme Studio", kind: "organization", role: "owner" } satisfies Schema["WorkspaceView"];
const alice = { ...me, role: "member", workspaces: [personal, acme] } satisfies Person;
const TOKEN = "mki_e2e-invitation-value";
const later = "2027-01-07T00:00:00Z";
const invitation = { organization: "Acme Studio", invited_by: "Alice", role: "member", expires_at: later } satisfies Schema["InvitePreviewOut"];

async function serve(page: Page, handler: (route: Route, path: string, workspace: string | undefined) => Promise<boolean>) {
  await page.route("**/v1/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    if (await handler(route, path, route.request().headers()["x-memkit-workspace"])) return;
    if (path === "/v1/auth/me") return route.fulfill({ json: alice });
    if (path === "/v1/admin/stats/review") return route.fulfill({ json: reviewStats });
    if (path === "/v1/entities") return route.fulfill({ json: { items: [] } });
    if (path === "/v1/memories") return route.fulfill({ json: { items: [], total: 0, limit: 50, offset: 0 } });
    if (path === "/v1/memories/facets") return route.fulfill({ json: { kinds: [], tags: [] } satisfies Schema["MemoryFacetsOut"] });
    await route.fulfill({ status: 500, json: { detail: `Unmocked endpoint: ${path}` } });
  });
}

const listing = (text: string) => ({ items: [{ ...memory, text }], total: 1, limit: 50, offset: 0 });

async function openSwitcher(page: Page, current: string) {
  await page.getByRole("button", { name: `Workspace: ${current}` }).click();
}

test("keeps each workspace's memories on its own screens", async ({ page }) => {
  const asked: (string | undefined)[] = [];
  let releaseSlowAnswer = () => {};
  const slow = new Promise<void>((resolve) => { releaseSlowAnswer = resolve; });
  await serve(page, async (route, path, workspace) => {
    if (path !== "/v1/memories") return false;
    asked.push(workspace);
    // The personal answer arrives after the switch, when it must go nowhere.
    if (workspace === personal.id) await slow;
    await route.fulfill({ json: listing(workspace === acme.id ? "Acme ships on Fridays" : "Only Alice knows this") }).catch(() => undefined);
    return true;
  });
  await page.goto("/ui/w/personal/memories");
  await expect.poll(() => asked).toContain(personal.id);
  await openSwitcher(page, "Personal");
  await page.getByRole("menuitem", { name: "Acme Studio" }).click();
  await expect(page).toHaveURL(/\/ui\/w\/acme\/memories$/);
  await expect(page.getByText("Acme ships on Fridays", { exact: true })).toBeVisible();
  releaseSlowAnswer();
  await openSwitcher(page, "Acme Studio");
  await expect(page.getByText("Only Alice knows this")).not.toBeAttached();
  await page.getByRole("menuitem", { name: "Personal" }).click();
  await expect(page.getByText("Only Alice knows this", { exact: true })).toBeVisible();
  await expect(page.getByText("Acme ships on Fridays")).not.toBeAttached();
  expect(new Set(asked)).toEqual(new Set([personal.id, acme.id]));
});

test("opens old links and the bare address in the last workspace used", async ({ page }) => {
  await serve(page, async () => false);
  await page.goto("/ui/memories?tag=billing");
  await expect(page).toHaveURL(/\/ui\/w\/personal\/memories\?tag=billing$/);
  await expect(page.getByRole("button", { name: "Workspace: Personal" })).toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  await page.getByPlaceholder("Find a memory, person, project or screen…").fill("acme");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/\/ui\/w\/acme\/memories/);
  await page.goto("/ui/team");
  await expect(page).toHaveURL(/\/ui\/w\/acme\/members$/);
  await page.goto("/ui/");
  await expect(page).toHaveURL(/\/ui\/w\/acme\/?$/);
  await expect(page.getByRole("button", { name: "Workspace: Acme Studio" })).toBeVisible();
});

test("says the same about a workspace that is not yours and one that does not exist", async ({ page }) => {
  await serve(page, async () => false);
  await page.goto("/ui/w/globex/memories");
  await expect(page.getByText("This workspace is not available")).toBeVisible();
  await page.getByRole("link", { name: "Acme Studio" }).click();
  await expect(page.getByRole("button", { name: "Workspace: Acme Studio" })).toBeVisible();
});

test("leaves a workspace you were removed from while it was open", async ({ page }) => {
  let removed = false;
  await serve(page, async (route, path, workspace) => {
    if (!removed) return false;
    if (path === "/v1/auth/me" && !workspace) {
      await route.fulfill({ json: { ...alice, workspaces: [personal] } satisfies Person });
    } else if (workspace === acme.id) {
      await route.fulfill({ status: 404, json: { detail: "unknown workspace" } });
    } else return false;
    return true;
  });
  await page.goto("/ui/w/acme/memories");
  await expect(page.getByRole("button", { name: "Workspace: Acme Studio" })).toBeVisible();
  removed = true;
  await page.getByRole("link", { name: "Entities" }).click();
  await expect(page.getByText("This workspace is not available")).toBeVisible();
});

test("a new person joins by link without the secret reaching an address", async ({ page }) => {
  let signedIn = false;
  let registration: unknown;
  let sessionChecks = 0;
  const addresses: string[] = [];
  const joined = { ...me, handle: "bob", display_name: "Bob", role: "member", workspaces: [{ ...personal, slug: "bob", name: "Bob" }, { ...acme, role: "member" }] } satisfies Person;
  page.on("request", (request) => addresses.push(request.url()));
  await serve(page, async (route, path) => {
    if (path === "/v1/auth/me") {
      sessionChecks += 1;
      await route.fulfill(signedIn ? { json: joined } : { status: 401, json: { detail: "authentication required" } });
    } else if (path === "/v1/invites/preview") {
      expect(route.request().postDataJSON()).toEqual({ token: TOKEN });
      await route.fulfill({ json: invitation });
    } else if (path === "/v1/invites/register") {
      registration = route.request().postDataJSON();
      signedIn = true;
      await route.fulfill({ status: 201, json: { user: joined, csrf_required_header: "X-Requested-With" } satisfies Schema["SessionOut"] });
    } else return false;
    return true;
  });
  await page.goto(`/ui/invite#${TOKEN}`);
  await expect(page.getByRole("heading", { name: "Join Acme Studio" })).toBeVisible();
  await page.getByLabel("Your name").fill("Bob");
  await page.getByLabel(/^Handle/).fill("bob");
  await page.getByLabel(/^Password/).fill("too short");
  const submit = page.getByRole("button", { name: "Create account and join Acme Studio" });
  await expect(submit).toBeDisabled();
  await page.getByLabel(/^Password/).fill("a long enough password");
  await submit.click();
  await expect(page.getByRole("button", { name: "Workspace: Acme Studio" })).toBeVisible();
  await expect(page).toHaveURL(/\/ui\/w\/acme\/?$/);
  expect(registration).toEqual({ token: TOKEN, handle: "bob", display_name: "Bob", password: "a long enough password" });
  expect(addresses.filter((address) => new URL(address).pathname.startsWith("/v1") && address.includes(TOKEN))).toEqual([]);
  expect(sessionChecks).toBeLessThan(6);
});

test("somebody with an account joins by signing in", async ({ page }) => {
  let current: Person | null = null;
  const alone = { ...me, role: "member" } satisfies Person;
  await serve(page, async (route, path) => {
    if (path === "/v1/auth/me") await route.fulfill(current ? { json: current } : { status: 401, json: { detail: "authentication required" } });
    else if (path === "/v1/invites/preview") await route.fulfill({ json: invitation });
    else if (path === "/v1/auth/login") {
      current = alone;
      await route.fulfill({ json: { user: alone, csrf_required_header: "X-Requested-With" } satisfies Schema["SessionOut"] });
    } else if (path === "/v1/invites/accept") {
      current = alice;
      await route.fulfill({ json: { ...acme, role: "member" } satisfies Schema["WorkspaceView"] });
    } else return false;
    return true;
  });
  await page.goto(`/ui/invite#${TOKEN}`);
  await page.getByRole("tab", { name: "I have an account" }).click();
  await page.getByLabel("Handle", { exact: true }).fill("alice");
  await page.getByLabel("Password", { exact: true }).fill("test-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByText("Signed in as")).toContainText("alice");
  await page.getByRole("button", { name: "Join Acme Studio" }).click();
  await expect(page.getByRole("button", { name: "Workspace: Acme Studio" })).toBeVisible();
});

test("a used or expired link says so", async ({ page }) => {
  await serve(page, async (route, path) => {
    if (path !== "/v1/invites/preview") return false;
    await route.fulfill({ status: 404, json: { detail: "this invitation cannot be used" } });
    return true;
  });
  await page.goto(`/ui/invite#${TOKEN}`);
  await expect(page.getByRole("heading", { name: "This link does not work" })).toBeVisible();
});

const owner = { user_id: me.id, handle: "alice", display_name: "Alice", role: "owner", joined_at: memory.created_at, disabled: false } satisfies Schema["OrganizationMemberView"];
const bob = { user_id: "bob-id", handle: "bob", display_name: "Bob", role: "member", joined_at: memory.created_at, disabled: false } satisfies Schema["OrganizationMemberView"];

test("an owner invites, changes a role and removes somebody", async ({ page }) => {
  const calls: unknown[] = [];
  await serve(page, async (route, path) => {
    const method = route.request().method();
    const base = `/v1/organizations/${acme.id}`;
    if (method !== "GET" && path.startsWith(base)) calls.push([method, path.slice(base.length), route.request().postDataJSON()]);
    if (path === `${base}/members`) await route.fulfill({ json: { items: [owner, bob] } satisfies Schema["OrganizationMembersOut"] });
    else if (path === `${base}/invites` && method === "POST") await route.fulfill({ status: 201, json: { id: "invite-1", role: "viewer", label: "Carol", invited_by: "Alice", created_at: memory.created_at, expires_at: later, token: TOKEN } satisfies Schema["InviteCreatedOut"] });
    else if (path === `${base}/invites`) await route.fulfill({ json: { items: [] } satisfies Schema["InvitesOut"] });
    else if (path === `${base}/members/bob-id` && method === "DELETE") await route.fulfill({ status: 204 });
    else if (path === `${base}/members/bob-id`) await route.fulfill({ json: { ...bob, role: "viewer" } });
    else return false;
    return true;
  });
  await page.goto("/ui/w/acme/members");
  await page.getByRole("button", { name: "Invite", exact: true }).click();
  await page.getByLabel("Who is it for?").fill("Carol");
  await page.getByRole("combobox", { name: "What they can do" }).click();
  await page.getByRole("option", { name: "Read only (Viewer)" }).click();
  await page.getByRole("button", { name: "Create link" }).click();
  await expect(page.getByText(`/ui/invite#${TOKEN}`)).toBeVisible();
  await page.getByRole("button", { name: "Done" }).click();
  await expect(page.getByText(TOKEN)).not.toBeAttached();

  await page.getByRole("combobox", { name: "Role of Bob" }).click();
  await page.getByRole("option", { name: "Viewer" }).click();
  await expect(page.getByText("Bob is now viewer")).toBeVisible();

  await page.getByRole("row", { name: /Bob/ }).getByRole("button", { name: "Remove" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Remove" }).click();
  await expect(page.getByText("Bob was removed")).toBeVisible();
  expect(calls).toEqual([
    ["POST", "/invites", { role: "viewer", label: "Carol" }],
    ["PATCH", "/members/bob-id", { role: "viewer" }],
    ["DELETE", "/members/bob-id", null],
  ]);
});

test("a viewer sees who is there and can only leave", async ({ page }) => {
  let left = false;
  const viewer = { ...alice, workspaces: [personal, { ...acme, role: "viewer" }] } satisfies Person;
  await serve(page, async (route, path) => {
    if (path === "/v1/auth/me") await route.fulfill({ json: left ? { ...viewer, workspaces: [personal] } : viewer });
    else if (path.endsWith("/members")) await route.fulfill({ json: { items: [{ ...owner, role: "viewer" }, { ...bob, role: "owner" }] } satisfies Schema["OrganizationMembersOut"] });
    else if (path.endsWith(`/members/${me.id}`)) {
      left = true;
      await route.fulfill({ status: 204 });
    } else return false;
    return true;
  });
  await page.goto("/ui/w/acme/members");
  await expect(page.getByText("bob", { exact: true })).toBeVisible();
  await expect(page.getByRole("navigation").locator('[aria-current="page"], .active')).toHaveText(["Members"]);
  await expect(page.getByRole("button", { name: "Invite", exact: true })).not.toBeAttached();
  await expect(page.getByRole("button", { name: "Remove" })).not.toBeAttached();
  await page.getByRole("button", { name: "Leave" }).click();
  await page.getByRole("alertdialog").getByRole("button", { name: "Leave" }).click();
  await expect(page.getByText("This workspace is not available")).toBeVisible();
});

test("stays signed in on screen when signing out failed", async ({ page }) => {
  await serve(page, async (route, path) => {
    if (path !== "/v1/auth/logout") return false;
    await route.fulfill({ status: 503, json: { detail: "unavailable" } });
    return true;
  });
  await page.goto("/ui/w/personal/memories");
  await page.getByRole("button", { name: "Sign out", exact: true }).click();
  await expect(page.getByText("You are still signed in on this browser.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Workspace: Personal" })).toBeVisible();
});

test("a new memory goes to the workspace on screen", async ({ page }) => {
  let saved: Record<string, unknown> | undefined;
  const shared = { ...scope, id: acme.id, workspace_id: acme.id, slug: acme.slug, name: acme.name, kind: "team" } satisfies Schema["ScopeView"];
  await serve(page, async (route, path, workspace) => {
    if (path === "/v1/auth/me" && workspace === acme.id) await route.fulfill({ json: { ...alice, workspace_id: acme.id, scopes: [shared] } satisfies Person });
    else if (path === "/v1/admin/stats/memories") await route.fulfill({ json: { series: [], totals: {} } });
    else if (path === "/v1/memories" && route.request().method() === "POST") {
      saved = route.request().postDataJSON();
      await route.fulfill({ status: 201, json: { id: "m2", status: "active", revision: 1 } });
    } else return false;
    return true;
  });
  await page.goto("/ui/w/acme/memories");
  await page.getByRole("button", { name: /Add memory/ }).first().click();
  await page.getByRole("dialog").getByLabel(/^Memory/).fill("Acme ships on Fridays");
  await page.getByRole("dialog").getByRole("button", { name: /^(Add|Save)/ }).click();
  await expect.poll(() => saved?.scope).toBe("acme");
});

test("a machine is let in only after its code is shown, and survives signing in first", async ({ page }) => {
  let signedIn = false;
  const answers: unknown[] = [];
  const asked = { user_code: "BCDF-GHJK", name: "memos on studio-mac", address: "203.0.113.7", created_at: memory.created_at, expires_at: later } satisfies Schema["DeviceRequestOut"];
  await serve(page, async (route, path) => {
    if (path === "/v1/auth/me" && !signedIn) await route.fulfill({ status: 401, json: { detail: "authentication required" } });
    else if (path === "/v1/auth/login") {
      signedIn = true;
      await route.fulfill({ json: { user: alice, csrf_required_header: "X-Requested-With" } satisfies Schema["SessionOut"] });
    } else if (path === "/v1/auth/device/lookup") await route.fulfill({ json: asked });
    else if (path === "/v1/auth/device/approve") {
      answers.push(route.request().postDataJSON());
      await route.fulfill({ status: 204 });
    } else return false;
    return true;
  });
  await page.goto("/ui/device#BCDF-GHJK");
  await page.getByLabel("Handle").fill("alice");
  await page.getByLabel("Password").fill("test-password");
  await page.getByRole("button", { name: "Open dashboard" }).click();
  await expect(page.getByText("BCDF-GHJK")).toBeVisible();
  await expect(page.getByText("memos on studio-mac")).toBeVisible();
  expect(answers).toEqual([]);
  await page.getByRole("button", { name: "The code matches, let it in" }).click();
  await expect(page.getByRole("heading", { name: "You're logged in there" })).toBeVisible();
  expect(answers).toEqual([{ code: "BCDF-GHJK" }]);
});

const person = (id: string, slug: string, name: string, workspace_id: string) =>
  ({ id, slug, name, workspace_id, kind: "person", aliases: [], archived_at: null });

test("finds a person here, then in every workspace", async ({ page }) => {
  const here = person("p1", "marta-kowalska", "Marta Kowalska", acme.id);
  const elsewhere = person("p2", "marta-petrova", "Marta Petrova", personal.id);
  await serve(page, async (route, path, workspace) => {
    if (path !== "/v1/entities") return false;
    await route.fulfill({ json: { items: workspace === acme.id ? [here] : [here, elsewhere] } });
    return true;
  });
  await page.goto("/ui/w/acme/memories");
  await expect(page.getByRole("button", { name: "Workspace: Acme Studio" })).toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  await page.getByPlaceholder("Find a memory, person, project or screen…").fill("marta");
  await expect(page.getByRole("option", { name: "Marta Kowalska" })).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("option", { name: "Marta Petrova" })).not.toBeAttached();
  await page.getByRole("button", { name: "Look everywhere" }).click();
  await expect(page.getByRole("option", { name: "Marta Petrova" })).toBeVisible();
  await expect(page.getByRole("option", { name: "Marta Kowalska" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("option", { name: "Marta Petrova" }).click();
  await expect(page).toHaveURL(/\/ui\/w\/personal\/entities\/marta-petrova$/);
});

test("filters memories by a tag found by typing", async ({ page }) => {
  const tags: (string | null)[] = [];
  await serve(page, async (route, path) => {
    if (path === "/v1/memories/facets") await route.fulfill({ json: { kinds: [{ value: "fact", count: 3 }], tags: ["schedule", "billing", "brief", "casting", "colour", "edit", "grade", "music", "props", "sound", "studio", "wardrobe"].map((value) => ({ value, count: 1 })) } satisfies Schema["MemoryFacetsOut"] });
    else if (path === "/v1/memories") {
      tags.push(new URL(route.request().url()).searchParams.get("tag"));
      await route.fulfill({ json: listing("Marta books the studio on Tuesdays") });
    } else return false;
    return true;
  });
  await page.goto("/ui/w/acme/memories");
  await page.getByRole("button", { name: "Tag" }).click();
  await page.getByPlaceholder("Find tag…").fill("sched");
  await expect(page.getByRole("option", { name: "billing" })).not.toBeAttached();
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL(/tag=schedule/);
  await expect.poll(() => tags).toContain("schedule");
});
