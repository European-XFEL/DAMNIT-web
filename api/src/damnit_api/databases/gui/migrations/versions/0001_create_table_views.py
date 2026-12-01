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
    # Each foreign key is a table-level clause on one line: a batch rebuild reads
    # ON DELETE and ON UPDATE back only from that form, and drops them otherwise.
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
          created_by      TEXT,
          shared          BOOLEAN NOT NULL,
          is_default      BOOLEAN NOT NULL DEFAULT 0,
          layout          JSON NOT NULL
                            CONSTRAINT layout_is_json CHECK (json_valid(layout)),
          layout_version  INTEGER NOT NULL,
          created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          updated_at      DATETIME,
          FOREIGN KEY (created_by) REFERENCES user(username) ON UPDATE CASCADE ON DELETE SET NULL
        )
    """)  # noqa: E501  # a FOREIGN KEY clause stays on one line, see above
    op.execute("""
        CREATE UNIQUE INDEX one_default_view
          ON table_view (proposal_number) WHERE is_default
    """)
    op.execute("""
        CREATE TABLE table_view_change (
          id         INTEGER PRIMARY KEY,
          view_id    TEXT NOT NULL,
          changed_by TEXT,
          changed_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
          change     JSON NOT NULL,
          before     JSON NOT NULL,
          tab_id     TEXT,
          -- The sending tab's name for the gesture, so a resend is applied once.
          idempotency_key TEXT UNIQUE,
          FOREIGN KEY (view_id) REFERENCES table_view(id) ON DELETE CASCADE,
          FOREIGN KEY (changed_by) REFERENCES user(username) ON UPDATE CASCADE ON DELETE SET NULL
        )
    """)  # noqa: E501  # a FOREIGN KEY clause stays on one line, see above
    # Each tab polls its view's changes every second; without it a quiet view's
    # poll scans every newer change of every other proposal.
    op.execute("""
        CREATE INDEX table_view_change_view ON table_view_change (view_id, id)
    """)


def downgrade() -> None:
    op.execute("DROP TABLE table_view_change")
    op.execute("DROP TABLE table_view")
    op.execute("DROP TABLE user")
