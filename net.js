/* DDWC live connection. Loaded only on the game site.
   No API key lives in this page: it talks to Solana's public endpoints.
   - Hero lookup: mainnet, read-only.
   - Gold shop: DEVNET test deployment. Nothing here can touch mainnet Gold.
   Exposes window.DDWC_LIVE. */
(function(){
'use strict';
const C={
  cluster:'devnet',
  heroRpc:'https://api.mainnet-beta.solana.com',
  shopRpc:'https://api.devnet.solana.com',
  ddCollection:'2scFxeoURimNCY9msxt6pwARLcAuARkWy9ivbvSbTrJu',   // DeFi Dungeons heroes, mainnet
  team:'6CNDzDvwfPvRDJmEcKmAN7RSNzGLhEELe4AgdN79RswZ',
  program:'BQD8VkfZFo2EWaYvtidRgE5ZRNCeJX585dJVN7mpCDRa',        // DDWC shop, devnet
  mint:'FG6S4VWG6NGZGkSm9nLHDkim58frXMAGWf47DJdw24Nk',           // test Gold, devnet
  collection:'GTVY482tjyYfN9s4YWrXi8J9dsC3SZycofFVcrrQ9kYh',     // test hero copies, devnet
  mirror:true,   // devnet: a hero is represented by a test copy whose name is the real hero's address. Mainnet: false.
  core:'CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d',
  token:'TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA',
  ata:'ATokenGPvbdGVxr1b2hvZbsiqW5xWH25efTNsLJA8knL',
  system:'11111111111111111111111111111111'
};
const GOLD=1e9, CONF={commitment:'confirmed'}, sleep=ms=>new Promise(r=>setTimeout(r,ms));
const ERR={0x1770:'That is not a hero asset',0x1771:'That hero is not in this wallet',0x1772:'That hero is not from the right collection',
           0x1773:'No such upgrade',0x1774:'Already at the top level',0x1775:'Bad prices',1:'Not enough Gold'};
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
const u64=(d,o)=>Number(new DataView(d.buffer,d.byteOffset).getBigUint64(o,true));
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
  const idx=await slots(), W=await web3(), team=new W.PublicKey(C.team).toBytes(), out=[];
  // every Core asset this wallet owns in the DeFi Dungeons collection, straight from the chain
  const r=await rpc(C.heroRpc,'getProgramAccounts',[C.core,{encoding:'base64',filters:[{memcmp:{offset:1,bytes:wallet}},{memcmp:{offset:34,bytes:C.ddCollection}}]}]);
  for(const a of r){
    const s=idx.get(a.pubkey); if(s==null) continue;      // identity is the address; the archive supplies art and class
    out.push({slot:s,addr:a.pubkey,play:inPlay(bytes(a.account.data[0]),team)});
  }
  return out;
}
// "in play" = the hero's freeze is on and held by the DeFi Dungeons team's authority
function inPlay(d,team){
  try{
    if(d[0]!==1) return false;
    const v=new DataView(d.buffer,d.byteOffset); let i=66;
    i+=4+v.getUint32(i,true); i+=4+v.getUint32(i,true);          // name, uri
    i+=d[i]===1?9:1;                                              // optional sequence number
    if(i>=d.length||d[i]!==3) return false;                       // plugin header
    let j=Number(v.getBigUint64(i+1,true)); if(j>=d.length||d[j]!==4) return false;
    const n=v.getUint32(j+1,true); j+=5;
    for(let k=0;k<n;k++){
      const typ=d[j],auth=d[j+1]; j+=2; let isTeam=false;
      if(auth===3){isTeam=team.every((b,x)=>d[j+x]===b); j+=32}
      const off=Number(v.getBigUint64(j,true)); j+=8;
      if(typ===1&&d[off+1]===1) return auth===2||isTeam;
    }
  }catch(_){}
  return false;
}

/* ---- shop: devnet ---- */
let w3p=null;
const web3=()=>w3p||(w3p=new Promise((res,rej)=>{const s=document.createElement('script');s.src='vendor/solana-web3.iife.min.js';
  s.onload=()=>res(window.solanaWeb3);s.onerror=()=>{w3p=null;rej(new Error('Could not load the Solana library'))};document.head.appendChild(s)}));
const enc=new TextEncoder();
let S=null;       // keys and state for the wallet last read
async function shop(wallet,heroAddrs){
  const W=await web3(), PK=W.PublicKey, P=new PK(C.program), user=new PK(wallet);
  const pda=(...s)=>PK.findProgramAddressSync(s,P)[0];
  const config=pda(enc.encode('config')), player=pda(enc.encode('player'),user.toBytes());
  const gold=PK.findProgramAddressSync([user.toBytes(),new PK(C.token).toBytes(),new PK(C.mint).toBytes()],new PK(C.ata))[0];
  const [cfg,pl,tk]=await accounts([config.toBase58(),player.toBase58(),gold.toBase58()]);
  if(!cfg) throw new Error('The shop is not set up on '+C.cluster);
  const prices={unlock:u64(cfg,104)/GOLD,base:u64(cfg,112)/GOLD,step:u64(cfg,120)/GOLD,max:u64(cfg,128)};
  const levels=pl?[0,1,2,3].map(i=>u64(pl,40+8*i)):[0,0,0,0];
  // which asset stands for each hero
  const asset=new Map();
  if(C.mirror){
    const r=await rpc(C.shopRpc,'getProgramAccounts',[C.core,{encoding:'base64',commitment:'confirmed',filters:[{memcmp:{offset:1,bytes:wallet}},{memcmp:{offset:34,bytes:C.collection}}]}]);
    for(const a of r){const d=bytes(a.account.data[0]); if(d[0]!==1||d[33]!==2) continue;
      const n=new DataView(d.buffer).getUint32(66,true); asset.set(new TextDecoder().decode(d.subarray(70,70+n)),a.pubkey)}
  }else for(const h of heroAddrs) asset.set(h,h);
  const have=heroAddrs.filter(h=>asset.has(h));
  const recs=have.map(h=>pda(enc.encode('hero'),user.toBytes(),new PK(asset.get(h)).toBytes()).toBase58());
  const got=await accounts(recs), unlocked=new Set(have.filter((h,i)=>got[i]));
  S={wallet,user,P,config,player,gold,joined:!!pl,asset,PK,W};
  return {gold:tk?u64(tk,64)/GOLD:null,levels,burned:pl?u64(pl,72)/GOLD:0,prices,joined:!!pl,unlocked,asset,
          totalBurned:u64(cfg,136)/GOLD};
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
async function send(ixs){
  const p=provider(); if(!p||!S||L.address!==S.wallet) throw new Error('Connect a wallet first');
  const W=S.W, bh=(await rpc(C.shopRpc,'getLatestBlockhash',[CONF])).value;
  const tx=new W.Transaction({feePayer:S.user,blockhash:bh.blockhash,lastValidBlockHeight:bh.lastValidBlockHeight});
  for(const i of ixs) tx.add(i);
  // sign in the wallet, send through our own devnet connection: the wallet's own network setting cannot redirect it
  let signed; try{signed=await p.signTransaction(tx)}catch(e){throw new Error(explain(e&&e.message))}
  const raw=signed.serialize(); let s=''; for(const b of raw) s+=String.fromCharCode(b);
  let sig; try{sig=await rpc(C.shopRpc,'sendTransaction',[btoa(s),{encoding:'base64',preflightCommitment:'confirmed'}])}catch(e){throw new Error(explain(e.message))}
  for(let i=0;i<45;i++){
    await sleep(1000);
    const st=(await rpc(C.shopRpc,'getSignatureStatuses',[[sig]])).value[0];
    if(st){ if(st.err) throw new Error(explain(JSON.stringify(st.err))); if(st.confirmationStatus!=='processed') return sig }
  }
  throw new Error('Not confirmed yet; check again in a moment');
}
const m=(pubkey,w,s)=>({pubkey,isWritable:!!w,isSigner:!!s});
function ix(tag,args,keys){return new S.W.TransactionInstruction({programId:S.P,keys,data:Uint8Array.from([tag,...args])})}
function unlock(heroAddr){
  const a=S&&S.asset.get(heroAddr); if(!a) return Promise.reject(new Error('This hero has no test copy on devnet'));
  const PK=S.PK, hero=new PK(a), rec=PK.findProgramAddressSync([enc.encode('hero'),S.user.toBytes(),hero.toBytes()],S.P)[0];
  return send([ix(3,[],[m(S.user,1,1),m(S.config,1),m(new PK(C.mint),1),m(S.gold,1),m(hero),m(rec,1),m(new PK(C.token)),m(new PK(C.system))])]);
}
function buy(track){
  if(!S) return Promise.reject(new Error('Connect a wallet first'));
  const PK=S.PK, ixs=[];
  if(!S.joined) ixs.push(ix(2,[],[m(S.user,1,1),m(S.player,1),m(new PK(C.system))]));     // first purchase creates the player record
  ixs.push(ix(4,[track],[m(S.user,0,1),m(S.config,1),m(new PK(C.mint),1),m(S.gold,1),m(S.player,1),m(new PK(C.token))]));
  return send(ixs);
}
async function addresses(){const m=await slots(),out=[];for(const [k,v] of m)out[v]=k;return out}
const L=window.DDWC_LIVE={cluster:C.cluster,address:null,addresses,hasWallet:()=>!!provider(),connect,heroes,shop,unlock,buy,
  TRACKS:[{name:'Combat',note:'+5% damage per level'},{name:'Vitality',note:'+5% troop health per level'},
          {name:'Fortune',note:'Goblins carry 1 more per level'},{name:'Luck',note:'2% per level to fell an ordinary troop in one strike'}]};
})();
