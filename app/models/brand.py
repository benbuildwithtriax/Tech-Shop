from app.extensions import db


class Brand(db.Model):
    """A manufacturer. Products point here through Item.brand_id, which is
    what powers the brand filter and the /brand/<slug> collection pages."""
    __tablename__ = "brands"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), unique=True, nullable=False)
    slug = db.Column(db.String(100), unique=True, nullable=False, index=True)
    description = db.Column(db.String(300))

    items = db.relationship("Item", backref="brand", lazy=True)

    def to_dict(self):
        return {"id": self.id, "name": self.name, "slug": self.slug, "description": self.description}
