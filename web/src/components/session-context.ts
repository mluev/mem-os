/** What a screen can ask about the session and the workspace it is in. */

import { createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { useNavigate, useRouterState } from "@tanstack/react-router";
import { toast } from "sonner";
import { ApiError, api, forgetApiKey } from "../api/client";
import { ME, loadMe, sessionClient } from "../api/session";
import type { Me, Workspace } from "../api/types";
import { sectionOf, workspacePath } from "../lib/workspaces";
import { screenFor } from "./navigation";

export const SessionContext = createContext<Me | null>(null);
export const WorkspaceContext = createContext<Workspace | null>(null);

export function useSession(): Me {
  const me = useContext(SessionContext);
  if (!me) throw new Error("useSession outside AuthGate");
  return me;
}

export function useWorkspace(): Workspace {
  const workspace = useContext(WorkspaceContext);
  if (!workspace) throw new Error("useWorkspace outside a workspace");
  return workspace;
}

/** Null when signed out. Usable outside the gate, by the invitation page. */
export function useMaybeSession() {
  return useQuery(
    { queryKey: ME, queryFn: loadMe, staleTime: 60_000, refetchOnWindowFocus: true },
    sessionClient,
  );
}

/**
 * End the session, and say so only once the service has.
 *
 * Showing the sign-in form while the cookie still works would leave a shared
 * computer open to whoever reloads the page.
 */
export async function signOut(): Promise<void> {
  try {
    await api("/v1/auth/logout", { method: "POST", everyWorkspace: true });
  } catch (error) {
    if (!(error instanceof ApiError && error.status === 401)) {
      toast.error("Could not sign you out. You are still signed in on this browser.");
      return;
    }
  }
  forgetApiKey();
}

/** Go to the same screen in another workspace, or its overview if it has none. */
export function useSwitchWorkspace(): (target: Workspace) => void {
  const navigate = useNavigate();
  const path = useRouterState({ select: (state) => state.location.pathname });
  return (target) =>
    void navigate({
      to: screenFor(sectionOf(path), target).to,
      params: { workspace: workspacePath(target) },
    });
}
