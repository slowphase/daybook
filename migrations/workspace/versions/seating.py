"""Separate room geometry, immutable assignment revisions and active selection."""
from alembic import op

revision = 'w7'
down_revision = 'w6'


def upgrade():
    for ddl in (
        """CREATE TABLE layouts(room TEXT NOT NULL REFERENCES rooms, version INTEGER NOT NULL,
           items TEXT NOT NULL, PRIMARY KEY(room,version))""",
        """CREATE TABLE room_objects(id TEXT PRIMARY KEY NOT NULL, room TEXT NOT NULL REFERENCES rooms,
           parent TEXT REFERENCES room_objects)""",
        """CREATE TABLE seating_plans(id TEXT PRIMARY KEY NOT NULL, course TEXT NOT NULL,
           room TEXT NOT NULL, year TEXT NOT NULL, archived INTEGER NOT NULL CHECK(archived IN (0,1)),
           FOREIGN KEY(course,room) REFERENCES class_rooms, UNIQUE(course,room,id), UNIQUE(room,id))""",
        """CREATE TABLE seating_selection(course TEXT NOT NULL, room TEXT NOT NULL, plan TEXT NOT NULL,
           PRIMARY KEY(course,room), FOREIGN KEY(course,room,plan) REFERENCES seating_plans(course,room,id))""",
        """CREATE TABLE arrangements(plan TEXT NOT NULL, version INTEGER NOT NULL, room TEXT NOT NULL,
           layout INTEGER NOT NULL, name TEXT NOT NULL, day TEXT NOT NULL, roster TEXT NOT NULL,
           PRIMARY KEY(plan,version), FOREIGN KEY(room,plan) REFERENCES seating_plans(room,id),
           FOREIGN KEY(room,layout) REFERENCES layouts(room,version))""",
        """CREATE TABLE placements(plan TEXT NOT NULL, version INTEGER NOT NULL,
           seat TEXT NOT NULL REFERENCES room_objects, member TEXT NOT NULL REFERENCES enrolments,
           locked INTEGER NOT NULL CHECK(locked IN (0,1)), PRIMARY KEY(plan,version,seat),
           UNIQUE(plan,version,member), FOREIGN KEY(plan,version) REFERENCES arrangements(plan,version))"""
    ):
        op.execute(ddl)
    for table in ('layouts','room_objects','arrangements','placements'):
        for action in ('UPDATE','DELETE'):
            op.execute(f"""CREATE TRIGGER keep_{table}_{action} BEFORE {action} ON {table}
                BEGIN SELECT RAISE(ABORT,'Retained classroom history'); END""")
