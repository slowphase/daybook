"""Calendar rules use civil dates, never browser-local midnight timestamps."""
import calendar
from datetime import date, datetime
import re
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from pydantic import BaseModel, ConfigDict, Field
from .store import require, Problem, uid


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Span(Model):
    id: str|None=None
    name: str = Field(min_length=1,max_length=80)
    start: str
    end: str


class Period(Span):
    kind: Literal["Lesson","Break"]


class ExceptionDay(Model):
    day: str
    kind: Literal["Holiday","Pupil-free","Other","Teaching","Cycle"]
    label: str = Field(max_length=80)
    cycle: int = Field(ge=1,le=26,default=1)


class Alternative(Model):
    id: str|None=None
    name: str = Field(min_length=1,max_length=80)
    days: list[int]
    cycle: int = Field(ge=0,le=26)
    periods: list[Period] = Field(min_length=1,max_length=48)


class Year(Span):
    alternatives: list[Alternative] = Field(default_factory=list,max_length=40)
    days: list[int]
    anchor: str
    length: int = Field(ge=1,le=26)
    terms: list[Span] = Field(min_length=1,max_length=24)
    periods: list[Period] = Field(min_length=1,max_length=48)
    exceptions: list[ExceptionDay] = Field(max_length=366)


class Calendar(Model):
    timezone: str = Field(default="Australia/Brisbane",max_length=80)
    years: list[Year] = Field(default_factory=list,max_length=30)


def civil(value):
    try:
        d=date.fromisoformat(value)
        if d.isoformat()==value and 1900<=d.year<=2199:
            return d
    except (TypeError,ValueError):
        pass
    raise Problem(422,"Use a valid date from 1900 to 2199.")


def verify_spans(items,category,times=False):
    items.sort(key=lambda x:x.start)
    previous=""
    for item in items:
        if times:
            require(all(re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d",t) for t in (item.start,item.end))
                    and item.start<item.end,422,"Check start and finish times.")
        else:
            require(civil(item.start)<=civil(item.end),422,"Check "+category+" dates.")
        require(item.start>=previous if times else item.start>previous,422,"Overlapping "+category+".")
        previous=item.end


def bind(config,previous):
    """Only the server issues identities. Edits keep each parent and object kind."""
    def walk(cfg):
        for y in cfg.years:
            yield y,"year",None
            for t in y.terms:
                yield t,"term",y.id
            for p in y.periods:
                yield p,"period",y.id
            for alt in y.alternatives:
                yield alt,"alternative",y.id
                for p in alt.periods:
                    yield p,"period",alt.id
    known={item.id:(kind,parent) for item,kind,parent in walk(previous)}
    used=set()
    for item,kind,parent in walk(config):
        if item.id is None:
            item.id=uid()
        else:
            require(known.get(item.id)==(kind,parent) and item.id not in used,
                    422,"Unknown, moved or repeated calendar item.")
        used.add(item.id)
    return config


def validate(config):
    require(config.timezone in ("UTC","GMT") or ("/" in config.timezone and
            config.timezone.split("/")[0] in ("Africa","America","Antarctica","Arctic","Asia","Atlantic",
                "Australia","Europe","Indian","Pacific","Etc")),422,"Choose an IANA region and city.")
    try:
        ZoneInfo(config.timezone)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        raise Problem(422,"Choose an installed IANA timezone.") from None
    verify_spans(config.years,"academic years")
    for y in config.years:
        require((civil(y.end)-civil(y.start)).days<=365,422,"Academic year exceeds 366 days.")
        civil(y.anchor)
        require(y.days and len(set(y.days))==len(y.days) and set(y.days)<=set(range(7)),
                422,"Choose distinct teaching weekdays.")
        verify_spans(y.terms,"terms")
        require(any(p.kind=="Lesson" for p in y.periods),422,"Include a lesson in the standard schedule.")
        verify_spans(y.periods,"periods and breaks",True)
        require(all(y.start<=t.start<=t.end<=y.end for t in y.terms),422,"Terms must fit inside the year.")
        assigned=set()
        labels={"standard"}
        for alt in y.alternatives:
            require(alt.name.casefold() not in labels,422,"Choose distinct schedule names.")
            labels.add(alt.name.casefold())
            require(alt.days and set(alt.days)<=set(range(7)) and alt.cycle<=y.length,
                    422,"Select weekdays and a valid cycle for each schedule.")
            verify_spans(alt.periods,"periods and breaks",True)
            for d in alt.days:
                require((alt.cycle,d) not in assigned,422,"Conflicting bell schedules for a weekday and cycle.")
                assigned.add((alt.cycle,d))
        seen=set()
        for exc in y.exceptions:
            civil(exc.day)
            require(y.start<=exc.day<=y.end and exc.day not in seen,422,"Use one exception per date inside the year.")
            seen.add(exc.day)
            if exc.kind in ("Teaching","Cycle"):
                require(exc.cycle<=y.length and any(t.start<=exc.day<=t.end for t in y.terms),
                        422,"Override needs a term date and valid cycle.")
                require(exc.kind=="Teaching" or civil(exc.day).weekday() in y.days,422,"Use Teaching to open a non-teaching day.")
    return config


def week(day):
    return (day.toordinal()-1)//7


def describe(config,day):
    d=civil(day)
    result=dict(day=day,year="",term="",week=None,cycle=None,teaching=False,reason="Outside academic year")
    for y in config.years:
        if y.start<=day<=y.end:
            result.update(year=y.name,reason="Term break")
            for t in y.terms:
                if t.start<=day<=t.end:
                    active=d.weekday() in y.days
                    result.update(term=t.name,week=1+week(d)-week(civil(t.start)),
                                  cycle=chr(65+(week(d)-week(civil(y.anchor)))%y.length),
                                  teaching=active,reason="Teaching day" if active else "Non-teaching day")
            for e in y.exceptions:
                if e.day==day:
                    result["reason"]=e.kind+(" · "+e.label if e.label else "")
                    if e.kind in ("Cycle","Teaching"):
                        result.update(teaching=True,cycle=chr(64+e.cycle))
                    else:
                        result["teaching"]=False
            if result["teaching"]:
                cycle=ord(result["cycle"])-64
                selected=max((a for a in y.alternatives if d.weekday() in a.days and a.cycle in (0,cycle)),
                             key=lambda a:a.cycle,default=None)
                result["schedule"]=selected.name if selected else "Standard"
                result["periods"]=[p.model_dump() for p in (selected or y).periods]
            break
    return result


def today(config):
    return datetime.now(ZoneInfo(config.timezone)).date().isoformat()


def preview(config,day):
    d=civil(day)
    return [describe(config,d.replace(day=i).isoformat()) for i in range(1,calendar.monthrange(d.year,d.month)[1]+1)]
