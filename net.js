/* DDWC live connection. Loaded only on the game site.
   No API key lives in this page: it talks to Solana's public endpoints.
   - Hero lookup: mainnet, read-only.
   - Gold shop: DEVNET test deployment. Nothing here can touch mainnet Gold.
   Exposes window.DDWC_LIVE. */
(function(){
'use strict';
const C={
  cluster:'devnet',
  heroRpc:'https://norrie-k6uju1-fast-mainnet.helius-app.com',   // Helius Secure RPC URL: keyless by design, rate-limited per visitor
  shopRpc:'https://api.devnet.solana.com',
  ddCollection:'2scFxeoURimNCY9msxt6pwARLcAuARkWy9ivbvSbTrJu',   // DeFi Dungeons heroes, mainnet
  team:'6CNDzDvwfPvRDJmEcKmAN7RSNzGLhEELe4AgdN79RswZ',
  program:'BQD8VkfZFo2EWaYvtidRgE5ZRNCeJX585dJVN7mpCDRa',        // DDWC shop, devnet
  mint:'FG6S4VWG6NGZGkSm9nLHDkim58frXMAGWf47DJdw24Nk',           // test Gold, devnet
  core:'CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d',
  token:'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
  ata:'ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL',
  system:'11111111111111111111111111111111'
};
const GOLD=1e9, CONF={commitment:'confirmed'}, sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ERR={0x1770:'No such upgrade',0x1771:'Already at the top level',0x1772:'Every hero slot is already bought',0x1773:'Bad prices',
  0x1774:'The price went up since this page read it. Nothing was burned; check the new price',0x1775:'That was already bought. Nothing more was burned',
  0x1776:'The shop is paused. Nothing was burned',0x1777:'The tower pack changed since this page read it. Nothing was burned',1:'Not enough Gold, or not enough SOL for the fee'};
function explain(msg){
  msg=String(msg||'');
  const m=msg.match(/custom program error: 0x([0-9a-f]+)/i)||msg.match(/"Custom":\s*(\d+)/);
  if(m){const code=m[0].includes('0x')?parseInt(m[1],16):+m[1]; return ERR[code]||('The shop refused it (error '+code+')')}
  if(/no record of a prior credit|insufficient lamports|insufficient funds for (fee|rent)/i.test(msg)) return 'This wallet has no devnet SOL to pay the network fee';
  if(/Blockhash not found|block height exceeded/i.test(msg)) return 'It took too long; try again';
  if(/reject|denied|cancel/i.test(msg)) return 'Cancelled in the wallet';
  return msg.slice(0,140);
}
async function rpc(url,method,params){
  const r=await fetch(url,{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({jsonrpc:'2.0',id:1,method,params})});
  if(!r.ok) throw new Error('The network service answered '+r.status);
  const j=await r.json();
  if(j.error) throw new Error((j.error.message||'RPC error')+(j.error.data&&j.error.data.logs?' '+j.error.data.logs.join(' '):''));
  return j.result;
}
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

/* ---- shop: devnet ---- */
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
  const [cfg,pl,tk,mint]=await accounts([config.toBase58(),player.toBase58(),gold.toBase58(),C.mint]);
  if(!cfg||cfg.length<152) throw new Error('The shop is not set up on '+C.cluster);
  if(!mint||mint.length!==82||mint[44]!==9) throw new Error('Gold is not the token this page expects');   // prices below assume 9 decimals
  // Exact amounts, as the chain holds them. A purchase is built from these and from nothing else, so it can only ever pay what was shown.
  const raw={slotFirst:big(cfg,72),slotNext:big(cfg,80),maxSlots:big(cfg,88),base:big(cfg,96),max:big(cfg,104),pack:big(cfg,112),packSize:big(cfg,120),
             levels:pl?[0,1,2,3].map(i=>big(pl,8+8*i)):[0n,0n,0n,0n],slots:pl?big(pl,40):0n,towers:pl?big(pl,48):0n};
  const paused=big(cfg,144)!==0n, g=n=>Number(n)/GOLD;
  const slotRaw=raw.slots>=raw.maxSlots?null:raw.slots===0n?raw.slotFirst:raw.slotNext<<(raw.slots-1n);
  const levelRaw=l=>BigInt(l)>=raw.max?null:raw.base<<BigInt(l);
  S={wallet,user,P,config,player,gold,joined:!!pl,PK,W,raw,paused,slotRaw,levelRaw};
  return {gold:tk?u64(tk,64)/GOLD:null,levels:raw.levels.map(Number),slots:Number(raw.slots),towers:Number(raw.towers),burned:pl?u64(pl,56)/GOLD:0,joined:!!pl,paused,
          prices:{slotFirst:g(raw.slotFirst),slotNext:g(raw.slotNext),maxSlots:Number(raw.maxSlots),base:g(raw.base),max:Number(raw.max),pack:g(raw.pack),packSize:Number(raw.packSize)},
          slotPrice:slotRaw==null?null:g(slotRaw),
          levelPrice:l=>{const r=levelRaw(l);return r==null?null:g(r)},
          totalBurned:u64(cfg,128)/GOLD,purchases:u64(cfg,136)};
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
async function send(ixs){
  const p=provider(); if(!p||!S||L.address!==S.wallet) throw new Error('Connect a wallet first');
  if(pending) throw new Error('A purchase is still on its way');
  pending=true;
  try{
    const W=S.W, bh=(await rpc(C.shopRpc,'getLatestBlockhash',[CONF])).value;
    const tx=new W.Transaction({feePayer:S.user,blockhash:bh.blockhash,lastValidBlockHeight:bh.lastValidBlockHeight});
    for(const i of ixs) tx.add(i);
    // sign in the wallet, send through our own devnet connection: the wallet's own network setting cannot redirect it
    let signed; try{signed=await p.signTransaction(tx)}catch(e){throw new Error(explain(e&&e.message))}
    const raw=signed.serialize(); let s=''; for(const b of raw) s+=String.fromCharCode(b);
    let sig; try{sig=await rpc(C.shopRpc,'sendTransaction',[btoa(s),{encoding:'base64',preflightCommitment:'confirmed'}])}catch(e){throw new Error(explain(e.message))}
    // From here the purchase may land. Keep asking until it is confirmed, has failed on the chain, or can no longer land
    // (its blockhash has expired). A busy or unreachable network service is not an answer, so it is ignored, never reported as failure.
    const status=async()=>{try{return (await rpc(C.shopRpc,'getSignatureStatuses',[[sig]])).value[0]}catch(_){return undefined}};
    const settled=st=>{ if(st&&st.err) throw new Error(explain(JSON.stringify(st.err))); return !!(st&&st.confirmationStatus&&st.confirmationStatus!=='processed') };
    for(let i=0;i<300;i++){
      await sleep(1000);
      if(settled(await status())) return sig;
      if(i%4===3){
        let h=null; try{h=await rpc(C.shopRpc,'getBlockHeight',[CONF])}catch(_){}
        if(h!=null&&h>bh.lastValidBlockHeight){
          await sleep(1500); const st=await status();
          if(st===undefined) continue;                 // could not ask: keep waiting until the network service answers
          if(settled(st)) return sig;
          if(st===null) throw new Error('It did not go through, and nothing was burned. You can try again');
        }
      }
    }
    throw new Error('The network is not answering. Do not buy again yet: reload the page in a minute to see whether it went through');
  }finally{pending=false}
}
const m=(pubkey,w,s)=>({pubkey,isWritable:!!w,isSigner:!!s});
function ix(tag,args,keys){return new S.W.TransactionInstruction({programId:S.P,keys,data:Uint8Array.from([tag,...args])})}
// what: 'slot' (one more hero slot), 'towers' (one pack of supply towers), or an upgrade track 0..3.
// Each purchase carries the most it will pay and how many the player has now, both exactly as shop() last read them,
// so the chain refuses it if the price went up or if it is the same purchase a second time.
function buy(what){
  if(!S) return Promise.reject(new Error('Connect a wallet first'));
  if(S.paused) return Promise.reject(new Error('The shop is paused'));
  const PK=S.PK, R=S.raw, ixs=[], keys=[m(S.user,0,1),m(S.config,1),m(new PK(C.mint),1),m(S.gold,1),m(S.player,1),m(new PK(C.token))];
  if(!S.joined) ixs.push(ix(2,[],[m(S.user,1,1),m(S.player,1),m(new PK(C.system))]));     // the first purchase creates the player record, in the same transaction
  if(what==='slot'){
    if(S.slotRaw==null) return Promise.reject(new Error(ERR[0x1772]));
    ixs.push(ix(3,[...le64(S.slotRaw),...le64(R.slots)],keys));
  }else if(what==='towers') ixs.push(ix(5,[...le64(R.pack),...le64(R.packSize),...le64(R.towers)],keys));
  else{
    const t=+what; if(!(t>=0&&t<4)) return Promise.reject(new Error(ERR[0x1770]));
    const price=S.levelRaw(R.levels[t]); if(price==null) return Promise.reject(new Error(ERR[0x1771]));
    ixs.push(ix(4,[t,...le64(price),...le64(R.levels[t])],keys));
  }
  return send(ixs);
}
async function addresses(){const m=await slots(),out=[];for(const [k,v] of m)out[v]=k;return out}
const L=window.DDWC_LIVE={cluster:C.cluster,address:null,addresses,hasWallet:()=>!!provider(),connect,heroes,shop,buy,
  TRACKS:[{name:'Combat',note:'+5% damage per level'},{name:'Vitality',note:'+5% troop health per level'},
          {name:'Fortune',note:'Goblins carry 1 more per level'},{name:'Luck',note:'2% per level to fell an ordinary troop in one strike'}]};
})();
