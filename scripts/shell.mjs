import {readFileSync,writeFileSync,readdirSync} from 'node:fs'
import {createHash} from 'node:crypto'
const dist=process.env.DAYBOOK_WORKER_BUILD??'dist'
const source=readFileSync('docs/evidence/lucide-react-1.91.0-LICENSE.txt')
if(!source.equals(readFileSync('node_modules/lucide-react/LICENSE')))throw Error('Review the installed Lucide notices before building')
const notices=[source]
for(const name of ['react','react-dom','scheduler']){
  notices.push(Buffer.from('\n\n'+name+'\n'),readFileSync('node_modules/'+name+'/LICENSE'))
}
writeFileSync(dist+'/notices.txt',Buffer.concat(notices))
const paths=['/','/notices.txt','/manifest.webmanifest','/book.svg',...readdirSync(dist+'/assets').filter(f=>/^[\w.-]+\.(js|css)$/.test(f)).map(f=>'/assets/'+f)]
const hash=createHash('sha256')
for (const p of paths) hash.update(readFileSync(dist+(p==='/'?'/index.html':p)))
const worker=readFileSync('web/worker.js','utf8')
writeFileSync(dist+'/sw.js','const files='+JSON.stringify(paths)+', version="daybook-'+hash.update(worker).digest('hex')+'";\n'+worker)
