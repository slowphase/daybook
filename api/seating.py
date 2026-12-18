"""Workspace-private classroom versioning. Caller owns the revision-checked transaction."""
import json
import math
from typing import Annotated, Literal
from pydantic import Field
from .calendar import Model, civil
from .roster import clean, norm
from .store import sql, one, require, uid

ID = Annotated[str, Field(pattern='^[a-f0-9]{32}$')]
Name = Annotated[str, Field(min_length=1,max_length=80)]
FIXTURES = {'Whiteboard','Door','Cupboard','Fixture','Teacher desk'}


class Link(Model):
    course: ID
    name: Name


class Pair(Model):
    course: ID
    room: ID


class Furniture(Model):
    id: ID
    kind: Literal['Single desk','Double desk','Laboratory bench','Group table','Teacher desk',
                  'Custom','Whiteboard','Door','Cupboard','Fixture']
    label: Name
    x: int = Field(ge=0,le=1200)
    y: int = Field(ge=0,le=840)
    width: int = Field(ge=48,le=1200)
    height: int = Field(ge=28,le=840)
    angle: int = Field(ge=-360,le=360)
    seats: list[ID] = Field(max_length=16)


class Layout(Pair):
    items: list[Furniture] = Field(max_length=120)
    reviewed: list[ID] = Field(default_factory=list)


class Placement(Model):
    seat: ID
    member: ID
    locked: bool


class Arrangement(Pair):
    id: ID|None = None
    year: ID
    name: Name
    day: str
    layout: int
    places: list[Placement] = Field(max_length=500)
    release: list[ID] = Field(default_factory=list)


class Switch(Pair):
    id: ID
    successor: ID|None = None


READ={'seating':Pair}
WRITE={'linkRoom':Link,'layout':Layout,'saveSeating':Arrangement,'activatePlan':Switch,'archivePlan':Switch}


def objects(items):
    result={}
    for item in items:
        f=Furniture.model_validate(item)
        require(f.x+f.width<=1200 and f.y+f.height<=840,422,'Keep furniture inside the room.')
        angle=math.radians(f.angle)
        cos,sin=abs(math.cos(angle)),abs(math.sin(angle))
        dx=(cos*f.width+sin*f.height-f.width)/2
        dy=(sin*f.width+cos*f.height-f.height)/2
        require(dx<=min(f.x,1200-f.x-f.width)+1e-6 and dy<=min(f.y,840-f.y-f.height)+1e-6,
                422,'Move rotated furniture inside the room.')
        require(not f.seats or f.kind not in FIXTURES,422,'Fixtures cannot have seats.')
        for key in [f.id,*f.seats]:
            require(key not in result,422,'Duplicate seat or furniture.')
            result[key]=None if key==f.id else f.id
    return result


def seats(items):
    return {s for i in items for s in i['seats']}


def verify(w,deep=True):
    require(not one(w,"""SELECT 1 FROM seating_plans p LEFT JOIN seating_selection s
        ON s.course=p.course AND s.room=p.room WHERE p.archived=0 AND s.plan IS NULL LIMIT 1""")
        and not one(w,"""SELECT 1 FROM seating_selection s JOIN seating_plans p ON p.id=s.plan
        WHERE p.archived=1 LIMIT 1"""),409,'Invalid active plan selection.')
    if not deep:return
    require(not one(w,"""SELECT 1 FROM seating_plans p WHERE NOT EXISTS
        (SELECT 1 FROM arrangements a WHERE a.plan=p.id) LIMIT 1"""),409)
    for room,items in sql(w,"SELECT room,items FROM layouts"):
        for key,parent in objects(json.loads(items)).items():
            require(one(w,"SELECT 1 FROM room_objects WHERE room=:r AND id=:k AND parent IS :p",
                        r=room,k=key,p=parent),409)
    for roster,items,seat,member,course,actual in sql(w,"""SELECT a.roster,l.items,t.seat,t.member,p.course,e.course
        FROM placements t JOIN arrangements a USING(plan,version) JOIN seating_plans p ON p.id=a.plan
        JOIN enrolments e ON e.id=t.member JOIN layouts l ON l.room=a.room AND l.version=a.layout"""):
        require(course==actual and seat in seats(json.loads(items)) and
                member in {r['id'] for r in json.loads(roster)},409,'Invalid placement.')


def read(w,d):
    require(one(w,'SELECT 1 FROM class_rooms WHERE course=:cid AND room=:r',cid=d.course,r=d.room),404,'Room unavailable.')
    layouts=[dict(version=v,items=json.loads(raw)) for v,raw in sql(w,
        'SELECT version,items FROM layouts WHERE room=:r ORDER BY version DESC',r=d.room)]
    plans=[]
    for p in sql(w,"""SELECT p.*,s.plan IS NOT NULL AS selected FROM seating_plans p
          LEFT JOIN seating_selection s ON s.plan=p.id WHERE p.room=:r ORDER BY p.archived,p.rowid""",r=d.room).mappings():
        if p['course']!=d.course and p['archived']:continue
        versions=[]
        for row in sql(w,'SELECT * FROM arrangements WHERE plan=:i ORDER BY version DESC',i=p['id']).mappings():
            places=[dict(seat=k,member=m,locked=bool(b)) for k,m,b in sql(w,
                'SELECT seat,member,locked FROM placements WHERE plan=:p AND version=:v',p=p['id'],v=row['version'])]
            if p['course']!=d.course:
                # Other classes contribute removal counts only. Never send their rosters or member IDs.
                versions.append(dict(name=row['name'],places=[dict(seat=x['seat'],locked=x['locked']) for x in places]))
                break
            versions.append({**row,'roster':json.loads(row['roster']),'places':places})
        plans.append(dict(**p,versions=versions))
    return dict(layouts=layouts,plans=plans)


def layout(w,d,state,v):
    items=[f.model_dump() for f in d.items]
    prior=objects(state['layouts'][0]['items']) if state['layouts'] else {}
    current=objects(items)
    lost=seats(state['layouts'][0]['items'])-seats(items) if prior else set()
    affected={p['id'] for p in state['plans'] if not p['archived'] and
              any(x['seat'] in lost for x in p['versions'][0]['places'])}
    require(affected==set(d.reviewed),409,'Review plans with occupied seats. Existing plans will keep their layouts.')
    for key,parent in current.items():
        if key in prior:
            require(prior[key]==parent,422,'Seat identity changed.')
        else:
            require(not one(w,'SELECT 1 FROM room_objects WHERE id=:i',i=key),422,'Use fresh identities.')
            sql(w,'INSERT INTO room_objects VALUES(:i,:r,:p)',i=key,r=d.room,p=parent)
    sql(w,'INSERT INTO layouts VALUES(:r,:v,:j)',r=d.room,v=v,j=json.dumps(items))


def arrange(w,d,state,old,v,config):
    civil(d.day)
    require(any(y.id==d.year and y.start<=d.day<=y.end for y in config.years),422,'Choose a date in this academic year.')
    clean(d.name)
    require(not old or old['year']==d.year,422,'Plan belongs to another year.')
    roster=[dict(r) for r in sql(w,"""SELECT e.id,s.first,s.surname FROM enrolments e JOIN membership m
        ON m.enrolment=e.id JOIN students s ON s.id=e.student WHERE e.course=:cid AND m.start<=:d
        AND (m.end IS NULL OR m.end>:d) ORDER BY s.surname,s.first""",cid=d.course,d=d.day).mappings()]
    members={r['id'] for r in roster}
    target=next((l for l in state['layouts'] if l['version']==d.layout),None)
    require(target,422,'Choose a saved layout for this room.')
    valid=seats(target['items'])
    assigned={x.member:x.seat for x in d.places}
    require(len(assigned)==len(d.places)==len(set(assigned.values())) and
            assigned.keys()<=members and set(assigned.values())<=valid,422,'Check seats and current enrolments.')
    if old:
        previous=old['versions'][0]
        keep={(x.member,x.seat) for x in d.places if x.locked}
        released={x['member'] for x in previous['places'] if
                  (x['locked'] and (x['member'],x['seat']) not in keep) or
                  (x['seat'] not in valid or x['member'] not in members)}
        require(set(d.release)==released,409,'Review removed or unlocked assignments first.')
    key=d.id or uid()
    if not old:
        sql(w,'INSERT INTO seating_plans VALUES(:i,:cid,:r,:y,0)',i=key,cid=d.course,r=d.room,y=d.year)
        sql(w,'INSERT OR IGNORE INTO seating_selection VALUES(:cid,:r,:i)',cid=d.course,r=d.room,i=key)
    sql(w,'INSERT INTO arrangements VALUES(:i,:v,:r,:l,:n,:d,:s)',i=key,v=v,r=d.room,l=d.layout,
        n=d.name,d=d.day,s=json.dumps(roster))
    for x in d.places:
        sql(w,'INSERT INTO placements VALUES(:i,:v,:s,:m,:b)',i=key,v=v,s=x.seat,m=x.member,b=x.locked)
    return key


def execute(w,op,d,v,config):
    if op=='linkRoom':
        require(one(w,"SELECT 1 FROM classes WHERE id=:cid AND status='Active'",cid=d.course),404)
        name=clean(d.name)
        sql(w,'INSERT OR IGNORE INTO rooms VALUES(:i,:n,:k)',i=uid(),n=name,k=norm(name))
        room=sql(w,'SELECT id FROM rooms WHERE normalized=:n',n=norm(name)).scalar_one()
        require(sql(w,'SELECT count(*) FROM class_rooms WHERE course=:cid AND active=1',cid=d.course).scalar()<30,422,'Room limit reached.')
        sql(w,"""INSERT INTO class_rooms VALUES(:cid,:r,1) ON CONFLICT(course,room)
            DO UPDATE SET active=1""",cid=d.course,r=room)
        return room
    state=read(w,d)
    if op=='seating':return state
    require(one(w,"""SELECT 1 FROM classes c JOIN class_rooms l ON c.id=l.course WHERE l.course=:cid
        AND l.room=:r AND c.status='Active' AND l.active=1""",cid=d.course,r=d.room),409,'Inactive association.')
    key=getattr(d,'id',None)
    live={p['id']:p for p in state['plans'] if p['course']==d.course and not p['archived']}
    require(key is None or key in live,404,'Plan unavailable.')
    if op=='layout':layout(w,d,state,v)
    elif op=='saveSeating':key=arrange(w,d,state,live.get(key),v,config)
    elif op=='activatePlan':
        sql(w,'UPDATE seating_selection SET plan=:i WHERE course=:cid AND room=:r',i=key,cid=d.course,r=d.room)
    else:
        sql(w,'UPDATE seating_plans SET archived=1 WHERE id=:i',i=key)
        if live[key]['selected']:
            if len(live)>1:
                require(d.successor in live and d.successor!=key,422,'Select a successor.')
                sql(w,'UPDATE seating_selection SET plan=:i WHERE plan=:old',i=d.successor,old=key)
            else:sql(w,'DELETE FROM seating_selection WHERE plan=:i',i=key)
        key=None
    verify(w,False)
    return key
