from alembic import op
import sqlalchemy as s

revision = "i1"
down_revision = None

def upgrade():
    op.create_table("users",
        s.Column("id", s.Text, primary_key=True),
        s.Column("login", s.Text, unique=True, nullable=False),
        s.Column("password", s.Text, nullable=False),
        s.Column("role", s.Text, nullable=False),
        s.Column("state", s.Text, nullable=False),
        s.Column("epoch", s.Integer, nullable=False, server_default="0"),
        s.CheckConstraint("role IN ('admin','teacher')"),
        s.CheckConstraint("state IN ('pending','migrated','active','disabled','archived')"))
    op.create_table("registry",
        s.Column("owner", s.Text, s.ForeignKey("users.id"), primary_key=True),
        s.Column("store", s.Text, unique=True, nullable=False))
    op.create_table("sessions",
        s.Column("digest", s.Text, primary_key=True),
        s.Column("owner", s.Text, s.ForeignKey("users.id"), nullable=False),
        s.Column("created", s.Integer, nullable=False),
        s.Column("seen", s.Integer, nullable=False))
    op.create_table("jobs",
        s.Column("id", s.Text, primary_key=True),
        s.Column("owner", s.Text, s.ForeignKey("users.id"), nullable=False),
        s.Column("session", s.Text, nullable=False))
    op.create_table("audit",
        s.Column("id", s.Integer, primary_key=True),
        s.Column("kind", s.Text, nullable=False),
        s.Column("actor", s.Text, nullable=False),
        s.Column("stamp", s.Integer, nullable=False))
    op.create_table("throttle",
        s.Column("bucket",s.Text,primary_key=True),
        s.Column("count",s.Integer,nullable=False),
        s.Column("until",s.Integer,nullable=False))
    op.create_table("settings",
        s.Column("key", s.Text, primary_key=True),
        s.Column("value", s.Text, nullable=False))
