"""email verification: users.email_verified_at + email_verification_tokens

Revision ID: c5d2a8e7f3b9
Revises: b3f8d1c6e9a2
Create Date: 2026-10-20
"""
from alembic import op
import sqlalchemy as sa

revision = "c5d2a8e7f3b9"
down_revision = "b3f8d1c6e9a2"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("users", sa.Column("email_verified_at", sa.DateTime(), nullable=True))
    # Every EXISTING account counts as verified: they signed up before
    # verification existed, and have been shopping with these addresses.
    # Locking them out of checkout now would only punish real customers.
    # Only accounts created from here on start unverified.
    op.execute("UPDATE users SET email_verified_at = CURRENT_TIMESTAMP")

    op.create_table(
        "email_verification_tokens",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(), nullable=False),
        sa.Column("used_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("email_verification_tokens") as batch_op:
        batch_op.create_index(batch_op.f("ix_email_verification_tokens_user_id"), ["user_id"], unique=False)
        batch_op.create_index(batch_op.f("ix_email_verification_tokens_token_hash"), ["token_hash"], unique=True)


def downgrade():
    with op.batch_alter_table("email_verification_tokens") as batch_op:
        batch_op.drop_index(batch_op.f("ix_email_verification_tokens_token_hash"))
        batch_op.drop_index(batch_op.f("ix_email_verification_tokens_user_id"))
    op.drop_table("email_verification_tokens")
    op.drop_column("users", "email_verified_at")
