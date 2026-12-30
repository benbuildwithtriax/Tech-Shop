// Create or edit a product: details, price and sale price, specs,
// options (which carry the stock), pictures, and archive/restore.
import { api } from "../lib/api.js";
import { $, $$, confirmDialog, esc, icon, safeUrl, setLoading, showFieldErrors, toast } from "../lib/ui.js";
import { ctx, failure, pageTop, reportError, write } from "./core.js";

export default async function editor(root, { record }) {
  const isNew = record === "new";
  let item, categories, brands;
  try {
    [categories, brands, item] = await Promise.all([api.get("/api/categories"), api.get("/api/brands"),
      isNew ? Promise.resolve({ name: "", description: "", details: "", price: "", compare_at_price: null, stock: 0, sku: "", specs: [], variants: [], images: [], is_featured: false, is_active: true, uploads_available: true }) : api.get(`/api/admin/items/${record}`)]);
  } catch (error) { failure(root, error, () => editor(root, { record })); return; }

  const w = write();
  const opts = (rows, selected) => `<option value="">None</option>${rows.map((r) => `<option value="${r.id}" ${r.id === selected ? "selected" : ""}>${esc(r.name)}</option>`).join("")}`;
  const specRow = (s = {}) => `<div class="row-edit spec" data-spec><input class="input input-sm" placeholder="e.g. Battery" aria-label="Specification name" maxlength="60" value="${esc(s.label || "")}"><input class="input input-sm" placeholder="e.g. 5,000 mAh" aria-label="Specification value" maxlength="200" value="${esc(s.value || "")}"><button class="icon-btn" type="button" data-remove-row aria-label="Remove specification" ${w}>${icon("trash", "icon-sm")}</button></div>`;
  const variantRow = (v = {}) => `<div class="row-edit variant" data-variant="${esc(v.id || "")}"><input class="input input-sm" placeholder="e.g. 256 GB" aria-label="Option name" maxlength="80" value="${esc(v.name || "")}"><input class="input input-sm mono" placeholder="SKU" aria-label="Option SKU" maxlength="60" value="${esc(v.sku || "")}"><input class="input input-sm mono" type="number" min="1" placeholder="Same as product" aria-label="Option price in naira (blank uses the product price)" value="${esc(v.price_override ?? "")}"><input class="input input-sm mono" type="number" min="0" aria-label="Option stock" value="${esc(v.stock ?? 0)}"><button class="icon-btn" type="button" data-remove-row aria-label="Remove option" ${w}>${icon("trash", "icon-sm")}</button></div>`;

  function render() {
    const hasVariants = item.variants.length > 0;
    root.innerHTML = `${pageTop({ title: isNew ? "New product" : item.name, back: ["Products", "/admin/products"],
        text: isNew ? "Save the details first, then add pictures and options." : `${item.is_active ? "Live in the shop" : "Archived: hidden from the shop"}${item.sku ? " · SKU " + item.sku : ""}`,
        actions: isNew ? "" : `${item.is_active ? `<a class="btn btn-outline btn-sm" href="${safeUrl(item.url)}" target="_blank" rel="noopener">${icon("external", "icon-sm")}View in shop</a><button class="btn btn-danger btn-sm" type="button" data-archive ${w}>Archive</button>` : `<button class="btn btn-sm" type="button" data-restore ${w}>Restore to shop</button>`}` })}
      <div class="editor">
        <div class="stack-lg">
          <form class="panel" data-details novalidate><div class="panel-head"><h2>Details</h2></div><div class="panel-body stack">
            <div data-form-notice hidden></div>
            <div class="field"><label for="name">Name</label><input class="input" id="name" name="name" required maxlength="150" value="${esc(item.name)}"><span class="error" data-error-for="name" hidden></span></div>
            <div class="field"><label for="description">Short description <span class="muted">(shown under the name and in search results)</span></label><textarea class="textarea" id="description" name="description" maxlength="500">${esc(item.description || "")}</textarea><span class="error" data-error-for="description" hidden></span></div>
            <div class="field"><label for="details">Overview <span class="muted">(longer text; blank lines start new paragraphs)</span></label><textarea class="textarea" id="details" name="details" rows="6">${esc(item.details || "")}</textarea><span class="error" data-error-for="details" hidden></span></div>
            <div class="form-grid">
              <div class="field"><label for="price">Price (₦)</label><input class="input mono" id="price" name="price" type="number" min="1" step="1" required value="${esc(item.price)}"><span class="error" data-error-for="price" hidden></span></div>
              <div class="field"><label for="compare_at_price">Usual price (₦) <span class="muted">(optional)</span></label><input class="input mono" id="compare_at_price" name="compare_at_price" type="number" min="1" step="1" value="${esc(item.compare_at_price ?? "")}"><span class="hint">Set higher than the price to show the product as on sale.</span><span class="error" data-error-for="compare_at_price" hidden></span></div>
              <div class="field"><label for="category_id">Category</label><select class="select" id="category_id" name="category_id">${opts(categories, item.category_id)}</select><span class="error" data-error-for="category_id" hidden></span></div>
              <div class="field"><label for="brand_id">Brand</label><select class="select" id="brand_id" name="brand_id">${opts(brands, item.brand_id)}</select><span class="error" data-error-for="brand_id" hidden></span></div>
              <div class="field"><label for="sku">SKU <span class="muted">(optional)</span></label><input class="input mono" id="sku" name="sku" maxlength="60" value="${esc(item.sku || "")}"><span class="error" data-error-for="sku" hidden></span></div>
              <div class="field"><label for="stock">Stock</label><input class="input mono" id="stock" name="stock" type="number" min="0" step="1" value="${esc(item.stock)}" ${hasVariants ? "disabled" : ""}><span class="hint">${hasVariants ? "Stock is the total of the options below." : "Changes are recorded in the stock history."}</span><span class="error" data-error-for="stock" hidden></span></div>
            </div>
            <label class="switch"><span>Feature on the homepage<br><span class="small muted">Shown under “Editor’s picks” and first in the default sort.</span></span><input type="checkbox" name="is_featured" ${item.is_featured ? "checked" : ""}></label>
            <fieldset class="stack"><legend class="label">Specifications</legend><div class="rows" data-specs>${(item.specs || []).map(specRow).join("")}</div><div><button class="btn btn-outline btn-sm" type="button" data-add-spec ${w}>${icon("plus", "icon-sm")}Add specification</button></div></fieldset>
            <div><button class="btn" type="submit" ${w}>${isNew ? "Create product" : "Save changes"}</button></div>
          </div></form>
        </div>

        <div class="stack-lg">
          <section class="panel"><div class="panel-head"><h2>Pictures</h2><span class="muted">${isNew ? "" : `${item.images.length} of 8`}</span></div><div class="panel-body stack">
            ${isNew ? `<p class="muted small">Create the product to add pictures.</p>` : `
            ${item.images.length ? `<div class="images">${item.images.map((img, i) => `<div class="image-card" data-image="${img.id}"><img src="${safeUrl(img.image_url, "/static/img/placeholder.svg")}" alt="Picture ${i + 1}" width="120" height="120">${i === 0 ? '<span class="badge badge-ink">Cover</span>' : ""}
              <div class="image-tools"><button type="button" data-move="-1" aria-label="Move picture ${i + 1} earlier" ${i === 0 ? "disabled" : w}>${icon("chevron-left", "icon-sm")}</button><button type="button" data-move="1" aria-label="Move picture ${i + 1} later" ${i === item.images.length - 1 ? "disabled" : w}>${icon("chevron-right", "icon-sm")}</button><button type="button" data-delete-image aria-label="Delete picture ${i + 1}" ${w}>${icon("trash", "icon-sm")}</button></div></div>`).join("")}</div>` : `<p class="muted small">No pictures yet. The shop shows a placeholder until one is added.</p>`}
            ${item.uploads_available
              ? `<div><label class="btn btn-outline btn-sm ${ctx.readOnly ? "is-disabled" : ""}">${icon("image", "icon-sm")}Upload pictures<input class="sr-only" type="file" accept="image/png,image/jpeg,image/webp" multiple data-upload ${ctx.readOnly ? "disabled" : ""}></label><p class="hint small muted mt">PNG, JPEG or WebP, up to 4 MB each.</p></div>`
              : `<p class="notice notice-info">${icon("info")}<span>File uploads are switched off on this deployment because no file storage is configured. Add pictures by web address instead.</span></p>`}
            <form class="field" data-image-url novalidate><label for="image-url">Add by web address</label><div class="coupon-form"><input class="input input-sm" id="image-url" type="url" placeholder="https://…" maxlength="500"><button class="btn btn-outline btn-sm" type="submit" ${w}>Add</button></div></form>`}
          </div></section>

          <section class="panel"><div class="panel-head"><h2>Options</h2><span class="muted">sizes, colours, storage</span></div><div class="panel-body stack">
            ${isNew ? `<p class="muted small">Create the product to add options.</p>` : `
            <p class="small muted">Each option has its own stock, and can have its own price. Customers must choose one before adding to the cart. Leave empty for a product with no options.</p>
            <div class="rows" data-variants>${item.variants.length ? `<div class="row-edit variant row-head" aria-hidden="true"><span>Name</span><span>SKU</span><span>Price (₦)</span><span>Stock</span><span></span></div>` : ""}${item.variants.map(variantRow).join("")}</div>
            <div class="row row-wrap"><button class="btn btn-outline btn-sm" type="button" data-add-variant ${w}>${icon("plus", "icon-sm")}Add option</button><button class="btn btn-sm" type="button" data-save-variants ${w}>Save options</button></div>`}
          </div></section>
        </div>
      </div>`;
    if (ctx.readOnly) $$("input, textarea, select", root).forEach((el) => { el.disabled = true; });
  }
  render();

  const reload = async () => { item = await api.get(`/api/admin/items/${item.id}`); render(); };
  const guard = async (work) => { try { await work(); } catch (error) { reportError(error); } };

  root.addEventListener("submit", async (event) => {
    event.preventDefault();
    const form = event.target;
    if (form.matches("[data-details]")) {
      const f = form.elements, int = (v) => (v.value.trim() === "" ? null : Number(v.value));
      const body = { name: f.name.value.trim(), description: f.description.value.trim(), details: f.details.value.trim(), price: int(f.price), compare_at_price: int(f.compare_at_price),
        category_id: int(f.category_id), brand_id: int(f.brand_id), sku: f.sku.value.trim() || null, is_featured: f.is_featured.checked,
        specs: $$("[data-spec]", form).map((row) => { const [label, value] = $$("input", row).map((i) => i.value.trim()); return { label, value }; }).filter((s) => s.label && s.value) };
      if (!f.stock.disabled) body.stock = int(f.stock) ?? 0;
      const missing = {};
      if (!body.name) missing.name = ["Enter a product name."];
      if (!body.price || body.price < 1) missing.price = ["Enter a price of at least ₦1."];
      if (Object.keys(missing).length) { showFieldErrors(form, missing); return; }
      const button = $("button[type=submit]", form); setLoading(button, true);
      try {
        const result = isNew ? await api.post("/api/admin/items", body) : await api.put(`/api/admin/items/${item.id}`, body);
        if (isNew) { location.assign(`/admin/products/${result.item.id}`); return; }
        toast("Product saved."); await reload();
      } catch (error) {
        setLoading(button, false);
        const rest = showFieldErrors(form, error.errors || {});
        const notice = $("[data-form-notice]", form); const message = error.code === "demo_read_only" ? "The read-only demo viewer can't change anything." : rest[0] || (Object.keys(error.errors || {}).length ? "Check the highlighted fields." : error.message);
        notice.hidden = false; notice.className = "notice notice-danger"; notice.innerHTML = `${icon("alert")}<span>${esc(message)}</span>`;
        notice.scrollIntoView({ block: "center", behavior: "smooth" });
      }
    } else if (form.matches("[data-image-url]")) {
      const url = $("input", form).value.trim();
      if (!url) return;
      guard(async () => { await api.post(`/api/admin/items/${item.id}/images/url`, { url }); toast("Picture added."); await reload(); });
    }
  });

  root.addEventListener("change", (event) => {
    if (!event.target.matches("[data-upload]")) return;
    const files = [...event.target.files];
    if (!files.length) return;
    if (files.some((f) => f.size > 4 * 1024 * 1024)) { toast("Each picture must be smaller than 4 MB.", { type: "error" }); return; }
    const body = new FormData(); files.forEach((f) => body.append("images", f));
    guard(async () => { await api.upload(`/api/admin/items/${item.id}/images`, body); toast(files.length === 1 ? "Picture uploaded." : `${files.length} pictures uploaded.`); await reload(); });
  });

  root.addEventListener("click", async (event) => {
    const t = event.target;
    if (t.closest("[data-add-spec]")) { $("[data-specs]", root).insertAdjacentHTML("beforeend", specRow()); $("[data-specs] [data-spec]:last-child input", root).focus(); return; }
    if (t.closest("[data-add-variant]")) { $("[data-variants]", root).insertAdjacentHTML("beforeend", variantRow()); $("[data-variants] [data-variant]:last-child input", root).focus(); return; }
    if (t.closest("[data-remove-row]")) { t.closest(".row-edit").remove(); return; }
    if (t.closest("[data-save-variants]")) {
      const variants = $$("[data-variant]", root).map((row) => { const [name, sku, price, stock] = $$("input", row); return { id: row.dataset.variant ? Number(row.dataset.variant) : null, name: name.value.trim(), sku: sku.value.trim() || null, price: price.value.trim() === "" ? null : Number(price.value), stock: Number(stock.value) || 0 }; });
      if (variants.some((v) => !v.name)) { toast("Give every option a name, or remove the empty row.", { type: "error" }); return; }
      const removed = item.variants.length - variants.filter((v) => v.id).length;
      if (removed > 0 && !(await confirmDialog({ title: `Remove ${removed} option${removed === 1 ? "" : "s"}?`, body: "Removed options disappear from the shop. Past orders keep their record.", confirmLabel: "Save options" }))) return;
      const button = t.closest("button"); setLoading(button, true);
      await guard(async () => { await api.put(`/api/admin/items/${item.id}/variants`, { variants }); toast("Options saved."); await reload(); });
      setLoading(button, false); return;
    }
    const card = t.closest("[data-image]");
    if (card && t.closest("[data-move]")) {
      const ids = item.images.map((i) => i.id), from = ids.indexOf(Number(card.dataset.image)), to = from + Number(t.closest("[data-move]").dataset.move);
      if (to < 0 || to >= ids.length) return;
      [ids[from], ids[to]] = [ids[to], ids[from]];
      guard(async () => { await api.patch(`/api/admin/items/${item.id}/images/order`, { image_ids: ids }); await reload(); });
      return;
    }
    if (card && t.closest("[data-delete-image]")) {
      if (!(await confirmDialog({ title: "Delete this picture?", confirmLabel: "Delete picture", danger: true }))) return;
      guard(async () => { await api.del(`/api/admin/items/${item.id}/images/${card.dataset.image}`); toast("Picture deleted."); await reload(); });
      return;
    }
    if (t.closest("[data-archive]")) {
      if (!(await confirmDialog({ title: `Archive ${item.name}?`, body: "It will disappear from the shop, carts and wishlists. Past orders keep their record, and you can restore it later.", confirmLabel: "Archive product", danger: true }))) return;
      guard(async () => { await api.del(`/api/admin/items/${item.id}`); toast("Product archived."); location.assign("/admin/products?state=archived"); });
    }
    if (t.closest("[data-restore]")) guard(async () => { await api.post(`/api/admin/items/${item.id}/restore`); toast("Product restored to the shop."); await reload(); });
  });
}
