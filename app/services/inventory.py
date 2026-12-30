"""Every change to a stock level goes through here.

Two rules:
- Stock is only ever changed with a conditional UPDATE ("... WHERE
  stock >= quantity"), never read-modify-write, so two simultaneous
  checkouts can't both take the last unit.
- Each change writes a StockMovement row in the same transaction, so the
  ledger always explains the current level.

Nothing here commits: the caller commits once, with whatever else belongs
to the same operation (the order, the status change...).
"""
from sqlalchemy import func

from app.extensions import db
from app.models.item import Item
from app.models.item_variant import ItemVariant
from app.models.stock_movement import StockMovement


class StockError(Exception):
    def __init__(self, message, status_code=400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _record(item_id, variant_id, delta, reason, order_id=None, actor_user_id=None, note=None):
    model, row_id = (ItemVariant, variant_id) if variant_id else (Item, item_id)
    stock_after = db.session.query(model.stock).filter(model.id == row_id).scalar()
    db.session.add(StockMovement(
        item_id=item_id, variant_id=variant_id, delta=delta, stock_after=stock_after or 0,
        reason=reason, order_id=order_id, actor_user_id=actor_user_id, note=note,
    ))


def sync_item_stock(item_id):
    """For a product with options, Item.stock = the sum of its active
    variants. Call after any variant stock change."""
    total = (db.session.query(func.coalesce(func.sum(ItemVariant.stock), 0))
             .filter(ItemVariant.item_id == item_id, ItemVariant.is_active.is_(True)).scalar())
    db.session.query(Item).filter(Item.id == item_id).update({Item.stock: total}, synchronize_session=False)


def take_stock(item_id, variant_id, quantity, *, order_id=None):
    """Reserves `quantity` units for an order. Returns False (changing
    nothing) if there isn't enough left."""
    if variant_id:
        taken = (db.session.query(ItemVariant)
                 .filter(ItemVariant.id == variant_id, ItemVariant.item_id == item_id,
                         ItemVariant.is_active.is_(True), ItemVariant.stock >= quantity)
                 .update({ItemVariant.stock: ItemVariant.stock - quantity}, synchronize_session=False))
        if taken != 1:
            return False
        sync_item_stock(item_id)
    else:
        taken = (db.session.query(Item)
                 .filter(Item.id == item_id, Item.stock >= quantity)
                 .update({Item.stock: Item.stock - quantity}, synchronize_session=False))
        if taken != 1:
            return False
    _record(item_id, variant_id, -quantity, "sale", order_id=order_id)
    return True


def return_stock(item_id, variant_id, quantity, *, order_id=None):
    """Puts an order line's units back on sale (cancelled or expired)."""
    if variant_id:
        db.session.query(ItemVariant).filter(ItemVariant.id == variant_id).update(
            {ItemVariant.stock: ItemVariant.stock + quantity}, synchronize_session=False)
        sync_item_stock(item_id)
    else:
        db.session.query(Item).filter(Item.id == item_id).update(
            {Item.stock: Item.stock + quantity}, synchronize_session=False)
    _record(item_id, variant_id, quantity, "release", order_id=order_id)


def adjust_stock(item_id, variant_id, delta, *, reason, actor_user_id=None, note=None):
    """An admin correction: +N received, -N written off. Refuses to take
    the level below zero. Returns the new level."""
    item = db.session.get(Item, item_id)
    if item is None or not item.is_active:
        raise StockError("Product not found.", 404)
    if delta == 0:
        raise StockError("Enter a change other than zero.")

    if item.active_variants:
        if not variant_id:
            raise StockError("This product has options: choose which one to adjust.")
        variant = db.session.get(ItemVariant, variant_id)
        if variant is None or variant.item_id != item_id or not variant.is_active:
            raise StockError("Option not found.", 404)
        changed = (db.session.query(ItemVariant)
                   .filter(ItemVariant.id == variant_id, ItemVariant.stock + delta >= 0)
                   .update({ItemVariant.stock: ItemVariant.stock + delta}, synchronize_session=False))
        if changed == 1:
            sync_item_stock(item_id)
    else:
        if variant_id:
            raise StockError("This product has no options.")
        changed = (db.session.query(Item)
                   .filter(Item.id == item_id, Item.stock + delta >= 0)
                   .update({Item.stock: Item.stock + delta}, synchronize_session=False))
    if changed != 1:
        raise StockError("That would take the stock below zero.")

    _record(item_id, variant_id, delta, reason, actor_user_id=actor_user_id, note=note)
    model, row_id = (ItemVariant, variant_id) if variant_id else (Item, item_id)
    return db.session.query(model.stock).filter(model.id == row_id).scalar()


def record_initial_stock(item_id, variant_id, quantity, *, actor_user_id=None, reason="initial"):
    """Ledger entry for stock typed straight into the product form."""
    if quantity:
        _record(item_id, variant_id, quantity, reason, actor_user_id=actor_user_id)
