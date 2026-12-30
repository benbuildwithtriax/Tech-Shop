// Runs on every page: header, search, cart drawer, menus, and the
// buttons on product cards. Page-specific behaviour lives in pages/.
import { api, ApiError } from "./lib/api.js";
import { cart } from "./lib/cart.js";
import { compare, onLists, productsByIds, wishlist, COMPARE_MAX } from "./lib/lists.js";
import { getUser, isStaff, logout } from "./lib/session.js";
import { $, $$, debounce, esc, icon, money, naira, safeUrl, store, toast, setLoading, emptyState } from "./lib/ui.js";

const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

// ---------- theme ----------
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $$("[data-theme-toggle]").forEach((btn) => {
    const next = theme === "dark" ? "light" : "dark";
    btn.setAttribute("aria-label", `Switch to ${next} theme`);
    const use = $("use", btn);
    if (use) use.setAttribute("href", use.getAttribute("href").replace(/#.*/, "#" + (theme === "dark" ? "sun" : "moon")));
    const label = $("[data-theme-label]", btn);
    if (label) label.textContent = theme === "dark" ? "Light theme" : "Dark theme";
  });
}
applyTheme(document.documentElement.dataset.theme || "light");
document.addEventListener("click", (event) => {
  if (!event.target.closest("[data-theme-toggle]")) return;
  const theme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
  store.set("ts.theme", theme);
  try { localStorage.setItem("ts.theme", theme); } catch { /* not persisted */ }   // theme.js reads the raw value
  applyTheme(theme);
});

// ---------- drawers ----------
const scrim = $("[data-scrim]");
let openDrawer = null, returnFocus = null;

function focusable(root) {
  return $$('a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select, textarea, [tabindex]:not([tabindex="-1"])', root)
    .filter((el) => el.offsetParent !== null);
}

export function showDrawer(id) {
  const drawer = document.getElementById(id);
  if (!drawer || openDrawer === drawer) return;
  if (openDrawer) hideDrawer();
  openDrawer = drawer; returnFocus = document.activeElement;
  drawer.classList.add("is-open");
  if (scrim) { scrim.hidden = false; requestAnimationFrame(() => scrim.classList.add("is-open")); }
  document.documentElement.style.overflow = "hidden";
  $$(`[aria-controls="${id}"]`).forEach((b) => b.setAttribute("aria-expanded", "true"));
  (focusable(drawer)[0] || drawer).focus({ preventScroll: true });
}

export function hideDrawer() {
  if (!openDrawer) return;
  const drawer = openDrawer; openDrawer = null;
  drawer.classList.remove("is-open");
  if (scrim) { scrim.classList.remove("is-open"); setTimeout(() => { if (!openDrawer) scrim.hidden = true; }, reduceMotion ? 0 : 320); }
  document.documentElement.style.overflow = "";
  $$(`[aria-controls="${drawer.id}"]`).forEach((b) => b.setAttribute("aria-expanded", "false"));
  if (returnFocus && returnFocus.focus) returnFocus.focus({ preventScroll: true });
}

document.addEventListener("click", (event) => {
  const opener = event.target.closest("[data-open]");
  if (opener) { showDrawer(opener.dataset.open); return; }
  if (event.target.closest("[data-close]") || event.target === scrim) hideDrawer();
});
document.addEventListener("keydown", (event) => {
  if (!openDrawer) return;
  if (event.key === "Escape") { hideDrawer(); return; }
  if (event.key !== "Tab") return;
  const items = focusable(openDrawer);
  if (!items.length) return;
  const first = items[0], last = items[items.length - 1];
  if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
  else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
});

// ---------- account menu ----------
async function renderAccount() {
  const host = $("[data-account]");
  if (!host) return;
  let user = null;
  try { user = await getUser(); } catch { return; }   // offline: leave the plain "Sign in" link
  if (!user) return;
  const name = user.display_name || user.email;
  const avatar = user.avatar_url
    ? `<img class="avatar" src="${safeUrl(user.avatar_url)}" alt="" width="28" height="28">`
    : `<span class="avatar" aria-hidden="true">${esc(name.trim().charAt(0).toUpperCase())}</span>`;
  host.innerHTML = `<button class="icon-btn" type="button" data-account-toggle aria-haspopup="true" aria-expanded="false" aria-label="Account menu for ${esc(name)}">${avatar}</button>
    <div class="menu" data-account-menu hidden>
      <div class="menu-head"><strong>${esc(name)}</strong><p class="small muted">${user.role === "demo" ? "Read-only demo viewer" : esc(user.email)}</p></div><hr>
      ${isStaff(user) ? `<a href="/admin">${icon("grid")}Admin dashboard</a><hr>` : ""}
      ${user.role === "demo" ? "" : `<a href="/account">${icon("user")}Account</a><a href="/account/orders">${icon("receipt")}Orders</a><a href="/wishlist">${icon("heart")}Wishlist</a><hr>`}
      <button type="button" data-logout>${icon("logout")}Sign out</button>
    </div>`;
}

document.addEventListener("click", async (event) => {
  const toggle = event.target.closest("[data-account-toggle]");
  const menu = $("[data-account-menu]");
  if (toggle && menu) {
    menu.hidden = !menu.hidden;
    toggle.setAttribute("aria-expanded", String(!menu.hidden));
    if (!menu.hidden) focusable(menu)[0]?.focus();
    return;
  }
  if (menu && !menu.hidden && !event.target.closest("[data-account-menu]")) {
    menu.hidden = true; $("[data-account-toggle]")?.setAttribute("aria-expanded", "false");
  }
  if (event.target.closest("[data-logout]")) { await logout(); location.assign("/"); }
});
document.addEventListener("keydown", (event) => {
  const menu = $("[data-account-menu]");
  if (event.key === "Escape" && menu && !menu.hidden) { menu.hidden = true; const t = $("[data-account-toggle]"); t?.setAttribute("aria-expanded", "false"); t?.focus(); }
});

// ---------- search ----------
function initSearch() {
  const form = $("[data-search]");
  if (!form) return;
  const input = $(".search-input", form), panel = $(".search-panel", form);
  let options = [], active = -1, controller = null, lastQuery = "";

  const close = () => { panel.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); active = -1; };
  const mark = (text, q) => {
    const i = text.toLowerCase().indexOf(q.toLowerCase());
    return i < 0 ? esc(text) : `${esc(text.slice(0, i))}<mark>${esc(text.slice(i, i + q.length))}</mark>${esc(text.slice(i + q.length))}`;
  };
  const setActive = (index) => {
    active = index;
    options.forEach((el, i) => el.setAttribute("aria-selected", String(i === active)));
    if (active >= 0) { input.setAttribute("aria-activedescendant", options[active].id); options[active].scrollIntoView({ block: "nearest" }); }
    else input.removeAttribute("aria-activedescendant");
  };

  const suggest = debounce(async () => {
    const q = input.value.trim();
    if (q.length < 2) { close(); lastQuery = ""; return; }
    if (q === lastQuery) { panel.hidden = false; input.setAttribute("aria-expanded", "true"); return; }
    controller?.abort(); controller = new AbortController();
    let data;
    try { data = await api.get("/api/catalog/suggest?q=" + encodeURIComponent(q), { signal: controller.signal }); }
    catch (error) { if (error.name !== "AbortError") close(); return; }
    lastQuery = q;
    let n = 0;
    const opt = (href, inner) => `<a class="search-opt" role="option" id="search-opt-${n++}" aria-selected="false" href="${safeUrl(href)}">${inner}</a>`;
    let html = "";
    if (data.products.length) html += `<p class="eyebrow search-group">Products</p>` + data.products.map((p) => opt(p.url,
      `<img class="thumb" src="${safeUrl(p.image_url, "/static/img/placeholder.svg")}" alt="" width="40" height="40"><span><span>${mark(p.name, q)}</span><br><span class="small muted">${esc(p.category_name || "")}</span></span>${money(p.price)}`)).join("");
    const groups = [...data.categories.map((c) => ({ ...c, kind: "Category" })), ...data.brands.map((b) => ({ ...b, kind: "Brand" }))];
    if (groups.length) html += `<p class="eyebrow search-group">Categories and brands</p>` + groups.map((g) => opt(g.url, `${icon("arrow-up-right", "icon-sm")}<span>${mark(g.name, q)}</span><span class="small muted">${g.kind}</span>`)).join("");
    html += html
      ? opt("/shop?q=" + encodeURIComponent(q), `${icon("search", "icon-sm")}<span>See all results for “${esc(q)}”</span>`)
      : `<p class="search-empty">No matches for “${esc(q)}”. Press Enter to search everything.</p>`;
    panel.innerHTML = html;
    options = $$(".search-opt", panel);
    panel.hidden = false; input.setAttribute("aria-expanded", "true"); setActive(-1);
  }, 160);

  input.addEventListener("input", suggest);
  input.addEventListener("focus", () => { if (input.value.trim().length >= 2) suggest(); });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") { if (!panel.hidden) { close(); event.stopPropagation(); } else input.blur(); return; }
    if (panel.hidden || !options.length) return;
    if (event.key === "ArrowDown") { event.preventDefault(); setActive((active + 1) % options.length); }
    else if (event.key === "ArrowUp") { event.preventDefault(); setActive(active <= 0 ? options.length - 1 : active - 1); }
    else if (event.key === "Enter" && active >= 0) { event.preventDefault(); location.assign(options[active].href); }
  });
  form.addEventListener("submit", (event) => { if (!input.value.trim()) { event.preventDefault(); input.focus(); } });
  document.addEventListener("click", (event) => { if (!form.contains(event.target) && !event.target.closest("[data-focus-search]")) { close(); form.classList.remove("is-open"); } });

  $$("[data-focus-search]").forEach((btn) => btn.addEventListener("click", () => {
    const open = form.classList.toggle("is-open");
    if (open) input.focus(); else close();
  }));
  document.addEventListener("keydown", (event) => {
    if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return;
    if (/^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) || document.activeElement.isContentEditable) return;
    event.preventDefault(); form.classList.add("is-open"); input.focus(); input.select();
  });
}

// ---------- cart drawer and counts ----------
export function lineHtml(line, { large = false } = {}) {
  const max = Math.max(line.available_stock, 0);
  const short = line.quantity > max;
  return `<div class="line ${large ? "line-lg" : ""}" data-line="${esc(line.item_id)}:${esc(line.variant_id || 0)}">
    <a href="${safeUrl(line.item_url)}" tabindex="-1" aria-hidden="true"><img class="thumb ${large ? "thumb-lg" : "thumb-lg"}" src="${safeUrl(line.image_url, "/static/img/placeholder.svg")}" alt="" width="72" height="72" loading="lazy"></a>
    <div>
      <a class="line-name" href="${safeUrl(line.item_url)}">${esc(line.item_name)}</a>
      ${line.variant_name ? `<p class="line-meta">${esc(line.variant_name)}</p>` : ""}
      ${short ? `<p class="line-meta field"><span class="error">${icon("alert", "icon-sm")}${max ? `Only ${max} left` : "Sold out"} — ${max ? "reduce the quantity" : "remove to continue"}</span></p>` : ""}
      <div class="line-controls">
        <div class="qty qty-sm">
          <button type="button" data-line-step="-1" aria-label="Decrease quantity of ${esc(line.item_name)}" ${line.quantity <= 1 ? "disabled" : ""}>${icon("minus", "icon-sm")}</button>
          <input type="number" inputmode="numeric" min="1" max="${Math.max(max, 1)}" value="${esc(line.quantity)}" data-line-qty aria-label="Quantity of ${esc(line.item_name)}">
          <button type="button" data-line-step="1" aria-label="Increase quantity of ${esc(line.item_name)}" ${line.quantity >= max ? "disabled" : ""}>${icon("plus", "icon-sm")}</button>
        </div>
        <button class="line-remove" type="button" data-line-remove aria-label="Remove ${esc(line.item_name)} from cart">Remove</button>
      </div>
    </div>
    <div class="line-total">${money(line.line_total)}${line.quantity > 1 ? `<span class="small muted">${naira(line.unit_price)} each</span>` : ""}</div>
  </div>`;
}

export function shipMeter(state) {
  const goal = state.free_shipping_threshold;
  if (!goal || !state.lines.length) return "";
  const left = goal - state.subtotal;
  return `<div class="ship-meter ${left <= 0 ? "is-met" : ""}">
    <span>${left <= 0 ? "You’ve unlocked <strong>free standard delivery</strong>." : `Add <strong>${naira(left)}</strong> more for free standard delivery.`}</span>
    <progress max="${goal}" value="${Math.min(state.subtotal, goal)}" aria-label="Progress to free delivery"></progress></div>`;
}

function renderCart(state) {
  $$("[data-cart-count]").forEach((el) => {
    const changed = el.textContent !== String(state.item_count);
    el.textContent = state.item_count; el.hidden = !state.item_count;
    if (changed && state.item_count && !reduceMotion) { el.classList.remove("bump"); void el.offsetWidth; el.classList.add("bump"); }
  });
  $$('[data-open="cart-drawer"]').forEach((b) => b.setAttribute("aria-label", state.item_count ? `Cart, ${state.item_count} item${state.item_count === 1 ? "" : "s"}` : "Cart, empty"));
  const label = $("[data-cart-count-label]"); if (label) label.textContent = state.item_count ? `(${state.item_count})` : "";
  const body = $("[data-cart-lines]"), foot = $("[data-cart-foot]");
  if (!body) return;
  if (!state.lines.length) {
    body.innerHTML = emptyState({ mark: "bag", title: "Your cart is empty", text: "When you add something, it will show up here.", actionHref: "/shop", actionLabel: "Start shopping" });
    foot.hidden = true; return;
  }
  body.innerHTML = shipMeter(state) + state.lines.map((l) => lineHtml(l)).join("");
  foot.hidden = false;
  foot.innerHTML = `<dl class="dl"><dt>Subtotal</dt><dd>${money(state.subtotal)}</dd></dl>
    <p class="small muted mt">Delivery and promo codes are applied at checkout.</p>
    <div class="stack mt"><a class="btn btn-accent btn-block btn-lg" href="/checkout">Checkout</a><a class="btn btn-outline btn-block" href="/cart">View cart</a></div>`;
}

/** Quantity and remove controls for any list of cart lines (drawer and cart page). */
export function bindLineControls(root) {
  const find = (el) => {
    const key = el.closest("[data-line]")?.dataset.line;
    return cart.state.lines.find((l) => `${l.item_id}:${l.variant_id || 0}` === key);
  };
  const change = async (el, quantity) => {
    const line = find(el);
    if (!line) return;
    quantity = Math.max(1, Math.min(quantity, Math.max(line.available_stock, 1)));
    if (quantity === line.quantity) { cart.refresh(); return; }
    try { await cart.setQuantity(line, quantity); }
    catch (error) { toast(error.message, { type: "error" }); cart.refresh().catch(() => {}); }
  };
  root.addEventListener("click", async (event) => {
    const step = event.target.closest("[data-line-step]");
    if (step) { const line = find(step); if (line) change(step, line.quantity + Number(step.dataset.lineStep)); return; }
    const remove = event.target.closest("[data-line-remove]");
    if (!remove) return;
    const line = find(remove);
    if (!line) return;
    remove.closest("[data-line]").classList.add("is-removing");
    try { await cart.remove(line); toast(`Removed ${line.item_name}.`); }
    catch (error) { toast(error.message, { type: "error" }); cart.refresh().catch(() => {}); }
  });
  root.addEventListener("change", (event) => {
    if (event.target.matches("[data-line-qty]")) change(event.target, parseInt(event.target.value, 10) || 1);
  });
}

export async function addToCart(itemId, variantId, quantity, button) {
  setLoading(button, true);
  try {
    const { line, added } = await cart.add(Number(itemId), variantId ? Number(variantId) : null, quantity);
    if (added <= 0) toast(`You already have all ${line.available_stock} available in your cart.`, { type: "error" });
    else if (added < quantity) toast(`Only ${added} more could be added — that's all we have.`, { type: "error" });
    else if ($("#cart-drawer") && !location.pathname.startsWith("/cart")) showDrawer("cart-drawer");
    else toast(`Added ${line.item_name} to your cart.`);
    return added > 0;
  } catch (error) {
    toast(error.message, { type: "error" });
    return false;
  } finally { setLoading(button, false); }
}

// ---------- product card buttons ----------
function syncMarks(root = document) {
  $$("[data-wish]", root).forEach((btn) => {
    const on = wishlist.has(btn.dataset.wish);
    btn.setAttribute("aria-pressed", String(on));
    const label = $("[data-wish-label]", btn); if (label) label.textContent = on ? "Saved to wishlist" : "Save to wishlist";
  });
  $$("[data-compare]", root).forEach((btn) => {
    const on = compare.has(btn.dataset.compare);
    btn.setAttribute("aria-pressed", String(on));
    const label = $("[data-compare-label]", btn); if (label) label.textContent = on ? "Added to compare" : "Compare";
  });
  $$("[data-wish-count]").forEach((el) => { el.textContent = wishlist.size; el.hidden = !wishlist.size; });
}
export { syncMarks };

document.addEventListener("click", async (event) => {
  const add = event.target.closest("[data-add]");
  if (add) { addToCart(add.dataset.add, null, 1, add); return; }
  const wish = event.target.closest("[data-wish]");
  if (wish) {
    try {
      const saved = await wishlist.toggle(wish.dataset.wish);
      if (saved === null) return;
      if (!reduceMotion) { wish.classList.remove("pulse"); void wish.offsetWidth; wish.classList.add("pulse"); }
      toast(saved ? "Saved to your wishlist." : "Removed from your wishlist.", saved ? { actionHref: "/wishlist", actionLabel: "View" } : {});
    } catch (error) { toast(error instanceof ApiError && error.code === "demo_read_only" ? "The demo viewer can't keep a wishlist." : error.message, { type: "error" }); }
    return;
  }
  const cmp = event.target.closest("[data-compare]");
  if (cmp) compare.toggle(cmp.dataset.compare);
});

// ---------- compare tray ----------
async function renderCompareTray() {
  const tray = $("[data-compare-tray]");
  if (!tray) return;
  const ids = compare.ids();
  if (!ids.length || location.pathname === "/compare") { tray.hidden = true; tray.innerHTML = ""; return; }
  let items = [];
  try { items = await productsByIds(ids); } catch { /* show the count without pictures */ }
  tray.hidden = false;
  tray.innerHTML = `<span class="thumbs">${items.map((p) => `<img src="${safeUrl(p.image_url, "/static/img/placeholder.svg")}" alt="" width="32" height="32">`).join("")}</span>
    <span>${ids.length} of ${COMPARE_MAX} to compare</span>
    ${ids.length > 1 ? `<a class="btn btn-sm" href="/compare">Compare</a>` : `<span class="small">Add one more</span>`}
    <button class="icon-btn" type="button" data-compare-clear aria-label="Clear comparison">${icon("close", "icon-sm")}</button>`;
}
document.addEventListener("click", (event) => { if (event.target.closest("[data-compare-clear]")) compare.clear(); });

// ---------- newsletter ----------
function initNewsletter() {
  $$("[data-newsletter]").forEach((form) => form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const status = $("[data-newsletter-status]", form), button = $("button[type=submit]", form), input = form.elements.email;
    setLoading(button, true);
    try {
      const result = await api.post("/api/newsletter", { email: input.value.trim() });
      status.textContent = result.message || "Thanks — you're subscribed.";
      status.className = "small"; input.value = ""; input.removeAttribute("aria-invalid");
    } catch (error) {
      status.textContent = (error.errors.email && error.errors.email[0]) || error.message;
      status.className = "small field"; status.innerHTML = `<span class="error">${esc(status.textContent)}</span>`;
      input.setAttribute("aria-invalid", "true"); input.focus();
    } finally { setLoading(button, false); }
  }));
}

// ---------- scroll reveal ----------
function initReveal() {
  const items = $$(".reveal");
  if (!items.length) return;
  if (reduceMotion || !("IntersectionObserver" in window)) { items.forEach((el) => el.classList.add("is-in")); return; }
  const observer = new IntersectionObserver((entries) => entries.forEach((entry) => {
    if (!entry.isIntersecting) return;
    entry.target.classList.add("is-in"); observer.unobserve(entry.target);
  }), { rootMargin: "0px 0px -8% 0px" });
  items.forEach((el) => observer.observe(el));
}

// ---------- boot ----------
initSearch();
initNewsletter();
initReveal();
cart.onChange(renderCart);
onLists("wishlist", () => syncMarks());
onLists("compare", () => { syncMarks(); renderCompareTray(); });
const drawerLines = $("[data-cart-lines]");
if (drawerLines) bindLineControls(drawerLines);

/** Resolves once the session is known, any pre-sign-in cart has been merged, and the cart is loaded. */
export const ready = (async () => {
  renderAccount();
  let user = null;
  try { user = await getUser(); } catch { /* offline: carry on as a visitor */ }
  if (user && user.role !== "demo" && cart.hasGuestLines()) {
    try {
      const merged = await cart.mergeGuestCart();
      if (merged && merged.skipped && merged.skipped.length) toast("Some items from before you signed in are no longer available.", { type: "error" });
    } catch { /* keep the browser cart; it merges on the next page */ }
  }
  const loaded = cart.refresh().catch(() => {
    const body = $("[data-cart-lines]");
    if (body) body.innerHTML = `<div class="empty"><p>Your cart couldn't be loaded. Check your connection and reload the page.</p></div>`;
  });
  wishlist.load().then(() => syncMarks());
  renderCompareTray();
  await loaded;
  return user;
})();
