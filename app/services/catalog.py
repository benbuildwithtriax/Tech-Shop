"""Product discovery: search, filters, sorting, pagination, and the
collections the storefront shows (featured, deals, bestsellers...).

Both the server-rendered pages (app/web) and the JSON API (/api/catalog)
call these functions, so a filter behaves identically in either.
"""
import re
import unicodedata
from datetime import timedelta

from sqlalchemy import case, func, or_

from app.extensions import db
from app.models.brand import Brand
from app.models.category import Category
from app.models.item import Item, PLACEHOLDER_IMAGE
from app.models.item_image import ItemImage
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.review import Review
from app.utils.time import utcnow

SORTS = {
    "featured": "Featured",
    "newest": "Newest",
    "price-asc": "Price: low to high",
    "price-desc": "Price: high to low",
    "rating": "Top rated",
    "bestselling": "Bestselling",
}
PER_PAGE_DEFAULT = 12
PER_PAGE_MAX = 48
NEW_ARRIVAL_DAYS = 30


# ---------- slugs ----------
def slugify(text):
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:120] or "item"


def unique_slug(model, text, exclude_id=None):
    """A slug no other row of `model` uses: "usb-c-hub", then "usb-c-hub-2"..."""
    base = slugify(text)
    slug, n = base, 1
    while True:
        query = model.query.filter(model.slug == slug)
        if exclude_id is not None:
            query = query.filter(model.id != exclude_id)
        if query.first() is None:
            return slug
        n += 1
        slug = f"{base}-{n}"


# ---------- batch decoration (no N+1 queries) ----------
def _ratings_for(item_ids):
    if not item_ids:
        return {}
    rows = (db.session.query(Review.item_id, func.avg(Review.rating), func.count(Review.id))
            .filter(Review.item_id.in_(item_ids)).group_by(Review.item_id).all())
    # float(): PostgreSQL's AVG() returns a Decimal, which JSON would
    # serialise as a string.
    return {item_id: (round(float(avg), 1), count) for item_id, avg, count in rows}


def _covers_for(item_ids):
    if not item_ids:
        return {}
    rows = (db.session.query(ItemImage.item_id, ItemImage.image_url)
            .filter(ItemImage.item_id.in_(item_ids))
            .order_by(ItemImage.item_id, ItemImage.display_order.desc()).all())
    return {item_id: url for item_id, url in rows}   # last write per item = lowest display_order


def serialize_items(items):
    """Card data for a list of items, with ratings and cover images
    fetched in two queries total, however long the list."""
    ids = [item.id for item in items]
    ratings, covers = _ratings_for(ids), _covers_for(ids)
    cutoff = utcnow() - timedelta(days=NEW_ARRIVAL_DAYS)
    out = []
    for item in items:
        avg, count = ratings.get(item.id, (None, 0))
        data = item.to_dict(avg, count, cover_image_url=covers.get(item.id, PLACEHOLDER_IMAGE))
        created = item.created_at
        data["is_new"] = bool(created and created.replace(tzinfo=None) >= cutoff.replace(tzinfo=None))
        data["has_variants"] = bool(item.active_variants)
        out.append(data)
    return out


# ---------- search ----------
def _apply_search(query, text):
    """Every word must match somewhere: name, brand, category, SKU or the
    short description. Returns (query, relevance expression)."""
    words = [w for w in re.split(r"\s+", (text or "").strip().lower()) if w][:6]
    if not words:
        return query, None
    query = query.outerjoin(Brand, Brand.id == Item.brand_id).outerjoin(Category, Category.id == Item.category_id)
    for word in words:
        like = f"%{_escape_like(word)}%"
        query = query.filter(or_(
            func.lower(Item.name).like(like, escape="\\"),
            func.lower(Brand.name).like(like, escape="\\"),
            func.lower(Category.name).like(like, escape="\\"),
            func.lower(func.coalesce(Item.sku, "")).like(like, escape="\\"),
            func.lower(func.coalesce(Item.description, "")).like(like, escape="\\"),
        ))
    phrase = _escape_like(" ".join(words))
    relevance = case(
        (func.lower(Item.name).like(f"{phrase}%", escape="\\"), 0),          # name starts with it
        (func.lower(Item.name).like(f"%{phrase}%", escape="\\"), 1),         # name contains it
        (func.lower(Brand.name).like(f"%{_escape_like(words[0])}%", escape="\\"), 2),
        else_=3,
    )
    return query, relevance


def _escape_like(value):
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _units_sold_subquery():
    """Units sold per product, counting only paid orders that weren't cancelled."""
    return (db.session.query(Purchase.item_id.label("item_id"),
                             func.sum(Purchase.quantity).label("units"))
            .join(Order, Order.order_id == Purchase.order_id)
            .filter(Order.payment_status == "paid", Purchase.status != "cancelled")
            .group_by(Purchase.item_id).subquery())


def _rating_subquery():
    return (db.session.query(Review.item_id.label("item_id"),
                             func.avg(Review.rating).label("avg"))
            .group_by(Review.item_id).subquery())


def parse_filters(args):
    """Reads and sanitises listing parameters from a query string (or any
    dict-like with .get/.getlist). Unknown or malformed values are
    dropped rather than failing the page."""
    def _int(name):
        try:
            value = int(args.get(name, ""))
            return value if value >= 0 else None
        except (TypeError, ValueError):
            return None

    getlist = getattr(args, "getlist", lambda name: [args.get(name)] if args.get(name) else [])
    sort = args.get("sort", "featured")
    rating = _int("rating")
    return {
        "q": (args.get("q") or "").strip()[:80],
        "category": (args.get("category") or "").strip() or None,
        "brands": [b for b in getlist("brand") if b][:20],
        "min_price": _int("min_price"),
        "max_price": _int("max_price"),
        "in_stock": args.get("in_stock") in ("1", "true", "on"),
        "on_sale": args.get("on_sale") in ("1", "true", "on"),
        "rating": rating if rating in (3, 4) else None,
        "sort": sort if sort in SORTS else "featured",
        "page": max(_int("page") or 1, 1),
        "per_page": min(max(_int("per_page") or PER_PAGE_DEFAULT, 1), PER_PAGE_MAX),
    }


def _filtered_query(f, skip=()):
    """The listing query for filters `f`. `skip` leaves named filters
    out, which is how facet counts show what ELSE could be picked."""
    query = Item.query.filter(Item.is_active.is_(True))
    query, relevance = _apply_search(query, f["q"])
    if f["category"] and "category" not in skip:
        query = query.filter(Item.category_id.in_(
            db.session.query(Category.id).filter(Category.slug == f["category"])))
    if f["brands"] and "brands" not in skip:
        query = query.filter(Item.brand_id.in_(
            db.session.query(Brand.id).filter(Brand.slug.in_(f["brands"]))))
    if f["min_price"] is not None and "price" not in skip:
        query = query.filter(Item.price >= f["min_price"])
    if f["max_price"] is not None and "price" not in skip:
        query = query.filter(Item.price <= f["max_price"])
    if f["in_stock"]:
        query = query.filter(Item.stock > 0)
    if f["on_sale"]:
        query = query.filter(Item.compare_at_price.isnot(None), Item.compare_at_price > Item.price)
    if f["rating"]:
        ratings = _rating_subquery()
        query = query.join(ratings, ratings.c.item_id == Item.id).filter(ratings.c.avg >= f["rating"])
    return query, relevance


def search_products(f):
    """One page of products for filters `f` (from parse_filters), plus
    the facet data the filter sidebar needs."""
    query, relevance = _filtered_query(f)
    total = query.with_entities(func.count(func.distinct(Item.id))).scalar() or 0

    sort = f["sort"]
    if sort == "price-asc":
        order = [Item.price.asc()]
    elif sort == "price-desc":
        order = [Item.price.desc()]
    elif sort == "newest":
        order = [Item.created_at.desc()]
    elif sort == "rating":
        ratings = _rating_subquery()
        if not f["rating"]:   # otherwise already joined by the filter
            query = query.outerjoin(ratings, ratings.c.item_id == Item.id)
            order = [func.coalesce(ratings.c.avg, 0).desc()]
        else:
            order = [Item.created_at.desc()]
    elif sort == "bestselling":
        sold = _units_sold_subquery()
        query = query.outerjoin(sold, sold.c.item_id == Item.id)
        order = [func.coalesce(sold.c.units, 0).desc()]
    else:   # featured: best match first when searching, otherwise featured then newest
        order = ([relevance] if relevance is not None else []) + [Item.is_featured.desc(), Item.created_at.desc()]
    # In-stock products before sold-out ones, whatever the sort; id makes
    # the order stable so pagination never repeats or skips a product.
    query = query.order_by(case((Item.stock > 0, 0), else_=1), *order, Item.id.desc())

    pages = max((total + f["per_page"] - 1) // f["per_page"], 1)
    page = min(f["page"], pages)
    items = query.offset((page - 1) * f["per_page"]).limit(f["per_page"]).all()

    return {
        "items": serialize_items(items),
        "total": total,
        "page": page,
        "pages": pages,
        "per_page": f["per_page"],
        "sort": sort,
        "facets": _facets(f),
    }


def _facets(f):
    """Counts for the filter sidebar. Each facet is counted with its OWN
    filter removed, so picking one brand doesn't make the others vanish."""
    brand_query, _ = _filtered_query(f, skip=("brands",))
    brand_rows = (brand_query.join(Brand, Brand.id == Item.brand_id) if not f["q"] else brand_query) \
        .filter(Item.brand_id.isnot(None)) \
        .with_entities(Item.brand_id, func.count(func.distinct(Item.id))).group_by(Item.brand_id).all()
    brand_counts = dict(brand_rows)
    brands = [
        {"slug": b.slug, "name": b.name, "count": brand_counts[b.id], "selected": b.slug in f["brands"]}
        for b in Brand.query.filter(Brand.id.in_(brand_counts.keys())).order_by(Brand.name).all()
    ] if brand_counts else []

    category_query, _ = _filtered_query(f, skip=("category",))
    category_counts = dict(category_query.filter(Item.category_id.isnot(None))
                           .with_entities(Item.category_id, func.count(func.distinct(Item.id)))
                           .group_by(Item.category_id).all())
    categories = [
        {"slug": c.slug, "name": c.name, "count": category_counts[c.id], "selected": c.slug == f["category"]}
        for c in Category.query.filter(Category.id.in_(category_counts.keys()))
        .order_by(Category.sort_order, Category.name).all()
    ] if category_counts else []

    price_query, _ = _filtered_query(f, skip=("price",))
    low, high = price_query.with_entities(func.min(Item.price), func.max(Item.price)).first()
    return {"brands": brands, "categories": categories, "price_min": low or 0, "price_max": high or 0}


def suggest(text, limit=6):
    """Type-ahead: matching products, plus categories and brands whose
    NAME matches, for the search box dropdown."""
    text = (text or "").strip()[:80]
    if len(text) < 2:
        return {"products": [], "categories": [], "brands": []}
    f = parse_filters({"q": text, "per_page": str(limit)})
    products = search_products(f)["items"]
    like = f"%{_escape_like(text.lower())}%"
    categories = Category.query.filter(func.lower(Category.name).like(like, escape="\\")).limit(3).all()
    brands = Brand.query.filter(func.lower(Brand.name).like(like, escape="\\")).limit(3).all()
    return {
        "products": [{k: p[k] for k in ("id", "name", "url", "image_url", "price", "brand_name", "category_name")}
                     for p in products],
        "categories": [{"name": c.name, "url": f"/category/{c.slug}"} for c in categories],
        "brands": [{"name": b.name, "url": f"/brand/{b.slug}"} for b in brands],
    }


# ---------- collections ----------
def _active():
    return Item.query.filter(Item.is_active.is_(True))


def featured(limit=8):
    return serialize_items(_active().filter(Item.is_featured.is_(True), Item.stock > 0)
                           .order_by(Item.created_at.desc(), Item.id.desc()).limit(limit).all())


def new_arrivals(limit=8):
    return serialize_items(_active().filter(Item.stock > 0)
                           .order_by(Item.created_at.desc(), Item.id.desc()).limit(limit).all())


def deals(limit=8):
    saving = (Item.compare_at_price - Item.price) * 100 / Item.compare_at_price
    return serialize_items(_active().filter(Item.compare_at_price.isnot(None), Item.compare_at_price > Item.price,
                                            Item.stock > 0)
                           .order_by(saving.desc(), Item.id.desc()).limit(limit).all())


def bestsellers(limit=8, days=None):
    sold = _units_sold_subquery()
    return serialize_items(_active().join(sold, sold.c.item_id == Item.id).filter(Item.stock > 0)
                           .order_by(sold.c.units.desc(), Item.id.desc()).limit(limit).all())


def related(item, limit=4):
    """Other products from the same category (then the same brand)."""
    base = _active().filter(Item.id != item.id, Item.stock > 0)
    picks = base.filter(Item.category_id == item.category_id).order_by(
        func.abs(Item.price - item.price), Item.id).limit(limit).all() if item.category_id else []
    if len(picks) < limit and item.brand_id:
        seen = [p.id for p in picks]
        picks += base.filter(Item.brand_id == item.brand_id, Item.id.notin_(seen or [0])) \
            .order_by(Item.id.desc()).limit(limit - len(picks)).all()
    return serialize_items(picks)


def frequently_bought_with(item, limit=3):
    """Products that most often appear in the same paid orders as `item`.
    Returns [] until real order history exists: nothing is made up."""
    orders_with_item = (db.session.query(Purchase.order_id)
                        .join(Order, Order.order_id == Purchase.order_id)
                        .filter(Purchase.item_id == item.id, Order.payment_status == "paid",
                                Purchase.status != "cancelled"))
    rows = (db.session.query(Purchase.item_id, func.count(func.distinct(Purchase.order_id)).label("n"))
            .filter(Purchase.order_id.in_(orders_with_item), Purchase.item_id != item.id,
                    Purchase.item_id.isnot(None))
            .group_by(Purchase.item_id).order_by(func.count(func.distinct(Purchase.order_id)).desc(),
                                                 Purchase.item_id)
            .limit(limit * 2).all())
    ids = [item_id for item_id, _ in rows]
    if not ids:
        return []
    found = {i.id: i for i in _active().filter(Item.id.in_(ids), Item.stock > 0).all()}
    return serialize_items([found[i] for i in ids if i in found][:limit])


def navigation():
    """Categories (with product counts) and brands, for the header menu,
    the footer and the homepage tiles."""
    counts = dict(db.session.query(Item.category_id, func.count(Item.id))
                  .filter(Item.is_active.is_(True)).group_by(Item.category_id).all())
    # One representative product picture per category, for the homepage tiles.
    lead = {}
    for item_id, category_id in (db.session.query(Item.id, Item.category_id)
                                 .filter(Item.is_active.is_(True), Item.category_id.isnot(None))
                                 .order_by(Item.is_featured.desc(), Item.id.desc()).all()):
        lead.setdefault(category_id, item_id)
    covers = _covers_for(list(lead.values()))
    categories = [{**c.to_dict(), "count": counts.get(c.id, 0),
                   "image_url": covers.get(lead.get(c.id)) or "/static/img/placeholder.svg"}
                  for c in Category.query.order_by(Category.sort_order, Category.name).all()
                  if counts.get(c.id)]
    brand_counts = dict(db.session.query(Item.brand_id, func.count(Item.id))
                        .filter(Item.is_active.is_(True)).group_by(Item.brand_id).all())
    brands = [{**b.to_dict(), "count": brand_counts.get(b.id, 0)}
              for b in Brand.query.order_by(Brand.name).all() if brand_counts.get(b.id)]
    return {"categories": categories, "brands": brands}


def find_item(slug_or_id):
    """A product by slug, falling back to its numeric id (old links)."""
    item = Item.query.filter_by(slug=slug_or_id).first()
    if item is None and str(slug_or_id).isdigit():
        item = db.session.get(Item, int(slug_or_id))
    return item if item is not None and item.is_active else None
