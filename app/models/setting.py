from app.extensions import db


class Setting(db.Model):
    """Storefront settings an admin can change without a deploy. One row
    per key, value stored as JSON text. Read and written only through
    services/settings.py, which also knows the defaults and validation."""
    __tablename__ = "settings"

    key = db.Column(db.String(60), primary_key=True)
    value = db.Column(db.Text, nullable=False)
