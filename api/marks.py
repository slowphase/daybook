"""All IDs resolved inside the caller's authenticated studio transaction."""
import json
import re
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

from .auth import now
from .calendar import Model
from .store import sql, one, require, uid
from .grading import (Boundary, Policy, STATUS, NUMERIC, check_scale, grade, number,
                      positive, results, rounded)


class Scope(Model):
    course: str
    year: str


class FieldSpec(Model):
    id: str=''
    name: str=Field(min_length=1,max_length=80)
    kind: Literal['Marks','Percent','Grade','Text','Criterion','Auto grade','Auto %']
    maximum: str='100'
    hidden: bool=False


class Group(Scope):
    term: str
    id: str=''
    name: str=Field(min_length=1,max_length=80)
    weight: str='1'
    source: int=Field(ge=-1)
    scale: list[Boundary]=Field(default_factory=list,max_length=30)
    fields: list[FieldSpec]=Field(min_length=1,max_length=20)


class Arrange(Scope):
    assessment: str
    action: Literal['left','right','archive','restore']


class Cell(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    row: str
    field: str
    value: str=Field(max_length=2000)


class Batch(Scope):
    cells: list[Cell]=Field(min_length=1,max_length=2000)


class Report(Scope):
    id: str=''
    name: str=Field(min_length=1,max_length=80)
    terms: list[str]=Field(min_length=1,max_length=24)
    selected: list[str]=Field(min_length=1,max_length=300)
    weights: dict[str,str]
    policy: Policy
    template: str=Field(default='',max_length=80)


class Submit(Scope):
    report: str


class Override(Submit):
    row: str
    grade: str=Field(max_length=32)


class Export(Scope):
    term: str=''
    report: str=''
    snapshot: str=''
    format: Literal['csv','xlsx']='xlsx'


class Undo(Scope):
    revision: int


READ={'bookTerms':Model,'book':Scope,'gradeView':Export,'gradeExport':Export,'previewMarks':Batch}
WRITE={'assessment':Group,'arrange':Arrange,'marks':Batch,'report':Report,
       'override':Override,'submit':Submit,'undoMarks':Undo}


def terms(w):
    # Retain the last recorded dates for removed terms and years.
    found={}
    for raw, in sql(w,'SELECT config FROM calendars ORDER BY version DESC'):
        for y in json.loads(raw)['years']:
            for t in y['terms']:
                found.setdefault(t['id'],dict(t,year=y['id'],yearName=y['name']))
    return sorted(found.values(),key=lambda t:t['start'])


def read(w,d):
    course=one(w,'SELECT * FROM classes WHERE id=:cid',cid=d.course)
    periods=[t for t in terms(w) if t['year']==d.year]
    require(course and periods,404,'Choose a class and academic year.')
    def scoped(table):
        return sql(w,f'SELECT * FROM {table} WHERE course=:cid AND year=:y ORDER BY rowid',cid=d.course,y=d.year).mappings()
    groups=sorted([dict(json.loads(r['definition']),position=r['position']) for r in scoped('assessments')],
                  key=lambda g:g['position'])
    reports=[json.loads(r['definition']) for r in scoped('reports')]
    rows={}
    for e in sql(w,"""SELECT e.id,e.student,s.first,s.surname,s.identifier,m.start,m.end
            FROM enrolments e JOIN students s ON e.student=s.id JOIN membership m ON m.enrolment=e.id
            WHERE e.course=:cid""",cid=d.course).mappings():
        r=rows.setdefault(e['id'],dict(id=e['id'],student=e['student'],first=e['first'],surname=e['surname'],
                          identifier=e['identifier'] or '',terms=[],spans=[],cells={}))
        r['spans'].append([e['start'],e['end']])
        for t in periods:
            if e['start']<=t['end'] and (not e['end'] or e['end']>t['start']) and t['id'] not in r['terms']:
                r['terms'].append(t['id'])
    byid={g['id']:g for g in groups}
    for e,a,f,v in sql(w,"""SELECT s.enrolment,s.assessment,s.field,s.value FROM scores s
        JOIN assessments a ON a.id=s.assessment WHERE a.course=:cid AND a.year=:y AND
        s.revision=(SELECT max(revision) FROM scores WHERE enrolment=s.enrolment AND assessment=s.assessment AND field=s.field)""",
        cid=d.course,y=d.year):
        r=rows[e]
        r['cells'][f]=v
        t=byid[a]['term']
        if t not in r['terms']:
            r['terms'].append(t)
    rows=sorted([r for r in rows.values() if r['terms']],key=lambda r:(r['surname'].casefold(),r['first'].casefold(),r['student']))
    require(len(rows)*sum(len(g['fields']) for g in groups)<=250000,413,'This year exceeds the grid limit.')
    for g in groups:
        if not g['source']:continue
        source=next(f for f in g['fields'] if f['id']==g['source'])
        for r in rows:
            v=r['cells'].get(g['source'],'')
            for f in g['fields']:
                if f['kind'].startswith('Auto'):
                    val=v
                    if v not in STATUS:
                        percent=number(v)*100/positive(source['maximum'])
                        val=rounded(percent) if f['kind']=='Auto %' else grade(g['scale'],percent)
                    r['cells'][f['id']]=val
    for p in reports:
        p['overrides']=dict(sql(w,'SELECT enrolment,grade FROM report_overrides WHERE report=:i',i=p['id']).all())
    templates=[dict(id=i,name=n,policy=json.loads(v)) for i,n,v in sql(w,'SELECT * FROM report_templates')]
    history=[dict(r) for r in sql(w,"""SELECT s.id,s.report,s.saved,s.revision,json_extract(s.payload,'$.name') name
             FROM submissions s JOIN reports p ON p.id=s.report WHERE p.course=:cid AND p.year=:y
             ORDER BY s.revision DESC""",cid=d.course,y=d.year).mappings()]
    return dict(course=dict(course),year=d.year,terms=periods,groups=groups,rows=rows,reports=reports,
                history=history,templates=templates)


def lookup(items,key):
    row=next((item for item in items if item['id']==key),None)
    require(row,404,'Record unavailable in this class and year.')
    return row


def assessment(w,d,b):
    lookup(b['terms'],d.term)
    positive(d.weight)
    g=d.model_dump()
    old=lookup(b['groups'],d.id) if d.id else None
    if old:
        require(old['term']==d.term and not old['archived'],409,'Restore before editing.')
    else:
        require(len(b['groups'])<300,422,'Assessment limit reached.')
    fields=g['fields']
    prior={f['id']:f for f in old['fields']} if old else {}
    require(d.source<len(fields),422,'Select a valid result field.')
    for f in fields:
        if f['id']:
            prev=prior.pop(f['id'],None)
            require(prev and prev['kind']==f['kind'],422,'Existing field types are fixed.')
        else:f['id']=uid()
        if f['kind']=='Percent':f['maximum']='100'
        if f['kind'] in NUMERIC:
            maximum=positive(f['maximum'])
            for row in b['rows']:
                v=row['cells'].get(f['id'],'')
                require(v in STATUS or number(v)<=maximum,422,'An existing score exceeds this maximum.')
    require(not prior,422,'Hide fields to retain their values.')
    require(len({f['name'].casefold() for f in fields})==len(fields),422,'Field names must be distinct.')
    require(d.source<0 or fields[d.source]['kind'] in NUMERIC,422,'Choose one numeric result.')
    require(d.source>=0 or not any(f['kind'].startswith('Auto') for f in fields),422,'Automatic fields need a numeric source.')
    check_scale(g['scale'])
    require(d.scale or not any(f['kind']=='Auto grade' for f in fields),422,'Set grade boundaries first.')
    g.update(id=d.id or uid(),source=fields[d.source]['id'] if d.source>=0 else '',archived=False)
    if old:
        sql(w,'UPDATE assessments SET definition=:v WHERE id=:i',v=json.dumps(g),i=d.id)
    else:
        sql(w,'INSERT INTO assessments VALUES(:i,:cid,:y,:t,:p,:v)',i=g['id'],cid=d.course,y=d.year,t=d.term,
            p=len(b['groups']),v=json.dumps(g))
    return g['id']


def arrange(w,d,b):
    g=lookup(b['groups'],d.assessment)
    if d.action in ('archive','restore'):
        g['archived']=d.action=='archive'
        sql(w,'UPDATE assessments SET definition=:v WHERE id=:i',v=json.dumps(g),i=g['id'])
    else:
        items=[x for x in b['groups'] if x['term']==g['term'] and not x['archived']]
        require(g in items,409)
        j=items.index(g)+(1 if d.action=='right' else -1)
        require(0<=j<len(items),422,'Already at the edge.')
        other=items[j]
        for a,z in [(g,other),(other,g)]:
            sql(w,'UPDATE assessments SET position=:p WHERE id=:i',p=z['position'],i=a['id'])


def batch(w,d,b,rev,preview=False):
    fields={f['id']:(g,f) for g in b['groups'] if not g['archived'] for f in g['fields']}
    rows={r['id']:r for r in b['rows']}
    seen=set()
    changes=[]
    for cell in d.cells:
        key=cell.row,cell.field
        require(cell.row in rows and cell.field in fields,404,'Unknown row or field.')
        g,f=fields[cell.field]
        require(key not in seen and g['term'] in rows[cell.row]['terms'] and not f['kind'].startswith('Auto'),
                422,'Check enrolment, repeated targets or automatic fields.')
        seen.add(key)
        v=cell.value
        if v not in STATUS and f['kind'] in NUMERIC:
            require(number(v)<=positive(f['maximum']),422,'Mark exceeds the field maximum.')
        if f['kind']=='Grade':require(len(v)<=32,422,'Grade is too long.')
        changes.append((cell.row,g['id'],cell.field,v))
    if not preview:
        for row,a,f,v in changes:
            sql(w,'INSERT INTO scores VALUES(:r,:a,:f,:rev,:v)',r=row,a=a,f=f,rev=rev,v=v)


def undo(w,d,b,rev):
    require(d.revision==rev-1,409,'Undo is available only immediately after a save.')
    cells=[]
    for e,a,f in sql(w,"""SELECT enrolment,assessment,field FROM scores JOIN assessments ON assessment=id
        WHERE revision=:r AND course=:cid AND year=:y""",r=d.revision,cid=d.course,y=d.year):
        value=sql(w,"""SELECT value FROM scores WHERE enrolment=:e AND assessment=:a AND field=:f
          AND revision<:r ORDER BY revision DESC LIMIT 1""",e=e,a=a,f=f,r=d.revision).scalar()
        cells.append(Cell(row=e,field=f,value=value or ''))
    require(cells,409,'No matching edit.')
    batch(w,Batch(course=d.course,year=d.year,cells=cells),b,rev)


def configure(w,d,b):
    policy=d.policy.model_dump()
    check_scale(policy['scale'])
    old=lookup(b['reports'],d.id) if d.id else None
    if old and 'places' not in d.policy.model_fields_set:
        d.policy.places=policy['places']=old['policy']['places']
    require(policy['places']<=2 or (old and old['policy']['places']==policy['places']),
            422,'Choose 0, 1 or 2 decimal places for a new policy. Existing precision may be retained.')
    require(len(set(d.terms))==len(d.terms) and len(set(d.selected))==len(d.selected),422,'Duplicate selection.')
    require(set(d.weights)==set(d.terms),422,'Set each term weight.')
    for t in d.terms:
        lookup(b['terms'],t)
        positive(d.weights[t])
    included=set()
    for i in d.selected:
        g=lookup(b['groups'],i)
        require(g['source'] and not g['archived'] and g['term'] in d.terms,422,'Use active numeric assessments in this period.')
        included.add(g['term'])
    require(included==set(d.terms),422,'Select at least one assessment per term.')
    ident=d.id or uid()
    obj=d.model_dump(exclude={'template'})
    obj.update(id=ident)
    if d.id:sql(w,'UPDATE reports SET definition=:v WHERE id=:i',i=ident,v=json.dumps(obj))
    else:sql(w,'INSERT INTO reports VALUES(:i,:cid,:y,:v)',i=ident,cid=d.course,y=d.year,v=json.dumps(obj))
    if d.template:
        sql(w,'INSERT INTO report_templates VALUES(:i,:n,:p)',i=uid(),n=d.template,p=json.dumps(policy))
    return ident


def view(b,report='',term=''):
    if report:
        p=lookup(b['reports'],report)
        keys=p['terms']
    else:
        p=None
        keys=[term]
    periods=[lookup(b['terms'],k) for k in keys]
    groups=[g for k in keys for g in b['groups'] if g['term']==k and
            (not g['archived'] if not p else g['id'] in p['selected'])]
    rows=[r for r in b['rows'] if set(r['terms']).intersection(keys)]
    fields={f['id'] for g in groups for f in g['fields']}
    rows=[dict(r,cells={i:v for i,v in r['cells'].items() if i in fields}) for r in rows]
    return dict(course=b['course'],year=b['year'],terms=periods,groups=groups,rows=rows,
                name=p['name'] if p else periods[0]['name'],report=p,
                results=results(groups,rows,p) if p else {})


def execute(w,op,d,revision):
    def clean(value):
        if isinstance(value,dict):return all(clean(x) for x in value.values())
        if isinstance(value,list):return all(clean(x) for x in value)
        return not isinstance(value,str) or not re.search(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]',value)
    require(clean(d.model_dump()),422,'Invalid characters.')
    if op=='bookTerms':return dict(terms=terms(w))
    b=read(w,d)
    if op=='previewMarks':
        batch(w,d,b,revision,True)
        return dict(valid=True)
    changed=''
    if op=='assessment':changed=assessment(w,d,b)
    elif op=='arrange':arrange(w,d,b)
    elif op=='marks':batch(w,d,b,revision+1)
    elif op=='undoMarks':undo(w,d,b,revision+1)
    elif op=='report':changed=configure(w,d,b)
    elif op=='override':
        p=lookup(b['reports'],d.report)
        lookup(view(b,d.report)['rows'],d.row)
        sql(w,'INSERT OR REPLACE INTO report_overrides VALUES(:p,:r,:g)',p=p['id'],r=d.row,g=d.grade)
    elif op=='submit':
        v=view(b,d.report)
        require(not any(r['reason'].startswith('Review') for r in v['results'].values()),409,'Review the selection first.')
        changed=uid()
        sql(w,'INSERT INTO submissions VALUES(:i,:p,:s,:r,:v)',i=changed,p=d.report,s=now(),r=revision+1,v=json.dumps(v))
    elif op in ('gradeView','gradeExport'):
        require(sum(bool(t) for t in [d.term,d.report,d.snapshot])==1,422)
        if d.snapshot:
            lookup(b['history'],d.snapshot)
            v=json.loads(sql(w,'SELECT payload FROM submissions WHERE id=:i',i=d.snapshot).scalar_one())
        else:v=view(b,d.report,d.term)
        if op=='gradeView':return dict(view=v)
        from .sheets import download
        return download(v,d.format)
    if op in WRITE:
        revision+=1
        sql(w,'UPDATE studio SET revision=revision+1')
        b=read(w,d)
    return dict(book=b,revision=revision,changed=changed)
