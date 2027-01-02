// DDWC regression harness. Loaded into the game page by tests/run.py; it uses only the game's own functions and commands.
// Scripted players: BOT (skirmish and campaign economy plus attacks), TDB (towers-only tower defence),
// the Gauntlet opponent's own logic for the blue side. Everything here is deterministic for a given seed.
(function(){
const D=()=>DDWC;
// ---------- fingerprint: every field of the match state, the random generator's position included ----------
function fingerprint(root){
  let h=0x811c9dc5, h2=0x12345678; const seen=new Set();
  const mix=s=>{for(let i=0;i<s.length;i++){const c=s.charCodeAt(i);h=Math.imul(h^c,16777619);h2=Math.imul(h2^c,2246822519)^(h2>>>13)}};
  const w=v=>{
    if(v===undefined){mix('u');return} if(v===null){mix('n');return}
    const t=typeof v;
    if(t==='number'){mix(Object.is(v,-0)?'-0':String(v));mix(',');return}
    if(t==='string'){mix('"'+v+'"');return} if(t==='boolean'){mix(v?'T':'F');return}
    if(t==='function'){mix(v.get?'r'+v.get():'f');return}
    if(seen.has(v)){mix('@');return} seen.add(v);
    if(ArrayBuffer.isView(v)){mix(v.constructor.name);const u=new Uint8Array(v.buffer,v.byteOffset,v.byteLength);for(let i=0;i<u.length;i++){h=Math.imul(h^u[i],16777619);h2=Math.imul(h2^u[i],2246822519)}return}
    if(v instanceof Map){mix('M');for(const [k,x] of v){w(k);w(x)}return}
    if(v instanceof Set){mix('S');for(const x of v)w(x);return}
    if(Array.isArray(v)){mix('[');for(const x of v)w(x);mix(']');return}
    for(const k of Object.keys(v)){if(k==='sight')continue;mix(k+':');w(v[k])}   // sight: a cache the game rebuilds
  };
  w(root); return (h>>>0).toString(16).padStart(8,'0')+(h2>>>0).toString(16).padStart(8,'0');
}
function summary(){
  const G=D().G, o=G.over;
  return {end:o?(o.winner===0?'won':o.winner===1?'lost':'draw'):'cap', how:o&&o.how||null, t:+G.time.toFixed(2), units:[0,1].map(p=>G.ents.filter(e=>e.owner===p&&e.kind==='unit').length), fp:fingerprint(G)};
}
// ---------- the skirmish and campaign player ----------
const BOT=(function(){
  const cnt=(G,t)=>G.ents.filter(e=>e.owner===0&&e.kind==='bld'&&e.type===t).length;
  const doneB=(G,t)=>G.ents.filter(e=>e.owner===0&&e.kind==='bld'&&e.type===t&&e.done);
  function placeBld(G,type){
    const d=D().BLD[type], P=G.players[0];
    if(P.ore<d.cost[0]||P.timber<d.cost[1]) return false;
    const s=D().findSpot(0,d.w,d.h); if(!s) return false;
    const ws=G.ents.filter(e=>e.owner===0&&e.type==='worker'&&e.order.t==='gather'); if(!ws.length) return false;
    let w=ws[0],bd=1e9; for(const x of ws){const dd=Math.hypot(x.x-(s.tx+d.w/2)*32,x.y-(s.ty+d.h/2)*32); if(dd<bd){bd=dd;w=x}}
    return D().build(0,type,s.tx,s.ty,[w])===null;
  }
  function step(G,S){
    const P=G.players[0], used=D().supplyUsed(0), cap=D().supplyCap(0), smax=supplyMax(0);
    const keep=doneB(G,'keep')[0]; if(!keep) return;
    const workers=G.ents.filter(e=>e.owner===0&&e.type==='worker'), army=G.ents.filter(e=>e.owner===0&&e.kind==='unit'&&e.type!=='worker');
    if(!S.attacking) for(const u of army) if(Math.hypot(u.x-keep.x,u.y-keep.y)>32*14&&u.order.t!=='move') D().orderMove([u],keep.x+96,keep.y+96);
    for(const w of workers) if(w.order.t==='idle'){
      const tim=workers.filter(x=>x.order.t==='gather'&&x.order.res==='timber').length;
      if(tim<workers.length*0.4) D().gatherTimberNear(w); else D().gatherOre(w);
      if(w.order.t==='idle') D().gatherOre(w);
    }
    { const g=workers.filter(x=>x.order.t==='gather'), tim=g.filter(x=>x.order.res==='timber'); let share=0.45;
      if(S.saving){const c=RESEARCH.hall.cost(P.up.hall);share=c[1]-P.timber>c[0]-P.ore?0.7:0.3}
      else if(P.timber>P.ore+500) share=0.15; else if(P.ore>P.timber+500) share=0.7;
      if(tim.length<Math.round(g.length*share)){const w=g.find(x=>x.order.res==='ore'&&!x.carry); if(w) D().gatherTimberNear(w)}
      else if(tim.length>Math.round(g.length*share)+1){const w=tim.find(x=>!x.carry); if(w) D().gatherOre(w)} }
    if(workers.length+keep.queue.length<(S.workers||18)&&keep.queue.length<2&&!keep.research) D().train(0,keep,'worker');
    const pendingFarm=G.ents.some(e=>e.owner===0&&e.type==='farm'&&!e.done);
    if(cap<smax&&cap-used<=5&&!pendingFarm) placeBld(G,'farm');
    else if(!cnt(G,'training')&&workers.length>=4) placeBld(G,'training');
    else if(cnt(G,'training')&&!cnt(G,'forge')&&army.length>=3) placeBld(G,'forge');
    else if(cnt(G,'training')<2&&used>=25) placeBld(G,'training');
    S.saving=false;
    if((P.up.hall||0)<RESEARCH.hall.max&&used>=smax-2&&!D().researchLock(0,'hall')&&!keep.research&&D().research(0,keep,'hall')!==null) S.saving=true;
    const forge=doneB(G,'forge')[0];
    if(forge&&!forge.research&&!S.saving){let best=null,bc=1e9;
      for(const key of D().BLD.forge.research){const r=RESEARCH[key],l=P.up[key]||0; if(l>=r.max||D().researchLock(0,key)) continue; const c=r.cost(l); if(c[0]+c[1]<bc){bc=c[0]+c[1];best=key}}
      if(best) D().research(0,forge,best)}
    for(const tg of doneB(G,'training')) if(tg.queue.length<2){
      const opts=['warrior','marksman','mage'].filter(t=>!D().unitLock(0,t)&&D().BLD.training.trains.includes(t));
      if(opts.length) D().train(0,tg,opts[(S.n=(S.n||0)+1)%opts.length]);
    }
  }
  // the shortest way to chop through to the enemy Keep (Deepwood): the first tree on it
  function tunnel(k,ek){const g={tx:ek.tx,ty:ek.ty,w:ek.w,h:ek.h},N=G.terrain.length,W=MW;
    const sx=(k.x/32)|0, sy=((k.y/32)|0)+2, dist=new Float32Array(N).fill(1e9), from=new Int32Array(N).fill(-1), q=[[0,sy*W+sx]]; dist[sy*W+sx]=0; let end=-1;
    while(q.length){q.sort((a,b)=>a[0]-b[0]);const [d,c]=q.shift(); if(d>dist[c]) continue; const cx=c%W, cy=(c/W)|0; if(rectDist(cx,cy,g)===1){end=c;break}
      for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1]]){const nx=cx+dx,ny=cy+dy; if(nx<0||ny<0||nx>=W||ny>=N/W) continue; const n=ny*W+nx; if(G.occ[n]||G.terrain[n]===2) continue; const nd=d+(G.terrain[n]===1?4:1); if(nd<dist[n]){dist[n]=nd;from[n]=c;q.push([nd,n])}}}
    if(end<0) return -1; const path=[]; for(let n=end;n>=0;n=from[n]) path.push(n); path.reverse(); for(const i of path) if(G.terrain[i]===1) return i; return -1}
  // economy every second; every 5 seconds, attack the enemy Keep once the army is big enough
  function play(G,S){
    step(G,S);
    S.t5=(S.t5||0)+1; if(S.t5<5) return; S.t5=0;
    const army=G.ents.filter(e=>e.owner===0&&e.kind==='unit'&&e.type!=='worker'), ek=G.ents.find(e=>e.type==='keep'&&e.owner===1); if(!ek) return;
    const mine=G.ents.find(e=>e.type==='keep'&&e.owner===0), open=mine&&D().findPathAdj(mine.x,mine.y+64,ek);
    if(!open&&mine){const tip=tunnel(mine,ek); if(tip>=0){const tx=tip%MW,ty=(tip/MW)|0, ws=G.ents.filter(e=>e.owner===0&&e.type==='worker'&&e.order.t==='gather');
      const cut=ws.filter(w=>w.order.res==='timber'&&w.order.tx===tx&&w.order.ty===ty); for(const w of ws){if(cut.length>=3)break; if(!cut.includes(w)){gatherTimber(w,tx,ty);cut.push(w)}}}}
    if(!S.attacking&&army.length>=S.thresh&&open) S.attacking=true;
    if(S.attacking){
      if(army.length<3){S.attacking=false;S.thresh=Math.min(S.thresh+3,Math.round(S.limit*0.6));return}
      for(const u of army) if(u.order.t==='idle'||u.order.t==='move'){D().orderMove([u],ek.x,ek.y+80); if(u.order.t==='idle') D().orderAttack([u],ek)}
    }
  }
  return {step,play};
})();
// ---------- the tower defence player: towers only, a Forge and weapons research ----------
const TDB={
  spots(){const G=D().G, R=D().BLD.tower.range+16, T=32, out=[], road=[];
    for(let i=0;i<MW*MH;i++) if(G.noBuild&&G.noBuild[i]) road.push([(i%MW+0.5)*T,((i/MW)|0)*T+T/2]);
    for(let ty=0;ty<MH-1;ty++) for(let tx=0;tx<MW-1;tx++){
      let ok=true; for(let y=ty;y<ty+2&&ok;y++) for(let x=tx;x<tx+2;x++){const i=y*MW+x; if(G.terrain[i]!==0||G.occ[i]||G.noBuild[i]){ok=false;break}}
      if(!ok) continue; const cx=(tx+1)*T, cy=(ty+1)*T; let cov=0; for(const [x,y] of road) if(Math.hypot(x-cx,y-cy)<=R) cov++;
      if(cov>0) out.push({tx,ty,cov,d:Math.hypot(cx-5.5*T,cy-21.5*T)})}
    return out},
  play(G,S){const P=G.players[0], keep=G.ents.find(e=>e.type==='keep'&&e.owner===0); if(!keep) return;
    const ws=G.ents.filter(e=>e.owner===0&&e.type==='worker');
    if(!G.daily) for(const w of ws) if(w.order.t==='idle'){const t=ws.filter(x=>x.order.t==='gather'&&x.order.res==='timber').length; if(t<ws.length*0.4) D().gatherTimberNear(w); else D().gatherOre(w)}
    if(!G.daily&&ws.length+keep.queue.length<9&&keep.queue.length<1) D().train(0,keep,'worker');
    const f=G.ents.find(e=>e.type==='forge'&&e.owner===0), towers=G.ents.filter(e=>e.type==='tower'&&e.owner===0).length;
    if(!f&&towers>=5){const sp=TDB.spots().sort((a,b)=>a.cov-b.cov)[0]; if(sp&&P.ore>=90&&P.timber>=90) D().build(0,'forge',sp.tx,sp.ty,ws.slice(0,1))}
    if(f&&f.done&&!f.research&&towers>=7){const k=P.up.weapons<=P.up.armor+1?'weapons':'armor'; if(P.up[k]<3) D().research(0,f,k)}
    if(!f&&towers>=5) return;
    if(P.ore<D().BLD.tower.cost[0]||P.timber<D().BLD.tower.cost[1]) return;
    let sp=TDB.spots(); if(!sp.length) return;
    const m=Math.max(...sp.map(x=>x.cov)); sp=sp.filter(x=>x.cov>=m*0.5).sort((a,b)=>a.d-b.d);
    D().build(0,'tower',sp[0].tx,sp[0].ty,ws.filter(w=>w.order.t==='gather'||G.daily).slice(0,2))},      // a daily has one purse and no mines: its goblins only build
  // a stronger player, for Siege (spec.ups): sixteen goblins, moved between ore and timber; the Forge's arrows; the Keep upgraded at 15 Towers and
  // again at 30; then every Tower goes to the Keep's tier, those that reach most road first, before the next one is built
  ups(G){const P=G.players[0], E=G.ents, B=D().BLD, keep=E.find(e=>e.type==='keep'&&e.owner===0), can=c=>P.ore>=c[0]&&P.timber>=c[1]; if(!keep) return;
    const ws=E.filter(e=>e.owner===0&&e.type==='worker'), all=E.filter(e=>e.type==='tower'&&e.owner===0), f=E.find(e=>e.type==='forge'&&e.owner===0), h=P.up.hall;
    for(const w of ws) if(w.order.t==='idle'){if(P.timber<P.ore) D().gatherTimberNear(w); else D().gatherOre(w)}
    const g=ws.filter(w=>w.order.t==='gather'), tim=g.filter(w=>w.order.res==='timber'), want=Math.round(g.length*(P.timber>P.ore+80?0.15:P.ore>P.timber+80?0.85:0.5));
    if(tim.length<want){const w=g.find(w=>w.order.res==='ore'&&!w.carry); if(w) D().gatherTimberNear(w)} else if(tim.length>want+1){const w=tim.find(w=>!w.carry); if(w) D().gatherOre(w)}
    if(ws.length+keep.queue.length<16&&!keep.queue.length&&ws.length<supplyCap(0)) D().train(0,keep,'worker');
    let sp=TDB.spots(); const poor=()=>sp.slice().sort((a,b)=>a.cov-b.cov)[0], put=(t,q,n)=>{if(q&&can(B[t].cost)) D().build(0,t,q.tx,q.ty,g.slice(0,n))};
    if(all.length>=4&&ws.length<16&&ws.length+2>supplyCap(0)&&!E.some(e=>e.type==='farm'&&e.owner===0&&!e.done)) return put('farm',poor(),1);
    if(!f&&all.length>=5) return put('forge',poor(),1);
    if(f&&f.done&&!f.research&&all.length>=8&&P.up.weapons<3){D().research(0,f,'weapons'); if(!f.research) return}
    if(h<2&&!keep.research&&all.length>=15*(h+1)){D().research(0,keep,'hall'); if(!keep.research) return}
    const road=t=>{let n=0; for(let i=0;i<MW*MH;i++) if(G.noBuild[i]&&Math.hypot((i%MW+0.5)*32-t.x,((i/MW|0)+0.5)*32-t.y)<=206) n++; return n};
    const up=h?all.filter(t=>t.done&&!t.up&&bldNext(t)&&!upLock(0,bldNext(t))):[];
    if(up.length){const t=up.map(t=>[bLvl(t),-road(t),t]).sort((a,b)=>a[0]-b[0]||a[1]-b[1]||a[2].id-b[2].id)[0][2]; upgrade(0,t); return}
    const m=Math.max(0,...sp.map(x=>x.cov)); sp=sp.filter(x=>x.cov>=m*0.5).sort((a,b)=>a.d-b.d); put('tower',sp[0],2)}
};
// ---------- the Warband player: marches the band on the next camp (or a thing to find close by), heroes behind their
// escorts, and presses each ability when an enemy is near (unless spec.noAbility). The band: the first hero of each class.
const WBB={
  band(id,n){const M=WB_MISSIONS.find(m=>m.id===id), H=DDWC_HEROES, cl=['W','K','M','P'], hs=[1816];
    for(let i=1;i<Math.min(n,M.heroes);i++) for(let s=0;s<H.num.length;s++) if(H.cls[s]===cl[i]&&!hs.includes(s)){hs.push(s);break}
    const e={warrior:0,marksman:0,mage:0}, o=['warrior','marksman','warrior','mage'], bud=wbBudget(M,hs.length); let left=bud;
    for(let i=0;i<100;i++){const k=o[i%o.length]; if(WB_ESCORT[k]<=left){e[k]++;left-=WB_ESCORT[k]} else if(left<2) break}
    return {heroes:hs,escorts:e}},
  play(G,S){
    const W=G.wb, U=D().UNIT, me=G.ents.filter(e=>e.kind==='unit'&&e.owner===0&&!e.dead); if(!me.length) return;
    const avg=l=>[l.reduce((s,e)=>s+e.x,0)/l.length,l.reduce((s,e)=>s+e.y,0)/l.length];
    const [cx,cy]=avg(me), esc=me.filter(e=>!U[e.type].hero), [ex,ey]=esc.length?avg(esc):[cx,cy];
    if(!RG.spec.noAbility) for(const h of me.filter(e=>U[e.type].hero)){const cls=U[h.type].cls;
      if((h.abT||0)<=G.time&&G.ents.some(e=>e.owner===1&&e.kind==='unit'&&Math.hypot(e.x-h.x,e.y-h.y)<(cls==='warrior'?160:260))&&!wbAbility(h.id)) S.used=(S.used||0)+1}
    let tgt=null;
    for(const s of W.sites) if(!s.used&&(s.k!=='prisoners'||W.camps[s.camp].cleared)&&(s.k!=='chest'||W.lost.length)&&Math.hypot(s.x-cx,s.y-cy)<32*12){tgt={x:s.x,y:s.y};break}
    if(!tgt){const c=W.camps.find(c=>!c.cleared&&!c.goal); if(c){let bd=1e9;for(const id of [...c.ids,c.tower]){const e=id&&G.byId.get(id);if(e){const d=Math.hypot(e.x-cx,e.y-cy);if(d<bd){bd=d;tgt={x:e.x,y:e.y}}}}}}
    const ek=G.ents.find(e=>e.type==='keep'&&e.owner===1);
    S.t=(S.t||0)+1; if(S.t%3) return;
    for(const u of me) if(u.order.t==='idle'||u.order.t==='move'||u.order.t==='amove'&&S.t%9===0){
      const back=U[u.type].hero&&esc.length>=3;
      if(tgt){if(back){const dx=tgt.x-ex,dy=tgt.y-ey,l=Math.hypot(dx,dy)||1;D().orderMove([u],ex-dx/l*64,ey-dy/l*64)}else D().orderMove([u],tgt.x,tgt.y)}
      else if(ek){D().orderMove([u],ek.x,ek.y+64); if(Math.hypot(u.x-ek.x,u.y-ek.y)<32*6) D().orderAttack([u],ek)}
      if(u.order.t==='move') u.order.t='amove';
    }
  }
};
// ---------- starting a match through the game's own paths (what the menus call) ----------
// spec: {mode:'skirmish',map,size,level,seed} | {mode:'campaign',n} | {mode:'td',waves,seed,level: a strength by name, ups} | {mode:'bonus',i}
//       {mode:'gauntlet',level,seed} | {mode:'ladder',id,seed} | {mode:'warband',id,heroes,noAbility}
const S={};
const G_=()=>D().G;
function start(spec){
  for(const k in S) delete S[k];
  const m=spec.mode; RG.spec=spec; ui.tour=null;
  if(m==='gauntlet'||m==='ladder') ui.pgDeck=spec.deck==='spells'?{heroes:[1816],plain:{warrior:2,marksman:1,goblins:1,fire:1,mend:1,frost:1}}:null;   // blue's deck: the default, or one with spells
  if(m==='skirmish'){ui.camp=null;ui.mode='skirmish';boot(spec.seed,spec.level,spec.map,spec.size);Object.assign(S,{workers:15,thresh:16,limit:40})}
  else if(m==='campaign'){campStart(spec.n);const L=CAMPAIGN[spec.n-1];Object.assign(S,{workers:Math.min(18,Math.round(L.limit*0.38)),thresh:Math.round(Math.min(18,L.limit*0.4)),limit:L.limit})}
  else if(m==='td'){ui.camp=null;ui.mode='td';boot(spec.seed,spec.level||{10:'easy',15:'normal',20:'hard'}[spec.waves],'road')}
  else if(m==='bonus'){bonusStart(spec.i);if(G_().cards) RG.blue()}
  else if(m==='gauntlet'){ui.mode='cards';pgBoot(spec.seed,spec.level);RG.blue()}
  else if(m==='ladder'){ui.mode='cards';ui.pgDeckFor={id:spec.id};ladderBoot(spec.seed,spec.id);RG.blue()}
  else if(m==='warband'){ui.mode='warband';wbBoot(spec.id,WBB.band(spec.id,spec.heroes||4))}
  else if(m==='daily'){dailyBoot(spec.day,!!spec.practice);if(spec.clock&&G_().daily.clock)G_().daily.clock=spec.clock;if(G_().cards)RG.blue();Object.assign(S,{workers:12,thresh:10,limit:40})}
  else throw new Error('unknown mode '+m);
  ui.started=true;hideCard();ui.paused=true;          // the frame loop draws but does not move the match: only RG.drive does
  return summary();
}
// blue plays the Gauntlet with the Normal opponent's own logic
function blue(){const s=D().G.cards.side[0];s.level='normal';s.think=0}
function playStep(){
  const G=D().G, m=RG.spec.mode; if(RG.spec.idle&&!G.winds) return;      // spec.idle: nothing is done until a second wind; spec.clock: a daily's clock, shorter
  if(RG.spec.fav&&!G.favours&&G.time>=RG.spec.fav) favour();          // spec.fav: use a favour from this second on, as soon as it can be
  if(m==='skirmish'||m==='campaign'||m==='daily'&&G.tour) BOT.play(G,S);
  else if(m==='td'||(m==='bonus'||m==='daily')&&G.td){if(RG.spec.ups) TDB.ups(G); else TDB.play(G,S)}      // spec.ups: a stronger player, who upgrades the Keep and its Towers
  else if(G.wb) WBB.play(G,S);
}
// run to time `until` in whole seconds, or the end
// spec.wind: how many second winds are taken when the match is lost
function drive(until){const G=()=>D().G;
  for(;;){while(!G().over&&G().time<until-1e-6){playStep();D().fast(1)}
    if(RG.spec.wind&&G().over&&G().over.winner===1&&(G().winds||0)<RG.spec.wind&&G().time<until-1e-6&&secondWind()){hideCard();ui.paused=true;continue}
    return summary()}}
// ---------- moments worth saving at: play the match once and note, second by second, what is going on ----------
// Returns the seconds of: the thickest fight, a building half made, a spell in the air, extra time.
function moments(until){
  const at={}, best={fight:0}; let hp=new Map();
  while(!D().G.over&&D().G.time<until-1e-6){
    playStep(); D().fast(1); const G=D().G, t=Math.round(G.time), now=new Map(); let hurt=0; if(G.over) break;
    for(const e of G.ents) if(e.hp!=null){now.set(e.id,e.hp); if(hp.has(e.id)&&e.hp<hp.get(e.id)) hurt++}
    hp=now;
    if(hurt>best.fight){best.fight=hurt;at['mid-fight']=t}
    if(at['mid-build']==null&&t>20&&G.ents.some(e=>e.kind==='bld'&&e.owner===0&&e.done===false)) at['mid-build']=t;
    if(at['spell in the air']==null&&(G.fx.some(f=>f.k==='spell'&&f.t>0.4))) at['spell in the air']=t;
    if(at['extra time']==null&&G.cards&&G.cards.extra) at['extra time']=t+2;
  }
  return {end:summary(),at};
}
const ticks=n=>{for(let i=0;i<n&&!D().G.over;i++)tick(1/30)};
// after a save in the middle of a second: play on to the next whole second, where the scripted player decides again
function sync(){const t=D().G.time;ticks(Math.round((Math.ceil(t-1e-3)-t)*30))}
// ---------- checks used by run.py ----------
const LAYOUT=`(()=>{const vw=innerWidth,vh=innerHeight,small=[],off=[],over=[];
  for(const b of document.querySelectorAll('button')){
    const s=getComputedStyle(b); if(s.display==='none'||s.visibility==='hidden'||b.disabled&&false) continue;
    if(b.closest('#ov')&&document.getElementById('ov').style.display==='none') continue;
    const r=b.getBoundingClientRect(); if(!r.width||!r.height) continue;
    let p=b.parentElement,hidden=false; while(p){const ps=getComputedStyle(p);if(ps.display==='none'||ps.visibility==='hidden'){hidden=true;break}p=p.parentElement} if(hidden) continue;
    const name=(b.id||b.textContent.trim().slice(0,24)||b.className);
    if(r.width<44||r.height<44) small.push(name+' '+Math.round(r.width)+'x'+Math.round(r.height));
    if(r.left<-1||r.right>vw+1||!b.closest('#ov')&&(r.top<-1||r.bottom>vh+1)) off.push(name);
  }
  // things that must not lie over each other in a match: the next card and the hand, a message and the small map
  const box=e=>{if(!e||getComputedStyle(e).display==='none') return null; const r=e.getBoundingClientRect(); return r.width&&r.height?r:null};
  const hit=(a,b)=>a&&b&&a.left<b.right-1&&b.left<a.right-1&&a.top<b.bottom-1&&b.top<a.bottom-1;
  const id=i=>document.getElementById(i);
  if(id('ov').style.display==='none'){
    for(const c of document.querySelectorAll('#pgCards .pgc')) if(hit(box(c),box(id('pgNext')))) over.push('Next lies over '+c.textContent.trim().slice(0,16));
    toast('A message of ordinary length'); if(hit(box(id('toast')),box(id('mini')))) over.push('a message covers the small map');
    {const t=id('toast');t.style.transition='none';t.classList.remove('on');t.offsetWidth;t.style.transition=''}
    if(hit(box(id('info')),box(document.querySelector('#cmds .x')))) over.push('Deselect lies over the info box');
  }
  const card=document.querySelector('#ask .card')||document.getElementById('ovCard'), ov=document.getElementById('ov').style.display!=='none';
  return {small,off,over,panel:id('panel').offsetHeight/vh,sideways:document.documentElement.scrollWidth>vw+1||ov&&card.scrollWidth>card.clientWidth+1,cardScrolls:ov&&card.scrollHeight>card.clientHeight+1}})()`;
window.RG={moments,step:playStep,ticks,sync,BOT,TDB,WBB,start,drive,blue,summary,fingerprint,S,LAYOUT};
})();
