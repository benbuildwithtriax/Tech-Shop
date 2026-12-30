// Product page: gallery and zoom, options, quantity, the sticky buy bar,
// "bought together", reviews, and recording the visit for "recently viewed".
import { api, ApiError } from "../lib/api.js";
import { productsByIds, recent } from "../lib/lists.js";
import { getUser, loginUrl } from "../lib/session.js";
import { $, $$, confirmDialog, esc, formatDate, icon, money, naira, pageData, plural, productCard, setLoading, showFieldErrors, stars, toast } from "../lib/ui.js";
import { addToCart, syncMarks } from "../app.js";

const product = pageData();

// ---------- gallery ----------
const main = $("[data-gallery-main]"), image = $("[data-gallery-image]"), thumbs = $$(".gallery-thumb");
function showImage(index) {
  const thumb = thumbs[index];
  if (!thumb || thumb.getAttribute("aria-selected") === "true") return;
  thumbs.forEach((t, i) => { t.setAttribute("aria-selected", String(i === index)); t.tabIndex = i === index ? 0 : -1; });
  main.classList.remove("is-zoomed"); main.classList.add("is-swapping");
  const next = new Image();
  next.onload = next.onerror = () => { image.src = thumb.dataset.src; main.classList.remove("is-swapping"); };
  next.src = thumb.dataset.src;
}
thumbs.forEach((thumb, index) => {
  thumb.tabIndex = index === 0 ? 0 : -1;
  thumb.addEventListener("click", () => showImage(index));
  thumb.addEventListener("keydown", (event) => {
    const move = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
    if (!move) return;
    event.preventDefault();
    const next = (index + move + thumbs.length) % thumbs.length;
    showImage(next); thumbs[next].focus();
  });
});
if (main) {
  const aim = (event) => {
    const box = main.getBoundingClientRect();
    main.style.setProperty("--zx", ((event.clientX - box.left) / box.width) * 100 + "%");
    main.style.setProperty("--zy", ((event.clientY - box.top) / box.height) * 100 + "%");
  };
  main.addEventListener("click", (event) => { aim(event); main.classList.toggle("is-zoomed"); });
  main.addEventListener("pointermove", (event) => { if (main.classList.contains("is-zoomed")) aim(event); });
  main.addEventListener("pointerleave", () => main.classList.remove("is-zoomed"));
}

// ---------- options, stock and quantity ----------
const form = $("[data-buy-form]");
const qtyInput = form.elements.quantity;
const addBtn = $("[data-add-btn]"), barBtn = $("[data-buybar-add]");
const stockLine = $("[data-stock-line]"), stockText = $("[data-stock-text]");
const variantInputs = $$('input[name="variant"]', form);
let stock = product.stock, unitPrice = product.price;

function setStock(count, chosen) {
  stock = count;
  const state = count <= 0 ? "out" : count <= product.low_stock ? "low" : "ok";
  stockLine.className = "stock-line " + state;
  stockText.textContent = count <= 0 ? "Sold out" : count <= product.low_stock ? `Only ${count} left` : "In stock";
  qtyInput.max = Math.max(count, 1);
  if (Number(qtyInput.value) > count) qtyInput.value = Math.max(count, 1);
  const label = count <= 0 ? "Sold out" : "Add to cart";
  [addBtn, barBtn].forEach((btn) => { btn.disabled = count <= 0; btn.textContent = label; });
  syncQty();
  if (chosen) $("[data-option-label]").textContent = chosen;
}
function syncQty() {
  const value = Number(qtyInput.value) || 1;
  $('[data-step="-1"]', form).disabled = value <= 1;
  $('[data-step="1"]', form).disabled = value >= stock;
}
function setPrice(amount) {
  unitPrice = amount;
  const was = product.compare_at_price && product.compare_at_price > amount ? product.compare_at_price : null;
  $("[data-price]").innerHTML = money(amount, was ? "price-sale" : "") + (was ? `<span class="sr-only">was</span>${money(was, "price-was")}<span class="badge badge-sale">Save ${naira(was - amount)}</span>` : "");
  $("[data-buybar-price]").innerHTML = money(amount);
  const self = $("[data-bundle-self-price]"); if (self) self.innerHTML = money(amount);
  updateBundle();
}
variantInputs.forEach((input) => input.addEventListener("change", () => {
  $("[data-option-error]").hidden = true;
  setPrice(Number(input.dataset.price));
  setStock(Number(input.dataset.stock), input.dataset.name);
}));
$$("[data-step]", form).forEach((btn) => btn.addEventListener("click", () => {
  qtyInput.value = Math.max(1, Math.min((Number(qtyInput.value) || 1) + Number(btn.dataset.step), Math.max(stock, 1)));
  syncQty();
}));
qtyInput.addEventListener("change", () => {
  qtyInput.value = Math.max(1, Math.min(parseInt(qtyInput.value, 10) || 1, Math.max(stock, 1)));
  syncQty();
});
syncQty();

function chosenVariant() {
  if (!product.has_variants) return { ok: true, id: null };
  const picked = variantInputs.find((input) => input.checked);
  if (picked) return { ok: true, id: Number(picked.value) };
  const error = $("[data-option-error]");
  error.hidden = false;
  (variantInputs.find((input) => !input.disabled) || variantInputs[0]).focus();
  error.scrollIntoView({ block: "center", behavior: "smooth" });
  return { ok: false };
}
async function buy(button) {
  const variant = chosenVariant();
  if (!variant.ok) return;
  await addToCart(product.id, variant.id, Number(qtyInput.value) || 1, button);
}
form.addEventListener("submit", (event) => { event.preventDefault(); buy(addBtn); });
barBtn.addEventListener("click", () => buy(barBtn));

// With one option in stock there is nothing to choose: select it.
const available = variantInputs.filter((input) => !input.disabled);
if (available.length === 1) { available[0].checked = true; available[0].dispatchEvent(new Event("change")); }

// ---------- sticky buy bar (shown once the main button scrolls away) ----------
const bar = $("[data-buybar]");
if (bar && "IntersectionObserver" in window) {
  new IntersectionObserver(([entry]) => {
    const show = !entry.isIntersecting && entry.boundingClientRect.top < 0;
    bar.classList.toggle("is-visible", show);
    bar.setAttribute("aria-hidden", String(!show));
    barBtn.tabIndex = show ? 0 : -1;
  }).observe(addBtn);
}

// ---------- frequently bought together ----------
function updateBundle() {
  const section = $("[data-bundle]");
  if (!section) return;
  const picked = $$("[data-bundle-item]:checked", section);
  $("[data-bundle-total]", section).innerHTML = money(unitPrice + picked.reduce((sum, box) => sum + Number(box.dataset.price), 0));
  $("[data-bundle-count]", section).textContent = picked.length + 1;
}
const bundle = $("[data-bundle]");
if (bundle) {
  updateBundle();
  bundle.addEventListener("change", updateBundle);
  $("[data-bundle-add]", bundle).addEventListener("click", async (event) => {
    const variant = chosenVariant();
    if (!variant.ok) return;
    const button = event.currentTarget;
    const others = $$("[data-bundle-item]:checked", bundle).map((box) => Number(box.dataset.bundleItem));
    if (!(await addToCart(product.id, variant.id, 1, button))) return;
    // Companion products with options of their own need a choice; send those to their page instead of guessing.
    let details = [];
    try { details = await productsByIds(others); } catch { /* fall through with what we have */ }
    const skipped = [];
    for (const item of details) {
      if (item.has_variants || item.stock <= 0) { skipped.push(item.name); continue; }
      await addToCart(item.id, null, 1, button);
    }
    if (skipped.length) toast(`${skipped.join(", ")} ${skipped.length === 1 ? "has" : "have"} options to choose — open ${skipped.length === 1 ? "its" : "their"} page to add.`, { type: "error", duration: 7000 });
  });
}

// ---------- recently viewed ----------
(async () => {
  const earlier = recent.ids().filter((id) => id !== product.id);
  recent.push(product.id);
  if (!earlier.length) return;
  try {
    const items = await productsByIds(earlier.slice(0, 8));
    if (!items.length) return;
    const section = $("[data-recent]");
    $("[data-recent-list]", section).innerHTML = items.map(productCard).join("");
    section.hidden = false; syncMarks(section);
  } catch { /* optional section */ }
})();

// ---------- reviews ----------
const reviews = $("[data-reviews]");
const list = $("[data-review-list]"), pages = $("[data-review-pages]"), sortSelect = $("[data-review-sort]");
let me = null, reviewPage = 1, mine = null;

function reviewHtml(r) {
  const own = me && r.user_id === me.id;
  return `<article class="review" data-review="${esc(r.id)}">
    <div class="review-meta">${stars(r.rating)}<span class="sr-only">${esc(r.rating)} out of 5</span><strong>${esc(r.reviewer)}</strong>${own ? '<span class="badge">Your review</span>' : ""}<span>${formatDate(r.created_at)}${r.updated_at && r.updated_at !== r.created_at ? " · edited" : ""}</span></div>
    ${r.comment ? `<p>${esc(r.comment)}</p>` : ""}
    <div class="review-actions">
      <button class="btn btn-ghost btn-sm" type="button" data-like aria-pressed="${r.liked_by_me ? "true" : "false"}" aria-label="Mark this review as helpful">${icon("thumb", "icon-sm")}Helpful<span class="mono" data-like-count>${r.like_count ? ` ${esc(r.like_count)}` : ""}</span></button>
      ${own ? `<button class="btn btn-ghost btn-sm" type="button" data-review-edit>${icon("edit", "icon-sm")}Edit</button><button class="btn btn-ghost btn-sm" type="button" data-review-delete>${icon("trash", "icon-sm")}Delete</button>` : ""}
    </div></article>`;
}

async function loadReviews() {
  let data;
  try { data = await api.get(`/api/items/${product.id}/reviews?page=${reviewPage}&sort=${encodeURIComponent(sortSelect.value)}`); }
  catch (error) {
    list.innerHTML = `<div class="notice notice-danger">${icon("alert")}<span>Reviews couldn't be loaded. <button class="link" type="button" data-review-retry>Try again</button></span></div>`;
    return;
  }
  mine = me ? data.reviews.find((r) => r.user_id === me.id) || mine : null;
  $("[data-review-toolbar]").hidden = !data.total;
  $("[data-review-count]").textContent = data.total ? `${plural(data.total, "review")}, average ${data.rating_avg} out of 5` : "";
  list.innerHTML = data.total ? data.reviews.map(reviewHtml).join("") : "";
  pages.hidden = data.total_pages <= 1;
  pages.innerHTML = data.total_pages > 1
    ? `<button type="button" data-review-page="${data.page - 1}" ${data.page <= 1 ? "disabled" : ""} aria-label="Previous reviews">${icon("chevron-left", "icon-sm")}</button><span>${data.page} / ${data.total_pages}</span><button type="button" data-review-page="${data.page + 1}" ${data.page >= data.total_pages ? "disabled" : ""} aria-label="More reviews">${icon("chevron-right", "icon-sm")}</button>`
    : "";
}

function openReviewForm(existing) {
  const dialog = document.createElement("dialog");
  dialog.className = "dialog";
  const rating = existing ? existing.rating : 0;
  dialog.innerHTML = `<div class="dialog-head"><h2>${existing ? "Edit your review" : "Write a review"}</h2><button class="icon-btn" type="button" data-cancel aria-label="Close">${icon("close")}</button></div>
    <form class="dialog-body stack" novalidate>
      <p class="small muted">${esc(product.name)}</p>
      <fieldset class="field"><legend class="label">Your rating</legend>
        <div class="star-input">${[5, 4, 3, 2, 1].map((n) => `<input type="radio" name="rating" id="rate-${n}" value="${n}" ${n === rating ? "checked" : ""}><label for="rate-${n}"><span class="sr-only">${n} star${n === 1 ? "" : "s"}</span>${icon("star")}</label>`).join("")}</div>
        <span class="error" data-error-for="rating" hidden></span></fieldset>
      <div class="field"><label for="review-comment">Your review <span class="muted">(optional)</span></label>
        <textarea class="textarea" id="review-comment" name="comment" maxlength="2000" placeholder="What did you like or dislike? How do you use it?">${esc(existing ? existing.comment || "" : "")}</textarea>
        <span class="error" data-error-for="comment" hidden></span></div>
      <div data-form-notice hidden></div>
      <div class="dialog-foot"><button class="btn btn-outline" type="button" data-cancel>Cancel</button><button class="btn" type="submit">${existing ? "Save changes" : "Post review"}</button></div>
    </form>`;
  document.body.append(dialog);
  const formEl = $("form", dialog);
  dialog.addEventListener("close", () => dialog.remove());
  $$("[data-cancel]", dialog).forEach((b) => b.addEventListener("click", () => dialog.close()));
  formEl.addEventListener("submit", async (event) => {
    event.preventDefault();
    const picked = formEl.elements.rating.value;
    if (!picked) { showFieldErrors(formEl, { rating: ["Choose a star rating."] }); return; }
    const body = { rating: Number(picked), comment: formEl.elements.comment.value.trim() };
    const submit = $("button[type=submit]", formEl);
    setLoading(submit, true);
    try {
      if (existing) await api.put(`/api/reviews/${existing.id}`, body); else await api.post(`/api/items/${product.id}/reviews`, body);
      dialog.close();
      toast(existing ? "Review updated." : "Thanks — your review is posted.");
      reviewPage = 1; await loadReviews();
    } catch (error) {
      const rest = showFieldErrors(formEl, error.errors);
      const notice = $("[data-form-notice]", formEl);
      notice.hidden = false; notice.className = "notice notice-danger";
      notice.innerHTML = `${icon("alert")}<span>${esc(rest[0] || error.message)}</span>`;
    } finally { setLoading(submit, false); }
  });
  dialog.showModal();
}

reviews.addEventListener("click", async (event) => {
  if (event.target.closest("[data-review-retry]")) { loadReviews(); return; }
  const pageBtn = event.target.closest("[data-review-page]");
  if (pageBtn) { reviewPage = Number(pageBtn.dataset.reviewPage); await loadReviews(); list.scrollIntoView({ block: "start", behavior: "smooth" }); return; }

  if (event.target.closest("[data-review-write]")) {
    if (!me) { location.assign(loginUrl(location.pathname + "#reviews")); return; }
    openReviewForm(mine); return;
  }
  const row = event.target.closest("[data-review]");
  if (!row) return;
  const id = row.dataset.review;
  const like = event.target.closest("[data-like]");
  if (like) {
    if (!me) { toast("Sign in to mark reviews as helpful.", { actionHref: loginUrl(location.pathname + "#reviews"), actionLabel: "Sign in" }); return; }
    const liked = like.getAttribute("aria-pressed") === "true";
    try {
      const result = liked ? await api.del(`/api/reviews/${id}/like`) : await api.post(`/api/reviews/${id}/like`);
      like.setAttribute("aria-pressed", String(result.liked_by_me));
      $("[data-like-count]", like).textContent = result.like_count ? ` ${result.like_count}` : "";
    } catch (error) { toast(error.message, { type: "error" }); }
    return;
  }
  if (event.target.closest("[data-review-edit]")) { openReviewForm(mine); return; }
  if (event.target.closest("[data-review-delete]")) {
    if (!(await confirmDialog({ title: "Delete your review?", body: "This can't be undone.", confirmLabel: "Delete review", danger: true }))) return;
    try { await api.del(`/api/reviews/${id}`); mine = null; toast("Review deleted."); await loadReviews(); }
    catch (error) { toast(error.message, { type: "error" }); }
  }
});
sortSelect.addEventListener("change", () => { reviewPage = 1; loadReviews(); });

(async () => {
  try { me = await getUser(); } catch { me = null; }
  const cta = $("[data-review-cta]");
  if (!me) cta.innerHTML = `<a class="btn btn-outline" href="${loginUrl(location.pathname + "#reviews")}">Sign in to write a review</a><p class="small muted mt">Reviews are open to customers who have bought this product.</p>`;
  else if (me.role === "demo") cta.innerHTML = `<p class="small muted">The demo viewer can read reviews but not post them.</p>`;
  else cta.insertAdjacentHTML("beforeend", `<p class="small muted mt">Reviews are open to customers who have bought this product.</p>`);
  await loadReviews();
  if (mine) { const btn = $("[data-review-write]"); if (btn) btn.textContent = "Edit your review"; }
})();
