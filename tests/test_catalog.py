"""The public catalogue: browsing without an account, search, filters,
sorting, pagination and facets."""
from app.extensions import db
from app.models.brand import Brand
from app.models.category import Category
from app.models.item import Item
from app.models.review import Review
from app.models.user import User
from app.services.catalog import slugify, unique_slug
from tests.conftest import admin_client


def _catalog(app):
    """Two categories, two brands, five products."""
    with app.app_context():
        audio = Category(name="Audio", slug="audio")
        laptops = Category(name="Laptops", slug="laptops")
        acme, zen = Brand(name="Acme", slug="acme"), Brand(name="Zenith", slug="zenith")
        db.session.add_all([audio, laptops, acme, zen])
        db.session.flush()
        rows = [
            ("Studio Headphones", 50000, 5, audio, acme, None, True),
            ("Travel Earbuds", 20000, 0, audio, zen, 25000, False),
            ("Ultrabook 14", 900000, 3, laptops, acme, 1000000, True),
            ("Workstation 16", 2000000, 2, laptops, zen, None, False),
            ("Desk Speaker", 35000, 9, audio, zen, None, False),
        ]
        for name, price, stock, cat, brand, compare, featured in rows:
            db.session.add(Item(name=name, slug=slugify(name), price=price, stock=stock, category_id=cat.id,
                                brand_id=brand.id, compare_at_price=compare, is_featured=featured,
                                description=f"{name} description"))
        db.session.commit()


def _names(response):
    return [i["name"] for i in response.json["items"]]


class TestPublicBrowsing:
    def test_catalogue_needs_no_login(self, client, app):
        _catalog(app)
        assert client.get("/api/items").status_code == 200
        assert client.get("/api/catalog/products").status_code == 200
        assert client.get("/api/categories").status_code == 200
        assert client.get("/api/brands").status_code == 200

    def test_archived_products_are_hidden(self, client, app):
        _catalog(app)
        with app.app_context():
            Item.query.filter_by(name="Desk Speaker").update({"is_active": False})
            db.session.commit()
        assert "Desk Speaker" not in _names(client.get("/api/catalog/products"))


class TestSearch:
    def test_matches_name_brand_and_category(self, client, app):
        _catalog(app)
        assert _names(client.get("/api/catalog/products?q=headphones")) == ["Studio Headphones"]
        assert set(_names(client.get("/api/catalog/products?q=zenith"))) == {
            "Travel Earbuds", "Workstation 16", "Desk Speaker"}
        assert set(_names(client.get("/api/catalog/products?q=laptops"))) == {"Ultrabook 14", "Workstation 16"}

    def test_every_word_must_match(self, client, app):
        _catalog(app)
        assert _names(client.get("/api/catalog/products?q=acme+ultrabook")) == ["Ultrabook 14"]
        assert _names(client.get("/api/catalog/products?q=acme+speaker")) == []

    def test_like_wildcards_are_literal(self, client, app):
        _catalog(app)
        assert _names(client.get("/api/catalog/products?q=%25")) == []
        assert _names(client.get("/api/catalog/products?q=_")) == []

    def test_suggestions(self, client, app):
        _catalog(app)
        data = client.get("/api/catalog/suggest?q=aud").json
        assert data["categories"] == [{"name": "Audio", "url": "/category/audio"}]
        assert len(data["products"]) == 3
        assert client.get("/api/catalog/suggest?q=a").json["products"] == []   # too short


class TestFiltersAndSorting:
    def test_category_brand_price_stock_and_sale_filters(self, client, app):
        _catalog(app)
        get = lambda q: set(_names(client.get(f"/api/catalog/products?{q}")))
        assert get("category=audio") == {"Studio Headphones", "Travel Earbuds", "Desk Speaker"}
        assert get("brand=acme") == {"Studio Headphones", "Ultrabook 14"}
        assert get("brand=acme&brand=zenith&category=laptops") == {"Ultrabook 14", "Workstation 16"}
        assert get("min_price=30000&max_price=60000") == {"Studio Headphones", "Desk Speaker"}
        assert get("category=audio&in_stock=1") == {"Studio Headphones", "Desk Speaker"}
        assert get("on_sale=1") == {"Travel Earbuds", "Ultrabook 14"}

    def test_sorting_keeps_sold_out_products_last(self, client, app):
        _catalog(app)
        names = _names(client.get("/api/catalog/products?sort=price-asc"))
        assert names == ["Desk Speaker", "Studio Headphones", "Ultrabook 14", "Workstation 16", "Travel Earbuds"]
        assert _names(client.get("/api/catalog/products?sort=price-desc"))[0] == "Workstation 16"

    def test_rating_filter_and_sort(self, client, app):
        _catalog(app)
        with app.app_context():
            user = User(email="r@example.com"); user.set_password("password123")
            db.session.add(user); db.session.flush()
            speaker = Item.query.filter_by(name="Desk Speaker").one()
            phones = Item.query.filter_by(name="Studio Headphones").one()
            db.session.add_all([Review(user_id=user.id, item_id=speaker.id, rating=5),
                                Review(user_id=user.id, item_id=phones.id, rating=3)])
            db.session.commit()
        assert _names(client.get("/api/catalog/products?rating=4")) == ["Desk Speaker"]
        assert _names(client.get("/api/catalog/products?sort=rating"))[:2] == ["Desk Speaker", "Studio Headphones"]

    def test_pagination_is_stable_and_complete(self, client, app):
        _catalog(app)
        first = client.get("/api/catalog/products?per_page=2&page=1").json
        second = client.get("/api/catalog/products?per_page=2&page=2").json
        third = client.get("/api/catalog/products?per_page=2&page=3").json
        assert (first["total"], first["pages"]) == (5, 3)
        seen = [i["id"] for page in (first, second, third) for i in page["items"]]
        assert len(seen) == len(set(seen)) == 5
        # A page past the end clamps to the last one instead of erroring.
        assert client.get("/api/catalog/products?per_page=2&page=99").json["page"] == 3

    def test_bad_parameters_are_ignored_not_fatal(self, client, app):
        _catalog(app)
        response = client.get("/api/catalog/products?min_price=abc&page=-4&sort=nonsense&per_page=9999")
        assert response.status_code == 200 and response.json["total"] == 5

    def test_facets_count_other_choices(self, client, app):
        _catalog(app)
        facets = client.get("/api/catalog/products?brand=acme").json["facets"]
        # Picking Acme doesn't hide Zenith from the brand list.
        assert {b["slug"]: b["count"] for b in facets["brands"]} == {"acme": 2, "zenith": 3}
        assert {c["slug"]: c["count"] for c in facets["categories"]} == {"audio": 1, "laptops": 1}


class TestSlugs:
    def test_unique_slug_adds_a_suffix(self, app):
        _catalog(app)
        with app.app_context():
            assert unique_slug(Item, "Desk Speaker") == "desk-speaker-2"
            assert unique_slug(Item, "Brand New Thing!") == "brand-new-thing"

    def test_created_products_get_a_slug_and_page_url(self, app):
        admin = admin_client(app)
        first = admin.post("/api/admin/items", json={"name": "USB-C Hub", "price": 9000}).json["item"]
        second = admin.post("/api/admin/items", json={"name": "USB-C Hub", "price": 9500}).json["item"]
        assert (first["slug"], second["slug"]) == ("usb-c-hub", "usb-c-hub-2")
        assert first["url"] == "/product/usb-c-hub"
