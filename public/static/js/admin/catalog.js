import { api } from "../lib/api.js";
import { $, confirmDialog, esc, icon, toast } from "../lib/ui.js";
import { failure, formDialog, pageTop, reportError, table, write } from "./core.js";

const KINDS = { categories: { one: "category", title: "Categories", path: "/category/" }, brands: { one: "brand", title: "Brands", path: "/brand/" } };

export default async function catalog(root) {
  let data;
  try { const [categories, brands] = await Promise.all([api.get("/api/categories"), api.get("/api/brands")]); data = { categories, brands }; }
  catch (error) { failure(root, error, () => catalog(root)); return; }
  const w = write();
  const section = (kind) => `<section class="panel"><div class="panel-head"><h2>${KINDS[kind].title}</h2><button class="btn btn-sm" type="button" data-new="${kind}" ${w}>${icon("plus", "icon-sm")}New ${KINDS[kind].one}</button></div><div class="panel-body flush">${table([
      { label: "Name", cell: (r) => `<strong>${esc(r.name)}</strong>${r.description ? `<br><span class="small muted">${esc(r.description)}</span>` : ""}` },
      { label: "Shop page", cell: (r) => (r.slug ? `<a class="link mono small" href="${KINDS[kind].path}${esc(r.slug)}" target="_blank" rel="noopener">${KINDS[kind].path}${esc(r.slug)}</a>` : "—") },
      { label: "", cell: (r) => `<div class="actions"><button class="btn btn-ghost btn-sm" type="button" data-edit="${kind}:${r.id}" ${w}>Edit</button><button class="btn btn-ghost btn-sm" type="button" data-delete="${kind}:${r.id}" ${w}>Delete</button></div>`, cls: "right" },
    ], data[kind], { empty: `No ${kind} yet.` })}</div></section>`;
  root.innerHTML = `${pageTop({ title: "Categories and brands", text: "How products are grouped in the shop's menus and filters. One that still has products can't be deleted." })}<div class="cols cols-even">${section("categories")}${section("brands")}</div>`;

  const edit = async (kind, row) => {
    const saved = await formDialog({ title: row ? `Edit ${KINDS[kind].one}` : `New ${KINDS[kind].one}`, values: row || {}, submitLabel: row ? "Save changes" : "Create",
      fields: [{ name: "name", label: "Name", required: true, span: true, attrs: 'maxlength="80"' }, { name: "description", label: "Description", type: "textarea", span: true, attrs: 'maxlength="300"', hint: "Shown at the top of its shop page and to search engines." }],
      onSubmit: (d) => { const body = { name: d.name, description: d.description || null }; return row ? api.put(`/api/admin/${kind}/${row.id}`, body) : api.post(`/api/admin/${kind}`, body); } });
    if (saved) { toast(`${KINDS[kind].one[0].toUpperCase() + KINDS[kind].one.slice(1)} saved.`); catalog(root); }
  };
  root.onclick = async (event) => {
    const fresh = event.target.closest("[data-new]"); if (fresh) { edit(fresh.dataset.new); return; }
    const editBtn = event.target.closest("[data-edit]");
    if (editBtn) { const [kind, id] = editBtn.dataset.edit.split(":"); edit(kind, data[kind].find((r) => r.id === Number(id))); return; }
    const del = event.target.closest("[data-delete]");
    if (!del) return;
    const [kind, id] = del.dataset.delete.split(":"), row = data[kind].find((r) => r.id === Number(id));
    if (!(await confirmDialog({ title: `Delete ${row.name}?`, body: `This removes the ${KINDS[kind].one} and its shop page.`, confirmLabel: "Delete", danger: true }))) return;
    try { await api.del(`/api/admin/${kind}/${id}`); toast(`${row.name} deleted.`); catalog(root); } catch (error) { reportError(error); }
  };
}
