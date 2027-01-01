/* DDWC live connection. Loaded only on the game site.
   No API key lives in this page.
   - Hero lookup: mainnet, read-only.
   - Gold shop: MAINNET, since January 2027. A purchase burns real Gold, and only after the player approves it in the wallet.
   Exposes window.DDWC_LIVE. */
(function(){
'use strict';
const C={
  cluster:'mainnet',
  heroRpc:'https://norrie-k6uju1-fast-mainnet.helius-app.com',   // Helius Secure RPC URL: keyless by design, rate-limited per visitor
  shopRpc:'https://norrie-k6uju1-fast-mainnet.helius-app.com',   // the same service; the shop, its records and purchases
  ddCollection:'2scFxeoURimNCY9msxt6pwARLcAuARkWy9ivbvSbTrJu',   // DeFi Dungeons heroes, mainnet
  team:'6CNDzDvwfPvRDJmEcKmAN7RSNzGLhEELe4AgdN79RswZ',
  program:'EibLUQaU6S1pU3kRSSXQQKuemBKC9ZUU6BAxvYwo5ptp',        // DDWC shop, mainnet
  mint:'GoLDDDNBPD72mSCYbC75GoFZ1e97Uczakp8yNi7JHrK4',           // Gold, mainnet
  core:'CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d',
  token:'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
  ata:'ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL',
  system:'11111111111111111111111111111111'
};
const GOLD=1e9, CONF={commitment:'confirmed'}, sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ERR={0x1770:'No such upgrade',0x1771:'Already at the top level',0x1772:'Every hero slot is already bought',0x1773:'Bad prices',
  0x1774:'The price went up since this page read it. Nothing was burned; check the new price',0x1775:'That was already bought. Nothing more was burned',
  0x1776:'The shop is paused. Nothing was burned',0x1777:'The tower pack changed since this page read it. Nothing was burned',1:'Not enough Gold, or not enough SOL for the fee',2015:'That was already bought. Nothing more was burned'};
function explain(msg){
  msg=String(msg||'');
  const m=msg.match(/custom program error: 0x([0-9a-f]+)/i)||msg.match(/"Custom":\s*(\d+)/);
  if(m){const code=m[0].includes('0x')?parseInt(m[1],16):+m[1]; return ERR[code]||('The shop refused it (error '+code+')')}
  if(/no record of a prior credit|insufficient lamports|insufficient funds for (fee|rent)/i.test(msg)) return 'This wallet has not enough SOL for the network fee';
  if(/Blockhash not found|block height exceeded/i.test(msg)) return 'It took too long; try again';
  if(/reject|denied|cancel/i.test(msg)) return 'Cancelled in the wallet';
  return msg.slice(0,140);
}
// Every request gets 15 seconds. An error marked `refused` is the chain's own answer; any other error only means we did not get one.
async function rpc(url,method,params){
  const ac=new AbortController(), timer=setTimeout(()=>ac.abort(),15000);
  let j;
  try{
    const r=await fetch(url,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params}),signal:ac.signal});
    if(!r.ok) throw new Error('The network service answered '+r.status);
    j=await r.json();
  }catch(e){throw new Error(e&&e.name==='AbortError'?'The network service did not answer':(e&&e.message)||'The network service could not be reached')}
  finally{clearTimeout(timer)}
  if(j.error){const e=new Error((j.error.message||'RPC error')+(j.error.data&&j.error.data.logs?' '+j.error.data.logs.join(' '):''));e.refused=true;throw e}
  return j.result;
}
// base58, for reading a transaction's signature off the signed transaction itself
const B58='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz';
function b58(bytes){let n=0n;for(const b of bytes)n=n*256n+BigInt(b);let s='';while(n>0n){s=B58[Number(n%58n)]+s;n/=58n}for(const b of bytes){if(b)break;s='1'+s}return s}
const bytes=b64=>Uint8Array.from(atob(b64),c=>c.charCodeAt(0));
const big=(d,o)=>new DataView(d.buffer,d.byteOffset).getBigUint64(o,true);
const u64=(d,o)=>Number(big(d,o));
const le64=n=>{const b=new Uint8Array(8);new DataView(b.buffer).setBigUint64(0,BigInt(n),true);return [...b]};
async function accounts(keys){           // base58 strings in, Uint8Array|null out
  const out=[];
  for(let i=0;i<keys.length;i+=100){
    const r=await rpc(C.shopRpc,'getMultipleAccounts',[keys.slice(i,i+100),{encoding:'base64',commitment:'confirmed'}]);
    for(const a of r.value) out.push(a?bytes(a.data[0]):null);
  }
  return out;
}

/* ---- heroes: mainnet, read-only ---- */
let addrIdx=null;
async function slots(){
  if(!addrIdx){const t=await(await fetch('addrs.txt')).text();addrIdx=new Map();t.split('\n').forEach((a,i)=>{if(a)addrIdx.set(a,i)})}
  return addrIdx;
}
async function heroes(wallet){
  // Every hero this wallet owns in the DeFi Dungeons collection, live from Helius's index of the chain (one quick request per 1,000 heroes).
  // heroRpc is a Helius "Secure RPC URL": made to sit in a web page, it carries no key. If it fails, the page falls back to the dated snapshot.
  const idx=await slots(), out=[];
  for(let page=1;page<=20;page++){
    const r=await rpc(C.heroRpc,'searchAssets',{ownerAddress:wallet,grouping:['collection',C.ddCollection],page,limit:1000});
    for(const a of r.items||[]){
      if(a.burnt||!a.ownership||a.ownership.owner!==wallet) continue;
      const s=idx.get(a.id); if(s==null) continue;        // identity is the address; the archive supplies art and class
      out.push({slot:s,addr:a.id,play:inPlay(a)});
    }
    if(!r.items||r.items.length<1000) break;
  }
  return out;
}
// "in play" = the hero's freeze is on and held by the DeFi Dungeons team (as the collection's update authority, or by its address)
function inPlay(a){
  const f=a.plugins&&a.plugins.freeze_delegate; if(!f||!f.data||f.data.frozen!==true) return false;
  const au=f.authority||{}; return au.type==='UpdateAuthority'||au.address===C.team;
}

/* ---- shop: mainnet ---- */
let w3p=null;
// The Solana library is loaded only if its bytes are the ones we shipped (web3.js as vendored on 2026-12-20): a swapped file does not run.
const web3=()=>w3p||(w3p=new Promise((res,rej)=>{const s=document.createElement('script');s.src='vendor/solana-web3.iife.min.js';
  s.integrity='sha384-DjHoHg45N+L5RZPO5p+uK874TyHExfoonwFDUKKpozAERZGg+SY8y+ntxvWd672b';s.crossOrigin='anonymous';
  s.onload=()=>res(window.solanaWeb3);s.onerror=()=>{w3p=null;rej(new Error('Could not load the Solana library'))};document.head.appendChild(s)}));
const enc=new TextEncoder();
let S=null;       // keys and state for the wallet last read
// Everything a wallet has bought is one small record. Reading it needs no connection, only the address.
async function shop(wallet){
  const W=await web3(), PK=W.PublicKey, P=new PK(C.program), user=new PK(wallet);
  const pda=(...s)=>PK.findProgramAddressSync(s,P)[0];
  const config=pda(enc.encode('config3')), player=pda(enc.encode('player2'),user.toBytes());
  const gold=PK.findProgramAddressSync([user.toBytes(),new PK(C.token).toBytes(),new PK(C.mint).toBytes()],new PK(C.ata))[0];
  const old=pda(enc.encode('config2'));   // version 2's settings record: no longer used, but its totals are part of the shop's history
  const [cfg,pl,tk,mint,cfg2]=await accounts([config.toBase58(),player.toBase58(),gold.toBase58(),C.mint,old.toBase58()]);
  if(!cfg||cfg.length<152) throw new Error('The shop is not set up on '+C.cluster);
  if(!mint||mint.length!==82||mint[44]!==9) throw new Error('Gold is not the token this page expects');   // prices below assume 9 decimals
  // Exact amounts, as the chain holds them. A purchase is built from these and from nothing else, so it can only ever pay what was shown.
  const raw={slotFirst:big(cfg,72),slotNext:big(cfg,80),maxSlots:big(cfg,88),base:big(cfg,96),max:big(cfg,104),pack:big(cfg,112),packSize:big(cfg,120),
             levels:pl?[0,1,2,3].map(i=>big(pl,8+8*i)):[0n,0n,0n,0n],slots:pl?big(pl,40):0n,towers:pl?big(pl,48):0n};
  const paused=big(cfg,144)!==0n, g=n=>Number(n)/GOLD;
  const slotRaw=raw.slots>=raw.maxSlots?null:raw.slots===0n?raw.slotFirst:raw.slotNext<<(raw.slots-1n);
  const levelRaw=l=>BigInt(l)>=raw.max?null:raw.base<<BigInt(l);
  S={wallet,user,P,config,player,gold,joined:!!pl,PK,W,raw,paused,slotRaw,levelRaw,counts:[...raw.levels,raw.slots,raw.towers].join()};
  return {gold:tk?u64(tk,64)/GOLD:null,levels:raw.levels.map(Number),slots:Number(raw.slots),towers:Number(raw.towers),burned:pl?u64(pl,56)/GOLD:0,joined:!!pl,paused,
          prices:{slotFirst:g(raw.slotFirst),slotNext:g(raw.slotNext),maxSlots:Number(raw.maxSlots),base:g(raw.base),max:Number(raw.max),pack:g(raw.pack),packSize:Number(raw.packSize)},
          slotPrice:slotRaw==null?null:g(slotRaw),
          levelPrice:l=>{const r=levelRaw(l);return r==null?null:g(r)},
          totalBurned:(u64(cfg,128)+(cfg2&&cfg2.length>=144?u64(cfg2,128):0))/GOLD,purchases:u64(cfg,136)+(cfg2&&cfg2.length>=144?u64(cfg2,136):0)};
}

/* ---- wallet ---- */
function provider(){
  const w=window;
  return (w.solflare&&w.solflare.isSolflare&&w.solflare)||(w.phantom&&w.phantom.solana)||w.backpack||w.solana||null;
}
async function connect(){
  const p=provider(); if(!p) throw new Error('No wallet found in this browser');
  let r; try{r=await p.connect()}catch(e){throw new Error(explain(e&&e.message))}
  const pk=p.publicKey||(r&&r.publicKey); if(!pk) throw new Error('The wallet did not share an address');
  L.address=pk.toString(); return L.address;
}
let pending=false;   // one purchase at a time: a second tap while the first is on its way would be a second purchase
const within=(p,ms,msg)=>Promise.race([p,new Promise((_,rej)=>setTimeout(()=>rej(new Error(msg)),ms))]);
// What the player owns now, read fresh: the last word on whether a purchase happened.
async function counts(){
  try{const [pl]=await accounts([S.player.toBase58()]);return pl?[0,1,2,3].map(i=>big(pl,8+8*i)).concat(big(pl,40),big(pl,48)).join():'0,0,0,0,0,0'}catch(_){return null}
}
async function send(ixs){
  const p=provider(); if(!p||!S||L.address!==S.wallet) throw new Error('Connect a wallet first');
  if(pending) throw new Error('A purchase is still on its way');
  pending=true;
  try{
    const W=S.W, before=S.counts, bh=(await rpc(C.shopRpc,'getLatestBlockhash',[CONF])).value;
    const tx=new W.Transaction({feePayer:S.user,blockhash:bh.blockhash,lastValidBlockHeight:bh.lastValidBlockHeight});
    for(const i of ixs) tx.add(i);
    // sign in the wallet, send through our own connection: the wallet's own network setting cannot redirect it
    let signed; try{signed=await within(p.signTransaction(tx),180000,'The wallet did not answer. Nothing was sent')}catch(e){throw new Error(explain(e&&e.message))}
    const raw=signed.serialize(); let s=''; for(const b of raw) s+=String.fromCharCode(b);
    // The signature is known before sending, so a lost answer to "send" does not lose track of the purchase.
    const sig=b58(signed.signature||signed.signatures[0].signature);
    try{await rpc(C.shopRpc,'sendTransaction',[btoa(s),{encoding:'base64',preflightCommitment:'confirmed'}])}
    catch(e){ if(e.refused) throw new Error(explain(e.message)) }      // the chain refused it: nothing was sent. Any other error: it may be on its way
    // From here the purchase may land. Keep asking until it is confirmed, has failed on the chain, or can no longer land
    // (its blockhash has expired). A busy or unreachable network service is not an answer, so it is ignored, never reported as failure.
    const status=async()=>{try{return (await rpc(C.shopRpc,'getSignatureStatuses',[[sig]])).value[0]}catch(_){return undefined}};
    const settled=st=>{ if(st&&st.err) throw new Error(explain(JSON.stringify(st.err))); return !!(st&&st.confirmationStatus&&st.confirmationStatus!=='processed') };
    for(let i=0;i<300;i++){
      await sleep(1000);
      if(settled(await status())) return sig;
      if(i%4===3){
        let h=null; try{h=await rpc(C.shopRpc,'getBlockHeight',[CONF])}catch(_){}
        if(h!=null&&h>bh.lastValidBlockHeight+10){                   // well past the last block it could land in
          await sleep(3000); const st=await status();
          if(st===undefined) continue;                               // could not ask: keep waiting until the network service answers
          if(settled(st)) return sig;
          // No trace of it. Before saying so, look at what the player owns: that cannot be wrong about whether Gold was burned.
          const now=await counts();
          if(now===null) continue;
          if(now!==before) return sig;
          throw new Error('It did not go through, and nothing was burned. You can try again');
        }
      }
    }
    throw new Error('The network is not answering. Do not buy again yet: reload the page in a minute to see whether it went through');
  }finally{pending=false}
}
const m=(pubkey,w,s)=>({pubkey,isWritable:!!w,isSigner:!!s});
function ix(tag,args,keys){return new S.W.TransactionInstruction({programId:S.P,keys,data:Uint8Array.from([tag,...args])})}
// what: 'slot' (one more hero slot), 'towers' (packs of favours: one, or as many as the second argument says), or an upgrade track 0..3.
// Each purchase carries the most it will pay and how many the player has now, both exactly as shop() last read them,
// so the chain refuses it if the price went up or if it is the same purchase a second time.
function buy(what,packs){
  if(!S) return Promise.reject(new Error('Connect a wallet first'));
  if(S.paused) return Promise.reject(new Error('The shop is paused'));
  const PK=S.PK, R=S.raw, ixs=[], keys=[m(S.user,0,1),m(S.config,1),m(new PK(C.mint),1),m(S.gold,1),m(S.player,1),m(new PK(C.token))];
  if(!S.joined) ixs.push(ix(2,[],[m(S.user,1,1),m(S.player,1),m(new PK(C.system))]));     // the first purchase creates the player record, in the same transaction
  if(what==='slot'){
    if(S.slotRaw==null) return Promise.reject(new Error(ERR[0x1772]));
    ixs.push(ix(3,[...le64(S.slotRaw),...le64(R.slots)],keys));
  }else if(what==='towers'){                        // packs: each one says how many the player holds before it, so the same transaction cannot land twice
    const n=Math.floor(+packs)||1; if(!(n>=1&&n<=8)) return Promise.reject(new Error('Too many at once'));
    for(let i=0;i<n;i++) ixs.push(ix(5,[...le64(R.pack),...le64(R.packSize),...le64(R.towers+BigInt(i)*R.packSize)],keys));
  }
  else{
    const t=+what; if(!(t>=0&&t<4)) return Promise.reject(new Error(ERR[0x1770]));
    const price=S.levelRaw(R.levels[t]); if(price==null) return Promise.reject(new Error(ERR[0x1771]));
    ixs.push(ix(4,[t,...le64(price),...le64(R.levels[t])],keys));
  }
  return send(ixs);
}
/* ---- top burners ----
   Every player's record holds the Gold that wallet has burned, but not the wallet's address: the record's own address is made
   from it and cannot be turned back. So the wallet is read from the record's first transaction (whoever paid for it), and then
   proved: the record's address is made again from that wallet and must come out the same. A proven pair never changes, so it is
   kept on the device and asked for only once. */
const PLAYER_KIND='cdde7007a59bceda';   // the first eight bytes of every player2 record
let topAt=0, topKeep=null;
async function top(wallet,fresh){
  if(!fresh&&topKeep&&Date.now()-topAt<60000&&topKeep.wallet===(wallet||'')) return topKeep;
  const W=await web3(), PK=W.PublicKey, P=new PK(C.program), hex=d=>[...d.subarray(0,8)].map(b=>b.toString(16).padStart(2,'0')).join('');
  const pdaOf=w=>PK.findProgramAddressSync([enc.encode('player2'),new PK(w).toBytes()],P)[0].toBase58();
  const all=await rpc(C.shopRpc,'getProgramAccounts',[C.program,{encoding:'base64',commitment:'confirmed',filters:[{dataSize:64}]}]);
  const recs=all.map(a=>({key:a.pubkey,d:bytes(a.account.data[0])})).filter(r=>r.d.length===64&&hex(r.d)===PLAYER_KIND)
    .map(r=>({key:r.key,burned:u64(r.d,56)/GOLD})).filter(r=>r.burned>0).sort((a,b)=>b.burned-a.burned||(a.key<b.key?-1:1));
  let known={}; try{known=JSON.parse(localStorage.getItem('ddwc.owners')||'{}')||{}}catch(_){known={}}
  let mine=''; if(wallet) try{mine=pdaOf(wallet);known[mine]=wallet}catch(_){mine=''}
  const rows=recs.slice(0,10);
  for(const r of rows){
    if(typeof known[r.key]==='string'){r.wallet=known[r.key];continue}
    try{
      const sg=await rpc(C.shopRpc,'getSignaturesForAddress',[r.key,{limit:1000,commitment:'confirmed'}]);
      if(!sg.length||sg.length>=1000) continue;                      // too long a history to find its start in one request: left unnamed
      const tx=await rpc(C.shopRpc,'getTransaction',[sg[sg.length-1].signature,{encoding:'json',commitment:'confirmed',maxSupportedTransactionVersion:0}]);
      const m=tx&&tx.transaction&&tx.transaction.message, n=m&&m.header?m.header.numRequiredSignatures:0;
      for(const k of (m?m.accountKeys:[]).slice(0,n)) if(pdaOf(k)===r.key){r.wallet=known[r.key]=k;break}
    }catch(_){}
  }
  try{localStorage.setItem('ddwc.owners',JSON.stringify(known))}catch(_){}
  const at=mine?recs.findIndex(r=>r.key===mine):-1;
  topAt=Date.now();
  return topKeep={wallet:wallet||'',players:recs.length,rows:rows.map(r=>({wallet:r.wallet||null,burned:r.burned,you:r.key===mine})),you:at<0?null:{rank:at+1,burned:recs[at].burned}};
}
async function addresses(){const m=await slots(),out=[];for(const [k,v] of m)out[v]=k;return out}
const L=window.DDWC_LIVE={cluster:C.cluster,address:null,addresses,hasWallet:()=>!!provider(),connect,heroes,shop,buy,top,
  TRACKS:[{name:'Combat',note:'+5% damage per level'},{name:'Vitality',note:'+5% troop health per level'},
          {name:'Fortune',note:'Goblins carry 1 more per level'},{name:'Luck',note:'2% per level to fell an ordinary troop in one strike'}]};
})();
