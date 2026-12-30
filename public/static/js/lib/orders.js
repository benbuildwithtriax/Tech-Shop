// How order and payment states are worded and coloured, in one place
// for the customer pages and the admin.
import { esc } from "./ui.js";

export const ORDER_STATUS = {
  pending: ["Processing", "badge-info"], shipped: ["Shipped", "badge-warn"],
  fulfilled: ["Delivered", "badge-ok"], cancelled: ["Cancelled", "badge-danger"],
};
export const PAYMENT_STATUS = {
  paid: ["Paid", "badge-ok"], awaiting_payment: ["Awaiting payment", "badge-warn"],
  expired: ["Expired unpaid", ""], failed: ["Payment failed", "badge-danger"], refunded: ["Refunded", ""],
};
export const REFUND_STATUS = { pending: "Refund in progress", processed: "Refunded", failed: "Refund needs attention" };

export function badge(map, key) {
  const [label, cls] = map[key] || [key || "Unknown", ""];
  return `<span class="badge ${cls}">${esc(label)}</span>`;
}

/** What to show a customer for an order: unpaid states win over fulfilment. */
export function orderBadge(order) {
  if (order.payment_status && order.payment_status !== "paid") return badge(PAYMENT_STATUS, order.payment_status);
  return badge(ORDER_STATUS, order.status);
}
export const shortId = (id) => String(id || "").slice(0, 8).toUpperCase();
