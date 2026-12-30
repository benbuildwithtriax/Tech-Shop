"""normalize user emails to lowercase; unique index on lower(email)

Revision ID: b7d2f19c4e83
Revises: a1c4e7b2d9f0
Create Date: 2026-10-19
"""
from alembic import op
import sqlalchemy as sa

revision = "b7d2f19c4e83"
down_revision = "a1c4e7b2d9f0"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()

    # 1. SAFETY CHECK FIRST. If two accounts differ only by case
    #    ("Alice@x.com" and "alice@x.com"), lowercasing would make them
    #    collide. Which one is the "real" account is a human decision
    #    (whose orders, which password?), so stop and say so rather than
    #    silently merging or deleting anyone.
    duplicates = connection.execute(sa.text(
        "SELECT lower(trim(email)) AS normalized, COUNT(*) AS n "
        "FROM users GROUP BY lower(trim(email)) HAVING COUNT(*) > 1"
    )).fetchall()
    if duplicates:
        listed = ", ".join(f"{row.normalized} ({row.n} accounts)" for row in duplicates)
        raise RuntimeError(
            "Cannot normalize emails: these addresses exist more than once "
            f"when case is ignored: {listed}. Resolve them manually, then re-run."
        )

    # 2. Normalize existing rows the same way NormalizedEmail does for
    #    new input (trim + lowercase), so old accounts can log in
    #    however the user types their address.
    connection.execute(sa.text("UPDATE users SET email = lower(trim(email))"))

    # 3. Backstop: no two emails may ever match case-insensitively again.
    op.create_index(
        "uq_users_email_lower", "users", [sa.text("lower(email)")], unique=True,
    )


def downgrade():
    # Only the index is reversible. The original capitalization wasn't
    # stored anywhere, so emails stay lowercase after a downgrade.
    op.drop_index("uq_users_email_lower", table_name="users")
