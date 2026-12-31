/**
 * HTTP access for the dashboard.
 *
 * The dashboard authenticates with a session cookie, not an API key. The
 * browser attaches that cookie to any request to this origin, including one
 * another site provokes, so every mutation also carries a header no
 * cross-origin form is able to set. That header is the CSRF defence and it
 * works because the service keeps CORS closed.
 *
 * An API key is still accepted, and the dev proxy injects one, so a checkout
 * running against a local service works without signing in.
 */

const CSRF_HEADER = "X-Requested-With";
const CSRF_VALUE = "memkit";
const WORKSPACE_HEADER = "X-Memkit-Workspace";
const DEV_KEY_NAME = "memkit.api-key";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

/** A key typed in by hand, for a checkout talking to a local service. */
export function getApiKey(): string {
  return sessionStorage.getItem(DEV_KEY_NAME) ?? "";
}

export function rememberApiKey(key: string): void {
  sessionStorage.setItem(DEV_KEY_NAME, key.trim());
  window.dispatchEvent(new Event("memkit:identity-changed"));
}

export function forgetApiKey(): void {
  sessionStorage.removeItem(DEV_KEY_NAME);
  window.dispatchEvent(new Event("memkit:unauthorized"));
}

let selected: string | null = null;

/**
 * Name the workspace every following request is about, or none.
 *
 * Kept here rather than read from the address bar at call time. The address
 * changes before the old screen is gone, and a poll or a retry firing in
 * between would fetch one workspace into another's screen.
 */
export function selectWorkspace(id: string | null): void {
  selected = id;
}

export interface ApiInit extends RequestInit {
  /** Ask about everything the caller can reach, whatever is on screen. */
  everyWorkspace?: boolean;
  /** Asking whether anyone is signed in: a refusal is the answer, not an event. */
  probe?: boolean;
}

const UNSAFE = new Set(["POST", "PATCH", "PUT", "DELETE"]);

export async function api<T>(
  path: string,
  { everyWorkspace = false, probe = false, ...init }: ApiInit = {},
): Promise<T> {
  const headers = new Headers(init.headers);
  const method = (init.method ?? "GET").toUpperCase();
  const key = getApiKey();
  if (key) headers.set("X-API-Key", key);
  if (selected && !everyWorkspace) headers.set(WORKSPACE_HEADER, selected);
  if (UNSAFE.has(method)) headers.set(CSRF_HEADER, CSRF_VALUE);
  if (init.body) headers.set("Content-Type", "application/json");
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 15_000);
  init.signal?.addEventListener("abort", () => controller.abort(), { once: true });
  let response: Response;
  try {
    response = await fetch(path, {
      ...init,
      method,
      headers,
      credentials: "same-origin",
      signal: controller.signal,
    });
  } finally {
    window.clearTimeout(timeout);
  }
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`;
    try {
      const { detail } = (await response.json()) as { detail?: string | { msg: string }[] };
      // A field the service could not accept comes back as a list of reasons.
      message = Array.isArray(detail) ? detail.map((one) => one.msg).join(". ") : (detail ?? message);
    } catch {
      // Preserve the HTTP fallback.
    }
    if (response.status === 401 && !probe) {
      sessionStorage.removeItem(DEV_KEY_NAME);
      window.dispatchEvent(new Event("memkit:unauthorized"));
    }
    if (response.status === 404 && message === "unknown workspace") {
      // Removed from it while it was open.
      window.dispatchEvent(new Event("memkit:workspace-lost"));
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

export function queryString(
  values: Record<string, string | number | boolean | null | undefined>,
): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(values)) {
    if (value !== undefined && value !== null && value !== "") {
      params.set(key, String(value));
    }
  }
  const query = params.toString();
  return query ? `?${query}` : "";
}
