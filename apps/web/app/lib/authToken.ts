/** In-memory access token store with single-flight refresh deduplication.
 *
 * Never persists JWTs or refresh tokens in localStorage or sessionStorage.
 * Refresh relies strictly on the first-party HttpOnly `aether_refresh` cookie
 * proxied through Next.js rewrites (`/api/v1/:path*`).
 */

export type AuthUserSummary = {
  id: string;
  email: string;
  display_name: string;
  is_authenticated: boolean;
};

export type RefreshResult = {
  access_token: string;
  user: AuthUserSummary;
};

let accessToken: string | null = null;
let inflightRefresh: Promise<RefreshResult | null> | null = null;

function purgeLegacyStorage(): void {
  if (typeof window === "undefined") return;
  try {
    localStorage.removeItem("aether_token");
    localStorage.removeItem("aether_refresh");
  } catch {
    /* Storage unavailable */
  }
}

export function getAccessToken(): string | null {
  return accessToken;
}

export function setAccessToken(token: string | null): void {
  accessToken = token;
  purgeLegacyStorage();
}

export function clearAccessToken(): void {
  accessToken = null;
  purgeLegacyStorage();
}

/** Safely parse a fetch Response body as JSON without throwing Safari's cryptic SyntaxError on HTML/text errors. */
export async function safeReadJson<T = Record<string, unknown>>(
  res: Response
): Promise<{ data: T | null; rawText: string }> {
  const rawText = await res.text();
  if (!rawText) return { data: null, rawText: "" };
  try {
    return { data: JSON.parse(rawText) as T, rawText };
  } catch {
    return { data: null, rawText };
  }
}

/** Single-flight session refresh using the HttpOnly refresh cookie.
 * Concurrent callers share the exact same in-flight POST /api/v1/auth/refresh promise.
 */
export function refreshAccessToken(apiBase = ""): Promise<RefreshResult | null> {
  if (inflightRefresh) return inflightRefresh;

  inflightRefresh = (async () => {
    try {
      const res = await fetch(`${apiBase}/api/v1/auth/refresh`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        clearAccessToken();
        return null;
      }
      const data = (await res.json()) as RefreshResult;
      if (!data?.access_token) {
        clearAccessToken();
        return null;
      }
      setAccessToken(data.access_token);
      return data;
    } catch {
      clearAccessToken();
      return null;
    } finally {
      inflightRefresh = null;
    }
  })();

  return inflightRefresh;
}

/** Restore an authenticated session on direct page load (e.g., `/stage`). */
export async function restoreSession(apiBase = ""): Promise<RefreshResult | null> {
  const existing = getAccessToken();
  if (existing) {
    return null;
  }
  return refreshAccessToken(apiBase);
}

/** Fetch helper that attaches the in-memory Bearer token and deduplicates concurrent 401 refreshes. */
export async function apiFetchWithAuth(
  path: string,
  init: RequestInit = {},
  options: {
    apiBase?: string;
    allowRefresh?: boolean;
    onUser?: (user: AuthUserSummary | null) => void;
  } = {}
): Promise<Response> {
  const { apiBase = "", allowRefresh = true, onUser } = options;
  const token = getAccessToken();
  const headers = new Headers(init.headers || {});
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const res = await fetch(`${apiBase}${path}`, { ...init, headers, credentials: "include" });
  if (res.status === 401 && allowRefresh && typeof window !== "undefined") {
    const refreshed = await refreshAccessToken(apiBase);
    if (refreshed) {
      onUser?.(refreshed.user);
      return apiFetchWithAuth(path, init, { apiBase, allowRefresh: false, onUser });
    }
    onUser?.(null);
  }
  return res;
}
