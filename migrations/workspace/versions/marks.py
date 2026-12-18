"""w6. Preserve existing preferences and relationships."""
from alembic import op

revision = 'w6'
down_revision = 'w5'


def upgrade():
    for ddl in (
        """CREATE TABLE assessments(
           id TEXT PRIMARY KEY NOT NULL, course TEXT NOT NULL REFERENCES classes,
           year TEXT NOT NULL, term TEXT NOT NULL, position INTEGER NOT NULL,
           definition TEXT NOT NULL)""",
        """CREATE TABLE scores(
           enrolment TEXT NOT NULL REFERENCES enrolments, assessment TEXT NOT NULL REFERENCES assessments,
           field TEXT NOT NULL, revision INTEGER NOT NULL, value TEXT NOT NULL,
           PRIMARY KEY(enrolment,assessment,field,revision))""",
        """CREATE TABLE reports(
           id TEXT PRIMARY KEY NOT NULL, course TEXT NOT NULL REFERENCES classes,
           year TEXT NOT NULL, definition TEXT NOT NULL)""",
        """CREATE TABLE report_templates(id TEXT PRIMARY KEY NOT NULL, name TEXT NOT NULL, policy TEXT NOT NULL)""",
        """CREATE TABLE report_overrides(
           report TEXT NOT NULL REFERENCES reports, enrolment TEXT NOT NULL REFERENCES enrolments,
           grade TEXT NOT NULL, PRIMARY KEY(report,enrolment))""",
        """CREATE TABLE submissions(
           id TEXT PRIMARY KEY NOT NULL, report TEXT NOT NULL REFERENCES reports,
           saved INTEGER NOT NULL, revision INTEGER NOT NULL, payload TEXT NOT NULL)""",
        """CREATE TRIGGER immutable_report BEFORE UPDATE ON submissions
           BEGIN SELECT RAISE(ABORT,'Immutable report'); END""",
        """CREATE TRIGGER retained_report BEFORE DELETE ON submissions
           BEGIN SELECT RAISE(ABORT,'Immutable report'); END""",
    ):
        op.execute(ddl)
