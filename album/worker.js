/* The album's gatekeeper. It answers only under /album/api/; everything else on the site is plain files.
   A visitor is let in when (1) their wallet signed a short free message within the last 30 days, and (2) that wallet once burned
   the album's price in Gold with the note below, which is read from Solana mainnet. Nothing is stored and there is no secret:
   the signed message itself is the pass, kept in a cookie. The tracks are in a private R2 bucket, bound as ALBUM. */
const MINT='GoLDDDNBPD72mSCYbC75GoFZ1e97Uczakp8yNi7JHrK4', TOKEN='TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
      MEMO='MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr', NOTE='ddwc-album-1',
      PRICE=1000n*1000000000n,     // the least a burn must be. Raising it later would lock out earlier buyers: add a date rule first
      TRACKS=11, PASS_DAYS=30, HEAD='DDWC album: One More Stone', COOKIE='ddwc_album',
      RPCS=['https://norrie-k6uju1-fast-mainnet.helius-app.com','https://api.mainnet-beta.solana.com'];
const TITLES=['The Tavern Band Leads a Simple Life','The Goblin Yard','One More Stone','The Tavern Band','Gauntlet','March','The Old Keep','Battle','Battle High','The Old Keep is Defeated','Lanterns Down the Hill'];
const B58='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
function unb58(s){
  if(typeof s!=='string'||!s||s.length>90) return null;
  let n=0n; for(const c of s){const i=B58.indexOf(c); if(i<0) return null; n=n*58n+BigInt(i)}
  const out=[]; while(n>0n){out.unshift(Number(n&255n)); n>>=8n}
  for(const c of s){if(c!=='1') break; out.unshift(0)}
  return Uint8Array.from(out);
}
const unb64=s=>{try{return Uint8Array.from(atob(s),c=>c.charCodeAt(0))}catch(_){return null}};
const json=(o,status=200,extra={})=>new Response(JSON.stringify(o),{status,headers:{'content-type':'application/json','cache-control':'no-store',...extra}});

// The pass: {w: wallet, m: the message, s: its signature in base64, t: the burn's transaction}. Returns null, or why it is no good.
async function passProblem(p,host,now){
  if(!p||typeof p.w!=='string'||typeof p.m!=='string'||typeof p.s!=='string'||p.m.length>400) return 'bad-request';
  const key=unb58(p.w), sig=unb64(p.s); if(!key||key.length!==32||!sig||sig.length!==64) return 'bad-request';
  const l=p.m.split('\n');
  if(l.length!==5||l[0]!==HEAD||l[2]!=='Wallet: '+p.w||l[3]!=='Site: '+host||!l[4].startsWith('Date: ')) return 'bad-request';
  const at=Date.parse(l[4].slice(6));
  if(!(at<=now+600000)||!(now-at<=PASS_DAYS*86400000)) return 'expired';
  try{const k=await crypto.subtle.importKey('raw',key,{name:'Ed25519'},false,['verify']);
    if(!await crypto.subtle.verify({name:'Ed25519'},k,sig,new TextEncoder().encode(p.m))) return 'bad-signature'}
  catch(_){return 'bad-signature'}
  return null;
}
async function rpc(env,method,params){
  const list=env.RPC?String(env.RPC).split(','):RPCS;
  for(const url of list){
    try{const r=await fetch(url.trim(),{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params}),signal:AbortSignal.timeout(8000)});
      if(!r.ok) continue; const j=await r.json(); if(j&&'result' in j) return j.result}
    catch(_){}
  }
  throw new Error('network');
}
// Is this transaction a finished burn of at least the price, of real Gold, by this wallet, with the album's note?
async function isBurn(env,wallet,tx){
  const raw=unb58(tx); if(!raw||raw.length!==64) return false;
  const t=await rpc(env,'getTransaction',[tx,{encoding:'jsonParsed',commitment:'confirmed',maxSupportedTransactionVersion:0}]);
  if(!t||!t.meta||t.meta.err!==null) return false;
  const ins=t.transaction.message.instructions||[];
  const burned=ins.some(i=>{
    if(i.programId!==TOKEN||!i.parsed||!i.parsed.info) return false;
    const f=i.parsed.info, k=i.parsed.type; let a;
    if(k==='burn') a=f.amount; else if(k==='burnChecked') a=f.tokenAmount&&f.tokenAmount.amount; else return false;
    try{return f.mint===MINT&&f.authority===wallet&&BigInt(a)>=PRICE}catch(_){return false}
  });
  return burned&&ins.some(i=>i.programId===MEMO&&i.parsed===NOTE);
}
const KNOWN=new Map();      // wallet -> the burn's transaction, for as long as this copy of the Worker lives
async function findBurn(env,wallet,hint){
  const had=KNOWN.get(wallet); if(had) return had;
  const keep=tx=>{if(KNOWN.size>5000) KNOWN.clear(); KNOWN.set(wallet,tx); return tx};
  if(hint&&await isBurn(env,wallet,hint)) return keep(hint);
  let before;
  for(let page=0;page<5;page++){      // the wallet's last 5,000 transactions; older ones need the transaction given by hand
    const o={limit:1000,commitment:'confirmed'}; if(before) o.before=before;
    const sigs=await rpc(env,'getSignaturesForAddress',[wallet,o]); if(!Array.isArray(sigs)) break;
    for(const s of sigs) if(!s.err&&s.memo&&s.memo.includes(NOTE)&&await isBurn(env,wallet,s.signature)) return keep(s.signature);
    if(sigs.length<1000) break; before=sigs[sigs.length-1].signature;
  }
  return null;
}
function readPass(request){
  const c=(request.headers.get('cookie')||'').split(';').map(s=>s.trim()).find(s=>s.startsWith(COOKIE+'='));
  if(!c) return null;
  try{return JSON.parse(atob(c.slice(COOKIE.length+1).replace(/-/g,'+').replace(/_/g,'/')))}catch(_){return null}
}
const cookie=(value,age)=>`${COOKIE}=${value}; Path=/album/api; Max-Age=${age}; HttpOnly; Secure; SameSite=Strict`;
// The wallet a request may play the album for, or null
async function allowed(request,env,host){
  const p=readPass(request); if(!p||await passProblem(p,host,Date.now())) return null;
  try{return await findBurn(env,p.w,p.t)?p.w:null}catch(_){return null}
}
// Which tracks the storage holds: names only, for anyone, so a missing upload shows without a purchase. Looked at once a minute at most.
let SEEN=null;
async function health(env){
  if(!env.ALBUM) return {ok:false,storage:false,missing:[]};
  if(SEEN&&Date.now()-SEEN.at<60000) return SEEN.v;
  const missing=[];
  for(let i=1;i<=TRACKS;i++){const n=String(i).padStart(2,'0'); if(!await env.ALBUM.head(n+'.m4a')) missing.push(n)}
  SEEN={at:Date.now(),v:{ok:!missing.length,storage:true,missing}}; return SEEN.v;
}
async function track(request,env,n,save){
  if(!env.ALBUM) return json({ok:false,reason:'no-storage'},503);
  let o; try{o=await env.ALBUM.get(n+'.m4a',{range:request.headers})}catch(_){return new Response(null,{status:416})}
  if(!o) return json({ok:false,reason:'no-track'},404);
  const h=new Headers({'content-type':'audio/mp4','accept-ranges':'bytes','cache-control':'private, max-age=3600','etag':o.httpEtag,'x-content-type-options':'nosniff',
    'content-disposition':save?`attachment; filename="One More Stone - ${n} - ${TITLES[Number(n)-1]}.m4a"`:'inline'});
  let status=200, len=o.size;
  if(request.headers.has('range')&&o.range){
    const r=o.range; let off;
    if(r.suffix!=null){len=Math.min(r.suffix,o.size); off=o.size-len} else {off=r.offset||0; len=r.length!=null?r.length:o.size-off}
    h.set('content-range',`bytes ${off}-${off+len-1}/${o.size}`); status=206;
  }
  h.set('content-length',String(len));
  return new Response(request.method==='HEAD'?null:o.body,{status,headers:h});
}
export default {
  async fetch(request,env){
    const url=new URL(request.url), path=url.pathname, host=url.host;
    if(!path.startsWith('/album/api/')) return env.ASSETS.fetch(request);
    try{
      if(path==='/album/api/status'&&request.method==='GET'){
        const w=await allowed(request,env,host); return json({unlocked:!!w,wallet:w,tracks:TRACKS,price:String(PRICE/1000000000n),storage:!!env.ALBUM});
      }
      if(path==='/album/api/unlock'&&request.method==='POST'){
        let b; try{b=await request.json()}catch(_){return json({ok:false,reason:'bad-request'},400)}
        const p={w:b&&b.wallet,m:b&&b.message,s:b&&b.signature}, why=await passProblem(p,host,Date.now());
        if(why) return json({ok:false,reason:why},why==='bad-request'?400:401);
        let tx; try{tx=await findBurn(env,p.w,typeof b.tx==='string'?b.tx:null)}catch(_){return json({ok:false,reason:'network'},502)}
        if(!tx) return json({ok:false,reason:'no-burn'},402);
        p.t=tx;
        const v=btoa(JSON.stringify(p)).replace(/\+/g,'-').replace(/\//g,'_');
        return json({ok:true,wallet:p.w,tx},200,{'set-cookie':cookie(v,PASS_DAYS*86400)});
      }
      if(path==='/album/api/health'&&request.method==='GET') return json(await health(env));
      if(path==='/album/api/lock'&&request.method==='POST') return json({ok:true},200,{'set-cookie':cookie('',0)});
      const m=/^\/album\/api\/track\/(\d\d)$/.exec(path);
      if(m&&(request.method==='GET'||request.method==='HEAD')){
        const n=Number(m[1]); if(n<1||n>TRACKS) return json({ok:false,reason:'no-track'},404);
        if(!await allowed(request,env,host)) return json({ok:false,reason:'locked'},401);
        return track(request,env,m[1],url.searchParams.has('download'));
      }
      return json({ok:false,reason:'not-found'},404);
    }catch(_){return json({ok:false,reason:'error'},500)}
  }
};
