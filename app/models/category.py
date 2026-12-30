from app.extensions import db


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    # URL identifier for /category/<slug>. Generated from the name when
    # the category is created (services/catalog.unique_slug).
    slug = db.Column(db.String(100), unique=True, nullable=True, index=True)
    description = db.Column(db.String(300))
    sort_order = db.Column(db.Integer, nullable=False, default=0, server_default="0")

    # backref="category" lets us do item.category from the Item side
    # without writing a matching relationship() over there too.
    items = db.relationship("Item", backref="category", lazy=True)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "slug": self.slug, "description": self.description}
