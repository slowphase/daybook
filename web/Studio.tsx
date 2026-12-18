import {useEffect,useRef,useState,type FormEvent,type CSSProperties,type ReactNode} from 'react'
import {Plus,Search,CalendarDays,ChevronLeft,ChevronRight,Upload,Users,MapPin,Pencil,Check,Trash2,ArrowLeft,Clock3,BookOpen,History} from 'lucide-react'
import './studio.css'
import {Markbooks} from './Markbooks'
import {Workspace} from './Planner'
import {Review,type Journey,type Schedule,type Proposal} from './Timetable'
import {Years,type Space} from './Years'
import {Seating} from './Seating'

type Course={id:string;name:string;subject:string;year:string;status:string;colour:string}
type Student={id:string;first:string;surname:string;identifier:string}
type Span={id:string;course:string;student:string;start:string;end:string|null}
type Range={id?:string;name:string;start:string;end:string}
export type Period=Range & {kind:string}
type ExceptionDay={day:string;kind:string;label:string;cycle:number}
type Alternative={id?:string;name:string;cycle:number;days:number[];periods:Period[]}
export type Year=Range & {alternatives:Alternative[];days:number[];anchor:string;length:number;terms:Range[];periods:Period[];exceptions:ExceptionDay[]}
type Config={timezone:string;years:Year[]}
export type Day={periods?:Period[];schedule?:string;day:string;term:string;week:number;cycle:string;year:string;reason:string;teaching:boolean}
export type Data=Schedule & {space:string;spaces:Space[];classes:Course[];students:Student[];spans:Span[];today:string;calendar:Config;revision:number;
  history:{id:string;version:number;saved:number}[];rooms:{id:string;name:string}[];links:{course:string;room:string}[];pastRooms:{course:string;room:string}[]}
type Call=(op:string,data:object)=>Promise<any>
export type Props={s:Data;call:Call;save:Call}
import {palette,toneFor} from './palette'
function Badge({colour}:{colour:string}){
  const tone=toneFor(colour)
  const luminance=(hex:string)=>[1,3,5].reduce((sum,i,j)=>{
    const n=parseInt(hex.slice(i,i+2),16)/255
    return sum+[.2126,.7152,.0722][j]*(n<=.04045?n/12.92:((n+.055)/1.055)**2.4)
  },0)
  const light=luminance(colour)
  const fg=tone&&(light+.05)/(luminance(tone)+.05)>=3?tone:light>.179?'#000':'#fff'
  return <span className={'badge'+(tone?' preset':'')} style={{'--class-bg':colour,'--class-fg':fg,'--class-tone':tone} as CSSProperties}><BookOpen/></span>
}
const name=(p:Student)=>p.surname+', '+p.first
const current=(span:Span,day:string)=>span.start<=day&&(!span.end||span.end>day)
const date=(day:string)=>new Date(day+'T12:00:00Z')
const format=(day:string)=>date(day).toLocaleDateString('en-AU',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})
const rooms=(s:Data,c:string)=>s.rooms.filter(r=>s.links.some(l=>l.course===c&&l.room===r.id)).map(r=>r.name)
const alpha=(i:number)=>String.fromCharCode(65+i)
const values=(e:FormEvent<HTMLFormElement>)=>{e.preventDefault();return Object.fromEntries(new FormData(e.currentTarget))}
function Heading({title,subtitle,children}:{title:string;subtitle?:string;children?:ReactNode}){
  return <div className="row title"><div><h1>{title}</h1>{subtitle&&<p>{subtitle}</p>}</div>{children}</div>
}
function SearchBox({value,change,label}:{value:string;change:(v:string)=>void;label:string}){
  return <div className="find"><Search/><input type="search" aria-label={label} placeholder={label} value={value} onChange={e=>change(e.target.value)}/></div>
}
function Back({action,label}:{action:()=>void;label:string}){
  return <button className="back" onClick={action}><ArrowLeft/>{label}</button>
}
export function Studio({calendar,load,page,route,jump,owner,openYear}:{openYear?:(id:string)=>void;owner?:string;calendar?:boolean;page?:number;route?:Journey;jump?:(page:number,r?:Journey)=>void;load:(body?:object)=>Promise<any>}){
  const [s,set]=useState<Data>(),[error,fail]=useState(''),[busy,wait]=useState(true),[notice,say]=useState('')
  const [proposal,review]=useState<{info:Proposal;answer:(ok:boolean)=>void}>()
  async function run(body?:object,write=false){
    wait(true);fail('');if(!body||!('op' in body)||body.op!=='preview')say('')
    try{
      let result=await load(body)
      if(write&&result.review){
        const yes=await new Promise<boolean>(answer=>review({info:result.review,answer}))
        review(undefined)
        if(!yes)return null
        result=await load({...body,confirm:result.review.ticket})
        if(result.review)throw Error('Preview again before saving.')
      }
      if(!body||write)set(result)
      if(write)say('Saved')
      return result
    }catch(e){fail((e as Error).message);return null}finally{wait(false)}
  }
  useEffect(()=>{void run()},[])
  useEffect(()=>{
    if(!notice)return
    const timer=setTimeout(()=>say(''),3200)
    return ()=>clearTimeout(timer)
  },[notice,s?.revision])
  const call:Call=(op,data)=>run({op,data,revision:s!.revision})
  const save:Call=(op,data)=>run({op,data,revision:s!.revision},true)
  return <div className="studio">
    <div className="feedback">{error?<p role="alert">{error}</p>:<small role="status">{busy?'Working…':notice}</small>}</div>
    {proposal&&<Review {...proposal}/>}
    {s?<fieldset disabled={busy}>{page===5?<Seating reload={()=>run()} s={s} call={call} save={save} route={route}/>:page===4?<Markbooks owner={owner!} s={s} load={load} route={route}/>:page===0||page===1?<Workspace owner={owner!} recurring={page===1} load={load} replace={set} error={error} s={s} call={call} save={save} jump={jump!}/>:calendar?<Calendar s={s} call={call} save={save} load={load} open={openYear!}/>:<Classes jump={jump!} route={route} s={s} call={call} save={save}/>}</fieldset>:
      !busy&&<button onClick={()=>run()}>Try again</button>}
  </div>
}

function Classes({s,call,save,route,jump}:Props & {route?:Journey;jump:(i:number,r:Journey)=>void}){
  const [filter,setFilter]=useState(''),[archived,archive]=useState(false),[course,select]=useState(route?.course??'')
  const [view,open]=useState(route?'detail':'list'),[day,asOf]=useState(route?.day??s.today),[person,edit]=useState<Student>()
  const [search,query]=useState(''),[history,past]=useState(false)
  const c=s.classes.find(x=>x.id===course)
  const list=s.classes.filter(x=>(x.status==='Archived')===archived&&[x.name,x.subject,x.year,...rooms(s,x.id)].join(' ').toLowerCase().includes(filter.toLowerCase()))
  const back=()=>{open(c?'detail':'list');edit(undefined)}
  const show=(id:string)=>{select(id);open('detail');past(false);query('')}
  const members=s.spans.filter(x=>x.course===course)
  const active=members.filter(x=>current(x,day))
  const available=c?.status==='Active'
  if(view==='form')return <ClassForm s={s} course={c} save={save} back={back} show={show}/>
  if(!c||view==='list')return <>
    <Heading title="My classes" subtitle={s.classes.length?'Manage rosters and class details.':'Start with a class, then add your students.'}>
      <button className="primary" onClick={()=>{select('');open('form')}}><Plus/>New class</button>
    </Heading>
    <div className="toolbar"><SearchBox value={filter} change={setFilter} label="Search classes, subjects or rooms"/>
      <button aria-pressed={!archived} onClick={()=>archive(false)}>Active</button><button aria-pressed={archived} onClick={()=>archive(true)}>Archived</button></div>
    <div className="classgrid">{list.map(x=><button key={x.id} className="course" onClick={()=>show(x.id)}>
      <span className="row"><Badge colour={x.colour}/><ChevronRight/></span>
      <strong>{x.name}</strong><span>{x.subject} · {x.year}</span>
      <small><Users size={16}/>{s.spans.filter(t=>t.course===x.id&&current(t,s.today)).length} students</small>
      <small><MapPin size={16}/>{rooms(s,x.id).join(' · ')||'No rooms assigned'}</small>
    </button>)}</div>
    {!list.length&&<section className="empty"><Users/><h2>{filter?'No matching classes':archived?'No archived classes':'Your classes will appear here'}</h2></section>}
  </>
  if(view==='import')return <Import s={s} call={call} save={save} course={c} day={day} back={back}/>
  if(view==='student')return <Person s={s} save={save} c={c} day={day} back={back} person={person}/>
  const rows=s.students.filter(p=>(name(p)+' '+p.first+' '+p.surname+' '+p.identifier).toLowerCase().includes(search.toLowerCase()))
    .flatMap(p=>(history?members:active).filter(m=>m.student===p.id).map(m=>({p,m})))
  return <>
    <Back label="All classes" action={()=>{archive(!available);open('list')}}/>
    {route?.course===course&&<p>From {route.day||"timetable"} · {route.place}</p>}
    <section className="classhead"><div className="row"><div className="identity"><Badge colour={c.colour}/>
      <div><h1>{c.name}</h1><p>{c.subject} · {c.year} · {c.status}</p></div></div>
      <button onClick={()=>jump(5,{kind:'Class',course:c.id,label:c.name,room:'',place:'',day})}>Seating plans</button>
      <button onClick={()=>jump(4,{kind:'Class',course:c.id,label:c.name,room:'',place:'',day})}>Markbook</button>
      <button onClick={()=>open('form')}><Pencil/>Edit class</button></div>
      <div className="actions"><small><Users size={17}/>{active.length} students</small><small><MapPin size={17}/>{rooms(s,c.id).join(' · ')||'No rooms assigned'}</small></div>
    </section>
    <div className="toolbar">
      <button aria-pressed={!history} onClick={()=>past(false)}>Roster</button>
      <button aria-pressed={history} onClick={()=>past(true)}><History/>History</button>
      <label className="inline">As of<input type="date" value={day} onChange={e=>e.target.value&&asOf(e.target.value)}/></label>
    </div>
    <section><div className="toolbar rosterTools"><SearchBox label="Find a student" value={search} change={query}/>
      {available&&<><button onClick={()=>open('import')}><Upload/>Import CSV</button>
      <button className="primary" onClick={()=>open('student')}><Plus/>Add student</button></>}</div>
      {!rows.length?<p className="blank">{search?'No matching students.':'No enrolments to display.'}</p>:rows.map(({p,m})=>
      <div className="student" key={m.id+m.start}>
        <span className="initial">{p.first[0]}{p.surname[0]}</span><div><strong>{name(p)}</strong><small>{p.identifier||'No identifier'}</small></div>
        <small>From {format(m.start)}{m.end?' · Left '+format(m.end):''}</small>
        <div className="actions"><button aria-label={'Edit '+name(p)} onClick={()=>{edit(p);open('student')}}><Pencil/></button>
        {available&&!m.end&&<button onClick={()=>{if(confirm('End enrolment from '+format(day)+'? Earlier records stay in history.'))void save('leave',{course,id:m.id,day})}}>End</button>}</div>
      </div>)}
      {available&&<small>To end an enrolment, set “As of” to the first day out of class, then choose End.</small>}
    </section>
  </>
}

type Panel={s:Data;save:Call;back:()=>void}
function ClassForm({s,course:c,save,back,show}:Panel&{course?:Course;show:(id:string)=>void}){
  const [colour,pick]=useState(c?.colour??palette[0][1])
  return <><Back label="Cancel" action={back}/><section data-dirty>
    <h1>{c?'Edit class':'New class'}</h1>
    <form onSubmit={async e=>{
      const fields=values(e)
      const result=await save('class',{...fields,id:c?.id,colour,rooms:String(fields.rooms).split(',').map(x=>x.trim()).filter(Boolean)})
      if(result)show(result.changed)
    }}>
      <label>Class name<input required name="name" maxLength={80} defaultValue={c?.name}/></label>
      <div className="pair"><label>Subject<input name="subject" required maxLength={80} defaultValue={c?.subject}/></label>
      <label>Year group<input name="year" required maxLength={40} defaultValue={c?.year}/></label></div>
      <label>Rooms · comma separated<input name="rooms" list="knownRooms" defaultValue={c?rooms(s,c.id).join(', '):''}/></label>
      <datalist id="knownRooms">{s.rooms.map(r=><option key={r.id} value={r.name}/>)}</datalist>
      <label>Status<select name="status" defaultValue={c?.status}><option>Active</option><option>Archived</option></select></label>
      <div className="palette">{palette.map(([label,hex])=><button type="button" key={label} aria-pressed={colour===hex} onClick={()=>pick(hex)}>
        <span style={{backgroundColor:hex}}>{colour===hex&&<Check/>}</span>{label}</button>)}</div>
      <label className="inline">Custom colour<input type="color" value={colour} onChange={e=>pick(e.target.value)}/>{colour}</label>
      <button className="primary">Save class</button>
    </form></section></>
}
function Person({s,save,c,day,back,person:p}:Panel&{c:Course;day:string;person?:Student}){
  const [sid,pick]=useState(''),[distinct,confirmNew]=useState(false)
  return <><Back label="Back to class" action={back}/><section data-dirty>
    <Heading title={p?'Edit student':'Add student'} subtitle={p?'Changes apply to every class for this student.':c.name+' · From '+format(day)}/>
    <form onSubmit={async e=>{
      const fields=values(e)
      const result=sid?await save('join',{course:c.id,id:sid,day}):await save('student',{...fields,distinct,...(p?{id:p.id}:{course:c.id,day})})
      if(result)back()
    }}>
      {!p&&<label>Student record<select value={sid} onChange={e=>pick(e.target.value)}><option value="">Create new student</option>
      {s.students.map(v=><option value={v.id} key={v.id}>{name(v)} · {v.identifier||v.id.slice(0,8)}</option>)}</select></label>}
      {!sid&&<><label>First name<input name="first" maxLength={100} defaultValue={p?.first} required/></label>
      <label>Surname<input name="surname" maxLength={100} defaultValue={p?.surname} required/></label>
      <label>Identifier (optional)<input name="identifier" maxLength={100} defaultValue={p?.identifier}/></label>
      {!p&&<label className="inline"><input type="checkbox" checked={distinct} onChange={e=>confirmNew(e.target.checked)}/>Create a distinct record even if a name matches</label>}</>}
      <button className="primary">{p?'Save student':'Enrol student'}</button>
    </form></section></>
}

type Match=Student & {options:string[];create:boolean;choice:string;reason:string}
function Import({s,call,save,course,day,back}:Props&{course:Course;day:string;back:()=>void}){
  const [headers,head]=useState<string[]>([]),[content,file]=useState(''),[problem,fail]=useState('')
  const [mapping,map]=useState<number[]>([]),[review,set]=useState<{ticket:string;rows:Match[]}>()
  const [choices,choose]=useState<string[]>([]),[end,close]=useState<string[]>([])
  const reading=useRef(0),picker=useRef<HTMLInputElement>(null)
  const people=new Map(s.students.map(p=>[p.id,p]))
  const reset=()=>{set(undefined);close([])}
  async function read(f?:File){
    const request=++reading.current
    reset();head([]);fail('')
    if(!f)return
    if(f.size>65536){fail('File too large. Choose a CSV up to 64 KiB.');return}
    try{
      const bytes=new Uint8Array(await f.arrayBuffer())
      if(request!==reading.current)return
      const encoded=btoa(Array.from(bytes,n=>String.fromCharCode(n)).join(''))
      const result=await call('columns',{content:encoded})
      if(!result||request!==reading.current)return
      const h:string[]=result.headers
      file(encoded);head(h);map([h.findIndex(v=>/first|given/i.test(v)),h.findIndex(v=>/surname|last|family/i.test(v)),h.findIndex(v=>/^id$|identifier/i.test(v))])
    }catch{fail('Could not read this file.')}
  }
  const input={course:course.id,day,content,first:mapping[0],surname:mapping[1],identifier:mapping[2]<0?null:mapping[2]}
  const absent=s.spans.filter(m=>m.course===course.id&&!m.end&&m.start<day&&!choices.includes(m.student))
  return <><Back label="Back to class" action={back}/><section data-dirty>
    <Heading title="Import roster" subtitle={course.name+' · Effective '+format(day)}/>
    <label className="drop" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(picker.current)picker.current.files=e.dataTransfer.files;void read(e.dataTransfer.files[0])}}>
      <Upload/>Drop a CSV here or choose a file<small>Fictional data only · UTF-8 · 64 KiB · 300 rows</small>
      <input ref={picker} type="file" accept=".csv,text/csv" onChange={e=>void read(e.target.files?.[0])}/></label>
    {problem&&<p role="alert">{problem}</p>}
    {!!headers.length&&<><div className="mapping">{['First name','Surname','Identifier (optional)'].map((label,i)=><label key={i}>{label}
      <select value={mapping[i]} onChange={e=>{reset();map(mapping.map((v,k)=>i===k?+e.target.value:v))}}>
        <option value={-1}>{i===2?'None':'Select column'}</option>{headers.map((h,k)=><option key={k} value={k}>{h}</option>)}
      </select></label>)}</div>
      <button onClick={async()=>{reset();const r=await call('review',input);if(r){set(r);choose(r.rows.map((x:Match)=>x.choice))}}}>Preview roster</button></>}
    {review&&<><h2>Review {review.rows.length} rows</h2><p>Matching keeps stored names and enrolments. A mapped identifier fills a missing one. Choose a distinct record only for a different person.</p>
      {review.rows.map((r,i)=><div className="match" key={i}><div><strong>{name(r)}</strong><small>{r.identifier} · {r.reason}</small></div>
        <select aria-label={'Resolve row '+(i+2)} value={choices[i]} onChange={e=>{close([]);choose(choices.map((x,k)=>i===k?e.target.value:x))}}>
          <option value="">Choose an action</option>{r.options.map(id=>{const p=people.get(id)!;return <option key={id} value={id}>Use {name(p)} · {p.identifier||id.slice(0,8)}</option>})}
          {r.create&&<option value="new">Create distinct student</option>}<option value="skip">Skip row</option>
        </select></div>)}
      {absent.length>0&&<details><summary>Other current enrolments · keep by default ({absent.length})</summary>
        {absent.map(m=><label key={m.id} className="inline"><input type="checkbox" checked={end.includes(m.id)}
          onChange={e=>close(e.target.checked?[...end,m.id]:end.filter(id=>id!==m.id))}/>End {name(people.get(m.student)!)} from {format(day)}</label>)}</details>}
      <div className="toolbar"><button className="primary" disabled={choices.includes('')} onClick={async()=>{
        if(end.length&&!confirm('End '+end.length+' enrolments from '+format(day)+'?'))return
        if(await save('commit',{...input,ticket:review.ticket,choices,end}))back()
      }}>Import students</button><small>{choices.filter(x=>!x).length} unresolved · {end.length} ending</small></div>
    </>}
  </section></>
}

const weekday=['Mon','Tue','Wed','Thu','Fri','Sat','Sun']
function fresh(year:number):Year{
  const start=year+'-01-01',end=year+'-12-31'
  return {alternatives:[],name:String(year),start,end,anchor:start,days:[0,1,2,3,4],length:2,terms:[{name:'Term 1',start,end}],
    periods:[{kind:'Lesson',name:'Period 1',start:'09:00',end:'10:00'},{kind:'Break',name:'Morning tea',start:'10:00',end:'10:20'}],exceptions:[]}
}
function Calendar({s,call,save,load,open}:Props & {load:(body:object)=>Promise<any>;open:(id:string)=>void}){
  const [config,update]=useState(s.calendar),[selected,pick]=useState(0)
  const [day,focus]=useState(s.today),[days,display]=useState<Day[]>([])
  const [editing,edit]=useState(false),[version,view]=useState('')
  const y=config.years[selected]
  const active=config.years.find(x=>x.start<=day&&x.end>=day)
  const dirty=JSON.stringify(config)!==JSON.stringify(s.calendar)&&!version
  async function preview(cfg:Config,d:string){
    const r=await call('preview',{config:cfg,day:d})
    if(r){focus(d);display(r.days);edit(false)}
  }

  const shift=(step:number)=>{
    const d=date(day);d.setUTCDate(1);d.setUTCMonth(d.getUTCMonth()+step)
    void preview(config,d.toISOString().slice(0,10))
  }
  const info=days.find(d=>d.day===day)
  const change=(part:Partial<Year>)=>update({...config,years:config.years.map((entry,i)=>i===selected?{...entry,...part}:entry)})
  function add(){
    const year=Math.max(+s.today.slice(0,4),...config.years.map(x=>+x.end.slice(0,4)+1))
    const item=fresh(year)
    pick(config.years.length);update({...config,years:[...config.years,item]});focus(item.start);edit(true)
  }
  function saveButton(){
    return <button className="primary" disabled={!dirty} onClick={async()=>{
      const result=await save('calendar',config)
      if(result){update(result.calendar);const d=y&&!(y.start<=day&&day<=y.end)?y.terms[0].start:day||result.today;display([]);focus(d);edit(false)}
    }}><Check/>Save calendar</button>
  }
  useEffect(()=>{if(!editing&&!days.length)void preview(s.calendar,day)},[s.revision])
  return <div data-dirty={dirty?'yes':undefined}>
    {!editing&&!dirty&&!version&&<Years key={s.revision} s={s} load={load} open={open}/>}
    <Heading title="Academic calendar" subtitle={config.timezone+' · '+(dirty?'Unsaved preview':version?'Read-only revision':'Monday starts each week')}>
      <div className="actions">
        {!version&&!editing&&<button onClick={()=>{pick(Math.max(0,config.years.indexOf(active!)));edit(true)}}><Pencil/>Edit settings</button>}
        {!version&&!editing&&dirty&&saveButton()}
        {!version&&!dirty&&!config.years.length&&<button className="primary" onClick={add}><Plus/>Add year</button>}
      </div>
    </Heading>
    {editing?<section className="editor">
      <div className="pair"><label>Workspace timezone<input list="zones" value={config.timezone} onChange={e=>update({...config,timezone:e.target.value})}/></label>
        <datalist id="zones">{['Australia/Brisbane','Australia/Sydney','Australia/Perth','Australia/Melbourne','Pacific/Auckland','UTC','America/New_York','Europe/London'].map(t=><option key={t}>{t}</option>)}</datalist>
        {!!y&&<label>Academic year<select value={selected} onChange={e=>{pick(+e.target.value);focus(config.years[+e.target.value].start)}}>
          {config.years.map((v,i)=><option key={i} value={i}>{v.name}</option>)}</select></label>}</div>
      {y&&<>
        <div className="actions"><button disabled={s.spaces.some(x=>x.space)} onClick={()=>{
          if(confirm('Remove this year from the new version? Older saved versions stay available.')){
            update({...config,years:config.years.filter((_,i)=>i!==selected)});pick(0);focus(s.today)
          }
        }}><Trash2/>Remove year</button></div>
        <div className="fields"><label>Year name<input value={y.name} onChange={e=>change({name:e.target.value})}/></label>
          <label>Year starts<input type="date" value={y.start} onChange={e=>change({start:e.target.value})}/></label>
          <label>Year ends<input type="date" value={y.end} onChange={e=>change({end:e.target.value})}/></label></div>
        <div className="row"><h2>Terms</h2><button onClick={()=>change({terms:[...y.terms,{name:'Term '+(1+y.terms.length),start:'',end:''}]})}><Plus/>Add term</button></div>
        {y.terms.map((term,i)=><div key={i} className="fields">
          {(['name','start','end'] as const).map(k=><label key={k}>Term {k}<input type={k==='name'?'text':'date'} value={term[k]}
            onChange={e=>change({terms:y.terms.map((t,j)=>i===j?{...t,[k]:e.target.value}:t)})}/></label>)}
          <button aria-label={'Remove term '+(i+1)} onClick={()=>change({terms:y.terms.filter((_,j)=>i!==j)})}><Trash2/></button>
        </div>)}
        <h2>Teaching weekdays</h2><div className="actions">{weekday.map((d,i)=><button key={d} aria-pressed={y.days.includes(i)}
          onClick={()=>change({days:y.days.includes(i)?y.days.filter(v=>v!==i):[...y.days,i]})}>{d}</button>)}</div>
        <div className="pair"><label>Cycle length<select value={y.length} onChange={e=>change({length:+e.target.value})}>
          {Array.from({length:26},(_,i)=><option key={i} value={i+1}>{i+1} week{i?'s':''}</option>)}</select></label>
          <label>Week A anchor<input type="date" value={y.anchor} onChange={e=>change({anchor:e.target.value})}/></label></div>
        <p>Cycles advance every Monday, including holidays and term breaks. Overrides affect one date only.</p>
        <div className="row"><h2>Exclusions & overrides</h2><button onClick={()=>change({exceptions:[...y.exceptions,{day:y.start,kind:'Holiday',label:'',cycle:1}]})}><Plus/>Add date</button></div>
        {y.exceptions.map((ex,i)=>{
          const patch=(v:Partial<ExceptionDay>)=>change({exceptions:y.exceptions.map((entry,j)=>i===j?{...entry,...v}:entry)})
          return <div className="fields" key={i}>
            <label>Date<input type="date" value={ex.day} onChange={e=>patch({day:e.target.value})}/></label>
            <label>Rule<select value={ex.kind} onChange={e=>patch({kind:e.target.value})}>{['Holiday','Pupil-free','Other','Teaching','Cycle'].map(k=><option key={k}>{k}</option>)}</select></label>
            <label>Description<input value={ex.label} onChange={e=>patch({label:e.target.value})}/></label>
            {['Teaching','Cycle'].includes(ex.kind)&&<label>Cycle<select value={ex.cycle} onChange={e=>patch({cycle:+e.target.value})}>
              {Array.from({length:y.length},(_,j)=><option key={j} value={j+1}>{alpha(j)}</option>)}</select></label>}
            <button aria-label={'Remove date '+(i+1)} onClick={()=>change({exceptions:y.exceptions.filter((_,j)=>j!==i)})}><Trash2/></button>
          </div>
        })}
        <Periods title="Standard bell schedule" periods={y.periods} change={periods=>change({periods})}/>
        <p>Used every teaching day unless an alternative matches. A cycle-specific schedule takes priority.</p>
        {y.alternatives.map((a,i)=>{
          const patch=(changes:Partial<Alternative>)=>change({alternatives:y.alternatives.map((v,k)=>i===k?{...v,...changes}:v)})
          return <div key={i} className="alternative">
            <div className="row"><h2>Alternative schedule</h2>
              <button onClick={()=>change({alternatives:y.alternatives.filter((_,k)=>k!==i)})}>Remove schedule</button></div>
            <div className="pair"><label>Schedule name<input value={a.name} onChange={e=>patch({name:e.target.value})}/></label>
              {(y.length>1||a.cycle>0)&&<label>Applies in<select value={a.cycle} onChange={e=>patch({cycle:+e.target.value})}>
                {a.cycle>y.length&&<option value={a.cycle}>Reassign week {alpha(a.cycle-1)}</option>}
                <option value={0}>Every cycle week</option>
                {Array.from({length:y.length},(_,k)=><option key={k} value={k+1}>Week {alpha(k)}</option>)}
              </select></label>}</div>
            <div className="actions">{weekday.map((d,j)=><button key={d} aria-label={a.name+' '+d} aria-pressed={a.days.includes(j)}
              onClick={()=>patch({days:a.days.includes(j)?a.days.filter(v=>v!==j):[...a.days,j]})}>{d}</button>)}</div>
            <Periods title={a.name} periods={a.periods} change={periods=>patch({periods})}/>
          </div>
        })}
        <button onClick={()=>change({alternatives:[...y.alternatives,{name:'Schedule '+(1+y.alternatives.length),days:[],cycle:0,
          periods:y.periods.map(({id,...p})=>p)}]})}><Plus/>Add alternative schedule</button>
      </>}
      <div className="actions sticky"><button onClick={()=>{if(!dirty||confirm('Discard calendar edits?')){update(s.calendar);void preview(s.calendar,s.today)}}}>Cancel</button>
      <button onClick={()=>preview(config,y?.terms[0]?.start||day)}>Preview changes</button>{saveButton()}</div>
    </section>:<>
      <div className="toolbar"><button aria-label="Previous month" onClick={()=>shift(-1)}><ChevronLeft/></button>
        <h2>{date(day).toLocaleDateString('en-AU',{month:'long',year:'numeric',timeZone:'UTC'})}</h2>
        <button aria-label="Next month" onClick={()=>shift(1)}><ChevronRight/></button>
        <button onClick={()=>preview(config,s.today)}>Today</button>
        <input type="date" aria-label="Preview date" value={day} onChange={e=>e.target.value&&preview(config,e.target.value)}/>
      </div>
      {!config.years.length&&<p>Add your first academic year to calculate terms, weeks and cycles.</p>}
      <div className="preview"><section className="month">
        {weekday.map(d=><b key={d}>{d}</b>)}
        {Array.from({length:days.length?(date(days[0].day).getUTCDay()+6)%7:0},(_,i)=><span key={i}/>)}
        {days.map(d=><button key={d.day} aria-pressed={d.day===day} className={d.teaching?'teach':d.term?'off':'outside'}
          aria-label={format(d.day)+' '+d.reason+(d.term?' '+d.term+' week '+d.week+' cycle '+d.cycle:'')} onClick={()=>focus(d.day)}>
          <strong>{+d.day.slice(-2)}</strong><small>{d.teaching?'W'+d.week+' · '+d.cycle:d.reason==='Non-teaching day'?'':d.term?'Off':''}</small>
        </button>)}
      </section>
      <section className="dayinfo"><small><CalendarDays size={18}/>{format(day)}</small>
        <h2>{info?.term||info?.year||'Preview'}</h2>
        {info?.term&&<p>Week {info.week} · Cycle {info.cycle}</p>}
        <strong>{info?.reason}</strong>
        {info?.teaching&&<small>{info.schedule} schedule</small>}
        {info?.teaching&&info.periods?.map(p=><div key={p.start} className="period"><small><Clock3 size={15}/>{p.start} – {p.end}</small>
          {p.name}<small>{p.kind}</small></div>)}
      </section></div>
      {!dirty&&s.history.length>0&&<label className="inline"><History size={18}/>Saved versions<select value={version} onChange={async e=>{
        const id=e.target.value,r=id?await call('history',{id}):{config:s.calendar}
        if(r){view(id);update(r.config);await preview(r.config,day)}
      }}><option value="">Current</option>{s.history.map(h=><option value={h.id} key={h.id}>Revision {h.version} · {new Date(h.saved*1000).toLocaleString('en-AU',{timeZone:s.calendar.timezone})}</option>)}</select></label>}
    </>}
  </div>
}

function Periods({title,periods,change}:{title:string;periods:Period[];change:(periods:Period[])=>void}){
  return <div className="schedule">
    <div className="row"><h2>{title}</h2><button onClick={()=>change([...periods,{kind:'Lesson',name:'',start:'',end:''}])}><Plus/>Add period</button></div>
    {periods.map((p,i)=>{
      const patch=(v:Partial<Period>)=>change(periods.map((entry,j)=>i===j?{...entry,...v}:entry))
      return <div className="fields" key={i}>
        <label>Kind<select value={p.kind} onChange={e=>patch({kind:e.target.value})}><option>Lesson</option><option>Break</option></select></label>
        {(['name','start','end'] as const).map(k=><label key={k}>Period {k}<input type={k==='name'?'text':'time'} value={p[k]} onChange={e=>patch({[k]:e.target.value})}/></label>)}
        <button aria-label={'Remove period '+(i+1)} onClick={()=>change(periods.filter((_,j)=>j!==i))}><Trash2/></button>
      </div>
    })}
  </div>
}
