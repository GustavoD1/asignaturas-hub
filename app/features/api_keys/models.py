from app import db
from app.features.auth.models import utc_now_naive


class ApiKey(db.Model):
    __tablename__ = "api_key"

    id = db.Column(db.Integer, primary_key=True)

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("user.id"),
        nullable=False,
    )

    name = db.Column(db.String(100), nullable=False)

    key_hash = db.Column(
        db.String(64),
        unique=True,
        nullable=False,
        index=True,
    )

    scopes = db.Column(db.JSON, nullable=False)

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=utc_now_naive,
    )

    revoked_at = db.Column(db.DateTime, nullable=True)

    user = db.relationship("User", backref="api_keys")
