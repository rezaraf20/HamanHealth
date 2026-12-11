"""Watch / health-store connections and device-first daily numbers.

- device_connections: the user's consent to import from Health Connect / HealthKit.
- daily_health_summary is replaced (same columns): for steps and sleep, a day that has
  readings from a health store uses only those, so a watch and a typed-in number are not
  added together. Typed-in readings stay in health_observations and in the timeline.

Nothing existing is altered. Downgrade restores the 0002 view and drops the table.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11
"""
import importlib.util
import pathlib

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

_DEVICE = "o.source IN ('health_connect', 'healthkit')"

_OLD_TAIL = """FROM health_observations o
GROUP BY o.user_id, o.local_date, o.metric, o.unit"""

_NEW_TAIL = f"""FROM (
    SELECT o.*,
           MIN(CASE WHEN {_DEVICE} THEN 0 ELSE 1 END)
               OVER (PARTITION BY o.user_id, o.local_date, o.metric) AS best_rank
    FROM health_observations o
) o
WHERE o.metric NOT IN ('activity.steps', 'sleep.duration')
   OR (CASE WHEN {_DEVICE} THEN 0 ELSE 1 END) = o.best_rank
GROUP BY o.user_id, o.local_date, o.metric, o.unit"""


def _view_from_0002() -> str:
    path = pathlib.Path(__file__).with_name("0002_cough_data_integration.py")
    spec = importlib.util.spec_from_file_location("migration_0002", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.DAILY_HEALTH_SUMMARY


def upgrade() -> None:
    op.create_table(
        "device_connections",
        sa.Column("user_id", sa.BigInteger(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("platform", sa.String(16), primary_key=True),
        sa.Column("connected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_sync_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scopes", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=True),
        sa.Column("consent_version", sa.String(16), nullable=True),
    )
    view = _view_from_0002()
    assert _OLD_TAIL in view and view.startswith("\nCREATE VIEW") or view.lstrip().startswith("CREATE VIEW")
    assert _OLD_TAIL in view, "0002 view changed shape; update this migration"
    op.execute(view.replace("CREATE VIEW", "CREATE OR REPLACE VIEW", 1).replace(_OLD_TAIL, _NEW_TAIL))


def downgrade() -> None:
    op.execute(_view_from_0002().replace("CREATE VIEW", "CREATE OR REPLACE VIEW", 1))
    op.drop_table("device_connections")
