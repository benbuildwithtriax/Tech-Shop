from app.extensions import db
from app.utils.time import utcnow, as_aware_utc


class NewsletterSubscriber(db.Model):
    __tablename__ = "newsletter_subscribers"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    def to_dict(self):
        return {"id": self.id, "email": self.email, "created_at": as_aware_utc(self.created_at).isoformat()}
