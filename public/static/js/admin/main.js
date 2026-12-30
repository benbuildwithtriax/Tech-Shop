// Admin shell: checks who is signed in, wires the sidebar, then hands the
// page to its module. Every number and action goes through /api/admin,
// which enforces the admin role on the server.
import { api } from "../lib/api.js";
import { getUser, isStaff, loginUrl, logout } from "../lib/session.js";
import { $, $$, esc, icon, store } from "../lib/ui.js";
import { ctx } from "./core.js";

const PAGES = {
  dashboard: () => import("./dashboard.js"), analytics: () => import("./analytics.js"),
  products: () => import("./products.js"), product: () => import("./product-editor.js"),
  orders: () => import("./orders.js"), order: () => import("./orders.js"),
  customers: () => import("./customers.js"), customer: () => import("./customers.js"),
  inventory: () => import("./inventory.js"), catalog: () => import("./catalog.js"),
  promotions: () => import("./promotions.js"), settings: () => import("./settings.js"),
};

// ---------- theme, menu, sign out ----------
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $$("[data-theme-toggle]").forEach((btn) => {
    const use = $("use", btn); if (use) use.setAttribute("href", use.getAttribute("href").replace(/#.*/, "#" + (theme === "dark" ? "sun" : "moon")));
    const label = $("[data-theme-label]", btn); if (label) label.textContent = theme === "dark" ? "Light theme" : "Dark theme";
  });
}
applyTheme(document.documentElement.dataset.theme || "light");
const nav = $("[data-admin-nav]"), scrim = $("[data-scrim]"), menuBtn = $("[data-admin-menu]");
const closeNav = () => { nav.classList.remove("is-open"); scrim.classList.remove("is-open"); scrim.hidden = true; menuBtn.setAttribute("aria-expanded", "false"); };
document.addEventListener("click", async (event) => {
  if (event.target.closest("[data-theme-toggle]")) {
    const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    try { localStorage.setItem("ts.theme", theme); } catch { /* not persisted */ }
    applyTheme(theme);
    document.dispatchEvent(new Event("theme:change"));
  }
  if (event.target.closest("[data-admin-menu]")) {
    nav.classList.add("is-open"); scrim.hidden = false; requestAnimationFrame(() => scrim.classList.add("is-open"));
    menuBtn.setAttribute("aria-expanded", "true"); $("a", nav).focus();
  }
  if (event.target === scrim) closeNav();
  if (event.target.closest("[data-logout]")) { await logout(); location.assign("/"); }
});
document.addEventListener("keydown", (event) => { if (event.key === "Escape" && nav.classList.contains("is-open")) { closeNav(); menuBtn.focus(); } });

// ---------- boot ----------
(async () => {
  const root = $("[data-admin]");
  let user = null;
  try { user = await getUser(); }
  catch (error) { root.innerHTML = `<div class="empty"><h2>Can't reach the server</h2><p>${esc(error.message)}</p><a class="btn btn-outline" href="${esc(location.pathname)}">Try again</a></div>`; return; }
  if (!user) { location.replace(loginUrl()); return; }
  if (!isStaff(user)) {
    root.innerHTML = `<div class="empty"><span class="empty-mark">${icon("lock", "icon-lg")}</span><h2>This area is for store staff</h2><p>You're signed in as a customer.</p><a class="btn" href="/">Back to the shop</a></div>`;
    return;
  }
  ctx.user = user; ctx.readOnly = user.role === "demo"; ctx.root = root;
  $("[data-readonly]").hidden = !ctx.readOnly;
  $("[data-admin-user]").textContent = ctx.readOnly ? "Signed in as the demo viewer" : `Signed in as ${user.email}`;

  // Sidebar counters: orders waiting to ship and products running low.
  api.get("/api/admin/dashboard?days=7").then((d) => {
    const set = (sel, n) => { const el = $(sel); if (el && n > 0) { el.textContent = n; el.hidden = false; } };
    set("[data-nav-orders]", d.pipeline.to_ship); set("[data-nav-stock]", d.low_stock_count);
  }).catch(() => {});

  try { (await PAGES[root.dataset.page]()).default(root, { record: root.dataset.record }); }
  catch (error) { root.innerHTML = `<div class="empty"><h2>This screen failed to load</h2><p>${esc(error.message)}</p><a class="btn btn-outline" href="${esc(location.pathname)}">Reload</a></div>`; }
})();
