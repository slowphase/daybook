import {useState,useEffect,useRef,type ReactNode,type CSSProperties} from 'react'
import {Pencil,Printer,Undo2,Plus,MapPin,X,ArrowRight,CalendarDays,ChevronRight,Clock3} from 'lucide-react'
import type {Day,Data,Period,Props,Year} from './Studio'
import './timetable.css'
import {toneFor} from './palette'

type Entry={kind:string;label:string;course:string;room:string}
type Position={weekday:number;cycle:number;period:string}
type Slot=Entry & Position
export type Journey=Entry & {place:string;day?:string;academicYear?:string}
export type Event=Journey & {id?:string;start:string;end:string;override?:boolean;retired?:boolean;cancelled?:boolean;colour?:string;periodName?:string}
export type Agenda={info:Day;nextDay?:string;entries:Event[]}
export type Schedule={templates:Record<string,Slot[]>;agenda:Agenda;nextDay?:string;info:Day}
export type Screen=Props & {jump:(page:number,r?:Journey)=>void}
export type Proposal={removed:string[];changes:[string,string,string][]}
const names=['Monday','Tuesday','Wednesday','Thursday','Friday','Saturday','Sunday']
const alpha=(n:number)=>String.fromCharCode(n+64)
const date=(d:string)=>new Date(d+'T12:00Z')
export const pretty=(d:string)=>date(d).toLocaleDateString('en-AU',{weekday:'long',day:'numeric',month:'long',year:'numeric',timeZone:'UTC'})
const week=(d:string)=>Math.floor((date(d).getTime()/86400000+3)/7)
const match=(a:Position,b:Position)=>a.period===b.period&&a.cycle===b.cycle&&a.weekday===b.weekday
export const colour=(c?:string)=>({'--subject':c||'var(--accent)','--tone':c&&toneFor(c)} as CSSProperties)
const blank:Entry={kind:'Class',label:'',course:'',room:''}
function bells(y:Year,d:number,n:number){
  return y.alternatives.find(a=>a.days.includes(d)&&a.cycle===n)??y.alternatives.find(a=>a.days.includes(d)&&!a.cycle)??y
}
export function Modal({title,close,children}:{title:string;close:()=>void;children:ReactNode}){
  const ref=useRef<HTMLDialogElement>(null)
  useEffect(()=>{const el=ref.current!;el.showModal();return ()=>el.close()},[])
  return <dialog className="sheet" ref={ref} aria-label={title} onCancel={e=>{e.preventDefault();close()}}>
    <div className="row"><h2>{title}</h2><button aria-label="Close" onClick={close}><X/></button></div>{children}
  </dialog>
}
export function Review({info,answer}:{info:Proposal;answer:(yes:boolean)=>void}){
  const [max,more]=useState(60)
  return <Modal title="Review schedule" close={()=>answer(false)}>
    <p>{info.changes.length} dated changes · Past entries stay intact. Retired entries remain in history. Continuing accepts all changes below.</p>
    <div className="diff">
      {!!info.removed.length&&<><h3>Conflicts · assignments to remove or reset</h3>{info.removed.map((x,i)=><p key={i}>{x}</p>)}</>}
      {info.changes.slice(0,max).map(([day,from,to],i)=><div key={i}><strong>{day}</strong><small>{from} → {to}</small></div>)}
      {max<info.changes.length&&<button onClick={()=>more(max+100)}>Show more</button>}
    </div>
    <div className="actions"><button onClick={()=>answer(false)}>Go back</button>
      <button className="primary" onClick={()=>answer(true)}>{info.removed.length||info.changes.some(c=>c[2].endsWith(' retired'))?'Accept retirements and save':'Confirm and save'}</button></div>
  </Modal>
}
function Fields({s,value:v,set}:{s:Data;value:Entry;set:(e:Entry)=>void}){
  const rooms=s.rooms.filter(r=>s.links.some(l=>l.course===v.course&&l.room===r.id))
  return <>
    <label>Entry type<select value={v.kind} onChange={e=>set({...blank,kind:e.target.value})}>{['Class','Non-contact','Duty','Meeting','Other'].map(k=><option key={k}>{k}</option>)}</select></label>
    {v.kind==='Class'?<>
      <label>Teaching class<select required value={v.course} onChange={e=>set({...blank,course:e.target.value})}><option value="">Choose class</option>
        {s.classes.filter(c=>c.status==='Active').map(c=><option value={c.id} key={c.id}>{c.name} · {c.subject}</option>)}</select></label>
      <label>Lesson room<select required value={v.room} onChange={e=>set({...v,room:e.target.value})}><option value="">Choose room</option>
        {rooms.map(r=><option value={r.id} key={r.id}>{r.name}</option>)}</select></label>
      {(!s.classes.length||v.course&&!rooms.length)&&<p>Add a class with rooms in Classes first.</p>}
    </>:<label>Activity name<input value={v.label} maxLength={80} required onChange={e=>set({...v,label:e.target.value})}/></label>}
  </>
}
function links(e:Journey,jump:Screen['jump']){
  return e.course&&<div className="actions"><button onClick={()=>jump(3,e)}>Open class</button><button onClick={()=>jump(4,e)}>Markbook</button><button onClick={()=>jump(5,e)}>Seating · {e.place}</button></div>
}
function entry(e:Entry):Entry{
  return {kind:e.kind,course:e.course,room:e.room,label:e.course?'':e.label}
}
export function Appointment({s,item:e,close,jump,change,editable,message}:{message:string;s:Data;item:Event;close:()=>void;jump:Screen['jump'];change:(data:object)=>Promise<boolean>;editable:boolean}){
  const [v,set]=useState(entry(e)),[error,fail]=useState(''),[changed,dirty]=useState(false)
  async function run(action:string,values={}){
    if(await change({id:e.id,action,...values}))close()
    else fail('Change not saved. Check the schedule warning and retry.')
  }
  return <Modal title={e.label} close={close}><p>{e.day} · {e.start}–{e.end} {e.place}</p>{links(e,jump)}
    {editable&&<form onChange={()=>dirty(true)} data-dirty={changed?"":undefined} onSubmit={ev=>{
      ev.preventDefault()
      const f=new FormData(ev.currentTarget)
      void run('Change',{entry:v,start:f.get('start'),end:f.get('end')})
    }}>
      <h3>Change this date only</h3><Fields s={s} value={v} set={set}/>
      <div className="fields">{(['start','end'] as const).map(k=><label key={k}>{k==='start'?'Starts':'Ends'}<input type="time" required name={k} defaultValue={e[k]}/></label>)}</div>
      {error&&<p role="alert">{message||error}</p>}
      <div className="actions"><button className="primary">Save this date</button>
        {!e.cancelled&&<button type="button" onClick={()=>confirm('Cancel only this occurrence?')&&void run('Cancel')}>Cancel occurrence</button>}
        {e.override&&<button type="button" onClick={()=>confirm('Restore this date from its timetable?')&&void run('Reset')}>Restore original</button>}</div>
    </form>}
  </Modal>
}
type Cell=Position & {bell:Period}
function current(y:Year,s:Data){
  if(s.info.cycle&&y.start<=s.today&&s.today<=y.end)return s.info.cycle.charCodeAt(0)-64
  const day=s.today<y.start?y.terms[0].start:s.today>y.end?y.end:s.today
  return ((week(day)-week(y.anchor))%y.length+y.length)%y.length+1
}
export function Timetable({s,save,jump}:Screen){
  const years=s.calendar.years
  const initial=years.find(y=>s.today<=y.end)??years.at(-1)
  const [y,year]=useState(initial),[cycle,select]=useState(initial?current(initial,s):1)
  const [editing,edit]=useState(false),[draft,set]=useState<Slot[]>([]),[undo,remember]=useState<Slot[][]>([])
  const [cell,focus]=useState<Cell>(),[value,update]=useState(blank)
  const [transfer,prepare]=useState<{source:Slot;action:string}>(),[warning,warn]=useState('')
  if(!y)return <section className="empty"><CalendarDays/><h1>Set up your timetable</h1><p>Choose terms, teaching days and bell times first.</p><button onClick={()=>jump(9)}>Set up calendar</button></section>
  const saved=s.templates[y.id!]??[]
  const slots=editing?draft:saved
  const dirty=editing&&JSON.stringify(saved)!==JSON.stringify(draft)
  const weekdays=[...new Set([...y.days,...y.exceptions.filter(e=>e.kind==='Teaching').map(e=>(date(e.day).getUTCDay()+6)%7)])].sort()
  const at=(pos:Position)=>slots.find(x=>match(x,pos))
  const active=cell&&at(cell)
  const details=(x:Slot)=>{
    const c=s.classes.find(c=>c.id===x.course)
    return {...x,label:c?.name??x.label,colour:c?.colour,place:s.rooms.find(r=>r.id===x.room)?.name??''}
  }
  function change(next:Slot[]){
    remember([...undo.slice(-39),draft]);set(next);focus(undefined);prepare(undefined);warn('')
  }
  function choose(target:Cell){
    const dest=at(target)
    if(!transfer){focus(target);update(dest?entry(dest):blank);return}
    const {source,action}=transfer
    if(match(source,target))return warn('Choose a different destination.')
    if((action==='Swap')!==!!dest)return warn(dest?'Period occupied. Choose a free period or swap.':'Select another occupied period to swap.')
    const next=slots.filter(x=>!match(target,x)&&(action==='Copy'||!match(x,source)))
    const {weekday,period,cycle}=target
    next.push({...entry(source),weekday,period,cycle})
    if(dest)next.push({...source,...entry(dest)})
    change(next)
  }
  function reset(){edit(false);focus(undefined);prepare(undefined);remember([]);warn('')}
  return <div className="weekview" data-dirty={dirty||editing&&cell?'':undefined}>
    <div className="row title"><div><small>{y.name} · {y.length===1?'Weekly timetable':y.length+'-week rotation'}</small>
      <h1>{editing?'Edit timetable':y.length===1?'My timetable':'Week '+alpha(cycle)}</h1></div>
      <div className="actions">{editing?<>
        <button onClick={()=>{if(!dirty||confirm('Discard pending changes?'))reset()}}>Discard</button>
        <button disabled={!undo.length} onClick={()=>{set(undo.at(-1)!);remember(undo.slice(0,-1));prepare(undefined);warn('')}}><Undo2/>Undo</button>
        <button className="primary" disabled={!dirty} onClick={async()=>{if(await save('timetable',{year:y.id,slots}))reset()}}>Preview changes</button>
      </>:<><button onClick={()=>window.print()}><Printer/>Print</button>
        <button className="primary" onClick={()=>{set(saved);edit(true)}}><Pencil/>Edit timetable</button></>}</div>
    </div>
    <div className="toolbar">
      {years.length>1&&<select aria-label="Academic year" disabled={editing} value={y.id} onChange={e=>{const next=years.find(z=>z.id===e.target.value)!;year(next);select(current(next,s))}}>{years.map(z=><option value={z.id} key={z.id}>{z.name}</option>)}</select>}
      {y.length>1&&<label className="inline">Cycle week<select value={cycle} onChange={e=>select(+e.target.value)}>{Array.from({length:y.length},(_,i)=><option key={i} value={i+1}>Week {alpha(i+1)}</option>)}</select></label>}
      <button onClick={()=>{const next=editing?y:initial!;year(next);select(current(next,s))}}><Clock3/>Current week</button>
      <small role="status">{dirty?'Unsaved changes':editing?'Select a period to edit':saved.length?'Saved timetable':'No assignments yet · Edit timetable to start'}</small>
    </div>
    {transfer&&<div className="row transfer"><strong>{transfer.action} {details(transfer.source).label} <ArrowRight/> select a destination in any week</strong><button onClick={()=>{prepare(undefined);warn('')}}>Cancel</button></div>}
    {warning&&<p role="alert">{warning}</p>}
    <div className="weekgrid" role="region" aria-label={'Week '+alpha(cycle)} tabIndex={0} style={{gridTemplateColumns:'repeat('+weekdays.length+',minmax(150px,1fr))'}}>
      {weekdays.map(d=>{
        const schedule=bells(y,d,cycle)
        return <div key={d} className="column">
          <div className="daytitle" aria-current={s.info.teaching&&y.start<=s.today&&s.today<=y.end&&cycle===current(y,s)&&
              (new Date(s.today).getUTCDay()+6)%7===d?'date':undefined}><strong>{names[d]}</strong><small>{schedule===y?'Standard':schedule.name}</small></div>
          {schedule.periods.map(bell=>{
            const pos={weekday:d,cycle,period:bell.id!,bell},slot=at(pos),info=slot&&details(slot)
            const time=bell.start+'–'+bell.end
            if(bell.kind==='Break')return <div key={bell.id} className="recess">{bell.name} <small>{time}</small></div>
            const Tag=editing||info?.course?'button':'div'
            return <Tag key={bell.id} className={'lesson '+(info?'filled':'vacant')} style={colour(info?.colour)}
              aria-label={[names[d],bell.name,time,info?.label??'Unassigned',info?.place].join(' ').trim()}
              onClick={()=>{if(editing||info?.course)choose(pos)}}>
              <small>{bell.name} · {time}</small>
              <strong>{info?.label??(editing?'Add entry':'Unassigned')}</strong>
              {info?.place?<small><MapPin size={15}/>{info.place}</small>:info?<small>{info.kind}</small>:editing&&<Plus/>}
            </Tag>
          })}
        </div>
      })}
    </div>
    <p className="hint">Recurring week · Open Today to change a single date.</p>
    {cell&&<Modal title={names[cell.weekday]+' · '+cell.bell.name} close={()=>focus(undefined)}>
      <p>Week {alpha(cycle)} · {cell.bell.start}–{cell.bell.end}</p>
      {editing?<form onSubmit={e=>{
        e.preventDefault()
        const {period,weekday,cycle}=cell
        change([...slots.filter(x=>!match(x,cell)),{period,weekday,cycle,...value}])
      }}>
        <Fields s={s} value={value} set={update}/>
        <button className="primary">Apply entry</button>
        {active&&<div className="actions">{['Move','Copy','Swap'].map(action=><button type="button" key={action} onClick={()=>{prepare({source:active,action});focus(undefined)}}>{action}</button>)}
          <button type="button" onClick={()=>change(slots.filter(x=>x!==active))}>Clear</button></div>}
      </form>:active&&<><h3>{details(active).label} · {details(active).place}</h3>{links({...details(active),academicYear:y.id},jump)}</>}
    </Modal>}
  </div>
}
