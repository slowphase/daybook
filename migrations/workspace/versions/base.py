from alembic import op
import sqlalchemy as s

revision = "w1"
down_revision = None

def upgrade():
    op.create_table("preferences",
        s.Column("id", s.Integer, primary_key=True),
        s.Column("owner", s.Text, nullable=False),
        s.Column("theme", s.Text, nullable=False, server_default="Lagoon"),
        s.Column("mode", s.Text, nullable=False, server_default="dark"),
        s.CheckConstraint("id=1",name="single_owner"))
