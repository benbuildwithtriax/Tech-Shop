from app.extensions import db
from app.utils.time import utcnow


class ItemImage(db.Model):
    """One row per gallery photo. display_order is just insertion order —
    lowest number is the cover shot (see Item.get_image_url()). No
    separate is_primary flag: that would be a second source of truth
    we'd have to keep in sync every time images are added, deleted, or
    reordered, for a fact that "lowest display_order" already tells us.
    """
    __tablename__ = "item_images"

    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("items.id"), nullable=False, index=True)
    image_url = db.Column(db.String(500), nullable=False)
    display_order = db.Column(db.Integer, nullable=False, default=0)
    created_at = db.Column(db.DateTime, default=utcnow)

    def to_dict(self):
        return {
            "id": self.id,
            "image_url": self.image_url,
            "display_order": self.display_order,
        }