self.addEventListener("install",e=>e.waitUntil(caches.open(version).then(c=>c.addAll(files.map(p=>new Request(p,{credentials:"omit"}))))))
self.addEventListener("activate",e=>e.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(k=>k.startsWith("daybook-")&&k!==version).map(k=>caches.delete(k))))))
self.addEventListener("fetch",e=>{
  const u=new URL(e.request.url)
  if (e.request.method!=="GET" || u.origin!==self.location.origin || u.search || !files.includes(u.pathname)) return
  e.respondWith(caches.open(version).then(async c=>(await c.match(u.pathname))||fetch(e.request)))
})
