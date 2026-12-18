"""Authenticated operations within a single already-selected workspace transaction."""
from typing import Literal
from pydantic import Field, ValidationError
from . import years, seating, marks, planner, roster, timetable as tt
from .auth import now
from .calendar import bind, Calendar, Model, validate, preview, today, describe
from .store import Problem, require, sql, one, uid


class Command(Model):
    space: str=""
    op: str
    revision: int=Field(ge=0)
    data: dict
    confirm: str=Field(default="",pattern=r"^[a-f0-9]{0,64}$")


class Course(Model):
    id: str|None=None
    name: str=Field(min_length=1,max_length=80)
    subject: str=Field(min_length=1,max_length=80)
    year: str=Field(min_length=1,max_length=40)
    colour: str=Field(pattern=r"^#[a-fA-F0-9]{6}$")
    status: Literal["Active","Archived"]
    rooms: list[str]=Field(max_length=30)


class Member(Model):
    course: str
    day: str
    id: str


class Person(Model):
    first: str
    surname: str
    identifier: str=""
    id: str|None=None
    course: str|None=None
    day: str|None=None
    distinct: bool=False


class Preview(Model):
    config: Calendar
    day: str


class History(Model):
    id: str


def current(w):
    raw=sql(w,"SELECT config FROM calendars ORDER BY version DESC LIMIT 1").scalar()
    return Calendar.model_validate_json(raw) if raw else Calendar()


def snapshot(w,space=""):
    years.select(w,space)
    choices=years.catalog(w)
    def rows(statement):
        return [dict(row) for row in sql(w,statement).mappings()]
    calendar=current(w)
    day=today(calendar)
    students=rows("SELECT id,first,surname,identifier FROM students")
    students.sort(key=lambda s:(roster.norm(s["surname"]),roster.norm(s["first"]),s["id"]))
    return dict(spaces=choices,space=space,**tt.overview(w,calendar,day),revision=sql(w,"SELECT revision FROM studio").scalar_one(),
                calendar=calendar.model_dump(),today=day,info=describe(calendar,day),
                history=rows("SELECT id,version,saved FROM calendars ORDER BY version DESC"),
                classes=rows("SELECT * FROM classes ORDER BY name COLLATE NOCASE"),
                rooms=rows("SELECT id,name FROM rooms ORDER BY normalized"),
                links=rows("SELECT course,room FROM class_rooms WHERE active=1"),
                pastRooms=rows("SELECT course,room FROM class_rooms WHERE active=0"),
                students=students,spans=rows("""SELECT e.id,e.course,e.student,m.start,m.end
                    FROM enrolments e JOIN membership m ON e.id=m.enrolment ORDER BY m.start DESC"""))


def save_class(w,data):
    values=data.model_dump(exclude={"rooms","id"})
    if data.id is None:
        ident=uid()
        sql(w,"INSERT INTO classes VALUES(:i,:name,:subject,:year,:colour,:status)",i=ident,**values)
    else:
        ident=data.id
        require(sql(w,"""UPDATE classes SET name=:name,subject=:subject,year=:year,colour=:colour,
                status=:status WHERE id=:i""",i=ident,**values).rowcount==1,404,"Class unavailable.")
    sql(w,"UPDATE class_rooms SET active=0 WHERE course=:cid",cid=ident)
    for name in data.rooms:
        normalized=roster.norm(roster.clean(name))
        sql(w,"INSERT OR IGNORE INTO rooms VALUES(:i,:n,:k)",i=uid(),n=name,k=normalized)
        sql(w,"""INSERT INTO class_rooms SELECT :cid,id,1 FROM rooms WHERE normalized=:k
                 ON CONFLICT(course,room) DO UPDATE SET active=1""",cid=ident,k=normalized)
    return ident


def save_student(w,p):
    person=p.model_dump(include={"first","surname","identifier"})
    if p.id is not None:
        require(p.course is None and p.day is None,422)
        return roster.student(w,person,p.id)
    require(p.course and p.day,422,"Choose a class and date.")
    if not p.distinct:
        require(not one(w,"SELECT student FROM aliases WHERE name=:n LIMIT 1",n=roster.key(person)),
                409,"Name already recorded. Choose the existing student or confirm a distinct student.")
    sid=roster.student(w,person)
    roster.join(w,p.course,sid,p.day)
    return sid


commands={"rollover":years.Setup,**seating.READ,**seating.WRITE,**marks.READ,**marks.WRITE,**planner.READ,**planner.WRITE,"timetable":tt.Template,"dated":tt.Override,"agenda":tt.DateQuery,"class":Course,"student":Person,"join":Member,"leave":Member,"calendar":Calendar,
          "preview":Preview,"history":History,"columns":roster.File,"review":roster.Mapping,"commit":roster.Commit}
reads={*seating.READ,*marks.READ,*planner.READ,"agenda","preview","history","columns","review"}


def execute(w,command,token):
    op=command.op
    require(op in commands,422,"Unknown operation.")
    try:
        data=commands[op].model_validate(command.data)
        data.model_dump_json()
    except (ValidationError,ValueError,UnicodeError):
        raise Problem(422,"Check required fields, values and lengths.") from None
    version=sql(w,"SELECT revision FROM studio").scalar_one()
    require(command.revision==version,409,"Workspace changed. Reopen this page before saving.")
    years.select(w,command.space)
    if op=="rollover":
        return years.rollover(w,command,data,token)
    if op in seating.READ:return seating.read(w,data)
    if op in marks.READ or op in marks.WRITE:return marks.execute(w,op,data,version)
    if op=="find":return planner.search(w,data)
    if op=="plan" or op in planner.WRITE:
        cfg=current(w)
        local=today(cfg)
        if op in planner.WRITE:
            planner.mutate(w,cfg,op,data,version+1,local)
            sql(w,"UPDATE studio SET revision=revision+1")
            version+=1
        return dict(revision=version,plan=planner.plan(w,cfg,data.day,local))
    if op=="preview":return dict(days=preview(validate(data.config),data.day))
    if op=="history":
        row=one(w,"SELECT config FROM calendars WHERE id=:i",i=data.id)
        require(row,404,"Revision unavailable.")
        return dict(config=Calendar.model_validate_json(row["config"]).model_dump())
    if op=="columns":return dict(headers=roster.parse(data.content)[0])
    if op=="review":return roster.review(w,data,version,token)
    if op=="agenda":return tt.agenda(w,current(w),data.day)
    changed=None
    if op in seating.WRITE:changed=seating.execute(w,op,data,version+1,current(w))
    if op in ("calendar","class","timetable"):
        old=current(w)
        sql(w,"SAVEPOINT regeneration")
    if op=="calendar":
        config=bind(validate(data),current(w))
        years.check_calendar(w,command.space,config)
        config=config.model_dump_json()
        require(len(config.encode())<=180000,413,"Calendar is too large.")
        sql(w,"INSERT INTO calendars VALUES(:i,:v,:t,:j)",i=uid(),v=version+1,t=now(),j=config)
    elif op=="class":changed=save_class(w,data)
    elif op=="student":changed=save_student(w,data)
    elif op=="join":roster.join(w,data.course,data.id,data.day)
    elif op=="leave":roster.leave(w,data.course,data.id,data.day)
    elif op=="commit":roster.commit(w,data,version,token)
    elif op=="dated":tt.override(w,current(w),data,version+1)
    if op in ("calendar","class","timetable"):
        review=tt.regenerate(w,old,current(w),command,data,token)
        if review:sql(w,"ROLLBACK TO regeneration")
        sql(w,"RELEASE regeneration")
        if review:return review
    sql(w,"UPDATE studio SET revision=revision+1")
    state=snapshot(w,command.space)
    if op=="dated":state["dated"]=tt.agenda(w,current(w),sql(w,"SELECT day FROM occurrences WHERE id=:i",i=data.id).scalar_one())
    if changed:state['changed']=changed
    return state
