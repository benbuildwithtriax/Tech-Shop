// The one place that talks to the JSON API.
//
// Sessions are httpOnly cookies, so there are no tokens to manage here.
// What this module adds: the CSRF header on every change, one silent
// session refresh when an access token has expired, and errors that
// always carry a message fit to show a person.

export class ApiError extends Error {
  constructor(status, body) {
    super((body && body.message) || "Something went wrong. Please try again.");
    this.status = status;
    this.body = body || {};
    this.errors = (body && body.errors) || {};
    this.code = body && body.code;
  }
}

function cookie(name) {
  const hit = document.cookie.split("; ").find((c) => c.startsWith(name + "="));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : "";
}

/** True when this browser appears to hold a session (the CSRF cookies
 *  are readable; the tokens themselves are not). */
export function hasSession() {
  return Boolean(cookie("csrf_access_token") || cookie("csrf_refresh_token"));
}

let refreshing = null;
function refreshSession() {
  if (!cookie("csrf_refresh_token")) return Promise.resolve(false);
  refreshing = refreshing || fetch("/api/auth/refresh", {
    method: "POST", credentials: "same-origin",
    headers: { "X-CSRF-TOKEN": cookie("csrf_refresh_token"), Accept: "application/json" },
  }).then((r) => r.ok, () => false).finally(() => { refreshing = null; });
  return refreshing;
}

async function request(method, path, { body, form, signal, retry = true } = {}) {
  const headers = { Accept: "application/json" };
  if (method !== "GET") headers["X-CSRF-TOKEN"] = cookie("csrf_access_token");
  const init = { method, headers, credentials: "same-origin", signal };
  if (form) init.body = form;
  else if (body !== undefined) { headers["Content-Type"] = "application/json"; init.body = JSON.stringify(body); }

  let response;
  try {
    response = await fetch(path, init);
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new ApiError(0, { message: "Can't reach the store right now. Check your connection and try again." });
  }

  const isAuthCall = /^\/api\/auth\/(login|register|refresh|logout|demo-admin)/.test(path);
  if (response.status === 401 && retry && !isAuthCall && (await refreshSession())) {
    return request(method, path, { body, form, signal, retry: false });
  }

  let data = null;
  if (response.status !== 204) {
    try { data = await response.json(); } catch { data = null; }
  }
  if (!response.ok) {
    if (response.status === 429 && !(data && data.message)) data = { message: "Too many attempts. Please wait a moment and try again." };
    if (response.status === 413) data = { message: "That file is too large." };
    throw new ApiError(response.status, data);
  }
  return data;
}

export const api = {
  get: (path, options) => request("GET", path, options),
  post: (path, body, options) => request("POST", path, { body: body === undefined ? {} : body, ...options }),
  put: (path, body, options) => request("PUT", path, { body, ...options }),
  patch: (path, body, options) => request("PATCH", path, { body, ...options }),
  del: (path, body, options) => request("DELETE", path, { body, ...options }),
  upload: (path, form, options) => request("POST", path, { form, ...options }),
};
