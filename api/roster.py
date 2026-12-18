"""Bounded, stateless CSV review and transactional roster operations."""
import base64
import binascii
from collections import Counter, defaultdict
import csv
import hashlib
import hmac
import io
import json
import unicodedata
from pydantic import Field
from .calendar import Model, civil
from .store import Problem, one, require, sql, uid

MAX_BYTES=65536


def norm(s):
    return unicodedata.normalize("NFKC"," ".join(s.split())).casefold()


def clean(text):
    require(0<len(text)<=100 and all(unicodedata.category(c) not in ("Cc","Cs") for c in text),
            422,"Use non-empty fields of up to 100 characters without control characters.")
    return text


def key(person):
    return json.dumps([norm(person["surname"]),norm(person["first"])])


def course(w,ident):
    require(one(w,"SELECT id FROM classes WHERE id=:cid AND status='Active'",cid=ident),404,"Active class unavailable.")


def remember(w,sid,person):
    sql(w,"INSERT OR IGNORE INTO aliases VALUES(:k,:s)",k=key(person),s=sid)


def student(w,person,sid=None):
    for field in ("first","surname"):
        clean(person[field])
    external=person["identifier"]
    normalized=norm(clean(external)) if external else None
    if normalized:
        other=one(w,"SELECT id FROM students WHERE normalized=:n",n=normalized)
        require(not other or other["id"]==sid,409,"Identifier already belongs to a student.")
    if sid:
        old=one(w,"SELECT * FROM students WHERE id=:s",s=sid)
        require(old,404,"Student unavailable.")
        remember(w,sid,old)
        sql(w,"UPDATE students SET first=:first,surname=:surname,identifier=:identifier,normalized=:n WHERE id=:s",
            **person,n=normalized,s=sid)
    else:
        sid=uid()
        sql(w,"INSERT INTO students VALUES(:s,:first,:surname,:identifier,:n)",**person,n=normalized,s=sid)
    remember(w,sid,person)
    return sid


def join(w,c,sid,day):
    civil(day)
    course(w,c)
    require(one(w,"SELECT id FROM students WHERE id=:s",s=sid),404,"Student unavailable.")
    pair=one(w,"SELECT id FROM enrolments WHERE course=:cid AND student=:s",cid=c,s=sid)
    eid=pair["id"] if pair else uid()
    if not pair:
        sql(w,"INSERT INTO enrolments VALUES(:i,:cid,:s)",i=eid,cid=c,s=sid)
    if one(w,"SELECT start FROM membership WHERE enrolment=:i AND start<=:d AND (end IS NULL OR end>:d)",i=eid,d=day):
        return eid
    require(not one(w,"SELECT start FROM membership WHERE enrolment=:i AND start>:d LIMIT 1",i=eid,d=day),
            409,"A later enrolment exists. Check the effective date.")
    sql(w,"INSERT INTO membership VALUES(:i,:d,NULL)",i=eid,d=day)
    return eid


def leave(w,c,eid,day):
    civil(day)
    course(w,c)
    require(sql(w,"""UPDATE membership SET end=:d WHERE enrolment=:i AND start<:d AND end IS NULL
                AND EXISTS (SELECT 1 FROM enrolments WHERE id=:i AND course=:cid)""",
                i=eid,cid=c,d=day).rowcount==1,409,"Choose a first absent date after the open enrolment starts.")


class File(Model):
    content: str = Field(max_length=87400)


class Mapping(File):
    course: str
    day: str
    first: int
    surname: int
    identifier: int|None=None


class Commit(Mapping):
    ticket: str
    choices: list[str]=Field(max_length=300)
    end: list[str]=Field(default_factory=list,max_length=300)


def parse(content):
    try:
        raw=base64.b64decode(content,validate=True)
        require(len(raw)<=MAX_BYTES,413,"Maximum CSV size is 64 KiB.")
        text=raw.decode("utf-8-sig")
        require("\0" not in text,422,"Invalid CSV character.")
        # csv.reader accepts stray quotes in unquoted values even in strict mode.
        state="start"
        for char in text:
            if state=="quoted":
                if char=='"':state="close"
            elif char in ",\r\n":
                state="start"
            elif char=='"':
                require(state!="plain",422,"Unexpected quote in CSV.")
                state="quoted"
            else:
                require(state!="close",422,"Invalid character after closing quote.")
                state="plain"
        reader=csv.reader(io.StringIO(text,newline=""),strict=True)
        headers=[clean(h.strip()) for h in next(reader)]
        require(2<=len(headers)<=32 and len(set(map(norm,headers)))==len(headers),422,"Use 2–32 distinct column headings.")
        rows=[]
        for i,row in enumerate(reader,2):
            require(i<=301,422,"Maximum 300 students per file.")
            require(len(row)==len(headers),422,f"Row {i} has a different number of columns.")
            rows.append([v.strip() for v in row])
        require(rows,422,"Include at least one student.")
        return headers,rows
    except (csv.Error,UnicodeError,binascii.Error,StopIteration):
        raise Problem(422,"Use a well-formed UTF-8 CSV with a header row.") from None


def review(w,m,revision,token):
    course(w,m.course)
    civil(m.day)
    headers,rows=parse(m.content)
    columns=[i for i in (m.first,m.surname,m.identifier) if i is not None]
    require(len(set(columns))==len(columns) and all(0<=i<len(headers) for i in columns),
            422,"Choose a different column for each field.")
    people=[]
    for i,row in enumerate(rows,2):
        external=row[m.identifier] if m.identifier is not None else ""
        require(row[m.first] and row[m.surname],422,f"Row {i} needs both names.")
        people.append(dict(first=clean(row[m.first]),surname=clean(row[m.surname]),
                           identifier=clean(external) if external else ""))
    names=defaultdict(set)
    byid={}
    students={r["id"]:r for r in sql(w,"SELECT * FROM students").mappings()}
    for s in students.values():
        names[key(s)].add(s["id"])
        if s["normalized"]:byid[s["normalized"]]=s["id"]
    for name,sid in sql(w,"SELECT name,student FROM aliases"):
        names[name].add(sid)
    freq=Counter(map(key,people))
    repeated=Counter(norm(s["identifier"]) for s in people if s["identifier"])
    suggestions=[]
    for person in people:
        k=key(person)
        number=norm(person["identifier"])
        exact=byid.get(number)
        same=names[k]
        options=[exact] if exact else sorted(i for i in same if not number or not students[i]["normalized"])
        duplicate=freq[k]>1 or repeated[number]>1
        conflict=bool(exact and key(students[exact])!=k)
        reason=("Duplicate in file" if duplicate else "Identifier · name differs" if conflict else
                "Identifier match" if exact else "Review name match" if same else "New student")
        default="" if duplicate or conflict or (same and not exact) else exact or "new"
        suggestions.append(dict(**person,options=options,create=not exact,reason=reason,choice=default))
    body=json.dumps([revision,m.model_dump(include=set(Mapping.model_fields)),suggestions],sort_keys=True)
    ticket=hmac.digest(token.encode(),body.encode(),"sha256").hex()
    return dict(ticket=ticket,rows=suggestions)


def commit(w,m,revision,token):
    result=review(w,m,revision,token)
    require(m.ticket.isascii() and hmac.compare_digest(result["ticket"],m.ticket),409,"Preview this roster again.")
    require(len(m.choices)==len(result["rows"]),422,"Resolve every row.")
    used=set()
    for row,choice in zip(result["rows"],m.choices):
        if choice=="skip":continue
        if choice=="new" and row["create"]:
            sid=student(w,{k:row[k] for k in ("first","surname","identifier")})
        else:
            require(choice in row["options"],422,"Choose a listed student, create a distinct record or skip.")
            sid=choice
            existing=one(w,"SELECT * FROM students WHERE id=:s",s=sid)
            if row["identifier"] and not existing["normalized"]:
                student(w,dict(first=existing["first"],surname=existing["surname"],identifier=row["identifier"]),sid)
            remember(w,sid,row)
        require(sid not in used,422,"A student appears twice. Skip the duplicate row.")
        used.add(sid)
        join(w,m.course,sid,m.day)
    require(used,422,"Select at least one row.")
    for eid in m.end:
        linked=one(w,"SELECT student FROM enrolments WHERE id=:i AND course=:cid",i=eid,cid=m.course)
        require(linked and linked["student"] not in used,422,"Check ended enrolments.")
        leave(w,m.course,eid,m.day)
