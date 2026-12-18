"""Fictional records only. Stage 5 independent arithmetic and export witnesses."""
import asyncio, base64, csv, io, json, os, zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

import httpx
import pytest
from openpyxl import load_workbook

from api import marks
from api.auth import csrf
from api.main import create
from api.store import Problem,sql
from test_stage2 import command,START,upload
from test_stage3 import school

SCALE=[dict(grade=k,floor=str(v)) for k,v in zip('ABCDE',[85,70,55,40,0])]


@pytest.fixture
def book(school):
    a=school
    a.scope=dict(course=a.cid,year=a.year['id'])
    a.terms=[t['id'] for t in a.year['terms']]
    a.post=lambda op,**data:command(a,op,{**a.scope,**data})
    for given,surname,num in [('Eden','Vale','0002'),('Kai','Finch','0001')]:
        command(a,'student',dict(first=given,surname=surname,identifier=num,course=a.cid,day=START))
    a.ids=[]
    for i,maximum in enumerate(['20','30','100']):
        state=a.post('assessment',term=a.terms[i//2],name=['Inquiry','Journal','Exam'][i],source=0,
                weight=['2','1','1'][i],scale=SCALE,fields=[dict(name='Raw',kind='Marks',maximum=maximum),
                dict(name='Rate',kind='Auto %'),dict(name='Level',kind='Auto grade'),dict(name='Comment',kind='Text')])
        a.ids.append(state['changed'])
    a.groups=state['book']['groups']
    a.rows=state['book']['rows']
    a.row=a.rows[0]['id']
    a.cell=lambda i,v,j=0:dict(row=a.row,field=a.groups[i]['fields'][j]['id'],value=v)
    a.post('marks',cells=[a.cell(i,v) for i,v in enumerate(['15','15','90'])])
    a.config=dict(name='Semester 1',terms=a.terms,selected=a.ids,weights=dict(zip(a.terms,['1','3'])),
                policy=dict(method='Points',rounding='Half up',places=2,missing='Exclude',scale=SCALE))
    return a


def result(a,method='Points',**policy):
    p=dict(a.config,policy={**a.config['policy'],'method':method,**policy})
    a.rep=a.post('report',**p)['changed']
    return a.post('gradeView',report=a.rep)['view']['results'][a.row]


@pytest.mark.parametrize('method,expected',[('Points','80.00'),('Weighted','72.50'),('Equal terms','75.00'),('Custom terms','82.50')])
def test_calculations(book,method,expected):
    a=book
    r=result(a,method)
    assert r['percent']==expected and r['grade']=='B' and len(r['parts'])==3
    assert [x['id'] for x in r['parts']]==a.ids
    assert a.post('book')['book']['rows'][0]['cells'][a.cell(0,'',2)['field']]=='B'
    with pytest.raises(Problem):a.post('report',**dict(a.config,selected=a.ids+[a.ids[0]]))
    with pytest.raises(Problem):a.post('report',**dict(a.config,selected=[a.cell(0,'')['field']]))
    with pytest.raises(Problem):a.post('report',**dict(a.config,policy=dict(a.config['policy'],method='')))


def test_precision_and_missing(book):
    a=book
    for value,expected in [('0','70.00'),('','80.77'),(':A','80.77'),(':E','80.77'),(':N','80.77')]:
        a.post('marks',cells=[a.cell(0,value)])
        assert result(a)['percent']==expected
        assert bool(result(a,missing='Incomplete')['reason'])==(value in ('',':A'))
    a.post('marks',cells=[a.cell(2,'84.985')])
    a.config.update(selected=[a.ids[2]],terms=a.terms[1:],weights={a.terms[1]:'1'})
    assert result(a)['percent']=='84.99'
    assert result(a,rounding='Half even')['percent']=='84.98'
    a.post('marks',cells=[a.cell(2,'84.995')])
    assert result(a)['grade']=='A'


def test_batch_history_and_snapshot(book):
    a=book
    assert [r['surname'] for r in a.rows]==['Finch','Vale']
    v=a.post('book')['revision']
    bad=[a.cell(0,'0'),a.cell(1,'31')]
    for op in ['previewMarks','marks']:
        with pytest.raises(Problem):a.post(op,cells=bad)
    assert a.post('book')['revision']==v
    applied=a.post('marks',cells=[a.cell(0,'0'),a.cell(1,'0')])
    a.post('undoMarks',revision=applied['revision'])
    assert result(a)['percent']=='80.00'
    a.post('override',report=a.rep,row=a.row,grade='A')
    snap=a.post('submit',report=a.rep)['changed']
    before=a.post('gradeView',snapshot=snap)['view']
    a.post('marks',cells=[a.cell(2,'10')])
    a.post('override',report=a.rep,row=a.row,grade='C')
    a.post('arrange',assessment=a.ids[2],action='archive')
    assert a.post('gradeView',report=a.rep)['view']['results'][a.row]['reason']
    a.post('arrange',assessment=a.ids[2],action='restore')
    assert a.post('gradeView',snapshot=snap)['view']==before
    assert before['report']['overrides'][a.row]=='A' and before['results'][a.row]['grade']=='B'
    assert a.post('gradeView',report=a.rep)['view']['results'][a.row]['percent']=='26.67'
    assert a.post('submit',report=a.rep)['changed']!=snap
    with pytest.raises(Problem):command(a,'marks',{**a.scope,'cells':[a.cell(1,'0')]},rev=v)


def test_returning_and_reimport(book):
    a=book
    command(a,'leave',dict(course=a.cid,id=a.row,day='2027-02-02'))
    command(a,'join',dict(course=a.cid,id=a.rows[0]['student'],day='2027-04-14'))
    upload(a,a.cid,'Surname,First,ID\nFinch,Kai,0001\nVale,Eden,0002',day='2027-04-15')
    state=a.post('book')['book']
    assert state['rows'][0]['id']==a.row and len(state['rows'][0]['spans'])==2
    assert result(a)['percent']=='80.00'


@pytest.mark.parametrize('who',['tb','token'])
def test_isolation(book,who):
    a=book
    result(a)
    snap=a.post('submit',report=a.rep)['changed']
    for op,extra in [('book',{}),('marks',dict(cells=[a.cell(1,'0')])),('submit',dict(report=a.rep)),
                     ('gradeExport',dict(snapshot=snap)),('override',dict(report=a.rep,row=a.row,grade='A'))]:
        with pytest.raises(Problem):command(a,op,{**a.scope,**extra},token=getattr(a,who))


@pytest.mark.parametrize('single',[True,False])
def test_restore(book,single):
    a=book
    result(a)
    snap=a.post('submit',report=a.rep)['changed']
    before=a.post('gradeView',snapshot=snap)
    bid=a.backup(a.alice) if single else a.backup()
    a.post('marks',cells=[a.cell(0,'0')])
    if single:a.restore(bid,a.alice,a.pw)
    else:a.restore(bid)
    a.ta=a.login('alice',a.pw)
    assert a.post('gradeView',snapshot=snap)==before
    assert result(a)['percent']=='80.00'


@pytest.mark.parametrize('kind',['csv','xlsx'])
@pytest.mark.parametrize('combined',[False,True])
def test_export(book,kind,combined):
    a=book
    a.post('marks',cells=[a.cell(0,'-1.25'),a.cell(1,'0'),a.cell(2,':E')])
    a.config['name']='=1+2'
    result(a)
    a.post('override',report=a.rep,row=a.row,grade='@1+2')
    scope=dict(report=a.rep) if combined else dict(term=a.terms[0])
    for x in ['=1+1',' +1','-1+2','@1+1','\t=1+1','\r+3','\n-4',' ＝4','＠1','"a,b";\nÉarth','https://example.invalid','0007']:
        a.post('marks',cells=[a.cell(0,x,3)])
        raw=base64.b64decode(a.post('gradeExport',format=kind,**scope)['content'])
        if kind=='csv':
            rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'),newline='')))
            assert len(rows)==4 and len(set(map(len,rows)))==1
            assert rows[2][2:4]==["'0001",'-1.25'] and rows[2][7]=='0'
            assert rows[2][6]==(x if x.startswith('"') else "'"+x)
            if combined:assert rows[2][-2]=="'@1+2" and rows[2][11]=='Exempt'
        else:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for name in z.namelist():
                    if name.endswith(('.xml','.rels')):
                        root=ET.fromstring(z.read(name))
                        assert not any(e.tag.split('}')[-1] in ('f','hyperlink') or e.get('TargetMode')=='External' for e in root.iter())
            sheet=load_workbook(io.BytesIO(raw)).active
            assert sheet['C4'].value=='0001' and sheet['C4'].data_type=='s'
            assert sheet['D4'].value==-1.25 and sheet['D4'].data_type=='n' and sheet['H4'].value==0
            assert sheet['G4'].value.replace('_x000D_','\r')==x and sheet['G4'].data_type=='s'
            assert sheet['D2'].value==sheet['G2'].value and sheet['E3'].value=='Rate'
            if combined:assert sheet['L4'].value=='Exempt' and sheet['U4'].value=='@1+2'
        if x=='=1+1' and os.getenv('STAGE5_SAMPLES'):
            (Path(os.environ['STAGE5_SAMPLES'])/(('Report' if combined else 'Term')+'.'+kind)).write_bytes(raw)


@pytest.mark.parametrize('revoke',[True,False])
def test_commit_guard_and_late_failure(book,monkeypatch,revoke):
    a=book
    before=a.post('book')
    original=marks.sql
    def interrupt(w,statement,**args):
        result=original(w,statement,**args)
        if statement.startswith("INSERT INTO scores"):
            if revoke:a.manage(a.access,a.alice,"disabled")
            else:raise Problem(503,"Simulated failure after first insert")
        return result
    monkeypatch.setattr(marks,'sql',interrupt)
    with pytest.raises(Problem):
        a.post('marks',cells=[a.cell(0,'12'),a.cell(1,'14')][:1 if revoke else 2])
    if revoke:
        a.manage(a.access,a.alice,"active")
        a.ta=a.login('alice',a.pw)
    assert a.post('book')==before


def test_http_export(book):
    a=book
    origin="https://127.0.0.1:19441"
    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create(a,origin)),base_url=origin) as c:
            login=await c.post("/api/login",json=dict(login="alice",password=a.pw),headers={"Origin":origin})
            proof=login.json()["csrf"]
            headers={"Origin":origin,"X-CSRF-Token":proof}
            for kind in ('csv','xlsx'):
                body=dict(op='gradeExport',data=dict(a.scope,term=a.terms[0],format=kind),revision=command(a)["revision"])
                assert (await c.post("/api/studio",json=body,headers={"Origin":origin})).status_code==403
                res=await c.post("/api/studio",json=body,headers=headers)
                assert res.status_code==200 and res.headers["cache-control"]=="no-store"
                assert res.headers["x-daybook-owner"]==a.alice and res.json()['filename'].endswith('.'+kind)
            a.manage(a.access,a.alice,"disabled")
            assert (await c.post("/api/studio",json=body,headers=headers)).status_code in (401,403)
    asyncio.run(run())


def test_fields_templates_and_history(book):
    a=book
    a.config.update(template='Faculty rule')
    result(a,'Weighted')
    snap=a.post('submit',report=a.rep)['changed']
    before=a.post('gradeView',snapshot=snap)
    g=a.groups[0]
    fields=g['fields'][::-1]
    fields[-1]['hidden']=True
    state=a.post('assessment',id=g['id'],name='Changed',term=g['term'],fields=fields,source=3,
            weight='9',scale=[dict(grade='Pass',floor='0')])['book']
    assert state['templates'][0]['policy']['method']=='Weighted'
    assert state['rows'][0]['cells'][fields[-1]['id']]=='15'
    assert state['rows'][0]['cells'][fields[1]['id']]=='Pass'
    a.post('arrange',assessment=g['id'],action='right')
    assert a.post('book')['book']['groups'][1]['id']==g['id']
    assert a.post('gradeView',snapshot=snap)==before
    for bad in [dict(a.cell(0,'1'),field='unknown'),dict(a.cell(0,'1'),row='unknown'),a.cell(0,'1',2)]:
        with pytest.raises(Problem):a.post('marks',cells=[bad])


@pytest.mark.parametrize('fmt',['csv','xlsx'])
def test_import_labels_and_frozen_exports(book,fmt):
    a=book
    upload(a,a.cid,'Surname,First,ID\n=2+2,+3,0009')
    g=a.groups[0]
    fields=g['fields']
    fields[0]['name']='@1'
    a.post('assessment',id=g['id'],name='-4',term=g['term'],fields=fields,source=0,
           scale=[dict(grade='=3',floor='0')])
    a.config['name']='＝8'
    a.config['policy']['scale']=[dict(grade='+1',floor='0')]
    result(a)
    snap=a.post('submit',report=a.rep)['changed']
    raw=base64.b64decode(a.post('gradeExport',snapshot=snap,format=fmt)['content'])
    if fmt=='csv':
        rows=list(csv.reader(io.StringIO(raw.decode('utf-8-sig'))))
        assert rows[0][-1]=="'＝8" and rows[1][3]=="'@1 / 20"
        assert any(row[:3]==["'=2+2","'+3","'0009"] for row in rows)
        assert any(row[5]=="'=3" and row[-2]=="'+1" for row in rows)
    else:
        sheet=load_workbook(io.BytesIO(raw)).active
        assert all(c.data_type!='f' and not c.hyperlink for row in sheet for c in row)
        strings={c.value for row in sheet for c in row if c.data_type=='s'}
        assert {'=2+2','+3','0009','＝8','@1 / 20','=3','+1'}<=strings


def test_single_term_manual_and_automatic(book):
    a=book
    a.config.update(terms=a.terms[:1],weights={a.terms[0]:'1'},selected=a.ids[:2])
    assert result(a)['percent']=='60.00'
    g=a.post('assessment',term=a.terms[1],name='Portfolio',source=0,scale=SCALE,
             fields=[dict(name='Percent',kind='Percent'),dict(name='Raw',kind='Marks',maximum='50'),
                     dict(name='Symbol',kind='Grade'),dict(name='Band',kind='Auto grade')])['book']['groups'][-1]
    cells=[dict(row=a.row,field=f['id'],value=x) for f,x in zip(g['fields'],['85','0','B'])]
    r=a.post('marks',cells=cells)['book']['rows'][0]
    assert [r['cells'][f['id']] for f in g['fields']]==['85','0','B','A']
    a.config.update(terms=a.terms[1:],weights={a.terms[1]:'1'},selected=[g['id']])
    assert result(a)['percent']=='85.00'
    with pytest.raises(Problem):a.post('marks',cells=[dict(cells[0],value='100.01')])


def legacy(a,places):
    # Seed a pre-R1 definition in the unchanged w6 schema. All subsequent
    # operations, including export, use the normal authenticated command path.
    data={**a.config,'id':a.rep,'policy':dict(a.config['policy'],places=places)}
    def seed(w,u):
        assert sql(w,"UPDATE reports SET definition=:v WHERE id=:i",i=a.rep,v=json.dumps(data)).rowcount==1
        return {}
    a.teaching(a.ta,csrf(a.ta),True,seed)


@pytest.mark.parametrize('places',[3,4])
def test_r1_legacy_reports(book,places):
    a=book
    result(a)
    data=dict(a.config,policy=dict(a.config['policy'],places=places))
    with pytest.raises(Problem):a.post('report',**data)
    legacy(a,places)
    a.post('report',id=a.rep,**data)
    del data['policy']['places']
    a.post('report',id=a.rep,**data)
    snap=a.post('submit',report=a.rep)['changed']
    a.post('report',id=a.rep,**a.config)
    v=a.post('gradeView',snapshot=snap)['view']
    assert v['report']['policy']['places']==places
    assert v['results'][a.row]['percent']=='80.'+'0'*places
    assert a.post('gradeView',report=a.rep)['view']['results'][a.row]['percent']=='80.00'


def test_r1_default_and_round_once(book):
    a=book
    a.post('marks',cells=[a.cell(2,'84.49999')])
    a.config.update(terms=a.terms[1:],weights={a.terms[1]:'1'},selected=a.ids[2:])
    del a.config['policy']['places']
    assert result(a)['percent']=='84'
    assert result(a,places=0)['grade']=='B'
    assert result(a,places=1)['percent']=='84.5'
    assert result(a,places=2)['percent']=='84.50'
    a.post('marks',cells=[a.cell(2,'84.5')])
    assert result(a)['grade']=='A'
    assert result(a,rounding='Half even')['grade']=='B'


@pytest.mark.parametrize('auto',[True,False])
def test_r1_qa_boundary_refuses_loss_before_download(book,auto):
    a=book
    if auto:
        a.post('marks',cells=[a.cell(0,'0')])
        g=a.groups[0]
        g['fields'][0]['maximum']='0.000003'
        a.post('assessment',id=g['id'],name=g['name'],term=g['term'],fields=g['fields'],source=0,scale=g['scale'])
        field=g['fields'][0]['id']
    else:
        state=a.post('assessment',name='Single',term=a.terms[0],source=0,
                     fields=[dict(name='Raw',kind='Marks',maximum='0.000003')])
        g=next(g for g in state['book']['groups'] if g['id']==state['changed'])
        field=g['fields'][0]['id']
    a.post('marks',cells=[dict(row=a.row,field=field,value='-9999999.999998')])
    a.config.update(terms=a.terms[:1],weights={a.terms[0]:'1'},selected=[g['id']])
    assert result(a)['percent']=='-333333333333266.67'
    with pytest.raises(Problem,match='XLSX export stopped'):a.post('gradeExport',report=a.rep,format='xlsx')
    legacy(a,4)
    snap=a.post('submit',report=a.rep)['changed']
    for target in [dict(report=a.rep),dict(snapshot=snap)]:
        expected='-333333333333266.6667'
        v=a.post('gradeView',**target)['view']
        assert v['results'][a.row]['percent']==expected
        with pytest.raises(Problem,match='Excel cannot preserve') as error:
            a.post('gradeExport',format='xlsx',**target)
        assert error.value.status==422
        assert a.post('gradeView',**target)['view']==v
        assert expected in base64.b64decode(a.post('gradeExport',format='csv',**target)['content']).decode()
    if auto:
        with pytest.raises(Problem,match='XLSX export stopped'):a.post('gradeExport',term=a.terms[0],format='xlsx')
    else:
        sheet=load_workbook(io.BytesIO(base64.b64decode(a.post('gradeExport',term=a.terms[0],format='xlsx')['content']))).active
        assert sheet['L4'].data_type=='n' and str(sheet['L4'].value)=='-9999999.999998'


def test_r1_aggregate_and_snapshot(book):
    a=book
    a.post('marks',cells=[a.cell(0,'-1.125001'),a.cell(1,'0.125001'),a.cell(2,'90.25')])
    assert result(a)['percent']=='59.50'
    snap=a.post('submit',report=a.rep)['changed']
    a.post('marks',cells=[a.cell(0,'1')])
    raw=base64.b64decode(a.post('gradeExport',snapshot=snap,format='xlsx')['content'])
    sheet=load_workbook(io.BytesIO(raw)).active
    for c,n in [('D4',-1.125001),('H4',0.125001),('P4',89.25),('Q4',150),('R4',59.5)]:
        assert sheet[c].data_type=='n' and sheet[c].value==n
    from api.sheets import download
    v=a.post('gradeView',snapshot=snap)['view']
    v['results'][a.row]['possible']='1000000000.000001'
    with pytest.raises(Problem,match='Excel cannot preserve'):download(v,'xlsx')
    v['results'][a.row]['possible']='999999999.999999'
    assert download(v,'xlsx')['content']
