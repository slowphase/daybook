import {useEffect,useRef,useState,type ReactNode} from 'react'
import {ArrowDown,ArrowUp,ChevronDown,ChevronRight,ChevronLeft,Printer,Search,PanelsTopLeft,Plus,Ellipsis,ArrowRight,Copy,Check,} from 'lucide-react'
import type {Data} from './Studio'
import {Modal,Appointment,Timetable,colour,pretty,type Agenda,type Event as Lesson,type Screen} from './Timetable'
import './planner.css'

type Kind='lesson'|'day'|'pad'
type Edit={kind:Kind;target:string;body:string;done:boolean}
type Note=Edit & {id:string;day:string;occurrence:string;context:Lesson;detached:boolean}
type Task={revision:number;body:string;completed:string|null;deleted:boolean;task:string;monday:string}
type Plan={start:string;end:string;current:string;today:string;days:Agenda[];notes:Note[];tasks:Task[];weekTasks:Task[];padChoices:(Note & {revision:number})[];taskChoices:Task[][];nextDay?:string}
type Props=Screen & {owner:string;recurring:boolean;error:string;replace:(s:Data)=>void;load:(body?:object)=>Promise<any>}
type Drafts=Record<string,Edit>
type Mutation=(op:string,data:object)=>Promise<boolean>
const plus=(day:string,n:number)=>new Date(Date.parse(day)+n*86400000).toISOString().slice(0,10)
const short=(day:string)=>new Date(day).toLocaleDateString('en-AU',{timeZone:'UTC',day:'numeric',month:'short'})
const range=(start:string)=>short(start)+' – '+short(plus(start,6))+' '+plus(start,6).slice(0,4)
const monday=(day:string)=>plus(day,-((new Date(day).getUTCDay()+6)%7))
const identify=(v:Edit)=>v.kind+':'+v.target
const lookup=(p:Plan,kind:Kind,target:string)=>p.notes.find(n=>!n.detached&&n.kind===kind&&(n.occurrence||n.day)===target)
const label=(e:Lesson)=>[e.label,e.place,e.start+'–'+e.end,e.periodName].filter(Boolean).join(' · ')
const context=(p:Plan,id:string)=>p.days.flatMap(d=>d.entries).find(e=>e.id===id)
const message=(e:unknown)=>e instanceof TypeError
  ? 'Could not confirm the request. Check your connection and retry.'
  :e instanceof Error?e.message:'Could not save changes.'
function formatted(body:string){
  return body.split(/(\*\*[^*\n]+\*\*|_[^_\n]+_)/g).map((v,i)=>i%2===0?v:v.startsWith('_')?<em key={i}>{v.slice(1,-1)}</em>:<strong key={i}>{v.slice(2,-2)}</strong>)
}
type Writer={get:(kind:Kind,key:string)=>Edit;change:(v:Edit)=>void}
function Text({value:v,change,title,rows=4}:{value:Edit;change:Writer['change'];title:string;rows?:number}){
  const ref=useRef<HTMLTextAreaElement>(null)
  function format(mark:string){
    const el=ref.current!,a=el.selectionStart,b=el.selectionEnd
    const text=v.body.slice(a,b)||'text'
    const end=mark==='• '?'':mark
    const body=v.body.slice(0,a)+mark+text+end+v.body.slice(b)
    if(body.length>12000)return
    change({...v,body})
    requestAnimationFrame(()=>{el.focus();el.setSelectionRange(a+mark.length,a+mark.length+text.length)})
  }
  return <div className="writing">
    <textarea ref={ref} autoComplete="off" spellCheck={false} maxLength={12000} aria-label={title} placeholder={title} rows={rows} value={v.body} onChange={e=>change({...v,body:e.target.value})}/>
    <div className="format" onMouseDown={e=>e.preventDefault()}>
      <button type="button" aria-label="Bold" onClick={()=>format('**')}><b>B</b></button>
      <button type="button" aria-label="Italic" onClick={()=>format('_')}><i>I</i></button>
      <button type="button" aria-label="Bullet" onClick={()=>format('• ')}>• List</button>
    </div>
    <div className="paper">{formatted(v.body)}</div>
    {/\*\*|_.+_/.test(v.body)&&<details className="previewtext"><summary>Formatted preview</summary><div>{formatted(v.body)}</div></details>}
  </div>
}

function Tasks({plan:p,send,busy,editing,setEditing,draft,update}:{plan:Plan;send:Mutation;busy:boolean;editing:string;setEditing:(v:string)=>void;draft:string;update:(v:string)=>void}){
  const rows=p.weekTasks.filter(t=>!t.deleted),past=p.start<p.current
  const [options,select]=useState('')
  async function action(action:string,task='',body=''){
    if(await send('task',{action,task,body})){select('');if(action==='add'||action==='edit'){update('');setEditing('')}}
  }
  return <>
    {past&&<small>Historical list · read only</small>}
    {!rows.length&&<p>No tasks for this week.</p>}
    {rows.map((t,i)=><div key={t.task} className="taskline">
      <div className="row"><label><input type="checkbox" checked={!!t.completed} disabled={past||busy||!!editing} onChange={()=>action(t.completed?'reopen':'complete',t.task)}/><span>{t.body}</span></label>
        {!past&&<button aria-label={'Options for '+t.body} aria-expanded={options===t.task} onClick={()=>select(options===t.task?'':t.task)}><Ellipsis/></button>}</div>
      {t.completed?<small>Completed {t.completed}</small>:t.monday!==p.start&&<small>Carried forward</small>}
      {options===t.task&&!past&&<div className="actions">
        <button disabled={busy||!!draft} onClick={()=>{setEditing(t.task);update(t.body);select('')}}>Edit</button>
        <button aria-label="Move task up" disabled={busy||i===0||!!editing} onClick={()=>action('up',t.task)}><ArrowUp/></button>
        <button aria-label="Move task down" disabled={busy||i===rows.length-1||!!editing} onClick={()=>action('down',t.task)}><ArrowDown/></button>
        <button disabled={busy||!!editing} onClick={()=>confirm('Remove this task from the list? Its history will be kept.')&&action('delete',t.task)}>Delete</button>
      </div>}
    </div>)}
    {!past&&<form className="addtask" onSubmit={e=>{e.preventDefault();void action(editing?'edit':'add',editing,draft)}}>
      <input autoComplete="off" maxLength={300} aria-label={editing?'Edit task':'New task'} placeholder={editing?'Edit task':'Add a task…'} required disabled={busy} value={draft} onChange={e=>update(e.target.value)}/>
      <button aria-label={editing?'Save task':'Add task'} disabled={busy||!draft.trim()}>{editing?<Check/>:<Plus/>}</button>
      {editing&&<button type="button" onClick={()=>{update('');setEditing('')}}>Cancel</button>}
    </form>}
    {p.weekTasks.some(t=>t.deleted)&&<details><summary>Removed tasks</summary>{p.weekTasks.filter(t=>t.deleted).map(t=><p key={t.task}>{t.body} {t.completed&&'· Completed '+t.completed}</p>)}</details>}
  </>
}

type TransferProps={source:Note;close:()=>void;read:(day:string)=>Promise<Plan>;send:Mutation}
function Transfer({source,close,read,send}:TransferProps){
  const pad=source.kind==='pad'
  const [day,date]=useState(plus(source.day,pad?7:1)),[plan,set]=useState<Plan>()
  const [target,pick]=useState(''),[error,fail]=useState(''),[busy,wait]=useState(false)
  useEffect(()=>{
    let valid=true
    set(undefined);pick('');fail('')
    if(day)read(day).then(p=>{if(valid)set(p)}).catch(e=>{if(valid)fail(message(e))})
    return ()=>{valid=false}
  },[day])
  const events=plan?.days.find(d=>d.info.day===day)?.entries.filter(e=>e.id&&!e.cancelled&&!e.retired&&(source.detached||e.id!==source.occurrence))??[]
  const dest=pad?plan?.start:target
  const existing=plan&&dest?lookup(plan,source.kind,dest):undefined
  async function commit(action:string){
    const verb=action==='move'?'Move':'Copy'
    if(!dest||!confirm(verb+' text to '+(pad?range(dest):day+' · '+label(events.find(e=>e.id===dest)!))+'?'+(existing?.body?' Overwrite the existing destination text?':'')+(action==='move'?' The current source text will be cleared.':'')))return
    wait(true)
    if(await send('transfer',{source:source.id,target:dest,action,confirmed:true,overwrite:!!existing?.body}))close()
    else {wait(false);fail('Transfer failed. Close to check the save status.')}
  }
  return <Modal title={pad?'Copy scratchpad forward':'Copy or move notes'} close={()=>{if(!busy)close()}}>
    <p>From {pad?range(source.day):source.day+' · '+label(source.context)}</p><div className="excerpt">{source.body}</div>
    <label>Destination date<input type="date" min={pad?plus(source.day,7):'1900-01-01'} max="2199-12-31" value={day} onChange={e=>date(e.target.value)}/></label>
    {plan&&(pad?<p>To {range(plan.start)}</p>:events.length?<label>Destination lesson<select value={target} onChange={e=>pick(e.target.value)}><option value="">Choose a lesson</option>{events.map(e=><option key={e.id} value={e.id}>{label(e)}</option>)}</select></label>:<p>No eligible lesson on this date.</p>)}
    {existing?.body&&<><p>Existing destination text</p><div className="excerpt">{existing.body}</div></>}
    {error&&<p role="alert">{error}</p>}
    <div className="actions"><button disabled={busy} onClick={close}>Keep original</button><button disabled={busy||!dest} onClick={()=>commit('copy')}>Copy</button>{!pad&&<button disabled={busy||!dest} onClick={()=>commit('move')}>Move</button>}</div>
  </Modal>
}
function Finder({call,close,pick}:{call:Screen['call'];close:()=>void;pick:(day:string)=>void}){
  const [query,edit]=useState(''),[rows,set]=useState<Note[]>([]),[more,next]=useState(false),[ran,done]=useState(false)
  async function find(offset=0){
    const result=await call('find',{query,offset})
    if(result){set(offset?[...rows,...result.matches]:result.matches);next(result.more);done(true)}
  }
  return <Modal title="Find lesson notes" close={close}>
    <form onSubmit={e=>{e.preventDefault();void find()}}><input type="search" autoComplete="off" aria-label="Search notes" placeholder="Text, class, room or date" maxLength={120} value={query} onChange={e=>{edit(e.target.value);done(false);set([]);next(false)}}/><button>Search</button></form>
    {ran&&!rows.length&&<p>No matching notes.</p>}
    {rows.map(n=><button className="matchnote" key={n.id} onClick={()=>pick(n.day)}><strong>{n.day} · {n.context.label}</strong><span>{n.detached?'Preserved · ':n.context.cancelled?'Cancelled · ':''}{n.body.slice(0,140)}</span></button>)}
    {more&&<button onClick={()=>find(rows.length)}>More results</button>}
  </Modal>
}

export function Workspace(props:Props){
  const {s,recurring,owner,load,replace,jump}=props
  const key='weekly-'+owner+(recurring?'-table':'-planner')
  const [visible,toggle]=useState(()=>localStorage.getItem(key)?localStorage.getItem(key)==='1':!recurring)
  const [fold,collapse]=useState(()=>['tasks','pad'].map(k=>localStorage.getItem(key+k)==='1'))
  const [day,select]=useState(s.today),[weekly,week]=useState(false),[p,set]=useState<Plan>()
  const [drafts,draft]=useState<Drafts>({}),[editing,editTask]=useState(''),[task,textTask]=useState('')
  const [busy,wait]=useState(false),[failure,fail]=useState(''),[warning,warn]=useState('')
  const [transfer,sendTo]=useState<Note>(),[item,open]=useState<Lesson>(),[search,find]=useState(false)
  const [conflict,compare]=useState<{fresh:Data;plan:Plan}>()
  const [now,tick]=useState(new Date())
  const lock=useRef(false),version=useRef(-1)
  const dirty=Object.keys(drafts).length>0
  const pending=dirty||!!task||!!editing||busy
  const time=now.toLocaleTimeString('en-GB',{timeZone:s.calendar.timezone,hour:'2-digit',minute:'2-digit'})
  const local=now.toLocaleDateString("sv-SE",{timeZone:s.calendar.timezone})
  const read=async(d:string,v=s.revision):Promise<Plan>=>(await load({op:'plan',data:{day:d},revision:v})).plan
  const blocked=()=>{warn('Finish or save your pending edits before leaving.');return false}
  useEffect(()=>{
    const before=(e:BeforeUnloadEvent)=>{if(pending){e.preventDefault();e.returnValue=true}}
    window.addEventListener('beforeunload',before)
    window.addEventListener('planning-blocked',blocked)
    return ()=>{window.removeEventListener('beforeunload',before);window.removeEventListener('planning-blocked',blocked)}
  },[pending])
  useEffect(()=>{const t=setInterval(()=>tick(new Date()),30000);return ()=>clearInterval(t)},[])
  useEffect(()=>{if(!pending)warn('')},[pending])
  useEffect(()=>{
    if(recurring&&!visible||pending)return
    if(p&&version.current===s.revision&&p.days.some(x=>x.info.day===day)&&p.today===local)return
    let active=true
    read(day).then(result=>{if(active){set(result);version.current=s.revision;fail('')}}).catch(e=>{if(active)fail(message(e))})
    return ()=>{active=false}
  },[day,s.revision,visible,local,pending])
  async function send(op:string,data:object){
    if(lock.current)return false
    lock.current=true;wait(true);fail('')
    try{
      const result=await load({op,data:{day,...data},revision:s.revision})
      version.current=result.revision
      replace({...s,revision:result.revision})
      set(result.plan)
      return true
    }catch(e){fail(message(e));return false}
    finally{lock.current=false;wait(false)}
  }
  async function flush(){
    const edit=Object.values(drafts)[0]
    if(edit&&await send('write',{edits:[edit]})){
      draft(old=>{
        if(old[identify(edit)]!==edit)return old
        const copy={...old}
        delete copy[identify(edit)]
        return copy
      })
    }
  }
  useEffect(()=>{
    if(!dirty||busy||failure||conflict)return
    const timer=setTimeout(()=>void flush(),550)
    return ()=>clearTimeout(timer)
  },[drafts,busy,failure,conflict,s.revision])
  async function refresh(){
    try{
      const fresh=await load(),plan=await read(day,fresh.revision)
      if(dirty||task||editing||document.querySelector('.weekview[data-dirty]'))compare({fresh,plan})
      else {replace(fresh);set(plan);version.current=fresh.revision;fail('')}
    }catch(e){fail(message(e))}
  }
  function travel(d:string){
    if(pending)return blocked()
    if(!d||d<'1900-01-01'||d>'2199-12-31')return
    if(!p?.days.some(a=>a.info.day===d))set(undefined)
    select(d);fail('')
  }
  const writer:Writer={
    get(kind,target){
      const n=p&&lookup(p,kind,target)
      return drafts[kind+':'+target]??{kind,target,body:n?.body??'',done:!!n?.done}
    },
    change(v){draft(old=>({...old,[identify(v)]:v}))}
  }
  const pick=(v:boolean)=>{toggle(v);localStorage.setItem(key,v?'1':'0')}
  function panel(i:number,title:string,children:ReactNode){
    return <section className="panel"><button className="fold" aria-expanded={!fold[i]} onClick={()=>{
      localStorage.setItem(key+['tasks','pad'][i],fold[i]?'0':'1')
      collapse(fold.map((v,j)=>i===j?!v:v))
    }}>{title}{fold[i]?<ChevronRight/>:<ChevronDown/>}</button>
      <div hidden={fold[i]}>{children}</div></section>
  }
  const side=useRef<HTMLFieldSetElement>(null)
  const controls=useRef<HTMLButtonElement>(null)
  function reach(el:HTMLElement|null){
    el?.focus({preventScroll:true})
    el?.scrollIntoView({block:'start'})
  }
  const switcher=<>
    <button ref={controls} className="switcher" aria-expanded={visible} onClick={()=>pick(!visible)}><PanelsTopLeft/>{visible?'Hide weekly panel':'Show weekly panel'}</button>
    {visible&&<button className="paneljump" aria-controls="weekly-panel" onClick={()=>reach(side.current)}>Go to weekly panel</button>}
  </>
  const status=<div className="savebar">
    <small role="status">{busy?'Saving…':pending?'Unsaved changes':p&&!failure?'Saved':''}</small>
    {dirty&&!busy&&!failure&&<button onClick={flush}>Save now</button>}
    {warning&&<small>{warning}</small>}
    {failure&&<><p role="alert">{failure}</p>
      {dirty&&<button disabled={busy} onClick={flush}>Retry save</button>}
      <button onClick={refresh}>{dirty||task?'Review latest':'Refresh'}</button></>}
  </div>
  const panelBody=version.current===s.revision&&p&&<div className="panels">
    <div className="paneldate"><small>Calendar week</small><strong>{range(p.start)}</strong>
      {recurring&&<label>Week containing<input type="date" value={day} onChange={e=>travel(e.target.value)}/></label>}</div>
    {p.taskChoices.map(group=><section key={group[0].task}>
      <h3>Review conflicting task versions</h3>
      {group.map(t=><div key={t.revision}>
        <p>{t.body} · {t.deleted?'Removed':t.completed?'Completed '+t.completed:'Open'} · Revision {t.revision}</p>
        <button disabled={pending} onClick={()=>confirm('Keep this task state for both views? Previous versions remain in history.')&&
          send('resolveWeek',{task:t.task,choice:String(t.revision),confirmed:true})}>Use task revision {t.revision}</button>
      </div>)}
    </section>)}
    {!p.taskChoices.length&&panel(0,'Tasks',<Tasks plan={p} send={send} busy={busy||dirty} editing={editing} setEditing={editTask} draft={task} update={textTask}/>)}
    {p.padChoices.length>1?<section>
      <h3>Review conflicting scratchpads</h3>
      <p>Compare both texts. Copy anything you want to merge before choosing the shared version. Prior versions remain in history.</p>
      {p.padChoices.map(n=><div key={n.id}>
        <textarea aria-label={'Scratchpad revision '+n.revision} readOnly rows={6} value={n.body}/>
        <button disabled={pending} onClick={()=>confirm('Use this scratchpad for both year views?')&&
          send('resolveWeek',{choice:n.id,confirmed:true})}>Use scratchpad revision {n.revision}</button>
      </div>)}
    </section>:panel(1,'Scratchpad',<>
      <Text title="Weekly scratchpad" rows={7} value={writer.get('pad',p.start)} change={writer.change}/>
      <button disabled={pending||!lookup(p,'pad',p.start)?.body} onClick={()=>sendTo(lookup(p,'pad',p.start))}><Copy/>Copy forward</button>
    </>)}
  </div>
  function card(e:Lesson){
    const id=e.id!,v=writer.get('lesson',id),n=lookup(p!,'lesson',id)
    const live=!e.cancelled&&local===e.day&&e.start<=time&&e.end>time
    return <article key={id} className={'session'+(live?' live':'')} style={colour(e.colour)}>
      <button className="event" onClick={()=>pending?blocked():open(e)}>
        <small>{live?'Now · ':''}{e.start}–{e.end} · {e.periodName}{e.cancelled?' · Cancelled':e.override?' · Changed':''}</small>
        <strong>{e.label}{e.place?' · '+e.place:''}</strong><ChevronRight/>
      </button>
      <Text title={'Notes for '+e.label} rows={weekly?4:5} value={v} change={writer.change}/>
      <div className="row">
        <label className="inline"><input type="checkbox" checked={v.done} onChange={()=>writer.change({...v,done:!v.done})}/>Complete</label>
        {n?.body&&<button disabled={pending} onClick={()=>sendTo(n)}><Copy/>Copy or move</button>}
      </div>
    </article>
  }
  function dated(d:Agenda){
    const i=d.info,history=p!.notes.filter(n=>n.detached&&n.day===i.day&&(n.body||n.done))
    return <div key={i.day} className="daypage">
      {weekly&&<h2><button aria-current={i.day===local?'date':undefined} onClick={()=>{if(!pending){travel(i.day);week(false)}else blocked()}}>{pretty(i.day)}</button></h2>}
      <p className="metadata">{[i.term,i.week&&'Week '+i.week,i.cycle&&'Cycle '+i.cycle,i.schedule,i.reason!=='Teaching day'&&i.reason].filter(Boolean).join(' · ')}</p>
      {!i.teaching&&!weekly&&<div className="nextday">
        {d.nextDay&&d.nextDay>i.day?<button onClick={()=>travel(d.nextDay!)}>Next teaching day · {pretty(d.nextDay)}<ArrowRight/></button>:<p>No further teaching day scheduled.</p>}
      </div>}
      {i.teaching&&!d.entries.some(e=>e.id&&!e.retired)&&<p>No assignments yet. Add recurring lessons in Timetable.</p>}
      {d.entries.map((e,k)=>e.id&&!e.retired?card(e):<div key={k} className="gapline"><span>{e.start}–{e.end}</span><span>{e.label} {e.retired?'· Retired':e.kind==='Unassigned'?'· Unassigned':''}</span></div>)}
      {history.map(n=><section className="preserved" key={n.id}><strong>Preserved notes · {label(n.context)}</strong><p>Original assignment changed or retired. {n.done&&'Completed.'}</p>
        <div className="excerpt">{formatted(n.body)}</div>
        {n.body&&<button disabled={pending} onClick={()=>sendTo(n)}>Copy or move notes</button>}</section>)}
      <section className="general"><h3>Daily notes</h3><Text title={'Daily notes · '+short(i.day)} rows={weekly?2:4} value={writer.get('day',i.day)} change={writer.change}/></section>
    </div>
  }
  const current=version.current===s.revision&&p?.days.find(d=>d.info.day===day)
  const unsafe=conflict&&Object.values(drafts).some(v=>{
    if(v.kind!=='lesson')return false
    const old=context(p!,v.target),fresh=context(conflict.plan,v.target)
    const prior=lookup(p!,v.kind,v.target)
    if(prior&&lookup(conflict.plan,v.kind,v.target)?.id!==prior.id)return true
    return !old||!fresh||fresh.retired||fresh.course!==old.course||fresh.kind!==old.kind||(!old.course&&fresh.label!==old.label)
  })
  return <div className={'planning '+(recurring?'recurring':'planner')} data-planning-draft={pending?'':undefined}>
    {recurring?<div className="row sidecontrol">{switcher}{status}</div>:<>
      <div className="row planhead"><h1>{weekly?range(monday(day)):pretty(day)}</h1>
        <div className="actions"><button aria-label="Find lesson notes" onClick={()=>pending?blocked():find(true)}><Search/></button>
          <button aria-label="Print planner" onClick={()=>window.print()}><Printer/></button>{switcher}</div>
      </div>
      <div className="row dates">
        <div className="actions"><button aria-pressed={!weekly} onClick={()=>week(false)}>Day</button><button aria-pressed={weekly} onClick={()=>week(true)}>Week</button></div>
        <div className="actions"><button aria-label="Previous" onClick={()=>travel(plus(day,weekly?-7:-1))}><ChevronLeft/></button>
          <input aria-label="View date" type="date" min="1900-01-01" max="2199-12-31" value={day} onChange={e=>travel(e.target.value)}/>
          <button aria-label="Next" onClick={()=>travel(plus(day,weekly?7:1))}><ChevronRight/></button><button onClick={()=>travel(local)}>Today</button></div>
      </div>
      {status}
    </>}
    <div className={'workspace'+(visible?' expanded':'')}>
      <div className="workbody">
        {recurring?<Timetable {...props} save={async(op,v)=>pending?blocked():props.save(op,v)}/>:current&&p?
          <fieldset className={weekly?'weekpages':'singlepage'}>{weekly?p.days.map(dated):dated(current)}</fieldset>:!failure&&<p>Loading schedule…</p>}
      </div>
      {visible&&<fieldset id="weekly-panel" aria-label="Weekly panel" ref={side} tabIndex={-1} className="side">
        {panelBody}
        <button className="paneljump" onClick={()=>reach(controls.current)}>Back to toolbar</button>
      </fieldset>}
    </div>
    {search&&<Finder call={props.call} close={()=>find(false)} pick={d=>{find(false);week(false);travel(d)}}/>}
    {item&&<Appointment item={item} s={s} message={props.error} jump={jump} close={()=>open(undefined)}
      editable={!item.retired&&item.day+'T'+item.start>local+'T'+time}
      change={async values=>!!await props.save('dated',values)}/>}
    {transfer&&<Transfer source={transfer} read={read} send={send} close={()=>sendTo(undefined)}/>}
    {conflict&&<Modal title="Review latest changes" close={()=>compare(undefined)}>
      {Object.values(drafts).map(v=><div key={identify(v)}><h3>{v.kind} · Your draft</h3><div className="excerpt">{v.body}</div>
        <h3>Saved version</h3><div className="excerpt">{lookup(conflict.plan,v.kind,v.target)?.body||'Empty'}</div></div>)}
      {(task||editing)&&<><h3>Task draft</h3><div className="excerpt">{task}</div>{!editing&&!dirty&&!recurring&&<button onClick={()=>{replace(conflict.fresh);version.current=conflict.fresh.revision;set(conflict.plan);fail('');compare(undefined)}}>Keep new task with latest list</button>}</>}
      {unsafe&&<p role="alert">Assignment changed. Copy your text before loading the new schedule. Automatic reassignment is blocked.</p>}
      {recurring&&<p>Reloading resets any unfinished timetable edits.</p>}
      <div className="actions"><button onClick={()=>compare(undefined)}>Keep editing</button>
        {!unsafe&&dirty&&!recurring&&<button onClick={()=>{if(confirm('Replace the saved versions with your drafts?')){replace(conflict.fresh);version.current=conflict.fresh.revision;set(conflict.plan);fail('');compare(undefined)}}}>Use my drafts</button>}
        <button onClick={()=>{if(confirm('Discard pending changes and load the saved version?'))window.location.reload()}}>Reload saved</button></div>
    </Modal>}
  </div>
}
