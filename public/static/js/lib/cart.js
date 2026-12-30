// The cart, for visitors and signed-in customers alike.
//
// A visitor's cart is a list of {item_id, variant_id, quantity} in this
// browser; it holds no prices. Everything shown (names, prices, stock,
// totals) comes back from POST /api/cart/quote, which reads the
// database. After sign-in the browser list is merged into the account's
// saved cart and cleared.
import { api } from "./api.js";
import { getUser } from "./session.js";
import { store } from "./ui.js";

const KEY = "ts.cart";
const events = new EventTarget();
let state = { ready: false, lines: [], item_count: 0, subtotal: 0, free_shipping_threshold: 0, shipping_options: [] };
let loading = null;

const guestLines = () => store.get(KEY, []).filter((l) => l && Number.isInteger(l.item_id) && l.quantity > 0);
const sameLine = (a, b) => a.item_id === b.item_id && (a.variant_id || null) === (b.variant_id || null);

function publish(quote) {
  state = { ...state, ...quote, ready: true };
  events.dispatchEvent(new CustomEvent("change", { detail: state }));
  return state;
}

async function quote(extra = {}) {
  const user = await getUser();
  if (user) return api.post("/api/cart/quote", extra);
  const lines = guestLines();
  if (!lines.length) return { lines: [], item_count: 0, subtotal: 0, discount: 0, shipping: 0, total: 0, removed: [], shipping_options: [], coupon: null, free_shipping_threshold: state.free_shipping_threshold };
  const result = await api.post("/api/cart/quote", { lines, ...extra });
  // Drop lines the store no longer sells, and never hold more than is in stock.
  const kept = result.lines.map((l) => ({ item_id: l.item_id, variant_id: l.variant_id, quantity: Math.min(l.quantity, Math.max(l.available_stock, 0)) })).filter((l) => l.quantity > 0);
  if (JSON.stringify(kept) !== JSON.stringify(lines)) {
    store.set(KEY, kept);
    if (kept.some((l, i) => l.quantity !== result.lines[i]?.quantity) || kept.length !== result.lines.length) {
      return kept.length ? api.post("/api/cart/quote", { lines: kept, ...extra }) : quote(extra);
    }
  }
  return result;
}

export const cart = {
  get state() { return state; },
  onChange(listener) { events.addEventListener("change", (e) => listener(e.detail)); if (state.ready) listener(state); },

  /** Loads (or reloads) the cart. Safe to call from several places at once. */
  refresh() {
    loading = loading || quote().then(publish).finally(() => { loading = null; });
    return loading;
  },

  /** A priced quote with a delivery method and promo code, for the cart and checkout pages. */
  async price(options) { return publish(await quote(options)); },

  async add(itemId, variantId = null, quantity = 1) {
    const user = await getUser();
    if (user) {
      await api.post("/api/cart/add", { item_id: itemId, variant_id: variantId, quantity });
    } else {
      const lines = guestLines();
      const line = { item_id: itemId, variant_id: variantId || null, quantity };
      const existing = lines.find((l) => sameLine(l, line));
      if (existing) existing.quantity += quantity; else lines.push(line);
      store.set(KEY, lines);
    }
    const before = state.lines.find((l) => l.item_id === itemId && (l.variant_id || null) === (variantId || null))?.quantity || 0;
    const next = await this.refresh();
    const after = next.lines.find((l) => l.item_id === itemId && (l.variant_id || null) === (variantId || null));
    if (!after) throw new Error("That product isn't available right now.");
    return { line: after, added: after.quantity - before };
  },

  async setQuantity(line, quantity) {
    const user = await getUser();
    if (user) await api.put(`/api/cart/${line.id}`, { quantity });
    else store.set(KEY, guestLines().map((l) => (sameLine(l, line) ? { ...l, quantity } : l)));
    return this.refresh();
  },

  async remove(line) {
    const user = await getUser();
    if (user) await api.del(`/api/cart/${line.id}`);
    else store.set(KEY, guestLines().filter((l) => !sameLine(l, line)));
    return this.refresh();
  },

  /** After sign-in: move this browser's cart into the account. */
  async mergeGuestCart() {
    const lines = guestLines();
    if (!lines.length) return null;
    const result = await api.post("/api/cart/merge", { lines });
    store.remove(KEY);
    return result;
  },

  hasGuestLines: () => guestLines().length > 0,
};
