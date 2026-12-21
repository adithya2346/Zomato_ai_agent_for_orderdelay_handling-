/**
 * Centralised client-side access-token storage.
 *
 * The JWT is kept in one place so components never read/write storage directly,
 * and so the token value is never logged. Logout only removes this client-side
 * copy — it does not revoke the token server-side (a stateless JWT stays valid
 * until it expires).
 */

const TOKEN_KEY = "op_access_token";

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string): void {
  try {
    window.localStorage.setItem(TOKEN_KEY, token);
  } catch {
    // Storage unavailable (e.g. private mode) — auth state stays in memory only.
  }
}

export function clearToken(): void {
  try {
    window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    // Nothing to clean up.
  }
}
