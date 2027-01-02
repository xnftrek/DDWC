/* DDWC offline. Keeps the game's own files on the device so it starts with no connection.
   - The page and its scripts: the network first, so a new build arrives as soon as there is a connection; the kept copy when there is none.
   - Pictures and fonts: the kept copy at once, refreshed in the background.
   - Music (music/, about 8 MB): fetched once the rest is in place, so the first start never waits for it; a kept piece is never
     fetched again. A piece that changes must change its name, or KEEP must.
   Only this site's own files, and only reads. Wallet and chain requests go to other addresses and are never touched or kept. */
const KEEP='ddwc-files-1';
const FILES=['./','index.html','net.js','sound.js','heroes.js','traits.js','addrs.txt','heroes.png','traits.png','gauntlet-bld-1.png','base-bld-1.png','manifest.webmanifest',
  'ddwc-icon-180.png','ddwc-icon-192.png','ddwc-icon-512.png','vendor/solana-web3.iife.min.js','fonts/cinzel-600.woff2','fonts/cinzel-800.woff2',
  'dd/banner.png','dd/btn.png','dd/coin.png','dd/dungeon.jpg','dd/gold.png','dd/panel.png','dd/s0.png','dd/s1.png','dd/s2.png','dd/s3.png',
  'dd/square.jpg','dd/tan.png','dd/tavern.jpg','dd/training.jpg'];
self.addEventListener('install',e=>{self.skipWaiting();
  e.waitUntil(caches.open(KEEP).then(c=>Promise.all(FILES.map(f=>c.add(new Request(f,{cache:'reload'})).catch(()=>{})))))});   // one missing file must not stop the rest
const MUSIC=['band','camp','defeat','fight','gauntlet','march','opening','road','tavern','win'].map(n=>'music/'+n+'.m4a');
const music=()=>caches.open(KEEP).then(async c=>{for(const f of MUSIC){try{if(!await c.match(f))await c.add(f)}catch(_){}}});   // one at a time, and only what is missing
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k.startsWith('ddwc-files-')&&k!==KEEP).map(k=>caches.delete(k)))).then(()=>self.clients.claim()));e.waitUntil(music())});
const put=(req,res)=>{if(res&&res.ok&&res.type==='basic'){const copy=res.clone();caches.open(KEEP).then(c=>c.put(req,copy)).catch(()=>{})}return res};
const kept=req=>caches.match(req,{ignoreSearch:true});
self.addEventListener('fetch',e=>{
  const r=e.request, u=new URL(r.url);
  if(r.method!=='GET'||u.origin!==self.location.origin) return;
  const code=r.mode==='navigate'||/\.(html|js|txt|webmanifest)$/.test(u.pathname)||u.pathname.endsWith('/');
  if(code) e.respondWith(Promise.race([fetch(r,{cache:'no-cache'}).then(res=>put(r,res)),new Promise((_,no)=>setTimeout(no,6000))])
    .catch(()=>kept(r).then(c=>c||(r.mode==='navigate'?kept('index.html'):null)).then(c=>c||fetch(r))));
  else if(u.pathname.includes('/music/')) e.respondWith(kept(r).then(c=>c||fetch(r).then(res=>put(r,res))));
  else e.respondWith(kept(r).then(c=>{const live=fetch(r).then(res=>put(r,res));if(c){live.catch(()=>{});return c}return live}));
});
