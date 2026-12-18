"""Add teaching data without rewriting w2 preferences."""
from alembic import op

revision = "w3"
down_revision = "w2"


def upgrade():
    for statement in (
        "CREATE TABLE studio (id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL)",
        "INSERT INTO studio VALUES(1,0)",
        """CREATE TABLE calendars (
            id TEXT PRIMARY KEY NOT NULL, version INTEGER UNIQUE NOT NULL,
            saved INTEGER NOT NULL, config TEXT NOT NULL)""",
        """CREATE TABLE classes (
            id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, subject TEXT NOT NULL,
            year TEXT NOT NULL, colour TEXT NOT NULL,
            status TEXT NOT NULL CHECK(status IN ('Active','Archived')))""",
        """CREATE TABLE rooms (
            id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE)""",
        """CREATE TABLE class_rooms (
            course TEXT REFERENCES classes NOT NULL, room TEXT REFERENCES rooms NOT NULL,
            active INTEGER NOT NULL CHECK(active IN (0,1)), PRIMARY KEY(course,room))""",
        """CREATE TABLE students (
            id TEXT PRIMARY KEY NOT NULL, first TEXT NOT NULL, surname TEXT NOT NULL,
            identifier TEXT, normalized TEXT UNIQUE)""",
        """CREATE TABLE aliases (
            name TEXT NOT NULL, student TEXT REFERENCES students NOT NULL, PRIMARY KEY(name,student))""",
        """CREATE TABLE enrolments (
            id TEXT PRIMARY KEY NOT NULL, course TEXT REFERENCES classes NOT NULL,
            student TEXT REFERENCES students NOT NULL, UNIQUE(course,student))""",
        """CREATE TABLE membership (
            enrolment TEXT REFERENCES enrolments NOT NULL, start TEXT NOT NULL, end TEXT,
            PRIMARY KEY(enrolment,start), CHECK(end IS NULL OR end>start))""",
        """CREATE TRIGGER distinct_dates BEFORE INSERT ON membership
            WHEN EXISTS (SELECT 1 FROM membership m WHERE m.enrolment=new.enrolment
            AND (new.end IS NULL OR m.start<new.end) AND (m.end IS NULL OR new.start<m.end))
            BEGIN SELECT RAISE(ABORT,'Overlapping enrolment'); END""",
    ):
        op.execute(statement)
