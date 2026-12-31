import { beforeEach, describe, expect, it, vi } from "vitest";

import type { Me, Workspace } from "../api/types";
import { isWithin, screenFor, screensFor } from "../components/navigation";
import {
  findWorkspace,
  homeWorkspace,
  inviteLink,
  legacySection,
  rememberWorkspace,
  sectionOf,
  workspacePath,
} from "./workspaces";

const personal: Workspace = { id: "p", slug: "alice", name: "Alice", kind: "personal", role: "owner" };
const acme: Workspace = { id: "a", slug: "acme", name: "Acme", kind: "organization", role: "member" };
const both = [personal, acme];
const stored = new Map<string, string>();

beforeEach(() => {
  stored.clear();
  vi.stubGlobal("localStorage", {
    getItem: (key: string) => stored.get(key) ?? null,
    setItem: (key: string, value: string) => stored.set(key, value),
  });
});

describe("workspace addresses", () => {
  it("never puts a person's own slug in the address, but still opens it", () => {
    expect(workspacePath(personal)).toBe("personal");
    expect(findWorkspace(both, "personal")).toBe(personal);
    expect(findWorkspace(both, "alice")).toBe(personal);
    expect(findWorkspace(both, "acme")).toBe(acme);
    expect(findWorkspace(both, "globex")).toBeUndefined();
  });

  it("opens the last one used, and the personal one when that is no longer theirs", () => {
    expect(homeWorkspace(both)).toBe("personal");
    rememberWorkspace(acme);
    expect(homeWorkspace(both)).toBe("acme");
    expect(homeWorkspace([personal])).toBe("personal");
  });

  it("finds the screen inside an address", () => {
    expect(sectionOf("/w/acme")).toBe("/");
    expect(sectionOf("/w/acme/")).toBe("/");
    expect(sectionOf("/w/acme/entities/w")).toBe("/entities/w");
    expect(legacySection("/team")).toBe("/members");
    expect(legacySection("/memories")).toBe("/memories");
  });

  it("keeps an invitation's secret after the hash", () => {
    const link = new URL(inviteLink("https://memory.example", "mki_secret"));
    expect(link.pathname + link.search).toBe("/ui/invite");
    expect(link.hash).toBe("#mki_secret");
  });
});

describe("screens", () => {
  const labels = (me: Pick<Me, "role">, workspace: Workspace) =>
    screensFor(me as Me, workspace).map((screen) => screen.label);

  it("offers members only in an organization and accounts only to an administrator", () => {
    expect(labels({ role: "member" }, personal)).not.toContain("Members");
    expect(labels({ role: "member" }, acme)).toContain("Members");
    expect(labels({ role: "member" }, acme)).not.toContain("Accounts");
    expect(labels({ role: "admin" }, personal)).toContain("Accounts");
  });

  it("switches to the same screen, or the nearest one the other workspace has", () => {
    expect(screenFor("/memories", acme).section).toBe("/memories");
    expect(screenFor("/entities/billing", acme).section).toBe("/entities");
    expect(screenFor("/members", personal).section).toBe("/");
    expect(screenFor("/nowhere", acme).section).toBe("/");
  });

  it("does not take one screen for another that starts the same way", () => {
    const memories = screensFor({ role: "member" } as Me, acme).find((one) => one.label === "Memories")!;
    expect(isWithin("/memories", memories)).toBe(true);
    expect(isWithin("/memories-old", memories)).toBe(false);
  });
});
