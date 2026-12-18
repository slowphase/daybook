"""All names and rooms are fictional. Exercise the authenticated studio path."""
from concurrent.futures import ThreadPoolExecutor
import pytest
from api import seating
from api.store import Problem, uid, sql
from api.auth import csrf
from test_stage2 import command, START, COURSE
from test_stage3 import school, apply, items


@pytest.fixture
def classroom(school):
    a=school
    a.pair=dict(course=a.cid,room=a.room)
    a.post=lambda op,**data:command(a,op,{**a.pair,**data})
    a.read=lambda:a.post('seating')
    for name in ('Kim','Lee','Mika'):
        state=command(a,'student',dict(first=name,surname='Vale',course=a.cid,day=START))
    a.members=[e['id'] for e in state['spans']]
    a.desk=dict(id=uid(),kind='Double desk',x=60,y=90,width=230,height=120,angle=17,
                seats=[uid(),uid()],label='Window')
    a.layout=a.post('layout',items=[a.desk])['revision']
    a.places=[dict(seat=seat,member=a.members[i],locked=i==0) for i,seat in enumerate(a.desk['seats'])]
    a.fields=dict(year=a.year['id'],day=START,layout=a.layout,places=a.places,name='A')
    a.make=lambda **data:a.post('saveSeating',**{**a.fields,**data})['changed']
    return a


def active(state):
    return [p['id'] for p in state['plans'] if p['selected']]


def test_selection_matrix(classroom):
    a=classroom
    first=a.make()
    second=a.make(name='B')
    other=a.post('layout',room=a.second,items=[dict(a.desk,id=uid(),seats=[uid()])])['revision']
    third=a.make(name='C',room=a.second,layout=other,places=[])
    course=command(a,'class',dict(COURSE,name='8Y'))['changed']
    fourth=a.make(course=course,name='D',places=[])
    a.post('activatePlan',id=second)
    assert set(active(a.read()))=={second,fourth}
    assert active(a.post('seating',room=a.second))==[third]
    a.make(id=first,name='Other')
    with pytest.raises(Problem):a.post('activatePlan',id=fourth)
    with pytest.raises(Problem):a.post('archivePlan',id=second)
    with pytest.raises(Problem):a.post('archivePlan',id=second,successor=third)
    a.post('archivePlan',id=second,successor=first)
    a.post('archivePlan',id=first)
    assert active(a.read())==[fourth]
    assert sum(p['archived'] for p in a.read()['plans'])==2
    with pytest.raises(Problem):a.make(id=second)


def test_layout_review_and_locked_reconciliation(classroom):
    a=classroom
    key=a.make()
    before=a.read()
    moved=dict(a.desk,x=200,angle=-65,width=250)
    a.post('layout',items=[moved])
    assert a.read()['plans']==before['plans']
    reduced=dict(moved,seats=moved['seats'][1:])
    with pytest.raises(Problem):a.post('layout',items=[reduced])
    v=a.post('layout',items=[reduced],reviewed=[key])['revision']
    assert a.read()['plans']==before['plans']
    with pytest.raises(Problem):a.make(id=key,layout=v,places=a.places[1:])
    a.make(id=key,layout=v,places=a.places[1:],release=a.members[:1])
    latest,original=a.read()['plans'][0]['versions']
    assert latest['places']==a.places[1:] and original==before['plans'][0]['versions'][0]
    with pytest.raises(Problem):a.post('layout',items=[moved])
    with pytest.raises(Problem):a.post('layout',items=[reduced,reduced])
    with pytest.raises(Problem):a.post('layout',items=[dict(reduced,kind='Door')])
    with pytest.raises(Problem):a.post('layout',items=[dict(reduced,id=uid())])


def test_roster_and_scope(classroom):
    a=classroom
    key=a.make()
    before=a.read()
    for bad in [a.places*2,[dict(a.places[0],seat=uid())],[dict(a.places[0],member=uid())],
                [a.places[0],dict(a.places[1],member=a.members[0])]]:
        with pytest.raises(Problem):a.make(places=bad)
    with pytest.raises(Problem):a.make(room=a.second)
    with pytest.raises(Problem):a.make(year=uid())
    for token in (a.tb,a.token):
        for op,data in [('seating',a.pair),('saveSeating',{**a.pair,**a.fields}),('activatePlan',dict(a.pair,id=key))]:
            with pytest.raises(Problem):command(a,op,data,token=token)
    assert a.read()==before
    command(a,'leave',dict(course=a.cid,id=a.members[0],day='2027-02-01'))
    with pytest.raises(Problem):a.make(id=key,day='2027-02-02')
    a.make(id=key,day='2027-02-02',places=a.places[1:],release=a.members[:1])
    latest,old=a.read()['plans'][0]['versions']
    assert len(latest['roster'])==2 and len(old['roster'])==3 and old==before['plans'][0]['versions'][0]


@pytest.mark.parametrize('op',['saveSeating','activatePlan','archivePlan'])
def test_competing_changes(classroom,op):
    a=classroom
    if op=='saveSeating':choices=[dict(a.fields,name=n) for n in ('A','B')]
    else:
        keys=[a.make(name=n) for n in 'ABC']
        choices=[dict(id=k) if op=='activatePlan' else dict(id=keys[0],successor=k) for k in keys[1:]]
    rev=command(a)['revision']
    def race(choice):
        try:return command(a,op,{**a.pair,**choice},rev=rev)['revision']
        except Problem as exc:return exc.status
    with ThreadPoolExecutor(2) as pool:assert sorted(pool.map(race,choices))==[rev+1,409]
    assert len(active(a.read()))==1


def test_room_link_preserves_schedule(classroom):
    a=classroom
    apply(a)
    before=items(a)
    for name in ('Room 12','room 12'):
        state=command(a,'linkRoom',dict(course=a.cid,name=name))
        assert dict(course=a.cid,room=state['changed']) in state['links']
    assert len(state['rooms'])==3 and items(a)==before
    assert not a.post('seating',room=state['changed'])['plans']


@pytest.mark.parametrize('single',[True,False])
def test_encrypted_seating_recovery(classroom,single):
    a=classroom
    key=a.make()
    a.make(id=key,name='Window')
    before=a.read()
    backup=a.backup(a.alice) if single else a.backup()
    a.post('archivePlan',id=key)
    if single:a.restore(backup,a.alice,a.pw)
    else:a.restore(backup)
    a.ta=a.login('alice',a.pw)
    assert a.read()==before


def test_corrupt_selection_and_rollback(classroom,monkeypatch):
    a=classroom
    a.make()
    before=a.read()
    def corrupt(w,u):
        sql(w,'DELETE FROM seating_selection')
        seating.verify(w)
    with pytest.raises(Problem):a.teaching(a.ta,csrf(a.ta),True,corrupt)
    original=seating.sql
    def fail(w,statement,**params):
        result=original(w,statement,**params)
        if statement.startswith('INSERT INTO placements'):raise Problem(503,'Late failure')
        return result
    monkeypatch.setattr(seating,'sql',fail)
    with pytest.raises(Problem):a.make(name='Interrupted')
    assert a.read()==before


def test_reimport_return_and_historical_versions(classroom):
    from test_stage2 import upload
    a=classroom
    text='Surname,First,ID\nReed,Mel,0005'
    state=upload(a,a.cid,text)
    member=next(e['id'] for e in state['spans'] if e['id'] not in a.members)
    a.make(places=[dict(a.places[0],member=member)])
    before=a.read()
    command(a,'leave',dict(id=member,course=a.cid,day='2027-02-04'))
    upload(a,a.cid,text,day='2027-02-07')
    state=upload(a,a.cid,text,day='2027-02-10')
    assert sum(e['id']==member for e in state['spans'])==2
    assert a.read()==before


def test_revoked_during_save(classroom,monkeypatch):
    a=classroom
    before=a.read()
    original=seating.sql
    def interrupt(w,statement,**data):
        result=original(w,statement,**data)
        if statement.startswith('INSERT INTO arrangements'):a.manage(a.access,a.alice,'disabled')
        return result
    monkeypatch.setattr(seating,'sql',interrupt)
    with pytest.raises(Problem):a.make()
    a.manage(a.access,a.alice,'active')
    a.ta=a.login('alice',a.pw)
    assert a.read()==before


def test_shared_geometry_without_member_transfer(classroom):
    a=classroom
    original=a.make()
    course=command(a,'class',dict(COURSE,name='Shared room'))['changed']
    state=command(a,'student',dict(first='Bea',surname='Fox',course=course,day=START))
    member=next(e['id'] for e in state['spans'] if e['course']==course)
    second=a.make(course=course,places=[dict(a.places[0],member=member)])
    assert member not in str(a.read())
    assert a.members[0] not in str(a.post('seating',course=course))
    with pytest.raises(Problem):a.post('layout',items=[],reviewed=[original])
    a.post('layout',items=[],reviewed=[original,second])
    assert a.read()['plans'][0]['versions'][0]['layout']==a.layout
    assert any(p['versions'][0].get('roster') for p in a.post('seating',course=course)['plans'])


def test_new_year_no_automatic_seating(classroom):
    from test_stage2 import YEAR
    import json
    a=classroom
    key=a.make()
    y=json.loads(json.dumps(YEAR).replace('2027','2028'))
    state=command(a,'calendar',dict(years=[a.year,y]))
    other=state['calendar']['years'][1]['id']
    with pytest.raises(Problem):a.make(id=key,year=other,day='2028-02-03')
    a.make(year=other,day='2028-02-03',places=[],name='Fresh')
    current=a.read()
    assert active(current)==[key]
    assert current['plans'][1]['versions'][0]['places']==[]
