"""Require exactly one evidence source, validating existing rows on upgrade."""

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_check_constraint(
        op.f("ck_evidence_exactly_one_source"),
        "evidence",
        "(incident_id IS NOT NULL) <> (detection_id IS NOT NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(op.f("ck_evidence_exactly_one_source"), "evidence", type_="check")
