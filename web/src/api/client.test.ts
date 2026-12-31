import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  ApiError,
  api,
  forgetApiKey,
  getApiKey,
  queryString,
  rememberApiKey,
  selectWorkspace,
} from "./client";

const values = new Map<string, string>();
const events: string[] = [];

beforeEach(() => {
  values.clear();
  events.length = 0;
  selectWorkspace(null);
  vi.restoreAllMocks();
  vi.stubGlobal("sessionStorage", {
    getItem: (key: string) => values.get(key) ?? null,
    setItem: (key: string, value: string) => values.set(key, value),
    removeItem: (key: string) => values.delete(key),
  });
  vi.stubGlobal("window", {
    setTimeout,
    clearTimeout,
    dispatchEvent: (event: Event) => {
      events.push(event.type);
      return true;
    },
  });
});

describe("API client", () => {
  it("stores a trimmed key for the session and emits lifecycle events", () => {
    rememberApiKey("  secret  ");
    expect(getApiKey()).toBe("secret");
    expect(events).toEqual(["memkit:identity-changed"]);

    forgetApiKey();
    expect(getApiKey()).toBe("");
    expect(events).toEqual(["memkit:identity-changed", "memkit:unauthorized"]);
  });

  it("sends the Memkit header and JSON content type", async () => {
    rememberApiKey("secret");
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);

    await expect(api<{ ok: boolean }>("/v1/probe", { body: "{}", method: "POST" })).resolves.toEqual({
      ok: true,
    });
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    const headers = init.headers as Headers;
    expect(headers.get("X-API-Key")).toBe("secret");
    expect(headers.get("Content-Type")).toBe("application/json");
    // A cookie-authenticated mutation is refused without this, and the cookie
    // is what the dashboard actually uses.
    expect(headers.get("X-Requested-With")).toBe("memkit");
    expect(init.credentials).toBe("same-origin");
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("clears a rejected key and preserves the API detail", async () => {
    rememberApiKey("expired");
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: "invalid API key" }), {
          status: 401,
          statusText: "Unauthorized",
        }),
      ),
    );

    await expect(api("/v1/probe")).rejects.toEqual(new ApiError("invalid API key", 401));
    expect(getApiKey()).toBe("");
    expect(events.at(-1)).toBe("memkit:unauthorized");
  });

  it("does not send the CSRF header on a read", async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      }),
    );
    vi.stubGlobal("fetch", fetchMock);
    await api("/v1/probe");
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect((init.headers as Headers).get("X-Requested-With")).toBeNull();
  });

  it("names the workspace on screen, unless asked about all of them", async () => {
    const fetchMock = vi.fn().mockImplementation(async () => new Response("{}", { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);
    const sent = (call: number) =>
      ((fetchMock.mock.calls[call] as [string, RequestInit])[1].headers as Headers).get("X-Memkit-Workspace");

    await api("/v1/probe");
    selectWorkspace("acme-id");
    await api("/v1/probe");
    await api("/v1/probe", { everyWorkspace: true });
    expect([sent(0), sent(1), sent(2)]).toEqual([null, "acme-id", null]);
  });

  it("asks whether anyone is signed in without signing anyone out", async () => {
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () =>
      new Response(JSON.stringify({ detail: "authentication required" }), { status: 401 })));
    await expect(api("/v1/auth/me", { probe: true })).rejects.toMatchObject({ status: 401 });
    expect(events).toEqual([]);
  });

  it("reports a workspace the caller was removed from, and no other missing thing", async () => {
    const answers = ["unknown memory", "unknown workspace"];
    vi.stubGlobal("fetch", vi.fn().mockImplementation(async () =>
      new Response(JSON.stringify({ detail: answers.shift() }), { status: 404 })));
    await expect(api("/v1/probe")).rejects.toMatchObject({ status: 404 });
    expect(events).toEqual([]);
    await expect(api("/v1/probe")).rejects.toMatchObject({ status: 404 });
    expect(events).toEqual(["memkit:workspace-lost"]);
  });

  it("puts a refused field's reason in words", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(
      new Response(JSON.stringify({ detail: [{ loc: ["body", "name"], msg: "Name is too long" }] }), { status: 422 })));
    await expect(api("/v1/probe")).rejects.toEqual(new ApiError("Name is too long", 422));
  });

  it("encodes only meaningful query values", () => {
    expect(queryString({ status: "active", limit: 20, empty: "", cursor: null })).toBe(
      "?status=active&limit=20",
    );
  });
});
