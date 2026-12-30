// Who is signed in. One request per page at most, and none at all for
// visitors without a session cookie.
import { api, ApiError, hasSession } from "./api.js";

let pending = null;

export function getUser() {
  if (!pending) {
    pending = hasSession()
      ? api.get("/api/auth/me").catch((error) => {
          if (error instanceof ApiError && (error.status === 401 || error.status === 404)) return null;
          throw error;
        })
      : Promise.resolve(null);
  }
  return pending;
}

export function setUser(user) {
  pending = Promise.resolve(user);
  document.dispatchEvent(new CustomEvent("session:change", { detail: user }));
}

/** Where to return after signing in. Only same-site paths are accepted,
 *  so a crafted link can't bounce someone to another site. */
export function safeNext(fallback = "/") {
  const next = new URLSearchParams(location.search).get("next") || "";
  return /^\/(?![/\\])/.test(next) ? next : fallback;
}

export function loginUrl(next = location.pathname + location.search) {
  return "/login?next=" + encodeURIComponent(next);
}

/** For pages that need an account: resolves with the user, or sends the
 *  visitor to sign in and never resolves. */
export async function requireUser() {
  const user = await getUser();
  if (user) return user;
  location.replace(loginUrl());
  return new Promise(() => {});
}

export async function logout() {
  try { await api.post("/api/auth/logout"); } catch { /* the cookies are cleared either way below */ }
  setUser(null);
}

export const isStaff = (user) => Boolean(user && (user.role === "admin" || user.role === "demo"));
