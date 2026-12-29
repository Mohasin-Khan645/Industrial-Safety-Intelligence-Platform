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
    command.upgrade(config, "head", sql=True)
    assert "alembic_version" in sql.getvalue()
    assert "0001" in sql.getvalue()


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
