import {useState} from 'react'
import type {Data} from './Studio'

export type Space={id:string;space:string;name:string;start:string;end:string}
const options=[
  ['bells','Bell schedules','Weekdays, cycles, periods, breaks and alternative days'],
  ['layouts','Classroom layouts','Latest furniture only. No student placements'],
  ['classes','Classes','Active classes with current room links'],
  ['enrolments','Student enrolments','Enrolled on the final day. Requires classes'],
  ['timetable','Timetable assignments','Recurring slots only. Requires classes and bells'],
  ['columns','Markbook columns','Active groups by term order. Requires classes'],
  ['policies','Reporting calculation templates','Saved policies without results or overrides'],
  ['tasks','Unfinished weekly tasks','Open at year end, once in the first week']
]
type Review={ticket:string;preview:Record<string,number>;mappings:string[]}
export function Years({s,load,open}:{s:Data;load:(b:object)=>Promise<any>;open:(id:string)=>void}){
  const [step,set]=useState(false),[choices,choose]=useState<Record<string,boolean>>({})
  const [review,show]=useState<Review>(),[busy,wait]=useState(false),[error,fail]=useState('')
  const sourceYears=s.calendar.years
  const [source,pick]=useState(sourceYears.at(-1)?.id)
  const next=Number(s.spaces.at(-1)?.end.slice(0,4))+1
  const [name,rename]=useState(String(next)),[start,begin]=useState(next+'-01-01'),[end,finish]=useState(next+'-12-31')
  const [terms,edit]=useState([{name:'Term 1',start,end}])
  if(!sourceYears.length)return null
  if(!step)return <button className="primary" onClick={()=>set(true)}>Start new academic year</button>
  async function send(){
    wait(true);fail('')
    try{
      const r=await load({op:'rollover',revision:s.revision,confirm:review?.ticket||'',data:{source,name,start,end,terms,...choices}})
      if(r.ticket)show(r)
      else open(r.space)
    }catch(e){fail((e as Error).message)}finally{wait(false)}
  }
  function cancel(){set(false);show(undefined);fail('');choose({})}
  return <section className="years" data-dirty="" aria-label="New academic year">
    <h2>{review?'Review '+name:'Start new academic year'}</h2>
    <p>Start fresh. Your students, history and appearance stay available. Marks, submitted results, notes, scratchpads and seating assignments stay in their original year.</p>
    <fieldset disabled={busy}>
    {review?<><p>{start} – {end} · {sourceYears.find(y=>y.id===source)?.name} → {name}</p>
      <h3>{options.filter(([k])=>choices[k]).map(([,label])=>label).join(' · ')||'Clean year'}</h3>
      <div className="yearGrid">{Object.entries(review.preview).map(([k,v])=><div key={k}><strong>{v}</strong> {v===1?(k==='classes'?'class':k==='policies'?'policy':k.slice(0,-1)):k}</div>)}</div>
      {terms.map((t,i)=><p key={i}>{t.name} · {t.start} – {t.end}</p>)}
      {review.mappings.map((text,i)=><div key={i}>{text}</div>)}
      <p>Creation is permanent. Earlier years remain available from the year selector.</p>
      <button onClick={()=>{show(undefined);fail('')}}>Back</button>
    </>:<>
      <div className="yearGrid">
        <label>Source year<select value={source} onChange={e=>pick(e.target.value)}>{sourceYears.map(y=><option key={y.id} value={y.id}>{y.name}</option>)}</select></label>
        <label>New year name<input value={name} maxLength={80} onChange={e=>rename(e.target.value)}/></label>
        <label>Year begins<input type="date" value={start} onChange={e=>{begin(e.target.value);edit(terms.map((t,i)=>i? t:{...t,start:e.target.value}))}}/></label>
        <label>Year ends<input type="date" value={end} onChange={e=>{finish(e.target.value);edit(terms.map((t,i)=>i===terms.length-1?{...t,end:e.target.value}:t))}}/></label>
      </div>
      <h3>Terms</h3>
      {terms.map((t,i)=><div className="yearGrid" key={i}>
        {(['name','start','end'] as const).map(k=><label key={k}>Term {i+1} {k}<input type={k==='name'?'text':'date'} value={t[k]} onChange={e=>edit(terms.map(v=>t===v?{...t,[k]:e.target.value}:v))}/></label>)}
        {terms.length>1&&<button onClick={()=>edit(terms.filter(x=>x!==t))}>Remove term {i+1}</button>}
      </div>)}
      <button disabled={terms.length>=24} onClick={()=>edit([...terms,{name:'Term '+(terms.length+1),start:'',end}])}>Add term</button>
      <h3>Choose what to reuse</h3>
      <p>Leave everything off for a fresh year with an editable Monday–Friday starter period. The cycle starts in the first week. Enter holidays separately.</p>
      <div className="yearGrid">{options.map(([k,label,hint])=><label className="reuse" key={k}>
        <input type="checkbox" checked={!!choices[k]} onChange={e=>choose({...choices,[k]:e.target.checked})}/>
        <span>{label}<small>{hint}</small></span></label>)}</div>
    </>}
    {error&&<p role="alert">{error}</p>}
    <div className="row"><button onClick={cancel}>Cancel</button>
    <button className="primary" onClick={send}>{busy?'Checking…':review?'Confirm and create year':'Preview year'}</button></div>
    </fieldset>
  </section>
}
