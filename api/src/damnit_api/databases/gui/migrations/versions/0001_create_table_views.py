"""Create the user, table_view and table_view_change tables.

Revision ID: 0001
Revises:
Create Date: 2026-11-30
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE user (
          username TEXT PRIMARY KEY,
          name     TEXT NOT NULL
        )
    """)
    op.execute("""
        CREATE TABLE table_view (
          id              TEXT PRIMARY KEY,
          proposal_number INTEGER NOT NULL,
          name            TEXT NOT NULL,
          created_by      TEXT REFERENCES user(username)
                            ON UPDATE CASCADE ON DELETE SET NULL,
          shared          BOOLEAN NOT NULL,
          is_default      BOOLEAN NOT NULL DEFAULT 0,
          layout          JSON NOT NULL
                            CONSTRAINT layout_is_json CHECK (json_valid(layout)),
          layout_version  INTEGER NOT NULL,
          created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at      DATETIME
        )
    """)
    op.execute("""
        CREATE UNIQUE INDEX one_default_view
          ON table_view (proposal_number) WHERE is_default
    """)
    op.execute("""
        CREATE TABLE table_view_change (
          id         INTEGER PRIMARY KEY,
          view_id    TEXT NOT NULL REFERENCES table_view(id) ON DELETE CASCADE,
          changed_by TEXT REFERENCES user(username)
                       ON UPDATE CASCADE ON DELETE SET NULL,
          changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          change     JSON NOT NULL,
          before     JSON NOT NULL,
          tab_id     TEXT,
          -- The sending tab's name for the gesture, so a resend is applied once.
          idempotency_key TEXT UNIQUE
        )
    """)
    # Each tab polls its view's changes every second; without it a quiet view's
    # poll scans every newer change of every other proposal.
    op.execute("""
        CREATE INDEX table_view_change_view ON table_view_change (view_id, id)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE table_view_change")
    op.execute("DROP TABLE table_view")
    op.execute("DROP TABLE user")
