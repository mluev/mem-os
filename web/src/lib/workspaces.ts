/** Which workspace a URL means, and where to land when it names none. */

import type { Workspace } from "../api/types";

const LAST_USED = "memkit.workspace";

export function workspaceLabel(workspace: Workspace): string {
  return workspace.kind === "personal" ? "Personal" : workspace.name;
}

/** What the URL calls a workspace. A personal one has no name to share. */
export function workspacePath(workspace: Workspace): string {
  return workspace.kind === "personal" ? "personal" : workspace.slug;
}

export function findWorkspace(
  workspaces: readonly Workspace[],
  path: string,
): Workspace | undefined {
  return workspaces.find((one) => workspacePath(one) === path || one.slug === path);
}

/** Whether every word typed starts or continues one of these names. */
export function matchesName(typed: string, names: readonly string[]): boolean {
  const text = names.join(" ").toLocaleLowerCase();
  return typed.toLocaleLowerCase().split(/\s+/).every((word) => text.includes(word));
}

export function rememberWorkspace(workspace: Workspace): void {
  localStorage.setItem(LAST_USED, workspacePath(workspace));
}

/** The last one used in this browser if it is still theirs, else the personal one. */
export function homeWorkspace(workspaces: readonly Workspace[]): string {
  const last = localStorage.getItem(LAST_USED);
  const found = last ? findWorkspace(workspaces, last) : undefined;
  return found ? workspacePath(found) : "personal";
}

/** The screen a path shows, without its workspace: `/w/acme/memories` is `/memories`. */
export function sectionOf(path: string): string {
  return path.replace(/^\/w\/[^/]+/, "").replace(/\/$/, "") || "/";
}

/** Links from before workspaces were in the URL. */
export function legacySection(path: string): string {
  return path === "/team" ? "/members" : path;
}

export function inviteLink(origin: string, token: string): string {
  // After the `#`, so the secret is never sent to a server or kept in its log.
  return `${origin}/ui/invite#${token}`;
}
