// Sign in, create account, forgotten password, new password, email confirmation.
import { api } from "../lib/api.js";
import { cart } from "../lib/cart.js";
import { getUser, isStaff, safeNext, setUser } from "../lib/session.js";
import { $, $$, esc, formNotice, icon, setLoading, showFieldErrors } from "../lib/ui.js";

const next = () => safeNext("/");
// Reset and verification tokens arrive after "#", which browsers never send to servers or put in Referer headers.
const hashToken = () => new URLSearchParams(location.hash.slice(1)).get("token") || "";

function passwordToggles(root = document) {
  $$("[data-pw-toggle]", root).forEach((btn) => btn.addEventListener("click", () => {
    const input = btn.parentElement.querySelector("input");
    const show = input.type === "password";
    input.type = show ? "text" : "password";
    btn.setAttribute("aria-pressed", String(show));
    btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
  }));
}
function strength(password) {
  let score = 0;
  if (password.length >= 8) score++;
  if (password.length >= 12) score++;
  if (/[a-z]/.test(password) && /[A-Z]/.test(password) || /\d/.test(password) && /[a-zA-Z]/.test(password)) score++;
  if (password.length >= 16 || /[^a-zA-Z0-9]/.test(password) && password.length >= 10) score++;
  return password ? Math.max(score, 1) : 0;
}

async function finishSignIn(user) {
  setUser(user);
  if (!isStaff(user)) { try { await cart.mergeGuestCart(); } catch { /* merged on the next page instead */ } }
  const target = next();
  location.assign(isStaff(user) && target === "/" ? "/admin" : target);
}

// ---------- sign in / register ----------
const form = $("[data-auth]");
if (form) {
  const mode = form.dataset.auth;
  passwordToggles();
  $$("[data-keep-next]").forEach((a) => { if (location.search) a.href += location.search; });
  const meter = $("[data-pw-meter]");
  if (meter) form.elements.password.addEventListener("input", (e) => { meter.dataset.score = strength(e.target.value); });
  if (new URLSearchParams(location.search).get("next")) formNotice(form, "Sign in to continue.", "info");

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = form.elements.email.value.trim(), password = form.elements.password.value;
    const missing = {};
    if (!email) missing.email = ["Enter your email address."];
    if (!password) missing.password = ["Enter your password."];
    else if (mode === "register" && password.length < 8) missing.password = ["Use at least 8 characters."];
    formNotice(form, "");
    if (Object.keys(missing).length) { showFieldErrors(form, missing); return; }
    showFieldErrors(form, {});
    const button = $("button[type=submit]", form);
    setLoading(button, true);
    try {
      if (mode === "register") await api.post("/api/auth/register", { email, password });
      const result = await api.post("/api/auth/login", { email, password });
      await finishSignIn(result.user);
    } catch (error) {
      setLoading(button, false);
      const rest = showFieldErrors(form, error.errors);
      if (rest.length || !Object.keys(error.errors).length) formNotice(form, rest[0] || error.message);
      if (error.status === 409) form.elements.email.focus();
    }
  });

  const demoBtn = $("[data-demo-admin]");
  if (demoBtn) demoBtn.addEventListener("click", async () => {
    setLoading(demoBtn, true);
    try { const result = await api.post("/api/auth/demo-admin"); setUser(result.user); location.assign("/admin"); }
    catch (error) { setLoading(demoBtn, false); formNotice(form, error.message); }
  });

  getUser().then((user) => { if (user) location.replace(isStaff(user) ? "/admin" : next()); }).catch(() => {});
}

// ---------- forgot / reset / verify ----------
const view = $("[data-auth-view]");
const heading = (text) => `<h1 class="h1">${esc(text)}</h1>`;

if (view && view.dataset.authView === "forgot") {
  view.innerHTML = `${heading("Reset your password")}<p class="muted">Enter the email you signed up with and we'll send a link to choose a new password.</p>
    <form class="stack" novalidate><div data-form-notice hidden></div>
      <div class="field"><label for="email">Email</label><input class="input" id="email" name="email" type="email" autocomplete="email" required autofocus><span class="error" data-error-for="email" hidden></span></div>
      <button class="btn btn-lg btn-block" type="submit">Send reset link</button>
      <p class="small center"><a class="link" href="/login">Back to sign in</a></p></form>`;
  const f = $("form", view);
  f.addEventListener("submit", async (event) => {
    event.preventDefault();
    const email = f.elements.email.value.trim();
    if (!email) { showFieldErrors(f, { email: ["Enter your email address."] }); return; }
    const button = $("button", f); setLoading(button, true);
    try {
      const result = await api.post("/api/auth/forgot-password", { email });
      view.innerHTML = `${heading("Check your email")}<p class="lead">${esc(result.message || "If an account exists for that address, a reset link is on its way.")}</p>
        <p class="muted small">The link works once and expires soon. Check your spam folder if it doesn't arrive.</p>
        ${result.dev_reset_token ? `<p class="notice notice-info">${icon("info")}<span>Development mode: <a class="link" href="/reset-password#token=${encodeURIComponent(result.dev_reset_token)}">open the reset link</a> (this shortcut never appears in production).</span></p>` : ""}
        <p><a class="btn btn-outline" href="/login">Back to sign in</a></p>`;
    } catch (error) { setLoading(button, false); const rest = showFieldErrors(f, error.errors); if (rest.length || !Object.keys(error.errors).length) formNotice(f, rest[0] || error.message); }
  });
}

if (view && view.dataset.authView === "reset") {
  const token = hashToken();
  if (!token) {
    view.innerHTML = `${heading("This link isn't valid")}<p class="lead">The reset link is incomplete or has already been used.</p><p><a class="btn" href="/forgot-password">Request a new link</a></p>`;
  } else {
    view.innerHTML = `${heading("Choose a new password")}
      <form class="stack" novalidate><div data-form-notice hidden></div>
        <div class="field"><label for="new_password">New password</label>
          <div class="pw-field"><input class="input" id="new_password" name="new_password" type="password" autocomplete="new-password" required minlength="8" autofocus><button class="pw-toggle" type="button" data-pw-toggle aria-label="Show password" aria-pressed="false">${icon("eye")}</button></div>
          <div class="pw-meter" data-pw-meter data-score="0" aria-hidden="true"><i></i><i></i><i></i><i></i></div>
          <span class="hint">At least 8 characters.</span><span class="error" data-error-for="new_password" hidden></span></div>
        <button class="btn btn-lg btn-block" type="submit">Save new password</button></form>`;
    const f = $("form", view);
    passwordToggles(view);
    f.elements.new_password.addEventListener("input", (e) => { $("[data-pw-meter]", f).dataset.score = strength(e.target.value); });
    f.addEventListener("submit", async (event) => {
      event.preventDefault();
      const password = f.elements.new_password.value;
      if (password.length < 8) { showFieldErrors(f, { new_password: ["Use at least 8 characters."] }); return; }
      const button = $("button[type=submit]", f); setLoading(button, true);
      try {
        await api.post("/api/auth/reset-password", { token, new_password: password });
        history.replaceState(null, "", location.pathname);
        view.innerHTML = `${heading("Password updated")}<p class="lead">You can now sign in with your new password. Other devices have been signed out.</p><p><a class="btn" href="/login">Sign in</a></p>`;
      } catch (error) { setLoading(button, false); const rest = showFieldErrors(f, error.errors); if (rest.length || !Object.keys(error.errors).length) formNotice(f, rest[0] || error.message); }
    });
  }
}

if (view && view.dataset.authView === "verify") {
  const token = hashToken();
  (async () => {
    if (!token) { view.innerHTML = `${heading("This link isn't valid")}<p class="lead">The confirmation link is incomplete. Sign in and request a new one from your account page.</p><p><a class="btn" href="/account">Go to your account</a></p>`; return; }
    try {
      const result = await api.post("/api/auth/verify-email", { token });
      history.replaceState(null, "", location.pathname);
      view.innerHTML = `${heading("Email confirmed")}<p class="lead">${esc(result.message)}</p><p class="hero-cta"><a class="btn" href="/shop">Continue shopping</a><a class="btn btn-outline" href="/account">Your account</a></p>`;
    } catch (error) {
      view.innerHTML = `${heading("We couldn't confirm your email")}<p class="lead">${esc(error.message)}</p><p><a class="btn" href="/account">Go to your account</a></p>`;
    }
  })();
}
