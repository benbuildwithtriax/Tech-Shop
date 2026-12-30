import { api } from "../lib/api.js";
import { confirmDialog, esc, formatDate, icon, naira, toast } from "../lib/ui.js";
import { failure, formDialog, pageTop, reportError, table, write } from "./core.js";

const localInput = (iso) => { if (!iso) return ""; const d = new Date(iso); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };

export default async function promotions(root) {
  let coupons;
  try { coupons = await api.get("/api/admin/coupons"); } catch (error) { failure(root, error, () => promotions(root)); return; }
  const w = write();
  const state = (c) => (!c.is_active ? '<span class="badge">Switched off</span>' : c.is_expired ? '<span class="badge badge-danger">Expired</span>' : c.max_uses && c.used_count >= c.max_uses ? '<span class="badge badge-warn">Used up</span>' : '<span class="badge badge-ok">Active</span>');
  root.innerHTML = `${pageTop({ title: "Promo codes", text: "Codes customers enter in the cart. Each use is counted when an order is placed and returned if that order is never paid.",
      actions: `<button class="btn" type="button" data-new ${w}>${icon("plus", "icon-sm")}New promo code</button>` })}
    <section class="panel"><div class="panel-body flush">${table([
      { label: "Code", cell: (c) => `<strong class="mono">${esc(c.code)}</strong>${c.description ? `<br><span class="small muted">${esc(c.description)}</span>` : ""}` },
      { label: "Discount", cell: (c) => (c.kind === "percent" ? `${c.value}% off` : `${naira(c.value)} off`), cls: "nowrap" },
      { label: "Minimum spend", cell: (c) => (c.min_subtotal ? naira(c.min_subtotal) : "None"), cls: "nowrap" },
      { label: "Used", cell: (c) => `<span class="num">${c.used_count}${c.max_uses ? ` / ${c.max_uses}` : ""}</span>`, cls: "right" },
      { label: "Expires", cell: (c) => (c.expires_at ? formatDate(c.expires_at) : "Never"), cls: "nowrap" },
      { label: "Status", cell: state },
      { label: "", cell: (c) => `<div class="actions"><button class="btn btn-ghost btn-sm" type="button" data-edit="${c.id}" ${w}>Edit</button><button class="btn btn-ghost btn-sm" type="button" data-delete="${c.id}" ${w}>Delete</button></div>`, cls: "right" },
    ], coupons, { empty: "No promo codes yet." })}</div></section>`;

  const edit = async (row) => {
    const saved = await formDialog({ title: row ? `Edit ${row.code}` : "New promo code", wide: true, submitLabel: row ? "Save changes" : "Create code",
      values: row ? { ...row, expires_at: localInput(row.expires_at), max_uses: row.max_uses ?? "", min_subtotal: row.min_subtotal || "" } : { kind: "percent", is_active: true },
      fields: [
        { name: "code", label: "Code", required: true, attrs: 'maxlength="40" placeholder="e.g. SPRING15"', hint: "Letters, numbers, dashes. Shown to customers in capitals." },
        { name: "description", label: "Description", attrs: 'maxlength="200" placeholder="Shown when the code is applied"' },
        { name: "kind", label: "Type", type: "select", required: true, options: [["percent", "Percentage off"], ["fixed", "Fixed amount off (₦)"]] },
        { name: "value", label: "Value", type: "number", required: true, attrs: 'min="1" step="1"', hint: "A percentage (1–100) or an amount in naira." },
        { name: "min_subtotal", label: "Minimum spend (₦)", type: "number", attrs: 'min="0" step="1"' },
        { name: "max_uses", label: "Total uses allowed", type: "number", attrs: 'min="1" step="1"', hint: "Leave blank for unlimited." },
        { name: "expires_at", label: "Expires", type: "datetime-local", span: true },
        { name: "is_active", label: "Active", type: "checkbox", span: true, hint: "Switch off to pause the code without deleting it." }],
      onSubmit: (d) => {
        const body = { code: d.code, description: d.description || null, kind: d.kind, value: d.value, min_subtotal: d.min_subtotal || 0, max_uses: d.max_uses || null, expires_at: d.expires_at ? new Date(d.expires_at).toISOString() : null, is_active: d.is_active };
        return row ? api.put(`/api/admin/coupons/${row.id}`, body) : api.post("/api/admin/coupons", body);
      } });
    if (saved) { toast("Promo code saved."); promotions(root); }
  };
  root.onclick = async (event) => {
    if (event.target.closest("[data-new]")) { edit(); return; }
    const e = event.target.closest("[data-edit]"); if (e) { edit(coupons.find((c) => c.id === Number(e.dataset.edit))); return; }
    const del = event.target.closest("[data-delete]");
    if (!del) return;
    const row = coupons.find((c) => c.id === Number(del.dataset.delete));
    if (!(await confirmDialog({ title: `Delete ${row.code}?`, body: "Customers will no longer be able to use it. Past orders keep their discount.", confirmLabel: "Delete code", danger: true }))) return;
    try { await api.del(`/api/admin/coupons/${row.id}`); toast(`${row.code} deleted.`); promotions(root); } catch (error) { reportError(error); }
  };
}
