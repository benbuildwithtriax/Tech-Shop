"""Command-line setup: `flask seed-demo` and `flask create-admin`.

seed-demo fills an EMPTY database with the demonstration shop: the
catalogue from seed_data.py, sample customers, three months of orders,
reviews, promo codes and the read-only demo viewer. Everything it
creates is fictional. It refuses to run on a database that already has
products unless --reset is given, and --reset is refused in production
unless DEMO_MODE is on.
"""
import getpass
import random
import secrets
import uuid
from datetime import timedelta

import click
from flask import current_app

from app.extensions import db
from app.models.brand import Brand
from app.models.category import Category
from app.models.coupon import Coupon
from app.models.item import Item
from app.models.item_image import ItemImage
from app.models.item_variant import ItemVariant
from app.models.newsletter_subscriber import NewsletterSubscriber
from app.models.order import Order
from app.models.purchase import Purchase
from app.models.review import Review
from app.models.stock_movement import StockMovement
from app.models.user import User
from app.schemas import normalize_email
from app.services import seed_data
from app.services.catalog import slugify
from app.services.settings import get_settings
from app.utils.time import utcnow

DEMO_VIEWER_EMAIL = "demo-viewer@techshop.example"


def _unusable_password(user):
    """A random password nobody knows: the account can't be signed into
    with credentials at all."""
    user.set_password(secrets.token_urlsafe(32))


def _seed_catalog(now):
    categories = {}
    for order, (name, description) in enumerate(seed_data.CATEGORIES):
        categories[name] = Category(name=name, slug=slugify(name), description=description, sort_order=order)
    brands = {name: Brand(name=name, slug=slugify(name), description=description)
              for name, description in seed_data.BRANDS}
    db.session.add_all([*categories.values(), *brands.values()])
    db.session.flush()

    items = []
    for n, p in enumerate(seed_data.PRODUCTS, start=1):
        slug = slugify(p["name"])
        item = Item(
            name=p["name"], slug=slug, sku=f"TS-{n:04d}", description=p["description"], details=p["details"],
            price=p["price"], compare_at_price=p["compare_at_price"], stock=p["stock"],
            category_id=categories[p["category"]].id, brand_id=brands[p["brand"]].id,
            is_featured=p["featured"], created_at=now - timedelta(days=p["age_days"]),
        )
        item.specs = p["specs"]
        db.session.add(item)
        db.session.flush()
        for order in range(3):
            db.session.add(ItemImage(item_id=item.id, image_url=f"/static/catalog/{slug}-{order + 1}.webp",
                                     display_order=order))
        for order, (name, price, stock) in enumerate(p["variants"]):
            db.session.add(ItemVariant(item_id=item.id, name=name, price=price, stock=stock, sort_order=order,
                                       sku=f"TS-{n:04d}-{order + 1}"))
        if p["variants"]:
            item.stock = sum(stock for _, _, stock in p["variants"])
        items.append(item)
    db.session.flush()
    return items


def _seed_customers(rng, now, count=24):
    customers = []
    for n in range(count):
        first = seed_data.FIRST_NAMES[n % len(seed_data.FIRST_NAMES)]
        last = rng.choice(seed_data.LAST_NAMES)
        joined = now - timedelta(days=rng.randint(2, 120), hours=rng.randint(0, 23))
        user = User(email=f"{first}.{last}{n}@example.com".lower(), role="customer",
                    display_name=f"{first} {last}", created_at=joined, email_verified_at=joined)
        _unusable_password(user)
        customers.append(user)
    db.session.add_all(customers)
    db.session.flush()
    return customers


def _seed_orders(rng, now, items, customers, count=150):
    """Orders spread over the last 90 days, weighted towards recent weeks
    so the charts show growth. Returns the paid, delivered lines (the
    ones that can carry a review)."""
    settings = get_settings()
    reviewable = []
    weights = [3 if item.is_featured else 1 for item in items]
    for _ in range(count):
        days_ago = min(int(rng.triangular(0, 90, 8)), 89)
        placed = now - timedelta(days=days_ago, hours=rng.randint(0, 23), minutes=rng.randint(0, 59))
        customer = rng.choice(customers)
        if placed < customer.created_at.replace(tzinfo=placed.tzinfo):
            placed = customer.created_at.replace(tzinfo=placed.tzinfo) + timedelta(hours=rng.randint(1, 30))
        street, city, state = rng.choice(seed_data.ADDRESSES)

        chosen = []
        for item in rng.choices(items, weights=weights, k=rng.choice([1, 1, 1, 2, 2, 3])):
            if item not in [c[0] for c in chosen]:
                variants = item.active_variants
                chosen.append((item, rng.choice(variants) if variants else None,
                               1 if item.price > 100_000 else rng.choice([1, 1, 2])))
        subtotal = sum((v.effective_price() if v else i.price) * q for i, v, q in chosen)

        method = "express" if rng.random() < 0.25 else "standard"
        free = settings["free_shipping_threshold"] and subtotal >= settings["free_shipping_threshold"]
        shipping = settings["shipping_express_fee"] if method == "express" else (
            0 if free else settings["shipping_standard_fee"])
        coupon, discount = None, 0
        if rng.random() < 0.12:
            coupon, discount = "WELCOME10", subtotal // 10

        # Recent orders are still moving; older ones have arrived. A few
        # were cancelled and refunded, a few were never paid.
        roll = rng.random()
        if roll < 0.05:
            payment, status, refund = "paid", "cancelled", "processed"
        elif roll < 0.09:
            payment, status, refund = "expired", "cancelled", None
        elif days_ago <= 1:
            payment, status, refund = "paid", "pending", None
        elif days_ago <= 4:
            payment, status, refund = "paid", rng.choice(["pending", "shipped", "shipped"]), None
        else:
            payment, status, refund = "paid", "fulfilled", None

        order_id = str(uuid.uuid4())
        amount = (subtotal - discount + shipping) * 100
        paid_at = placed + timedelta(minutes=rng.randint(1, 20)) if payment == "paid" else None
        shipped_at = placed + timedelta(hours=rng.randint(5, 30)) if status in ("shipped", "fulfilled") else None
        order = Order(
            order_id=order_id, user_id=customer.id, created_at=placed,
            recipient_name=customer.display_name, phone=f"+23480{rng.randint(10000000, 99999999)}",
            address_line1=street, city=city, state=state,
            status=status, shipping_method=method,
            carrier="GIG Logistics" if shipped_at else None,
            tracking_number=f"TS{rng.randint(10**8, 10**9 - 1)}NG" if shipped_at else None,
            shipped_at=shipped_at,
            delivered_at=shipped_at + timedelta(days=rng.randint(1, 4)) if status == "fulfilled" else None,
            subtotal_kobo=subtotal * 100, discount_kobo=discount * 100, shipping_kobo=shipping * 100,
            coupon_code=coupon, payment_provider="demo", payment_status=payment, amount_kobo=amount,
            paystack_reference=f"ts-{order_id[:8]}-{secrets.token_hex(5)}",
            expires_at=placed + timedelta(minutes=30), paid_at=paid_at,
            payment_channel="demo" if paid_at else None,
            refund_status=refund, refund_amount_kobo=amount if refund else None,
            refund_requested_at=paid_at + timedelta(hours=3) if refund else None,
            refunded_at=paid_at + timedelta(hours=3) if refund else None,
        )
        db.session.add(order)
        db.session.flush()
        for item, variant, quantity in chosen:
            line = Purchase(
                user_id=customer.id, item_id=item.id, item_name=item.name, order_id=order_id,
                variant_id=variant.id if variant else None, variant_name=variant.name if variant else None,
                quantity=quantity, price_at_purchase=variant.effective_price() if variant else item.price,
                purchased_at=placed, status=status,
            )
            db.session.add(line)
            if status == "fulfilled":
                reviewable.append((customer, item, order.delivered_at))
    return reviewable


def _seed_reviews(rng, reviewable, target=90):
    seen = set()
    rng.shuffle(reviewable)
    for customer, item, delivered in reviewable:
        if len(seen) >= target:
            break
        if (customer.id, item.id) in seen:
            continue
        seen.add((customer.id, item.id))
        rating = rng.choices([5, 4, 3, 2], weights=[55, 30, 11, 4])[0]
        written = delivered + timedelta(days=rng.randint(1, 6))
        db.session.add(Review(user_id=customer.id, item_id=item.id, rating=rating,
                              comment=rng.choice(seed_data.REVIEW_TEXT[rating]),
                              created_at=written, updated_at=written))


def _seed_ledger(now, items):
    """Opening stock entries, so the inventory history isn't empty."""
    for item in items:
        opened = item.created_at
        if item.active_variants:
            for v in item.active_variants:
                db.session.add(StockMovement(item_id=item.id, variant_id=v.id, delta=v.stock, stock_after=v.stock,
                                             reason="initial", note="Opening stock", created_at=opened))
        else:
            db.session.add(StockMovement(item_id=item.id, delta=item.stock, stock_after=item.stock,
                                         reason="initial", note="Opening stock", created_at=opened))


def seed_demo(reset=False):
    if Item.query.first() is not None:
        if not reset:
            raise click.ClickException("This database already has products. Use --reset to wipe it and reseed.")
        if current_app.config["APP_ENV"] == "production" and not current_app.config["DEMO_MODE"]:
            raise click.ClickException("--reset is refused in production unless DEMO_MODE=true.")
        admins = [(u.email, u.password_hash, u.display_name) for u in User.query.filter_by(role="admin").all()]
        db.drop_all()
        db.create_all()
        for email, password_hash, name in admins:   # real admin accounts survive a reseed
            db.session.add(User(email=email, password_hash=password_hash, display_name=name, role="admin",
                                email_verified_at=utcnow()))
        db.session.commit()

    rng = random.Random(20260)   # fixed seed: the same demo data every time
    now = utcnow()
    items = _seed_catalog(now)
    customers = _seed_customers(rng, now)
    for c in seed_data.COUPONS:
        db.session.add(Coupon(**c))
    reviewable = _seed_orders(rng, now, items, customers)
    _seed_reviews(rng, reviewable)
    _seed_ledger(now, items)
    for n in range(18):
        db.session.add(NewsletterSubscriber(email=f"reader{n + 1}@example.com",
                                            created_at=now - timedelta(days=rng.randint(0, 60))))

    if User.query.filter_by(role="demo").first() is None:
        viewer = User(email=DEMO_VIEWER_EMAIL, role="demo", display_name="Demo viewer", email_verified_at=now)
        _unusable_password(viewer)
        db.session.add(viewer)
    db.session.commit()
    return len(items), len(customers), Order.query.count(), Review.query.count()


def register_seed_commands(app):
    @app.cli.command("seed-demo")
    @click.option("--reset", is_flag=True, help="Wipe ALL data first (admin accounts are kept).")
    def seed_demo_command(reset):
        """Fill an empty database with the demonstration shop."""
        products, customers, orders, reviews = seed_demo(reset)
        click.echo(f"Seeded {products} products, {customers} customers, {orders} orders and {reviews} reviews.")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    def create_admin_command(email):
        """Create an administrator, or promote an existing account.
        The password is prompted for and never echoed or logged."""
        email = normalize_email(email)
        user = User.query.filter_by(email=email).first()
        if user is not None:
            if user.is_deleted:
                raise click.ClickException("That account was deleted.")
            user.role = "admin"
            db.session.commit()
            click.echo(f"{email} is now an admin.")
            return
        password = getpass.getpass("Password (at least 12 characters): ")
        if len(password) < 12:
            raise click.ClickException("Use at least 12 characters.")
        if password != getpass.getpass("Repeat password: "):
            raise click.ClickException("The passwords didn't match.")
        user = User(email=email, role="admin", email_verified_at=utcnow())
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Admin account created for {email}.")
