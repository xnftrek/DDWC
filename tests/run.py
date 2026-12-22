#!/usr/bin/env python3
"""DDWC regression suite. Loads the game from disk in headless Chromium and checks it plays as it should.

  python3 tests/run.py                 everything (about ten minutes on a laptop)
  python3 tests/run.py --quick         a smaller set (under two minutes)
  python3 tests/run.py --only golden,layout
  python3 tests/run.py --update-golden rewrite tests/golden.json (see tests/README.md for when that is right)

Exit status is 1 if any check fails."""
import argparse, json, os, sys, time, multiprocessing as mp
from pathlib import Path

HERE = Path(__file__).resolve().parent
GOLDEN = HERE / 'golden.json'
SIZES = {'1180x820': (1180, 820), '820x1180': (820, 1180), '744x1133': (744, 1133), '393x852': (393, 852)}      # the last is a phone
PANEL_MAX = 0.35                                         # on a phone, the command panel's largest share of the screen
MAPS = ['wildwood', 'divide', 'crags', 'deepwood']

def find_page(arg):
    for p in ([Path(arg)] if arg else [HERE.parent / 'index.html', HERE.parent / 'prototype' / 'index.html']):
        if p.exists(): return p.resolve()
    sys.exit('index.html not found: pass --page path/to/index.html')

# ---------- the lists of things to check ----------
def golden_specs(quick):
    out = []; i = 0
    for mp_ in MAPS:
        for sz in ['small', 'medium', 'large']:
            for lv in ['easy', 'normal', 'hard']:
                seed = 1000 + i; i += 1                        # the same seed for a name in the quick and the full run
                if quick and not (sz == 'medium' and lv == 'normal'): continue
                out.append((f'skirmish {mp_} {sz} {lv}', {'mode': 'skirmish', 'map': mp_, 'size': sz, 'level': lv, 'seed': seed}, 900))
    for n in ([1] if quick else [1, 5, 10]): out.append((f'campaign {n}', {'mode': 'campaign', 'n': n}, 1500))
    for w in ([10] if quick else [10, 15, 20]): out.append((f'tower defence {w} waves', {'mode': 'td', 'waves': w, 'seed': 300 + w}, 4000))
    for lv in (['normal'] if quick else ['easy', 'normal', 'hard']): out.append((f'gauntlet {lv}', {'mode': 'gauntlet', 'level': lv, 'seed': 77}, 400))
    for i in ([1, 6] if quick else [1, 2, 3, 4, 5, 6]): out.append((f'warband {i} · full band', {'mode': 'warband', 'id': i, 'heroes': 4}, 900))
    if not quick: out.append(('warband 6 · one hero', {'mode': 'warband', 'id': 6, 'heroes': 1}, 900))
    return out

def ladder_ids(page_eval):
    return page_eval("[...LADDER.map(L=>L.id),...SECRETS.map(S=>S.id)]")

RESUME_SPECS = [('skirmish wildwood small normal', {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 4242}, 900),
                ('campaign 1', {'mode': 'campaign', 'n': 1}, 1500),
                ('tower defence 10 waves', {'mode': 'td', 'waves': 10, 'seed': 777}, 4000),
                ('gauntlet normal', {'mode': 'gauntlet', 'level': 'normal', 'seed': 31}, 400),
                ('ladder 8 (fog)', {'mode': 'ladder', 'id': 8, 'seed': 81}, 400),
                ('ladder 16 (spells on both sides)', {'mode': 'ladder', 'id': 16, 'seed': 161, 'deck': 'spells'}, 400),
                ('warband 5 · full band', {'mode': 'warband', 'id': 5, 'heroes': 4}, 900)]

# ---------- a page ----------
class Page:
    def __init__(self, browser, url, size=(1180, 820)):
        self.ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]}, device_scale_factor=1, has_touch=True, is_mobile=True)
        self.p = self.ctx.new_page(); self.url = url; self.errors = []; self.outside = []
        self.p.on('pageerror', lambda e: self.errors.append(str(e).split('\n')[0]))
        self.p.on('request', lambda r: self.outside.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        self.p.on('requestfailed', lambda r: self.errors.append('failed to load ' + r.url.rsplit('/', 1)[-1]) if r.url.startswith('file:') else None)
    def load(self, storage=None, keep=False):
        if not keep:
            self.p.goto(self.url); self.p.wait_for_timeout(200)
            self.p.evaluate("(s)=>{localStorage.clear();for(const k in s)localStorage.setItem(k,s[k])}", storage if storage is not None else {'ddwc.hints': 'off'})
        self.p.reload(); self.p.wait_for_timeout(600)
        self.p.add_script_tag(path=str(HERE / 'harness.js'))
    def ev(self, js, arg=None): return self.p.evaluate(js, arg) if arg is not None else self.p.evaluate(js)
    def close(self): self.ctx.close()

def launch(pw):
    exe = os.environ.get('DDWC_CHROME')
    return pw.chromium.launch(executable_path=exe, args=['--no-sandbox']) if exe else pw.chromium.launch()

# ---------- the checks: each returns a list of (group, name, ok, detail) ----------
def t_golden(b, url, name, spec, cap, golden):
    pg = Page(b, url); pg.load(); pg.ev("(s)=>RG.start(s)", spec); r = pg.ev(f"RG.drive({cap})")
    g = golden.get(name); ok = g is not None and g['fp'] == r['fp']
    det = 'no golden entry (run --update-golden)' if g is None else ('' if ok else f"now {r['end']} at {r['t']}s, units {r['units']}; golden {g['end']} at {g['t']}s, units {g['units']}")
    rows = [('golden', name, ok, det)] + extra_rows(pg, name); pg.close(); return rows, (name, r)

def t_same(b, url, name, spec, cap):
    pg = Page(b, url); pg.load()
    a = (pg.ev("(s)=>RG.start(s)", spec), pg.ev(f"RG.drive({cap})"))[1]
    c = (pg.ev("(s)=>RG.start(s)", spec), pg.ev(f"RG.drive({cap})"))[1]
    rows = [('same seed twice', name, a == c, '' if a == c else f'{a} vs {c}')] + extra_rows(pg, name); pg.close(); return rows, None

def card_text(pg): return pg.ev("document.querySelector('.result')?document.querySelector('.result').innerText.replace(/\\s+/g,' '):null")

def t_resume(b, url, name, spec, cap, points):
    pg = Page(b, url); pg.load(); pg.ev("(s)=>RG.start(s)", spec); U = pg.ev(f"RG.drive({cap})"); Uc = card_text(pg)
    rows = []
    for f in points:
        P = max(1, round(U['t'] * f))
        pg.load(); pg.ev("(s)=>RG.start(s)", spec); pg.ev(f"RG.drive({P})")
        pg.ev("localStorage.setItem('regress.S',JSON.stringify({S:RG.S,spec:RG.spec}));ui.started=true;saveNow()")
        pg.load(keep=True)
        pg.ev("(()=>{const o=JSON.parse(localStorage.getItem('regress.S'));Object.assign(RG.S,o.S);RG.spec=o.spec})()")
        has = pg.ev("!!document.getElementById('rGo')")
        if not has: rows.append(('save and resume', f'{name} at {P}s', False, 'no Resume on the menu')); continue
        pg.p.click('#rGo'); pg.p.wait_for_timeout(150); pg.ev("document.getElementById('go').click();ui.paused=true")
        B = pg.ev(f"RG.drive({cap})"); Bc = card_text(pg)
        ok = B == U and Bc == Uc
        rows.append(('save and resume', f'{name} at {P}s', ok, '' if ok else f'unbroken {U["end"]} {U["t"]}s {U["fp"]}; resumed {B["end"]} {B["t"]}s {B["fp"]}' + ('' if Bc == Uc else '; result card differs')))
    rows += extra_rows(pg, name); pg.close(); return rows, None

LEVEL_JS = r"""(w)=>{const out=[];const G=()=>DDWC.G;const chk=(n,c,d)=>out.push([n,!!c,c?'':d||'']);
 for(const n of w.camp){const L=CAMPAIGN[n-1];RG.start({mode:'campaign',n});RG.drive(30);
   chk('campaign '+n+' · '+L.name, G().cap===L.limit&&G().maxTier===L.tier&&supplyMax(0)<=L.limit&&supplyUsed(0)<=L.limit&&G().ai.L===AI_LEVEL[L.enemy]&&(n===1?G().lead==='locked':G().lead!=='locked')&&!G().over,
     'cap '+G().cap+' tier '+G().maxTier+' supply '+supplyUsed(0)+'/'+supplyMax(0))}
 for(const i of w.bonus){const B=BONUS[i];RG.start({mode:'bonus',i,seed:5});RG.drive(30);
   chk('bonus · '+B.name, B.game==='cards'?(G().cards&&G().cards.side[1].level===B.level&&!G().cards.rules):(G().td&&G().td.level===B.level),'')}
 for(const id of w.ladder){const def=ladderDef(id);RG.start({mode:'ladder',id,seed:9});const C=G().cards,R=C.rules||{},bad=[];
   const red=[...C.side[1].hand,...C.side[1].queue], blds=o=>G().ents.filter(e=>e.kind==='bld'&&e.owner===o&&e.pg!=='post');
   const theme=def.mirror?null:def.quiet?ladderDef(ladderLoad().stuck)||LADDER[0]:def;
   if(C.side[1].level!==def.opp) bad.push('opponent '+C.side[1].level);
   if(theme&&theme.deck&&red.filter(c=>c.k==='hero').length!==(theme.deck.heroes|0)) bad.push('red heroes '+red.filter(c=>c.k==='hero').length);
   if(theme&&theme.deck&&typeof PG_SPELLS!=='undefined') for(const k of PG_SPELLS){const want=(theme.deck.plain||[]).filter(x=>x===k).length, has=red.filter(c=>c.k===k).length; if(want!==has) bad.push('red '+k+' '+has+' not '+want)}
   if(R.bareKeeps&&G().ents.some(e=>e.pg==='tower')) bad.push('towers on a bare-Keeps level');
   if(!R.bareKeeps&&blds(0).length!==3) bad.push('blue buildings '+blds(0).length);
   if(R.oneBridge!=null){const [a,b]=PG.bridges[R.oneBridge];for(const y of PG.river)if(G().terrain[idx(a,y)]!==WATER)bad.push('bridge still open')}
   if(R.warden&&!(G().ents.some(e=>e.guard&&e.owner===1)&&blds(1).find(e=>e.pg==='keep').awake)) bad.push('no warden');
   if(R.halfHp&&blds(0).some(e=>e.hp*2>e.maxHp+1)) bad.push('not at half health');
   if(R.firstBlood&&!C.fb) bad.push('no first-blood check');
   const t0=C.side[1].rally;RG.drive(30);
   if(R.fog&&!G().fog.vis.some((v,i)=>!v)) bad.push('fog shows everything');
   if(!G().over&&C.side[1].played<1) bad.push('opponent played nothing in 30s');
   if(R.len&&G().time>R.len+(R.extra||0)+1) bad.push('clock');
   chk('ladder '+(typeof id==='number'?id+' · ':'')+def.name, !bad.length, bad.join('; '))}
 if(typeof pgDeckWhy==='function'){                        // the deck rule: at most 2 of each card, at least 4 troop cards
   const d=n=>({heroes:[],plain:Object.assign({goblins:0,warrior:0,marksman:0,mage:0,post:0,fire:0,mend:0,frost:0},n)});
   chk('deck rule · 3 troops, 5 others refused',!!pgDeckWhy(d({warrior:2,goblins:1,post:1,fire:2,mend:2})),'');
   chk('deck rule · 4 troops, 4 spells accepted',!pgDeckWhy(d({warrior:2,goblins:2,fire:2,frost:2})),pgDeckWhy(d({warrior:2,goblins:2,fire:2,frost:2}))||'');
   chk('deck rule · a hero counts as a troop',!pgDeckWhy({heroes:[1816],plain:{goblins:0,warrior:2,marksman:1,mage:0,post:0,fire:2,mend:1,frost:1}}),'');
   ui.pgDeck=d({warrior:2,goblins:1,post:1,fire:2,mend:2});deckPage({id:1});const st=document.getElementById('dStart');
   chk('deck rule · Start is off for a deck without 4 troops',st&&st.disabled,'');
   ui.pgDeck={heroes:[],plain:{warrior:5,goblins:2,fire:3}};pgDeckState();chk('deck rule · at most 2 of a card',ui.pgDeck.plain.warrior===2&&ui.pgDeck.plain.fire===2,JSON.stringify(ui.pgDeck.plain));
   ui.pgDeck=null;mainMenu()}
 if(typeof WB_MISSIONS!=='undefined') for(const M of WB_MISSIONS) for(const n of [1,4]){RG.start({mode:'warband',id:M.id,heroes:n});const W=G().wb,bad=[];
   const own=G().ents.filter(e=>e.owner===0&&e.kind==='unit'), hs=own.filter(e=>UNIT[e.type].hero), lim=Math.min(n,M.heroes);
   if(hs.length!==lim||W.band.length!==lim) bad.push('heroes '+hs.length+' not '+lim);
   const pts=own.filter(e=>!UNIT[e.type].hero).reduce((s,e)=>s+WB_ESCORT[e.type],0); if(pts>wbBudget(M,lim)) bad.push('escorts '+pts+' over '+wbBudget(M,lim));
   if(W.camps.length!==M.camps+1) bad.push('camps '+(W.camps.length-1)); if(W.camps.filter(c=>c.tower).length!==M.towers) bad.push('towers '+W.camps.filter(c=>c.tower).length);
   if(W.sites.length!==M.sites.length) bad.push('sites '+W.sites.length); if(G().ents.some(e=>e.type==='keep'&&e.owner===0)) bad.push('blue has a keep');
   if(!G().ents.some(e=>e.type==='keep'&&e.owner===1)) bad.push('no red keep');
   if(G().players.some(p=>p.ore||p.timber)) bad.push('resources');
   RG.drive(10); if(!fogOn()||G().fog.vis.every(v=>v)) bad.push('no fog'); if(G().over) bad.push('over at 10 s');
   chk('warband '+M.id+' · '+M.name+' · '+n+(n>1?' heroes':' hero'), !bad.length, bad.join('; '))}
 return out}"""

def t_levels(b, url, quick):
    pg = Page(b, url); pg.load()
    w = pg.ev("({camp:CAMPAIGN.map((L,i)=>i+1),bonus:BONUS.map((B,i)=>i),ladder:[...LADDER.map(L=>L.id),...SECRETS.map(S=>S.id)]})")
    rows = [('every level starts', n, ok, d) for n, ok, d in pg.ev(LEVEL_JS, w)]
    rows += extra_rows(pg, 'every level starts'); pg.close(); return rows, None

KEYS = ['ddwc.save', 'ddwc.campaign', 'ddwc.ladder', 'ddwc.hints', 'ddwc.mode', 'ddwc.map', 'ddwc.size', 'ddwc.mute', 'ddwc.pgdeck', 'ddwc.warband']
BAD = ['{not json', '"a string"', '12345', '[]', '{"won":"x","found":[1,2],"v":99}', 'null', '']
WALK = r"""(()=>{const steps=[];const click=id=>{const e=document.getElementById(id);if(!e)throw new Error('missing #'+id);e.click()};
  if(!document.getElementById('mFree')) return 'menu did not draw';
  click('mFree');const modes=['skirmish','td','cards'];if(document.querySelector('.modeb[data-mode="warband"]'))modes.unshift('warband');
  for(const m of modes){const b=document.querySelector('.modeb[data-mode="'+m+'"]');if(!b)return 'no '+m+' button';b.click();
    if(m==='warband'){const w=document.querySelector('[data-wb="1"]');if(!w)return 'mission list did not draw';w.click();if(!document.getElementById('wbStart'))return 'band page did not draw';click('pBack')}}
  const l=document.querySelector('[data-lad="1"]');if(l)l.click();if(!document.getElementById('dStart'))return 'deck page did not draw';
  click('pBack');click('pBack');click('cOpen');if(!document.querySelector('.lvl'))return 'level select did not draw';click('cBack');
  click('mHelp');click('pBack');if(document.getElementById('mHeroes')){click('mHeroes');click('pBack')}
  return 'ok'})()"""

def t_storage(b, url, quick):
    rows = []; pg = Page(b, url)
    cases = [('every key = ' + repr(v), {k: v for k in KEYS}) for v in (BAD[:3] if quick else BAD)]
    if not quick: cases += [(k + ' = ' + repr(BAD[0]), {k: BAD[0]}) for k in KEYS]
    for name, st in cases:
        pg.errors.clear(); pg.load(st)
        try: r = pg.ev(WALK)
        except Exception as e: r = str(e).split('\n')[0]
        rows.append(('broken storage', name, r == 'ok' and not pg.errors, r if r != 'ok' else '; '.join(pg.errors)))
    rows += extra_rows(pg, 'broken storage', errors=False); pg.close(); return rows, None

PAGES_JS = {
 'menu': "mainMenu()",
 'free play · skirmish': "(ui.mode='skirmish',freePlay())",
 'free play · tower defence': "(ui.mode='td',freePlay())",
 'free play · ladder': "(ui.mode='cards',ui.pgLaunch=null,freePlay())",
 'deck page': "deckPage({id:1})",
 'heroes and shop': "heroesPage()",
 'help': "helpPage()",
 'level select': "levelSelect()",
 'result card · skirmish win': "(RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5}),RG.drive(60),kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===1)),DDWC.fast(0.1))",
 'result card · ladder win': "(RG.start({mode:'ladder',id:2,seed:5}),RG.drive(20),pgEnd(0,'keep'))",
 'match · skirmish, Keep selected': "(RG.start({mode:'skirmish',map:'crags',size:'medium',level:'normal',seed:5}),RG.drive(60),select([DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===0).id]))",
 'match · skirmish, goblin selected': "(RG.start({mode:'skirmish',map:'crags',size:'medium',level:'normal',seed:5}),RG.drive(60),select([DDWC.G.ents.find(e=>e.type==='worker'&&e.owner===0).id]))",
 'match · tower defence': "(RG.start({mode:'td',waves:10,seed:5}),RG.drive(60))",
 'match · gauntlet': "(RG.start({mode:'gauntlet',level:'normal',seed:5}),RG.drive(20))",
 'match · skirmish, Forge selected': "(RG.start({mode:'skirmish',map:'wildwood',size:'medium',level:'normal',seed:7}),RG.drive(420),select([DDWC.G.ents.find(e=>e.type==='forge'&&e.owner===0).id]))",
 'match · tower defence, goblin selected': "(RG.start({mode:'td',waves:10,seed:5}),RG.drive(60),select([DDWC.G.ents.find(e=>e.type==='worker'&&e.owner===0).id]))",
 'match · gauntlet, extra time': "(()=>{for(let s=1;s<60;s++){RG.start({mode:'ladder',id:6,seed:s});RG.drive(200);if(DDWC.G.cards.extra&&!DDWC.G.over)break}})()",
 'match · campaign 1, a hint up': "(ui.hintsOff=false,RG.start({mode:'campaign',n:1}),hintTick(),ui.hintsOff=true)",
 'level card': "levelCard(5)",
 'result card · campaign defeat': "(RG.start({mode:'campaign',n:8}),RG.drive(30),kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===0)),DDWC.fast(0.1))",
 'free play · warband': "(ui.mode='warband',ui.pgLaunch=null,freePlay())",
 'band page': "(ui.heroSlots=4,ui.heroPool=[1816,...RG.WBB.band(5,4).heroes.slice(1)].map(s=>({slot:s,play:false})),ui.wbPick=null,wbBandPage(5))",
 'match · warband, four heroes': "(RG.start({mode:'warband',id:5,heroes:4}),RG.drive(45))",
 'result card · warband win': "(RG.start({mode:'warband',id:1,heroes:2}),RG.drive(900))",
}
def t_layout(b, url, size_name, quick, shots):
    rows = []; pg = Page(b, url, SIZES[size_name]); pg.load({'ddwc.hints': 'off', 'ddwc.ladder': json.dumps({'won': [1, 2], 'found': ['mirror'], 'streak': None, 'stuck': None})})
    for name, js in PAGES_JS.items():
        if quick and name not in ('menu', 'free play · ladder', 'result card · ladder win', 'match · skirmish, Keep selected', 'match · gauntlet', 'band page', 'match · warband, four heroes', 'match · skirmish, goblin selected'): continue
        pg.ev(f"(()=>{{ui.started=false;{js};}})()"); pg.p.wait_for_timeout(250)
        r = pg.ev(pg.ev("RG.LAYOUT"))
        bad = []
        if r['small']: bad.append('under 44 px: ' + ', '.join(r['small'][:6]))
        if r['off']: bad.append('off screen: ' + ', '.join(r['off'][:6]))
        if r['over']: bad.append('; '.join(r['over']))
        if size_name == '393x852' and name.startswith('match') and r['panel'] > PANEL_MAX: bad.append(f"command panel covers {r['panel']:.0%} of the screen")
        if r['sideways']: bad.append('scrolls sideways')
        if name == 'menu' and r['cardScrolls']: bad.append('menu needs scrolling')
        if name.startswith('result') and r['cardScrolls']: bad.append('result card needs scrolling')
        if shots: pg.p.screenshot(path=str(Path(shots) / f"{size_name}-{name.replace(' · ', '-').replace(' ', '_').replace(',', '')}.png"))
        rows.append(('layout', f'{size_name} · {name}', not bad, '; '.join(bad)))
    rows += extra_rows(pg, 'layout ' + size_name); pg.close(); return rows, None

MATCHES = {'skirmish': {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 5}, 'campaign': {'mode': 'campaign', 'n': 1},
           'tower defence': {'mode': 'td', 'waves': 10, 'seed': 5}, 'gauntlet': {'mode': 'ladder', 'id': 1, 'seed': 5}, 'warband': {'mode': 'warband', 'id': 5, 'heroes': 4}}
def t_leave(b, url, size_name, quick):
    """In every mode, with real taps: Sound, Pause and Help are whole and big enough, Help opens, and Leave match (twice) reaches the menu."""
    rows = []; pg = Page(b, url, SIZES[size_name]); pg.load(); pg.p.set_default_timeout(4000); w, h = SIZES[size_name]
    for name, spec in MATCHES.items():
        bad = []
        try:
            pg.ev("(s)=>{RG.start(s);RG.drive(5);hideCard()}", spec); pg.p.wait_for_timeout(120)
            for i in ('bMute', 'bPause', 'bHelp'):
                r = pg.p.locator('#' + i).bounding_box()
                if not r or r['x'] < 0 or r['y'] < 0 or r['x'] + r['width'] > w or r['y'] + r['height'] > h: bad.append(i + ' off screen')
                elif r['width'] < 44 or r['height'] < 44: bad.append(f"{i} {r['width']:.0f}x{r['height']:.0f}")
            pg.p.tap('#bPause'); bad += [] if pg.ev("ui.paused") else ['Pause did not pause']; pg.p.tap('#bPause')
            pg.p.tap('#bHelp')
            if 'Leave match' not in pg.ev("document.getElementById('ovCard').innerText"): bad.append('no Leave match in Help')
            pg.p.tap('#go2'); pg.p.tap('#go2')
            if not pg.ev("!!document.getElementById('mFree')&&!ui.started"): bad.append('Leave match did not reach the menu')
        except Exception as e: bad.append(str(e).split('\n')[0][:120])
        rows.append(('help and leave', f'{size_name} · {name}', not bad, '; '.join(bad)))
    rows += extra_rows(pg, 'help and leave ' + size_name); pg.close(); return rows, None

CLARITY_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,hint=()=>{hintTick();const h=document.getElementById('hint');return h.style.display==='none'?'':h.dataset.id};
 // hints on level 1: timber when nobody is on the trees; the attack with enough troops, long before red comes
 ui.hintsOff=false; RG.start({mode:'campaign',n:1}); let k=G().ents.find(e=>e.type==='keep'&&e.owner===0), seen=[];
 while(G().time<60){if(!k.queue.length)train(0,k,'worker');DDWC.fast(1);const h=hint();if(!seen.includes(h))seen.push(h)}
 chk('hint · timber when nobody is on the trees',seen.includes('timber'),seen.join(','));
 for(const w of G().ents.filter(e=>e.owner===0&&e.type==='worker').slice(0,2)) DDWC.gatherTimberNear(w); chk('hint · timber goes once two goblins are on the trees',hint()!=='timber',hint());
 for(const [t,w] of [['farm',2],['training',3]]){const f=DDWC.findSpot(0,w,w);placeBuilding(t,0,f.tx,f.ty,true)}
 for(let i=0;i<HINT_ARMY;i++) spawnUnit('warrior',0,k.x+80+i*12,k.y+110); chk('hint · attack at '+HINT_ARMY+' troops, before red sets out',hint()==='attack'&&G().time<G().ai.L.first,hint()+' at '+G().time);
 ui.hintsOff=true; hintTick();
 // the first win names what comes next; a defeat gives one line of advice
 RG.start({mode:'campaign',n:1});RG.drive(5);kill(G().ents.find(e=>e.type==='keep'&&e.owner===1));DDWC.fast(0.1);
 chk('level 1 won · what comes next',!!document.querySelector('.rnext'),'no line');
 for(const [m,s] of [['level',{mode:'campaign',n:3}],['td',{mode:'bonus',i:0}]]){RG.start(s);RG.drive(5);kill(G().ents.find(e=>e.type==='keep'&&e.owner===0));DDWC.fast(0.1);
   const t=document.querySelector('.rtip'); chk('defeat advice · '+m,t&&t.textContent===DEFEAT_TIPS[m][0].text({P:G().players[0],s:G().stats}),t&&t.textContent)}
 const base=()=>({P:{ore:0,timber:0,up:{weapons:1,armor:1}},s:{trained:[20,0],towers:[9,0]},seen:{farm:1},away:0,home:9});
 const set={level:[x=>x.s.trained[0]=0,x=>x.seen={},x=>{x.away=8;x.home=2},x=>x.s.trained[0]=6,x=>x.P.ore=900,x=>x.P.up={weapons:0,armor:0},x=>0],td:[x=>x.s.towers[0]=2,x=>x.P.ore=700,x=>x.P.up={weapons:0},x=>0]};
 for(const m in set) set[m].forEach((f,i)=>{const x=base();f(x);const T=DEFEAT_TIPS[m],at=T.findIndex(t=>t.when(x));chk('defeat advice · '+m+' row '+(i+1),at===i&&!/undefined|NaN/.test(T[i].text(x)),'row '+(at+1)+': '+T[Math.max(0,at)].text(x))});
 // building health in the Gauntlet: shown only when level near the end, and the side ahead is the side the result names
 let n=0,wrong=[],early=0,uneven=0,wins=[0,0];
 for(let s=1;s<=40&&n<6;s++) for(const id of [6,7]){RG.start({mode:'ladder',id,seed:s});const {len,end}=pgClock();
   RG.drive(len-PG_HP_SHOW-5);hud();if(document.getElementById('pgHp'))early++;
   RG.drive(len-3);hud();if(!G().over&&pgCount(0)!==pgCount(1)&&document.getElementById('pgHp'))uneven++;
   RG.drive(end-0.04); if(G().over) continue; hud();const L=document.querySelector('#pgHp .lead'), side=L?(L.classList.contains('b')?0:1):-1;
   RG.drive(end+2); if(!G().over||G().over.how!=='health') continue; n++;wins[Math.max(0,G().over.winner)]++;
   const txt=document.querySelector('.rwhere').textContent;
   if(side!==G().over.winner||!(side===0?/yours had more health/:side===1?/red’s had more health/:/their health/).test(txt)) wrong.push(id+'/'+s+' bar '+side+' result '+G().over.winner+' '+txt)}
 chk('health bars · the side ahead is the side the result card names ('+n+' matches, blue '+wins[0]+', red '+wins[1]+')',n>=4&&!wrong.length,n+' matches; '+wrong.join(' | '));
 chk('health bars · not before the last '+PG_HP_SHOW+' s, and not when one side has more buildings',!early&&!uneven,early+' early, '+uneven+' uneven');
 RG.start({mode:'ladder',id:'lightning',seed:3});RG.drive(10);hud();chk('clock · Lightning Round counts down from its own minute',/^0:5[01]$/.test(document.getElementById('rTime').textContent),document.getElementById('rTime').textContent);
 // a tap on a locked command button says why, and does nothing else
 RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'easy',seed:5});RG.drive(2);select([G().ents.find(e=>e.type==='worker'&&e.owner===0).id]);hud();
 for(const n of ['Tower','Tavern']){[...document.querySelectorAll('#cmds button')].find(b=>b.querySelector('b').textContent===n).click();
   const t=document.getElementById('toast').textContent;chk('locked button · '+n+' says why',t===n+': '+bldLock(0,n.toLowerCase())&&!ui.placing,t)}
 // Help says what the tables say
 helpPage();const H=document.getElementById('ovCard').innerText.replace(/\s+/g,' '),has=(w,t)=>chk('help · '+w,H.includes(t),'missing: '+t);
 has('ladder levels',LADDER.length+' levels, each a different opponent');has('secrets',SECRETS.length+' more are hidden');has('first attack on Easy','on Easy ('+AI_LEVEL.easy.army+' troops)');
 has('waves',['easy','normal'].map(l=>TD_LEVEL[l].waves).join(', ')+' or '+TD_LEVEL.hard.waves+' waves');has('missions',WB_MISSIONS.length+' missions');has('health decides','more building health wins');for(const b of BONUS)has('bonus '+b.name,b.name);
 chk('help · nothing undefined',!/undefined|NaN|\[object/.test(H),'');
 deckPage({id:1});chk('deck page · the goal','Have more buildings standing at 3:00. Fell the Keep to win at once.'===document.querySelectorAll('.lline')[1].textContent.replace('Goal: ',''),document.querySelectorAll('.lline')[1].textContent);
 mainMenu();return out}"""
def t_clarity(b, url, quick):
    pg = Page(b, url); pg.load(); rows = [('clarity', n, ok, d) for n, ok, d in pg.ev(CLARITY_JS)]
    rows += extra_rows(pg, 'clarity'); pg.close(); return rows, None

def extra_rows(pg, where, errors=True):
    rows = []
    if errors and pg.errors: rows.append(('page errors', where, False, '; '.join(dict.fromkeys(pg.errors))[:300]))
    if pg.outside: rows.append(('outside requests', where, False, ', '.join(dict.fromkeys(pg.outside))[:300]))
    return rows

# ---------- running ----------
GROUP = {'golden': 'golden', 'same': 'same seed twice', 'resume': 'save and resume', 'levels': 'every level starts', 'storage': 'broken storage', 'layout': 'layout', 'leave': 'help and leave', 'clarity': 'clarity'}
def worker(args):
    from playwright.sync_api import sync_playwright
    url, jobs, golden = args; out = []
    with sync_playwright() as pw:
        b = launch(pw)
        for kind, a in jobs:
            t0 = time.time()
            try:
                rows, gold = {'golden': lambda: t_golden(b, url, *a, golden), 'same': lambda: t_same(b, url, *a), 'resume': lambda: t_resume(b, url, *a),
                              'levels': lambda: t_levels(b, url, *a), 'storage': lambda: t_storage(b, url, *a), 'layout': lambda: t_layout(b, url, *a),
                              'leave': lambda: t_leave(b, url, *a), 'clarity': lambda: t_clarity(b, url, *a)}[kind]()
            except Exception as e:
                rows, gold = [(GROUP[kind], str(a[0])[:60], False, 'crashed: ' + str(e).split('\n')[0][:200])], None
            out.append((rows, gold, time.time() - t0))
        b.close()
    return out

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--quick', action='store_true'); ap.add_argument('--update-golden', action='store_true')
    ap.add_argument('--only', default=''); ap.add_argument('--page', default=''); ap.add_argument('--jobs', type=int, default=min(4, os.cpu_count() or 2))
    ap.add_argument('--shots', default='', help='folder for layout screenshots'); ap.add_argument('-v', '--verbose', action='store_true')
    o = ap.parse_args(); only = set(filter(None, o.only.split(',')))
    url = find_page(o.page).as_uri(); golden = json.loads(GOLDEN.read_text()) if GOLDEN.exists() else {}
    want = lambda g: not only or g in only
    if o.shots: Path(o.shots).mkdir(parents=True, exist_ok=True)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = launch(pw); version = b.version; pg = Page(b, url); pg.load(); lad = ladder_ids(pg.ev); pg.close(); b.close()
    gver = golden.pop('_browser', None)
    if gver and gver != version and want('golden'): print(f'note: golden.json was made with Chromium {gver}, this is {version}; if every golden match fails and nothing else does, see tests/README.md')
    jobs = []
    if want('golden'):
        specs = golden_specs(o.quick)
        for i in (lad if not o.quick else [1, 6, 8, 12, 'king']): specs.append((f'ladder {i}', {'mode': 'ladder', 'id': i, 'seed': 500}, 400))
        jobs += [('golden', s) for s in specs]
    if want('same'):
        for s in ([RESUME_SPECS[0], RESUME_SPECS[5]] if o.quick else RESUME_SPECS): jobs.append(('same', s))
    if want('resume'):
        for s in ([RESUME_SPECS[1], RESUME_SPECS[5]] if o.quick else RESUME_SPECS): jobs.append(('resume', (*s, [0.5] if o.quick else [0.1, 0.5, 0.9])))
    if want('levels'): jobs.append(('levels', (o.quick,)))
    if want('storage'): jobs.append(('storage', (o.quick,)))
    if want('layout'): jobs += [('layout', (s, o.quick, o.shots)) for s in SIZES]
    if want('leave'): jobs += [('leave', (s, o.quick)) for s in SIZES]
    if want('clarity'): jobs.append(('clarity', (o.quick,)))
    # longest first, spread over the workers
    weight = {'golden': 2, 'same': 3, 'resume': 8, 'levels': 6, 'storage': 4, 'layout': 4, 'leave': 3, 'clarity': 4}
    jobs.sort(key=lambda j: -(weight[j[0]] * (3 if j[0] == 'golden' and 'large' in j[1][0] else 1)))
    n = max(1, min(o.jobs, len(jobs))); buckets = [[] for _ in range(n)]
    for i, j in enumerate(jobs): buckets[i % n].append(j)
    t0 = time.time()
    with mp.get_context('spawn').Pool(n) as pool: parts = pool.map(worker, [(url, bk, golden) for bk in buckets])
    rows, newgold = [], {}
    for part in parts:
        for r, g, _ in part:
            rows += r
            if g: newgold[g[0]] = g[1]
    if o.update_golden:
        merged = dict(golden); merged.update(newgold); merged['_browser'] = version
        GOLDEN.write_text(json.dumps(dict(sorted(merged.items())), indent=1) + '\n')
        print(f'golden.json: {len(newgold)} fingerprints written')
        rows = [r for r in rows if r[0] != 'golden']
    # the table
    groups = {}
    for g, nm, ok, det in rows: groups.setdefault(g, []).append((nm, ok, det))
    order = ['golden', 'same seed twice', 'save and resume', 'every level starts', 'broken storage', 'layout', 'help and leave', 'clarity', 'page errors', 'outside requests']
    print(f"\n{'check':<22}{'pass':>6}{'fail':>6}")
    print('-' * 34)
    for g in order:
        if g not in groups and g in ('page errors', 'outside requests'): print(f"{g:<22}{'-':>6}{0:>6}"); continue
        if g not in groups: continue
        L = groups[g]; print(f"{g:<22}{sum(ok for _, ok, _ in L):>6}{sum(not ok for _, ok, _ in L):>6}")
    for g in groups:
        if g not in order: L = groups[g]; print(f"{g:<22}{sum(ok for _, ok, _ in L):>6}{sum(not ok for _, ok, _ in L):>6}")
    fails = [(g, nm, d) for g, L in groups.items() for nm, ok, d in L if not ok]
    if fails:
        print('\nFailures:')
        for g, nm, d in fails: print(f'  [{g}] {nm}: {d}')
    if o.verbose:
        print('\nAll checks:')
        for g, L in groups.items():
            for nm, ok, d in L: print(f"  {'pass' if ok else 'FAIL'}  [{g}] {nm}")
    print(f"\n{'quick run' if o.quick else 'full run'}: {len(rows)} checks, {len(fails)} failed, {time.time() - t0:.0f} s with {n} workers")
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()
