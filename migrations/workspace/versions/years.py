"""w8 retains the original teaching tables intact for the pre-rollover years."""
from alembic import op

revision="w8"
down_revision="w7"


def upgrade():
    op.execute("""CREATE TABLE academic_spaces(
      id TEXT PRIMARY KEY NOT NULL, source TEXT NOT NULL, created INTEGER NOT NULL,
      choices TEXT NOT NULL, proof TEXT UNIQUE NOT NULL)""")
