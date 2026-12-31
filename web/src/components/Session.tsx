/** Signing in, and which workspace the screens below are about. */

import {
  useEffect,
  useLayoutEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { QueryClientProvider } from "@tanstack/react-query";
import { Database } from "lucide-react";
import { api, selectWorkspace } from "../api/client";
import { ME, refreshMe, sessionClient, workspaceClient } from "../api/session";
import type { Session, Workspace } from "../api/types";
import { rememberWorkspace } from "../lib/workspaces";
import { SessionContext, WorkspaceContext, useMaybeSession } from "./session-context";
import { Button, ErrorState, Input } from "./ui";

export function AuthGate({ children }: { children: ReactNode }) {
  const me = useMaybeSession();
  useEffect(() => {
    const lost = () => void refreshMe().catch(() => undefined);
    window.addEventListener("memkit:workspace-lost", lost);
    return () => window.removeEventListener("memkit:workspace-lost", lost);
  }, []);
  if (me.isLoading) return <main className="key-gate" aria-busy="true" />;
  if (me.data) return <SessionContext.Provider value={me.data}>{children}</SessionContext.Provider>;
  if (me.error) {
    return (
      <main className="key-gate">
        <ErrorState error={me.error} retry={() => void me.refetch()} />
      </main>
    );
  }
  return (
    <main className="key-gate">
      <div className="key-card">
        <div className="brand-mark"><Database size={20} /></div>
        <div>
          <span className="eyebrow">MEM OS</span>
          <h1>Sign in</h1>
          <p>Your memory, and the memory you share with your organizations.</p>
        </div>
        <SignInForm submitLabel="Open dashboard" />
      </div>
    </main>
  );
}

export function SignInForm({ submitLabel }: { submitLabel: string }) {
  const [handle, setHandle] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const session = await api<Session>("/v1/auth/login", {
        method: "POST",
        everyWorkspace: true,
        probe: true,
        body: JSON.stringify({ handle: handle.trim(), password }),
      });
      sessionClient.setQueryData(ME, session.user);
    } catch (reason) {
      // The service answers identically for a wrong password and an unknown
      // handle, so this message must not be more specific than that.
      setError(reason instanceof Error ? reason.message : "Could not sign in");
      setBusy(false);
    }
  }
  return (
    <form className="stack" onSubmit={submit}>
      <label>
        Handle
        <Input
          autoFocus
          autoComplete="username"
          autoCapitalize="none"
          value={handle}
          onChange={(event) => setHandle(event.target.value)}
          placeholder="you"
        />
      </label>
      <label>
        Password
        <Input
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
      </label>
      {error ? <p className="form-error" role="alert">{error}</p> : null}
      <Button type="submit" disabled={busy || !handle.trim() || !password}>
        {busy ? "Signing in…" : submitLabel}
      </Button>
    </form>
  );
}

/**
 * Everything inside reads and writes this workspace.
 *
 * The header is set in a layout effect: by then the previous workspace's
 * screens are gone, and queries here start only after it. Mount it with a key,
 * so another workspace is another instance.
 */
export function WorkspaceScope({
  workspace,
  children,
}: {
  workspace: Workspace;
  children: ReactNode;
}) {
  const { id } = workspace;
  const client = workspaceClient(id);
  useEffect(() => rememberWorkspace(workspace), [workspace]);
  // On the id alone: a renamed workspace is the same one, and restarting this
  // would cancel what its screens are loading.
  useLayoutEffect(() => {
    selectWorkspace(id);
    // A retry still waiting would otherwise go out under the next workspace.
    return () => {
      void client.cancelQueries();
      selectWorkspace(null);
    };
  }, [client, id]);
  return (
    <WorkspaceContext.Provider value={workspace}>
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    </WorkspaceContext.Provider>
  );
}
