"""Audio clips become opt-in.

Revision ID: 0006
Revises: 0005

Rows where the user never made a choice (audio_clips_changed_at is NULL) only held the
old default, so they are switched off. Choices the user made are kept.
"""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("user_consents", "audio_clips", server_default=sa.false())
    op.execute("UPDATE user_consents SET audio_clips = false WHERE audio_clips_changed_at IS NULL")


def downgrade() -> None:
    # Only the default is restored; consent is never switched back on for anyone.
    op.alter_column("user_consents", "audio_clips", server_default=sa.true())
