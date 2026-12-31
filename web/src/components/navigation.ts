/** The screens, in one list for the sidebar, the palette and the switcher. */

import {
  BookOpen,
  Boxes,
  Brain,
  Gauge,
  Inbox,
  KeyRound,
  MessagesSquare,
  Search,
  ShieldCheck,
  TerminalSquare,
  ThumbsUp,
  UsersRound,
} from "lucide-react";
import type { Me, Workspace } from "../api/types";

export const SCREENS = [
  { section: "/", to: "/w/$workspace", label: "Overview", icon: Gauge },
  { section: "/review", to: "/w/$workspace/review", label: "Needs attention", icon: Inbox },
  { section: "/memories", to: "/w/$workspace/memories", label: "Memories", icon: Brain },
  { section: "/search", to: "/w/$workspace/search", label: "Search", icon: Search },
  { section: "/entities", to: "/w/$workspace/entities", label: "Entities", icon: Boxes },
  { section: "/members", to: "/w/$workspace/members", label: "Members", icon: UsersRound, only: "organization" },
  { section: "/sessions", to: "/w/$workspace/sessions", label: "Sessions", icon: MessagesSquare },
  { section: "/feedback", to: "/w/$workspace/feedback", label: "Feedback", icon: ThumbsUp },
  { section: "/judge-runs", to: "/w/$workspace/judge-runs", label: "Judge runs", icon: BookOpen },
  { section: "/ops", to: "/w/$workspace/ops", label: "Operations", icon: TerminalSquare },
  { section: "/keys", to: "/w/$workspace/keys", label: "API keys", icon: KeyRound },
  { section: "/accounts", to: "/w/$workspace/accounts", label: "Accounts", icon: ShieldCheck, only: "administrator" },
] as const;

export type Screen = (typeof SCREENS)[number];

function shown(screen: Screen, workspace: Workspace, isAdmin: boolean): boolean {
  const only = "only" in screen ? screen.only : undefined;
  if (only === "organization") return workspace.kind === "organization";
  if (only === "administrator") return isAdmin;
  return true;
}

export function screensFor(me: Me, workspace: Workspace): Screen[] {
  return SCREENS.filter((screen) => shown(screen, workspace, me.role === "admin"));
}

export function isWithin(section: string, screen: Screen): boolean {
  return screen.section === "/"
    ? section === "/"
    : section === screen.section || section.startsWith(`${screen.section}/`);
}

/**
 * The screen to show after switching workspace.
 *
 * One entity or session exists in one workspace only, so its page becomes the
 * list it came from.
 */
export function screenFor(section: string, target: Workspace): Screen {
  return (
    SCREENS.find((screen) => isWithin(section, screen) && shown(screen, target, true)) ?? SCREENS[0]
  );
}
