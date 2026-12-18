from alembic import op
import sqlalchemy as s

revision = "w2"
down_revision = "w1"

def upgrade():
    with op.batch_alter_table("preferences", recreate="always") as batch:
        batch.add_column(s.Column("revision", s.Integer, nullable=False, server_default="0"))
