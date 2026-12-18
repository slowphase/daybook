"""Adapted from the Stage 3 independent boundary probe. See docs/STAGE-3-F1.md."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from threading import Barrier
from zoneinfo import ZoneInfo

import pytest

from api import studio, timetable as tt
from api.auth import csrf
from api.store import Problem, sql
from test_stage2 import COURSE, command
from test_stage3 import apply, items, post

DAY = "2030-01-07"


@pytest.fixture
def moved(app, monkeypatch):
    a = app
    a.instant = "2030-01-06T06:00+00:00"
    monkeypatch.setattr(tt, "clock", lambda c: datetime.fromisoformat(a.instant).astimezone(ZoneInfo(c.timezone)))
    monkeypatch.setattr(studio, "today", lambda c: tt.clock(c).date().isoformat())
    a.cid = command(a, "class", COURSE)["changed"]
    a.aux = command(a, "class", dict(COURSE, name="Other"))["changed"]
    span = dict(start="2030-01-01", end="2030-02-28")
    period = dict(name="Opening", start="07:30", end="08:15", kind="Lesson")
    year = dict(**span, name="2030", days=[0, 1, 2, 3, 4], anchor=DAY, length=2,
                terms=[dict(**span, name="First")], periods=[period], exceptions=[])
    state = command(a, "calendar", dict(timezone="UTC", years=[year]))
    y = state["calendar"]["years"][0]
    a.room, a.second = [r["id"] for r in state["rooms"]]
    slot = dict(kind="Class", course=a.cid, room=a.room, cycle=1, weekday=0, period=y["periods"][0]["id"])
    a.plan = dict(year=y["id"], slots=[slot])
    apply(a)
    a.original, = items(a, DAY)
    a.change = dict(action="Change", id=a.original["id"], start="13:00", end="13:45",
                    entry=dict(kind="Class", course=a.cid, room=a.second))
    command(a, "dated", a.change)
    return a


def contents(a):
    """Compare every workspace table, including versions and the cutoff."""
    def read(w, user):
        tables = sql(w, "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
        return dict(rows={n: sql(w, f'SELECT * FROM "{n}" ORDER BY rowid').all() for n, in tables})
    return a.teaching(a.ta, csrf(a.ta), False, read)["rows"]


def unrelated(a, op):
    if op == "class":
        return dict(COURSE, id=a.aux, name="Unrelated rename")
    config = command(a)["calendar"]
    config["years"][0]["exceptions"].append(dict(day="2030-01-08", kind="Holiday", label="Closed"))
    return config


@pytest.mark.parametrize("op", ["class", "calendar"])
@pytest.mark.parametrize("time", ["06:30", "07:30", "09:00", "12:59", "13:00", "13:15", "14:00"])
def test_effective_start_controls_regeneration(moved, op, time):
    a = moved
    expected, = items(a, DAY)
    assert (expected["id"], expected["start"], expected["end"], expected["course"], expected["room"]) == (
        a.original["id"], "13:00", "13:45", a.cid, a.second)
    assert expected["override"] and not expected["retired"] and not expected["cancelled"]
    a.instant = f"{DAY}T{time}+00:00"
    result = post(a, op, unrelated(a, op))
    assert "review" not in result
    assert items(a, DAY) == [expected]
    if time < "07:30":
        command(a, "dated", dict(id=expected["id"], action="Reset"))
        assert items(a, DAY) == [a.original]
    else:
        before = contents(a)
        with pytest.raises(Problem) as error:
            command(a, "dated", dict(id=expected["id"], action="Reset"))
        assert error.value.status == 409 and contents(a) == before
    if time >= "13:00":
        with pytest.raises(Problem):
            command(a, "dated", dict(id=expected["id"], action="Cancel"))
        apply(a, data=dict(a.plan, slots=[]))
        assert items(a, DAY) == [expected]


@pytest.mark.parametrize("time", ["05:59", "06:00", "06:15", "09:00"])
def test_earlier_lesson_freezes_at_actual_start(moved, time):
    a = moved
    command(a, "dated", dict(a.change, start="06:00", end="06:45"))
    expected = items(a, DAY)
    a.instant = f"{DAY}T{time}+00:00"
    assert "review" not in post(a, "calendar", unrelated(a, "calendar"))
    assert items(a, DAY) == expected
    if time >= "06:00":
        with pytest.raises(Problem):
            command(a, "dated", dict(id=a.original["id"], action="Reset"))
        assert items(a, DAY) == expected


def test_local_midnight_and_frozen_watermark(moved):
    a = moved
    # The previous UTC date is already Monday 09:00 in Brisbane.
    a.instant = "2030-01-06T23:00+00:00"
    config = command(a)["calendar"]
    config["timezone"] = "Australia/Brisbane"
    state = apply(a, "calendar", config)
    assert state["today"] == DAY
    e, = items(a, DAY)
    assert e["id"] == a.original["id"] and not e["retired"] and e["start"] == "13:00"
    a.instant = "2030-01-07T03:00+00:00"
    config["timezone"] = "UTC"
    apply(a, "calendar", config)
    with pytest.raises(Problem):
        command(a, "dated", dict(id=e["id"], action="Cancel"))
    assert items(a, DAY) == [e]


def test_cancellation_retirement_and_invalid_room(moved):
    a = moved
    a.instant = DAY + "T09:00+00:00"
    command(a, "dated", dict(id=a.original["id"], action="Cancel"))
    expected, = items(a, DAY)
    assert expected["cancelled"] and not expected["retired"]
    assert "review" not in post(a, "class", unrelated(a, "class"))
    assert items(a, DAY) == [expected]
    command(a, "dated", a.change)
    data = dict(COURSE, id=a.cid, rooms=["Lab 1"])
    before = contents(a)
    review = post(a, "class", data)["review"]
    assert any(d == DAY and "retired" in new for d, old, new in review["changes"])
    assert contents(a) == before
    post(a, "class", data, review["ticket"])
    e, = items(a, DAY)
    assert e["retired"] and e["id"] == expected["id"] and e["start"] == "13:00"


def test_conflict_and_post_persist_failure(moved, monkeypatch):
    a = moved
    a.instant = DAY + "T09:00+00:00"
    before = contents(a)
    config = command(a)["calendar"]
    config["years"][0]["periods"].append(dict(kind="Break", name="Lunch", start="13:15", end="13:30"))
    with pytest.raises(Problem, match="Overlapping"):
        post(a, "calendar", config)
    assert contents(a) == before
    data = dict(a.plan, slots=[])
    review = post(a, "timetable", data)["review"]
    assert any(d == DAY and "retired" in new for d, old, new in review["changes"])
    assert contents(a) == before
    real = tt.persist

    def fail(*args):
        real(*args)
        raise OSError("Synthetic post-persist failure")

    monkeypatch.setattr(tt, "persist", fail)
    with pytest.raises(OSError, match="post-persist"):
        post(a, "timetable", data, review["ticket"])
    assert contents(a) == before


def test_two_sessions_confirm_same_revision(moved):
    a = moved
    a.instant = DAY + "T09:00+00:00"
    rev = command(a)["revision"]
    tokens = [a.ta, a.login("alice", a.pw)]
    plans = [dict(a.plan, slots=[dict(a.plan["slots"][0], room=r)]) for r in (a.room, a.second)]
    proofs = [post(a, "timetable", p, token=t, rev=rev)["review"]["ticket"] for p, t in zip(plans, tokens)]
    before = contents(a)
    with pytest.raises(Problem):
        post(a, "timetable", plans[0], proofs[0], tokens[1], rev)
    assert contents(a) == before
    barrier = Barrier(2)

    def confirm(index):
        barrier.wait(timeout=5)
        try:
            post(a, "timetable", plans[index], proofs[index], tokens[index], rev)
        except Problem as error:
            return error.status
        return 200

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(confirm, range(2))) == [200, 409]
    assert command(a)["revision"] == rev + 1
    e, = items(a, DAY)
    assert e["id"] == a.original["id"] and e["room"] == a.second and e["override"] and not e["retired"]
