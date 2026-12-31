import { createRootRoute, createRoute, createRouter, lazyRouteComponent, Link, Outlet } from "@tanstack/react-router";
import { z } from "zod";
import { WorkspaceLayout } from "./components/AppShell";
import { AuthGate } from "./components/Session";
import { ToWorkspace } from "./components/ToWorkspace";
import { EmptyState } from "./components/ui";

const root = createRootRoute({ component: Outlet });

// Outside the gate: whoever opens an invitation may have no account yet.
const invite = createRoute({ getParentRoute: () => root, path: "/invite", component: lazyRouteComponent(() => import("./routes/Invite"), "Invite") });

// Inside the gate, so approving a machine always has a password behind it.
const signedIn = createRoute({ getParentRoute: () => root, id: "signed-in", component: () => <AuthGate><Outlet /></AuthGate> });
const workspace = createRoute({ getParentRoute: () => signedIn, path: "/w/$workspace", component: WorkspaceLayout });

const device = createRoute({ getParentRoute: () => signedIn, path: "/device", component: lazyRouteComponent(() => import("./routes/Device"), "Device") });
const home = createRoute({ getParentRoute: () => signedIn, path: "/", component: ToWorkspace });
const unplaced = createRoute({ getParentRoute: () => signedIn, path: "$", component: ToWorkspace });

// `memory` lives on every route: the detail drawer is opened by search param
// so a link to one fact works from the listing, the review queue, an entity
// page or a session transcript without each screen inventing its own state.
const withDrawer = { memory: z.string().optional() };

const overview = createRoute({ getParentRoute: () => workspace, path: "/", validateSearch: (v) => z.object({ ...withDrawer, days: z.coerce.number().optional() }).parse(v), component: lazyRouteComponent(() => import("./routes/Overview"), "Overview") });
const memories = createRoute({
  getParentRoute: () => workspace,
  path: "/memories",
  validateSearch: (value) =>
    z
      .object({
        ...withDrawer,
        q: z.string().optional(),
        kind: z.string().optional(),
        scope: z.string().optional(),
        subject: z.string().optional(),
        source_role: z.string().optional(),
        status: z.string().optional(),
        review_status: z.string().optional(),
        tag: z.string().optional(),
        sort: z.string().optional(),
        order: z.string().optional(),
        offset: z.coerce.number().optional(),
        limit: z.coerce.number().optional(),
      })
      .parse(value),
  component: lazyRouteComponent(() => import("./routes/Memories"), "Memories"),
});
const review = createRoute({ getParentRoute: () => workspace, path: "/review", validateSearch: (v) => z.object({ ...withDrawer, kind: z.string().optional() }).parse(v), component: lazyRouteComponent(() => import("./routes/Review"), "Review") });
const entities = createRoute({ getParentRoute: () => workspace, path: "/entities", validateSearch: (v) => z.object(withDrawer).parse(v), component: lazyRouteComponent(() => import("./routes/Entities"), "Entities") });
const entity = createRoute({ getParentRoute: () => workspace, path: "/entities/$slug", validateSearch: (v) => z.object({ ...withDrawer, tab: z.string().optional() }).parse(v), component: lazyRouteComponent(() => import("./routes/Entities"), "EntityDetail") });
const members = createRoute({ getParentRoute: () => workspace, path: "/members", component: lazyRouteComponent(() => import("./routes/Members"), "Members") });
const keys = createRoute({ getParentRoute: () => workspace, path: "/keys", component: lazyRouteComponent(() => import("./routes/Keys"), "Keys") });
const accounts = createRoute({ getParentRoute: () => workspace, path: "/accounts", component: lazyRouteComponent(() => import("./routes/Accounts"), "Accounts") });
const search = createRoute({ getParentRoute: () => workspace, path: "/search", validateSearch: (v) => z.object({ ...withDrawer, q: z.string().optional() }).parse(v), component: lazyRouteComponent(() => import("./routes/SearchPlayground"), "SearchPlayground") });
const runs = createRoute({ getParentRoute: () => workspace, path: "/judge-runs", component: lazyRouteComponent(() => import("./routes/JudgeRuns"), "JudgeRuns") });
const run = createRoute({ getParentRoute: () => workspace, path: "/judge-runs/$runId", component: lazyRouteComponent(() => import("./routes/JudgeRuns"), "JudgeRunDetail") });
const sessions = createRoute({ getParentRoute: () => workspace, path: "/sessions", component: lazyRouteComponent(() => import("./routes/Sessions"), "Sessions") });
const session = createRoute({ getParentRoute: () => workspace, path: "/sessions/$sessionId", validateSearch: (v) => z.object(withDrawer).parse(v), component: lazyRouteComponent(() => import("./routes/Sessions"), "SessionDetail") });
const ops = createRoute({ getParentRoute: () => workspace, path: "/ops", component: lazyRouteComponent(() => import("./routes/Ops"), "Ops") });
const feedback = createRoute({ getParentRoute: () => workspace, path: "/feedback", component: lazyRouteComponent(() => import("./routes/Feedback"), "Feedback") });
const missing = createRoute({ getParentRoute: () => workspace, path: "$", component: () => <EmptyState title="Screen not found" body="This route does not exist." action={<Link className="button button-secondary" from="/w/$workspace" to="/w/$workspace">Overview</Link>} /> });

const screens = workspace.addChildren([overview, memories, review, entities, entity, members, keys, accounts, search, feedback, runs, run, sessions, session, ops, missing]);
const routeTree = root.addChildren([invite, signedIn.addChildren([home, device, screens, unplaced])]);
export const router = createRouter({ routeTree, basepath: "/ui", defaultPreload: "intent", scrollRestoration: true });
declare module "@tanstack/react-router" { interface Register { router: typeof router } }
