import {build,transition,logoutHeader,controlledSAN} from './retry'
import {test,expect,type Page,type Request} from '@playwright/test'
import {readFileSync,writeFileSync,appendFileSync} from 'node:fs'
import {execFileSync,spawn} from 'node:child_process'
import {createInterface} from 'node:readline'
import {randomBytes} from 'node:crypto'
import AxeBuilder from '@axe-core/playwright'
const bridge=process.env.DAYBOOK_BRIDGE==='1'
async function setup(page:Page,network?:{disconnected:boolean}){
  if(!bridge){
    const secret=process.env.FICTIONAL_TEST_PASSWORD
    if(!secret)throw Error('Set the isolated fictional fixture password')
    // Only one case may consume a live installation. A second test must
    // have a new independently bootstrapped root, even after a failed run.
    const claim=process.env.DAYBOOK_CASE_CLAIM
    if(!claim)throw Error('Use the isolated per-case supervisor')
    writeFileSync(claim,'claimed',{flag:'wx',mode:0o600})
    return secret
  }
  const cp=spawn('python',['-u','tests/bridge.py'],{env:{...process.env,PYTHONPATH:process.cwd()},stdio:['pipe','pipe','inherit']})
  page.on('close',()=>cp.stdin.end())
  const lines=createInterface({input:cp.stdout})[Symbol.asyncIterator]()
  const {secret}=JSON.parse((await lines.next()).value)
  let chain=Promise.resolve()
  await page.context().route('**/*',async route=>{
    const r=route.request(),url=new URL(r.url())
    if(url.origin!=='https://daybook.invalid')return route.abort()
    // A fulfilled pipe request bypasses browser networking. During the
    // offline control let the engine handle these requests itself.
    if(network?.disconnected)return route.continue()
    const q={method:r.method(),url:url.pathname,body:r.postData(),headers:await r.allHeaders()}
    // Some route implementations omit Cookie. Resolve only this exact origin's browser jar.
    if(!q.headers.cookie)q.headers.cookie=(await page.context().cookies(r.url())).map(c=>c.name+'='+c.value).join('; ')
    chain=chain.then(async()=>{
      cp.stdin.write(JSON.stringify(q)+'\n')
      const data=JSON.parse((await lines.next()).value)
      await route.fulfill({...data,body:Buffer.from(data.body,'base64')})
    })
    await chain
  })
  return secret
}
async function signIn(page:Page,secret:string,login='operator',navigate=true){
  if(navigate)await page.goto('/')
  await page.locator('input[name=login]').fill(login)
  await page.locator('input[name=password]').fill(secret)
  await page.getByRole('button',{name:'Sign in',exact:true}).click()
  await expect(page.locator('.planhead')).toBeVisible()
  if(!bridge && login==='operator'){
    const match=await page.evaluate(async()=> (await (await fetch('/api/me')).json()).id)
    expect(match===process.env.DAYBOOK_OWNER).toBeTruthy()
  }
}

test('fresh account starts in Graphite Teal dark',async({page})=>{
  await signIn(page,await setup(page))
  const root=page.locator('html')
  await expect(root).toHaveAttribute('data-theme','Graphite')
  await expect(root).toHaveAttribute('data-mode','dark')
})
test('persist preferences after a new login and reload',async({page,context})=>{
  const secret=await setup(page)
  await signIn(page,secret)
  const root=page.locator('html')
  const cookies=await context.cookies()
  expect(cookies.length).toBe(1)
  expect(cookies[0]).toMatchObject({secure:true,httpOnly:true,path:'/',sameSite:'Lax'})
  expect(cookies[0].name.startsWith('__Host-daybook-')).toBeTruthy()
  expect(cookies[0].domain).toBe(new URL(page.url()).hostname)
  expect(cookies[0].name).toBe('__Host-daybook-'+(bridge?'dev':process.env.APP_ENV))
  await page.getByRole('button',{name:'Settings',exact:true}).click()
  for(const t of ['Studio','Midnight','Lavender','Ember','Graphite','Lagoon','Studio']){
    await page.getByRole('button',{name:t==='Graphite'?'Graphite Teal':t,exact:true}).click()
    await expect(root).toHaveAttribute('data-theme',t)
  }
  await page.getByRole('button',{name:'light',exact:true}).click()
  await expect(root).toHaveAttribute('data-mode','light')
  await page.emulateMedia({colorScheme:'dark',reducedMotion:'reduce'})
  await page.getByRole('button',{name:'system',exact:true}).click()
  await expect(root).toHaveAttribute('data-mode','dark')
  await page.getByRole('button',{name:'Sign out'}).click()
  await expect(page.locator('input[name=login]')).toBeVisible()
  await signIn(page,secret,'operator',false)
  await expect(root).toHaveAttribute('data-theme','Studio')
  await page.reload()
  await expect(root).toHaveAttribute('data-theme','Studio')
  for(const [width,height] of [[1280,800],[744,1133],[1133,744],[375,760]]){
    await page.setViewportSize({width,height})
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy()
    expect(await page.locator('nav button').evaluateAll(nodes=>nodes.every(n=>n.getBoundingClientRect().height>=44))).toBeTruthy()
  }
  await page.getByRole('button',{name:'Sign out'}).click()
  await expect(page.locator('input[name=login]')).toBeVisible()
  expect(await context.cookies()).toEqual([])
  await page.reload()
  await expect(page.locator('input[name=login]')).toBeVisible()
})
test('admin creates and disables fictional teacher',async({page})=>{
  await signIn(page,await setup(page))
  const user='teacher-'+randomBytes(5).toString('hex')
  await press(page,'Settings');await press(page,'Accounts')
  await page.getByText('Add account').click()
  await page.locator('input[name=login]').fill(user)
  await page.locator('input[name=password]').fill(randomBytes(24).toString('hex'))
  await page.getByText('Create account').click()
  const row=page.locator('.person').filter({hasText:user})
  await expect(row).toContainText('active')
  page.on('dialog',dialog=>dialog.accept())
  await row.getByText('Disable').click()
  await expect(row).toContainText('disabled')
})
test('keyboard and accessibility',async({page})=>{
  await signIn(page,await setup(page))
  await page.keyboard.press('Tab')
  const audit=await new AxeBuilder({page}).withTags(['wcag2a','wcag2aa']).analyze()
  expect(audit.violations.map(v=>[v.id,v.nodes.map(n=>n.target)])).toEqual([])
})
test('each appearance has readable controls, focus and no clipping',async({page})=>{
  await signIn(page,await setup(page))
  await page.getByRole('button',{name:'Settings',exact:true}).click()
  await page.setViewportSize({width:390,height:844})
  await page.keyboard.press('Tab')
  // macOS WebKit may require Option-Tab to include buttons in keyboard traversal.
  if(await page.evaluate(()=>document.activeElement===document.body)) await page.keyboard.press('Alt+Tab')
  expect(await page.evaluate(()=>document.activeElement?.tagName)).toBe('BUTTON')
  for(const m of ['light','dark']){
    await page.getByRole('button',{name:m,exact:true}).click()
    await expect(page.locator('html')).toHaveAttribute('data-mode',m)
    for(const t of ['Studio','Midnight','Lavender','Ember','Graphite','Lagoon']){
      await page.getByRole('button',{name:t==='Graphite'?'Graphite Teal':t,exact:true}).click()
      await expect(page.locator('html')).toHaveAttribute('data-theme',t)
      const issues=await page.evaluate(()=>{
        const lum=(cs:number[])=>cs.map(x=>x/255).map(x=>x<=.04045?x/12.92:((x+.055)/1.055)**2.4).reduce((n,x,i)=>n+x*[.2126,.7152,.0722][i],0)
        const root=getComputedStyle(document.documentElement)
        const toRGB=(v:string)=>[1,3,5].map(i=>parseInt(root.getPropertyValue(v).trim().slice(i,i+2),16))
        const text=lum(toRGB('--text')),surface=lum(toRGB('--surface')),bg=lum(toRGB('--bg'))
        const check=(a:number,b:number)=>(Math.max(a,b)+.05)/(Math.min(a,b)+.05)
        return [document.documentElement.scrollWidth>window.innerWidth,check(text,surface)<4.5,check(text,bg)<4.5,
          Array.from(document.querySelectorAll('.themes button,.modes button')).some(n=>n.getBoundingClientRect().height<44)]
      })
      expect(issues).toEqual([false,false,false,false])
    }
  }
})

// Hold after the real response body was received, so abort alone is insufficient.
async function holdSave(page:Page){
  await page.evaluate(()=>{
    const state=window as any
    const original=Response.prototype.json
    const latch=new Promise<void>(resolve=>state.releaseSave=resolve)
    Response.prototype.json=async function(){
      const data=await original.call(this)
      if(new URL(this.url).pathname==='/api/preferences' && this.ok){
        state.saved=data.theme
        await latch
        state.delivered=true
      }
      return data
    }
  })
  await page.getByRole('button',{name:'Settings',exact:true}).click()
  await page.getByRole('button',{name:'Studio',exact:true}).click()
  await page.waitForFunction(()=>(window as any).saved==='Studio')
}

for(const transition of ['logout','cross-tab','expiry','switch','password']){
  test('reject delayed successful save after '+transition,async({page,context})=>{
    const secret=await setup(page)
    await signIn(page,secret)
    const teacher=randomBytes(24).toString('hex')
    if(transition==='switch'){
      await press(page,'Settings');await press(page,'Accounts')
      await page.getByText('Add account').click()
      await page.locator('input[name=login]').fill('teacher')
      await page.locator('input[name=password]').fill(teacher)
      await page.getByText('Create account').click()
      await expect(page.locator('.person').filter({hasText:'teacher'})).toContainText('active')
    }
    await holdSave(page)
    if(transition==='cross-tab'){
      const second=await context.newPage()
      await second.goto(page.url())
      await second.getByRole('button',{name:'Sign out'}).click()
      await expect(second.locator('input[name=login]')).toBeVisible()
    }else if(transition==='expiry'){
      await context.clearCookies()
      const rejected=page.waitForResponse(r=>r.url().endsWith('/api/accounts') && r.status()===401)
      await page.getByRole('button',{name:'Accounts',exact:true}).click()
      await rejected
    }else if(transition==='password'){
      await page.getByRole('button',{name:'Security',exact:true}).click()
      await page.locator('[name=current]').fill(secret)
      await page.locator('[name=replacement]').fill(teacher)
      await page.getByText('Save and sign out everywhere').click()
    }else{
      await page.getByRole('button',{name:'Sign out'}).click()
    }
    await expect(page.locator('input[name=login]')).toBeVisible()
    if(transition==='switch')await signIn(page,teacher,'teacher',false)
    await page.evaluate(()=>(window as any).releaseSave())
    await page.waitForFunction(()=>(window as any).delivered)
    await page.evaluate(()=>new Promise<void>(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))))
    await expect(page.locator('html')).toHaveAttribute('data-theme','Graphite')
    await expect(page.locator('footer').filter({hasText:'operator'})).toHaveCount(0)
    if(transition==='switch'){
      await expect(page.locator('footer')).toContainText('teacher')
      await expect(page.getByText('Manage access')).toHaveCount(0)
    }else{
      await expect(page.locator('input[name=login]')).toBeVisible()
      await expect(page.locator('.layout')).toHaveCount(0)
      expect(await context.cookies()).toEqual([])
    }
  })
}

test('served browser notices match the locked artwork licence',async({page})=>{
  await setup(page)
  const response=await page.goto('/notices.txt')
  expect(response?.status()).toBe(200)
  const body=await response!.body()
  for(const name of ['lucide-react','react','react-dom','scheduler'])
    expect(body.includes(readFileSync('node_modules/'+name+'/LICENSE'))).toBeTruthy()
  expect(body.equals(readFileSync('dist/notices.txt'))).toBeTruthy()
})

test('same non-loopback host withholds Secure cookies over HTTP',async({page,context:defaultContext,browserName,browser,baseURL})=>{
  if(!bridge)await setup(page)
  // WebKit strips Cookie from intercepted request metadata. For the live
  // HTTP leg require the actual header at the isolated, non-forwarding sink.
  const witness=!bridge && browserName==='webkit'
  const endpoint=baseURL!.replace('https://','http://')
  if(witness)expect(process.env.DAYBOOK_COOKIE_WITNESS).toBe(endpoint)
  const context=witness?await browser.newContext({proxy:{server:endpoint},serviceWorkers:'block'}):defaultContext
  const host='cookie-check.invalid'
  const probe=await context.newPage()
  await probe.route(url=>!witness || url.href!=='http://'+host+'/',route=>{
    const url=route.request().url()
    if(!['https://'+host+'/','http://'+host+'/'].includes(url))return route.abort()
    return route.fulfill({contentType:'text/html',body:'<!doctype html><title>cookie test</title>'})
  })
  await context.addCookies([
    {name:'__Host-sentinel',value:'protected',url:'https://'+host+'/',secure:true,httpOnly:true,sameSite:'Lax'},
    {name:'secure-visible',value:'protected',url:'https://'+host+'/',secure:true,sameSite:'Lax'},
    {name:'control',value:'visible',url:'http://'+host+'/',secure:false,sameSite:'Lax'}
  ])
  for(const protocol of ['https','http']){
    const url=protocol+'://'+host+'/'
    const request=probe.waitForRequest(url)
    const response=await probe.goto(url)
    const outgoing=await request
    expect(outgoing.url()).toBe(url)
    const header=await outgoing.headerValue('cookie')
    if(witness && protocol==='http'){
      expect(response?.status()).toBe(200)
      expect(await response?.text()).toBe('control only')
    }
    if(browserName!=='webkit' || header){
      const sent=(header??'').split(';').map(pair=>pair.trim().split('=')[0]).sort()
      expect(sent).toEqual(protocol==='https'?['__Host-sentinel','control','secure-visible']:['control'])
    }else if(bridge){
      test.info().annotations.push({type:'limitation',description:'WebKit intercepted header unavailable. Live witness required.'})
    }
    expect(probe.url()).toBe(url)
    const names=(await context.cookies(url)).map(c=>c.name)
    expect(names.includes('__Host-sentinel')).toBe(protocol==='https')
    const visible=await probe.evaluate(()=>document.cookie)
    expect(visible).toContain('control=visible')
    expect(visible.includes('secure-visible=')).toBe(protocol==='https')
    expect(visible).not.toContain('__Host-sentinel')
  }
  if(witness)await context.close()
})

test('mismatched preference response cannot change the owner',async({page})=>{
  await signIn(page,await setup(page))
  await page.evaluate(()=>{
    const original=Response.prototype.json
    Response.prototype.json=async function(){
      const result=await original.call(this)
      if(new URL(this.url).pathname==='/api/preferences')result.id='foreign-owner'
      return result
    }
  })
  await page.getByRole('button',{name:'Settings',exact:true}).click()
  await page.getByRole('button',{name:'Studio',exact:true}).click()
  await expect(page.locator('input[name=login]')).toBeVisible()
  await expect(page.locator('.layout')).toHaveCount(0)
})

if(!bridge){
  for(const reason of ['untrusted issuer','wrong IP SAN']){
    test('reject '+reason,async({page,browserName})=>{
      await setup(page)
      if(browserName==='webkit' && (reason==='wrong IP SAN'||reason==='untrusted issuer')){
        await controlledSAN(page,new URL('/',process.env.PUBLIC_ORIGIN!).href,reason==='untrusted issuer')
        return
      }
      // The supervisor independently verifies the exact certificate failure.
      // A refused connection, timeout or HTTP error is not a TLS rejection.
      await expect(page.goto('/')).rejects.toThrow(/CERT_|SEC_ERROR_|SSL_ERROR_|BAD_CERT_DOMAIN|certificate|TLS error/i)
    })
  }

  test('live TLS revocation, history and runner isolation',async({page,context})=>{
    const pw=await setup(page)
    const login=page.waitForResponse(r=>r.url().endsWith('/api/login'))
    await signIn(page,pw)
    const res=await login
    expect(await res.securityDetails()).toBeTruthy()
    const previous=(await context.cookies())[0]
    const authenticated=page.waitForResponse(r=>r.url().endsWith('/api/me'))
    await page.evaluate(()=>fetch('/api/me').then(r=>r.status))
    const profile=await authenticated
    expect(profile.status()).toBe(200)
    const sessionRequest=profile.request()
    const cookie=await sessionRequest.headerValue('cookie')
    expect(cookie?.split(';').some(pair=>pair.trim()===previous.name+'='+previous.value)).toBe(true)
    const expectName='__Host-daybook-'+process.env.APP_ENV
    expect(previous.name).toBe(expectName)
    const rotated=await page.evaluate(async pw=>{
      const response=await fetch('/api/login',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({login:'operator',password:pw})})
      return response.status
    },pw)
    expect(rotated).toBe(200)
    const current=(await context.cookies())[0]
    expect(current.value!==previous.value).toBeTruthy()
    for(const bad of [previous,{...current,name:expectName.endsWith('qa')?'__Host-daybook-dev':'__Host-daybook-qa'}]){
      await context.clearCookies()
      await context.addCookies([bad])
      expect(await page.evaluate(async()=>(await fetch('/api/me')).status)).toBe(401)
    }
    await context.clearCookies()
    await context.addCookies([current])
    await page.reload()
    await expect(page.locator('.planhead')).toBeVisible()
    expect(await page.evaluate(async()=>(await fetch('/api/logout',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'})).status)).toBe(403)
    await page.goto('/notices.txt')
    await page.goBack()
    await expect(page.locator('.planhead')).toBeVisible()
    const logout=page.waitForResponse(r=>r.url().endsWith('/api/logout'))
    await page.getByRole('button',{name:'Sign out'}).click()
    await logoutHeader(await logout)
    await afterLogout(page)
  })

  test('live worker control offline shell logout and built upgrade',async({page,context})=>{
    const pw=await setup(page)
    const dist=process.env.DAYBOOK_CASE_DIST!
    const expected=()=>build(dist).paths
    const inspect=async()=>page.evaluate(async()=>{
      const all=[]
      for(const name of await caches.keys()){
        const cache=await caches.open(name)
        for(const req of await cache.keys()){
          const u=new URL(req.url)
          const r=await cache.match(req)
          if(!r || !r.ok || u.origin!==location.origin || u.search || req.method!=='GET')throw Error('Unexpected cache entry')
          const body=await r.text()
          if(body.includes('"csrf":')||body.includes('"login":"operator"'))throw Error('Private body in cache')
          all.push(u.pathname)
        }
      }
      return all.sort()
    })
    await signIn(page,pw)
    await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true))
    await page.reload()
    await page.waitForFunction(()=>!!navigator.serviceWorker.controller)
    await expect(page.locator('.planhead')).toBeVisible()
    const original=await page.evaluate(()=>caches.keys())
    expect(original).toEqual([build(dist).name])
    await page.evaluate(async()=>{
      for(const path of ['/api/accounts','/api/me','/api/me?test=1','/notices.txt?test=1']){
        if(!(await fetch(path)).ok)throw Error('Unexpected status')
      }
    })
    expect(await inspect()).toEqual(expected())
    await context.setOffline(true)
    try{
      await page.reload()
      await expect(page.locator('input[name=login]')).toBeVisible()
      await expect(page.locator('.layout')).toHaveCount(0)
      expect(await page.evaluate(()=>fetch('/api/me').then(()=>false,()=>true))).toBeTruthy()
    }finally{await context.setOffline(false)}
    await page.reload()
    await expect(page.locator('.planhead')).toBeVisible()
    // Change a static input and run the real build step on the disposable copy only.
    appendFileSync(dist+'/index.html','\n<!-- R1 synthetic upgrade -->\n')
    execFileSync(process.execPath,['scripts/shell.mjs'],{env:{...process.env,DAYBOOK_WORKER_BUILD:dist}})
    await page.evaluate(async()=>{const registration=await navigator.serviceWorker.ready;await registration.update()})
    page=await transition(page,original[0],build(dist))
    expect(await inspect()).toEqual(expected())
    expect(await page.evaluate(async()=> (await (await caches.match('/'))!.text()).includes('R1 synthetic upgrade'))).toBeTruthy()
    await page.getByRole('button',{name:'Sign out'}).click()
    await expect(page.locator('input[name=login]')).toBeVisible()
    const remaining=await inspect()
    expect(remaining.every(p=>expected().includes(p))).toBeTruthy()
    await page.reload()
    await expect(page.locator('.layout')).toHaveCount(0)
    expect(await page.evaluate(async()=>(await fetch('/api/me')).status)).toBe(401)
  })
}

if(!bridge)test('live session reaches server idle expiry during delivery',async({page})=>{
  const pw=await setup(page)
  await signIn(page,pw)
  await holdSave(page)
  // Age only the disposable case's active session. No application test endpoint.
  execFileSync('python',['tests/age_session.py'])
  const expired=page.waitForResponse(r=>r.url().endsWith('/api/accounts') && r.status()===401)
  await page.getByRole('button',{name:'Accounts',exact:true}).click()
  await expired
  await expect(page.locator('input[name=login]')).toBeVisible()
  await page.evaluate(()=>(window as any).releaseSave())
  await page.waitForFunction(()=>(window as any).delivered)
  await expect(page.locator('.layout')).toHaveCount(0)
  expect(await page.evaluate(async()=>(await fetch('/api/me')).status)).toBe(401)
})

async function afterLogout(page:Page){
    await page.goto('/notices.txt')
    await page.goBack()
    await expect(page.locator('input[name=login]')).toBeVisible()
    await expect(page.locator('.layout')).toHaveCount(0)
    expect(await page.context().cookies()).toEqual([])
}

if(bridge && process.env.DAYBOOK_TARGETED==='1'){
  test('targeted downstream logout history and cookie eviction',async({page})=>{
    await signIn(page,await setup(page))
    const logout=page.waitForResponse(r=>r.url().endsWith('/api/logout'))
    await page.getByRole('button',{name:'Sign out'}).click()
    expect((await logout).status()).toBe(200)
    await afterLogout(page)
    expect(await page.evaluate(async()=>(await fetch('/api/me')).status)).toBe(401)
  })
}

// Stage 2 uses the same one-claim live fixture, or the supplemental pipe when selected.
async function capture(page:Page,label:string){
  const root=process.env.STUDIO_SHOTS
  await page.evaluate(()=>window.scrollTo(0,0))
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true)
  expect(await page.locator('.studio button:visible').evaluateAll(nodes=>nodes.every(n=>n.getBoundingClientRect().height>=44))).toBe(true)
  const audit=await new AxeBuilder({page}).include('.studio').withTags(['wcag2a','wcag2aa']).analyze()
  expect(audit.violations.map(v=>[v.id,v.nodes.map(n=>n.target)])).toEqual([])
  if(bridge&&root&&page.context().browser()?.browserType().name()==='chromium')
    await page.screenshot({path:root+'/'+label+'.png',animations:'disabled',fullPage:!label.startsWith('marks-')&&!label.startsWith('planner-')&&label!=='tablet-bell-settings'})
}
async function press(page:Page,label:string){
  await page.getByRole('button',{name:label,exact:true}).click()
}
test('Stage 2 classes roster preview history and archive',async({page})=>{
  await signIn(page,await setup(page))
  await press(page,'Classes')
  await page.setViewportSize({width:1440,height:960})
  for(const [label,subject,group,room,colour] of [
    ['8A · Earth systems','Science','Year 8','Lab 2, Studio 4','Aqua'],
    ['9B · Field studies','Geography','Year 9','North 1','Sage'],
    ['10C · Literature','English','Year 10','Library','Lavender'],
    ['7A · Design lab','Technology','Year 7','Studio 4','Peach'],
    ['11A · Ecology','Biology','Year 11','Lab 2','Sky'],
    ['8D · Visual arts','Art','Year 8','Gallery','Rose']
  ]){
    await press(page,'New class')
    await page.getByLabel('Class name').fill(label)
    await page.getByLabel('Subject').fill(subject)
    await page.getByLabel('Year group').fill(group)
    await page.getByLabel('Rooms ·').fill(room)
    await press(page,colour)
    await press(page,'Save class')
    await expect(page.locator('.classhead')).toContainText(label)
    if(label.startsWith('8A')){
      await press(page,'Import CSV')
      const content='\ufeffFamily,Given,ID\nNorth,Alex,001\nCloud,Quinn,002\nVale,Ari,003\nShore,Zoë,004\nLake,River,005\nDale,Taylor,006'
      await page.locator('input[type=file]').setInputFiles({name:'fictional.csv',mimeType:'text/csv',buffer:Buffer.from(content)})
      await press(page,'Preview roster')
      await expect(page.locator('.match')).toHaveCount(6)
      await press(page,'Import students')
      await expect(page.locator('.student')).toHaveCount(6)
      await page.setViewportSize({width:744,height:1133})
      await capture(page,'tablet-portrait-roster')
      await press(page,'Import CSV')
      await page.locator('.drop').evaluate((target,text)=>{
        const transfer=new DataTransfer()
        transfer.items.add(new File([text],'fictional.csv',{type:'text/csv'}))
        target.dispatchEvent(new DragEvent('drop',{dataTransfer:transfer,bubbles:true,cancelable:true}))
      },content)
      await press(page,'Preview roster')
      await expect(page.getByText('Identifier match')).toHaveCount(6)
      await capture(page,'tablet-import-review')
      await press(page,'Import students')
      await expect(page.locator('.student')).toHaveCount(6)
      await press(page,'Add student')
      await page.getByLabel('First name').fill('Indigo')
      await page.getByLabel('Surname').fill('Fiction')
      await press(page,'Enrol student')
      await press(page,'Edit Fiction, Indigo')
      await page.getByLabel('First name').fill('Sky')
      await press(page,'Save student')
      await expect(page.locator('.student')).toHaveCount(7)
      await press(page,'History')
      await expect(page.getByText('Fiction, Sky')).toBeVisible()
      await page.setViewportSize({width:1440,height:960})
    }
    await press(page,'All classes')
  }
  await capture(page,'desktop-classes')
  await page.getByLabel('Search classes, subjects or rooms').fill('earth')
  await expect(page.locator('.course')).toHaveCount(1)
  await page.locator('.course').click()
  await press(page,'Edit class')
  await page.getByRole('combobox',{name:'Status'}).selectOption('Archived')
  await press(page,'Save class')
  await expect(page.locator('.classhead')).toContainText('Archived')
  await expect(page.locator('.student')).toHaveCount(7)
  await page.reload()
  await press(page,'Classes')
  await press(page,'Archived')
  await expect(page.locator('.course')).toHaveCount(1)
})

test('Stage 2 calendar schedule overrides persist and preview',async({page})=>{
  await signIn(page,await setup(page))
  await press(page,'Settings')
  await press(page,'Calendar')
  await press(page,'Add year')
  for(const [label,date] of [['Year starts','2027-01-01'],['Year ends','2027-12-31'],['Term start','2027-01-25'],['Term end','2027-04-02'],['Week A anchor','2027-01-25']])
    await page.getByLabel(label,{exact:true}).fill(date)
  await page.getByLabel('Year name').fill('2027')
  await press(page,'Add date')
  await page.getByLabel('Date',{exact:true}).fill('2027-02-12')
  await page.getByLabel('Description').fill('Staff learning')
  await page.getByLabel('Rule').selectOption('Pupil-free')
  await press(page,'Add alternative schedule')
  await page.getByLabel('Schedule name').fill('Early finish')
  await press(page,'Early finish Wed')
  await page.getByLabel('Applies in').selectOption('2')
  await page.locator('.alternative').getByLabel('Period end').first().fill('09:45')
  await page.setViewportSize({width:744,height:1133})
  await capture(page,'tablet-bell-settings')
  await press(page,'Preview changes')
  await page.getByLabel('Preview date').fill('2027-02-03')
  await expect(page.locator('.dayinfo')).toContainText('Early finish')
  await press(page,'Save calendar')
  await expect(page.locator('.dayinfo')).toContainText('Early finish')
  await page.reload()
  await press(page,'Settings')
  await press(page,'Calendar')
  await page.getByLabel('Preview date').fill('2027-02-03')
  await expect(page.locator('.dayinfo')).toContainText('09:45')
  for(const [width,height,label] of [[1440,950,'desktop'],[1133,744,'tablet-landscape'],[744,1133,'tablet-portrait']] as const){
    await page.setViewportSize({width,height})
    await capture(page,label+'-calendar')
  }
  await page.locator('.month button').filter({hasText:/^12Off/}).click()
  await expect(page.locator('.dayinfo')).toContainText('Staff learning')
})

test('Stage 2 ambiguity, malformed import and no private state on logout',async({page})=>{
  await signIn(page,await setup(page))
  await press(page,'Classes')
  await press(page,'New class')
  await page.getByLabel('Class name').fill('Synthetic roster')
  await page.getByLabel('Subject').fill('Drama')
  await page.getByLabel('Year group').fill('Year 9')
  await page.locator('input[type=color]').evaluate(node=>{
    const control=node as HTMLInputElement
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value')!.set!.call(control,'#112244')
    control.dispatchEvent(new Event('input',{bubbles:true}))
  })
  await press(page,'Save class')
  await press(page,'Import CSV')
  const upload=async (text:string)=>page.locator('input[type=file]').setInputFiles({
    name:'fictional.csv',mimeType:'text/csv',buffer:Buffer.from(text)})
  await upload('Name,First\nBroken')
  await expect(page.getByRole('alert')).toContainText('Row 2')
  await upload('Last,First\nExample,Zed\nExample,Zed')
  await press(page,'Preview roster')
  await expect(page.getByRole('button',{name:'Import students'})).toBeDisabled()
  await page.getByLabel('Resolve row 2').selectOption('new')
  await page.getByLabel('Resolve row 3').selectOption('skip')
  await press(page,'Import students')
  await expect(page.locator('.student')).toHaveCount(1)
  await press(page,'Sign out')
  await expect(page.locator('input[name=login]')).toBeVisible()
  await expect(page.getByText('Example, Zed')).toHaveCount(0)
  expect(await page.evaluate(()=>[JSON.stringify(localStorage),JSON.stringify(sessionStorage)].join(''))).not.toContain('Zed')
})

// Produce a fresh, short school term relative to the workspace clock in each case.
async function term(page:Page,length:number){
  return page.evaluate(async length=>{
    const csrf=(await (await fetch('/api/me')).json()).csrf
    let s=await (await fetch('/api/studio')).json()
    async function send(op:string,data:object,confirm?:string){
      const response=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify({op,data,revision:s.revision,confirm})})
      if(!response.ok)throw Error(op+' '+response.status)
      return response.json()
    }
    const day=(delta:number)=>new Date(Date.parse(s.today)+delta*86400000).toISOString().slice(0,10)
    const offset=(new Date(s.today).getUTCDay()+6)%7
    const span={start:day(-offset),end:day(35)}
    const periods=[
      ['P1','08:30','09:25'],['P2','09:25','10:20'],['Morning tea','10:20','10:45'],
      ['P3','10:45','11:40'],['P4','11:40','12:35'],['Lunch','12:35','13:15'],['P5','13:15','14:10']
    ].map(([name,start,end])=>({name,start,end,kind:name.startsWith('P')?'Lesson':'Break'}))
    s=await send('calendar',{years:[{...span,name:'Northbank',days:[0,1,2,3,4],anchor:day(-7-offset),length,
      terms:[{name:'Term 1',...span}],periods,exceptions:[],
      alternatives:[{days:[2],cycle:1,name:'Short day',periods:periods.slice(0,5)}]}]})
    for(const [name,colour] of [['8A Science','#D5EAE9'],['9B Geography','#E6DFF0'],['7D Design','#F5E1D0'],['10C Biology','#DDE9D9']])
      s=await send('class',{name,subject:'Science',year:'Junior',status:'Active',rooms:['Lab 1','Lab 2'],colour})
    const y=s.calendar.years[0]
    const slots=[]
    for(let cycle=1;cycle<=length;cycle++)for(let weekday=0;weekday<5;weekday++){
      const bells=weekday===2&&cycle===1?y.alternatives[0]:y
      for(const [i,p] of bells.periods.entries()){
        if(p.kind==='Break'||i===6&&weekday===4)continue
        const cell={cycle,weekday,period:p.id}
        const activity=['Meeting','Duty','Non-contact','Other','Meeting'][weekday]
        slots.push(i===3?{...cell,kind:activity,label:['Team review','Courtyard','Preparation','Library','Year meeting'][weekday]}:
          {...cell,kind:'Class',course:s.classes[(weekday+i+cycle)%4].id,room:s.rooms[weekday%2].id})
      }
    }
    const data={year:y.id,slots}
    const review=await send('timetable',data)
    s=await send('timetable',data,review.review.ticket)
    return {day:day(7-offset),room:s.rooms[1].id,course:slots.find(x=>x.cycle===(length===1?1:2)&&x.weekday===0).course}
  },length)
}
test('Stage 3 single week without selector and dated room route',async({page})=>{
  await signIn(page,await setup(page))
  const f=await term(page,1)
  await press(page,'Timetable')
  await expect(page.locator('.column')).toHaveCount(5)
  await expect(page.getByLabel('Cycle week')).toHaveCount(0)
  await expect(page.locator('.column').nth(2).locator('.lesson')).toHaveCount(4)
  await press(page,'Planner')
  await page.getByLabel('View date').fill(f.day)
  await expect(page.locator('.planhead h1')).toContainText('Monday')
  await page.locator('button.event').first().click()
  await page.getByLabel('Lesson room').selectOption(f.room)
  await press(page,'Save this date')
  await expect(page.locator('button.event').first()).toContainText('Lab 2')
  await page.locator('button.event').first().click()
  await press(page,'Seating · Lab 2')
  await expect(page.locator('[data-room]')).toHaveAttribute('data-room',f.room)
  await expect(page.locator('[data-course]')).toHaveAttribute('data-course',f.course)
  await press(page,'Timetable')
  await page.locator('.lesson').first().click()
  await press(page,'Open class')
  await expect(page.locator('.studio')).toContainText('From timetable · Lab 1')
})
test('Stage 3 edit, copy, conflict, swap, move, clear and undo',async({page})=>{
  await signIn(page,await setup(page))
  await term(page,2)
  await press(page,'Timetable')
  const cycle=page.getByLabel('Cycle week')
  await expect(cycle).toHaveValue('2')
  await press(page,'Edit timetable')
  const first=page.locator('.lesson').first(),last=page.locator('.lesson').last()
  await first.focus()
  await page.keyboard.press('Enter')
  await press(page,'Copy')
  await cycle.selectOption('1')
  await first.click()
  await expect(page.getByRole('alert')).toContainText('occupied')
  await last.click()
  await expect(last).toContainText('Lab 1')
  await last.click()
  await press(page,'Swap')
  await page.locator('.column').nth(1).locator('.lesson').first().click()
  await expect(last).toContainText('Lab 2')
  await last.click()
  await press(page,'Clear')
  await first.click()
  await press(page,'Move')
  await last.click()
  await expect(first).toContainText('Add entry')
  await press(page,'Undo')
  await expect(first).toContainText('Lab 1')
  await last.click()
  await page.getByLabel('Entry type').selectOption('Meeting')
  await page.getByLabel('Activity name').fill('Faculty forum')
  await press(page,'Apply entry')
  await press(page,'Preview changes')
  await press(page,'Go back')
  await expect(last).toContainText('Faculty forum')
  await press(page,'Preview changes')
  await press(page,'Confirm and save')
  await expect(page.getByRole('button',{name:'Edit timetable'})).toBeVisible()
  await page.reload()
  await press(page,'Timetable')
  await cycle.selectOption('1')
  await expect(last).toContainText('Faculty forum')
})
test('Stage 3 one selected week, themes, print and tablet layouts',async({page,browserName})=>{
  test.setTimeout(90000)
  await signIn(page,await setup(page))
  await term(page,3)
  await press(page,'Timetable')
  const cycle=page.getByLabel('Cycle week')
  await expect(cycle).toHaveValue('2')
  for(const n of ['3','2','1']){
    await cycle.selectOption(n)
    await expect(page.locator('.weekgrid')).toHaveCount(1)
    await expect(page.locator('.weekgrid')).toHaveAttribute('aria-label','Week '+['','A','B','C'][+n])
    await expect(page.locator('.column')).toHaveCount(5)
  }
  await press(page,'Current week')
  await expect(cycle).toHaveValue('2')
  for(const [width,height,label] of [[1440,1000,'desktop'],[744,1133,'portrait'],[1133,744,'landscape']] as const){
    await page.setViewportSize({width,height})
    expect(await page.locator('.column:first-child .lesson').evaluateAll(nodes=>new Set(nodes.map(n=>getComputedStyle(n).backgroundColor)).size)).toBeGreaterThan(2)
    await capture(page,label+'-view')
    await press(page,'Edit timetable')
    await page.locator('.lesson').first().click()
    await expect(page.locator('dialog')).toBeVisible()
    await capture(page,label+'-edit')
    await page.keyboard.press('Escape')
    await press(page,'Discard')
  }
  await page.emulateMedia({media:'print'})
  await expect(page.locator('aside')).toBeHidden()
  await expect(page.locator('.weekgrid')).toHaveCSS('overflow','visible')
  if(browserName==='chromium'){
    const pdf=await page.pdf({preferCSSPageSize:true})
    expect(pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)).toHaveLength(1)
  }
  await page.emulateMedia({media:'screen'})
  for(const theme of ['Studio','Graphite','Midnight','Ember','Lavender','Lagoon']){
    await press(page,'Settings')
    await press(page,theme==='Graphite'?'Graphite Teal':theme)
    await expect(page.locator('html')).toHaveAttribute('data-theme',theme)
    await press(page,'Timetable')
    await expect(page.locator('.lesson').first()).toBeVisible()
  }
})
test.describe('Stage 3 touch editing',()=>{
  test.use({hasTouch:true,viewport:{width:744,height:1133}})
  test('recoverable save failure keeps pending changes',async({page})=>{
    await signIn(page,await setup(page))
    await term(page,2)
    await page.getByRole('button',{name:'Timetable',exact:true}).tap()
    await page.getByRole('button',{name:'Edit timetable'}).tap()
    await page.locator('.lesson').first().tap()
    await page.getByRole('button',{name:'Clear',exact:true}).tap()
    await press(page,'Preview changes')
    await page.route('**/api/studio',route=>route.fulfill({status:503,json:{detail:'Synthetic write failure'}}),{times:1})
    await press(page,'Accept retirements and save')
    await expect(page.getByRole('alert')).toContainText('Synthetic write failure')
    await expect(page.locator('.lesson').first()).toContainText('Add entry')
    await expect(page.locator('.toolbar')).toContainText('Unsaved changes')
    await press(page,'Preview changes')
    await press(page,'Accept retirements and save')
    await expect(page.locator('.lesson').first()).toContainText('Unassigned')
  })
})

async function saved(page:Page){
  await expect(page.locator('.savebar [role=status]')).toHaveText('Saved')
}
async function planned(page:Page){
  await signIn(page,await setup(page))
  await saved(page)
  const f=await term(page,1)
  await press(page,'Timetable')
  await expect(page.locator('.column')).toHaveCount(5)
  await press(page,'Planner')
  await saved(page)
  await page.getByLabel('View date').fill(f.day)
  await expect(page.locator('.session')).toHaveCount(5)
  return f.day
}
test('Stage 4 dated writing, completion, copy and explicit overwrite, search',async({page})=>{
  const day=await planned(page)
  const first=page.locator('.session').first(),notes=first.locator('textarea')
  await notes.fill('**Fieldwork** <script>example</script>')
  await saved(page)
  await first.getByRole('checkbox').check()
  await saved(page)
  await page.locator('.general textarea').fill('Collect materials')
  await saved(page)
  await press(page,'Next')
  await notes.fill('Keep this until confirmed')
  await saved(page)
  await press(page,'Previous')
  await expect(first.getByRole('checkbox')).toBeChecked()
  await expect(page.locator('.general textarea')).toHaveValue('Collect materials')
  await press(page,'Copy or move')
  await page.getByLabel('Destination lesson').selectOption({index:1})
  const question=page.waitForEvent('dialog').then(async d=>{await d.dismiss();return d.message()})
  await press(page,'Move')
  expect(await question).toContain('Overwrite')
  page.once('dialog',d=>d.accept())
  await press(page,'Copy')
  await expect(page.getByLabel('Destination lesson')).toHaveCount(0)
  await expect(notes).toHaveValue(/Fieldwork/)
  await press(page,'Find lesson notes')
  await page.getByLabel('Search notes').fill('fieldwork')
  await press(page,'Search')
  await expect(page.locator('.matchnote')).toHaveCount(2)
  await page.locator('.matchnote').first().click()
  await expect(page.getByLabel('View date')).not.toHaveValue(day)
  await expect(notes).toHaveValue(/Fieldwork/)
  await expect(page.locator('.session script')).toHaveCount(0)
  await press(page,'Today')
  await expect(page.getByLabel('View date')).not.toHaveValue(day)
})
test('Stage 4 shared calendar week, panel preferences, history and task controls',async({page})=>{
  await signIn(page,await setup(page))
  await saved(page)
  await expect(page.locator('nav button')).toHaveText(['Planner','Timetable','Classes','Markbooks','Seating plans','Settings'])
  expect(await page.getByLabel('View date').inputValue()).toBe(await page.evaluate(async()=>(await (await fetch('/api/studio')).json()).today))
  await expect(page.locator('nav [aria-current]')).toHaveAttribute('aria-label','Planner')
  await page.getByLabel('New task').fill('Collect maps')
  await press(page,'Add task')
  await expect(page.locator('.taskline')).toHaveCount(1)
  const pad=page.getByLabel('Weekly scratchpad')
  await pad.fill('Private reminder')
  await saved(page)
  await press(page,'Copy forward')
  page.once('dialog',d=>d.accept())
  await press(page,'Copy')
  await expect(page.getByLabel('Destination date')).toHaveCount(0)
  await press(page,'Week')
  await press(page,'Next')
  await expect(pad).toHaveValue('Private reminder')
  await expect(page.locator('.taskline')).toHaveCount(0)
  await press(page,'Previous')
  await expect(page.locator('.taskline')).toHaveCount(1)
  await press(page,'Tasks')
  await press(page,'Timetable')
  await press(page,'Show weekly panel')
  await expect(pad).toHaveValue('Private reminder')
  await page.locator('.taskline input').click()
  await expect(page.locator('.taskline')).toContainText('Completed')
  await press(page,'Planner')
  await expect(page.locator('.taskline')).toBeHidden()
  await press(page,'Tasks')
  await expect(page.locator('.taskline input')).toBeChecked()
  await press(page,'Hide weekly panel')
  await press(page,'Timetable')
  await expect(pad).toBeVisible()
  await press(page,'Planner')
  await expect(pad).toBeHidden()
  expect(await page.evaluate(()=>JSON.stringify([localStorage,sessionStorage]))).not.toMatch(/Private reminder|Collect maps/)
})
test('Stage 4 failed writes and competing versions keep pending edits',async({page})=>{
  await signIn(page,await setup(page))
  await saved(page)
  const area=page.locator('.general textarea')
  await page.route('**/api/studio',r=>r.fulfill({status:503,json:{detail:'Unavailable'}}),{times:1})
  await area.fill('Pending text')
  await expect(page.locator('.savebar [role=alert]')).toBeVisible()
  await press(page,'Classes')
  await expect(area).toHaveValue('Pending text')
  await press(page,'Retry save')
  await saved(page)
  await term(page,1)
  await area.fill('Still editing')
  await press(page,'Review latest')
  await expect(page.locator('.excerpt').first()).toContainText('Still editing')
  page.once('dialog',d=>d.accept())
  await press(page,'Use my drafts')
  await saved(page)
  await press(page,'Next')
  await press(page,'Previous')
  await expect(area).toHaveValue('Still editing')
})
test.describe('Stage 4 tablet',()=>{
  test.use({hasTouch:true})
  test('Stage 4 native notes, accessible panel, six themes and print',async({page,browserName})=>{
    test.setTimeout(100000)
    const day=await planned(page)
    await page.getByLabel('New task').fill('Reserve the science lab')
    await press(page,'Add task')
    await expect(page.locator('.taskline')).toHaveCount(1)
    await page.getByLabel('Weekly scratchpad').fill('Team meeting · Thursday\nCompare fieldwork journals and choose two examples.')
    await saved(page)
    const area=page.locator('.session textarea').first()
    await area.tap()
    await area.fill('How does water shape a landscape?\n• Compare two aerial photos in pairs.\n• Sketch the river bend and label signs of erosion.')
    await saved(page)
    await page.locator('.session textarea').nth(1).fill('Set up the demonstration before the group arrives.\nFinish with a two-minute reflection.')
    await saved(page)
    await area.focus()
    await page.keyboard.press('Tab')
    if(browserName==='webkit'&&process.platform==='darwin'&&!await page.getByLabel('Bold').first().evaluate(el=>el===document.activeElement)){
      await area.focus()
      await page.keyboard.press('Alt+Tab')
    }
    await expect(page.getByLabel('Bold').first()).toBeFocused()
    await page.locator('.planhead h1').click()
    for(const [label,width,height] of [['desktop',1440,960],['landscape',1133,744],['portrait',744,1133]] as const){
      await page.setViewportSize({width,height})
      for(const mode of ['Day','Week']){
        await press(page,mode)
        await expect(page.locator('.daypage')).toHaveCount(mode==='Day'?1:7)
        await expect(area).toHaveValue(/landscape/)
        if(mode==='Week'){
          const headings=page.locator('.daypage h2')
          expect(await headings.nth(1).evaluate(el=>el.getBoundingClientRect().top)).toBe(
            await headings.first().evaluate(el=>el.getBoundingClientRect().top))
        }
        await capture(page,'planner-'+label+'-'+mode)
        await page.emulateMedia({media:'print'})
        await expect(page.locator('.session .paper').first()).toBeVisible()
        await expect(area).toBeHidden()
        await expect(page.locator('.side')).toBeHidden()
        if(browserName==='chromium'&&label==='desktop')expect((await page.pdf()).length).toBeGreaterThan(1000)
        await page.emulateMedia({media:'screen'})
      }
    }
    await press(page,'Day')
    await page.getByRole('button',{name:'Scratchpad',exact:true}).tap()
    await capture(page,'planner-collapsed')
    await press(page,'Hide weekly panel')
    await capture(page,'planner-hidden')
    for(const theme of ['Studio','Graphite','Midnight','Ember','Lavender','Lagoon']){
      await press(page,'Settings')
      await press(page,theme==='Graphite'?'Graphite Teal':theme)
      await expect(page.locator('html')).toHaveAttribute('data-theme',theme)
      await press(page,'Planner')
      await saved(page)
      await page.getByLabel('View date').fill(day)
      await expect(area).toHaveValue(/landscape/)
    }
  })
})

test('Stage 4 scratchpad retry and account-specific panel flags',async({page})=>{
  const secret=await setup(page)
  await signIn(page,secret)
  await saved(page)
  const pad=page.getByLabel('Weekly scratchpad')
  await page.route('**/api/studio',r=>r.fulfill({status:503,json:{detail:'Unavailable'}}),{times:1})
  await pad.fill('Check microscope slides')
  await expect(page.locator('.savebar [role=alert]')).toBeVisible()
  await press(page,'Next')
  await press(page,'Scratchpad')
  await press(page,'Scratchpad')
  await expect(pad).toHaveValue('Check microscope slides')
  await press(page,'Retry save')
  await saved(page)
  await press(page,'Hide weekly panel')
  const password=randomBytes(24).toString('hex')
  await press(page,'Settings')
  await press(page,'Accounts')
  await page.getByText('Add account').click()
  await page.locator('input[name=login]').fill('teacher')
  await page.locator('input[name=password]').fill(password)
  await page.getByText('Create account').click()
  await expect(page.locator('.person').filter({hasText:'teacher'})).toContainText('active')
  await press(page,'Sign out')
  await signIn(page,password,'teacher',false)
  await expect(pad).toHaveValue('')
  await press(page,'Sign out')
  await signIn(page,secret,'operator',false)
  await press(page,'Show weekly panel')
  await expect(pad).toHaveValue('Check microscope slides')
})
test('Stage 4 task order, edit, removal and independent calendar selection',async({page})=>{
  await signIn(page,await setup(page))
  await saved(page)
  for(const body of ['Set up','Review']){
    await page.getByLabel('New task').fill(body)
    await press(page,'Add task')
    await saved(page)
  }
  await press(page,'Options for Review')
  await press(page,'Move task up')
  await expect(page.locator('.taskline').first()).toContainText('Review')
  await press(page,'Options for Review')
  await press(page,'Edit')
  await page.getByLabel('Edit task').fill('Review results')
  await press(page,'Save task')
  await saved(page)
  await press(page,'Timetable')
  await press(page,'Show weekly panel')
  await expect(page.locator('.taskline').first()).toContainText('Review results')
  await press(page,'Options for Set up')
  page.once('dialog',d=>d.accept())
  await press(page,'Delete')
  await expect(page.locator('.taskline')).toHaveCount(1)
  await page.getByText('Removed tasks').click()
  await expect(page.locator('.panel details')).toContainText('Set up')
  const date=page.getByLabel('Week containing'),current=await date.inputValue()
  await date.fill(new Date(Date.parse(current)+604800000).toISOString().slice(0,10))
  await expect(page.locator('.taskline')).toHaveCount(0)
  await date.fill(current)
  await expect(page.locator('.taskline')).toHaveCount(1)
})

// R1-H1, adapted from independent natural.spec.ts and weekly.spec.ts.
// Preserve the native hint. Interrupt the context only after a real write.
test('Stage 4 R1 reachable editor and interrupted requests',async({page,context})=>{
  expect(readFileSync('web/Planner.tsx','utf8')).not.toMatch(/\bonLine\b/)
  const network={disconnected:false}
  await signIn(page,await setup(page,network))
  await saved(page)
  const hint=await page.evaluate(()=>navigator.onLine)
  console.log('Natural browser online hint',hint)
  if(process.env.REQUIRE_FALSE_HINT==='1')expect(hint).toBe(false)
  for(const [label,area] of [['daily',page.locator('.general textarea')],['weekly',page.getByLabel('Weekly scratchpad')]] as const){
    const weekly=label==='weekly'
    if(weekly){
      if(!bridge){
        await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true))
        await page.waitForFunction(()=>!!navigator.serviceWorker.controller)
      }
      await press(page,'Timetable')
      await press(page,'Show weekly panel')
      await saved(page)
    }
    await expect(area).toBeEnabled()
    const matches=(request:Request,text:string)=>{
      if(request.method()!=='POST'||request.url()!==new URL('/api/studio',page.url()).href)return false
      const body=request.postDataJSON()
      const edit=body?.data?.edits?.[0]
      return body?.op==='write'&&edit?.kind===(weekly?'pad':'day')&&edit.body===text
    }
    const initial='Reachable '+label, draft='Retain '+label
    const ok=page.waitForResponse(r=>matches(r.request(),initial))
    await area.fill(initial)
    expect((await ok).status()).toBe(200)
    await saved(page)
    await context.setOffline(true)
    try{
      network.disconnected=true
      expect(await page.evaluate(()=>fetch('/api/me',{cache:'no-store'}).then(()=>false,()=>true))).toBe(true)
      const [failed]=await Promise.all([
        page.waitForEvent('requestfailed',{predicate:r=>matches(r,draft),timeout:6000}),
        area.fill(draft)
      ])
      expect(failed.failure()?.errorText).toBeTruthy()
      expect(await failed.response()).toBeNull()
      console.log(label,'offline probe rejected, matching write failed without response')
      await expect(page.locator('.savebar [role=alert]')).toContainText('Check your connection')
      await expect(page.locator('.savebar [role=status]')).toHaveText('Unsaved changes')
      await expect(area).toHaveValue(draft)
      await press(page,weekly?'Planner':'Classes')
      await expect(page.locator(weekly?'.recurring':'.planhead')).toBeVisible()
      await expect(area).toHaveValue(draft)
      expect(await page.evaluate(()=>!window.dispatchEvent(new Event('beforeunload',{cancelable:true})))).toBe(true)
    }finally{
      network.disconnected=false
      await context.setOffline(false)
    }
    const recovered=page.waitForResponse(r=>matches(r.request(),draft))
    await press(page,'Retry save')
    expect((await recovered).status()).toBe(200)
    await saved(page)
    await expect(page.locator('.savebar [role=alert]')).toHaveCount(0)
    if(!bridge)await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true))
    await page.reload()
    await saved(page)
    await expect(page.locator('.planhead')).toBeVisible()
    await expect(area).toHaveValue(draft)
    console.log(label,'draft and navigation protected, retry 200, Planner reload persisted')
  }
})

// Hold parsed, successful server acknowledgements before the application
// sees them. Avoid route.fetch and any second HTTP client or TLS context.
test('Stage 4 R1 delayed acknowledgement, pending navigation and revoked session',async({page,context})=>{
  const day=await planned(page)
  const area=page.locator('.session textarea').first()
  async function hold(body:string){
    await page.evaluate(body=>{
      const original=Response.prototype.json, w=window as any
      w.held=false; w.delivered=false
      Response.prototype.json=async function(){
        const data=await original.call(this)
        if(this.status===200&&new URL(this.url).pathname==='/api/studio'&&data?.plan?.notes?.some((n:any)=>n.body===body)){
          Response.prototype.json=original
          w.held=true
          await new Promise(resolve=>w.releaseWrite=resolve)
          w.delivered=true
        }
        return data
      }
    },body)
    await area.fill(body)
    await expect.poll(()=>page.evaluate(()=>(window as any).held),{message:'Committed write reached response reader',timeout:10000}).toBe(true)
    await expect(page.locator('.savebar [role=status]')).toHaveText('Saving…')
  }
  async function release(){
    await page.evaluate(()=>(window as any).releaseWrite())
    await expect.poll(()=>page.evaluate(()=>(window as any).delivered)).toBe(true)
  }
  await hold('First revision')
  for(const value of ['New','Newer','Newest survives'])await area.fill(value)
  await press(page,'Next')
  await expect(page.getByLabel('View date')).toHaveValue(day)
  expect(await page.evaluate(()=>!window.dispatchEvent(new Event('beforeunload',{cancelable:true})))).toBe(true)
  await release()
  await saved(page)
  await expect(area).toHaveValue('Newest survives')
  await page.reload()
  await saved(page)
  await page.getByLabel('View date').fill(day)
  await expect(area).toHaveValue('Newest survives')
  await hold('Logout acknowledgement')
  const cookies=await context.cookies()
  const proof=await page.evaluate(async()=>({csrf:(await (await fetch('/api/me')).json()).csrf,
    revision:(await (await fetch('/api/studio')).json()).revision}))
  page.once('dialog',d=>d.accept())
  await press(page,'Sign out')
  await expect(page.locator('[name=login]')).toBeVisible()
  await release()
  await expect(page.locator('.layout')).toHaveCount(0)
  await expect(page.locator('body')).not.toContainText('Logout acknowledgement')
  // Replay only the disposable test session through the same origin.
  await context.addCookies(cookies)
  try{
    const status=await page.evaluate(async({csrf,revision,day})=>(await fetch('/api/studio',{method:'POST',
      headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body:JSON.stringify({op:'write',revision,data:{day,edits:[{kind:'day',target:day,body:'Rejected'}]}})})).status,{...proof,day})
    expect(status).toBe(401)
  }finally{await context.clearCookies()}
  await expect(page.locator('[name=login]')).toBeVisible()
})
test('Stage 4 R1 long native note, keyboard formatting and pagination',async({page,browserName})=>{
  await planned(page)
  const area=page.locator('.session textarea').first()
  const body=Array.from({length:250},(_,i)=>'Lesson line '+String(i+1).padStart(3,'0')+' · Éarth').join('\n')
  await area.fill(body)
  await saved(page)
  // fill can leave the caret at the end without scrolling on WebKit.
  expect(await area.evaluate((el:HTMLTextAreaElement)=>{
    el.focus();el.setSelectionRange(0,0);el.scrollTop=0
    return [document.activeElement===el,el.selectionStart,el.selectionEnd,el.scrollTop,el.scrollHeight>el.clientHeight]
  })).toEqual([true,0,0,0,true])
  const macWebKit=browserName==='webkit'&&process.platform==='darwin'
  await page.keyboard.press(process.platform==='darwin'?'Meta+ArrowDown':'Control+End')
  await expect.poll(()=>area.evaluate((el:HTMLTextAreaElement)=>el.selectionEnd)).toBe(body.length)
  await expect.poll(()=>area.evaluate(el=>el.scrollTop)).toBeGreaterThan(0)
  await page.keyboard.press('Tab')
  const bold=page.getByLabel('Bold',{exact:true}).first()
  if(macWebKit&&!await bold.evaluate(el=>el===document.activeElement)){
    await area.focus()
    await page.keyboard.press('Alt+Tab')
  }
  await expect(bold).toBeFocused()
  await expect(area).toHaveValue(body)
  for(const mode of ['Day','Week']){
    await press(page,mode)
    await page.emulateMedia({media:'print'})
    const paper=page.locator('.session .paper').first()
    await expect(paper).toBeVisible()
    expect(await paper.textContent()).toBe(body)
    if(browserName==='chromium'){
      const pdf=await page.pdf({preferCSSPageSize:true})
      if(bridge&&process.env.STUDIO_SHOTS)writeFileSync(process.env.STUDIO_SHOTS+'/long-'+mode+'.pdf',pdf)
    }
    await page.emulateMedia({media:'screen'})
  }
})
test('Stage 4 R1 portrait reading order and panel shortcuts',async({page,browserName})=>{
  await planned(page)
  await page.getByLabel('New task').fill('Prepare observation sheets')
  await press(page,'Add task')
  await saved(page)
  await page.getByLabel('Weekly scratchpad').fill('Compare observations on Friday.')
  await saved(page)
  await page.locator('.session textarea').first().fill('Compare two samples.\nRecord differences in shape and colour.')
  await saved(page)
  for(const [width,height] of [[1440,960],[1133,744],[744,1133],[600,960]]){
    await page.setViewportSize({width,height})
    for(const mode of ['Day','Week']){
      await press(page,mode)
      await expect(page.locator('.daypage')).toHaveCount(mode==='Day'?1:7)
      await page.evaluate(()=>window.scrollTo(0,0))
      const m=await page.evaluate(()=>{
        const rect=(s:string)=>document.querySelector(s)!.getBoundingClientRect()
        const main=rect('.workbody'),side=rect('.side'),tasks=rect('.panel'),pad=rect('.panel:last-child')
        return {mainEnd:main.bottom,sideStart:side.top,tasksEnd:tasks.bottom,padStart:pad.top,
          full:main.width===rect('.workspace').width&&tasks.width===pad.width&&tasks.left===pad.left,
          right:side.left>=main.right,overflow:document.documentElement.scrollWidth>innerWidth,
          small:[...document.querySelectorAll('.planning button,.session label.inline')].filter(el=>{
            const {width,height}=el.getBoundingClientRect()
            return width&&height&&(width<44||height<44)
          }).length}
      })
      console.log(browserName,width,height,mode,JSON.stringify(m))
      expect(m.overflow).toBe(false)
      expect(m.small).toBe(0)
      expect(m.padStart).toBeGreaterThanOrEqual(m.tasksEnd)
      if(width>height){expect(m.right).toBe(true);continue}
      expect(m.full).toBe(true)
      expect(m.sideStart).toBeGreaterThanOrEqual(m.mainEnd)
      async function shot(label:string){
        if(bridge&&browserName==='chromium'&&process.env.STUDIO_SHOTS)
          await page.screenshot({path:process.env.STUDIO_SHOTS+'/planner-'+width+'-'+mode+'-'+label+'.png',animations:'disabled'})
      }
      await shot('first')
      const jump=page.getByRole('button',{name:'Go to weekly panel'})
      await jump.focus()
      await page.keyboard.press('Enter')
      await expect(page.locator('.side')).toBeFocused()
      await expect(page.getByRole('button',{name:'Tasks',exact:true})).toBeInViewport()
      await shot('panel')
      await press(page,'Tasks')
      await expect(page.getByLabel('New task')).toBeHidden()
      await expect(page.getByLabel('Weekly scratchpad')).toBeVisible()
      await press(page,'Tasks')
      await press(page,'Scratchpad')
      await expect(page.getByLabel('Weekly scratchpad')).toBeHidden()
      await expect(page.getByLabel('New task')).toBeVisible()
      await press(page,'Scratchpad')
      await press(page,'Back to toolbar')
      await expect(page.locator('.switcher')).toBeFocused()
      await expect(page.locator('.switcher')).toBeInViewport()
    }
  }
})

async function markbook(page:Page,boundary=false){
  await signIn(page,await setup(page))
  await saved(page)
  await page.evaluate(async(boundary)=>{
    const csrf=(await (await fetch('/api/me')).json()).csrf
    let s=await (await fetch('/api/studio')).json()
    async function send(op:string,data:object){
      const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify({op,data,revision:s.revision})})
      if(!r.ok)throw Error(op+' '+r.status+' '+(await r.text()).slice(0,100))
      s=await r.json()
    }
    const start='2027-01-25',end='2027-06-24'
    await send('calendar',{years:[{start,end,name:'2027',days:[0,1,2,3,4],anchor:start,length:2,terms:[
      {name:'Term 1',start,end:'2027-03-31'},{name:'Term 2',start:'2027-04-12',end}],
      periods:[{name:'P1',start:'08:30',end:'09:30',kind:'Lesson'}],exceptions:[]}]})
    await send('class',{name:'8A Science',subject:'Science',year:'8',status:'Active',rooms:['Lab 1'],colour:'#D5EAE9'})
    const course=s.changed,y=s.calendar.years[0],scope={course,year:y.id}
    for(const [i,name] of ['Eden Bell','Kai Chen','Lou Finch','Ali Gray','Pip Hill','Leo Moss','Sam North','Kit Reed','Isla Snow','Zoe Vale','Bea West','Finn Young'].entries()){
      const [first,surname]=name.split(' ')
      await send('student',{course,first,surname,identifier:String(101+i).padStart(5,'0'),day:start})
    }
    const scale=['A','B','C','D','E'].map((grade,i)=>({grade,floor:['85','70','55','40','0'][i]}))
    for(const [i,name] of ['Field study','Lab skills','Research','Quiz','Practical','Exam'].entries())
      await send('assessment',{...scope,name,term:y.terms[+(i===5)].id,scale,source:0,fields:[
        {name:'Score',kind:'Marks',maximum:boundary&&!i?'0.000003':'20'},...(!i?[{name:'Criterion',kind:'Criterion'},{name:'Rate',kind:'Auto %'},{name:'Level',kind:'Auto grade'},{name:'Comment',kind:'Text'}]:[])]})
    const cells=s.book.rows.flatMap((r:any,i:number)=>s.book.groups.flatMap((g:any,j:number)=>g.fields.flatMap((f:any,k:number)=>
      [2,3].includes(k)?[]:[{row:r.id,field:f.id,value:k===1?['A','B','C'][i%3]:k===4?['Detailed','Clear','Developing'][i%3]:boundary&&!j?'-9999999.999998':i===j+2?':E':String(8+(i*7+j*3+9)%13)}])))
    await send('marks',{...scope,cells})
  },boundary)
  await press(page,'Markbooks')
  await expect(page.locator('[data-cell="0-0"]')).toHaveValue(boundary?'≈-10000000':'17')
}
test('Stage 5 keyboard, atomic paste, retry, undo and columns',async({page})=>{
  await markbook(page)
  const raw=page.locator('[data-cell="0-0"]'),status=page.locator('.marks [role=status]')
  await raw.press('Enter')
  await expect(page.locator('[data-cell="1-0"]')).toBeFocused()
  const paste=(text:string)=>raw.evaluate((el,text)=>{
    const data=new DataTransfer()
    data.setData('text/plain',text)
    // Firefox may discard the constructor's DataTransfer. Require the exact test payload.
    const event=new Event('paste',{bubbles:true,cancelable:true})
    Object.defineProperty(event,'clipboardData',{value:data})
    if(data.getData('text/plain')!==text||el.dispatchEvent(event))throw Error('Range paste not intercepted')
  },text)
  await paste('18\tB\n200\tA')
  await expect(page.locator('.marks [role=alert]')).toBeVisible()
  await expect(raw).toHaveValue('17')
  await paste('18\tB\n19\tA')
  await expect(page.getByText('Apply paste')).toBeVisible()
  await expect(raw).toHaveValue('17')
  await press(page,'Apply paste')
  await expect(raw).toHaveValue('18')
  await expect(page.locator('[data-cell="1-0"]')).toHaveValue('19')
  await press(page,'Undo')
  await expect(raw).toHaveValue('17')
  await page.route('**/api/studio',route=>route.fulfill({status:503,json:{detail:'Unavailable'}}),{times:1})
  await raw.fill('12')
  await expect(page.getByText('Retry save')).toBeVisible()
  await expect(raw).toHaveValue('12')
  await press(page,'Retry save')
  await expect(status).toHaveText('Saved')
  await press(page,'Columns')
  await page.getByRole('button',{name:'Archive',exact:true}).first().click()
  await press(page,'Restore')
  await expect(raw).toHaveValue('12')
  await press(page,'Columns')
  await press(page,'Assessment')
  await page.getByLabel('Assessment name').fill('Oral')
  await press(page,'Save assessment')
  await expect(page.getByText('Oral',{exact:true})).toBeVisible()
})
test('Stage 5 grouped grid, reporting, snapshots and responsive themes',async({page,browserName})=>{
  test.setTimeout(90000)
  await markbook(page)
  for(const [width,height] of [[1440,960],[1133,744],[744,1133]]){
    await page.setViewportSize({width,height})
    await capture(page,'marks-grid-'+width)
    const grid=page.locator('.gradegrid')
    const left=await grid.locator('tbody th').first().evaluate(n=>n.getBoundingClientRect().left)
    await grid.evaluate(n=>n.scrollLeft=n.scrollWidth)
    expect(await grid.locator('tbody th').first().evaluate(n=>n.getBoundingClientRect().left)).toBeCloseTo(left,0)
    await grid.evaluate(n=>n.scrollLeft=0)
  }
  await press(page,'New report')
  await page.getByLabel('Report name').fill('Semester 1')
  await page.getByLabel('Calculation method').selectOption('Equal terms')
  await page.getByLabel('Blank or absent').selectOption('Exclude')
  await page.getByLabel('Grade thresholds').fill('A=85, B=70, C=55, D=40, E=0')
  await press(page,'Full year')
  await press(page,'Select all assessments')
  await press(page,'Save report')
  await page.getByRole('button',{name:/^Override /}).first().click()
  await page.getByLabel('Manual grade').fill('A')
  await press(page,'Save override')
  await expect(page.getByRole('button',{name:/^Override /}).first()).toHaveText('A')
  page.once('dialog',d=>d.accept())
  await press(page,'Save snapshot')
  await expect(page.getByText(/Frozen snapshot/)).toBeVisible()
  await page.setViewportSize({width:1440,height:960})
  await capture(page,'marks-report-1440')
  if(browserName==='chromium')for(const ext of ['CSV','XLSX']){
    const pending=page.waitForEvent('download')
    await press(page,ext)
    expect((await pending).suggestedFilename()).toContain(ext.toLowerCase())
  }
  for(const mode of ['dark','light'])for(const theme of ['Studio','Graphite Teal','Midnight','Ember','Lavender','Lagoon']){
    await press(page,'Settings')
    await press(page,mode)
    await expect(page.locator('html')).toHaveAttribute('data-mode',mode)
    await press(page,theme)
    await expect(page.locator('html')).toHaveAttribute('data-theme',theme.split(' ')[0])
    await press(page,'Markbooks')
    await expect(page.locator('[data-cell="0-0"]')).toHaveValue('17')
    await capture(page,'marks-theme-'+mode+'-'+theme.split(' ')[0])
  }
})

test('Stage 5 stale drafts require review and explicit confirmation',async({page})=>{
  await markbook(page)
  const raw=page.locator('[data-cell="0-0"]')
  await page.evaluate(async()=>{
    const csrf=(await (await fetch('/api/me')).json()).csrf
    const s=await (await fetch('/api/studio')).json()
    const scope={course:s.classes[0].id,year:s.calendar.years[0].id}
    async function send(op:string,data:object){
      const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},body:JSON.stringify({op,data,revision:s.revision})})
      if(!r.ok)throw Error('Competing request failed')
      return r.json()
    }
    const {book}=await send('book',scope)
    await send('marks',{...scope,cells:[{row:book.rows[0].id,field:book.groups[0].fields[0].id,value:'9'}]})
  })
  await raw.fill('10')
  await press(page,'Review latest')
  await expect(page.getByText('Saved: 9')).toBeVisible()
  await expect(page.getByText('Draft: 10')).toBeVisible()
  page.once('dialog',d=>d.accept())
  await press(page,'Use drafts')
  await expect(page.locator('.marks [role=status]')).toHaveText('Saved')
  await press(page,'Planner')
  await saved(page)
  await press(page,'Markbooks')
  await expect(raw).toHaveValue('10')
})

test('Stage 5 shortcuts from dated and recurring lessons and class details',async({page})=>{
  await signIn(page,await setup(page))
  await saved(page)
  const f=await term(page,1)
  await press(page,'Timetable')
  await page.locator('.lesson').first().click()
  await press(page,'Markbook')
  const course=page.getByLabel('Markbook class')
  await expect(course).toHaveValue(f.course)
  await expect(page.locator('.bookfilters select').nth(1).locator('option:checked')).toHaveText('Northbank')
  await press(page,'Planner')
  await saved(page)
  await page.getByLabel('View date').fill(f.day)
  await page.locator('button.event').first().click()
  await press(page,'Markbook')
  await expect(course).toHaveValue(f.course)
  await press(page,'Classes')
  await page.locator('button.course').filter({hasText:'8A Science'}).click()
  await press(page,'Markbook')
  await expect(course.locator('option:checked')).toHaveText('8A Science')
})

test('Stage 5 Graphite Teal focus and contrast across screens',async({page})=>{
  test.setTimeout(90000)
  const secret=await setup(page)
  await page.goto('/')
  async function scan(selector:string){
    await expect(page.locator(selector).first()).toBeVisible()
    const audit=await new AxeBuilder({page}).withRules(['color-contrast']).analyze()
    expect(audit.violations.flatMap(v=>v.nodes.map(n=>[n.target,n.failureSummary])),selector).toEqual([])
    await page.keyboard.press('Tab')
    const ring=await page.evaluate(()=>{
      const node=document.activeElement
      return node===document.body?'body':node&&getComputedStyle(node).outlineStyle
    })
    if(ring==='body')await page.keyboard.press('Alt+Tab')
    expect(await page.evaluate(()=>document.activeElement!==document.body&&getComputedStyle(document.activeElement!).outlineStyle!=='none')).toBeTruthy()
  }
  await scan('input[name=login]')
  await signIn(page,secret,'operator',false)
  await saved(page)
  await term(page,1)
  for(const mode of ['light','dark']){
    await press(page,'Settings')
    await press(page,mode)
    await expect(page.locator('html')).toHaveAttribute('data-mode',mode)
    await scan('.themes')
    for(const [name,selector] of [['Accounts','.person'],['Security','input[name=current]'],['Calendar','input[type=date]'],
      ['Timetable','.lesson'],['Classes','.course'],['Markbooks','.gradegrid'],['Seating plans','.seating'],['Planner','.planhead']]){
      await press(page,name)
      await scan(selector)
    }
  }
})

const reviewSizes=[[1440,960],[1133,744],[744,1133]] as const
async function reviewScreen(page:Page,view:string,mode:string,width:number,height:number){
  await page.setViewportSize({width,height})
  await page.mouse.move(width-3,3)
  await page.evaluate(()=>window.scrollTo(0,0))
  await expect(page.locator('html')).toHaveAttribute('data-theme','Graphite')
  await expect(page.locator('html')).toHaveAttribute('data-mode',mode)
  const accent=mode==='dark'?'rgb(57, 184, 174)':'rgb(33, 110, 107)'
  await expect(page.locator('nav [aria-current]')).toHaveCSS('color',accent)
  await expect(page.locator('nav [aria-current] svg')).toHaveCSS('color',accent)
  if(width===1440)await expect(page.locator('.logo span')).toHaveCSS('color',accent)
  if(view==='planner'){
    await expect(page.locator('.weekpages [aria-current=date]')).toHaveCount(0)
    await expect(page.locator('.taskline input:checked + span')).toHaveCSS('color',accent)
    const main=await page.locator('.workbody').boundingBox(),side=await page.locator('.side').boundingBox()
    if(width<height)expect(side!.y).toBeGreaterThanOrEqual(main!.y+main!.height)
    else expect(side!.x).toBeGreaterThanOrEqual(main!.x+main!.width)
  }
  if(view==='marks'){
    const cell=page.locator('[data-cell="1-0"]')
    await cell.focus()
    await cell.press('End')
    await expect(cell).toHaveCSS('outline-color',accent)
    await expect(page.locator('.grouphead').first()).toHaveCSS('color',accent)
    await expect(page.locator('.grouphead button').first()).toHaveCSS('background-color','rgba(0, 0, 0, 0)')
    await page.evaluate(()=>window.scrollTo(0,0))
  }
  if(view==='timetable')await expect(page.getByLabel('Cycle week')).toHaveCSS('color',accent)
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  expect(await page.locator('button:visible').evaluateAll(ns=>ns.filter(n=>n.getBoundingClientRect().height<44).map(n=>n.className))).toEqual([])
  const audit=await new AxeBuilder({page}).withRules(['color-contrast']).analyze()
  expect(audit.violations.flatMap(v=>v.nodes.map(n=>[n.target,n.failureSummary]))).toEqual([])
  // The contrast scan can scroll nested regions. Return to the teaching day and first grid rows.
  await page.locator('.gradegrid,.weekgrid,.side').evaluateAll(nodes=>nodes.forEach(n=>n.scrollTo(0,0)))
  await page.evaluate(()=>window.scrollTo(0,0))
  if(view==='marks'){
    const cell=page.locator('[data-cell="1-0"]')
    await expect(cell).toBeFocused()
    await expect(cell).toBeInViewport()
    await expect(cell.locator('..')).toHaveCSS('background-color',mode==='dark'?'rgb(25, 62, 62)':'rgb(219, 239, 237)')
  }
  const root=process.env.STUDIO_SHOTS
  if(bridge&&root&&page.context().browser()?.browserType().name()==='chromium'){
    const shot=(name:string)=>page.screenshot({path:root+'/'+name+'-'+mode+'-'+width+'.png',animations:'disabled',caret:'hide'})
    await shot(view)
    if(view==='planner'&&width===1133){
      await page.getByLabel('Weekly scratchpad').scrollIntoViewIfNeeded()
      await shot('weekly-panel')
    }
    if(view==='planner'&&width<height){
      await press(page,'Go to weekly panel')
      await expect(page.locator('.side')).toBeFocused()
      await shot('weekly-panel')
      await page.evaluate(()=>window.scrollTo(0,0))
    }
  }
}
test('Teal review · teaching week, timetable and appearance',async({page})=>{
  test.setTimeout(90000)
  await signIn(page,await setup(page))
  await saved(page)
  const fixture=await term(page,2)
  await press(page,'Timetable')
  await expect(page.locator('.column')).toHaveCount(5)
  for(const [w,h] of reviewSizes)await reviewScreen(page,'timetable','dark',w,h)
  await page.setViewportSize({width:1440,height:960})
  await press(page,'Planner')
  await saved(page)
  await press(page,'Week')
  await expect(page.locator('.weekpages [aria-current=date]')).toHaveCSS('color','rgb(57, 184, 174)')
  await page.getByLabel('View date').fill(fixture.day)
  await expect(page.locator('.daypage').first().locator('.session')).toHaveCount(5)
  for(const task of ['Book the microscope kits','Return field journals','Print the river maps']){
    await page.getByLabel('New task').fill(task)
    await press(page,'Add task')
    await saved(page)
  }
  await page.locator('.taskline input').first().click()
  await expect(page.locator('.taskline input:checked')).toHaveCount(1)
  await saved(page)
  await page.getByLabel('Weekly scratchpad').fill('Thursday · team meeting\nCompare fieldwork samples and agree on feedback.\n\nFriday · check lab stock.')
  await saved(page)
  const plans:Record<string,string>={
    '8A Science':'Compare water samples. Record pH and explain one difference.',
    '9B Geography':'Trace the river bend on both maps. Where has erosion changed the bank?',
    '7D Design':'Sketch two bridge profiles. Test the strongest shape with paper strips.',
    '10C Biology':'Prepare onion slides. Label the cell wall and nucleus.',
  }
  for(const day of (await page.locator('.daypage').all()).slice(0,3)){
    for(const lesson of (await day.locator('.session').all()).slice(0,2)){
      const name=(await lesson.locator('.event strong').innerText()).split(' · ')[0]
      await lesson.locator('textarea').fill(plans[name]||'Review the field trip checklist.')
      await saved(page)
    }
  }
  await page.locator('.planhead h1').click()
  for(const [w,h] of reviewSizes)await reviewScreen(page,'planner','dark',w,h)
  await page.setViewportSize({width:1440,height:960})
  await press(page,'Settings')
  await reviewScreen(page,'settings','dark',1440,960)
  await press(page,'light')
  await expect(page.locator('html')).toHaveAttribute('data-mode','light')
  await reviewScreen(page,'settings','light',1440,960)
  await press(page,'Timetable')
  await expect(page.locator('.column')).toHaveCount(5)
  await reviewScreen(page,'timetable','light',1440,960)
  await press(page,'Planner')
  await saved(page)
  await press(page,'Week')
  await page.getByLabel('View date').fill(fixture.day)
  await expect(page.locator('.taskline input:checked')).toHaveCount(1)
  await reviewScreen(page,'planner','light',1440,960)
})
test('Teal review · grouped assessments and selected cell',async({page})=>{
  test.setTimeout(60000)
  await markbook(page)
  for(const [w,h] of reviewSizes)await reviewScreen(page,'marks','dark',w,h)
  await press(page,'Settings')
  await press(page,'light')
  await expect(page.locator('html')).toHaveAttribute('data-mode','light')
  await press(page,'Markbooks')
  await expect(page.locator('[data-cell="0-0"]')).toHaveValue('17')
  await reviewScreen(page,'marks','light',1440,960)
})

test('Stage 5 R1 exact fractional edits and display-only precision',async({page})=>{
  await markbook(page)
  const raw=page.locator('[data-cell="0-0"]')
  const rate=page.locator('.gradegrid tbody tr').first().locator('td').nth(2)
  const settings=page.getByLabel('Raw mark display')
  const percent=page.getByLabel('Calculated percentage display')
  await raw.fill('16.899998')
  await expect(page.locator('.marks [role=status]')).toHaveText('Saved')
  await press(page,'Columns')
  await expect(raw).toHaveValue('≈17')
  await expect(settings).toHaveValue('0')
  await expect(percent).toHaveValue('2')
  await expect(rate).toHaveText('84.50')
  await percent.selectOption('0')
  await expect(rate).toHaveText('84')
  await percent.selectOption('1')
  await expect(rate).toHaveText('84.5')
  await settings.selectOption('1')
  await expect(raw).toHaveValue('≈16.9')
  await settings.selectOption('2')
  await expect(raw).toHaveValue('≈16.90')
  await press(page,'Columns')
  await raw.click()
  await expect(raw).toHaveValue('16.899998')
  await raw.press('Tab')
  await expect(raw).toHaveValue('≈16.90')
  await press(page,'New report')
  const places=page.getByLabel('Final reporting decimals')
  await expect(places).toHaveValue('0')
  await expect(places.locator('option:enabled')).toHaveText(['0','1','2'])
  await press(page,'Close')
  await page.reload()
  await saved(page)
  await press(page,'Markbooks')
  await expect(raw).toHaveValue('≈16.90')
  await raw.focus()
  await expect(raw).toHaveValue('16.899998')
  await expect(rate).toHaveText('84.5')
})

test.describe('Stage 5 R1 tablet grid',()=>{
  test.use({hasTouch:true})
  for(const [width,height] of [[744,1133],[1133,744]]){
    test('selected cell fully visible '+width,async({page})=>{
      await page.setViewportSize({width,height})
      await markbook(page)
      const focused=page.locator('.gradegrid input:focus')
      await page.locator('[data-cell="0-0"]').tap()
      const pageTop=await page.evaluate(()=>scrollY)
      async function visible(id:string){
        await expect(focused).toHaveAttribute('data-cell',id)
        const geometry=await focused.evaluate(el=>{
          const grid=el.closest('.gradegrid')!,box=grid.getBoundingClientRect()
          const cell=el.closest('td')!.getBoundingClientRect()
          const student=grid.querySelector('tbody th')!.getBoundingClientRect()
          const head=grid.querySelector('thead')!.getBoundingClientRect()
          return [cell.left-student.right,box.left+grid.clientLeft+grid.clientWidth-cell.right,
            cell.top-head.bottom,box.top+grid.clientTop+grid.clientHeight-cell.bottom]
        })
        expect(Math.min(...geometry),id+' margins '+geometry.join(',')).toBeGreaterThanOrEqual(-1)
        expect(await page.evaluate(()=>scrollY)).toBe(pageTop)
      }
      await visible('0-0')
      for(const col of [1,4,5,6,7,8]){
        await focused.press('End')
        await focused.press('ArrowRight')
        await visible('0-'+col)
      }
      await focused.press('Tab')
      await visible('1-0')
      await focused.press('Shift+Tab')
      await visible('0-8')
      for(let i=1;i<=11;i++){
        await focused.press('Enter')
        await visible(i+'-8')
      }
      await focused.press('ArrowUp')
      await visible('10-8')
      await focused.press('ArrowDown')
      for(const col of [7,6,5,4,1,0]){
        await focused.press('Home')
        await focused.press('ArrowLeft')
        await visible('11-'+col)
      }
      for(let i=10;i>=0;i--){
        await focused.press('Shift+Enter')
        await visible(i+'-0')
      }
    })
  }
})

test('Stage 5 R1 refusal explains precision without starting a download',async({page})=>{
  await markbook(page,true)
  const downloads:string[]=[]
  page.on('download',file=>downloads.push(file.suggestedFilename()))
  await press(page,'XLSX')
  await expect(page.getByRole('alert')).toContainText('Excel cannot preserve')
  await expect(page.getByRole('alert')).toContainText('Use CSV')
  await page.locator('[data-cell="0-0"]').focus()
  await expect(page.locator('[data-cell="0-0"]')).toHaveValue('-9999999.999998')
  expect(downloads).toEqual([])
})

test.describe('Stage 6 classroom',()=>{
  test.use({hasTouch:true})
  test('furniture, placement, names, history and printing',async({page,browserName})=>{
    test.setTimeout(100000)
    await markbook(page)
    await press(page,'Seating plans')
    const button=(n:string)=>page.getByRole('button',{name:n,exact:true})
    const editor=page.locator('.roomEditor')
    const seats=page.locator('[data-seat]')
    const tray=page.locator('[data-tray]')
    const selected=page.getByLabel('Saved plan')
    const output=process.env.SEATING_SHOTS
    async function capture(name:string){
      const floor=page.locator('.floor')
      const fit=button('Fit room')
      await expect(floor).toContainText('Whiteboard')
      await expect(floor).toContainText('Teacher desk')
      await expect(floor).not.toContainText('Empty')
      if(name.startsWith('edit-')){
        await expect(floor).toContainText(name==='edit-rows'?'Single desk':'Laboratory bench')
      }else{
        await expect(floor).not.toContainText(/Single desk|Laboratory bench|Double desk/)
        const empty=floor.locator('[data-seat][aria-label*="Empty"]')
        expect(await empty.count()).toBeGreaterThan(0)
        expect(await empty.evaluateAll(nodes=>nodes.every(n=>!n.textContent))).toBeTruthy()
      }
      for(const [width,height] of reviewSizes){
        await page.setViewportSize({width,height})
        await page.evaluate(()=>window.scrollTo(0,0))
        await expect(editor).toBeVisible()
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
        expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy()
        expect(await editor.locator('button:visible').evaluateAll(nodes=>nodes.filter(n=>n.getBoundingClientRect().height<43.95).map(n=>n.textContent))).toEqual([])
        await fit.click()
        await expect(fit).toHaveAttribute('aria-pressed','true')
        await expect.poll(()=>floor.evaluate(el=>{
          const canvas=el.parentElement!.parentElement!
          const room=el.getBoundingClientRect(),frame=canvas.getBoundingClientRect()
          return Math.abs(room.width/room.height-1200/840)<.001&&
            room.width>0&&room.height>0&&room.left>=frame.left&&room.top>=frame.top&&
            room.right<=frame.right+.5&&room.bottom<=frame.bottom+.5&&
            Math.abs(room.width-Math.min(canvas.clientWidth,(parseFloat(getComputedStyle(canvas).maxHeight)-2)*1200/840))<2&&
            canvas.scrollLeft===0&&canvas.scrollTop===0
        })).toBe(true)
        // Let the fit action reveal the canvas before positioning the sticky rail for full-page capture.
        await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))))
        await page.evaluate(()=>window.scrollTo(0,0))
        if(bridge&&output&&browserName==='chromium')
          await page.screenshot({path:output+'/'+name+'-'+width+'.png',animations:'disabled',fullPage:true})
        await press(page,'Reset zoom')
      }
      await page.setViewportSize({width:1440,height:960})
    }
    const starter=page.getByLabel('Starter layout')
    await page.getByLabel('Roster date').fill('2027-03-10')
    await press(page,'Edit room')
    await starter.selectOption('Traditional rows')
    const piece=page.locator('.piece button').nth(2)
    await piece.tap()
    await press(page,'Duplicate')
    await expect(page.locator('.piece')).toHaveCount(23)
    await press(page,'Undo')
    await press(page,'Redo')
    await press(page,'Remove')
    await piece.click()
    await capture('edit-rows')
    await press(page,'Save layout')
    await press(page,'New plan')
    await page.getByLabel('Plan name').fill('Morning workshop')
    await page.getByLabel('Student names').selectOption('First + initial')
    await expect(tray).toHaveCount(12)
    await tray.first().tap()
    await seats.first().tap()
    await expect(seats.first()).toContainText('Eden B.')
    await tray.first().dragTo(seats.nth(1))
    await expect(seats.nth(1)).toContainText('Kai C.')
    await seats.first().focus()
    await page.keyboard.press('Enter')
    await seats.nth(1).click()
    await expect(seats.first()).toContainText('Kai C.')
    await press(page,'Undo')
    await expect(seats.first()).toContainText('Eden B.')
    await press(page,'Redo')
    await seats.first().tap()
    await press(page,'Lock Kai C.')
    await capture('tray')
    await press(page,'Randomise')
    await expect(seats.first()).toContainText('Kai C.')
    await expect(tray).toHaveCount(0)
    await capture('arrange-rows')
    await press(page,'Save plan')
    await expect(selected.locator('option:checked')).toContainText('Morning workshop · Active')
    await expect(seats.first().locator('svg')).toHaveCount(1)
    await expect(editor.locator('button[data-seat]')).toHaveCount(0)
    await press(page,'Teaching view')
    await capture('teach-rows')
    await press(page,'Exit teaching view')
    await press(page,'Duplicate plan')
    await page.getByLabel('Plan name').fill('Project teams')
    await press(page,'Save plan')
    await press(page,'Make active')
    await expect(selected.locator('option:checked')).toContainText('Project teams · Active')
    await press(page,'Edit room')
    await starter.selectOption('Laboratory benches')
    await press(page,'Save layout')
    await expect(page.getByRole('dialog')).toContainText('Morning workshop')
    await expect(page.getByRole('dialog')).toContainText('Project teams')
    await press(page,'Keep pinned and save')
    await expect(seats).toHaveCount(20)
    await press(page,'Arrange students')
    await press(page,'Preview latest layout')
    await expect(tray).toHaveCount(12)
    await press(page,'Randomise')
    await press(page,'Save plan')
    await press(page,'Resolve and save')
    await expect(seats).toHaveCount(24)
    await page.getByLabel('Plan history').selectOption('1')
    await expect(seats).toHaveCount(20)
    await page.getByLabel('Plan history').selectOption('0')
    await press(page,'Add room')
    await page.getByLabel('Existing or new room').fill('Room 12')
    await press(page,'Link room')
    await expect(editor).toContainText('create a layout')
    await press(page,'Edit room')
    await starter.selectOption('Laboratory benches')
    await capture('edit-lab')
    await press(page,'Save layout')
    await press(page,'New plan')
    await page.getByLabel('Plan name').fill('Practical groups')
    await page.getByLabel('Student names').selectOption('First + initial')
    await tray.first().tap()
    await seats.first().tap()
    await seats.first().tap()
    await press(page,'Lock Eden B.')
    await press(page,'Randomise')
    await capture('arrange-lab')
    await press(page,'Save plan')
    await expect(selected.locator('option:checked')).toContainText('Practical groups · Active')
    await capture('saved-lab')
    await press(page,'Teaching view')
    await capture('teach-lab')
    await press(page,'Exit teaching view')
    await page.getByLabel('Student names').selectOption('Surname first')
    await expect(seats.first()).toContainText('Bell, Eden')
    await page.emulateMedia({media:'print'})
    await expect(page.locator('.printPlan')).toContainText('Room 12')
    await expect(page.locator('.floor')).not.toContainText(/Empty|Laboratory bench/)
    await expect(page.locator('.floor')).toContainText('Whiteboard')
    await expect(page.locator('.floor')).toContainText('Teacher desk')
    await expect(page.locator('.floor')).toContainText('Bell, Eden')
    await expect(button('Edit room')).toBeHidden()
    if(bridge&&output&&browserName==='chromium'){
      const pdf=await page.pdf({path:output+'/plan.pdf',format:'A4',landscape:true})
      expect(pdf.toString('latin1').match(/\/Type \/Page\b/g)).toHaveLength(1)
    }
    await page.emulateMedia({media:'screen'})
    await page.getByLabel('Room',{exact:true}).selectOption({label:'Lab 1'})
    await expect(selected.locator('option:checked')).toContainText('Project teams · Active')
    await press(page,'All plans (2)')
    await capture('plans')
    await press(page,'Archive')
    await expect(button('Confirm archive')).toBeDisabled()
    await page.getByLabel('Next active plan').selectOption({index:1})
    await press(page,'Confirm archive')
    await expect(selected.locator('option:checked')).toContainText('Morning workshop · Active')
    await press(page,'Settings')
    await press(page,'light')
    await expect(page.locator('html')).toHaveAttribute('data-mode','light')
    await press(page,'Seating plans')
    await page.getByLabel('Roster date').fill('2027-03-10')
    await expect(seats.first()).toHaveText('Kai')
    await page.getByLabel('Student names').selectOption('First + initial')
    await expect(seats.first()).toContainText('Kai C.')
    await capture('light-rows')
  })
})

test('Stage 6 actual room shortcuts and stale layout recovery',async({page})=>{
  await signIn(page,await setup(page))
  const f=await term(page,1)
  const plan=page.getByLabel('Saved plan')
  async function create(name:string){
    await press(page,'Edit room')
    await page.getByLabel('Starter layout').selectOption('Horseshoe')
    await press(page,'Save layout')
    await press(page,'New plan')
    await page.getByLabel('Plan name').fill(name)
    await press(page,'Save plan')
    await expect(plan.locator('option:checked')).toContainText(name+' · Active')
  }
  async function recurring(){
    await press(page,'Timetable')
    await page.locator('.lesson').first().click()
    await press(page,'Seating · Lab 1')
    await expect(page.locator('[data-course]')).toHaveAttribute('data-course',f.course)
  }
  async function dated(replace=false){
    await press(page,'Planner')
    await page.getByLabel('View date').fill(f.day)
    await expect(page.locator('.planhead h1')).toContainText('Monday')
    await page.locator('button.event').first().click()
    if(replace){
      await page.getByLabel('Lesson room').selectOption(f.room)
      await press(page,'Save this date')
      await expect(page.locator('button.event').first()).toContainText('Lab 2')
      await page.locator('button.event').first().click()
    }
    await press(page,'Seating · Lab 2')
    await expect(page.locator('[data-room]')).toHaveAttribute('data-room',f.room)
    await expect(page.getByLabel('Roster date')).toHaveValue(f.day)
  }
  await recurring()
  await create('Home group')
  await dated(true)
  await expect(plan.locator('option')).toHaveCount(1)
  await create('Visiting group')
  await recurring()
  await expect(plan.locator('option:checked')).toContainText('Home group')
  await dated()
  await expect(plan.locator('option:checked')).toContainText('Visiting group')
  await press(page,'Edit room')
  await page.getByLabel('Starter layout').selectOption('Group tables')
  await page.evaluate(async course=>{
    const csrf=(await (await fetch('/api/me')).json()).csrf
    const s=await (await fetch('/api/studio')).json()
    const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body:JSON.stringify({op:'linkRoom',revision:s.revision,data:{course,name:'New wing'}})})
    if(!r.ok)throw Error('Competing save failed')
  },f.course)
  await press(page,'Save layout')
  await expect(page.locator('.roomEditor [role=alert]')).toContainText('draft is still here')
  await expect(page.locator('.piece')).toHaveCount(8)
  await press(page,'Undo')
  await expect(page.locator('.piece')).toHaveCount(14)
  await press(page,'Discard')
  await press(page,'Discard draft')
  // A stale read can recover in place after explicit draft reconciliation.
  const room=page.getByLabel('Room',{exact:true})
  await room.selectOption({label:'Lab 1'})
  await press(page,'Reload room')
  await expect(room.locator('option')).toContainText(['Lab 1','Lab 2','New wing'])
  await expect(plan.locator('option:checked')).toContainText('Home group')
  await room.selectOption({label:'Lab 2'})
  await expect(plan.locator('option:checked')).toContainText('Visiting group')
  await room.selectOption({label:'New wing'})
  await expect(page.locator('.roomEditor')).toContainText('create a layout')
  await page.reload()
  await press(page,'Timetable')
  await page.locator('.lesson').first().click()
  await press(page,'Seating · Lab 1')
  await expect(plan.locator('option:checked')).toContainText('Home group')
  await page.getByLabel('Room',{exact:true}).selectOption({label:'New wing'})
  await expect(page.locator('.roomEditor')).toContainText('create a layout')
})

test.describe('Stage 6 gesture separation',()=>{
  test.use({hasTouch:true,viewport:{width:744,height:1133}})
  test('snap, keyboard, resizing, touch drag and panning',async({page,browserName})=>{
    await markbook(page)
    await press(page,'Seating plans')
    await page.getByLabel('Roster date').fill('2027-03-10')
    await press(page,'Edit room')
    await page.getByLabel('Furniture',{exact:true}).selectOption('Custom')
    await press(page,'Add furniture')
    const piece=page.locator('.object').first()
    const field=(name:string)=>page.locator('.properties').getByLabel(name,{exact:true})
    async function enter(label:string,value:string){
      await field(label).fill(value)
      await field(label).press('Enter')
      await expect(field(label)).toHaveValue(value)
    }
    await enter('Label','Study group')
    await enter('x','350')
    await enter('y','350')
    await enter('width','280')
    await enter('angle','-30')
    await enter('Seats','2')
    await press(page,'Snap to grid')
    await piece.focus()
    await page.keyboard.press('ArrowRight')
    await expect(field('x')).toHaveValue('370')
    async function drag(from:{x:number;y:number},to:{x:number;y:number}){
      if(browserName==='chromium'){
        const session=await page.context().newCDPSession(page)
        await session.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[from]})
        await session.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[to]})
        await session.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]})
        await session.detach()
      }else{
        await page.mouse.move(from.x,from.y)
        await page.mouse.down()
        await page.mouse.move(to.x,to.y,{steps:6})
        await page.mouse.up()
      }
    }
    async function centre(node:ReturnType<Page['locator']>){
      await node.scrollIntoViewIfNeeded()
      const rect=(await node.boundingBox())!
      return {x:rect.x+rect.width/2,y:rect.y+rect.height/2}
    }
    const trace=process.env.SEATING_TRACE
    if(trace)await page.evaluate(()=>{
      const events:object[]=[]
      Object.assign(window,{gestureEvents:events})
      for(const type of ['pointerdown','pointermove','pointerup','pointercancel']){
        document.addEventListener(type,event=>{
          const e=event as PointerEvent
          if(!events.some((v:any)=>v.type==='pointerup')){
            const object=document.querySelector('.piece')!
            events.push({type,t:e.timeStamp,observed:performance.now(),x:e.clientX,y:e.clientY,
              pointer:e.pointerType,left:object.getBoundingClientRect().left,modelX:(object as HTMLElement).style.left})
          }
        },true)
      }
    })
    async function record(){
      if(trace)writeFileSync(trace,JSON.stringify({events:await page.evaluate(()=>(window as any).gestureEvents),
        rendered:await piece.boundingBox(),x:await field('x').inputValue()},null,2))
    }
    const start=await centre(piece)
    await drag(start,{x:start.x-90,y:start.y-60})
    try{await expect(field('x')).toHaveValue('260')}finally{await record()}
    const box=page.locator('.floorScroll')
    await press(page,'Pan')
    const left=await box.evaluate(el=>el.scrollLeft)
    const pt=await centre(piece)
    await drag(pt,{x:pt.x-60,y:pt.y})
    expect(await box.evaluate(el=>el.scrollLeft)).toBeGreaterThan(left)
    await expect(field('x')).toHaveValue('260')
    await press(page,'Pan')
    await press(page,'Zoom in')
    await expect(page.getByLabel('Reset zoom')).toHaveText('90%')
    await press(page,'Fit room')
    await expect.poll(()=>box.evaluate(el=>el.scrollLeft+el.scrollTop)).toBe(0)
    const fitted=await piece.boundingBox()
    await press(page,'Zoom in')
    expect((await piece.boundingBox())!.width).toBeGreaterThan(fitted!.width)
    await press(page,'Fit room')
    await page.setViewportSize({width:1133,height:744})
    await expect.poll(()=>box.evaluate(el=>el.scrollHeight<=el.clientHeight+1&&el.scrollWidth<=el.clientWidth+1)).toBe(true)
    await page.setViewportSize({width:744,height:1133})
    await expect.poll(()=>box.evaluate(el=>el.scrollWidth<=el.clientWidth+1)).toBe(true)
    for(const fixture of ['Door','Cupboard','Double desk']){
      await page.getByLabel('Furniture',{exact:true}).selectOption(fixture)
      await press(page,'Add furniture')
      await expect(page.locator('.floor')).toContainText(fixture)
      await enter('x',fixture==='Door'?'10':fixture==='Cupboard'?'120':'470')
      await enter('y','30')
    }
    await press(page,'Save layout')
    await expect(page.getByRole('button',{name:'New plan',exact:true})).toBeEnabled()
    const savedX=await page.evaluate(async()=>{
      const {revision}=await (await fetch('/api/studio')).json()
      const {csrf}=await (await fetch('/api/me')).json()
      const {course,room}=document.querySelector<HTMLElement>('.roomEditor')!.dataset
      const res=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
        body:JSON.stringify({op:'seating',revision,data:{course,room}})})
      if(!res.ok)throw Error('Layout read failed')
      return (await res.json()).layouts[0].items[0].x
    })
    if(trace)writeFileSync(trace,JSON.stringify({...JSON.parse(readFileSync(trace,'utf8')),savedX},null,2))
    expect(savedX).toBe(260)
    await press(page,'New plan')
    await page.getByLabel('Plan name').fill('Rotation')
    await page.getByLabel('Student names').selectOption('First + initial')
    await expect(page.locator('.floor')).toContainText('Door')
    await expect(page.locator('.floor')).toContainText('Cupboard')
    await expect(page.locator('.floor')).not.toContainText('Double desk')
    const seat=page.locator('[data-seat]').first()
    const member=page.locator('[data-tray]').first()
    await drag(await centre(member),await centre(seat))
    await expect(seat).toContainText('Eden B.')
    await press(page,'Fit room')
    const blank=page.getByRole('button',{name:/Study group .*seat 2 · Empty/})
    await expect(blank).toHaveText('')
    await member.press('Enter')
    await blank.press('Enter')
    await expect(page.locator('[data-seat]').nth(1)).toContainText('Kai C.')
    await expect(page.locator('.floor')).not.toContainText('Study group')
    await expect(page.locator('[data-seat]')).toHaveCount(4)
    await expect(page.locator('[data-seat]').last()).toHaveAccessibleName(/Double desk .*Empty/)
    const audit=await new AxeBuilder({page}).include('.seating').withRules(['color-contrast','button-name','label','select-name']).analyze()
    expect(audit.violations.flatMap(v=>v.nodes.map(n=>[n.target,n.failureSummary]))).toEqual([])
    await press(page,'Save plan')
    await expect(page.getByLabel('Saved plan').locator('option:checked')).toContainText('Rotation')
  })
})

test('Stage 6 direct labels wrap and truncate across modes and print',async({page})=>{
  await markbook(page)
  const first='Alexandria Catherine Elizabeth',surname='Montgomery-Wellington O’Shaughnessy de la Cruz'
  await page.evaluate(async({first,surname})=>{
    const {csrf}=await (await fetch('/api/me')).json()
    const {revision,classes}=await (await fetch('/api/studio')).json()
    const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
      body:JSON.stringify({op:'student',revision,data:{course:classes[0].id,first,surname,identifier:'R1',day:'2027-01-25'}})})
    if(!r.ok)throw Error('Synthetic student seed failed')
  },{first,surname})
  await page.reload()
  await saved(page)
  await press(page,'Seating plans')
  await page.getByLabel('Roster date').fill('2027-03-10')
  await press(page,'Edit room')
  await page.getByLabel('Starter layout').selectOption('Traditional rows')
  await press(page,'Save layout')
  await press(page,'New plan')
  await page.getByLabel('Plan name').fill('Readable seats')
  await page.getByLabel('Student names').selectOption('Full name')
  const seat=page.locator('[data-seat]').first()
  await expect(seat).toHaveAttribute('data-vacant','true')
  await expect(seat).toHaveAccessibleName(/Empty/)
  await expect(seat).toHaveText('')
  await page.locator('[data-tray]').filter({hasText:first}).press('Enter')
  await seat.press('Enter')
  async function check(name:string){
    await expect(page.locator('.nameKey,.seatNumber')).toHaveCount(0)
    await expect(seat).toHaveAccessibleDescription(first+' '+surname)
    await expect(seat).toHaveAttribute('title',first+' '+surname)
    await expect(seat).toHaveAccessibleName(new RegExp(name))
    const text=await seat.innerText()
    expect(text).toMatch(/^.+…$/s)
    expect(name.startsWith(text.slice(0,-1))).toBe(true)
    expect(await seat.locator('.seatName').evaluate(el=>parseFloat(getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(17)
    expect(await seat.evaluate(el=>el.scrollHeight<=el.clientHeight+1&&el.scrollWidth<=el.clientWidth+1)).toBe(true)
  }
  await check(first+' '+surname)
  await press(page,'Save plan')
  await expect(page.getByLabel('Saved plan').locator('option:checked')).toContainText('Readable seats')
  await page.getByLabel('Student names').selectOption('Surname first')
  await check(surname+', '+first)
  await press(page,'Arrange students')
  await check(surname+', '+first)
  await page.emulateMedia({media:'print'})
  await check(surname+', '+first)
})

test('Stage 6 automatic labels include tray classmates and match print',async({page,browserName})=>{
  await markbook(page)
  await page.evaluate(async()=>{
    const {csrf}=await (await fetch('/api/me')).json()
    let s=await (await fetch('/api/studio')).json()
    for(const surname of ['Bennett','Gray']){
      const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
        body:JSON.stringify({op:'student',revision:s.revision,data:{course:s.classes[0].id,first:'Eden',surname,identifier:'AUTO-'+surname,day:'2027-01-25'}})})
      if(!r.ok)throw Error('Synthetic namesake seed failed')
      s=await r.json()
    }
  })
  await page.reload()
  await saved(page)
  await press(page,'Seating plans')
  await page.getByLabel('Roster date').fill('2027-03-10')
  await press(page,'Edit room')
  await page.getByLabel('Starter layout').selectOption('Traditional rows')
  await press(page,'Save layout')
  await press(page,'New plan')
  await page.getByLabel('Plan name').fill('Names in context')
  const format=page.getByLabel('Student names')
  await expect(format).toHaveValue('Automatic')
  const seats=page.locator('[data-seat]')
  const labels=['Eden Bel.','Kai','Eden Ben.','Eden G.']
  for(const [i,label] of labels.entries()){
    await page.getByRole('button',{name:label,exact:true}).click()
    await seats.nth(i).click()
    await expect(seats.nth(i)).toHaveText(label)
  }
  await expect(seats.first()).toHaveAccessibleDescription('Eden Bell')
  await press(page,'Save plan')
  await expect(page.getByLabel('Saved plan').locator('option:checked')).toContainText('Names in context')
  await expect(format).toHaveValue('Automatic')
  await press(page,'Fit room')
  const output=process.env.SEATING_NAMES_OUTPUT
  if(bridge&&output)await page.screenshot({path:output+'/automatic.png',fullPage:true})
  await page.emulateMedia({media:'print'})
  expect((await seats.allTextContents()).slice(0,4)).toEqual(labels)
  if(bridge&&output&&browserName==='chromium')await page.pdf({path:output+'/automatic.pdf',format:'A4',landscape:true})
  await page.emulateMedia({media:'screen'})
  for(const [option,name] of [['First name','Eden'],['First + initial','Eden B.'],['Full name','Eden Bell'],['Surname first','Bell, Eden'],['Automatic','Eden Bel.']]){
    await format.selectOption(option)
    await expect(seats.first()).toHaveText(name)
  }
})

test('Stage 6 small desks keep distinguishing suffixes on paper and screen',async({page,browserName})=>{
  await markbook(page)
  const first='Alexandria Catherine Elizabeth Francesca'
  await page.evaluate(async first=>{
    const {csrf}=await (await fetch('/api/me')).json()
    let s=await (await fetch('/api/studio')).json()
    for(const surname of ['Bell','Bennett']){
      const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
        body:JSON.stringify({op:'student',revision:s.revision,data:{course:s.classes[0].id,first,surname,identifier:'LONG-'+surname,day:'2027-01-25'}})})
      if(!r.ok)throw Error('Synthetic namesake seed failed')
      s=await r.json()
    }
  },first)
  await page.reload()
  await saved(page)
  await press(page,'Seating plans')
  await page.getByLabel('Roster date').fill('2027-03-10')
  await press(page,'Edit room')
  await page.getByLabel('Starter layout').selectOption('Traditional rows')
  for(const desk of (await page.locator('.object').filter({hasText:'Single desk'}).all()).slice(0,2)){
    await desk.click()
    const field=page.locator('.properties').getByLabel('width',{exact:true})
    await field.fill('94')
    await field.press('Enter')
    await expect(field).toHaveValue('94')
  }
  await press(page,'Save layout')
  await press(page,'New plan')
  await page.getByLabel('Plan name').fill('Small desks')
  const seats=page.locator('[data-seat]')
  const suffixes=[' Bel.',' Ben.']
  for(const [i,suffix] of suffixes.entries()){
    await page.getByRole('button',{name:first+suffix,exact:true}).click()
    await seats.nth(i).click()
  }
  await seats.first().click()
  await press(page,'Lock '+first+suffixes[0])
  await press(page,'Save plan')
  await expect(page.getByLabel('Saved plan').locator('option:checked')).toContainText('Small desks')
  const out=process.env.SEATING_NAMES_OUTPUT
  async function check(){
    await expect(seats.first().locator('svg')).toHaveCount(1)
    for(const [i,suffix] of suffixes.entries()){
      const seat=seats.nth(i)
      await expect.poll(()=>seat.evaluate(el=>el.clientWidth<80&&el.scrollWidth<=el.clientWidth+1&&el.scrollHeight<=el.clientHeight+1)).toBe(true)
      await expect(seat).toHaveAccessibleDescription(first+(i?' Bennett':' Bell'))
      const text=await seat.textContent()
      expect(text?.startsWith('A')&&text.includes('…')&&text.endsWith(suffix)).toBe(true)
    }
    await expect(page.locator('.nameKey,.seatNumber')).toHaveCount(0)
  }
  for(const [width,height] of reviewSizes){
    await page.setViewportSize({width,height})
    await press(page,'Fit room')
    await check()
    if(bridge&&out)await page.screenshot({path:out+'/small-'+width+'.png',fullPage:true})
  }
  await page.emulateMedia({media:'print'})
  await check()
  if(bridge&&out&&browserName==='chromium'){
    const pdf=await page.pdf({path:out+'/small.pdf',format:'A4',landscape:true})
    expect(pdf.toString('latin1').match(/\/Type \/Page\b/g)).toHaveLength(1)
  }
  await page.emulateMedia({media:'screen'})
  await page.getByLabel('Student names').selectOption('Full name')
  await check()
})

test('Stage 7 reviewed academic year and history',async({page,browserName})=>{
  test.setTimeout(80000)
  await markbook(page)
  await press(page,'Settings')
  await press(page,'Calendar')
  const launch=()=>press(page,'Start new academic year')
  await launch()
  const wizard=page.getByRole('region',{name:'New academic year'})
  await expect(wizard.getByRole('checkbox')).toHaveCount(8)
  await expect(wizard.locator('input:checked')).toHaveCount(0)
  const out=process.env.YEAR_SHOTS
  async function capture(view:string){
    for(const [width,height] of reviewSizes){
      await page.setViewportSize({width,height})
      await page.evaluate(()=>window.scrollTo(0,0))
      expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy()
      if(!out||browserName!=='chromium')continue
      await page.screenshot({path:out+'/'+view+'-'+width+'.png',fullPage:true})
    }
  }
  await capture('wizard')
  await press(page,'Preview year')
  await expect(wizard).toContainText('Clean year')
  await wizard.getByRole('button',{name:'Cancel'}).click()
  await expect(page.getByLabel('Switch academic year')).toHaveCount(0)
  await launch()
  await wizard.getByRole('checkbox',{name:/Student enrolments/}).check()
  await press(page,'Preview year')
  await expect(wizard.getByRole('alert')).toContainText('Classes')
  for(const check of await wizard.getByRole('checkbox').all())await check.check()
  await wizard.getByLabel('Term 1 end').fill('2028-06-30')
  await wizard.getByRole('button',{name:'Add term'}).click()
  await wizard.getByLabel('Term 2 start').fill('2028-07-01')
  await press(page,'Preview year')
  await expect(wizard).toContainText('12 enrolments')
  await capture('preview')
  await press(page,'Confirm and create year')
  const years=page.getByLabel('Switch academic year')
  await expect(years.locator('option:checked')).toHaveText('2028')
  await saved(page)
  await press(page,'Classes')
  await expect(page.locator('.studio')).toContainText('8A Science')
  await capture('new-year')
  await years.selectOption({label:'2027'})
  await saved(page)
  await expect(years.locator('option:checked')).toHaveText('2027')
  await press(page,'Markbooks')
  await expect(page.locator('[data-cell="0-0"]')).toHaveValue('17')
  await capture('history')
})

for(const carry of [false,true]){
  test('S7-01 shared weekly panel, reuse '+carry,async({page})=>{
    await signIn(page,await setup(page))
    await saved(page)
    await page.evaluate(async tasks=>{
      const csrf=(await (await fetch('/api/me')).json()).csrf
      let revision=(await (await fetch('/api/studio')).json()).revision
      async function send(op:string,data:object,confirm=''){
        const r=await fetch('/api/studio',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':csrf},
          body:JSON.stringify({op,data,revision,confirm})})
        if(!r.ok)throw Error(op+' '+r.status)
        const result=await r.json()
        revision=result.revision??revision
        return result
      }
      const start='2027-01-01',end='2027-12-31'
      const s=await send('calendar',{years:[{start,end,name:'2027',days:[0,1,2,3,4],anchor:start,length:1,
        terms:[{name:'Term',start,end}],periods:[{name:'P1',start:'08:00',end:'09:00',kind:'Lesson'}],exceptions:[]}]})
      await send('task',{day:end,body:'Prepare maps',action:'add'})
      const data={source:s.calendar.years[0].id,name:'2028',start:'2028-01-01',end:'2028-12-31',tasks,
        terms:[{name:'Term',start:'2028-01-01',end:'2028-12-31'}]}
      await send('rollover',data,(await send('rollover',data)).ticket)
    },carry)
    await page.reload()
    const selector=page.getByLabel('Switch academic year')
    await saved(page)
    const date=page.getByLabel('View date')
    await date.fill('2027-12-31')
    const row=page.locator('.taskline')
    await expect(row).toHaveCount(1)
    const pad=page.getByLabel('Weekly scratchpad')
    await pad.fill('New microscope slides')
    await saved(page)
    await selector.selectOption({label:'2028'})
    await expect(pad).toHaveValue('New microscope slides')
    await row.getByRole('checkbox').click()
    await expect(row.getByRole('checkbox')).toBeChecked()
    await saved(page)
    await pad.fill('Lab check complete')
    await saved(page)
    await selector.selectOption({label:'2027'})
    await saved(page)
    await date.fill('2027-12-31')
    await expect(row.getByRole('checkbox')).toBeChecked()
    await expect(pad).toHaveValue('Lab check complete')
  })
}
