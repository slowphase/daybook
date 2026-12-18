import {useMemo,useLayoutEffect,useEffect,useRef,useState,type PointerEvent} from 'react'
import {Armchair,Copy,Eye,Grid2X2,Lock,Unlock,Printer,Plus,RotateCcw,RotateCw,Shuffle,Users,Minus,Check,Move} from 'lucide-react'
import {Modal,type Journey} from './Timetable'
import type {Props,Data} from './Studio'
import {type Item,type Room,type Place,type Student,automaticNames,fitLabel,fresh,library,furniture,starter,starters,assign,randomise,seats} from './room'
import './seating.css'

const clamp=(n:number,max:number,min=0)=>Math.min(max,Math.max(min,Math.round(n)))
type Draft={items:Item[];places:Place[];layout:number;name:string}
type Pair={course:string;room:string}
export function Seating({s,call,save,route,reload}:Props & {route?:Journey;reload:()=>Promise<Data|null>}){
  const [course,choose]=useState(route?.course||s.classes.find(c=>c.status==='Active')?.id||s.classes[0]?.id||'')
  const first=(id:string)=>s.rooms.find(r=>s.links.some(l=>l.course===id&&l.room===r.id))?.id||''
  const [room,locate]=useState(route?.room||first(course))
  const years=s.calendar.years
  const local=route?.day||s.today
  const initial=years.find(y=>route?.academicYear?y.id===route.academicYear:y.start<=local&&y.end>=local)
    ??(route?.room&&route.day?undefined:years[0])
  const [year,changeYear]=useState(initial?.id||'')
  const y=years.find(y=>y.id===year)
  const [date,changeDate]=useState(local)
  const day=y&&date>=y.start&&date<=y.end?date:y?.terms[0]?.start||y?.start||date
  const [editing,block]=useState(false),[adding,add]=useState(false),[preferred,pick]=useState('')
  const [data,show]=useState<{key:string;value:Room}>()
  const [again,retry]=useState(0),[unavailable,flag]=useState(false)
  const key=[course,room,s.revision,again].join('/')
  useEffect(()=>{
    let active=true
    flag(false)
    if(room)call('seating',{course,room}).then(value=>{if(active&&value)show({key,value});else if(active)flag(true)})
    return ()=>{active=false}
  },[key])
  const linked=(id:string)=>s.links.some(l=>l.course===course&&l.room===id)
  const pastRoom=(id:string)=>s.pastRooms.some(l=>l.course===course&&l.room===id)
  const current=s.classes.find(c=>c.id===course)
  const title=current?.name+' · '+(s.rooms.find(r=>r.id===room)?.name||'')
  return <section className="seating">
    <div className="row seatTitle"><h1>Seating plans</h1>
      {course&&current?.status==='Active'&&<button disabled={editing} onClick={()=>add(true)}><Plus/>Add room</button>}</div>
    {!course?<p>Create a class first to start seating students.</p>:<>
      <fieldset className="seatScope" disabled={editing}>
        <label>Class<select value={course} onChange={e=>{choose(e.target.value);locate(first(e.target.value));pick('')}}>
          {s.classes.map(c=><option key={c.id} value={c.id}>{c.name}</option>)}</select></label>
        <label>Room<select aria-label="Room" value={room} onChange={e=>{locate(e.target.value);pick('')}}>
          {!room&&<option value="">Add a room</option>}
          {s.rooms.filter(r=>linked(r.id)||pastRoom(r.id)||r.id===room).map(r=><option key={r.id} value={r.id}>{r.name}{pastRoom(r.id)?' · history':''}</option>)}</select></label>
        <label>Academic year<select value={year} onChange={e=>{changeYear(e.target.value);pick('')}}>
          {!year&&<option value="">Choose year</option>}{years.map(a=><option key={a.id} value={a.id}>{a.name}</option>)}</select></label>
        <label>Roster date<input type="date" value={day} min={y?.start} max={y?.end} onChange={e=>changeDate(e.target.value)}/></label>
      </fieldset>
      {adding&&<Modal title="Add room" close={()=>add(false)}><form onSubmit={async e=>{
        e.preventDefault()
        const name=new FormData(e.currentTarget).get('name')
        const result=await save('linkRoom',{course,name})
        if(result){locate(result.changed);pick('');add(false)}
        else add(false)
      }}><label>Existing or new room<input name="name" required maxLength={80} list="rooms"/></label>
        <datalist id="rooms">{s.rooms.filter(r=>!linked(r.id)).map(r=><option value={r.name} key={r.id}/>)}</datalist>
        <p>Add this room to the class and timetable choices. Scheduled lessons stay unchanged.</p>
        <button className="primary">Link room</button></form></Modal>}
      {!room?<p>Add a room to start a layout.</p>:data?.key!==key?unavailable?<button disabled={editing} onClick={async()=>{
        // A different revision already invalidates the room key.
        const fresh=await reload()
        if(fresh&&fresh.revision===s.revision)retry(n=>n+1)
      }}>Reload room</button>:<p>Opening room…</p>:
        <Editor key={key+year+day} {...{s,call,save,room,course,year,day,block,title,preferred,pick}} data={data.value}
         enabled={linked(room)&&current?.status==='Active'}/>}
    </>}
  </section>
}

function Editor({s,save,room,course,year,day,block,title,preferred,pick,data,enabled}:Props&Pair&{
  year:string;day:string;block:(b:boolean)=>void;title:string;preferred:string;pick:(id:string)=>void;data:Room;enabled:boolean
}){
  const latest=data.layouts[0]
  const own=data.plans.filter(p=>p.course===course)
  const active=own.find(p=>p.selected)
  const [id,select]=useState(own.find(p=>p.id===preferred&&p.year===year)?.id||(active?.year===year?active.id:''))
  const plan=own.find(p=>p.id===id)
  const [history,inspect]=useState(0),[geometry,browse]=useState(0)
  const version=plan?.versions[Math.max(0,history)]
  const [present,teach]=useState(false)
  const [mode,modeSet]=useState<'view'|'room'|'arrange'>('view')
  const edit=mode==='room',arrange=mode==='arrange',view=mode==='view'
  const [draft,set]=useState<Draft>({items:[],places:[],layout:0,name:''})
  const [past,back]=useState<Draft[]>([]),[future,ahead]=useState<Draft[]>([])
  const [selected,focus]=useState(''),[person,point]=useState('')
  const [snap,toggle]=useState(false),[pan,hand]=useState(false)
  const [zoom,scale]=useState<number|null>(1),[format,style]=useState('Automatic')
  const [copy,clone]=useState(false),[warning,warn]=useState(''),[confirming,review]=useState<string[]>([])
  const [discard,ask]=useState(false),[successor,succeed]=useState('')
  const [libraryOpen,list]=useState(false)
  const [archive,retire]=useState(false),[kind,choose]=useState('Single desk')
  const live=s.spans.filter(e=>e.course===course&&e.start<=day&&(!e.end||e.end>day))
  const roster=useMemo(()=>s.students.flatMap(r=>{
    const e=live.find(e=>e.student===r.id)
    return e?[{id:e.id,first:r.first,surname:r.surname}]:[]
  }),[s.students,s.spans,course,day])
  const frozen=!!plan&&(!!plan.archived||history!==0||plan.year!==year||!enabled)
  const students=frozen&&version?version.roster:roster
  const automatic=useMemo(()=>automaticNames(students),[students])
  const full=(p:Student)=>p.first+' '+p.surname
  const lookup=(id:string)=>students.find(p=>p.id===id)
  const display=(p?:Student)=>!p?'':format==='Automatic'?(automatic.get(p.id)??full(p)):format==='First name'?p.first:format==='Surname first'?p.surname+', '+p.first:
    format==='Full name'?p.first+' '+p.surname:p.first+' '+Array.from(p.surname)[0]+'.'
  const layout=data.layouts.find(l=>l.version===(geometry||version?.layout))||latest
  const items=view?layout?.items||[]:draft.items
  const slots=seats(items)
  const places=view?geometry?[]:version?.places.filter(x=>lookup(x.member))||[]:draft.places
  const tray=students.filter(r=>!places.some(p=>p.member===r.id))
  const selectedItem=items.find(i=>i.id===selected)
  const position=places.find(p=>p.member===person)
  const sibling=own.filter(p=>!p.archived&&p.id!==id)
  const dirty=!view
  useEffect(()=>{
    if(!dirty)return
    const prevent=(e:BeforeUnloadEvent)=>{e.preventDefault();e.returnValue=true}
    window.addEventListener('beforeunload',prevent)
    return ()=>window.removeEventListener('beforeunload',prevent)
  },[dirty])
  function change(d:Partial<Draft>){
    back([...past.slice(-79),draft]);ahead([]);set({...draft,...d});warn('')
  }
  function switchMode(next:typeof mode,duplicate=false,newPlan=false){
    list(false);modeSet(next);block(next!=='view');focus('');point('');back([]);ahead([]);warn('');clone(duplicate||newPlan);hand(false)
    const base=next==='room'||newPlan?latest:layout
    set({items:base?.items||[],layout:base?.version||0,places:newPlan||next==='room'?[]:places,
      name:newPlan?'':(version?.name||'')+(duplicate?' copy':'')})
  }
  function selectPlan(key:string){
    list(false);select(key);inspect(0);browse(0);pick(key);succeed('');point('')
  }
  const pair={course,room}
  const affected=data.plans.filter(p=>!p.archived).map(p=>({plan:p,removed:p.versions[0].places.filter(x=>
    latest&&seats(latest.items).includes(x.seat)&&!slots.includes(x.seat))})).filter(a=>a.removed.length)
  const releases=copy?[]:version?.places.filter(x=>!lookup(x.member)||!slots.includes(x.seat)||
    (x.locked&&!places.some(p=>p.locked&&p.member===x.member&&p.seat===x.seat)))||[]
  async function commit(approved=false){
    const messages=edit?affected.map(({plan:p,removed})=>
      s.classes.find(c=>c.id===p.course)?.name+' · '+p.versions[0].name+' — '+removed.length+' occupied, '+removed.filter(x=>x.locked).length+' locked'):
      releases.map(x=>display(version?.roster.find(r=>r.id===x.member))+(x.locked?' · locked':'')+
        (!lookup(x.member)?' · no longer enrolled':!slots.includes(x.seat)?' · seat removed':' · unlock'))
    if(messages.length&&!approved){review(messages);return}
    review([])
    const result=edit?await save('layout',{...pair,items,reviewed:affected.map(a=>a.plan.id)}):
      await save('saveSeating',{...pair,id:copy?null:id,year,day,places,name:draft.name,layout:draft.layout,release:releases.map(x=>x.member)})
    if(result){pick(result.changed||id);block(false)}
    else warn('Save failed. Your draft is still here. Retry or discard to reload.')
  }
  function move(member:string,seat:string){
    const next=assign(places,member,seat)
    if(next===places){warn('Unlock this placement before moving it.');return}
    change({places:next});point('')
  }
  function fit(next:Item){
    const count=next.seats.length
    const cols=next.kind==='Group table'?Math.ceil(count/2):Math.min(count,Math.max(1,Math.floor(next.width/110)))
    next.width=Math.max(next.width,cols*78+16,68)
    next.height=Math.max(next.height,count?40+Math.ceil(count/cols)*66:68)
    if(next.height>840){warn('Widen the furniture to fit more seats.');return}
    const radians=next.angle*Math.PI/180
    const cos=Math.abs(Math.cos(radians)),sin=Math.abs(Math.sin(radians))
    const dx=Math.max(0,Math.ceil((cos*next.width+sin*next.height-next.width)/2-1e-6))
    const dy=Math.max(0,Math.ceil((sin*next.width+cos*next.height-next.height)/2-1e-6))
    if(next.width+2*dx>1200||next.height+2*dy>840){warn('Reduce the dimensions to fit this rotation.');return}
    next.x=clamp(next.x,1200-next.width-dx,dx);next.y=clamp(next.y,840-next.height-dy,dy)
    return next
  }
  function patch(item:Item,fields:Partial<Item>){
    const next=fit({...item,...fields})
    if(next)change({items:items.map(i=>i===item?next:i)})
  }
  function add(item:Item){
    if(!fit(item))return
    focus(item.id);change({items:[...items,item]})
  }
  const [{width,height},measure]=useState({width:1000,height:700})
  const frame=useRef<HTMLDivElement>(null)
  useEffect(()=>{
    const box=frame.current!
    function resize(){
      // The content height follows the zoom. Measure the canvas limit instead.
      const width=box.clientWidth
      if(!width)return
      const height=Math.floor(parseFloat(getComputedStyle(box).maxHeight))-box.clientTop*2
      if(!(height>0))return
      measure(old=>old.width===width&&old.height===height?old:{width,height})
    }
    const observer=new ResizeObserver(resize)
    observer.observe(box)
    window.addEventListener('resize',resize)
    resize()
    return ()=>{observer.disconnect();window.removeEventListener('resize',resize)}
  },[])
  const base=Math.max(view?0:0.75,Math.min(1.25,width/1200))
  const fitted=Math.min(width/1200,height/840)
  const ratio=zoom===null?fitted:base*zoom
  // Reset from the selected format for every measurement, including print.
  // Only the visible text changes. Accessible names and roster data stay whole.
  const measurements=JSON.stringify([mode,items,places,students,format,ratio])
  useLayoutEffect(()=>{
    const box=frame.current!
    const measureNames=()=>{
      const names=Array.from(box.querySelectorAll<HTMLElement>('[data-seat] .seatName'))
      for(const name of names){
        name.textContent=name.dataset.label!
        name.style.fontSize=''
      }
      const fits=(name:HTMLElement)=>{
        const seat=name.parentElement!
        return name.scrollHeight<=seat.clientHeight-7 && name.scrollWidth<=name.clientWidth+1
      }
      const compact=names.filter(name=>!fits(name))
      for(const name of compact)name.style.fontSize='17px'
      for(const name of compact.filter(name=>!fits(name))){
        const label=name.dataset.label!,ending=name.dataset.ending||''
        const shorten=(maxHeight:number)=>fitLabel(name.dataset.compact||label,ending,candidate=>{
          name.textContent=candidate
          return name.scrollHeight<=maxHeight&&fits(name)
        })
        // A narrow locked desk can split a given name over several lines.
        // Prefer a compact prefix and one line for the surname distinction.
        const brief=ending&&name.parentElement!.clientWidth<100
          ?shorten(Math.ceil(parseFloat(getComputedStyle(name).lineHeight)*2)+1):''
        name.textContent=brief&&brief.endsWith(ending)?brief:shorten(Infinity)
      }
    }
    measureNames()
    const observer=new ResizeObserver(measureNames)
    observer.observe(box)
    const print=window.matchMedia('print')
    print.addEventListener('change',measureNames)
    window.addEventListener('beforeprint',measureNames)
    window.addEventListener('afterprint',measureNames)
    return ()=>{
      observer.disconnect()
      print.removeEventListener('change',measureNames)
      window.removeEventListener('beforeprint',measureNames)
      window.removeEventListener('afterprint',measureNames)
    }
  },[measurements])
  function stepZoom(delta:number){
    scale(Math.max(Math.min(.5,fitted/base),Math.min(3,ratio/base+delta)))
  }
  function resetZoom(value:number|null){
    scale(value)
    frame.current?.scrollTo(0,0)
    if(value===null)requestAnimationFrame(()=>frame.current?.scrollIntoView({block:'nearest'}))
  }
  const drag=useRef<{x:number;y:number;left:number;top:number;item?:Item;member?:string;moved:boolean;pointer:number}|null>(null)
  const [hover,over]=useState(''),[preview,place]=useState<Item>()
  const ignore=useRef(false)
  function start(e:PointerEvent<HTMLElement>,item?:Item,member?:string){
    if(e.button!==0||!e.isPrimary)return
    ignore.current=false
    if(pan&&member&&!frame.current?.contains(e.currentTarget))return
    if(!pan&&!item&&!member)return
    e.stopPropagation()
    e.currentTarget.setPointerCapture(e.pointerId)
    drag.current={x:e.clientX,y:e.clientY,left:frame.current!.scrollLeft,top:frame.current!.scrollTop,
      item,member,moved:false,pointer:e.pointerId}
  }
  function endpoint(i:Item,dx:number,dy:number){
    const step=snap?20:1
    const at=(v:number,max:number)=>clamp(Math.round(v/step)*step,max)
    return {...i,x:at(i.x+dx/ratio,1200-i.width),y:at(i.y+dy/ratio,840-i.height)}
  }
  function motion(e:PointerEvent){
    const d=drag.current
    if(!d||e.pointerId!==d.pointer)return
    const dx=e.clientX-d.x,dy=e.clientY-d.y
    if(Math.hypot(dx,dy)<6&&!d.moved)return
    d.moved=true
    if(pan){frame.current!.scrollTo(d.left-dx,d.top-dy);return}
    if(d.item){
      place(endpoint(d.item,dx,dy))
    }else over(document.elementFromPoint(e.clientX,e.clientY)?.closest<HTMLElement>('[data-seat]')?.dataset.seat||'')
  }
  function finish(e:PointerEvent){
    const d=drag.current
    if(!d||e.pointerId!==d.pointer)return
    drag.current=null;over('');place(undefined)
    // The final pointermove may be coalesced or its preview still pending.
    const dx=e.clientX-d.x,dy=e.clientY-d.y
    if(d.item&&Math.hypot(dx,dy)>=6)d.moved=true
    ignore.current=d.moved
    if(pan)ignore.current=true
    if(!d.moved||pan||e.type==='pointercancel')return
    if(d.item){focus(d.item.id);patch(d.item,endpoint(d.item,dx,dy))}
    if(d.member){
      const target=document.elementFromPoint(e.clientX,e.clientY)?.closest<HTMLElement>('[data-seat]')
      if(target)move(d.member,target.dataset.seat!)
    }
  }
  const planName=version?.name||'Room layout'
  const elsewhere=active&&active.year!==year
  return <div className={present?"roomEditor presenting":"roomEditor"} data-course={course} data-room={room} data-dirty={dirty?'':undefined}
    onPointerMove={motion} onPointerUp={finish} onPointerCancel={finish}
    onClickCapture={e=>{if(ignore.current&&e.detail){e.stopPropagation();ignore.current=false}}}
    onPointerDownCapture={()=>{ignore.current=false}}>
    <h2 className="printPlan">{title} · {planName} · {frozen?version?.day:day}</h2>
    {view&&plan&&<div className="teachToggle">{present&&<h2>{title} · {planName}</h2>}<button aria-pressed={present} onClick={()=>teach(!present)}><Eye/>{present?'Exit teaching view':'Teaching view'}</button></div>}
    <div className="seatBar">
      {view?<>{!plan&&<span className="teaching"><Eye size={18}/>View only</span>}
        <select aria-label="Saved plan" value={id} onChange={e=>selectPlan(e.target.value)}>
          <option value="">Room layout</option>
          {own.map(p=><option key={p.id} value={p.id}>{p.versions[0].name}{p.selected?' · Active':''}{p.archived?' · Archived':''} · {p.versions[0].day.slice(0,4)}</option>)}
        </select>
        {own.length>1&&<button aria-expanded={libraryOpen} onClick={()=>list(!libraryOpen)}>All plans ({own.length})</button>}
        {enabled&&!!year&&latest&&<button onClick={()=>switchMode('arrange',false,true)}><Plus/>New plan</button>}
        {enabled&&plan&&!frozen&&<button className="primary" onClick={()=>switchMode('arrange')}><Users/>Arrange students</button>}
        {enabled&&<button onClick={()=>switchMode('room')}><Grid2X2/>Edit room</button>}
        <button aria-label="Print plan" onClick={()=>window.print()}><Printer/></button></>:
        <><h2>{edit?'Edit room':'Arrange students'}</h2><small>Unsaved</small>
          <button aria-label="Undo" disabled={!past.length} onClick={()=>{ahead([draft,...future]);set(past.at(-1)!);back(past.slice(0,-1));point('')}}><RotateCcw/></button>
          <button aria-label="Redo" disabled={!future.length} onClick={()=>{back([...past,draft]);set(future[0]);ahead(future.slice(1));point('')}}><RotateCw/></button>
          <button onClick={()=>ask(true)}>Discard</button>
          <button className="primary" disabled={arrange&&!draft.name.trim()} onClick={()=>commit()}><Check/>{edit?'Save layout':'Save plan'}</button></>}
    </div>
    {view&&libraryOpen&&!present&&<div className="planLibrary" aria-label="Plans for this room" role="group">
      {own.map(p=><button key={p.id} aria-pressed={p.id===id} onClick={()=>selectPlan(p.id)}>
        <strong>{p.versions[0].name}</strong><small>{p.archived?'Archived':p.selected?'Active':'Saved'} · {p.versions[0].day} · Layout v{p.versions[0].layout}</small>
      </button>)}
    </div>}
    {view&&<div className="seatBar">
      {plan&&<select aria-label="Plan history" value={history} onChange={e=>inspect(+e.target.value)}>
        {!plan.archived&&<option value="-1">As saved · {plan.versions[0].day}</option>}
        {plan.versions.map((v,i)=><option key={v.version} value={i}>{i?'Saved':'Latest'} · {v.day} · v{v.version}</option>)}</select>}
      {!plan&&latest&&<select aria-label="Layout history" value={geometry||latest.version} onChange={e=>browse(+e.target.value)}>
        {data.layouts.map((l,i)=><option key={l.version} value={l.version}>{i?'Layout':'Latest layout'} · v{l.version}</option>)}</select>}
      {plan&&!frozen&&<>
        {!plan.selected&&<button onClick={async()=>{if(await save('activatePlan',{...pair,id}))pick(id)}}>Make active</button>}
        <button onClick={()=>switchMode('arrange',true)}><Copy/>Duplicate plan</button>
        <button onClick={()=>retire(true)}>Archive</button></>}
      {plan&&<small>{frozen?'Historical · ':''}Layout v{layout?.version}{version?.layout!==latest?.version?' · newer layout available':''}</small>}
    </div>}
    {!enabled&&<p>Historical room or class · view only</p>}
    {view&&!plan&&enabled&&<p>{!latest?'Choose Edit room to create a layout.':!year?'Select an academic year for a new plan.':elsewhere?'The active plan belongs to another year. Choose or create a plan for this year.':!active?'No active plan here. Create one for '+title+'.':'Room preview without student assignments.'}</p>}
    {view&&plan&&!!plan.selected&&!frozen&&version?.layout!==latest?.version&&<p>Arrange students to preview the new layout. This plan stays on its saved version until you choose to update it.</p>}
    {view&&version&&!frozen&&places.length!==version.places.length&&<p>Withdrawn placements remain in saved history. Review before saving.</p>}
    {edit&&<div className="seatBar">
      <select aria-label="Starter layout" value="" onChange={e=>{change({items:starter(e.target.value)});focus('')}}>
        <option value="" disabled>Starter layout</option>{starters.map(n=><option key={n}>{n}</option>)}</select>
      <select aria-label="Furniture" value={kind} onChange={e=>choose(e.target.value)}>{Object.keys(library).map(n=><option key={n}>{n}</option>)}</select>
      <button onClick={()=>add(furniture(kind,120+items.length%6*85,160+items.length%7*65))}><Plus/>Add furniture</button>
      <button aria-pressed={snap} onClick={()=>toggle(!snap)}>Snap to grid</button>
    </div>}
    {arrange&&<div className="seatBar">
      <input placeholder="Plan name" aria-label="Plan name" maxLength={80} value={draft.name} onChange={e=>change({name:e.target.value})}/>
      <button onClick={()=>{change({places:randomise(places,students,slots)});point('')}}><Shuffle/>Randomise</button>
      {position&&<><button onClick={()=>change({places:places.map(p=>p===position?{...p,locked:!p.locked}:p)})}>
        {position.locked?<><Unlock/>Unlock</>:<><Lock/>Lock</>} {display(lookup(person))}</button>
        {!position.locked&&<button onClick={()=>move(person,'')}>Unassign</button>}</>}
      {person&&<button onClick={()=>point('')}>Deselect</button>}
      {draft.layout!==latest?.version&&latest&&<button onClick={()=>change({layout:latest.version,items:latest.items,
        places:places.filter(p=>seats(latest.items).includes(p.seat))})}>Preview latest layout</button>}
    </div>}
    {warning&&<p role="alert">{warning}</p>}
    {edit&&selectedItem&&<FurnitureTools key={selectedItem.id} item={selectedItem} patch={fields=>patch(selectedItem,fields)}
      duplicate={()=>add({...selectedItem,id:fresh(),x:Math.min(selectedItem.x+30,1200-selectedItem.width),
        y:Math.min(selectedItem.y+30,840-selectedItem.height),seats:selectedItem.seats.map(fresh)})}
      remove={()=>{change({items:items.filter(i=>i!==selectedItem)});focus('')}}/>}
    <div className="seatBar tools">
      <small><Armchair size={17}/>{edit?items.length+' pieces':places.length+' assigned'} · {slots.length} seats</small>
      {!edit&&<select aria-label="Student names" value={format} onChange={e=>style(e.target.value)}>
        {['Automatic','First name','First + initial','Full name','Surname first'].map(n=><option key={n}>{n}</option>)}</select>}
      <button aria-pressed={pan} onClick={()=>hand(!pan)}><Move/>Pan</button>
      <button aria-pressed={zoom===null} onClick={()=>resetZoom(null)}>Fit room</button>
      <button aria-label="Zoom out" onClick={()=>stepZoom(-.2)}><Minus/></button>
      <button aria-label="Reset zoom" onClick={()=>resetZoom(1)}>{Math.round(ratio*100)}%</button>
      <button aria-label="Zoom in" onClick={()=>stepZoom(.2)}><Plus/></button>
    </div>
    {arrange&&!!releases.length&&<p>{releases.length} placements need review before saving. Saved history stays intact.</p>}
    {arrange&&<div className="tray"><strong>Unassigned · {tray.length}</strong>
      {tray.map(r=><button key={r.id} data-tray="" aria-description={full(r)} title={full(r)} aria-pressed={person===r.id}
        onPointerDown={e=>start(e,undefined,r.id)} onClick={()=>point(person===r.id?'':r.id)}>{display(r)}</button>)}
      {!tray.length&&<small>All students placed</small>}</div>}
    <div className={'floorScroll'+(pan?' panning':'')} ref={frame} onPointerDown={e=>start(e)} tabIndex={0} aria-label="Classroom canvas" role="region">
      <div className="floorSize" style={{width:1200*ratio,height:840*ratio}}>
        <div className={'floor'+(edit&&snap?' snapped':'')} style={{transform:'scale('+ratio+')'}}>
          {!items.length&&<p>{edit?'Pick a starter layout or add furniture.':'No furniture in this room yet.'}</p>}
          {items.map((original,index)=>{
            const i=preview?.id===original.id?preview:original
            const count=i.seats.length
            const columns=i.kind==='Group table'?Math.ceil(count/2):Math.min(Math.max(1,Math.floor(i.width/110)),count)
            return <div className={'piece '+(!count?'fixture ':'')+(edit&&selected===i.id?'picked':'')} key={i.id}
              style={{left:i.x,top:i.y,width:i.width,height:i.height,transform:'rotate('+i.angle+'deg)'}}>
              {edit?<button className="object" aria-pressed={selected===i.id} onPointerDown={e=>start(e,i)}
                onKeyDown={e=>{
                  const step=snap?20:5
                  const dx=e.key==='ArrowLeft'?-step:e.key==='ArrowRight'?step:0
                  const dy=e.key==='ArrowUp'?-step:e.key==='ArrowDown'?step:0
                  if(dx||dy){e.preventDefault();focus(i.id);patch(i,{x:i.x+dx,y:i.y+dy})}
                }} onClick={()=>focus(i.id)}>{i.label}{!!count&&<small>{count} {count===1?'seat':'seats'}</small>}</button>:
                <>{library[i.kind]===0&&<span>{i.label}</span>}
                {!!count&&<div className="seatSet" style={{gridTemplateColumns:'repeat('+columns+',minmax(0,1fr))'}}>
                {i.seats.map((seat,k)=>{
                  const occupant=places.find(p=>p.seat===seat),student=lookup(occupant?.member||'')
                  const label=display(student)
                  const description=i.label+' '+(index+1)+', seat '+(k+1)+' · '+(label||'Empty')+(occupant?.locked?' · locked':'')
                  const compact=student&&format==='Full name'&&automatic.get(student.id)!==student.first
                    ?automatic.get(student.id):undefined
                  const ending=student&&(compact||format==='Automatic'||format==='First + initial')
                    ?(compact||label).slice(student.first.length):''
                  const content=<>{occupant?.locked&&<Lock size={15}/>}
                    {label&&<span className="seatName" data-label={label} data-compact={compact} data-ending={ending}>{label}</span>}</>
                  return arrange?<button key={seat} data-seat={seat} data-vacant={!label||undefined} className={hover===seat?'drop':''}
                    aria-label={description} aria-description={student&&full(student)} title={student&&full(student)}
                    aria-pressed={!!person&&person===occupant?.member} onPointerDown={e=>start(e,undefined,occupant?.member)}
                    onClick={()=>person&&person!==occupant?.member?move(person,seat):point(person?'':occupant?.member||'')}>{content}</button>:
                    <div key={seat} data-seat={seat} role="img" aria-label={description} aria-description={student&&full(student)} title={student&&full(student)}>{content}</div>
                })}</div>}</>}
            </div>
          })}
        </div>
      </div>
    </div>
    <p className="seatHint">{pan?'Drag to pan. Turn Pan off to resume placement.':edit?'Select furniture to edit dimensions or drag to reposition. Existing plans stay on their saved layout.':
      arrange?'Select a student, then a seat to place or swap. Select a seated student to lock their placement.':
      plan?tray.length?'Unassigned · '+tray.map(display).join(', '):'All students placed.':''}</p>
    {discard&&<Modal title="Discard changes?" close={()=>ask(false)}><button onClick={()=>{ask(false);switchMode('view')}}>Discard draft</button></Modal>}
    {archive&&plan&&<Modal title="Archive plan" close={()=>retire(false)}>
      <p>Keep {planName} in history.</p>
      {!!plan.selected&&!!sibling.length&&<label>Next active plan<select value={successor} onChange={e=>succeed(e.target.value)}>
        <option value="">Choose successor</option>{sibling.map(p=><option key={p.id} value={p.id}>{p.versions[0].name} · {p.versions[0].day}</option>)}</select></label>}
      <button disabled={!!plan.selected&&!!sibling.length&&!successor} onClick={async()=>{
        if(await save('archivePlan',{...pair,id,successor:successor||null}))pick('')
        else retire(false)
      }}>Confirm archive</button></Modal>}
    {!!confirming.length&&<Modal title="Review assignments" close={()=>review([])}>
      <p>{edit?'Keep these plans on their prior layout. Review and adopt the new version separately in each plan.':
        'Removed seats return students to the tray unless reassigned. Listed locks or withdrawn placements will be released. Previous versions remain accessible.'}</p>
      {confirming.map((text,i)=><p key={i}>{text}</p>)}
      <button className="primary" onClick={()=>commit(true)}>{edit?'Keep pinned and save':'Resolve and save'}</button></Modal>}
  </div>
}
function FurnitureTools({item,patch,remove,duplicate}:{item:Item;patch:(fields:Partial<Item>)=>void;remove:()=>void;duplicate:()=>void}){
  return <div className="seatBar properties">
    <label>Label<input maxLength={80} value={item.label} onChange={e=>patch({label:e.target.value})}/></label>
    {(['x','y','width','height','angle'] as const).map(k=><label key={k}>{k}
      <input type="number" key={item[k]} defaultValue={item[k]} onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur()}}
        onBlur={e=>{const value=+e.target.value;e.currentTarget.value=String(item[k]);if(value!==item[k])patch({[k]:clamp(value,k==='angle'?360:k==='width'||k==='x'?1200:840,k==='angle'?-360:k==='width'||k==='height'?68:0)})}}/></label>)}
    {!!library[item.kind]&&<label>Seats<input type="number" min="0" max="16" key={item.seats.length} defaultValue={item.seats.length} onKeyDown={e=>{if(e.key==='Enter')e.currentTarget.blur()}}
      onBlur={e=>{const n=clamp(+e.target.value,16);e.currentTarget.value=String(item.seats.length);if(n!==item.seats.length)patch({seats:Array.from({length:n},(_,i)=>item.seats[i]||fresh())})}}/></label>}
    <button onClick={duplicate}><Copy/>Duplicate</button><button onClick={remove}>Remove</button>
  </div>
}
