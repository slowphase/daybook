import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import {createRoot} from 'react-dom/client'
import {Sun, Moon, Monitor, Check, CalendarDays, PanelsTopLeft, NotebookPen, Users, Grid2X2, Armchair, Settings, PanelLeft, ArrowUpRight, LogOut, ShieldCheck, Paintbrush, ChevronRight, LockKeyhole, Eye, EyeOff, CircleUserRound, Plus, X} from 'lucide-react'
import { themes, modes, appearance } from './themes'
import './colors.css'
import './styles.css'
import type {Journey} from './Timetable'
import type {Space} from './Years'
import {Studio} from './Studio'

type Profile={id:string;login:string;role:'admin'|'teacher';csrf:string;timezone:string;theme:string;mode:string;revision:number}
type Account=Pick<Profile,'id'|'login'|'role'> & {state:string}
const sections=['Planner','Timetable',null,'Classes','Markbooks','Seating plans','Settings']
const icons=[NotebookPen,PanelsTopLeft,CalendarDays,Users,Grid2X2,Armchair,Settings]
const channel = new BroadcastChannel('daybook-auth')
const prefersDark=window.matchMedia('(prefers-color-scheme: dark)')
// Shared by session loads, account requests, mutations and auth transitions.
// A response may already be decoded when abort runs. Check again at delivery.
let generation=0
let pending=new AbortController()
function invalidate(){
  ++generation
  pending.abort()
  pending=new AbortController()
  return generation
}
const expire=()=>window.dispatchEvent(new Event('expired'))
async function request(path:string,body?:object,csrf?:string,owner?:string,space=''){
  const started=generation
  const signal=pending.signal
  const current=()=>{
    if(signal.aborted || generation!==started)throw new DOMException('Authentication changed','AbortError')
  }
  const res=await fetch('/api/'+path,{signal,method:body?'POST':'GET',cache:'no-store',credentials:'same-origin',
    headers:body?{'Content-Type':'application/json','X-CSRF-Token':csrf??''}:space?{'X-Daybook-Year':space}:{},body:body?JSON.stringify(body):undefined})
  current()
  const data=await res.json().catch(()=>null)
  current()
  if(res.ok && owner && res.headers.get('X-Daybook-Owner')!==owner){
    expire()
    throw Error('Account changed')
  }
  if(res.status===401 && path!=='login')expire()
  if(res.status===413)throw Error('Request too large. Reduce the file or settings size.')
  if(!res.ok || !data)throw Error(data?.detail??'Could not complete that action.')
  return data
}
function fields(e:FormEvent<HTMLFormElement>){
  e.preventDefault()
  return Object.fromEntries(new FormData(e.currentTarget))
}
function Logo(){return <strong className="logo">daybook<span>.</span></strong>}
function Password({name='password',title='Password',fresh=false}){
  const [visible,toggle]=useState(false)
  return <div className="password"><label>{title}<input name={name} type={visible?'text':'password'} autoComplete={fresh?'new-password':'current-password'} minLength={fresh?14:1} maxLength={128} required/></label>
    <button type="button" className="peek" aria-label={(visible?'Hide ':'Show ')+title} onClick={()=>toggle(!visible)}>{visible?<EyeOff/>:<Eye/>}</button></div>
}
function Landscape(){
  return <svg className="view" viewBox="0 0 600 280" preserveAspectRatio="xMaxYMax slice" aria-hidden="true">
    <defs>
      <linearGradient id="haze" x2=".2" y2="1"><stop stopColor="var(--surface)"/><stop offset="1" stopColor="var(--accent)" stopOpacity=".36"/></linearGradient>
      <linearGradient id="fade"><stop stopColor="var(--surface)"/><stop offset=".65" stopColor="var(--surface)" stopOpacity="0"/></linearGradient>
      <path id="fir" d="M0 0 -3 10 -1 9 -6 18 -3 17 -9 28 -4 26 -11 37 -6 35 -14 48 -1 45 -1 52 1 52 1 45 14 48 6 35 11 37 4 26 9 28 3 17 6 18 1 9 3 10Z"/>
    </defs>
    <path fill="url(#haze)" d="M0 0H600V280H0z"/>
    <circle cx="434" cy="101" r="43" fill="var(--sun)"/>
    <g fill="none" stroke="var(--sun)" opacity=".24">{[53,65,79,94].map(r=><circle key={r} cx="434" cy="101" r={r}/>)}</g>
    <path fill="var(--accent)" opacity=".36" d="M0 202L177 155 211 164 300 99 325 112 351 98 419 143 470 125 532 74 600 101V280H0Z"/>
    <path fill="var(--accent)" opacity=".6" d="M0 206L223 144 263 152 305 135 341 154 431 179 514 123 552 119 600 89V280H0Z"/>
    <path fill="var(--ridge)" d="M0 166Q152 114 295 179T600 134V280H0Z"/>
    <path fill="var(--water)" d="M0 197H600V280H0Z"/>
    <g stroke="var(--sun)" strokeLinecap="round" opacity=".64">{Array.from({length:14},(_,i)=><path key={i} d={'M'+(401+Math.sin(i*8)*19)+' '+(200+i*4)+'h'+(52-i*3)}/>)}</g>
    <g fill="var(--pine)"><path d="M0 183Q172 191 311 255T600 184V280H0Z"/>{Array.from({length:33},(_,i)=>{
      const x=470+i*4.4,s=.34+(1+Math.cos(i*2.7))*i/40
      return <use key={i} href="#fir" transform={'translate('+x+' '+(262-i*1.95-s*48)+') scale('+s+')'}/>
    })}</g>
    <path fill="none" stroke="var(--text)" strokeWidth="1.6" d="M312 68q6 -2 9 4q4 -6 11 -5M347 53q4 -2 7 3q3 -4 8 -3M322 47q3 0 5 2q3 -3 7 -2"/>
    <path fill="url(#fade)" d="M0 0H600V280H0Z"/>
  </svg>
}
function SignIn({enter}:{enter:(u:Profile)=>void}){
  const [error,set]=useState(''),[busy,wait]=useState(false)
  return <main className="login"><section><div className="scene"><Landscape/><Logo/><p>Plan. Teach. Track.</p></div>
    <form onSubmit={async e=>{
      const body=fields(e), start=invalidate();wait(true);set('')
      try{
        const profile=await request('login',body)
        if(start===generation){enter(profile);channel.postMessage('changed')}
      }catch(err){if(start===generation)set((err as Error).message)}finally{wait(false)}
    }}>
    <h1>Sign in</h1><label>Username<input required name="login" autoComplete="username" maxLength={48} autoCapitalize="none" spellCheck="false"/></label>
    <Password/>{error&&<p role="alert">{error}</p>}
    <button className="primary" disabled={busy}>{busy?'Signing in…':'Sign in'}<ChevronRight/></button>
    <small><LockKeyhole size={15}/> Need access? Contact your administrator.</small>
    <a href="/notices.txt">Third-party notices</a>
    </form></section></main>
}

function Accounts({user}:{user:Profile}){
  const [list,set]=useState<Account[]>([]),[error,fail]=useState(''),[busy,wait]=useState(false)
  const [edit,select]=useState<Account|'new'|null>(null)
  async function load(){
    const start=generation
    try{
      const rows=await request('accounts',undefined,undefined,user.id)
      if(start===generation)set(rows)
    }catch(e){if(start===generation)fail((e as Error).message)}
  }
  useEffect(()=>{void load()},[])
  async function save(action:string,body:object){
    wait(true);fail('')
    const start=generation
    try{
      await request(action,body,user.csrf)
      if(start===generation){select(null);await load()}
    }catch(e){if(start===generation)fail((e as Error).message)}finally{wait(false)}
  }
  return <section><div className="row"><h2>Accounts</h2><button onClick={()=>select('new')}><Plus/>Add account</button></div>
    {edit&&<form key={edit==='new'?'new':edit.id} onSubmit={e=>{
      const values=fields(e)
      void (edit==='new'?save('accounts',values):save('manage',{...values,action:'reset',id:edit.id}))
    }}>
    <div className="row"><h3>{edit==='new'?'New account':'Reset password for '+edit.login}</h3><button type="button" aria-label="Close" onClick={()=>select(null)}><X/></button></div>
    {edit==='new'&&<><label>Username<input name="login" autoComplete="off" required/></label><label>Role<select name="role"><option value="teacher">Teacher</option><option value="admin">Administrator</option></select></label></>}
    <Password fresh title="Password (14 characters minimum)"/><button className="primary" disabled={busy}>{edit==='new'?'Create account':'Reset password'}</button></form>}
    {error&&<p role="alert">{error}</p>}
    {list.map(a=><div key={a.id} className="person"><div><strong>{a.login}</strong><small>{a.role} · {a.state}</small></div>
      {a.id===user.id?<small>You</small>:['pending','migrated'].includes(a.state)?<button onClick={()=>save('manage',{id:a.id,action:'resume'})}>Resume</button>:
      <div className="actions"><button onClick={()=>select(a)}>Reset password</button>
        {(a.state==='active'?['disabled','archived']:['active']).map(action=>{
          const verb=action==='active'?'Enable':action==='disabled'?'Disable':'Archive'
          return <button key={action} disabled={busy} onClick={()=>{if(confirm(verb+' '+a.login+' and revoke existing sessions?'))void save('manage',{id:a.id,action})}}>{verb}</button>
        })}</div>}</div>)}
  </section>
}
function Appearance({user,update}:{user:Profile;update:(u:Profile)=>void}){
  const [status,set]=useState(''),[busy,wait]=useState(false)
  async function save(change:object){
    set('Saving…');wait(true)
    const start=generation
    try{
      const next=await request('preferences',{theme:user.theme,mode:user.mode,revision:user.revision,...change},user.csrf)
      if(start!==generation)return
      if(next.id!==user.id || next.csrf!==user.csrf){expire();return}
      update(next)
      set('Saved')
    }catch(err){if(start===generation)set((err as Error).message)}finally{wait(false)}
  }
  return <section><div className="row"><h2>Appearance</h2><small role="status">{status}</small></div>
    <div className="modes">{modes.map((m,i)=>{const Icon=[Sun,Moon,Monitor][i];return <button key={m} disabled={busy} aria-pressed={user.mode===m} onClick={()=>save({mode:m})}><Icon/>{m}</button>})}</div>
    <h3>Colour scheme</h3><div className="themes">{themes.map(t=><button disabled={busy} key={t} aria-pressed={user.theme===t} onClick={()=>save({theme:t})}>
      <span className="swatch" data-theme={t} data-mode="dark"><i/><i/><i/></span>{t==='Graphite'?'Graphite Teal':t}{user.theme===t&&<Check/>}</button>)}</div></section>
}
function App(){
  const [user,set]=useState<Profile|null>(null),[page,go]=useState(0),[error,fail]=useState('')
  const [loading,wait]=useState(true),[dark,system]=useState(prefersDark.matches)
  const [rail,collapse]=useState(false)
  const [switchCount,advance]=useState(0)
  const [year,choose]=useState<string>(),[spaces,catalog]=useState<Space[]>([])
  const [route,context]=useState<Journey>()
  function enter(u:Profile|null){
    invalidate()
    choose(undefined);catalog([]);go(0);context(undefined);fail('');set(u);collapse(u?localStorage.getItem('rail-'+u.id)==='1':false)
  }
  useEffect(()=>{
    const media=()=>system(prefersDark.matches)
    prefersDark.addEventListener('change',media)
    function clear(){enter(null);wait(false)}
    async function load(){
      const n=invalidate()
      try{
        const u=await request('me')
        if(n===generation){enter(u);wait(false)}
      }catch{if(n===generation)clear()}
    }
    const hide=()=>{clear();document.body.hidden=true}
    const show=(e:PageTransitionEvent)=>{document.body.hidden=false;if(e.persisted)void load()}
    channel.onmessage=clear
    window.addEventListener('expired',clear)
    window.addEventListener('pagehide',hide)
    window.addEventListener('pageshow',show)
    void load()
    return ()=>{prefersDark.removeEventListener('change',media);window.removeEventListener('expired',clear);window.removeEventListener('pagehide',hide);window.removeEventListener('pageshow',show)}
  },[])
  useEffect(()=>{
    document.documentElement.dataset.theme=user?.theme??'Graphite'
    document.documentElement.dataset.mode=appearance(user?.mode??'dark',dark)
  },[user,dark])
  useEffect(()=>{
    if(!user)return
    const timer=setTimeout(expire,1800000)
    return ()=>clearTimeout(timer)
  },[user])
  if(loading)return <main className="login">Opening daybook…</main>
  if(!user)return <SignIn enter={enter}/>
  function navigate(i:number,r?:Journey){
    if(i===page)return
    if(document.querySelector('[data-planning-draft],[data-marks-draft]')){
      window.dispatchEvent(new Event('planning-blocked'))
      return
    }
    if(!document.querySelector('[data-dirty]')||confirm('Leave this view and discard outstanding edits?')){context(r);go(i)}
  }
  const load=async(body?:object)=>{
    const start=generation
    if(body&&'data' in body&&'op' in body&&body.op==='calendar'){
      try{new Intl.DateTimeFormat('en-AU',{timeZone:(body.data as {timezone:string}).timezone})}
      catch{throw Error('Use a timezone supported by your browser.')}
    }
    const selected=spaces.find(y=>y.id===year)
    const space=selected?.space??year??''
    const get=(key:string)=>request('studio',body?{...body,space:key}:undefined,user!.csrf,user!.id,key)
    let data=await get(space)
    if(start!==generation)throw Error('Session changed')
    if(!body&&year===undefined&&data.spaces?.length){
      const current=data.spaces.find((y:Space)=>y.start<=data.today&&data.today<=y.end)
      if(current?.space)data=await get(current.space)
    }
    if(start!==generation)throw Error('Session changed')
    if(data.spaces){
      catalog(data.spaces)
      if(!data.spaces.length&&year)choose(undefined)
      const active=data.spaces.find((y:Space)=>y.id===year)||
        data.spaces.find((y:Space)=>y.space===data.space&&y.start<=data.today&&data.today<=y.end)||
        data.spaces.find((y:Space)=>y.space===data.space)
      if(active){
        if(year===undefined||!selected&&active.id!==year)choose(active.id)
        if(year&&!(active.start<=data.today&&data.today<=active.end)){
          const y=data.calendar.years.find((v:Space)=>v.id===active.id)
          if(y)data.today=y.terms[0].start
        }
      }
    }
    if(start!==generation)throw Error('Session changed')
    if(body && 'op' in body && body.op==='calendar' && data.calendar){
      set(old=>old?.id===user!.id&&old.csrf===user!.csrf?{...old,timezone:data.calendar.timezone}:old)
    }
    return data
  }
  function switchYear(id:string,created=false){
    if(!created&&document.querySelector('[data-planning-draft],[data-marks-draft]')){
      window.dispatchEvent(new Event('planning-blocked'))
      return
    }
    if(!created&&document.querySelector('[data-dirty]')&&!confirm('Discard changes and switch years?'))return
    invalidate()
    advance(n=>n+1);choose(id);context(undefined);go(0)
  }
  async function exit(path:string,body:object){
    const start=invalidate()
    try{
      await request(path,body,user!.csrf)
      if(start===generation){enter(null);channel.postMessage('changed')}
    }catch(e){if(start===generation)fail((e as Error).message)}
  }
  return <div className={'layout'+(rail?' rail':'')}>
    <aside><div className="brand"><Logo/><button aria-label="Toggle sidebar" onClick={()=>{localStorage.setItem('rail-'+user.id,rail?'0':'1');collapse(!rail)}}><PanelLeft/></button></div>
    <nav>{sections.map((label,i)=>{if(!label)return null;const Icon=icons[i];return <button key={label} title={label} aria-label={label} aria-current={(page>=6?6:page)===i?'page':undefined} onClick={()=>navigate(i)}><Icon/><span>{label}</span></button>})}</nav>
    <footer><CircleUserRound/><span>{user.login}<small>{user.role==='admin'?'Administrator':'Teacher'}</small></span></footer></aside>
    <main className="content"><header><strong>{page>=6?'Settings':sections[page]}</strong>
    {spaces.length>1&&<select className="yearSwitch" aria-label="Switch academic year" value={year||''}
      onChange={e=>switchYear(e.target.value)}>{spaces.map(y=><option key={y.id} value={y.id}>{y.name}</option>)}</select>}
    <button onClick={()=>{if(!document.querySelector('[data-planning-draft],[data-marks-draft],.roomEditor[data-dirty]')||confirm('Sign out and discard outstanding edits?'))void exit('logout',{})}}><LogOut/>Sign out</button></header>
    {error&&<p role="alert">{error}</p>}
    {page===0?<Studio page={0} owner={user.id} jump={navigate} key={user.id+switchCount} load={load}/>:page===1||page===3||page===4||page===5?<Studio owner={user.id} key={user.id+page} page={page} route={route} jump={navigate} load={load}/>:
    <><div className="tabs">{['Appearance','Security',...(user.role==='admin'?['Accounts']:[]),'Calendar'].map((t,i)=><button key={t} aria-pressed={page===(t==='Calendar'?9:i+6)} onClick={()=>{navigate(t==='Calendar'?9:i+6);fail('')}}>{t}</button>)}</div>
    {page===9?<Studio key={user.id} calendar openYear={id=>switchYear(id,true)} load={load}/>:page===6?<Appearance user={user} update={next=>set(active=>active?.id===next.id && active.csrf===next.csrf ? next : active)}/>:page===7?<section><h2>Change password</h2><form onSubmit={e=>exit('password',fields(e))}>
      <Password name="current" title="Current password"/><Password fresh name="replacement" title="New password (14 characters minimum)"/>
      <button className="primary">Save and sign out everywhere</button></form></section>:user.role==='admin'&&<Accounts user={user}/>}</>}
    </main></div>
}
createRoot(document.getElementById('root')!).render(<App/>)
if('serviceWorker' in navigator)void navigator.serviceWorker.register('/sw.js').catch(()=>console.warn('Static shell unavailable'))
