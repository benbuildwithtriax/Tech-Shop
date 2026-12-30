// Wishlist (saved to the account), comparison and recently viewed
// (both kept in this browser).
import { api } from "./api.js";
import { getUser, loginUrl } from "./session.js";
import { store, toast } from "./ui.js";

const events = new EventTarget();
const emit = (name) => events.dispatchEvent(new Event(name));
export const onLists = (name, listener) => events.addEventListener(name, listener);

// ---------- wishlist ----------
let wished = null;   // Set of item ids, once loaded

export const wishlist = {
  async load() {
    if (wished) return wished;
    const user = await getUser();
    wished = new Set();
    if (user && user.role !== "demo") {
      try { (await api.get("/api/wishlist")).forEach((row) => wished.add(row.item_id)); } catch { /* hearts stay empty; saving still works */ }
    }
    emit("wishlist");
    return wished;
  },
  has: (id) => Boolean(wished && wished.has(Number(id))),
  get size() { return wished ? wished.size : 0; },

  /** Returns the new state, or null when the visitor needs to sign in first. */
  async toggle(id) {
    id = Number(id);
    const user = await getUser();
    if (!user) {
      toast("Sign in to save items to your wishlist.", { actionHref: loginUrl(), actionLabel: "Sign in" });
      return null;
    }
    await this.load();
    const saving = !wished.has(id);
    if (saving) { await api.post(`/api/wishlist/${id}`); wished.add(id); }
    else { await api.del(`/api/wishlist/${id}`); wished.delete(id); }
    emit("wishlist");
    return saving;
  },
};

// ---------- compare ----------
const COMPARE_KEY = "ts.compare";
export const COMPARE_MAX = 4;

export const compare = {
  ids: () => store.get(COMPARE_KEY, []).filter(Number.isInteger).slice(0, COMPARE_MAX),
  has(id) { return this.ids().includes(Number(id)); },
  toggle(id) {
    id = Number(id);
    let ids = this.ids();
    if (ids.includes(id)) ids = ids.filter((x) => x !== id);
    else if (ids.length >= COMPARE_MAX) { toast(`You can compare up to ${COMPARE_MAX} products at a time.`, { type: "error" }); return false; }
    else ids.push(id);
    store.set(COMPARE_KEY, ids);
    emit("compare");
    return ids.includes(id);
  },
  clear() { store.set(COMPARE_KEY, []); emit("compare"); },
};

// ---------- recently viewed ----------
const RECENT_KEY = "ts.recent";

export const recent = {
  ids: () => store.get(RECENT_KEY, []).filter(Number.isInteger),
  push(id) { store.set(RECENT_KEY, [Number(id), ...this.ids().filter((x) => x !== Number(id))].slice(0, 12)); },
  clear() { store.remove(RECENT_KEY); },
};

/** Products by id, in the order asked for. Unknown or withdrawn ids are skipped. */
export async function productsByIds(ids) {
  if (!ids.length) return [];
  const rows = await api.get("/api/catalog/products/by-ids?ids=" + ids.join(","));
  const byId = new Map(rows.map((r) => [r.id, r]));
  return ids.map((id) => byId.get(id)).filter(Boolean);
}
