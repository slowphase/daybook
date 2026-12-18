import {expect,type Page,type Response} from '@playwright/test'
import {appendFileSync,readFileSync,renameSync,writeFileSync} from 'node:fs'

export async function logoutHeader(response:Pick<Response,'status'|'allHeaders'>){
  expect(response.status()).toBe(200)
  expect((await response.allHeaders())['clear-site-data']).toBe('"cache"')
}

export function build(dist:string){
  const script=readFileSync(dist+'/sw.js','utf8')
  const match=/^const files=(\[.*?\]), version="(daybook-[a-f0-9]{64})";/.exec(script)
  if(!match)throw Error('Missing worker build identity')
  return {name:match[2],paths:(JSON.parse(match[1]) as string[]).sort(),html:readFileSync(dist+'/index.html','utf8')}
}

// Poll resolved samples, never an async predicate passed to waitForFunction.
// A new client must not keep an old active worker alive while waiting for retirement.
export async function transition(client:Page,old:string,next:ReturnType<typeof build>){
  expect(next.name).not.toBe(old)
  await expect.poll(()=>client.evaluate(async()=>{
    const r=await navigator.serviceWorker.getRegistration()
    return [r?.active===navigator.serviceWorker.controller,r?.active?.state,r?.waiting?.state,
      !!r?.installing,(await caches.keys()).sort()]
  }),{timeout:10000}).toEqual([true,'activated','installed',false,[old,next.name].sort()])
  const context=client.context()
  const origin=new URL(client.url()).origin
  await client.close()
  const fresh=await context.newPage()
  await expect.poll(async()=>{
    // A plain static client avoids both a second register() and app traffic.
    await fresh.goto(origin+'/notices.txt')
    const ready=await fresh.evaluate(async expected=>{
      const r=await navigator.serviceWorker.getRegistration()
      const keys=await caches.keys()
      return !!r && !r.installing && !r.waiting && r.active?.state==='activated' &&
        r.active===navigator.serviceWorker.controller && keys.length===1 && keys[0]===expected
    },next.name)
    if(!ready)await fresh.goto('about:blank')
    return ready
  },{timeout:10000}).toBe(true)
  const response=await fresh.goto(origin+'/')
  if(!response)throw Error('No upgrade navigation response')
  if(context.browser()?.browserType().name()==='chromium'){
    expect(response.fromServiceWorker()).toBe(true)
    expect(await response.text()).toBe(next.html)
  }
  expect(await fresh.evaluate(()=>Array.from(document.childNodes).some(node=>
    node.nodeType===Node.COMMENT_NODE && node.textContent?.trim()==='R1 synthetic upgrade'))).toBe(true)
  expect(await fresh.evaluate(async ({name,html})=>{
    const r=await navigator.serviceWorker.getRegistration()
    const keys=await caches.keys()
    if(!r || r.waiting || r.installing || r.active?.state!=='activated' ||
       navigator.serviceWorker.controller!==r.active || keys.length!==1 || keys[0]!==name)return false
    const cached=await caches.match('/',{cacheName:name})
    return !!cached && cached.ok && await cached.text()===html
  },{name:next.name,html:next.html})).toBe(true)
  return fresh
}

export function certificateEvidence(message:string){
  return /\b(?:ERR_CERT_COMMON_NAME_INVALID|SSL_ERROR_BAD_CERT_DOMAIN|SEC_ERROR_BAD_CERT_DOMAIN|BAD_CERT_DOMAIN)\b|(?:unacceptable|invalid) TLS certificate|certificate (?:for this server )?(?:is invalid|is not valid|does not match)|IP address mismatch/i.test(message)
}

export async function webkitSAN(page:Page,target:string){
  // Avoid WebKit's initial cross-process provisional navigation cancellation.
  // Only the inert anchor is fulfilled. The actual navigation is unmodified.
  const anchor=target+'__synthetic_anchor'
  await page.route(anchor,r=>r.fulfill({contentType:'text/html',body:'<title>anchor</title>'}),{times:1})
  await page.goto(anchor)
  expect(page.url()).toBe(anchor)
  const errors:string[]=[]
  let received=false
  page.on('requestfailed',request=>{
    if(request.url()===target && request.isNavigationRequest() && request.frame()===page.mainFrame())
      errors.push(request.failure()?.errorText??'')
  })
  page.on('response',response=>{if(response.url()===target)received=true})
  const failure=await page.goto(target).then(()=>null,(err:Error)=>err)
  expect(failure).not.toBeNull()
  // Never match a URL, title, call log or a generic cancellation.
  const first=failure!.message.split('\n')[0].split(' at https://')[0]
  await expect.poll(()=>[first,...errors].some(certificateEvidence),{
    message:'WebKit must report certificate rejection on the target navigation'
  }).toBe(true)
  expect(received).toBe(false)
}


// Real TLS on one dedicated origin. No routing, proxy, exception or synthetic response.
export async function controlledSAN(page:Page,target:string,issuer=false){
  // A generic provisional navigation cancellation alone cannot identify TLS.
  const evidence=(text:string)=>issuer?
    /(?:unacceptable|invalid) TLS certificate|certificate (?:for this server )?(?:is invalid|is not trusted)|unknown (?:issuer|CA)|untrusted issuer|ERR_CERT_AUTHORITY_INVALID|SEC_ERROR_UNKNOWN_ISSUER/i.test(text):
    certificateEvidence(text)
  const root=process.env.DAYBOOK_SAN_DIR!
  const phase=(name:string)=>{
    writeFileSync(root+'/next',name)
    renameSync(root+'/next',root+'/phase')
  }
  const control=async(name:string)=>{
    phase(name)
    const response=await page.goto(target+name)
    expect(response?.status()).toBe(200)
    await expect(page.locator('body')).toHaveText('daybook-control')
  }
  await control('before')
  const browserSignals:boolean[]=[]
  for(const kind of ['resource','navigation']){
    phase(kind)
    const url=target+kind
    const failed=page.waitForEvent('requestfailed',{predicate:r=>
      r.url()===url && r.isNavigationRequest()===(kind==='navigation'),timeout:6000})
    const received:string[]=[]
    page.on('response',r=>{if(r.url()===url)received.push(kind)})
    const [request,error]=await Promise.all([failed,kind==='navigation'?
      page.goto(url).then(()=>null,(e:Error)=>e.message.split('\n')[0].split(' at https://')[0]):
      page.evaluate(async u=>fetch(u,{cache:'no-store'}).then(()=>null,e=>String(e)),url)])
    expect(error).not.toBeNull()
    expect(received).toEqual([])
    const raw=request.failure()?.errorText??''
    const specific=evidence(raw)||evidence(error!)
    browserSignals.push(specific)
    const category=(text:string)=>evidence(text)?'certificate':
      /cancel|detach|abort/i.test(text)?'cancelled':/timeout/i.test(text)?'timeout':'other'
    appendFileSync(root+'/categories',kind+' '+category(raw)+' '+category(error!)+'\n')
  }
  await control('after')
  const rows=readFileSync(root+'/handshakes','utf8').trim().split('\n')
  for(const valid of ['before','after']){
    expect(rows).toContain(valid+' sent-valid')
    expect(rows).toContain(valid+' accepted')
  }
  for(const bad of ['python','resource','navigation']){
    expect(rows).toContain(bad+' sent-mismatch')
    expect(rows).not.toContain(bad+' accepted')
  }
  expect(browserSignals.some(Boolean),'Explicit certificate error from WebKit required').toBe(true)
}
