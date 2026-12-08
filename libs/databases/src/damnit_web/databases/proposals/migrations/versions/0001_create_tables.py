"""Create the tables of proposals.sqlite.

Revision ID: 0001
Revises:
Create Date: 2026-12-02
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE proposal_meta (
          updated_at             DATETIME NOT NULL,
          created_at             DATETIME NOT NULL,
          id                     INTEGER NOT NULL,
          number                 INTEGER NOT NULL,
          cycle                  VARCHAR NOT NULL,
          instrument             VARCHAR NOT NULL,
          path                   VARCHAR NOT NULL,
          title                  VARCHAR NOT NULL,
          principal_investigator VARCHAR NOT NULL,
          start_date             DATETIME,
          end_date               DATETIME,
          damnit_path            VARCHAR,
          damnit_paths_searched  JSON NOT NULL,
          proposal_read_only     BOOLEAN NOT NULL,
          damnit_path_last_check DATETIME,
          embargo_ends_at        DATETIME,
          open_data              BOOLEAN NOT NULL DEFAULT 0,
          details_read_at        DATETIME,
          PRIMARY KEY (id)
        )
    """)
    op.execute("""
        CREATE TABLE proposal_read_failure (
          number   INTEGER NOT NULL,
          tried_at DATETIME NOT NULL,
          failures INTEGER NOT NULL,
          PRIMARY KEY (number)
        )
    """)


def downgrade() -> None:
    op.execute("DROP TABLE proposal_read_failure")
    op.execute("DROP TABLE proposal_meta")
