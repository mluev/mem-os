import { useEffect, useState } from "react";
import {
  Command,
  Database,
  LogOut,
  Menu,
  Moon,
  Sun,
  X,
} from "lucide-react";
import { Link, Outlet, useNavigate, useParams, useRouterState } from "@tanstack/react-router";
import { useQuery } from "@tanstack/react-query";
import { api } from "../api/client";
import type { Health, ReviewStats } from "../api/types";
import { rememberTheme, savedTheme } from "../lib/theme";
import { findWorkspace, sectionOf, workspaceLabel, workspacePath } from "../lib/workspaces";
import { isWithin, screensFor } from "./navigation";
import { WorkspaceScope } from "./Session";
import { signOut, useSession, useSwitchWorkspace, useWorkspace } from "./session-context";
import { WorkspaceIcon, WorkspaceSwitcher } from "./WorkspaceSwitcher";
import {
  Button,
  Command as CommandMenu,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  Dialog,
  DialogContent,
  DialogTitle,
  EmptyState,
  Tooltip,
  TooltipContent,
  TooltipProvider,
  TooltipTrigger,
} from "./ui";

/** The shell for the workspace in the URL, if it is one of theirs. */
export function WorkspaceLayout() {
  const { workspace: path } = useParams({ from: "/signed-in/w/$workspace" });
  const me = useSession();
  const workspace = findWorkspace(me.workspaces, path);
  if (!workspace) {
    // The same words whether it does not exist or is not theirs.
    return (
      <main className="key-gate">
        <EmptyState
          title="This workspace is not available"
          body={`You are signed in as ${me.handle}. Ask an owner for an invitation, or open one of yours.`}
          action={
            <div className="row-actions">
              {me.workspaces.map((one) => (
                <Link
                  key={one.id}
                  className="button button-secondary"
                  to="/w/$workspace"
                  params={{ workspace: workspacePath(one) }}
                >
                  {workspaceLabel(one)}
                </Link>
              ))}
            </div>
          }
        />
      </main>
    );
  }
  return (
    <WorkspaceScope key={workspace.id} workspace={workspace}>
      <AppShell />
    </WorkspaceScope>
  );
}

function AppShell() {
  const section = useRouterState({ select: (state) => sectionOf(state.location.pathname) });
  const me = useSession();
  const workspace = useWorkspace();
  const screens = screensFor(me, workspace);
  const [sidebar, setSidebar] = useState(false);
  const [palette, setPalette] = useState(false);
  const [theme, setTheme] = useState(savedTheme);
  const health = useQuery({
    queryKey: ["health"],
    queryFn: () => api<Health>("/v1/admin/health"),
    enabled: me.role === "admin",
    refetchInterval: 15_000,
    retry: false,
  });
  // The badge is the whole point of a review queue: work nobody can see does
  // not get done.
  const pending = useQuery({
    queryKey: ["stats", "review", "badge"],
    queryFn: () => api<ReviewStats>("/v1/admin/stats/review?days=1"),
    refetchInterval: 30_000,
    retry: false,
  });
  const waiting = pending.data?.totals.pending ?? 0;
  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    rememberTheme(theme);
  }, [theme]);
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setPalette((value) => !value);
      }
      if (event.key === "Escape") setPalette(false);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const title = screens.find((screen) => isWithin(section, screen))?.label ?? "Mem OS";
  const nextTheme = theme === "dark" ? "light" : "dark";
  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">Skip to content</a>
      <aside className={sidebar ? "sidebar sidebar-open" : "sidebar"}>
        <WorkspaceSwitcher />
        <nav aria-label="Screens">
          {screens.map((screen) => (
            <Link
              key={screen.section}
              to={screen.to}
              params={{ workspace: workspacePath(workspace) }}
              // Every address begins with the overview's, so only an exact match is it.
              activeOptions={{ exact: screen.section === "/", includeSearch: false }}
              className={isWithin(section, screen) ? "nav-link active" : "nav-link"}
              onClick={() => setSidebar(false)}
            >
              <screen.icon size={17} strokeWidth={1.8} />
              {screen.label}
              {screen.section === "/review" && waiting > 0 ? <span className="nav-badge">{waiting}</span> : null}
            </Link>
          ))}
        </nav>
        <div className="sidebar-foot">
          {me.role === "admin" ? <div className="service-status">
            <span className={health.data ? "health-dot ok" : "health-dot bad"} />
            <div>
              <strong>{health.data?.qdrant.available ? "Service healthy" : "Needs attention"}</strong>
              <small>{health.data ? `${health.data.qdrant.memories ?? "—"} memories · ${health.data.outbox.pending} queued` : "Checking…"}</small>
            </div>
          </div>
          : null}
          <div className="identity">
            <div>
              <strong>{me.display_name}</strong>
              <small>{me.role === "admin" ? `${me.handle} · admin` : me.handle}</small>
            </div>
            <Button variant="ghost" size="sm" aria-label="Sign out" onClick={() => void signOut()}>
              <LogOut size={13} /> Sign out
            </Button>
          </div>
        </div>
      </aside>
      {sidebar ? <button type="button" className="sidebar-scrim" aria-label="Close navigation backdrop" onClick={() => setSidebar(false)} /> : null}
      <Button
        variant="ghost"
        size="icon"
        className={sidebar ? "mobile-menu is-open" : "mobile-menu"}
        aria-label={sidebar ? "Close navigation" : "Open navigation"}
        onClick={() => setSidebar((value) => !value)}
      >
        <span className="mobile-menu-icon mobile-menu-open"><Menu size={17} strokeWidth={1.8} /></span>
        <span className="mobile-menu-icon mobile-menu-close"><X size={18} strokeWidth={1.8} /></span>
      </Button>
      <div className="content-shell">
        <header className="topbar">
          <div className="topbar-title">
            <span className="topbar-mark"><Database size={17} /></span>
            <span>{title}</span>
            <span className="topbar-workspace">{workspaceLabel(workspace)}</span>
          </div>
          <div className="topbar-actions">
            <Button variant="secondary" className="command-button" onClick={() => setPalette(true)}>
              <Command size={19} /> Jump or search <kbd>⌘K</kbd>
            </Button>
            <TooltipProvider delayDuration={250}>
              <Tooltip>
                <TooltipTrigger asChild><Button variant="secondary" size="icon" className="icon-button" aria-label={`Use ${nextTheme} theme`} onClick={() => setTheme(nextTheme)}>{theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}</Button></TooltipTrigger>
                <TooltipContent>Use {nextTheme} theme</TooltipContent>
              </Tooltip>
            </TooltipProvider>
          </div>
        </header>
        {(health.data?.outbox.pending ?? 0) > 0 ? (
          <div className="health-banner">
            <span><strong>Index updates are queued.</strong> Nothing is lost — the database has them; only search is behind.</span>
            <Link from="/w/$workspace" to="/w/$workspace/ops">Open maintenance →</Link>
          </div>
        ) : null}
        <main className="page" id="main-content"><Outlet /></main>
      </div>
      {palette ? <CommandPalette close={() => setPalette(false)} /> : null}
    </div>
  );
}

function CommandPalette({ close }: { close: () => void }) {
  const navigate = useNavigate();
  const me = useSession();
  const current = useWorkspace();
  const switchTo = useSwitchWorkspace();
  const others = me.workspaces.filter((one) => one.id !== current.id);
  return (
    <Dialog open onOpenChange={(open) => { if (!open) close(); }}>
      <DialogContent className="command-palette" hideClose aria-describedby={undefined}>
        <DialogTitle className="sr-only">Go to a screen or workspace</DialogTitle>
        <CommandMenu>
          <CommandInput autoFocus placeholder="Go to a screen or workspace…" />
          <CommandList>
            <CommandEmpty>Nothing by that name.</CommandEmpty>
            <CommandGroup heading={workspaceLabel(current)}>
              {screensFor(me, current).map((screen) => (
                <CommandItem
                  key={screen.section}
                  value={screen.label}
                  onSelect={() => {
                    void navigate({ to: screen.to, params: { workspace: workspacePath(current) } });
                    close();
                  }}
                >
                  <screen.icon size={17} />{screen.label}<span>↵</span>
                </CommandItem>
              ))}
            </CommandGroup>
            {others.length ? (
              <CommandGroup heading="Switch workspace">
                {others.map((one) => (
                  <CommandItem
                    key={one.id}
                    value={`${workspaceLabel(one)} ${one.slug}`}
                    onSelect={() => { switchTo(one); close(); }}
                  >
                    <WorkspaceIcon workspace={one} size={17} />{workspaceLabel(one)}<span>↵</span>
                  </CommandItem>
                ))}
              </CommandGroup>
            ) : null}
          </CommandList>
        </CommandMenu>
      </DialogContent>
    </Dialog>
  );
}
