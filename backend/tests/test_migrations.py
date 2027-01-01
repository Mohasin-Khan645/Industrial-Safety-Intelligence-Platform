from io import StringIO
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import CheckConstraint, Column, ForeignKey, Integer, MetaData, Table

from app.db.base import Base


def test_migration_history_and_offline_generation(alembic_ini: Path) -> None:
    history = StringIO()
    sql = StringIO()
    config = Config(alembic_ini, stdout=history, output_buffer=sql)
    command.history(config)
    assert "0001" in history.getvalue()
    assert "0006" in history.getvalue()
    assert "0007" in history.getvalue()
    assert "0008" in history.getvalue()
    assert "0009" in history.getvalue()
    command.upgrade(config, "head", sql=True)
    generated_sql = " ".join(sql.getvalue().split())
    assert "alembic_version" in generated_sql
    assert "0001" in generated_sql
    assert "CREATE TABLE alerts" in generated_sql
    assert "ADD COLUMN description TEXT" in generated_sql
    assert "ck_alerts_acknowledged_lifecycle_details" in generated_sql
    assert "ck_alerts_escalated_lifecycle_details" in generated_sql
    assert (
        "status != 'acknowledged' OR (acknowledged_at IS NOT NULL AND acknowledged_by IS NOT NULL)"
        in generated_sql
    )
    assert (
        "status != 'escalated' OR (escalated_at IS NOT NULL AND escalated_by IS NOT NULL)"
        in generated_sql
    )
    assert "uq_alerts_detection_id" in generated_sql
    assert "uq_alerts_incident_id" in generated_sql
    assert "uq_notifications_recipient_event" in generated_sql
    assert "fk_notifications_alert_factory_alerts" in generated_sql
    assert "CREATE TABLE evidence" in generated_sql
    assert "ADD CONSTRAINT ck_evidence_exactly_one_source CHECK" in generated_sql
    assert "ck_evidence_lifecycle_consistency" in generated_sql
    assert "ck_evidence_file_extension" in generated_sql
    assert "fk_evidence_incident_factory_incidents" in generated_sql
    assert "fk_evidence_detection_factory_detections" in generated_sql


def test_metadata_names_constraints_consistently() -> None:
    metadata = MetaData(naming_convention=Base.metadata.naming_convention)
    Table("parent", metadata, Column("id", Integer, primary_key=True))
    child = Table(
        "child",
        metadata,
        Column("id", Integer, primary_key=True),
        Column("parent_id", ForeignKey("parent.id"), index=True),
        Column("sequence", Integer, unique=True),
        CheckConstraint("sequence >= 0", name="positive_sequence"),
    )
    assert {constraint.name for constraint in child.constraints} == {
        "pk_child",
        "fk_child_parent_id_parent",
        "uq_child_sequence",
        "ck_child_positive_sequence",
    }
    assert {index.name for index in child.indexes} == {"ix_child_parent_id"}
