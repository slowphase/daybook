export type Item={id:string;kind:string;label:string;x:number;y:number;width:number;height:number;angle:number;seats:string[]}
export type Place={member:string;seat:string;locked:boolean}
export type Student={id:string;first:string;surname:string}
export type Version={version:number;name:string;day:string;layout:number;places:Place[];roster:Student[]}
export type Plan={id:string;course:string;year:string;archived:number;selected:number;versions:Version[]}
export type Room={layouts:{version:number;items:Item[]}[];plans:Plan[]}
export const fresh=()=>crypto.randomUUID().replaceAll('-','')
export const library:Record<string,number>={
  'Single desk':1,'Double desk':2,'Laboratory bench':4,'Group table':4,'Teacher desk':0,
  Custom:1,Whiteboard:0,Door:0,Cupboard:0,Fixture:0
}
export function furniture(kind:string,x:number,y:number):Item{
  const count=library[kind]
  const [width,height]=kind==='Whiteboard'?[420,68]:kind==='Group table'?[292,200]:
    kind==='Laboratory bench'?[502,126]:kind==='Door'?[70,100]:count===1?[158,106]:[242,102]
  return {kind,x,y,label:kind,width,height,id:fresh(),angle:0,seats:Array.from({length:count},fresh)}
}
export const starters=['Traditional rows','Laboratory benches','Group tables','Horseshoe']
export function starter(name:string){
  const items=[furniture('Whiteboard',390,24),furniture('Teacher desk',50,35)]
  const add=(kind:string,x:number,y:number)=>items.push(furniture(kind,x,y))
  if(name===starters[0])for(let j=0;j<4;j++)for(let i=0;i<5;i++)add('Single desk',70+226*i,186+161*j)
  if(name===starters[1])for(let j=0;j<3;j++)for(let i=0;i<2;i++)add('Laboratory bench',52+592*i,187+225*j)
  if(name===starters[2])for(let j=0;j<2;j++)for(let i=0;i<3;i++)add('Group table',72+382*i,200+324*j)
  if(name===starters[3]){
    for(let j=0;j<4;j++)for(const x of [64,978])add('Single desk',x,154+137*j)
    for(let i=0;i<4;i++)add('Single desk',234+i*190,684)
  }
  return items
}
export const seats=(items:Item[])=>items.flatMap(i=>i.seats)
export function assign(places:Place[],member:string,seat:string){
  const before=places.find(p=>p.member===member),there=places.find(p=>p.seat===seat)
  if(!member||before?.locked||there?.locked)return places
  const next=places.filter(p=>p!==before&&p!==there)
  if(seat)next.push({member,seat,locked:false})
  if(there&&before)next.push({...there,seat:before.seat})
  return next
}
export function randomise(places:Place[],roster:Student[],ids:string[]){
  const fixed=places.filter(p=>p.locked)
  const shuffled=<T,>(list:T[])=>{
    for(let i=list.length-1;i>0;i--){
      const j=Math.floor(Math.random()*(i+1))
      ;[list[i],list[j]]=[list[j],list[i]]
    }
    return list
  }
  const open=shuffled(ids.filter(id=>!fixed.some(p=>p.seat===id)))
  const free=shuffled(roster.filter(r=>!fixed.some(p=>p.member===r.id)))
  return fixed.concat(free.slice(0,open.length).map((r,i)=>({member:r.id,seat:open[i],locked:false})))
}

// Use the entire effective roster, including unseated classmates. Never key
// placements by these labels. Exact namesakes need a final local tie-break.
export function automaticNames(students:Student[]){
  const labels=new Map<string,string>()
  const fold=(s:string)=>s.trim().normalize('NFC').toLocaleLowerCase('en-AU')
  const groups=new Map<string,Student[]>()
  for(const student of students){
    const first=fold(student.first)
    if(!groups.has(first))groups.set(first,[])
    groups.get(first)!.push(student)
  }
  const letters=new Intl.Segmenter('en-AU',{granularity:'grapheme'})
  for(const group of groups.values()){
    if(group.length===1){
      labels.set(group[0].id,group[0].first)
      continue
    }
    const surnames=new Map<string,string[]>()
    for(const student of group){
      const key=fold(student.surname)
      if(!surnames.has(key))surnames.set(key,[])
      surnames.get(key)!.push(student.id)
    }
    for(const student of group){
      const key=fold(student.surname),same=surnames.get(key)!
      let suffix=student.surname
      if(same.length>1){
        suffix+=' ('+(same.sort().indexOf(student.id)+1)+')'
      }else{
        let prefix=''
        for(const {segment} of letters.segment(student.surname)){
          prefix+=segment
          if(fold(prefix)===key)break
          if(!Array.from(surnames.keys()).some(other=>other!==key&&other.startsWith(fold(prefix)))){
            suffix=prefix+'.'
            break
          }
        }
      }
      labels.set(student.id,student.first+' '+suffix)
    }
  }
  return labels
}

// Called only after wrapping the complete label at the compact size failed.
// Keep a distinguishing ending intact when the first name needs shortening.
export function fitLabel(label:string,ending:string,fits:(candidate:string)=>boolean){
  const segmenter=new Intl.Segmenter('en-AU',{granularity:'grapheme'})
  const split=(value:string)=>Array.from(segmenter.segment(value),s=>s.segment)
  const main=split(ending?label.slice(0,-ending.length):label)
  function longest(parts:string[],candidate:(count:number)=>string){
    let low=1,high=parts.length,best=''
    while(low<=high){
      const mid=Math.floor((low+high)/2),value=candidate(mid)
      if(fits(value)){best=value;low=mid+1}
      else high=mid-1
    }
    return best
  }
  if(ending){
    // Prefer whole given names to fragments of a middle name on narrow desks.
    const words=main.join('').split(/\s+/u)
    if(words.length>1){
      const phrase=longest(words,n=>words.slice(0,n).join(' ')+'…'+ending)
      if(phrase)return phrase
    }
  }
  const shortened=longest(main,n=>main.slice(0,n).join('').trimEnd()+'…'+ending)
  if(shortened)return shortened.replace(/[-–,]+…/u,'…')
  // A shared surname prefix can itself be wider than the seat. Its final
  // graphemes carry the difference, including any exact-namesake suffix.
  const tail=split(ending.trim())
  return longest(tail,n=>main[0]+'…'+tail.slice(-n).join(''))||main[0]+'…'
}
