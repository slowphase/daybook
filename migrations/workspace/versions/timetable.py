"""Recurring assignments and stable civil-date identities."""
from alembic import op

revision = "w4"
down_revision = "w3"


def upgrade():
    for statement in (
        "ALTER TABLE studio ADD COLUMN frozen_through TEXT NOT NULL DEFAULT ''",
        """CREATE TABLE templates (
            year TEXT PRIMARY KEY NOT NULL, slots TEXT NOT NULL)""",
        """CREATE TABLE school_days (
            day TEXT PRIMARY KEY NOT NULL, context TEXT NOT NULL)""",
        """CREATE TABLE occurrences (
            id TEXT PRIMARY KEY NOT NULL, day TEXT NOT NULL, period TEXT NOT NULL,
            course TEXT, room TEXT, snapshot TEXT NOT NULL,
            UNIQUE(day,period), FOREIGN KEY(course,room) REFERENCES class_rooms(course,room))""",
        """CREATE TABLE occurrence_versions (
            occurrence TEXT NOT NULL REFERENCES occurrences, revision INTEGER NOT NULL,
            snapshot TEXT NOT NULL, PRIMARY KEY(occurrence,revision))""",
    ):
        op.execute(statement)
