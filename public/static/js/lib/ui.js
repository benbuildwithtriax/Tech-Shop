// Small rendering helpers shared by every page. Anything that came from
// the server or the user goes through esc() before it reaches innerHTML.

const V = document.documentElement.dataset.v || "";

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

export function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

/** Only http(s) and same-site paths may be used as link or image
 *  targets; anything else (javascript:, data:) becomes the fallback. */
export function safeUrl(value, fallback = "#") {
  const url = String(value ?? "");
  return /^(https?:\/\/|\/(?!\/))/i.test(url) ? url : fallback;
}

export function icon(name, cls = "") {
  return `<svg class="icon ${cls}" aria-hidden="true" focusable="false"><use href="/static/img/icons.svg?v=${V}#${name}"/></svg>`;
}

export const naira = (amount) => "₦" + Math.round(Number(amount) || 0).toLocaleString("en-NG");
export function money(amount, cls = "") {
  return `<span class="price ${cls}"><span class="cur">₦</span>${Math.round(Number(amount) || 0).toLocaleString("en-NG")}</span>`;
}

const DATE = new Intl.DateTimeFormat("en-NG", { day: "numeric", month: "short", year: "numeric" });
const DATETIME = new Intl.DateTimeFormat("en-NG", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" });
export const formatDate = (iso) => (iso ? DATE.format(new Date(iso)) : "");
export const formatDateTime = (iso) => (iso ? DATETIME.format(new Date(iso)) : "");
export const plural = (n, one, many = one + "s") => `${n} ${n === 1 ? one : many}`;

export function stars(value) {
  let out = '<span class="stars" aria-hidden="true">';
  for (let n = 1; n <= 5; n++) out += icon("star", value < n - 0.5 ? "off" : "");
  return out + "</span>";
}

export function ratingHtml(item) {
  if (!item.review_count) return '<span class="rating">No reviews yet</span>';
  return `<span class="rating">${stars(item.rating_avg)}<b>${esc(item.rating_avg)}</b><span>(${esc(item.review_count)})</span></span>`;
}

/** Mirrors the product_card macro in templates/partials/macros.html. */
export function productCard(item) {
  const url = safeUrl(item.url);
  const name = esc(item.name);
  const badge = item.stock <= 0 ? '<span class="badge badge-ink">Sold out</span>'
    : item.discount_percent ? `<span class="badge badge-sale">−${esc(item.discount_percent)}%</span>`
    : item.is_new ? '<span class="badge badge-new">New</span>' : "";
  const action = item.stock <= 0 ? `<a class="btn btn-outline btn-sm" href="${url}">View</a>`
    : item.has_variants ? `<a class="btn btn-outline btn-sm" href="${url}" aria-label="Choose options for ${name}">Options</a>`
    : `<button class="btn btn-sm" type="button" data-add="${esc(item.id)}" aria-label="Add ${name} to cart">${icon("plus", "icon-sm")}Add</button>`;
  return `<article class="pcard" data-product-id="${esc(item.id)}">
    <a class="pcard-media" href="${url}" tabindex="-1" aria-hidden="true"><img src="${safeUrl(item.image_url, "/static/img/placeholder.svg")}" alt="" width="600" height="600" loading="lazy" decoding="async"></a>
    <div class="pcard-badges">${badge}</div>
    <div class="pcard-actions">
      <button class="pcard-action" type="button" data-wish="${esc(item.id)}" aria-pressed="false" aria-label="Save ${name} to wishlist">${icon("heart")}</button>
      <button class="pcard-action" type="button" data-compare="${esc(item.id)}" aria-pressed="false" aria-label="Compare ${name}">${icon("scale")}</button>
    </div>
    <div class="pcard-body">
      ${item.brand_name ? `<p class="eyebrow">${esc(item.brand_name)}</p>` : ""}
      <h3 class="pcard-name"><a href="${url}">${name}</a></h3>
      ${ratingHtml(item)}
      <div class="pcard-foot">
        <p class="pcard-price">${item.has_variants ? '<span class="small muted">From</span> ' : ""}${money(item.price, item.compare_at_price ? "price-sale" : "")}${item.compare_at_price ? ` <span class="sr-only">was</span> ${money(item.compare_at_price, "price-was")}` : ""}</p>
        ${action}
      </div>
    </div>
  </article>`;
}

export function emptyState({ mark = "box", title, text = "", actionHref, actionLabel }) {
  return `<div class="empty"><span class="empty-mark">${icon(mark, "icon-lg")}</span><h2>${esc(title)}</h2>${text ? `<p>${esc(text)}</p>` : ""}${
    actionHref ? `<a class="btn" href="${safeUrl(actionHref)}">${esc(actionLabel)}</a>` : ""}</div>`;
}

export function errorState(message, retryLabel = "Try again") {
  return `<div class="empty"><span class="empty-mark">${icon("alert", "icon-lg")}</span><h2>That didn't load</h2><p>${esc(message)}</p><button class="btn btn-outline" type="button" data-retry>${esc(retryLabel)}</button></div>`;
}

export function toast(message, { type = "ok", actionHref, actionLabel, duration = 4200 } = {}) {
  const host = $("[data-toasts]");
  if (!host) return;
  const el = document.createElement("div");
  el.className = "toast" + (type === "error" ? " is-error" : "");
  el.innerHTML = `${icon(type === "error" ? "alert" : "check")}<span>${esc(message)}</span>${
    actionHref ? `<a href="${safeUrl(actionHref)}">${esc(actionLabel)}</a>` : ""}`;
  host.append(el);
  while (host.children.length > 3) host.firstElementChild.remove();
  setTimeout(() => { el.classList.add("is-leaving"); setTimeout(() => el.remove(), 220); }, duration);
}

/** A real modal question (focus-trapped, Esc cancels). Resolves true/false. */
export function confirmDialog({ title, body = "", confirmLabel = "Confirm", cancelLabel = "Cancel", danger = false }) {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.className = "dialog";
    dialog.innerHTML = `<div class="dialog-head"><h2>${esc(title)}</h2></div>
      <div class="dialog-body">${esc(body)}</div>
      <form method="dialog" class="dialog-foot">
        <button class="btn btn-outline" value="cancel">${esc(cancelLabel)}</button>
        <button class="btn ${danger ? "btn-danger" : ""}" value="ok">${esc(confirmLabel)}</button>
      </form>`;
    document.body.append(dialog);
    dialog.addEventListener("close", () => { resolve(dialog.returnValue === "ok"); dialog.remove(); });
    dialog.showModal();
  });
}

export function setLoading(button, loading) {
  if (!button) return;
  button.classList.toggle("is-loading", loading);
  button.disabled = loading;
  if (loading) button.setAttribute("aria-busy", "true"); else button.removeAttribute("aria-busy");
}

/** Shows the API's per-field messages beside the fields they belong to,
 *  and returns any that have no field on this form. */
export function showFieldErrors(form, errors = {}) {
  $$("[data-error-for]", form).forEach((el) => { el.textContent = ""; el.hidden = true; });
  $$("[aria-invalid]", form).forEach((el) => el.removeAttribute("aria-invalid"));
  const leftover = [];
  let first = null;
  for (const [name, messages] of Object.entries(errors)) {
    const text = Array.isArray(messages) ? messages[0] : String(messages);
    const slot = form.querySelector(`[data-error-for="${CSS.escape(name)}"]`);
    const field = form.elements[name];
    if (slot) {
      slot.textContent = text; slot.hidden = false;
      if (field && field.setAttribute) { field.setAttribute("aria-invalid", "true"); first = first || field; }
    } else leftover.push(text);
  }
  if (first && first.focus) first.focus();
  return leftover;
}

export function formNotice(form, message, type = "danger") {
  const slot = $("[data-form-notice]", form);
  if (!slot) return;
  slot.hidden = !message;
  slot.className = `notice notice-${type}`;
  slot.innerHTML = message ? `${icon(type === "ok" ? "check" : type === "info" ? "info" : "alert")}<span>${esc(message)}</span>` : "";
}

export function pageData() {
  const el = document.getElementById("page-data");
  try { return el ? JSON.parse(el.textContent) : {}; } catch { return {}; }
}

export const store = {
  get(key, fallback) { try { const raw = localStorage.getItem(key); return raw === null ? fallback : JSON.parse(raw); } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem(key, JSON.stringify(value)); } catch { /* private mode: keep working without persistence */ } },
  remove(key) { try { localStorage.removeItem(key); } catch { /* nothing to do */ } },
};

export function debounce(fn, wait) {
  let timer;
  return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), wait); };
}

/** Subtotal, promo, delivery and total rows from a server quote. */
export function summaryRows(q) {
  return `<dl class="dl">
    <dt>Subtotal (${plural(q.item_count, "item")})</dt><dd>${money(q.subtotal)}</dd>
    ${q.discount ? `<dt>Promo ${esc(q.coupon.code)}</dt><dd class="price-sale">−${money(q.discount)}</dd>` : ""}
    <dt>Delivery</dt><dd>${q.shipping ? money(q.shipping) : "Free"}</dd>
    <dt class="total">Total</dt><dd class="total">${money(q.total)}</dd></dl>`;
}
