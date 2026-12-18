import {useState,useRef,useEffect,type KeyboardEvent,type ClipboardEvent} from 'react'
import {Plus,ArrowLeft,ArrowRight,Eye,EyeOff,Archive,Undo2,Download,ArrowUpDown,BookOpen,Settings2,Calculator,History} from 'lucide-react'
import type {Data} from './Studio'
import {Modal,type Journey} from './Timetable'
import './marks.css'

type Term={id:string;name:string;year:string;yearName:string;start:string;end:string}
type Field={id:string;name:string;kind:string;maximum:string;hidden:boolean}
type Band={grade:string;floor:string}
type Group={id:string;term:string;name:string;fields:Field[];source:string;weight:string;scale:Band[];archived:boolean}
type Row={id:string;first:string;surname:string;identifier:string;terms:string[];cells:Record<string,string>}
type Cell={row:string;field:string;value:string}
type Policy={method:string;missing:string;rounding:string;places:number;scale:Band[]}
type Report={id:string;name:string;selected:string[];terms:string[];weights:Record<string,string>;policy:Policy;overrides:Record<string,string>}
type Result={percent:string;grade:string;earned?:string;possible?:string;reason:string;parts:{id:string;earned:string;possible:string;weight:string}[]}
type Grid={groups:Group[];rows:Row[];terms:Term[]}
type Book=Grid&{reports:Report[];templates:{id:string;name:string;policy:Policy}[];history:{id:string;name:string;saved:number;revision:number}[]}
type View=Grid&{name:string;report:Report;results:Record<string,Result>;course:{name:string}}
type Send=(op:string,data:object)=>Promise<string|undefined>
type Dialog={close:()=>void;send:Send;error:string;busy:boolean}
const field=(name='Score',kind='Marks'):Field=>({name,kind,maximum:'100',hidden:false,id:''})
const numeric=(f:Field)=>['Marks','Percent'].includes(f.kind)
const auto=(f:Field)=>f.kind.startsWith('Auto')
const statuses:Record<string,string>=Object.assign(Object.create(null),{':A':'Absent',':E':'Exempt',':N':'N/A'})
const display=(v:string)=>statuses[v]??(v.startsWith('::')?v.slice(1):v)
const scaleText=(s:Band[])=>s.map(x=>x.grade+'='+x.floor).join(', ')
const parseScale=(s:string)=>s.trim()?s.split(',').map(part=>{
  const i=part.lastIndexOf('=')
  return {grade:part.slice(0,i).trim(),floor:i<0?'':part.slice(i+1).trim()}
}):[]
function Scale({value,change}:{value:string;change:(v:string)=>void}){
  return <label>Grade thresholds · highest first<input value={value} placeholder="Optional · A=85, B=70, C=55, D=40, E=0" onChange={e=>change(e.target.value)}/><small>Inclusive lower limits. Finish at 0. Choose your own scale.</small></label>
}
function Assessment({item,term,send,close,error,busy}:Dialog&{item?:Group;term:string}){
  const [name,setName]=useState(item?.name??''),[fields,set]=useState(item?.fields??[field()])
  const [source,pick]=useState(item?fields.findIndex(f=>f.id===item.source):0)
  const [weight,weigh]=useState(item?.weight??'1'),[scale,edit]=useState(scaleText(item?.scale??[]))
  const patch=(i:number,v:Partial<Field>)=>set(fields.map((f,j)=>i===j?{...f,...v}:f))
  function move(i:number,k:number){
    const copy=[...fields];copy.splice(k,0,...copy.splice(i,1));set(copy)
    pick(copy.indexOf(fields[source]))
  }
  return <Modal title={item?'Edit assessment':'Add assessment'} close={close}>
    <form className="gradeform" onSubmit={async e=>{
      e.preventDefault()
      if(await send('assessment',{id:item?.id??'',term,name,fields,source,weight,scale:parseScale(scale)}))close()
    }}>
      <label>Assessment name<input required maxLength={80} value={name} onChange={e=>setName(e.target.value)}/></label>
      {fields.map((f,i)=><section key={f.id||i} className="fieldedit">
        <div className="pair">
          <label>Field name<input required value={f.name} onChange={e=>patch(i,{name:e.target.value})}/></label>
          <label>Type<select value={f.kind} disabled={!!f.id} onChange={e=>{
            const kind=e.target.value;patch(i,{kind})
            if(!['Marks','Percent'].includes(kind)&&i===source)pick(-1)
            if(['Marks','Percent'].includes(kind)&&source<0)pick(i)
          }}>{['Marks','Percent','Grade','Criterion','Text','Auto %','Auto grade'].map(x=><option key={x}>{x}</option>)}</select></label>
        </div>
        {f.kind==='Marks'&&<label>Maximum<input required inputMode="decimal" value={f.maximum} onChange={e=>patch(i,{maximum:e.target.value})}/></label>}
        <div className="actions">
          <button type="button" aria-label={'Move '+f.name+' left'} disabled={!i} onClick={()=>move(i,i-1)}><ArrowLeft/></button>
          <button type="button" aria-label={'Move '+f.name+' right'} disabled={i===fields.length-1} onClick={()=>move(i,i+1)}><ArrowRight/></button>
          <button type="button" onClick={()=>patch(i,{hidden:!f.hidden})}>{f.hidden?<Eye/>:<EyeOff/>}{f.hidden?'Show':'Hide'}</button>
          {!f.id&&fields.length>1&&<button type="button" onClick={()=>{const copy=fields.filter(x=>x!==f);pick(copy.indexOf(fields[source]));set(copy)}}>Remove</button>}
        </div>
      </section>)}
      <button type="button" onClick={()=>set([...fields,field('Field '+(fields.length+1),'Text')])}><Plus/>Add field</button>
      <div className="pair">
        <label>Result field<select value={source} onChange={e=>pick(+e.target.value)}><option value={-1}>No calculation</option>{fields.map((f,i)=>numeric(f)&&<option key={i} value={i}>{f.name}</option>)}</select></label>
        <label>Assessment weight<input required inputMode="decimal" value={weight} onChange={e=>weigh(e.target.value)}/></label>
      </div>
      <small>One result per assessment. Hidden fields retain their marks. Existing types stay fixed.</small>
      {fields.some(f=>f.kind==='Auto grade')&&<Scale value={scale} change={edit}/>}
      {error&&<p role="alert">{error}</p>}
      <button className="primary" disabled={busy}>Save assessment</button>
    </form>
  </Modal>
}

function Calculation({book,item,term,close,send,busy,error}:Dialog&{book:Book;item?:Report;term:string}){
  const [name,set]=useState(item?.name??''),[terms,choose]=useState(item?.terms??[term])
  const [selected,pick]=useState(item?.selected??[]),[weights,weigh]=useState<Record<string,string>>(item?.weights??{})
  const [policy,use]=useState<Policy>(item?.policy??{method:'',missing:'',places:0,rounding:'Half up',scale:[]})
  const [scale,edit]=useState(scaleText(policy.scale)),[template,store]=useState('')
  const toggle=(a:string[],v:string)=>a.includes(v)?a.filter(x=>x!==v):[...a,v]
  const available=book.groups.filter(g=>g.source&&!g.archived&&terms.includes(g.term))
  return <Modal title={item?'Edit calculation':'New report'} close={close}>
    <form className="gradeform" onSubmit={async e=>{
      e.preventDefault()
      const ids=book.terms.map(t=>t.id).filter(i=>terms.includes(i))
      if(await send('report',{id:item?.id??'',name,terms:ids,weights:Object.fromEntries(ids.map(i=>[i,weights[i]??'1'])),
          selected:available.filter(g=>selected.includes(g.id)).map(g=>g.id),policy:{...policy,scale:parseScale(scale)},template}))close()
    }}>
      <label>Report name<input required value={name} onChange={e=>set(e.target.value)} placeholder="Semester 1"/></label>
      {book.templates.length>0&&<label>Use calculation template<select defaultValue="" onChange={e=>{
        const t=book.templates.find(t=>t.id===e.target.value);if(t){use({...t.policy,places:t.policy.places>2?-1:t.policy.places});edit(scaleText(t.policy.scale))}
      }}><option value="">Choose a template</option>{book.templates.map(t=><option value={t.id} key={t.id}>{t.name}</option>)}</select></label>}
      <label>Calculation method<select required value={policy.method} onChange={e=>use({...policy,method:e.target.value})}>
        <option value="">Choose a method</option><option value="Points">Total earned / possible</option><option value="Weighted">Assessment weights</option>
        <option>Equal terms</option><option>Custom terms</option></select></label>
      <small>Reports are teacher tools. Term methods use earned / possible within each term. Only selected result fields count. Weights are relative.</small>
      <div className="actions"><strong>Terms and assessments</strong><button type="button" onClick={()=>choose(book.terms.map(t=>t.id))}>Full year</button>
        <button type="button" onClick={()=>pick(available.map(g=>g.id))}>Select all assessments</button></div>
      {book.terms.map(t=><section key={t.id} className="fieldedit">
        <label className="inline"><input type="checkbox" checked={terms.includes(t.id)} onChange={()=>choose(toggle(terms,t.id))}/>{t.name}</label>
        {terms.includes(t.id)&&policy.method==='Custom terms'&&<label>Weight for {t.name}<input value={weights[t.id]??'1'} onChange={e=>weigh({...weights,[t.id]:e.target.value})}/></label>}
        {available.filter(g=>g.term===t.id).map(g=><label key={g.id} className="inline"><input type="checkbox" checked={selected.includes(g.id)} onChange={()=>pick(toggle(selected,g.id))}/>
          {g.name} · {g.fields.find(f=>f.id===g.source)?.name} · weight {g.weight}</label>)}
      </section>)}
      <label>Blank or absent<select required value={policy.missing} onChange={e=>use({...policy,missing:e.target.value})}><option value="">Choose treatment</option>
        <option value="Exclude">Exclude from denominator</option><option value="Incomplete">Withhold result</option></select></label>
      <small>Exempt and N/A are excluded. Zero counts. No contributions means no result.</small>
      <div className="pair"><label>Rounding<select value={policy.rounding} onChange={e=>use({...policy,rounding:e.target.value})}><option>Half up</option><option>Half even</option></select></label>
        <label>Final reporting decimals<select required value={policy.places<0?'':policy.places} onChange={e=>use({...policy,places:+e.target.value})}><option value="" disabled>Choose precision</option>{[0,1,2].map(n=><option key={n}>{n}</option>)}
          {item&&item.policy.places>2&&<option value={item.policy.places}>{item.policy.places} (existing)</option>}</select></label></div>
      <small>Round once before applying grade thresholds. Existing snapshots retain their original precision.</small>
      <Scale value={scale} change={edit}/>
      <label>Save method, rounding and scale as template<input value={template} placeholder="Optional name" onChange={e=>store(e.target.value)}/></label>
      {error&&<p role="alert">{error}</p>}
      <button disabled={busy} className="primary">Save report</button>
    </form>
  </Modal>
}

type Props={owner:string;s:Data;load:(body?:object)=>Promise<any>;route?:Journey}
type Pending=Record<string,Cell>
const cellKey=(v:Cell)=>v.row+':'+v.field
const who=(r:Row)=>r.surname+', '+r.first
const errorText=(e:unknown)=>e instanceof Error?e.message:'Request failed.'
// Decimal inputs have at most six fractional digits. Never round an already
// rounded Auto % or turn the presentation string into an edit.
function units(text:string){
  const [whole,fraction='']=text.replace(/^-/,'').split('.')
  return BigInt(whole+fraction.padEnd(6,'0'))*(text.startsWith('-')?-1n:1n)
}
function shown(raw:string,places:number,maximum?:string){
  if(!/^-?[0-9]{1,7}(?:[.][0-9]{1,6})?$/.test(raw))return raw
  const numerator=units(raw)*(maximum?100n:1n)*10n**BigInt(places)
  const denominator=maximum?units(maximum):1000000n
  const magnitude=numerator<0n?-numerator:numerator
  const n=(magnitude+denominator/2n)/denominator
  const digits=n.toString().padStart(places+1,'0')
  const sign=numerator<0n&&n?'-':''
  const approximate=!maximum&&magnitude%denominator?'≈':''
  return approximate+sign+(places?digits.slice(0,-places)+'.'+digits.slice(-places):digits)
}

// Move only the grid. Safari does not always reveal programmatically focused
// fields, and native scrollIntoView can place them behind either sticky edge.
function reveal(input:HTMLInputElement){
  if(document.activeElement!==input)return
  const grid=input.closest<HTMLElement>('.gradegrid')!
  const frame=grid.getBoundingClientRect()
  const cell=input.closest('td')!.getBoundingClientRect()
  const left=grid.querySelector('tbody th')!.getBoundingClientRect().right
  const top=grid.querySelector('thead')!.getBoundingClientRect().bottom
  const right=frame.left+grid.clientLeft+grid.clientWidth
  const bottom=frame.top+grid.clientTop+grid.clientHeight
  const shift=(a:number,b:number,min:number,max:number)=>
    a<min?Math.floor(a-min):b>max?Math.ceil(b-max):0
  grid.scrollLeft+=shift(cell.left,cell.right,left,right)
  grid.scrollTop+=shift(cell.top,cell.bottom,top,bottom)
}

export function Markbooks({owner,s,load,route}:Props){
  const pref='mark-display-'+owner
  const initial=()=>localStorage.getItem(pref)?.match(/^[012][012]$/)?.[0]??'02'
  const [precision,format]=useState(initial)
  const [editingCell,activate]=useState('')
  function changePlaces(index:number,value:string){
    const next=index?precision[0]+value:value+precision[1]
    format(next)
    localStorage.setItem(pref,next)
  }
  const [catalog,setTerms]=useState<Term[]>([]),[course,select]=useState(route?.course||s.classes[0]?.id||'')
  const [term,choose]=useState(''),[book,set]=useState<Book>(),[version,rev]=useState(s.revision)
  const [report,show]=useState(''),[snapshot,snap]=useState(''),[view,render]=useState<View>()
  const [failure,fail]=useState(''),[busy,wait]=useState(false),[ready,start]=useState(false)
  const [draft,write]=useState<Pending>({}),[undo,remember]=useState<number>(),[paste,preview]=useState<Cell[]>()
  const [edit,open]=useState(''),[sort,order]=useState(''),[desc,reverse]=useState(false)
  const [colour,tint]=useState(false),[archive,manage]=useState(false),[focus,point]=useState<Cell>()
  const [latest,review]=useState<{book:Book;revision:number}>()
  const [manual,override]=useState<Row>(),[grade,setGrade]=useState('')
  const lock=useRef(false)
  const period=catalog.find(t=>t.id===term),year=period?.year
  const dirty=Object.keys(draft).length>0
  const pending=busy||dirty||!!paste
  const scope={course,year}
  const query=(op:string,data:object,v=version)=>load({op,data:{...scope,...data},revision:v})
  useEffect(()=>{
    let active=true
    load({op:'bookTerms',data:{},revision:s.revision}).then(({terms}:{terms:Term[]})=>{
      if(!active)return
      const date=route?.day||s.today
      const pool=route?.academicYear?terms.filter(t=>t.year===route.academicYear):terms
      const first=pool.find(t=>t.start<=date&&date<=t.end)??pool.find(t=>date<t.start)??pool.at(-1)
      setTerms(terms);choose(first?.id||'');start(true)
    }).catch(e=>{if(active)fail(errorText(e))})
    return ()=>{active=false}
  },[])
  useEffect(()=>{
    if(!course||!year)return
    let active=true
    set(undefined);fail('');remember(undefined)
    query('book',{}).then(r=>{if(active)set(r.book)}).catch(e=>{if(active)fail(errorText(e))})
    return ()=>{active=false}
  },[course,year])
  useEffect(()=>{
    render(undefined)
    if(!book||(!report&&!snapshot))return
    let active=true
    query('gradeView',{report:snapshot?'':report,snapshot}).then(r=>{if(active)render(r.view)}).catch(e=>{if(active)fail(errorText(e))})
    return ()=>{active=false}
  },[book,report,snapshot])
  useEffect(()=>{
    function protect(e:BeforeUnloadEvent){if(pending||edit||manual){e.preventDefault();e.returnValue=true}}
    function blocked(){if(!dirty)fail('Finish this action before leaving.')}
    window.addEventListener('beforeunload',protect);window.addEventListener('planning-blocked',blocked)
    return ()=>{window.removeEventListener('beforeunload',protect);window.removeEventListener('planning-blocked',blocked)}
  },[pending,edit,manual])
  const send:Send=async(op,data)=>{
    if(lock.current)return
    lock.current=true;wait(true);fail('')
    try{
      const r=await query(op,data)
      set(r.book);rev(r.revision);remember(op==='marks'?r.revision:undefined)
      if(op==='assessment'||op==='arrange')point(undefined)
      if(op==='report'){show(r.changed);snap('')}
      if(op==='submit')snap(r.changed)
      return r.changed||'saved'
    }catch(e){fail(errorText(e))}
    finally{lock.current=false;wait(false)}
  }
  async function flush(){
    const sent=Object.values(draft)
    if(sent.length&&await send('marks',{cells:sent})){
      write(current=>{
        const left={...current}
        for(const v of sent)if(left[cellKey(v)]===v)delete left[cellKey(v)]
        return left
      })
    }
  }
  useEffect(()=>{
    if(!dirty||busy||failure||latest||paste)return
    const timer=setTimeout(()=>void flush(),650)
    return ()=>clearTimeout(timer)
  },[draft,busy,failure,version,latest,paste])
  async function refresh(){
    try{
      const state=await load()
      const r=await query('book',{},state.revision)
      if(dirty||paste)review(r)
      else {rev(r.revision);set(r.book);remember(undefined);fail('')}
    }catch(e){fail(errorText(e))}
  }
  function reset(){
    point(undefined);show('');snap('');render(undefined);order('');reverse(false);manage(false);fail('')
  }
  const grid=view||book,reading=!!report||!!snapshot
  const groups=grid?.groups.filter(g=>reading||(!g.archived&&g.term===term))??[]
  const cols=groups.flatMap(g=>g.fields.filter(f=>reading||!f.hidden).map(f=>({g,f})))
  const rows=(grid?.rows??[]).filter(r=>reading||r.terms.includes(term)).sort((a,b)=>{
    const key=(r:Row)=>sort?r.cells[sort]??'':who(r)
    const x=key(a),y=key(b)
    const result=sort&&x&&y&&isFinite(+x)&&isFinite(+y)?+x- +y:x.localeCompare(y,'en',{sensitivity:'base'})
    return desc?-result:result
  })
  function sortBy(id:string){reverse(id===sort?!desc:false);order(id)}
  const value=(row:string,field:string,saved:string)=>draft[row+':'+field]?.value??saved
  function change(c:Cell){write(prev=>({...prev,[cellKey(c)]:c}))}
  async function range(e:ClipboardEvent<HTMLInputElement>,i:number,j:number){
    const text=e.clipboardData.getData('text/plain').replace(/\r\n?/g,'\n').replace(/\n$/,'')
    if(!/[\t\n]/.test(text))return
    e.preventDefault()
    if(pending){fail('Wait for the pending save before pasting a range.');return}
    if(text.length>196608){fail('Paste a smaller range.');return}
    const matrix=text.split('\n').map(r=>r.split('\t'))
    const cells:Cell[]=[]
    for(const [y,row] of matrix.entries()){
      if(row.length!==matrix[0].length||!rows[i+y]||j+row.length>cols.length){fail('Paste a rectangular range within the grid.');return}
      for(const [x,v] of row.entries()){
        const f=cols[j+x].f
        if(auto(f)){fail('A pasted range cannot overwrite a calculated field.');return}
        if(cells.length>=2000){fail('Paste up to 2,000 cells at once.');return}
        cells.push({field:f.id,row:rows[i+y].id,value:v})
      }
    }
    wait(true);fail('')
    try{await query('previewMarks',{cells});preview(cells)}catch(e){fail(errorText(e))}finally{wait(false)}
  }
  function key(e:KeyboardEvent<HTMLInputElement>,i:number,j:number){
    const delta:Record<string,number[]>={ArrowUp:[-1,0],ArrowDown:[1,0],ArrowLeft:[0,-1],ArrowRight:[0,1],Enter:[e.shiftKey?-1:1,0]}
    if(e.nativeEvent.isComposing||e.altKey||e.ctrlKey||e.metaKey)return
    if(e.key==='Home'||e.key==='End'){
      if(!e.shiftKey){
        e.preventDefault()
        const position=e.key==='Home'?0:e.currentTarget.value.length
        e.currentTarget.setSelectionRange(position,position)
      }
      reveal(e.currentTarget)
      return
    }
    if(e.key==='Tab'){
      const inputs=Array.from(e.currentTarget.closest('.gradegrid')!.querySelectorAll<HTMLInputElement>('input[data-cell]'))
      const target=inputs[inputs.indexOf(e.currentTarget)+(e.shiftKey?-1:1)]
      if(target){e.preventDefault();target.focus({preventScroll:true})}
      return
    }
    const dir=delta[e.key]
    if(!dir)return
    if(e.key==='ArrowLeft'&&e.currentTarget.selectionStart!==0||e.key==='ArrowRight'&&e.currentTarget.selectionEnd!==e.currentTarget.value.length)return
    let dest=j+dir[1]
    while(dir[1]&&cols[dest]&&auto(cols[dest].f))dest+=dir[1]
    const el=document.querySelector<HTMLInputElement>('[data-cell="'+(i+dir[0])+'-'+dest+'"]')
    if(el){e.preventDefault();el.focus({preventScroll:true})}
  }
  async function download(format:string){
    wait(true);fail('')
    try{
      const r=await query('gradeExport',{term:reading?'':term,report:snapshot?'':report,snapshot,format})
      const blob=new Blob([Uint8Array.from(atob(r.content),c=>c.charCodeAt(0))],{type:format==='csv'?'text/csv;charset=utf-8':'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
      const a=document.createElement('a')
      a.href=URL.createObjectURL(blob);a.download=r.filename;a.click()
      setTimeout(()=>URL.revokeObjectURL(a.href),1000)
    }catch(e){fail(errorText(e))}finally{wait(false)}
  }
  const dialog={send,busy,error:failure,close:()=>{if(!busy){open('');fail('')}}}
  const chosen=s.classes.find(c=>c.id===course)
  const active=view?.report
  const byField=(id:string)=>cols.find(x=>x.f.id===id)
  const summary=(c:Cell)=>[rows.filter(r=>r.id===c.row).map(who).join(),byField(c.field)?.g.name,byField(c.field)?.f.name].join(' · ')
  const sortIcon=<ArrowUpDown size={15}/>
  return <div className="marks" data-marks-draft={pending||edit||manual?'':undefined}>
    <div className="row bookhead"><div><small>{reading?snapshot?'Historical snapshot':'Teacher report':'Term markbook'}</small>
      <h1>{reading?view?.name??'Report':chosen?.name??'Markbooks'}</h1></div>
      <div className="actions">
        <small role="status">{busy?'Saving…':dirty?'Unsaved changes':failure?'Check changes':book?'Saved':''}</small>
        {dirty&&<button disabled={busy} onClick={flush}>{failure?'Retry save':'Save now'}</button>}
        {dirty&&!busy&&<button onClick={()=>{if(confirm('Discard unsaved marks?')){write({});fail('')}}}>Discard</button>}
        {undo&&!reading&&<button disabled={pending} onClick={()=>send('undoMarks',{revision:undo})}><Undo2/>Undo</button>}
      </div>
    </div>
    {failure&&<div className="actions"><p role="alert">{failure}</p>
      <button disabled={busy} onClick={()=>book?refresh():location.reload()}>{dirty?'Review latest':'Refresh'}</button></div>}
    {!ready?!failure&&<p>Loading markbooks…</p>:!catalog.length||!s.classes.length?<section><BookOpen/><h2>Set up your first markbook</h2><p>Add a term in Settings → Calendar and a class in Classes.</p></section>:<>
      <div className="bookfilters">
        <label>Class<select aria-label="Markbook class" disabled={pending} value={course} onChange={e=>{reset();select(e.target.value)}}>{s.classes.map(c=><option key={c.id} value={c.id}>{c.name}{c.status==='Archived'?' · Archived':''}</option>)}</select></label>
        <label>Academic year<select disabled={pending} value={year} onChange={e=>{reset();choose(catalog.find(t=>t.year===e.target.value)!.id)}}>{[...new Set(catalog.map(t=>t.year))].map(id=><option key={id} value={id}>{catalog.find(t=>t.year===id)?.yearName}</option>)}</select></label>
        <label>{reading?'Return term':'Term'}<select disabled={pending} value={term} onChange={e=>{reset();choose(e.target.value)}}>{catalog.filter(t=>t.year===year).map(t=><option key={t.id} value={t.id}>{t.name}</option>)}</select></label>
        <label>View<select aria-label="Markbook view" disabled={pending} value={snapshot||report} onChange={e=>{
          const v=e.target.value;reset();if(book?.history.some(h=>h.id===v))snap(v);else show(v)
        }}><option value="">Term marks</option>{book?.reports.map(p=><option key={p.id} value={p.id}>{p.name}</option>)}
          {book?.history.map(h=><option key={h.id} value={h.id}>{h.name} · Snapshot {h.revision} · {new Date(h.saved*1000).toLocaleDateString('en-AU')}</option>)}</select></label>
      </div>
      {book&&(!reading||view)?<>
        <div className="row booktools"><div className="actions">
          {reading?<><button disabled={pending} onClick={reset}><ArrowLeft/>Term marks</button>
            {!snapshot&&<><button disabled={pending} onClick={()=>open('editReport')}>Edit calculation</button>
              <button className="primary" disabled={pending} onClick={()=>confirm('Freeze this report and its underlying marks?')&&send('submit',{report})}><History/>Save snapshot</button></>}</>:
            <><button className="primary" disabled={pending} onClick={()=>open('new')}><Plus/>Assessment</button>
            <button disabled={pending} aria-expanded={archive} onClick={()=>manage(!archive)}><Settings2/>Columns</button></>}
          <button disabled={pending} onClick={()=>open('report')}><Calculator/>New report</button>
        </div>
        <div className="actions">{['xlsx','csv'].map(kind=><button key={kind} disabled={pending} onClick={()=>download(kind)}><Download/>{kind.toUpperCase()}</button>)}</div></div>
        {archive&&!reading&&<section className="columns">
          <div className="actions">{['Raw mark display','Calculated percentage display'].map((label,i)=>
            <label key={label}>{label}<select value={precision[i]} onChange={e=>changePlaces(i,e.target.value)}>
              {[0,1,2].map(n=><option key={n} value={n}>{n} decimal places</option>)}
            </select></label>)}</div>
          <small>≈ indicates a rounded display. Focus a mark to see its exact value. These settings do not change exports or reporting grades.</small>{book.groups.filter(g=>g.term===term).map(g=><div className="row" key={g.id}>
          <strong>{g.name}</strong><div className="actions">
            {!g.archived&&<><button disabled={pending} onClick={()=>open(g.id)}>Edit fields</button>
              {(['left','right'] as const).map(dir=><button key={dir} disabled={pending||groups.indexOf(g)===(dir==='left'?0:groups.length-1)} aria-label={'Move '+g.name+' '+dir} onClick={()=>send('arrange',{assessment:g.id,action:dir})}>{dir==='left'?<ArrowLeft/>:<ArrowRight/>}</button>)}</>}
            <button disabled={pending} onClick={()=>send('arrange',{assessment:g.id,action:g.archived?'restore':'archive'})}><Archive/>{g.archived?'Restore':'Archive'}</button>
          </div></div>)}{!book.groups.some(g=>g.term===term)&&<p>Add your first assessment to manage columns.</p>}</section>}
        {active&&<section className="basis"><strong>{snapshot?'Frozen snapshot · '+view.course.name:'Live teacher report'} · {active.policy.method}</strong>
          <p>{view.terms.map(t=>t.name+(active.policy.method==='Custom terms'?' × '+active.weights[t.id]:'')).join(' + ')} · Blank/absent: {active.policy.missing} · {active.policy.rounding}, {active.policy.places} places</p>
          <small>{scaleText(active.policy.scale)||'No grade scale'} · Exempt and N/A excluded</small></section>}
        <div className="row marksbar"><small>{rows.length} students · {groups.length} assessments</small>
          <label className="inline"><input type="checkbox" checked={colour} onChange={e=>tint(e.target.checked)}/>Highlight marks below 50%</label></div>
        {!reading&&focus&&<div className="actions celltools"><small>{summary(focus)}</small>{Object.entries({...statuses,'':'Clear'}).map(([code,text])=><button key={code} disabled={!!paste} onClick={()=>change({...focus,value:code})}>{text}</button>)}</div>}
        {!rows.length&&<p>No enrolments overlap this period. Manage the roster in Classes.</p>}
        {!cols.length&&<p>Add an assessment or show a hidden field in Columns.</p>}
        <div className="gradegrid" role="region" aria-label="Marks grid" tabIndex={0}>
          <table><thead><tr><th className="studentname" rowSpan={2}><button onClick={()=>sortBy('')}>Student {sortIcon}</button></th>
            {reading&&<th className="grouphead" colSpan={3}>Reporting result</th>}
            {groups.map(g=>{
              const count=cols.filter(x=>x.g.id===g.id).length
              return count?<th scope="colgroup" key={g.id} colSpan={count} className="grouphead">{reading?grid!.terms.find(t=>t.id===g.term)?.name+' · '+g.name:
              <button disabled={pending} onClick={()=>open(g.id)}>{g.name}</button>}</th>:null
            })}
</tr>
            <tr>              {reading&&<><th>Calculated</th><th>Override</th><th>Final</th></>}
{cols.map(({f})=><th key={f.id}><button onClick={()=>sortBy(f.id)}>{f.name}{numeric(f)?' / '+f.maximum:''}{sortIcon}</button></th>)}
</tr></thead>
            <tbody>{rows.map((r,i)=>{
              const result=view?.results[r.id],manualGrade=active?.overrides[r.id]
              return <tr key={r.id}><th scope="row" className="studentname">{who(r)}<small>{r.identifier}</small></th>
                {reading&&result&&<><td><details><summary>{result.reason||result.percent+'% '+result.grade}</summary>
                  {result.parts.map(p=><small key={p.id}>{groups.find(g=>g.id===p.id)?.name} · {p.earned}/{p.possible} × {active?.policy.method==='Weighted'?p.weight:'1'}</small>)}
                  {result.earned&&<small>Total {result.earned}/{result.possible}</small>}</details></td>
                <td>{snapshot?manualGrade||'—':<button aria-label={'Override '+who(r)} onClick={()=>{override(r);setGrade(manualGrade||'')}}>{manualGrade||'Set grade'}</button>}</td>
                <td><b>{manualGrade||result.grade||result.percent||'—'}</b></td></>}
                {cols.map(({g,f},j)=>{
                  const raw=value(r.id,f.id,r.cells[f.id]??''),cell={row:r.id,field:f.id,value:raw}
                  const source=g.fields.find(x=>x.id===g.source)
                  const rate=f.kind==='Auto %'&&source
                  const formatted=rate?shown(r.cells[rate.id]??'',+precision[1],rate.maximum):
                    numeric(f)?shown(raw,+precision[0]):raw
                  const title=who(r)+' · '+g.name+' · '+f.name
                  const low=colour&&raw!==''&&(numeric(f)||f.kind==='Auto %')&&Number(raw)<Number(f.kind==='Auto %'?100:f.maximum)/2
                  return <td key={f.id} className={(low?'low ':'')+(statuses[raw]?'missing':'')}>
                    {reading||auto(f)?<span>{!r.terms.includes(g.term)?'N/A':display(formatted)||'—'}</span>:
                      <input aria-label={title} title={formatted.startsWith('≈')?title+' · '+raw:title} autoComplete="off" spellCheck={false} inputMode={numeric(f)?'decimal':'text'}
                        data-cell={i+'-'+j} value={editingCell===cellKey(cell)||draft[cellKey(cell)]?raw:formatted} placeholder="—" maxLength={2000}
                        onBlur={()=>activate('')}
                        onFocus={e=>{
                          const input=e.currentTarget
                          activate(cellKey(cell));point(cell)
                          reveal(input)
                          queueMicrotask(()=>{if(document.activeElement===input){input.setSelectionRange(0,input.value.length);reveal(input)}})
                          requestAnimationFrame(()=>reveal(input))
                        }} onKeyDown={e=>key(e,i,j)}
                        onPaste={e=>range(e,i,j)} onChange={e=>change({...cell,value:e.target.value})}/>}
                    {!reading&&!auto(f)&&statuses[raw]&&<small>{statuses[raw]}</small>}
                  </td>
                })}

              </tr>
            })}</tbody></table>
        </div>
        {!reading&&<small className="bookhint">≈ rounded display · Focus for exact marks · Tab or arrows to move · Paste a rectangle to review · :A absent · :E exempt · :N not applicable · Prefix a literal colon with another colon</small>}
      </>:!failure&&<p>Loading marks…</p>}
    </>}
    {book&&edit&&(edit==='report'||edit==='editReport'?<Calculation book={book} term={term} item={edit==='editReport'?active:undefined} {...dialog}/>:
      <Assessment term={term} item={book.groups.find(g=>g.id===edit)} {...dialog}/>)}
    {manual&&<Modal title="Reporting override" close={()=>override(undefined)}><p>{who(manual)} · Calculated {view?.results[manual.id].grade||'—'}</p>
      <label>Manual grade<input value={grade} maxLength={32} onChange={e=>setGrade(e.target.value)}/></label><p>Leave blank to remove the override.</p>
      {failure&&<p role="alert">{failure}</p>}<button disabled={busy} onClick={async()=>{if(await send('override',{report,row:manual.id,grade}))override(undefined)}}>Save override</button></Modal>}
    {paste&&!latest&&<Modal title="Review paste" close={()=>{if(!busy)preview(undefined)}}><p>{paste.length} cells · All changes save together. Undo is available until the next change.</p>
      {paste.map(c=><p key={cellKey(c)}>{summary(c)} · {display(rows.find(r=>r.id===c.row)?.cells[c.field]||'')||'Blank'} → {display(c.value)||'Blank'}</p>)}
      {failure&&<p role="alert">{failure}</p>}
      {failure&&<button disabled={busy} onClick={refresh}>Review latest</button>}
      <button disabled={busy} onClick={async()=>{if(await send('marks',{cells:paste}))preview(undefined)}}>Apply paste</button></Modal>}
    {latest&&<Modal title="Review latest marks" close={()=>review(undefined)}>
      {(paste??Object.values(draft)).map(c=><section key={cellKey(c)}><b>{summary(c)}</b><p>Saved: {latest.book.rows.find(r=>r.id===c.row)?.cells[c.field]||'Blank'}</p><p>Draft: {c.value||'Blank'}</p></section>)}
      <button onClick={()=>{if(confirm('Apply drafts over the reviewed version?')){set(latest.book);rev(latest.revision);review(undefined);fail('')}}}>Use drafts</button>
    </Modal>}
  </div>
}
