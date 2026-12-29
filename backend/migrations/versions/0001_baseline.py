"""Establish a migration baseline without application tables."""

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    """Record the initial empty application schema."""


def downgrade() -> None:
    """No application objects to remove."""
