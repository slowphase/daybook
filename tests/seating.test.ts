import {test,expect} from 'vitest'
import {automaticNames,fitLabel,assign,randomise,seats,starter,starters,type Place} from '../web/room'

for(const name of starters)test(name+' stable unique geometry',()=>{
  const items=starter(name)
  const ids=[...items.map(i=>i.id),...seats(items)]
  expect(new Set(ids).size).toBe(ids.length)
  expect(seats(starter(name)).some(id=>ids.includes(id))).toBe(false)
  for(const item of items){
    expect(item.x+item.width).toBeLessThanOrEqual(1200)
    expect(item.y+item.height).toBeLessThanOrEqual(840)
  }
})
for(const count of [0,1,4,7,32])test('locked shuffle + tray with '+count+' students',()=>{
  const roster=Array.from({length:count},(_,i)=>({first:'Kai',surname:'Example',id:String(i)}))
  const ids=['x','y','z','a']
  const fixed={seat:'x',member:'0',locked:true}
  let places:Place[]=count?[fixed]:[]
  for(let i=0;i<75;i++){
    places=randomise(places,roster,ids)
    if(count)expect(places).toContainEqual(fixed)
    expect(places).toHaveLength(Math.min(count,4))
    expect(new Set(places.map(p=>p.seat)).size).toBe(places.length)
    const assigned=places.map(p=>p.member)
    const tray=roster.filter(r=>!assigned.includes(r.id))
    expect([...assigned,...tray.map(r=>r.id)].sort()).toEqual(roster.map(r=>r.id).sort())
    if(count>1){
      expect(assign(places,'1','x')).toBe(places)
      expect(assign(places,'0','y')).toBe(places)
      places=assign(places,'1','z')
      expect(places.find(p=>p.member==='1')?.seat).toBe('z')
    }
  }
})

test('automatic seating labels use only the necessary surname prefix',()=>{
  const roster=['Bell','Bennett','Chen','Benson','Li','Lim'].map((surname,i)=>({id:String(i),first:'Eden',surname}))
  const labels=automaticNames([...roster,{first:'Kai',surname:'Bell',id:'6'}])
  expect([...labels.values()]).toEqual(['Eden Bel.','Eden Benn.','Eden C.','Eden Bens.','Eden Li','Eden Lim','Kai'])
  expect(automaticNames(roster.slice(0,1)).get('0')).toBe('Eden')
})
test('automatic seating labels preserve graphemes and break exact ties consistently',()=>{
  const students=[{first:'Zoë',surname:'A\u0301lvarez',id:'1'},{first:'Zoe\u0308',surname:'Brown',id:'2'},
    {first:'Kai',surname:'Gray',id:'4'},{first:'KAI',surname:'Gray',id:'3'}]
  const labels=automaticNames(students)
  expect(labels.get('1')).toBe('Zoë A\u0301.')
  expect(labels.get('2')).toBe('Zoe\u0308 B.')
  expect(labels.get('4')).toBe('Kai Gray (2)')
  expect(labels.get('3')).toBe('KAI Gray (1)')
  expect(automaticNames(students.reverse())).toEqual(labels)
})

test('short labels keep surname distinctions and exact-name suffixes',()=>{
  expect(fitLabel('Alexandria Catherine Ben.',' Ben.',v=>v.length<=20)).toBe('Alexandria… Ben.')
  const fits=(s:string)=>s.length<=10
  for(const suffix of [' B.',' Ben.',' Bel.',' Gray (1)',' Gray (2)']){
    const label=fitLabel('Alexandria Catherine'+suffix,suffix,fits)
    expect(label).toContain('…')
    expect(label.endsWith(suffix.trim())).toBe(true)
    expect(fits(label)).toBe(true)
  }
  expect(fitLabel('E\u0301lodie','',v=>v.length<=4)).toBe('E\u0301l…')
})
