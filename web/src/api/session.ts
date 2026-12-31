/**
 * Who is signed in, and one query cache for each workspace they open.
 *
 * Query keys name a screen, not a workspace: `["memories", "list"]` is a
 * different answer in each. So every workspace gets a cache of its own. One
 * cannot show another's rows, and going back to one is immediate.
 */

import { QueryCache, QueryClient } from "@tanstack/react-query";
import { ApiError, api } from "./client";
import type { Me } from "./types";

export const ME = ["me"] as const;

const options = {
  queries: {
    staleTime: 15_000,
    retry: (count: number, error: Error) =>
      !(error instanceof ApiError && error.status < 500) && count < 2,
    refetchOnWindowFocus: false,
  },
};

/** The session itself, which belongs to no workspace. */
export const sessionClient = new QueryClient({ defaultOptions: options });

const caches = new Map<string, QueryClient>();

export function workspaceClient(id: string): QueryClient {
  const found = caches.get(id);
  if (found) return found;
  const created = new QueryClient({
    queryCache: new QueryCache({
      onError: (error) => {
        if (error instanceof ApiError && error.status === 401) {
          window.dispatchEvent(new Event("memkit:unauthorized"));
        }
      },
    }),
    defaultOptions: options,
  });
  caches.set(id, created);
  return created;
}

/** Null when nobody is signed in, which is an answer and not a failure. */
export async function loadMe(): Promise<Me | null> {
  try {
    return await api<Me>("/v1/auth/me", { everyWorkspace: true, probe: true });
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return null;
    throw error;
  }
}

/** Read the memberships again, after joining, creating or leaving one. */
export async function refreshMe(): Promise<void> {
  await sessionClient.fetchQuery({ queryKey: ME, queryFn: loadMe, staleTime: 0 });
}

/**
 * Drop everything the last person could see.
 *
 * Reads in flight are cancelled first, so a late answer cannot put it back.
 */
export function forgetEverything(): void {
  for (const client of caches.values()) {
    void client.cancelQueries();
    client.clear();
  }
  caches.clear();
  void sessionClient.cancelQueries();
  sessionClient.setQueryData(ME, null);
}
