/* DDWC sound. Every sound here is worked out from nothing by this file. The one exception is the music: recordings in music/,
   beside this file, fetched when they are first needed. Without them the band below plays its own tune.
   Two parts:
   DDWC_SYNTH  makes the sounds. Plain arithmetic on arrays, no Web Audio, so it runs in a background worker in the game and in
               Node for measuring. The same name, variant and choice always give the same samples.
   DDWC_SOUND  plays them: loudness, voices, places, music, the player's choices. It knows nothing about the game;
               index.html calls it. It never reads or writes a match.
   To change a sound, change its recipe in BANK. To change how loud or how often it plays, change its row in KIND. To change a
   piece of music, its loudness or where it loops, change its row in TRACK. */
const DDWC_SYNTH=function(){
'use strict';
const S=24000, PI2=Math.PI*2;                                   // samples a second: room up to 12 kHz, and nothing here should live above 8
const rng=s=>()=>{s=s+0x6D2B79F5|0;let t=Math.imul(s^s>>>15,1|s);t=t+Math.imul(t^t>>>7,61|t)^t;return((t^t>>>14)>>>0)/4294967296};
const seedOf=t=>{let h=2166136261;for(let i=0;i<t.length;i++)h=Math.imul(h^t.charCodeAt(i),16777619);return h>>>0};
let R=rng(1);                                                   // the sound's own dice, set from its name: never the match's
const r2=(a,b)=>a+(b-a)*R(), pick=a=>a[(R()*a.length)|0], hz=m=>440*Math.pow(2,(m-69)/12);
const buf=s=>new Float32Array(Math.ceil(s*S));
let WRAP=0;                                                     // when set, a sound that runs past the end carries on at the start (loops)
const add=(d,i,v)=>{if(WRAP)i%=d.length;if(i>=0&&i<d.length)d[i]+=v};
const at=(v,p)=>{if(typeof v==='number')return v;const n=v.length-1,x=Math.min(n,Math.max(0,p*n)),i=Math.min(n-1,x|0);return n?v[i]+(v[i+1]-v[i])*(x-i):v[0]};     // a number, or a line through points, at p from 0 to 1

/* ---- the materials ---- */
// noise through a moving filter. a: rise (s); d: fall (s, to a third); f: cutoff; q; m: l low, b band, h high; hump: rise and fall over the whole length
function nz(d,t,dur,o){
  const n=(dur*S)|0,i0=(t*S)|0,a=(o.a||.001)*S,dk=(o.d||dur/3)*S,g=o.g==null?1:o.g,k=1/(o.q||.7),m=o.m||'b';let b1=0,b2=0,A=0,B=0,C=0;
  for(let i=0;i<n;i++){
    if(!(i&15)){const w=Math.tan(Math.PI*Math.min(.45,at(o.f,i/n)/S));A=1/(1+w*(w+k));B=w*A;C=w*B}
    const x=R()*2-1,v3=x-b2,v1=A*b1+B*v3,v2=b2+B*b1+C*v3;b1=2*v1-b1;b2=2*v2-b2;
    const y=m==='l'?v2:m==='h'?x-k*v1-v2:v1*k, e=o.hump?Math.pow(Math.sin(Math.PI*i/n),o.hump):(i<a?i/a:Math.exp(-(i-a)/dk))*(WRAP&&n>=d.length?1:Math.min(1,(n-i)/60));
    add(d,i0+i,y*e*g*(o.am?1-o.am[1]+o.am[1]*(.5+.5*Math.sin(PI2*o.am[0]*i/S+(WRAP?0:Math.sin(i*.0007)*2))):1));
  }
}
// something struck: each mode is [pitch, fall in seconds, strength]. soft: how round the blow is (s)
function hit(d,t,modes,g,soft){
  const i0=(t*S)|0,s=(soft||.0006)*S;
  for(const [f,dk,am] of modes){ if(f>S*.42) continue; const w=PI2*f/S,c=2*Math.cos(w),rr=Math.exp(-1/(dk*S)),n=Math.min(d.length*(WRAP?1:9),(dk*7*S)|0);let y1=0,y2=0,ph=R()*.6;
    y1=Math.sin(ph);y2=Math.sin(ph-w)/rr; for(let i=0;i<n;i++){const y=c*rr*y1-rr*rr*y2;y2=y1;y1=y;add(d,i0+i,y*am*g*(i<s?.5-.5*Math.cos(Math.PI*i/s):1))}}
}
const modes=(f,rs,dk,am)=>rs.map((r,i)=>[f*r,dk/(1+i*.55),(am?am[i]:1/(1+i*.62))]);
const WOODY=[1,1.62,2.71,4.1], LOG=[1,1.48,2.35,3.3], STONY=[1,1.41,2.2,3.05,4.3], IRON=[1,1.52,2.28,3.11,4.17], BELL=[.5,1,1.2,1.5,2,2.68];
// a steady or gliding tone with soft overtones. h: strength of each overtone; env a, d, or hold
function tone(d,t,dur,f,g,o){
  o=o||{};const n=(dur*S)|0,i0=(t*S)|0,a=(o.a||.01)*S,rel=(o.r||.05)*S,h=o.h||[1];let ph=0;
  for(let i=0;i<n;i++){const p=i/n,ff=at(f,p)*(1+(o.vib?o.vib[1]*Math.sin(PI2*o.vib[0]*i/S)*Math.min(1,i/S/.25):0));ph+=PI2*ff/S;
    let e=i<a?.5-.5*Math.cos(Math.PI*i/a):o.d?Math.exp(-(i-a)/(o.d*S)):1; if(n-i<rel)e*=(n-i)/rel; let y=0;for(let k=0;k<h.length;k++)if(h[k]&&ff*(k+1)<S*.4)y+=Math.sin(ph*(k+1)+k*k*.7)*h[k]*(o.bright?Math.pow(e,k*o.bright):1);
    add(d,i0+i,y*e*g)}
}
// a voice: a buzzing throat and breath through three vowel resonances. f: pitch line; v: vowels in order; sz: size of the head (above 1 is small); rough: gravel
const VOW={a:[760,1180,2500],o:[500,850,2400],u:[340,800,2250],e:[520,1780,2450],i:[310,2150,2850],h:[610,1180,2380],m:[270,1000,2100]};
function voice(d,t,dur,o){
  const n=(dur*S)|0,i0=(t*S)|0,sz=o.sz||1,g=o.g==null?1:o.g,br=o.breath==null?.12:o.breath,ro=o.rough||0,V=(o.v||'h').split('').map(c=>VOW[c]),a=(o.a||.018)*S,rel=(o.r||.05)*S;
  const st=[0,0,0].map(()=>[0,0,0,0,0]);let ph=R(),jit=0,sub=0;const gains=[1,.95,.6];
  for(let i=0;i<n;i++){const p=i/n;
    if(!(i&31)){jit=jit*.8+(R()-.5)*.02*(1+ro*3);for(let k=0;k<3;k++){const f=at(V.map(v=>v[k]),p)*sz,w=Math.tan(Math.PI*Math.min(.42,f/S)),q=[7,9,10][k],A=1/(1+w*(w+1/q));st[k][2]=A;st[k][3]=w*A;st[k][4]=1/q}}
    ph+=at(o.f,p)*(1+jit)/S; if(ph>=1){ph-=1;sub^=1}
    const gl=(ph<.62?Math.sin(Math.PI*ph/.62)**2*(1.6-ph):0)-.42, x=gl*(1-ro*.55*sub)+(R()*2-1)*(br+ro*.12);
    let y=0;for(let k=0;k<3;k++){const s=st[k],v1=s[2]*s[0]+s[3]*(x-s[1]),w=s[3]/s[2],v2=s[1]+w*v1;s[0]=2*v1-s[0];s[1]=2*v2-s[1];y+=v1*s[4]*gains[k]*3}
    const e=(i<a?i/a:1)*(n-i<rel?(n-i)/rel:1)*(o.d?Math.exp(-i/(o.d*S)):1); add(d,i0+i,y*e*g)}
}
// a plucked gut string. bright 0..1; body: a wooden box answering
function pluck(d,t,f,dur,g,bright,damp){
  const N=S/f,L=Math.floor(N-.5),fr=N-.5-L,line=new Float32Array(L+2),n=(dur*S)|0,i0=(t*S)|0;let lp=0;
  for(let i=0;i<L;i++){lp+=((R()*2-1)-lp)*(.18+.6*bright);line[i]=lp} const mean=line.reduce((a,b)=>a+b,0)/L;for(let i=0;i<L;i++)line[i]-=mean;
  let p=0,prev=0,ap=0,apx=0;const ac=(1-fr)/(1+fr), c=Math.pow(.001,1/(f*(damp||2.2)));
  for(let i=0;i<n;i++){const x=line[p],y=(x+prev)*.5*c;prev=x;const z=ac*y+apx-ac*ap;apx=y;ap=z;line[p]=z;p=(p+1)%L;add(d,i0+i,x*g*Math.min(1,(n-i)/400))}
}
// many small things at once: k grains spread by when(0..1) over dur
function grains(d,t,dur,k,fn,when){for(let i=0;i<k;i++)fn(d,t+dur*(when?when(R()):R()),i/k)}
const grit=(f,g)=>(d,t)=>nz(d,t,.012,{f:f*r2(.7,1.4),q:1.2,d:.0025,g:g*r2(.3,1)});
const pebble=(f,g)=>(d,t)=>hit(d,t,modes(f*r2(.6,1.7),STONY,r2(.008,.02)),g*r2(.25,1),.0008);
const coin=(g,lo,hi)=>(d,t)=>{const f=r2(lo||1500,hi||2500);hit(d,t,[[f,r2(.03,.07),1],[f*1.51,.03,.5],[f*2.07,.018,.22]],g*r2(.4,1),.001);nz(d,t,.006,{f:2600,q:.8,d:.0015,g:g*.5})};
// wood under strain: it sticks and slips, slower or faster
function creak(d,t,dur,f,rate,g){let x=0;while(x<dur){const p=x/dur;hit(d,t+x,modes(f*(1+.12*Math.sin(p*5)),LOG,.02),g*r2(.5,1)*Math.sin(Math.PI*Math.min(1,p*1.1+.05)),.001);x+=1/(at(rate,p)*r2(.8,1.25))}}
// a crowd: n voices that do not start or pitch together
const crowd=(d,t,dur,n,o)=>{for(let i=0;i<n;i++){const k=r2(.75,1.45);voice(d,t+R()*(o.late||.2),dur*r2(.7,1.1),{...o,f:o.f.map(f=>f*k*r2(.95,1.05)),sz:r2(.9,1.15),g:(o.g||1)*r2(.4,1)/Math.sqrt(n),a:.05,r:.18})}};
const thud=(d,t,g,f,dk)=>{nz(d,t,.12,{f:[f||700,(f||700)*.4],m:'l',q:.7,d:dk||.03,g:g});nz(d,t,.03,{f:[2100,1100],q:.6,d:.007,g:g*.75});hit(d,t,[[140,.04,.34],[230,.034,.4],[390,.024,.36],[640,.014,.2]],g,.0015)};
const knock=(d,t,f,g,dk)=>{hit(d,t,modes(f,WOODY,dk||.034),g,.0009);nz(d,t,.02,{f:[2600,1700],q:.7,d:.004,g:g*.75});hit(d,t,[[f*.5,.03,.3]],g,.002)};
const drum=(d,t,f,g,dk)=>{tone(d,t,dk*5,[f*1.5,f*1.04,f,f,f],g*.75,{a:.002,d:dk,h:[1,.32,.12]});nz(d,t,.06,{f:[1900,800],q:.6,d:.011,g:g*.8});hit(d,t,[[f*2.3,dk*.45,.4],[f*3.6,dk*.32,.32],[f*4.9,dk*.22,.22],[f*6.4,dk*.14,.13]],g,.001)};
const flute=(d,t,dur,f,g)=>{tone(d,t,dur,[f*.985,f,f,f,f],g,{a:.045,r:.09,h:[1,.16,.09,.02],vib:[4.8,.005]});nz(d,t,dur,{f:f*2,q:2.5,a:.03,d:dur*2,g:g*.05});nz(d,t,.05,{f:1500,q:1,a:.004,d:.015,g:g*.1})};
const horn=(d,t,dur,f,g,br)=>tone(d,t,dur,f,g,{a:.07,r:.16,h:[1,.75,.55,.36,.22,.13,.07,.04],bright:br||.55,vib:[4.5,.004]});
// the size of the place it happens in: short echoes, dark. wet 0..1
function room(d,wet,size){
  const n=d.length,o=new Float32Array(n);size=size||1;
  for(const [ms,fb] of [[29.7,.62],[37.1,.6],[41.1,.58],[43.7,.56]]){const L=Math.round(ms*size*S/1000),l=new Float32Array(L);let p=0,s=0;for(let k=0;k<(WRAP?2:1);k++)for(let i=0;i<n;i++){const y=l[p];s=y*.55+s*.45;l[p]=d[i]+s*fb;p=(p+1)%L;if(!WRAP||k)o[i]+=y*.25}}
  for(const ms of [5,1.7]){const L=Math.round(ms*S/1000),l=new Float32Array(L);let p=0;for(let i=0;i<n;i++){const b=l[p],y=b-.7*o[i];l[p]=o[i]+.7*y;p=(p+1)%L;o[i]=y}}
  for(let i=0;i<n;i++)d[i]+=o[i]*wet;
}
function lowpass(d,f){const a=1-Math.exp(-PI2*f/S);let x=0,y=0;for(let i=0;i<d.length;i++){x+=(d[i]-x)*a;y+=(x-y)*a;d[i]=y}}
// Loudness as a phone lets you hear it: what is left above 300 Hz, over the loudest 60 ms
function loud(d){
  const a=1-Math.exp(-PI2*320/S),b=1-Math.exp(-PI2*5200/S),w=(.06*S)|0,e=new Float32Array(w);let l1=0,l2=0,z=0,sum=0,best=0,p=0;
  for(let i=0;i<d.length;i++){l1+=(d[i]-l1)*a;let x=d[i]-l1;l2+=(x-l2)*a;x-=l2;z+=(x-z)*b;const q=z*z+d[i]*d[i]*.06;sum+=q-e[p];e[p]=q;p=(p+1)%w;if(sum>best)best=sum}
  return Math.sqrt(best/w);
}
const LEVEL=.11;                                                // every sound is brought to this loudness; KIND then says how loud it plays
function finish(d,o){
  if(o.lp!==0) lowpass(d,o.lp||9500); let m=0;for(const v of d)m+=v;m/=d.length;for(let i=0;i<d.length;i++)d[i]-=m;
  const k=LEVEL/(loud(d)||1);for(let i=0;i<d.length;i++){const x=d[i]*k;d[i]=Math.abs(x)<.6?x:Math.sign(x)*(.6+.36*Math.tanh((Math.abs(x)-.6)/.36))}
  if(!o.loop){const f=Math.min(240,d.length>>2);for(let i=0;i<f;i++)d[d.length-1-i]*=i/f;for(let i=0;i<12;i++)d[i]*=i/12}
  return d;
}

/* ---- the sounds ----
   name: [how many variants, length in seconds, recipe(d, variant, choice), options]. Choices are 'a', 'b' (and 'c'): the ones to judge by ear. */
const gob=c=>c==='b'?{sz:1.55,k:1.5,q:.8}:{sz:1.26,k:1,q:1};      // goblin voices: a is gruff, b is small and quick
const BANK={
  /* work */
  chop:[6,.34,(d,v,c)=>{const k=r2(.9,1.12);
    if(c==='b'){nz(d,0,.05,{f:[3000,1500],q:.8,d:.007,g:.8});hit(d,0,modes(560*k,WOODY,.03),1);hit(d,0,[[190,.04,.6]],1,.002);nz(d,.05,.05,{f:1100,q:1,d:.012,g:.12})}
    else{nz(d,0,.04,{f:[2300,1100],q:.8,d:.006,g:.6});hit(d,0,modes(390*k,LOG,.05),1,.001);hit(d,0,[[168,.05,.7]],1,.002);const b=r2(.075,.1);hit(d,b,modes(290*k,LOG,.055),.32,.004);nz(d,b,.05,{f:500,q:1,d:.015,g:.08})}room(d,.1)}],
  creak:[3,.75,d=>{creak(d,.02,.6,r2(430,560),[24,52,34],.6);room(d,.15)}],
  treefall:[2,1.7,d=>{creak(d,0,.55,360,[18,70],.55);nz(d,.35,.75,{f:[1500,2300,900],q:.5,hump:1.4,g:.55});grains(d,.5,.7,46,grit(2300,.35),x=>x*x*.6+x*.4);thud(d,1.02,1,520,.07);hit(d,1.02,modes(210,LOG,.09),.7,.003);grains(d,1.05,.45,30,grit(1900,.22),x=>x*x);room(d,.18)}],
  mine:[6,.26,(d,v,c)=>{const k=r2(.88,1.14);nz(d,0,.05,{f:[1900*k,1200],q:.9,d:.011,g:1});hit(d,0,modes((c==='b'?560:760)*k,STONY,.02),.8);hit(d,0,[[230,.028,.5]],1,.002);
    grains(d,.012,.13,9,pebble(1100,.3),x=>x*x);grains(d,.01,.12,7,grit(2100,.3),x=>x*x);if(c!=='b')hit(d,.018,[[2350*k,.026,.2],[3300*k,.014,.08]],1,.001);room(d,.08)}],
  hammer:[6,.36,(d,v)=>{const k=r2(.9,1.12),two=v>3;knock(d,0,330*k,1);nz(d,0,.03,{f:600,m:'l',q:.8,d:.012,g:.5});if(two)knock(d,r2(.15,.2),350*k,.6);else if(v>1)grains(d,.03,.08,3,pebble(700,.14));room(d,.1)}],
  built:[1,1.6,d=>{knock(d,0,300,1,.05);thud(d,0,.6);creak(d,.12,.14,380,[40,24],.18);thud(d,.24,.35,420,.05);[74,69,74,78,81].forEach((m,i)=>pluck(d,[.36,.36,.5,.64,.78][i],hz(m-12),1,[.35,.3,.4,.45,.5][i],.45,1.4));flute(d,.78,.42,hz(81),.1);room(d,.16,1.2)}],
  heave:[5,.3,(d,v,c)=>{const g=gob(c),f=r2(165,205)*g.k;nz(d,0,.05,{f:900,q:.7,d:.018,g:.16});voice(d,.02,.17*g.q,{f:[f*.95,f*1.15,f*.8],v:pick(['hm','hu','uh']),sz:g.sz,rough:.5,breath:.3,r:.07});room(d,.06)}],
  mutter:[6,.62,(d,v,c)=>{const g=gob(c);let t=0;const n=2+(v%3);for(let i=0;i<n;i++){const f=r2(210,300)*g.k*(i===n-1?1.12:1),l=r2(.07,.12)*g.q;voice(d,t,l,{f:[f,f*r2(1.05,1.25),f*.9],v:pick(['he','oh','uh','eo','mu']),sz:g.sz,rough:.3,breath:.14,g:r2(.7,1)});t+=l+r2(.025,.06)}room(d,.06)}],
  squeak:[5,.3,(d,v,c)=>{const g=gob(c),f=r2(430,520)*g.k;voice(d,0,.15*g.q,{f:[f,f*1.5,f*.85],v:pick(['ei','ie','ae']),sz:g.sz,rough:.18,breath:.12,r:.06});nz(d,0,.04,{f:700,m:'l',q:.7,d:.015,g:.3});room(d,.06)}],
  trained:[3,.5,d=>{thud(d,0,.5,620,.025);thud(d,.14,.45,560,.025);voice(d,.16,.13,{f:[r2(170,230),r2(200,260),180],v:'ha',rough:.35,breath:.2,g:.6});room(d,.12)}],
  /* what a building sounds like when you tap it */
  s_keep:[1,1.15,d=>{creak(d,0,.5,240,[14,30,20],.75);creak(d,.05,.4,520,[30,44],.14);thud(d,.56,1,480,.07);hit(d,.56,modes(150,LOG,.12),.8,.003);hit(d,.64,modes(640,IRON,.03),.3);room(d,.35,1.6)}],
  s_forge:[1,1.25,d=>{nz(d,0,.42,{f:[380,820,420],m:'l',q:.9,hump:1,g:.8});creak(d,.02,.3,300,[16,22],.12);nz(d,.45,.6,{f:[2900,2000],q:.5,a:.02,d:.16,g:.4});grains(d,.45,.4,16,grit(2500,.25),x=>x*x);hit(d,.42,modes(720,IRON,.07),.34,.001);knock(d,.42,250,.4);room(d,.14)}],
  s_farm:[1,1.2,d=>{for(const [t,f,l] of [[0,380,.07],[.13,400,.07],[.27,390,.08],[.41,430,.24]])voice(d,t,l,{f:[f,f*(l>.1?1.75:1.25),f*.9],v:l>.1?'hae':'ho',sz:1.45,rough:.35,breath:.1,r:.04});creak(d,.68,.26,640,[34,60],.3);knock(d,.98,420,.6);room(d,.1)}],
  s_tavern:[1,1.5,d=>{knock(d,0,340,1,.05);hit(d,0,[[980,.035,.25],[1420,.02,.12]],1);nz(d,.02,.12,{f:1100,q:2,a:.02,d:.04,g:.08});crowd(d,.12,1,7,{f:[110,135,105,120],v:'oheu',late:.35,breath:.1,g:.55});room(d,.3,1.2)}],
  s_training:[1,1,d=>{voice(d,0,.2,{f:[190,250,165],v:'ha',sz:.95,rough:.6,breath:.2,r:.05});for(const t of [.34,.4,.5,.56]){thud(d,t,.35,700,.018);grit(1300,.4)(d,t)}hit(d,.52,modes(900,IRON,.02),.12);room(d,.22,1.3)}],
  s_tower:[1,.9,d=>{creak(d,0,.32,410,[20,38],.4);pluck(d,.36,146,.5,.9,.35,.28);hit(d,.36,modes(300,WOODY,.03),.35);grains(d,.42,.2,5,pebble(800,.14));room(d,.2)}],
  s_mine:[1,.5,d=>{grains(d,0,.3,16,pebble(760,.7),x=>x*x);hit(d,.05,[[2100,.04,.14]],1);room(d,.25)}],
  /* war */
  sword:[7,.3,(d,v,c)=>{const k=r2(.88,1.14),steel=c==='b';thud(d,0,1,r2(700,1000),.026);hit(d,0,modes((v%2?245:310)*k,WOODY,.036),.7,.001);
    nz(d,r2(.008,.02),.09,{f:v%2?[1500,2300]:[2200,1300],q:1.1,hump:1,g:steel?.3:.2});if(steel)hit(d,.004,modes(1080*k,IRON,.06),.26,.001);
    if(v%3===1)voice(d,.02,.12,{f:[r2(120,170),r2(140,190),110],v:'hu',rough:.5,breath:.5,g:.3});room(d,.09)}],
  ring:[3,.8,(d,v,c)=>{thud(d,0,.6,900,.02);const f=r2(1180,1420);hit(d,.002,[[f,.17,.5],[f*1.49,.13,.32],[f*2.02,.08,.16],[f*2.53,.045,.08]],1,.002);hit(d,.004,[[f*1.006,.17,.3]],1,.002);nz(d,0,.06,{f:2100,q:.9,d:.014,g:.3});room(d,.18)},{lp:4600}],
  bow:[6,.3,d=>{const k=r2(.88,1.14);hit(d,0,[[190*k,.03,.7],[380*k,.022,.7],[640*k,.015,.55],[1050*k,.009,.35]],1,.001);nz(d,0,.05,{f:[1500,800],q:.7,d:.011,g:1});nz(d,.02,.19,{f:[3000,1600],q:.7,hump:1.3,g:.3})}],
  tok:[6,.24,d=>{const k=r2(.86,1.18);hit(d,0,modes(560*k,WOODY,.026),1);nz(d,0,.02,{f:1700,q:.9,d:.004,g:.5});nz(d,0,.05,{f:500,m:'l',q:.7,d:.014,g:.5});const f=r2(90,120);for(let i=0;i<5;i++)hit(d,.02+i/f*1.6,[[340*k,.012,.16*(1-i*.18)]],1,.001);room(d,.07)}],
  bolt:[4,.75,d=>{const k=r2(.92,1.1);nz(d,0,.14,{f:[420,980],q:1.2,hump:1.6,g:.4});tone(d,.11,.4,[420*k,210*k,140*k,115*k],.8,{a:.012,d:.1,h:[1,.5,.28,.12]});nz(d,.11,.35,{f:[1700,380],m:'l',q:.8,a:.008,d:.08,g:1.3});grains(d,.17,.45,20,grit(1500,.4),x=>x*x);room(d,.16)}],
  towershot:[4,.5,d=>{const k=r2(.92,1.1);hit(d,0,[[125*k,.05,.55],[250*k,.045,.7],[430*k,.03,.6],[720*k,.016,.35]],1,.002);knock(d,.01,270*k,.8);grains(d,.02,.12,6,pebble(620,.24),x=>x*x);nz(d,.03,.26,{f:[2100,1100],q:.7,hump:1.2,g:.4});room(d,.18,1.2)}],
  stonehit:[4,.32,d=>{thud(d,0,.9,620,.035);hit(d,0,modes(r2(360,470),STONY,.026),.7,.001);grains(d,.02,.2,8,pebble(800,.26),x=>x*x);room(d,.1)}],
  woodhit:[4,.3,d=>{thud(d,0,.8,560,.035);knock(d,0,r2(210,270),.8,.045);creak(d,.05,.1,420,[40,60],.08);room(d,.1)}],
  fall:[6,.5,d=>{const t=r2(.09,.14);voice(d,0,.15,{f:[r2(130,185),110],v:pick(['hu','ho','hm']),rough:.4,breath:.8,g:.42,r:.09});thud(d,t,.85,r2(420,600),.045);nz(d,t,.18,{f:[950,350],q:.6,d:.05,g:.4});thud(d,t+r2(.07,.11),.4,480,.03);hit(d,t+.05,modes(r2(700,900),IRON,.016),.1);room(d,.1)}],
  herofall:[1,2.6,d=>{thud(d,0,.7,500,.06);nz(d,.03,.9,{f:[850,260],m:'l',q:.7,a:.06,d:.25,g:.35});hit(d,.1,BELL.map((r,i)=>[392*r,[1.1,.9,.6,.55,.4,.25][i],[.5,.8,.25,.35,.3,.12][i]]),1,.009);room(d,.35,1.7)},{lp:3800}],
  crumble:[2,2.3,d=>{creak(d,0,.5,190,[12,34],1);tone(d,.02,.55,[150,128,92],.35,{a:.08,h:[1,.6,.45,.3]});grains(d,.35,1.25,80,pebble(620,1),x=>x*x*.8+x*.2);grains(d,.38,.9,12,(q,t)=>thud(q,t,r2(.5,1.1),500,.05),x=>x*x);nz(d,.4,1.7,{f:[1000,520,260],m:'l',q:.6,a:.1,d:.45,g:.75});room(d,.22,1.4)}],
  scuff1:[1,4,d=>{for(let i=0;i<15;i++){const t=R()*4,q=R();thud(d,t,r2(.3,.7),700,.025);if(q<.4)hit(d,t,modes(r2(230,330),WOODY,.03),.35);else if(q<.6)nz(d,t,.09,{f:1500,q:1,hump:1,g:.12})}crowd(d,0,3.9,6,{f:[130,150,120,145],v:'hohu',late:4,rough:.3,breath:.3,g:.22});nz(d,0,4,{f:520,q:.6,a:.001,d:99,g:.05,am:[.5,.5]});room(d,.2)},{loop:1}],
  scuff2:[1,5,d=>{for(let i=0;i<58;i++){const t=R()*5,q=R();thud(d,t,r2(.25,.8),r2(500,850),.028);if(q<.4)hit(d,t,modes(r2(220,340),WOODY,.03),.35);else if(q<.55)nz(d,t,.09,{f:1500,q:1,hump:1,g:.14});else if(q<.62)hit(d,t,modes(1100,IRON,.05),.08)}for(let i=0;i<4;i++)crowd(d,i*1.25,1.6,9,{f:[140,190,160,130],v:'ahoa',late:1.2,rough:.45,breath:.35,g:.5});nz(d,0,5,{f:480,q:.5,a:.001,d:99,g:.13,am:[.4,.4]});room(d,.25,1.3)},{loop:1}],
  /* command */
  p_goblin:[4,.24,(d,v,c)=>{const g=gob(c),f=r2(240,290)*g.k;voice(d,0,.12*g.q,{f:[f,f*1.15,f*1.5],v:pick(['he','ue','ae']),sz:g.sz,rough:.2,breath:.12,r:.04});nz(d,0,.03,{f:1100,q:.8,d:.01,g:.12})}],
  p_one:[4,.26,d=>{const k=r2(.9,1.12);nz(d,0,.05,{f:1300*k,q:.8,d:.014,g:.7});hit(d,.004,modes(430*k,WOODY,.02),.35);nz(d,.065,.05,{f:950*k,q:.8,d:.013,g:.55});hit(d,.07,modes(1250*k,IRON,.014),.12);thud(d,.07,.25,600,.015)}],
  p_army:[2,.5,d=>{for(let i=0;i<7;i++){const t=i*.03+R()*.02;nz(d,t,.05,{f:r2(800,1500),q:.8,d:.013,g:r2(.2,.5)});if(i%2)hit(d,t,modes(r2(900,1400),IRON,.012),.07)}for(const t of [.2,.215,.23])thud(d,t,.5,640,.03);room(d,.12)}],
  step:[4,.24,d=>{for(const [t,g] of [[0,.8],[.095,.6]]){thud(d,t,g,r2(620,820),.016);grit(1700,.9)(d,t+.004);grit(2200,.8)(d,t+.014);grit(1500,.5)(d,t+.026)}}],
  toarms:[3,.4,d=>{nz(d,0,.1,{f:[1100,2000],q:1.1,hump:1.3,g:.32});drum(d,.075,r2(150,172),.85,.07);voice(d,.075,.14,{f:[r2(150,180),r2(185,215),150],v:'ha',rough:.5,breath:.35,g:.4});room(d,.12)}],
  towork:[3,.3,(d,v,c)=>{const g=gob(c),f=r2(230,270)*g.k;voice(d,0,.15*g.q,{f:[f,f*1.25,f*1.05],v:'ai',sz:g.sz,rough:.2,breath:.12,r:.05});knock(d,.13,520,.22)}],
  stake:[3,.42,d=>{for(const [t,g] of [[0,1],[.16,.75]]){knock(d,t,r2(400,440),g,.03);thud(d,t,g*.7,460,.04)}grains(d,.17,.1,4,grit(1100,.25));room(d,.1)}],
  nope:[2,.3,d=>{hit(d,0,modes(330,LOG,.035),.8,.003);hit(d,.105,modes(262,LOG,.045),1,.003);nz(d,0,.03,{f:500,m:'l',q:.7,d:.01,g:.3})}],
  purse:[2,.42,d=>{nz(d,0,.07,{f:[900,500],q:.7,d:.022,g:.8});nz(d,.09,.06,{f:800,q:.7,d:.02,g:.5});hit(d,.1,[[1750,.03,.35],[2650,.018,.14]],1,.001);hit(d,.17,[[1620,.024,.2],[2450,.014,.08]],1,.001)}],
  button:[3,.12,d=>{const k=r2(.95,1.07);hit(d,0,modes(620*k,WOODY,.016),1,.0015);nz(d,0,.012,{f:1200,q:.8,d:.003,g:.3})}],
  queue:[2,.24,d=>{knock(d,0,480,.7,.022);coin(.32,1500,1800)(d,.045);coin(.22,1600,1900)(d,.085)}],
  /* The Gauntlet */
  card_up:[3,.16,d=>{nz(d,0,.05,{f:[1500,2500],q:.8,hump:1.2,g:.7});hit(d,.03,modes(r2(640,740),WOODY,.01),.4);nz(d,.035,.02,{f:1900,q:.9,d:.005,g:.5})}],
  card_down:[4,.24,d=>{nz(d,0,.04,{f:[2300,900],q:.7,d:.008,g:1});hit(d,0,modes(r2(260,300),WOODY,.04),.8,.001);thud(d,0,.6,650,.022);room(d,.14)}],
  card_no:[2,.12,d=>{hit(d,0,modes(400,LOG,.018),1,.003);nz(d,0,.02,{f:700,m:'l',q:.7,d:.006,g:.4})}],
  in_goblins:[2,.8,(d,v,c)=>{const g=gob(c);for(let i=0;i<8;i++)thud(d,i*.055+R()*.012,.24,900,.01);for(let i=0;i<4;i++){const f=r2(270,370)*g.k;voice(d,.08+i*.13+R()*.05,.09,{f:[f,f*1.3,f],v:pick(['he','hi','ho']),sz:g.sz*r2(.95,1.1),rough:.25,breath:.12,g:.8})}room(d,.1)}],
  in_warrior:[2,.6,d=>{thud(d,0,1,520,.045);thud(d,.17,.9,480,.05);hit(d,.17,modes(560,IRON,.03),.24,.001);voice(d,.2,.16,{f:[130,165,115],v:'hu',sz:.92,rough:.6,breath:.3,g:.6});room(d,.14)}],
  in_marksman:[2,.6,d=>{nz(d,0,.18,{f:[700,1400,800],q:.7,hump:1.2,g:.6});thud(d,.12,.35,700,.016);pluck(d,.24,196,.3,.8,.4,.22);nz(d,.24,.03,{f:1000,q:.8,d:.01,g:.3});room(d,.12)}],
  in_mage:[2,.95,d=>{nz(d,0,.5,{f:[380,900,500],q:1.4,hump:1.5,g:.4});tone(d,.05,.8,[196,220,220],.5,{a:.18,r:.35,h:[1,.5,.2,.08],vib:[6,.012]});tone(d,.12,.7,[294,330,330],.35,{a:.2,r:.35,h:[1,.3,.1]});grains(d,.35,.35,8,grit(1500,.18));room(d,.25,1.3)}],
  in_hero:[2,1,d=>{thud(d,0,1,480,.055);thud(d,.16,.8,520,.045);horn(d,.14,.2,220,.4);horn(d,.33,.46,330,.5);room(d,.25,1.4)}],
  in_post:[2,.65,d=>{knock(d,0,300,1);knock(d,.15,320,.7);thud(d,.32,.9,440,.06);hit(d,.32,modes(330,STONY,.03),.6);grains(d,.34,.16,7,pebble(700,.25),x=>x*x);room(d,.12)}],
  rally:[1,.22,d=>{hit(d,0,[[440,.055,1],[1760,.014,.2],[880,.03,.3]],1,.0025);nz(d,0,.01,{f:900,q:.8,d:.003,g:.2})}],
  rally_full:[1,1.2,d=>{[57,62,66,69].forEach((m,i)=>tone(d,i*.045,1.05-i*.04,hz(m),[.5,.55,.5,.4][i],{a:.12,d:.36,r:.25,h:[1,.35,.12,.04]}));hit(d,0,modes(520,WOODY,.02),.2);room(d,.25,1.4)},{lp:3600}],
  fire:[2,1.8,d=>{nz(d,0,.09,{f:[2300,3000],q:.7,hump:.8,g:.5});nz(d,.07,1.15,{f:[260,1250,900,380],m:'l',q:.8,hump:.75,g:1.2,am:[13,.45]});tone(d,.1,.8,[95,140,75],.4,{a:.1,d:.3,h:[1,.6,.4,.25]});grains(d,.15,1.5,60,grit(1700,.55),x=>x*.9);room(d,.12)}],
  mend:[2,1.8,d=>{nz(d,0,.55,{f:[640,980,560],q:1.1,hump:1.3,g:.45});[62,66,69,74,76].forEach((m,i)=>tone(d,.08+i*.05,1.55-i*.05,hz(m),[.55,.5,.5,.4,.2][i],{a:.16,d:.5,r:.35,h:[1,.22,.06]}));room(d,.35,1.6)},{lp:3800}],
  frost:[2,1.6,d=>{let x=0;while(x<.4){const p=x/.4;hit(d,x,[[r2(980,1100),.016,.7],[1720,.01,.35],[2500,.007,.15]],.8*Math.sin(Math.PI*Math.min(1,p+.12)),.001);x+=1/(at([22,95,60],p)*r2(.7,1.4))}thud(d,.4,.5,700,.03);nz(d,.32,1.1,{f:[1800,900,480],q:.7,a:.05,d:.32,g:.45});tone(d,.36,1,[523,494],.13,{a:.2,d:.35,r:.3,h:[1,.12]});room(d,.3,1.6)},{lp:4400}],
  lean:[1,4,d=>{for(const t of [0,.32,2,2.32])drum(d,t,t%2<.1?98:92,t%2<.1?.7:.45,.09);crowd(d,0,3.8,9,{f:[125,150,135,160],v:'oheo',late:4,breath:.25,g:.4});nz(d,0,4,{f:420,q:.6,a:.001,d:99,g:.05});room(d,.3,1.5)},{loop:1}],
  drumroll:[1,2.4,d=>{[[0,1,1],[.45,0,.5],[.6,1,.7],[.9,0,.55],[1.2,1,.95],[1.65,0,.5],[1.8,0,.6],[1.95,0,.5],[2.1,0,.7],[2.25,0,.55]].forEach(([t,lo,g])=>drum(d,t,lo?104:188,g,lo?.12:.05));room(d,.22,1.3)},{loop:1}],
  cheer:[2,1.7,d=>{crowd(d,0,1.05,18,{f:[190,270,285,230],v:'eaah',late:.35,rough:.2,breath:.3,g:1.6});grains(d,.2,1.2,40,(q,t)=>nz(q,t,.02,{f:r2(900,1500),q:.8,d:.005,g:r2(.1,.3)}));room(d,.35,1.6)}],
  groan:[1,1.5,d=>{crowd(d,0,1,14,{f:[210,195,160,130],v:'aoou',late:.25,breath:.3,g:1.5});room(d,.35,1.6)}],
  keepfall:[1,3,d=>{thud(d,0,1.6,420,.14);creak(d,.05,.5,170,[10,26],1);grains(d,.25,1.5,110,pebble(540,1),x=>x*x);grains(d,.2,1.1,16,(q,t)=>thud(q,t,r2(.6,1.3),460,.06),x=>x*x);nz(d,.15,2.6,{f:[1100,460,220],m:'l',q:.6,a:.08,d:.7,g:1});room(d,.35,1.8)}],
  /* The Warband */
  warcry:[2,1.6,d=>{voice(d,0,.75,{f:[140,215,235,180],v:'oaah',sz:.88,rough:.65,breath:.25,r:.2,a:.05});crowd(d,.5,.6,7,{f:[170,240,190],v:'eah',late:.12,rough:.5,breath:.25,g:1.5});thud(d,.52,.6,560,.04);room(d,.3,1.6)}],
  volley:[2,1.3,d=>{for(let i=0;i<9;i++){const t=R()*.11,k=r2(.85,1.2);hit(d,t,[[185*k,.03,.6],[370*k,.02,.4],[640*k,.012,.2]],1,.001);nz(d,t,.03,{f:900,q:.8,d:.01,g:.4})}nz(d,.08,.5,{f:[2300,1400],q:.8,hump:1,g:.3});for(let i=0;i<10;i++)hit(d,.42+R()*.42,modes(r2(480,720),WOODY,.024),r2(.35,.8));room(d,.16)}],
  blast:[2,1.9,d=>{nz(d,0,.3,{f:[300,1100],q:1.2,hump:1.7,g:.6});tone(d,.26,.9,[290,120,66,58],1.2,{a:.01,d:.2,h:[1,.6,.4,.22,.1]});nz(d,.26,.9,{f:[1500,520,220],m:'l',q:.7,a:.006,d:.2,g:1.6});grains(d,.32,1.3,60,grit(1500,.6),x=>x*x);grains(d,.4,.9,20,pebble(560,.4),x=>x*x);room(d,.28,1.6)}],
  shrine:[1,2.8,d=>{for(const [m,g] of [[57,.5],[62,.6],[69,.5],[74,.28]]){voice(d,.02,2.5,{f:[hz(m),hz(m)*1.002,hz(m)],v:'uou',breath:.06,a:.45,r:1,g:g*.9});tone(d,0,2.6,hz(m),g*.35,{a:.4,r:1,h:[1,.1]})}room(d,.45,1.9)},{lp:3200}],
  freed:[1,1.6,d=>{crowd(d,0,.8,6,{f:[180,250,270,210],v:'heah',late:.4,rough:.35,breath:.25,g:1.4});grains(d,.1,.35,5,(q,t)=>hit(q,t,modes(r2(620,900),IRON,.025),.16));room(d,.22,1.3)}],
  chest:[1,1.5,d=>{creak(d,0,.32,470,[22,46],.5);thud(d,.36,.7,560,.04);grains(d,.42,.6,22,coin(.55,1300,2300),x=>x*x);room(d,.18)},{lp:5200}],
  camp:[1,1,d=>{drum(d,0,150,.8,.09);[69,74].forEach((m,i)=>pluck(d,.1+i*.13,hz(m-12),.8,.6,.4,1));crowd(d,.12,.4,5,{f:[180,250,210],v:'ha',late:.1,rough:.4,g:.7});room(d,.2)}],
  /* warnings and endings */
  alarm:[1,1.8,(d,v,c)=>{if(c==='b'){tone(d,0,1.5,[165,200,220,220,214,196],.9,{a:.09,r:.4,h:[1,.9,.75,.55,.38,.24,.15,.08],bright:.35,vib:[5.5,.012]});nz(d,0,1.4,{f:700,q:1.5,a:.05,d:.6,g:.1})}
    else{horn(d,0,.36,196,.8,.4);horn(d,.36,.95,[262,262,262,258],.95,.4);horn(d,.36,.95,196,.3,.4)}room(d,.3,1.6)},{lp:3400}],
  wave:[1,1.9,d=>{for(const [t,g] of [[0,1],[.22,.6],[.44,1],[.66,.6],[.88,1.1]])drum(d,t,102,g,.1);horn(d,.88,.7,147,.7,.4);room(d,.3,1.6)},{lp:3600}],
  ready:[1,1.1,d=>{knock(d,0,520,.35,.02);[69,74].forEach((m,i)=>pluck(d,.05+i*.12,hz(m-12),.95,.8,.4,1.2));tone(d,.17,.6,hz(74),.1,{a:.02,d:.2,h:[1,.1]});room(d,.18)}],
  heroin:[1,1.4,d=>{thud(d,0,.7,520,.04);horn(d,.05,.17,220,.5);horn(d,.22,.17,294,.5);horn(d,.39,.6,330,.6);crowd(d,.42,.5,6,{f:[180,250,220],v:'ha',late:.15,g:.6});room(d,.28,1.5)}],
  victory:[1,3.6,d=>{const T=.15;[[0,74,1],[2,76,.9],[3,78,1],[5,81,.9],[6,79,.9],[7,78,.8],[8,76,.8],[9,78,1.1]].forEach(([s,m,g])=>{flute(d,s*T,s===9?.9:T*1.7,hz(m),.3*g);pluck(d,s*T,hz(m-12),1.2,.45*g,.5,1.4)});
    for(const [s,m] of [[0,50],[0,57],[3,54],[3,62],[6,55],[6,59],[9,50],[9,57],[9,62],[9,66]])pluck(d,s*T,hz(m),1.6,.4,.35,1.8);for(const s of [0,3,5,6,9])drum(d,s*T,s===9?110:165,s===9?.8:.45,.07);crowd(d,.95,1.3,16,{f:[190,270,285,235],v:'eaah',late:.5,breath:.3,g:1.1});room(d,.28,1.5)}],
  defeat:[1,4,d=>{[[0,69,.55],[.5,67,.55],[1,65,.6],[1.6,64,.3],[1.9,62,1.4]].forEach(([t,m,l])=>flute(d,t,l,hz(m),.3));for(const [t,m] of [[0,50],[0,57],[1,46],[1,53],[1.9,50],[2.02,57],[2.14,62],[2.26,65]])pluck(d,t,hz(m),2,.5,.25,2.2);drum(d,1.9,90,.4,.14);room(d,.35,1.8)},{lp:3800}],
  secret:[1,1.9,d=>{[62,64,69,71,74,76,81].forEach((m,i)=>pluck(d,i*.065,hz(m),1.3,.4+i*.05,.5,1.5));nz(d,.1,.9,{f:[900,1900],q:1.4,hump:1.5,g:.14});tone(d,.42,1.2,hz(81),.2,{a:.12,d:.4,r:.3,h:[1,.12],vib:[6,.008]});tone(d,.46,1.1,hz(76),.16,{a:.12,d:.4,r:.3,h:[1,.12]});room(d,.4,1.8)}],
  gold:[1,3.2,(d,v,c)=>{const n=c==='b'?16:34,l=c==='b'?.6:1;creak(d,0,.06,700,[30,40],.08);nz(d,0,.1,{f:800,q:.7,d:.03,g:.4});grains(d,.05,l,n,coin(.75,1150,2200),x=>Math.pow(x,1.35));grains(d,.1,l,n>>1,(q,t)=>nz(q,t,.02,{f:1100,q:.8,d:.006,g:.25}));
    const t=l+.12;nz(d,t-.1,1,{f:[320,1500,520],m:'l',q:.8,hump:1.2,g:.7,am:[11,.3]});hit(d,t+.12,[[196,.9,.4],[392,.8,.6],[588,.6,.35],[784,.45,.3],[1176,.3,.12]],.8,.012);
    [62,69,74,78,81].forEach((m,i)=>tone(d,t+.1+i*.05,1.7-i*.05,hz(m),[.45,.45,.4,.3,.18][i],{a:.2,d:.55,r:.4,h:[1,.25,.08]}));if(c!=='b')[86,90,93].forEach((m,i)=>hit(d,t+.35+i*.13,[[hz(m),.32,.12]],1,.008));room(d,.35,1.8)},{lp:5200}],
  /* the places: a bed that loops, and things heard now and then */
  b_leaves:[1,9,d=>{nz(d,0,9,{f:720,q:.4,a:.001,d:99,g:.7,am:[.11,.8]});nz(d,0,9,{f:2100,q:.5,a:.001,d:99,g:.24,am:[.22,.9]});nz(d,0,9,{f:1300,q:.6,a:.001,d:99,g:.24,am:[.33,.9]})},{loop:1}],
  b_stream:[1,8,d=>{nz(d,0,8,{f:620,q:.5,a:.001,d:99,g:.3,am:[.25,.3]});for(let i=0;i<420;i++){const f=r2(420,1250);tone(d,R()*8,.06,[f,f*r2(1.1,1.5)],r2(.05,.22),{a:.006,d:.016,h:[1]})}room(d,.1)},{loop:1}],
  b_drywind:[1,10,d=>{nz(d,0,10,{f:[420,680,380,820,520,420],q:2.4,a:.001,d:99,g:1,am:[.1,.7]});nz(d,0,10,{f:[900,1300,800,1100,900],q:3,a:.001,d:99,g:.22,am:[.2,.9]})},{loop:1}],
  b_hush:[1,9,d=>{nz(d,0,9,{f:320,m:'l',q:.6,a:.001,d:99,g:.8,am:[.11,.4]});nz(d,0,9,{f:850,q:.6,a:.001,d:99,g:.12,am:[.22,.9]})},{loop:1}],
  b_tavern:[1,9,d=>{nz(d,0,9,{f:300,m:'l',q:.6,a:.001,d:99,g:.5,am:[.33,.4]});for(let i=0;i<90;i++)nz(d,R()*9,.015,{f:r2(700,2200),q:1,d:r2(.002,.006),g:r2(.1,.9)});for(let i=0;i<5;i++)crowd(d,i*1.8,2.2,4,{f:[115,140,120,135],v:'oheu',late:1.4,breath:.12,g:.32});room(d,.3,1.3)},{loop:1}],
  b_stands:[1,8,d=>{for(let i=0;i<5;i++)crowd(d,i*1.6,2.4,7,{f:[130,160,140,150],v:'ohea',late:1.4,breath:.2,g:.5});nz(d,0,8,{f:430,q:.5,a:.001,d:99,g:.18});room(d,.45,1.8)},{loop:1}],
  o_bird1:[3,.9,(d,v)=>{let t=0;for(let i=0;i<3+v;i++){const f=r2(2100,2900);tone(d,t,.07,[f,f*1.18,f*.92],.5,{a:.012,r:.03});t+=r2(.09,.15)}room(d,.45,1.9)},{lp:5200}],
  o_bird2:[2,1.1,d=>{const f=r2(1500,1750);tone(d,0,.16,[f,f*1.04,f],.5,{a:.03,r:.06});tone(d,.24,.3,[f*.8,f*.79,f*.75],.5,{a:.03,r:.12});room(d,.5,1.9)},{lp:4200}],
  o_hawk:[2,1.6,d=>{tone(d,0,.75,[1900,2250,2100,1650,1350],.4,{a:.04,r:.25,h:[1,.25],vib:[22,.012]});nz(d,0,.7,{f:[2100,1500],q:6,hump:1,g:.14});room(d,.6,2.2)},{lp:3600}],
  o_drip:[3,.7,d=>{const f=r2(620,900);tone(d,0,.07,[f,f*1.7],.8,{a:.002,d:.02});if(R()<.5)tone(d,.13,.05,[f*1.3,f*1.9],.35,{a:.002,d:.014});room(d,.6,2)}],
  o_rustle:[3,.8,d=>{grains(d,0,.55,26,grit(1500,.6));nz(d,0,.55,{f:1200,q:.6,hump:1.2,g:.2,am:[9,.7]});room(d,.15)}],
  o_reeds:[2,1.4,d=>{nz(d,0,1.3,{f:[1100,1800,1000],q:.8,hump:1.4,g:.7,am:[6,.5]});grains(d,.2,.9,14,grit(1500,.25))}],
  o_plop:[2,.5,d=>{tone(d,0,.1,[260,620],.9,{a:.003,d:.03,h:[1,.2]});nz(d,.02,.12,{f:900,q:.8,d:.03,g:.2});room(d,.3)}],
  o_sign:[2,1.5,d=>{creak(d,0,.4,620,[16,30,18],.6);creak(d,.7,.45,560,[14,26,14],.45);room(d,.2)}],
  o_cart:[2,2.6,d=>{nz(d,0,2.5,{f:360,m:'l',q:.8,hump:1.2,g:.6,am:[3.1,.5]});for(let i=0;i<15;i++){const t=.15+i*.16+R()*.03,g=Math.sin(Math.PI*t/2.6);thud(d,t,.4*g,480,.02);if(i%3===0)creak(d,t,.09,520,[30,40],.2*g)}room(d,.3,1.6)},{lp:2600}],
  o_stones:[2,.8,d=>{grains(d,0,.5,8,pebble(700,.7),x=>x*x);room(d,.45,2)}],
  o_mug:[2,.5,d=>{knock(d,0,r2(330,390),1,.045);hit(d,0,[[1010,.03,.2]],1);room(d,.35,1.3)}],
  o_drill:[2,1.6,d=>{voice(d,0,.18,{f:[180,225,160],v:'ha',rough:.5,breath:.2});for(let i=0;i<4;i++)thud(d,.45+i*.26,.5,650,.02);room(d,.7,2.2)},{lp:2200}],
  o_laugh:[2,.9,d=>{const f=r2(130,170);for(let i=0;i<4;i++)voice(d,i*.13,.09,{f:[f*(1.25-i*.07),f*(1.1-i*.07)],v:'ha',rough:.3,breath:.3,g:1-i*.12});room(d,.55,1.6)},{lp:2600}],
  /* the band: single notes, put together while the music plays */
  n_lute:[5,2.2,(d,v)=>{pluck(d,0,hz(46+v*7),2.15,1,.42,2.6);hit(d,0,modes(210,LOG,.03),.12);room(d,.2,1.3)}],
  n_flute:[4,1.9,(d,v)=>{flute(d,0,1.8,hz(67+v*5),1);room(d,.3,1.5)},{lp:5000}],
  n_drone:[2,4,(d,v)=>{const f=[73.5,98][v];tone(d,0,4,f,.6,{a:.001,r:.001,h:[1,.8,.5,.4,.26,.18,.1]});tone(d,0,4,f*1.5,.4,{a:.001,r:.001,h:[1,.6,.36,.2,.1]});nz(d,0,4,{f:600,q:.8,a:.001,d:99,g:.03})},{loop:1,lp:1500}],
  n_drumlo:[2,.7,d=>{drum(d,0,r2(98,104),1,.13);room(d,.2,1.3)}],
  n_drumhi:[2,.35,d=>{drum(d,0,r2(186,200),1,.05);room(d,.14)}]
};
// the voices follow one choice, whichever sound they are in
const CHOICE={chop:'chop',mine:'mine',sword:'sword',alarm:'alarm',gold:'gold',heave:'goblin',mutter:'goblin',squeak:'goblin',p_goblin:'goblin',towork:'goblin',in_goblins:'goblin'};
function make(name,v,c){
  const [n,len,fn,o={}]=BANK[name]; R=rng(seedOf(name)+v*7919+(c==='b'?31337:0)); for(let i=0;i<4;i++)R(); WRAP=o.loop||0;
  const d=buf(len); fn(d,v,c||'a'); const out=finish(d,o); WRAP=0; return out;
}
return {S,BANK,CHOICE,make,loud,LEVEL,count:n=>BANK[n][0]};
};

/* ================= Part two: playing them =================
   Three groups, each with its own volume: the game's sounds (fx), the places, the music. Alerts skip the hush that falls on the
   rest. Everything ends in one gentle limiter, so a big fight gets thicker, not louder.
   Nothing exists before the first tap; muted or hidden, the audio is suspended and the clock below stops. */
const DDWC_SOUND=(()=>{
if(typeof window==='undefined') return null;
// v: loudness beside the others (1 is loud). gap: shortest time between two (s). max: how many at once. up: never dropped (2) or may push out others (1).
// hit: part of a fight, so it thins out as the fight grows and the crowd beds take over. ui: an answer to the finger. dry: no pan
const KIND={
  chop:{v:.4,gap:.08,max:4},creak:{v:.2,gap:4,max:1},treefall:{v:.42,gap:1.5,max:2},mine:{v:.32,gap:.08,max:4},hammer:{v:.36,gap:.09,max:3},built:{v:.6,gap:.4,max:2,up:1},
  heave:{v:.2,gap:.7,max:2},mutter:{v:.24,gap:.9,max:2},squeak:{v:.34,gap:.35,max:2},trained:{v:.34,gap:.3,max:2},
  s_keep:{v:.55,gap:.25,max:1,ui:1},s_forge:{v:.5,gap:.25,max:1,ui:1},s_farm:{v:.4,gap:.25,max:1,ui:1},s_tavern:{v:.5,gap:.25,max:1,ui:1},s_training:{v:.5,gap:.25,max:1,ui:1},s_tower:{v:.45,gap:.25,max:1,ui:1},s_mine:{v:.4,gap:.25,max:1,ui:1},
  sword:{v:.5,gap:.055,max:5,hit:1},ring:{v:.2,gap:2.5,max:1,hit:1},bow:{v:.34,gap:.06,max:4,hit:1},tok:{v:.36,gap:.06,max:4,hit:1},bolt:{v:.5,gap:.1,max:3,hit:1},towershot:{v:.5,gap:.1,max:3,hit:1},
  stonehit:{v:.4,gap:.22,max:2,hit:1},woodhit:{v:.4,gap:.22,max:2,hit:1},fall:{v:.42,gap:.12,max:3},herofall:{v:.8,gap:1,max:1,up:2},crumble:{v:.8,gap:.4,max:2,up:1},
  scuff1:{v:.3},scuff2:{v:.42},
  p_goblin:{v:.34,gap:.06,max:2,ui:1},p_one:{v:.38,gap:.06,max:2,ui:1},p_army:{v:.42,gap:.08,max:2,ui:1},step:{v:.36,gap:.06,max:2,ui:1},toarms:{v:.48,gap:.08,max:2,ui:1},towork:{v:.34,gap:.08,max:2,ui:1},
  stake:{v:.5,gap:.1,max:2,ui:1},nope:{v:.36,gap:.12,max:1,ui:1},purse:{v:.4,gap:.15,max:1,ui:1},button:{v:.26,gap:.04,max:2,ui:1},queue:{v:.34,gap:.06,max:2,ui:1},
  card_up:{v:.36,gap:.05,max:2,ui:1},card_down:{v:.5,gap:.05,max:2,ui:1},card_no:{v:.34,gap:.08,max:1,ui:1},
  in_goblins:{v:.42,gap:.15,max:2},in_warrior:{v:.5,gap:.15,max:2},in_marksman:{v:.4,gap:.15,max:2},in_mage:{v:.42,gap:.15,max:2},in_hero:{v:.6,gap:.2,max:2,up:1},in_post:{v:.5,gap:.15,max:2},
  rally:{v:.14,gap:.05,max:2,ui:1},rally_full:{v:.26,gap:4,max:1,ui:1},fire:{v:.8,gap:.15,max:2,up:1},mend:{v:.55,gap:.15,max:2,up:1},frost:{v:.6,gap:.15,max:2,up:1},
  lean:{v:.36},drumroll:{v:.5},cheer:{v:.55,gap:.6,max:2,up:1},groan:{v:.5,gap:.6,max:2,up:1},keepfall:{v:1,gap:1,max:1,up:2},
  warcry:{v:.75,gap:.3,max:2,up:1},volley:{v:.65,gap:.3,max:2,up:1},blast:{v:.85,gap:.3,max:2,up:1},shrine:{v:.5,gap:1,max:1,up:1},freed:{v:.55,gap:1,max:1,up:1},chest:{v:.55,gap:1,max:1,up:1},camp:{v:.5,gap:1,max:1,up:1},
  alarm:{v:.72,gap:2,max:1,up:2},wave:{v:.62,gap:2,max:1,up:2},ready:{v:.42,gap:.3,max:1,up:2},heroin:{v:.55,gap:.6,max:1,up:2},victory:{v:.8,gap:1,max:1,up:2},defeat:{v:.65,gap:1,max:1,up:2},secret:{v:.5,gap:1,max:1,up:2},gold:{v:.7,gap:.3,max:2,up:2}
};
const OUT=1.15;                                                 // the whole mix, before the limiter
const VOICES=16;                                                // game sounds at once, beds and music apart
// each place: a bed, and things heard now and then [sound, about every so many seconds, loudness]
const PLACES={
  wildwood:{bed:'b_leaves',v:.075,odd:[['o_bird1',9,.09],['o_bird2',16,.08],['o_rustle',24,.06]]},
  divide:{bed:'b_stream',v:.085,odd:[['o_reeds',12,.09],['o_plop',10,.1],['o_bird2',30,.06]]},
  crags:{bed:'b_drywind',v:.1,odd:[['o_hawk',26,.08],['o_stones',18,.1]]},
  deepwood:{bed:'b_hush',v:.07,odd:[['o_drip',8,.13],['o_rustle',15,.1],['o_bird2',45,.04]]},
  road:{bed:'b_leaves',v:.05,odd:[['o_sign',15,.1],['o_cart',28,.12],['o_bird1',24,.06]]},
  proving:{bed:'b_stands',v:.075,odd:[['o_laugh',26,.05]]},
  tavern:{bed:'b_tavern',v:.13,odd:[['o_mug',8,.14],['o_laugh',17,.1]]},
  training:{bed:'b_tavern',v:.08,odd:[['o_drill',14,.11],['o_mug',16,.1]]}
};
/* The band. Written for this game: a tune in D, six quick beats to the bar, for flute and lute.
   A tune is [note, length in beats] pairs; a chord is the four strings the lute walks over. */
const TUNE={A:[[62,2],[65,1],[69,2],[67,1],[65,2],[64,1],[62,3],[60,2],[64,1],[67,2],[65,1],[64,6]],B:[[62,2],[65,1],[69,2],[67,1],[65,2],[64,1],[62,3],[60,2],[64,1],[67,1],[65,1],[64,1],[62,6]],
  C:[[69,2],[72,1],[74,3],[72,1],[71,1],[69,1],[67,3],[65,2],[67,1],[69,2],[65,1],[67,6]],D:[[69,2],[72,1],[74,2],[72,1],[71,2],[69,1],[67,3],[65,1],[64,1],[62,1],[64,2],[60,1],[62,6]]};
const CH={d:[50,57,62,65],c:[48,55,60,64],a:[45,52,57,60],f:[53,57,60,65],g:[47,55,59,62],b:[46,53,58,62]};
const HARM={A:'ddca',B:'ddcd',C:'fgdc',D:'fgad'};
const PREF='ddwc.sound', DEF={fx:35,place:60,music:45,pick:{mine:'b',sword:'b'}};   // Spike's choices by ear, 24 Dec; a player's own saved choices win
const st={ctx:null,bus:null,muted:false,buf:new Map(),want:[],asked:new Set(),busy:false,worker:null,synth:null,voices:[],last:{},turn:{},count:{},beds:{},heat:0,place:null,placeV:1,oddAt:[],band:{mode:'none',at:0,rest:0,run:0},file:{mode:'none',cur:null,pos:{},buf:new Map(),state:{},opened:false,rest:0,grace:0,clock:null},timer:0,quietTill:0,uiAt:-9,made:0,pref:load()};
function load(){let p={};try{p=JSON.parse(localStorage.getItem(PREF)||'{}')||{}}catch(_){} const n=(v,d)=>typeof v==='number'&&v>=0&&v<=100?v:d, k=p.pick&&typeof p.pick==='object'?p.pick:{},o=Object.assign({},DEF.pick);for(const c in k)if(k[c]==='a'||k[c]==='b')o[c]=k[c];return {fx:n(p.fx,DEF.fx),place:n(p.place,DEF.place),music:n(p.music,DEF.music),pick:o}}
function keep(){try{localStorage.setItem(PREF,JSON.stringify(st.pref))}catch(_){}}
const synth=()=>st.synth||(st.synth=DDWC_SYNTH());
const law=v=>Math.pow(v/70,1.7);                                // a slider at 70 is the mix as designed
const variants=n=>synth().BANK[n]?synth().BANK[n][0]:0, choiceOf=n=>{const g=synth().CHOICE[n];return g&&st.pref.pick[g]||'a'};
const now=()=>st.ctx?st.ctx.currentTime:0, running=()=>!!st.ctx&&st.ctx.state==='running'&&!st.muted;

/* ---- making them: a background worker works through a list, the most needed first ---- */
const FIRST=['button','p_one','p_goblin','p_army','step','towork','toarms','chop','mine','hammer','queue','nope','purse','stake','card_up','card_down','card_no','rally','sword','bow','tok','fall','heave','mutter','squeak'];
const rest=()=>Object.keys(KIND).filter(n=>!FIRST.includes(n));
function want(names,front){for(const n of names)for(let v=0;v<variants(n);v++){const c=choiceOf(n),k=n+'_'+v+c;if(st.asked.has(k)){if(front){const i=st.want.findIndex(w=>w.k===k);if(i>0)st.want.unshift(st.want.splice(i,1)[0])}continue}st.asked.add(k);st.want[front?'unshift':'push']({k,n,v,c})} feed()}
function feed(){
  if(st.busy||!st.want.length||!st.ctx||st.muted||document.hidden) return; const w=st.want.shift(); st.busy=true;
  const got=d=>{st.busy=false;const b=st.ctx.createBuffer(1,d.length,synth().S);b.getChannelData(0).set(d);st.buf.set(w.k,b);st.made++;feed()};
  if(st.worker===null) try{
    const url=URL.createObjectURL(new Blob(['const Y=('+DDWC_SYNTH.toString()+')();onmessage=e=>{const {n,v,c}=e.data,d=Y.make(n,v,c);postMessage(d,[d.buffer])}'],{type:'text/javascript'}));
    st.worker=new Worker(url);st.worker.onerror=e=>{if(e.preventDefault)e.preventDefault();st.worker=false;if(st.cur){st.want.unshift(st.cur);st.cur=null}st.busy=false;feed()};
  }catch(_){st.worker=false}
  st.cur=w;
  if(st.worker){st.worker.onmessage=e=>{st.cur=null;got(e.data)};st.worker.postMessage(w)}
  else setTimeout(()=>{st.cur=null;got(synth().make(w.n,w.v,w.c))},40);                      // no worker here: one at a time, between frames
}

/* ---- the desk ---- */
function start(){
  const AC=window.AudioContext||window.webkitAudioContext; if(!AC) return false;
  const c=st.ctx=new AC(), G=v=>{const g=c.createGain();g.gain.value=v;return g}, B=st.bus={fx:G(1),muffle:c.createBiquadFilter(),duck:G(1),alert:G(1),place:G(1),pduck:G(1),music:G(1),mduck:G(1),out:G(OUT),lim:c.createDynamicsCompressor()};
  B.muffle.type='lowpass';B.muffle.frequency.value=11000;B.muffle.Q.value=.4;B.lim.threshold.value=-9;B.lim.knee.value=8;B.lim.ratio.value=8;B.lim.attack.value=.004;B.lim.release.value=.16;
  B.fx.connect(B.muffle);B.muffle.connect(B.duck);B.duck.connect(B.out);B.alert.connect(B.out);B.place.connect(B.pduck);B.pduck.connect(B.out);B.music.connect(B.mduck);B.mduck.connect(B.out);B.out.connect(B.lim);B.lim.connect(c.destination);
  levels(0); const s=c.createBufferSource();s.buffer=c.createBuffer(1,1,22050);s.connect(c.destination);s.start(0);      // older iPads only unlock once a sound starts inside the tap
  want(FIRST);want(rest()); return true;
}
function levels(t){const B=st.bus;if(!B)return;const at=now();for(const [b,k] of [['fx','fx'],['alert','fx'],['place','place'],['music','music']])B[b].gain.setTargetAtTime(law(st.pref[k]),at,t==null?.03:t||.001)}
// call from any tap: makes the desk the first time, wakes it after that. Muted, it does nothing at all
function unlock(){try{if(st.muted||document.hidden)return;if(!st.ctx&&!start())return;if(st.ctx.state!=='running')st.ctx.resume().catch(()=>{});clock(true);feed()}catch(_){}}
function mute(m){st.muted=!!m;if(!st.ctx)return;if(m){st.bus.out.gain.setTargetAtTime(0,now(),.015);clock(false);setTimeout(()=>{if(st.muted&&st.ctx.state==='running')st.ctx.suspend().catch(()=>{})},90)}
  else{st.bus.out.gain.cancelScheduledValues(now());st.bus.out.gain.setTargetAtTime(OUT,now(),.02);unlock()}}
function hide(h){if(!st.ctx)return;if(h){clock(false);st.ctx.suspend().catch(()=>{})}else if(!st.muted){st.ctx.resume().catch(()=>{});clock(true);feed()}}
function clock(on){if(on&&!st.timer)st.timer=setInterval(tick,130);else if(!on&&st.timer){clearInterval(st.timer);st.timer=0}}

/* ---- one sound ---- */
// o: pan -1..1, gain, rate, when (s from now), v (variant), force (for the Sound page: no limits)
function play(name,o){
  o=o||{}; const K=KIND[name]; if(!K||!running()||st.pref.fx<=0) return false; const c=st.ctx,t=c.currentTime,at=t+(o.when||0);
  if(K.ui) st.uiAt=performance.now();
  const crowd=K.hit?1+Math.max(0,st.heat-7)*.11:1;                                          // the bigger the fight, the fewer of its blows are heard one by one
  if(!o.force&&at-(st.last[name]==null?-99:st.last[name])<K.gap*crowd) return false;
  const c0=choiceOf(name), n=variants(name); let v=o.v; if(v==null){v=((st.turn[name]==null?(Math.random()*n)|0:st.turn[name])+1+(n>2?(Math.random()*(n-1))|0:0))%n}      // never the same one twice running
  const b=st.buf.get(name+'_'+v+c0); if(!b){want([name],true);return false}
  st.voices=st.voices.filter(x=>x.end>t); const same=st.voices.filter(x=>x.name===name);
  if(!o.force){ if(same.length>=K.max){if(!K.up&&!K.ui)return false;stop(same[0])}
    if(st.voices.length>=VOICES){const weak=st.voices.find(x=>!x.up); if(!(K.up||K.ui)||!weak) return false; stop(weak)} }
  const s=c.createBufferSource(),g=c.createGain(); s.buffer=b; s.playbackRate.value=(o.rate||1)*(K.ui||K.up?1:.96+Math.random()*.08);
  g.gain.value=K.v*(o.gain==null?1:o.gain)/(K.hit?Math.sqrt(crowd):1)*(K.up?1:.88+Math.random()*.24); s.connect(g); const pan=o.pan||0; let p=null;
  const bus=K.up===2?st.bus.alert:st.bus.fx; if(Math.abs(pan)>.04&&c.createStereoPanner){p=c.createStereoPanner();p.pan.value=Math.max(-1,Math.min(1,pan));g.connect(p);p.connect(bus)}else g.connect(bus);
  s.start(at); st.last[name]=at; st.turn[name]=v; st.count[name]=(st.count[name]||0)+1;
  const x={name,s,g,end:at+b.duration/s.playbackRate.value,up:!!K.up}; st.voices.push(x); s.onended=()=>{g.disconnect();if(p)p.disconnect()}; return true;
}
function stop(x){const t=now();try{x.g.gain.setTargetAtTime(0,t,.012);x.s.stop(t+.06)}catch(_){}x.end=t}
// a loop that fades in and out: the crowd in a fight, the last half minute, extra time, the beds
function loop(name,gain,busName,fade){
  let l=st.beds[name]; if(gain<=.001){if(l){l.g.gain.setTargetAtTime(0,now(),fade||.5);l.s.stop(now()+(fade||.5)*5);l.s.onended=()=>l.g.disconnect();delete st.beds[name]}return}
  if(!running()) return; const b=st.buf.get(name+'_0'+choiceOf(name)); if(!b){want([name],true);return}
  if(!l){const s=st.ctx.createBufferSource(),g=st.ctx.createGain();s.buffer=b;s.loop=true;g.gain.value=0;s.connect(g);g.connect(st.bus[busName||'fx']);s.start(now(),(busName==='place'?Math.random():0)*b.duration);l=st.beds[name]={s,g,v:-1}}
  if(Math.abs(l.v-gain)>.004){l.v=gain;l.g.gain.setTargetAtTime(gain,now(),fade||.5)}
}
// everything goes dull for a moment (Frost), or falls quiet (a hero, a Keep)
function muffle(s){if(!running())return;const f=st.bus.muffle.frequency,t=now();f.cancelScheduledValues(t);f.setValueAtTime(f.value,t);f.exponentialRampToValueAtTime(520,t+.12);f.setValueAtTime(520,t+s);f.exponentialRampToValueAtTime(11000,t+s+.7)}
function hush(level,s){if(!running())return;const t=now();for(const b of ['duck','pduck','mduck']){const g=st.bus[b].gain;g.cancelScheduledValues(t);g.setTargetAtTime(level,t,.03);g.setTargetAtTime(1,t+s,.35)}st.quietTill=t+s}
const fight=n=>{st.heat=Math.min(70,st.heat+n)};

/* ---- the clock: eight times a second while sound is on ---- */
const ease=(x,a,b)=>{x=Math.max(0,Math.min(1,(x-a)/(b-a)));return x*x*(3-2*x)};
function tick(){
  if(!running()) return; const t=now(); st.heat*=.9; if(st.heat<.3)st.heat=0;
  const h=st.heat, b=ease(h,20,42); loop('scuff1',st.pref.fx?KIND.scuff1.v*ease(h,6,18)*(1-b*.6):0,'fx',.4); loop('scuff2',st.pref.fx?KIND.scuff2.v*b:0,'fx',.5);
  // the place
  const P=PLACES[st.place]; for(const n in st.beds)if(n[0]==='b'&&(!P||P.bed!==n||!st.pref.place))loop(n,0,'place',.8);
  if(P&&st.pref.place){loop(P.bed,P.v*st.placeV*(1-ease(h,8,40)*.5),'place',.9);
    P.odd.forEach(([n,every,v],i)=>{if(st.oddAt[i]==null)st.oddAt[i]=t+every*(.3+Math.random()*.9);if(t<st.oddAt[i])return;st.oddAt[i]=t+every*(.5+Math.random()*1.1);if(st.placeV<.6||h>25)return;
      const k=(Math.random()*variants(n))|0,b=st.buf.get(n+'_'+k+'a');if(!b){want([n]);return} note(b,1,v*(.6+Math.random()*.6),0,0,'place',Math.random()*1.7-.85)})}
  if(files(t)){if(st.beds.n_drone)loop('n_drone',0,'music',.5);st.band.plan=null;st.band.at=0}else band(t);
}
function setPlace(name,v){st.placeV=v==null?1:v;if(name===st.place)return;st.place=name;st.oddAt=[];const P=PLACES[name];if(P&&st.ctx&&st.pref.place){want([P.bed],true);want(P.odd.map(o=>o[0]))}}

/* ---- the music ---- */
function note(b,rate,v,when,len,bus,pan){const c=st.ctx,s=c.createBufferSource(),g=c.createGain(),t=c.currentTime+Math.max(0,when);s.buffer=b;s.playbackRate.value=rate;g.gain.value=v;s.connect(g);let p=null;if(pan&&c.createStereoPanner){p=c.createStereoPanner();p.pan.value=pan;g.connect(p);p.connect(st.bus[bus])}else g.connect(st.bus[bus]);
  s.start(t);if(len){g.gain.setValueAtTime(v,t+len);g.gain.setTargetAtTime(0,t+len,.05);s.stop(t+len+.3)}s.onended=()=>{g.disconnect();if(p)p.disconnect()}}
const INST={lute:['n_lute',46,7],flute:['n_flute',67,5]};
function pitch(i,m,v,when,len){const [n,b,st7]=INST[i],k=Math.max(0,Math.min(variants(n)-1,Math.round((m-b)/st7))),B=st.buf.get(n+'_'+k+'a');if(B)note(B,Math.pow(2,(m-b-k*st7)/12),v,when,len,'music',i==='lute'?-.18:.16)}
const beat=(n,v,when)=>{const B=st.buf.get(n+'_'+((Math.random()*2)|0)+'a');if(B)note(B,1,v,when,0,'music',0)};
const NOTES=['n_lute','n_flute','n_drumlo','n_drumhi','n_drone'];
/* The recordings. from, to: where a piece jumps back, in seconds of its file (it plays from the top the first time, then from
   `from` to `to` again and again, 40 ms across the join). Without them it plays once. v: how loud. breathe: after so many passes it
   fades out and rests for a while (seconds, from and to), so that a long match is not one loop for half an hour.
   Made by Spike, 1 January 2027; the joins were chosen by measuring and checked by his ear. */
const TRACK={
  opening:{v:.25},                                               // once, when the game is first touched; then the tavern
  tavern:{v:.25,from:36.245,to:121.092},
  camp:{v:.145,from:14.303,to:97.161,breathe:[2,25,50]},
  march:{v:.17,from:18.282,to:55.384},
  fight:{v:.2,from:0,to:72.3},                                  // nothing in it repeats: it ends, and begins again
  road:{v:.155,from:28.713,to:97.269,breathe:[3,20,35]},
  band:{v:.16,from:16.205,to:84.787,breathe:[2,25,45]},
  gauntlet:{v:.17,from:40.513,to:86.007,end:132.4},             // set against the match's own clock: see cue()
  win:{v:.5}, defeat:{v:.55}                                 // alone on the result card, as loud as the flourishes they replace
};
const HANDOVER=130.9, JOIN=.04, RATE=32000;                     // the tavern comes in on the opening's last chord; RATE: kept at 32 kHz in memory, two thirds of the size, with nothing in these to lose
const MENU=['opening','tavern'], TAKE={calm:'camp',march:'march',fight:'fight',cards:'gauntlet',road:'road',band:'band'};
const AWAY={menu:1.2,calm:2.6,march:1.8,fight:3.2,cards:1.5}, SOONEST=2.5;      // how slowly the piece of a mode is left behind (s); how far ahead a join is laid
const wanted=n=>{const m=st.file.mode;return m==='none'||(m[0]==='='?m.slice(1)===n:MENU.includes(n)===(m==='menu'))};      // what stays in memory: in the menu the menu's pieces, in a match the match's, on the Sound page the one being heard
const gone=n=>{const x=st.file.state[n];return typeof x==='number'&&performance.now()-x<6e4};      // could not be had: asked for again after a minute
const pieceOf=m=>m==='none'||!st.pref.music?null:m[0]==='='?m.slice(1):m==='menu'?(st.file.opened||gone('opening')?'tavern':'opening'):TAKE[m]||null;
function bring(n){                                              // fetch one and keep it ready, unless it is here, on its way or known to be missing
  const F=st.file; if(!TRACK[n]||F.buf.has(n)||F.state[n]==='coming'||gone(n)||!st.ctx||!st.pref.music) return; F.state[n]='coming';
  const decode=a=>new Promise((ok,no)=>{let c=st.ctx;try{c=new (window.OfflineAudioContext||window.webkitOfflineAudioContext)(2,1,RATE)}catch(_){}const p=c.decodeAudioData(a,ok,no);if(p&&p.catch)p.catch(no)});
  fetch('music/'+n+'.m4a').then(x=>{if(!x.ok)throw 0;return x.arrayBuffer()}).then(decode).then(b=>{delete F.state[n];if(wanted(n)){F.state[n]='here';F.buf.set(n,b)}}).catch(()=>{F.state[n]=performance.now()});
}
// the card battle against its clock: the last chord falls two seconds before time, so longer matches hear the middle again and shorter ones come in later
function cue(c){const T=TRACK.gauntlet,J=T.to-T.from,L=c.len-2.1;let n=Math.max(0,Math.ceil((L-T.end)/J-.05)),p=Math.max(0,T.end+n*J-L)+Math.max(0,c.at);while(n&&p>=T.to-.1){p-=J;n--}return {pos:p,left:n}}
function lay(p,pos,at,x){const c=st.ctx,s=c.createBufferSource(),g=c.createGain();s.buffer=p.b;s.connect(g);g.connect(p.g);if(x){g.gain.setValueAtTime(0,at);g.gain.linearRampToValueAtTime(1,at+x)}s.start(at,pos);s.onended=()=>g.disconnect();p.seg={s,g,at,pos};p.all.push(s);if(p.all.length>3)p.all.shift()}
const posOf=(p,t)=>p.seg.pos+Math.max(0,t-p.seg.at);
function enter(n,pos,fade,o){
  const F=st.file,b=F.buf.get(n),c=st.ctx,g=c.createGain(),at=now()+(o&&o.when||.03),p=F.cur={n,b,g,all:[],pass:0,left:o&&o.left!=null?o.left:Infinity,hold:!!(o&&o.hold),alone:F.mode[0]==='=',over:0};
  g.connect(st.bus.music); g.gain.setValueAtTime(0,at); g.gain.linearRampToValueAtTime(TRACK[n].v,at+fade); lay(p,Math.min(pos,b.duration-.1),at,0);
}
function leave(fade){                                           // fades out and remembers where it was
  const F=st.file,p=F.cur,t=now(); if(!p) return; F.cur=null; if(!p.hold&&!p.alone) F.pos[p.n]=p.over&&t>p.over-7?0:posOf(p,t);
  const g=p.g.gain; if(g.cancelAndHoldAtTime)g.cancelAndHoldAtTime(t);else{const v=g.value;g.cancelScheduledValues(t);g.setValueAtTime(v,t)} g.linearRampToValueAtTime(0,t+fade);
  for(const s of p.all) try{s.stop(t+fade+.05)}catch(_){} setTimeout(()=>p.g.disconnect(),(fade+1)*1000);
}
// one beat of the clock. True when the recordings have the music in hand, playing or resting; false leaves it to the band
function files(t){
  const F=st.file, n=pieceOf(F.mode); let p=F.cur;
  if(p){const T=TRACK[p.n], loops=T.from!=null&&p.left>0, end=p.seg.at+((loops?Math.min(T.to,p.b.duration):p.b.duration)-p.seg.pos);
    if(!p.over){
      if(!loops) p.over=end;
      else if(T.breathe&&p.pass+1>=T.breathe[0]&&F.mode[0]!=='='){if(end-t<7){const g=p.g.gain;g.setValueAtTime(T.v,Math.max(t,end-6));g.linearRampToValueAtTime(0,end);p.over=end;p.rest=T.breathe[1]+Math.random()*(T.breathe[2]-T.breathe[1])}}
      else if(end-t<SOONEST){const x=Math.min(JOIN,T.from),q=p.seg.g.gain,e=Math.max(t+.02,end); q.setValueAtTime(1,Math.max(t,e-JOIN));q.linearRampToValueAtTime(0,e);p.seg.s.stop(e+.02);p.pass++;p.left--;lay(p,T.from-x,e-x,x)}
    }
    if(p.over&&t>=p.over){const was=p;leave(.05);F.rest=was.n==='gauntlet'?Infinity:was.rest?t+was.rest:0;if(was.n==='opening'&&F.mode==='menu')F.opened=true}
    else if(p.n==='opening'&&F.mode==='menu'){const q=posOf(p,t);if(q>90)bring('tavern');if(q>=HANDOVER&&F.buf.has('tavern')){F.opened=true;F.cur=null;enter('tavern',0,.05);F.buf.delete('opening');delete F.state.opening;return true}}
    p=F.cur;
    if(p&&p.n!==n&&!(p.hold&&!n)) {leave(F.mode==='none'?.45:AWAY[F.was]||.5);p=null}
  }
  if(!n) return !!p; if(p) return true;
  if(!F.buf.has(n)){bring(n);return !gone(n)&&t<F.grace}
  if(t<F.rest) return true;
  if(n==='gauntlet'){const q=cue(F.clock||{at:0,len:180}); if(q.pos>TRACK.gauntlet.end-3){F.rest=Infinity;return true} enter(n,q.pos,q.pos<1?.02:1,{left:q.left});return true}
  const at=F.mode[0]==='='?0:F.pos[n]||0; enter(n,at,at>1?({fight:.5,march:1.2}[n]||1.8):.03); return true;
}
// the closing bars on the result card, d seconds from now. False when there is no recording to play: then the old flourish does it
function ending(won,d){const F=st.file,n=won?'win':'defeat';if(!running()||!st.pref.music||!F.buf.has(n))return false;leave(.6);F.was=F.mode;F.mode='none';enter(n,0,.05,{when:d||.03,hold:true});return true}
// a new match: every piece starts from its top again
function fresh(){const F=st.file;F.pos={tavern:F.pos.tavern||0};F.rest=now()+1.5}
function soon(list){for(const n of list)bring(n)}
/* What to play. mode: 'menu' (the opening, then the tavern), 'calm' (camp), 'march', 'fight', 'cards', 'road' (tower defence), 'band'
   (the Warband), 'none', or '=name' for one recording by itself. o.tune: what the band plays instead while there is no recording;
   o.clock: {at, len} of a card battle. */
function music(mode,o){
  const F=st.file; if(o&&o.clock) F.clock=o.clock;
  if(F.mode!==mode){F.was=F.mode;F.mode=mode;F.grace=now()+({menu:3,fight:.8}[mode]||0);if(F.rest===Infinity||mode!=='calm')F.rest=0;      // a camp at rest stays at rest
    if(TAKE[mode]) F.opened=true;                                 // the opening is for opening the game: after a match it is the tavern
    for(const n of [...F.buf.keys()])if(!wanted(n)){F.buf.delete(n);delete F.state[n]}}
  tune(o&&o.tune||(mode[0]==='='?'none':mode));
}
// the band, when there is no recording: 'menu' the whole tune; 'calm' a few bars now and then; 'cards' the same, livelier; 'fight' drums and a low string; 'none'
function tune(mode){if(mode==='march'||mode==='road'||mode==='band')mode='calm';const b=st.band;if(b.mode===mode)return;const was=b.mode;b.mode=mode;b.run++;b.i=0;b.plan=null;b.at=0;b.rest=now()+({menu:1.2,calm:was==='fight'?5:12,cards:6,fight:.2}[mode]||0);loop('n_drone',0,'music',.6);if(mode!=='none'&&st.ctx&&st.pref.music)want(NOTES)}
function plan(mode){                                            // a list of bars, each one [seconds a beat, function(bar start)]
  const bars=[],r=Math.random, walk=(c,e,v,pat)=>t=>{pat.forEach((k,i)=>{if(k!=null)pitch('lute',CH[c][k],v*(i%3?.7:1)*(.9+r()*.2),t+i*e+r()*.012,0)})}, P6=[0,1,2,3,2,1], sing=(name,e,v,up)=>{let u=0;return TUNE[name].map(([m,l])=>{const o=[u,m,l];u+=l;return o}).map(([a,m,l])=>[a,t=>pitch('flute',m+up,v,t,l*e*.93)])};
  const part=(name,e,lv,fv,up,pat)=>{const S=fv?sing(name,e,fv,up):[];[...HARM[name]].forEach((c,i)=>bars.push([e*6,t=>{walk(c,e,lv,pat||P6)(t);for(const [a,f] of S)if(a>=i*6&&a<i*6+6)f(t+(a-i*6)*e)}]))};
  if(mode==='menu'){const e=.235;part('A',e,.16,0,0,[0,null,2,1,null,2]);for(const n of 'ABCD')part(n,e,.15,.17,12);part('A',e,.17,0,0);for(const n of 'CDAB')part(n,e,.15,.16,12);bars.push([e*12,t=>{[50,57,62,69].forEach((m,i)=>pitch('lute',m,.17,t+i*.05,0))}]);bars.push([14,()=>{}])}
  else if(mode==='calm'||mode==='cards'){const q=mode==='cards',e=q?.21:.33,n='ABCD'[(r()*4)|0],m='ABCD'[(r()*4)|0],pat=q?P6:[[0,null,2,null,1,null],[0,null,1,2,null,null],[0,null,null,2,null,1]][(r()*3)|0];
    part(n,e,.13,r()<.5?.1:0,q?12:12,pat);part(m,e,.13,r()<.35?.09:0,12,pat);bars.push([e*8,t=>{[50,57,62].forEach((x,i)=>pitch('lute',x,.13,t+i*.07,0))}]);bars.push([(q?7:16)+r()*(q?8:20),()=>{}])}
  else if(mode==='fight'){const e=.19;for(let i=0;i<8;i++)bars.push([e*6,t=>{const g=.6+.4*ease(st.heat,6,30);beat('n_drumlo',.26*g,t);beat('n_drumhi',.2*g,t+2*e);beat('n_drumlo',.2*g,t+3*e);if(i%2||r()<.4)beat('n_drumhi',.18*g,t+5*e);if(i%4===3)beat('n_drumhi',.1*g,t+4*e);[50,null,62,65,null,i%4===3?60:62].forEach((m,k)=>{if(m!=null)pitch('lute',m,.15*g*(k%3?.75:1),t+k*e,0)})}])}
  return bars;
}
function band(t){
  const b=st.band; if(b.mode==='none'||!st.pref.music){if(st.beds.n_drone)loop('n_drone',0,'music',.5);return}
  if(t<b.rest||t<st.quietTill) return; if(!st.buf.has('n_drumhi_1a')){want(NOTES);return}
  if(b.mode==='fight') loop('n_drone',.05,'music',1.2);
  if(!b.plan||b.i>=b.plan.length){b.plan=plan(b.mode);b.i=0;if(b.at<t)b.at=t+.1}
  while(b.at<t+.35&&b.i<b.plan.length){const [len,f]=b.plan[b.i++];f(b.at-t);b.at+=len}
}

/* ---- the player's choices ---- */
function set(k,v){st.pref[k]=Math.max(0,Math.min(100,Math.round(v)));keep();if(st.ctx){levels();if(k==='music'&&v>0&&st.band.mode!=='none')want(NOTES);if(k==='place'&&v>0){const n=st.place;st.place=null;setPlace(n,st.placeV)}}}
function choose(g,c){st.pref.pick[g]=c;keep();if(st.ctx)want(Object.keys(synth().CHOICE).filter(n=>synth().CHOICE[n]===g),true)}
const inUse=()=>{const t=now();return {voices:st.voices.filter(x=>x.end>t).length,beds:Object.keys(st.beds).length,made:st.made,waiting:st.want.length+(st.busy?1:0),bytes:[...st.buf.values()].reduce((a,b)=>a+b.length*4,0),music:[...st.file.buf.values()].reduce((a,b)=>a+b.length*4*b.numberOfChannels,0)}};
return {KIND,PLACES,TRACK,st,fresh,soon,ending,cue,playing:()=>st.file.cur&&st.file.cur.n,unlock,mute,hide,play,loop,muffle,hush,fight,place:setPlace,music,set,choose,want,inUse,groups:()=>[...new Set(Object.values(synth().CHOICE))],variants};
})();
if(typeof module!=='undefined') module.exports={DDWC_SYNTH};
