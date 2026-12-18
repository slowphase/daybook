import {test,expect} from 'vitest'
import {readFileSync} from 'node:fs'
import {themes,appearance} from '../web/themes'
const css=readFileSync('web/colors.css','utf8')
const design=readFileSync('DESIGN.md','utf8')
test.each(themes)('%s keeps exact approved palettes',t=>{
  const line=design.split('\n').find(l=>l.startsWith('| '+(t==='Graphite'?'Graphite Teal':t)+' |'))!
  const rendered=css.split('\n').filter(l=>l.includes('"'+t+'"')).join('')
  expect(rendered.match(/#[A-F0-9]{6}/g)).toEqual(line.match(/#[A-F0-9]{6}/g))
})
test('system mode follows the device independently',()=>{
  expect([appearance('system',true),appearance('system',false),appearance('dark',false),appearance('light',true)]).toEqual(['dark','light','dark','light'])
})
test('built shell can never pre-cache private endpoints',()=>{
  const worker=readFileSync('dist/sw.js','utf8')
  const files=JSON.parse(worker.split('const files=')[1].split(', version=')[0])
  expect(files.length).toBeGreaterThan(4)
  expect(files.every((p:string)=>/^\/(?:notices\.txt|book\.svg|manifest\.webmanifest|assets\/[\w.-]+\.(?:js|css))?$/.test(p))).toBe(true)
  expect(worker).toContain('!files.includes(u.pathname)')
})
test('the browser distribution ships complete icon and React runtime notices',()=>{
  const text=readFileSync('dist/notices.txt','utf8')
  const expected=['lucide-react','react','react-dom','scheduler'].map((name,index)=>
    (index?'\n\n'+name+'\n':'')+readFileSync('node_modules/'+name+'/LICENSE','utf8')).join('')
  expect(text).toBe(expected)
  expect(text).toContain('ISC License')
  expect(text).toContain('The MIT License (MIT)')
  expect(text).toContain('Cole Bemis')
  expect(readFileSync('dist/sw.js','utf8')).toContain('/notices.txt')
})

test.each(['dark','light'])('Graphite Teal %s foregrounds and interactive states',mode=>{
  const row=css.split('\n').find(line=>line.includes('[data-theme="Graphite"][data-mode="'+mode+'"]'))!
  const tokens=Object.fromEntries(Array.from(row.matchAll(/--([a-z]+):#([A-F0-9]{6})/g),m=>[m[1],m[2]]))
  const lum=(hex:string)=>[0,2,4].reduce((sum,i)=>{
    const x=parseInt(hex.slice(i,i+2),16)/255
    return sum+[.2126,.7152,.0722][i/2]*(x<=.04045?x/12.92:((x+.055)/1.055)**2.4)
  },.05)
  for(const surface of ['bg','sidebar','surface','selected']){
    for(const foreground of ['text','accent']){
      const ratio=lum(tokens[foreground])/lum(tokens[surface])
      expect(Math.max(ratio,1/ratio)).toBeGreaterThanOrEqual(4.5)
    }
  }
  if(mode==='dark'){
    expect(tokens).toMatchObject({bg:'181B1E',sidebar:'20252A',surface:'292F34',accent:'39B8AE',selected:'193E3E',text:'E7ECEF'})
    expect(readFileSync('dist/index.html','utf8')).toContain('content="#181B1E"')
    expect(JSON.parse(readFileSync('dist/manifest.webmanifest','utf8'))).toMatchObject({background_color:'#181B1E',theme_color:'#181B1E'})
  }
})
