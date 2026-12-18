"""All operations run within the authenticated, revision-checked studio transaction."""
import json
from datetime import timedelta
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .calendar import civil, Model
from . import timetable as tt, weekly
from .store import sql, one, require, uid


class Date(Model):
    day: str


class Search(Model):
    query: str = Field(max_length=120)
    offset: int = Field(default=0, ge=0)


class Edit(BaseModel):
    # Preserve spaces and line breaks, including during autosave.
    model_config = ConfigDict(strict=True, extra="forbid")
    kind: Literal["lesson", "day", "pad"]
    target: str
    body: str = Field(max_length=12000)
    done: bool = False


class Save(Date):
    edits: list[Edit] = Field(min_length=1, max_length=100)


class Transfer(Date):
    source: str
    target: str
    action: Literal["copy", "move"]
    confirmed: bool
    overwrite: bool = False


class Task(Date):
    action: Literal["add", "edit", "up", "down", "complete", "reopen", "delete"]
    task: str = ""
    body: str = Field(default="", max_length=300)


class Resolve(Date):
    task: str = ""
    choice: str
    confirmed: Literal[True]


READ = {"plan": Date, "find": Search}
WRITE = {"resolveWeek": Resolve, "write": Save, "transfer": Transfer, "task": Task}


def monday(day):
    d = civil(day)
    return (d - timedelta(days=d.weekday())).isoformat()


def add(day, n):
    return (civil(day) + timedelta(days=n)).isoformat()


def years(config, start, end):
    return json.dumps([y.id for y in config.years if y.start <= end and y.end >= start])


def occurrence(w, ident):
    row = one(w, "SELECT snapshot FROM occurrences WHERE id=:i", i=ident)
    require(row, 404, "Occurrence unavailable.")
    return json.loads(row["snapshot"])


def lesson_year(w, e):
    # The stable period can predate the current calendar.
    for raw, in sql(w, "SELECT config FROM calendars ORDER BY version DESC"):
        for y in json.loads(raw)["years"]:
            if any(p["id"] == e["period"] for bells in [y, *y["alternatives"]] for p in bells["periods"]):
                return json.dumps([y["id"]])
    return "[]"


def reconcile(w, ident, new, rev):
    """A replacement must never inherit the previous assignment's text."""
    row = one(w, """SELECT id,snapshot FROM occurrences WHERE id=:i""", i=ident)
    if not row:
        return
    old = json.loads(row["snapshot"])
    if old["retired"]:
        return
    def subject(e):
        return e["kind"], e["course"] or e["label"]
    if new["retired"] or subject(old) != subject(new):
        note = latest(w, "lesson", ident)
        if note:
            save_version(w, note["id"], rev, note["body"], note["done"], old)
            sql(w, "UPDATE writing SET detached=1 WHERE id=:i", i=note["id"])


LATEST = """SELECT n.*,v.body,v.done,v.context,v.revision FROM writing n
            JOIN writing_versions v ON v.item=n.id AND v.revision=(
            SELECT max(revision) FROM writing_versions WHERE item=n.id) """


def latest(w, kind, target):
    return one(w, LATEST + """WHERE n.kind=:k AND n.detached=0 AND
        coalesce(n.occurrence,n.day)=:t""", k=kind, t=target)


def present(w, row):
    result = dict(row)
    result["done"] = bool(result["done"])
    result["context"] = json.loads(row["context"])
    if row["occurrence"] and not row["detached"]:
        result["context"] = occurrence(w, row["occurrence"])
    return result


def save_version(w, item, rev, body, done, context):
    sql(w, "INSERT INTO writing_versions VALUES(:i,:r,:b,:d,:j)",
        i=item, r=rev, b=body, d=int(done), j=json.dumps(context))


def write(w, cfg, edit, rev):
    if edit.kind=="pad":
        from .years import within
        with within(w,weekly.pad_owner(w,edit.target)):
            return write_local(w,cfg,edit,rev)
    write_local(w,cfg,edit,rev)


def write_local(w, cfg, edit, rev):
    kind, target = edit.kind, edit.target
    require("\x00" not in edit.body, 422, "Remove invalid characters.")
    existing = latest(w, kind, target)
    if kind == "lesson":
        context = occurrence(w, target)
        require(not context["retired"], 409, "Choose an active lesson.")
        day = context["day"]
    else:
        context, day = {}, target
        civil(day)
        require(not edit.done and (kind != "pad" or day == monday(day)), 422, "Check note date.")
    if existing:
        ident = existing["id"]
    else:
        ident = uid()
        attribution = lesson_year(w, context) if context else years(cfg, day, add(day, 6) if kind == "pad" else day)
        if kind=="pad":attribution=json.dumps(weekly.boundaries(w,day)[0])
        sql(w, """INSERT INTO writing(id,kind,day,occurrence,years) VALUES(:i,:k,:d,:o,:y)""",
            i=ident, k=kind, d=day, o=target if context else None, y=attribution)
    save_version(w, ident, rev, edit.body, edit.done, context)


def transfer(w, cfg, data, rev):
    source = one(w, LATEST + "WHERE n.id=:i", i=data.source)
    if not source or source["kind"]=="pad":source=weekly.source_pad(w,data.source)
    require(source and source["kind"] in ("lesson", "pad"), 404, "Source unavailable.")
    require(source["body"] and data.confirmed, 422, "Confirm the source and destination.")
    kind = source["kind"]
    if kind == "pad":
        require(data.action == "copy" and data.target > source["day"], 422, "Choose a later week.")
    else:
        dest = occurrence(w, data.target)
        require(not dest["cancelled"] and not dest["retired"], 409, "Choose an active destination.")
    if kind=="pad":
        from .years import within
        with within(w,weekly.pad_owner(w,data.target)):
            existing=latest(w,kind,data.target)
    else:
        existing = latest(w, kind, data.target)
    if existing:
        require(existing["id"] != data.source, 422, "Select a different destination.")
        require(not existing["body"] or data.overwrite, 409, "Confirm replacement of the existing text.")
    write(w, cfg, Edit(kind=kind, target=data.target, body=source["body"],
                       done=bool(existing and existing["done"])), rev)
    if data.action == "move":
        save_version(w, data.source, rev, "", source["done"], present(w, source)["context"])


def tasks(w, week, current, deleted=False):
    rows,issues=weekly.ledger(w,week,current)
    require(not issues,409,"Resolve conflicting weekly tasks before continuing.")
    return [r for r in rows if deleted or not r["deleted"]]


def task(w, cfg, data, rev, today):
    from .years import within
    week, current = monday(data.day), monday(today)
    require(week >= current, 409, "Earlier task lists are read-only.")
    rows = tasks(w, week, current)
    action = data.action
    ids,active=weekly.boundaries(w,week)
    def record(r, removed=False):
        # Preserve the source partition for existing boundary items. A new
        # item belongs to the academic context containing the chosen day.
        origin=active["space"] if active and data.day>=active["start"] else ""
        if "space" in r:origin=r["space"]
        with within(w,origin):
            weekly.insert(w,dict(r,revision=rev,monday=week,deleted=int(removed),years=json.dumps(ids)))
    if action in ("edit", "add"):
        require(data.body and "\x00" not in data.body, 422, "Enter a task.")
    if action == "add":
        require(not data.task and len(rows) < 500, 422, "Check the task list.")
        record(dict(task=uid(), body=data.body, position=rev, completed=None))
        return
    idx = next((i for i, r in enumerate(rows) if r["task"] == data.task), None)
    require(idx is not None, 404, "Task unavailable for this week.")
    r = rows[idx]
    if action in ("up", "down"):
        j = idx + (-1 if action == "up" else 1)
        require(0 <= j < len(rows), 422, "Already at the edge of this list.")
        other = rows[j]
        r["position"], other["position"] = other["position"], r["position"]
        record(other)
    elif action == "edit":
        r["body"] = data.body
    elif action == "complete":
        require(not r["completed"], 409, "Task already completed.")
        r["completed"] = today
    elif action == "reopen":
        require(r["completed"], 409, "Task already open.")
        r["completed"] = None
    record(r, action == "delete")


def plan(w, cfg, day, today):
    start = monday(day)
    end = add(start, 6)
    days = [tt.agenda(w, cfg, add(start, i)) for i in range(7) if add(start, i) <= "2199-12-31"]
    for entry in days:
        if not entry["info"]["teaching"]:
            entry["nextDay"] = tt.next_day(cfg, entry["info"]["day"])
    notes = [present(w, r) for r in sql(w, LATEST + "WHERE n.kind!='pad' AND n.day BETWEEN :a AND :b",
                                       a=start, b=end).mappings()]
    pads=weekly.pads(w,start)
    if len(pads)==1:notes.append(present(w,pads[0]))
    rows,issues=weekly.ledger(w,start,monday(today))
    # Keep the academic projection for existing clients and rollover previews.
    # Both pages use the complete Monday ledger, including prior-year history.
    scope=w.info.get("space","")
    scoped=[r for r in rows if not scope or r["space"]==scope]
    return dict(start=start,end=end,today=today,current=monday(today),days=days,notes=notes,
                tasks=scoped,weekTasks=rows,padChoices=pads if len(pads)>1 else [],
                taskChoices=issues,nextDay=tt.next_day(cfg,day))


def search(w, data):
    found = []
    term = data.query.casefold()
    skip = data.offset
    for r in sql(w, LATEST + "WHERE n.kind='lesson' AND v.body<>'' ORDER BY n.day DESC,n.id").mappings():
        note = present(w, r)
        e = note["context"]
        if term in " ".join([note["body"], e["label"], e.get("place", ""), note["day"]]).casefold():
            if skip:
                skip -= 1
            else:
                found.append(note)
                if len(found) == 31:
                    break
    return dict(matches=found[:30], more=len(found)>30)


def mutate(w, cfg, op, data, rev, today):
    if op=="resolveWeek":weekly.resolve(w,data,rev)
    elif op == "write":
        require(len({(v.kind, v.target) for v in data.edits}) == len(data.edits), 422, "Duplicate edit.")
        for edit in data.edits:
            write(w, cfg, edit, rev)
    elif op == "transfer":
        transfer(w, cfg, data, rev)
    else:
        task(w, cfg, data, rev, today)
