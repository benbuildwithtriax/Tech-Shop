// Shared pieces for every admin screen: page header, tables, paging,
// URL-backed filters and a small form-dialog builder.
import { ApiError } from "../lib/api.js";
import { $, $$, esc, icon, setLoading, showFieldErrors, toast } from "../lib/ui.js";

export const ctx = { user: null, readOnly: false, root: null };

/** Attributes for any control that changes data. The read-only demo
 *  viewer gets it disabled with an explanation (the API refuses anyway). */
export const write = () => (ctx.readOnly ? 'data-write disabled title="Disabled for the read-only demo viewer"' : "data-write");

export function pageTop({ title, text = "", actions = "", back }) {
  return `<header class="page-top"><div>${back ? `<a class="back-link" href="${esc(back[1])}">${icon("chevron-left", "icon-sm")}${esc(back[0])}</a>` : ""}<h1>${esc(title)}</h1>${text ? `<p>${esc(text)}</p>` : ""}</div><div class="page-actions">${actions}</div></header>`;
}

/** columns: [{label, cell: row => html, cls}] */
export function table(columns, rows, { empty = "Nothing to show yet." } = {}) {
  if (!rows.length) return `<div class="empty"><p>${esc(empty)}</p></div>`;
  return `<div class="table-wrap"><table class="table"><thead><tr>${columns.map((c) => `<th scope="col" class="${c.cls || ""}">${esc(c.label)}</th>`).join("")}</tr></thead>
    <tbody>${rows.map((row) => `<tr>${columns.map((c) => `<td class="${c.cls || ""}">${c.cell(row)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
}

export function pager(meta) {
  if (!meta || meta.total_pages <= 1) return meta ? `<div class="pager"><span>${meta.total} result${meta.total === 1 ? "" : "s"}</span></div>` : "";
  return `<div class="pager"><span>Page ${meta.page} of ${meta.total_pages} · ${meta.total} results</span><div class="row">
    <button class="btn btn-outline btn-sm" type="button" data-goto="${meta.page - 1}" ${meta.page <= 1 ? "disabled" : ""}>Previous</button>
    <button class="btn btn-outline btn-sm" type="button" data-goto="${meta.page + 1}" ${meta.page >= meta.total_pages ? "disabled" : ""}>Next</button></div></div>`;
}

/** Filters live in the address bar, so a filtered list can be bookmarked and Back works. */
export const query = {
  get: (key, fallback = "") => new URLSearchParams(location.search).get(key) ?? fallback,
  all: () => Object.fromEntries(new URLSearchParams(location.search)),
  set(changes) {
    const params = new URLSearchParams(location.search);
    for (const [key, value] of Object.entries(changes)) { if (value === "" || value == null) params.delete(key); else params.set(key, value); }
    if (!("page" in changes)) params.delete("page");
    const qs = params.toString();
    history.replaceState(null, "", location.pathname + (qs ? "?" + qs : ""));
  },
  string(extra = {}) { const p = new URLSearchParams({ ...this.all(), ...extra }); return p.toString(); },
};

export function failure(root, error, retry) {
  root.innerHTML = `<div class="empty"><span class="empty-mark">${icon("alert", "icon-lg")}</span><h2>${error instanceof ApiError && error.status === 404 ? "Not found" : "That didn't load"}</h2><p>${esc(error.message)}</p><button class="btn btn-outline" type="button" data-retry>Try again</button></div>`;
  $("[data-retry]", root).addEventListener("click", retry);
}

export function reportError(error) {
  toast(error.code === "demo_read_only" ? "The read-only demo viewer can't change anything." : error.message, { type: "error" });
}

/** fields: [{name, label, type, options, required, hint, attrs, span}] -> resolves with the saved result or null. */
export function formDialog({ title, fields, values = {}, submitLabel = "Save", intro = "", wide = false, onSubmit }) {
  return new Promise((resolve) => {
    const dialog = document.createElement("dialog");
    dialog.className = "dialog" + (wide ? " dialog-wide" : "");
    const control = (f) => {
      const id = "dlg-" + f.name, value = values[f.name] ?? f.default ?? "";
      const common = `id="${id}" name="${f.name}" ${f.required ? "required" : ""} ${f.attrs || ""}`;
      if (f.type === "checkbox") return `<label class="switch ${f.span ? "span-2" : ""}"><span>${esc(f.label)}${f.hint ? `<br><span class="small muted">${esc(f.hint)}</span>` : ""}</span><input type="checkbox" name="${f.name}" ${value ? "checked" : ""}></label>`;
      const inner = f.type === "select" ? `<select class="select" ${common}>${f.options.map(([v, l]) => `<option value="${esc(v)}" ${String(v) === String(value) ? "selected" : ""}>${esc(l)}</option>`).join("")}</select>`
        : f.type === "textarea" ? `<textarea class="textarea" ${common}>${esc(value)}</textarea>`
        : `<input class="input" type="${f.type || "text"}" value="${esc(value)}" ${common}>`;
      return `<div class="field ${f.span ? "span-2" : ""}"><label for="${id}">${esc(f.label)}${f.required ? "" : ' <span class="muted">(optional)</span>'}</label>${inner}${f.hint ? `<span class="hint">${esc(f.hint)}</span>` : ""}<span class="error" data-error-for="${f.name}" hidden></span></div>`;
    };
    dialog.innerHTML = `<div class="dialog-head"><h2>${esc(title)}</h2><button class="icon-btn" type="button" data-cancel aria-label="Close">${icon("close")}</button></div>
      <form class="dialog-body stack" novalidate>${intro ? `<p class="small muted">${esc(intro)}</p>` : ""}<div class="form-grid">${fields.map(control).join("")}</div>
        <div data-form-notice hidden></div>
        <div class="dialog-foot"><button class="btn btn-outline" type="button" data-cancel>Cancel</button><button class="btn" type="submit">${esc(submitLabel)}</button></div></form>`;
    document.body.append(dialog);
    const form = $("form", dialog);
    let result = null;
    dialog.addEventListener("close", () => { dialog.remove(); resolve(result); });
    $$("[data-cancel]", dialog).forEach((b) => b.addEventListener("click", () => dialog.close()));
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const data = {};
      for (const f of fields) {
        const el = form.elements[f.name];
        if (f.type === "checkbox") data[f.name] = el.checked;
        else if (f.type === "number") data[f.name] = el.value.trim() === "" ? null : Number(el.value);
        else data[f.name] = el.value.trim();
      }
      const missing = {};
      fields.forEach((f) => { if (f.required && (data[f.name] === "" || data[f.name] === null)) missing[f.name] = ["This field is required."]; });
      if (Object.keys(missing).length) { showFieldErrors(form, missing); return; }
      const button = $("button[type=submit]", form);
      setLoading(button, true);
      try { result = (await onSubmit(data)) ?? true; dialog.close(); }
      catch (error) {
        const rest = showFieldErrors(form, error.errors || {});
        const notice = $("[data-form-notice]", form);
        const message = error.code === "demo_read_only" ? "The read-only demo viewer can't change anything." : rest[0] || (Object.keys(error.errors || {}).length ? "" : error.message);
        notice.hidden = !message; notice.className = "notice notice-danger";
        notice.innerHTML = message ? `${icon("alert")}<span>${esc(message)}</span>` : "";
      } finally { setLoading(button, false); }
    });
    dialog.showModal();
  });
}

export function downloadCsv(filename, header, rows) {
  // A leading =, +, - or @ would run as a formula in a spreadsheet; prefix those cells so they stay text.
  const cell = (v) => { let s = String(v ?? ""); if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s; };
  const text = [header, ...rows].map((r) => r.map(cell).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["\ufeff" + text], { type: "text/csv;charset=utf-8" }));
  const a = document.createElement("a"); a.href = url; a.download = filename; document.body.append(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export const compactNaira = (n) => {
  const v = Math.abs(n);
  const fmt = (x, s) => "₦" + (x >= 100 ? Math.round(x) : x.toFixed(1).replace(/\.0$/, "")) + s;
  return v >= 1e9 ? fmt(n / 1e9, "B") : v >= 1e6 ? fmt(n / 1e6, "M") : v >= 1e4 ? fmt(n / 1e3, "K") : "₦" + Math.round(n).toLocaleString("en-NG");
};
