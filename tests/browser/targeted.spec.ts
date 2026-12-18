import {test,expect} from '@playwright/test'
import {mkdtempSync,cpSync,appendFileSync,rmSync} from 'node:fs'
import {tmpdir} from 'node:os'
import {join} from 'node:path'
import {execFileSync} from 'node:child_process'
import {build,transition,logoutHeader,certificateEvidence,webkitSAN} from './retry'

// Opt-in, no port or runner. Never included in live acceptance counts.
if(process.env.DAYBOOK_TARGETED==='1' && process.env.DAYBOOK_BRIDGE==='1'){
  test.use({serviceWorkers:'allow'})
  test('targeted certificate evidence excludes cancellations and unrelated failures',()=>{
    for(const text of ['Operation was cancelled; maybe frame was detached?','Connection refused','Timeout',
        'TLS error','Bad certificate URL','Frame detached','SSL_ERROR_RX_RECORD_TOO_LONG'])
      expect(certificateEvidence(text)).toBe(false)
    expect(certificateEvidence('Unacceptable TLS certificate')).toBe(true)
    expect(certificateEvidence('ERR_CERT_COMMON_NAME_INVALID')).toBe(true)
  })
  test('targeted complete logout header',async()=>{
    const provisional={status:()=>200,headers:()=>({}),allHeaders:async()=>({'clear-site-data':'"cache"'})}
    await logoutHeader(provisional)
    for(const value of ['cache','"storage"','"cache", "cookies"','']){
      await expect(logoutHeader({...provisional,allHeaders:async()=>({'clear-site-data':value})})).rejects.toThrow()
    }
  })
  test('targeted WebKit anchor rejects generic failure and successful navigation as evidence',async({context})=>{
    for(const kind of ['cancel','response']){
      const p=await context.newPage()
      const target='https://daybook.invalid/'
      await p.route(target,r=>kind==='cancel'?r.abort('aborted'):r.fulfill({body:'unexpected'}))
      const error=await webkitSAN(p,target).then(()=>null,(e:Error)=>e)
      expect(error).not.toBeNull()
      expect(error!.message).toContain(kind==='cancel'?'WebKit must report certificate rejection':'toBeNull')
      await p.close()
    }
  })
  test('targeted built Chromium worker retires the exact previous cache',async({context,page})=>{
    const dist=mkdtempSync(join(tmpdir(),'daybook-static-'))
    try{
      cpSync('dist',dist,{recursive:true})
      const old=build(dist)
      await context.route('**/*',route=>{
        const url=new URL(route.request().url())
        if(url.origin!=='https://daybook.invalid')return route.abort()
        if(url.pathname==='/api/me')return route.fulfill({status:401,body:'{}'})
        if(![...old.paths,'/sw.js'].includes(url.pathname))return route.abort()
        return route.fulfill({path:dist+(url.pathname==='/'?'/index.html':url.pathname)})
      })
      await page.goto('/notices.txt')
      // Chromium's same-URL update fetch bypasses route interception.
      // A differing first URL exercises normal same-scope replacement without a listener.
      await page.evaluate(async()=>{
        await navigator.serviceWorker.register('/sw.js?initial')
        await navigator.serviceWorker.ready
      })
      await page.reload()
      expect(await page.evaluate(()=>caches.keys())).toEqual([old.name])
      appendFileSync(dist+'/index.html','\n<!-- R1 synthetic upgrade -->\n')
      execFileSync(process.execPath,['scripts/shell.mjs'],{env:{...process.env,DAYBOOK_WORKER_BUILD:dist}})
      const next=build(dist)
      await page.evaluate(async()=>{await navigator.serviceWorker.register('/sw.js')})
      const current=await transition(page,old.name,next)
      expect(await current.evaluate(async name=>(await (await caches.open(name)).keys())
        .map(req=>new URL(req.url).pathname).sort(),next.name)).toEqual(next.paths)
      await current.close()
    }finally{rmSync(dist,{recursive:true,force:true})}
  })
}
