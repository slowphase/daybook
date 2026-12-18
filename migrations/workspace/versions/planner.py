"""Append-only planning records and weekly task changes."""
from alembic import op

revision = "w5"
down_revision = "w4"


def upgrade():
    for statement in (
        """CREATE TABLE writing (
          id TEXT PRIMARY KEY NOT NULL, kind TEXT NOT NULL CHECK(kind IN ('lesson','day','pad')),
          day TEXT NOT NULL, occurrence TEXT REFERENCES occurrences, years TEXT NOT NULL,
          detached INTEGER NOT NULL DEFAULT 0 CHECK(detached IN (0,1)),
          CHECK((kind='lesson')=(occurrence IS NOT NULL)))""",
        "CREATE UNIQUE INDEX lesson_link ON writing(occurrence) WHERE detached=0",
        "CREATE UNIQUE INDEX dated_text ON writing(kind,day) WHERE occurrence IS NULL",
        """CREATE TABLE writing_versions (
          item TEXT NOT NULL REFERENCES writing, revision INTEGER NOT NULL,
          body TEXT NOT NULL, done INTEGER NOT NULL, context TEXT NOT NULL,
          PRIMARY KEY(item,revision))""",
        """CREATE TABLE task_versions (
          task TEXT NOT NULL, revision INTEGER NOT NULL, monday TEXT NOT NULL,
          body TEXT NOT NULL, position INTEGER NOT NULL, completed TEXT, deleted INTEGER NOT NULL,
          years TEXT NOT NULL, PRIMARY KEY(task,revision))""",
        "CREATE INDEX task_week ON task_versions(monday,task)",
    ):
        op.execute(statement)
