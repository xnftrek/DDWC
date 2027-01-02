#!/usr/bin/env python3
"""DDWC regression suite. Loads the game from disk in headless Chromium and checks it plays as it should.

  python3 tests/run.py                 everything (about ten minutes on a laptop)
  python3 tests/run.py --quick         a smaller set (two to three minutes)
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
    for n in ([1] if quick else [1, 3, 5, 8, 10, 13, 16, 18, 20]): out.append((f'campaign {n}', {'mode': 'campaign', 'n': n}, 1500))
    for w in ([10] if quick else [10, 15, 20]): out.append((f'tower defence {w} waves', {'mode': 'td', 'waves': w, 'seed': 300 + w}, 4000))
    if not quick: out += [('siege', {'mode': 'td', 'level': 'siege', 'waves': 20, 'seed': 340}, 4000), ('siege, Keep and Towers upgraded', {'mode': 'td', 'level': 'siege', 'waves': 20, 'seed': 341, 'ups': 1}, 4000),
                          ('endless', {'mode': 'td', 'level': 'endless', 'seed': 360}, 9000), ('endless, Keep and Towers upgraded', {'mode': 'td', 'level': 'endless', 'seed': 361, 'ups': 1}, 9000)]
    for lv in (['normal'] if quick else ['easy', 'normal', 'hard']): out.append((f'gauntlet {lv}', {'mode': 'gauntlet', 'level': lv, 'seed': 77}, 400))
    for i in ([1, 6] if quick else [1, 2, 3, 4, 5, 6]): out.append((f'warband {i} · full band', {'mode': 'warband', 'id': i, 'heroes': 4}, 900))
    if not quick: out.append(('warband 6 · one hero', {'mode': 'warband', 'id': 6, 'heroes': 1}, 900))
    return out

def ladder_ids(page_eval):
    return page_eval("[...LADDER.map(L=>L.id),...SECRETS.map(S=>S.id)]")

def daily_specs(page_eval):
    """One day of each kind the page's DAILY table has, from 24 December 2026 on; a kind taken out of the table drops out here too."""
    days = page_eval("DAILY.map((K,i)=>{for(let d=20811;;d++)if(dailyPlan(d).id===K.id)return [K.id,d]})")
    return [(f'daily · {k}', {'mode': 'daily', 'day': d}, 900) for k, d in days] + [(f'daily · {k}, a second wind', {'mode': 'daily', 'day': d + len(days) * 3, 'wind': 1, 'clock': 150, 'idle': k == 'purse'}, 1200) for k, d in days if k in ('sprint', 'purse')]

RESUME_SPECS = [('skirmish wildwood small normal', {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 4242}, 900),
                ('campaign 1', {'mode': 'campaign', 'n': 1}, 1500), ('campaign 7 (two roads)', {'mode': 'campaign', 'n': 7}, 900), ('campaign 13 (two Keeps, a hero in the raids)', {'mode': 'campaign', 'n': 13}, 900), ('campaign 20 (three Keeps)', {'mode': 'campaign', 'n': 20}, 900),
                ('tower defence 10 waves', {'mode': 'td', 'waves': 10, 'seed': 777}, 4000),
                ('gauntlet normal', {'mode': 'gauntlet', 'level': 'normal', 'seed': 31}, 400),
                ('ladder 8 (fog)', {'mode': 'ladder', 'id': 8, 'seed': 81}, 400),
                ('ladder 16 (spells on both sides)', {'mode': 'ladder', 'id': 16, 'seed': 161, 'deck': 'spells'}, 400),
                ('ladder 21 (the beast)', {'mode': 'ladder', 'id': 21, 'seed': 211}, 400),
                ('ladder 25 (a boss that comes back)', {'mode': 'ladder', 'id': 25, 'seed': 251, 'deck': 'spells'}, 400),
                ('ladder 27 (the echo)', {'mode': 'ladder', 'id': 27, 'seed': 271}, 400),
                ('the climb, floor 19', {'mode': 'ladder', 'id': 'climb-19', 'seed': 1}, 400), ('the climb, floor 30 (boss)', {'mode': 'ladder', 'id': 'climb-30', 'seed': 1}, 400),
                ('warband 5 · full band', {'mode': 'warband', 'id': 5, 'heroes': 4}, 900)]

RESUME_SPECS += [('campaign 6, a favour used', {'mode': 'campaign', 'n': 6, 'fav': 150}, 900), ('ladder 5, a favour used', {'mode': 'ladder', 'id': 5, 'seed': 51, 'fav': 40}, 400), ('warband 6, a favour used', {'mode': 'warband', 'id': 6, 'heroes': 4, 'fav': 1}, 900)]

RESUME_SPECS += [('campaign 20, two second winds', {'mode': 'campaign', 'n': 20, 'wind': 2}, 1200), ('tower defence 20 waves, a second wind', {'mode': 'td', 'waves': 20, 'seed': 320, 'wind': 1}, 4000), ('ladder 13, two second winds', {'mode': 'ladder', 'id': 13, 'seed': 131, 'wind': 2}, 600), ('warband 6 alone, a second wind', {'mode': 'warband', 'id': 6, 'heroes': 1, 'wind': 1}, 900), ('siege, Keep and Towers upgraded', {'mode': 'td', 'level': 'siege', 'waves': 20, 'seed': 341, 'ups': 1}, 4000), ('endless, a second wind', {'mode': 'td', 'level': 'endless', 'seed': 362, 'ups': 1, 'wind': 1}, 9000)]

# Pause, Save and quit, Resume: (name, match, cap, how many moments). At least three moments per mode, one of them mid-fight.
QUIT_SPECS = [('skirmish', RESUME_SPECS[0][1], 900), ('campaign 1', RESUME_SPECS[1][1], 1500), ('campaign 7', {'mode': 'campaign', 'n': 7}, 900), ('campaign 13', {'mode': 'campaign', 'n': 13}, 900), ('campaign 20', {'mode': 'campaign', 'n': 20}, 900), ('tower defence', next(s[1] for s in RESUME_SPECS if s[0].startswith('tower')), 4000),
              ('gauntlet · ladder 6', {'mode': 'ladder', 'id': 6, 'seed': 7, 'deck': 'spells'}, 400), ('gauntlet · ladder 16', next(s[1] for s in RESUME_SPECS if s[0].startswith('ladder 16')), 400),
              ('gauntlet · ladder 20 (boss)', {'mode': 'ladder', 'id': 20, 'seed': 201, 'deck': 'spells'}, 400), ('gauntlet · ladder 26 (the stone)', {'mode': 'ladder', 'id': 26, 'seed': 261}, 400), ('gauntlet · ladder 29 (second face)', {'mode': 'ladder', 'id': 29, 'seed': 291}, 400), ('gauntlet · ladder 30 (boss, crumbling walls)', {'mode': 'ladder', 'id': 30, 'seed': 301}, 400),
              ('gauntlet · the climb, floor 14', {'mode': 'ladder', 'id': 'climb-14', 'seed': 1}, 400), ('gauntlet · the climb, floor 20 (boss)', {'mode': 'ladder', 'id': 'climb-20', 'seed': 1, 'deck': 'spells'}, 400),
              ('campaign bonus gauntlet', {'mode': 'bonus', 'i': 0}, 400), ('campaign bonus warband', {'mode': 'bonus', 'i': 2}, 900)] + \
             [(f'warband {i}', {'mode': 'warband', 'id': i, 'heroes': n}, 900) for i, n in [(1, 2), (2, 4), (3, 4), (4, 4), (5, 4), (6, 4), (6, 1)]]

# ---------- a page ----------
class Page:
    def __init__(self, browser, url, size=(1180, 820)):
        self.ctx = browser.new_context(viewport={'width': size[0], 'height': size[1]}, device_scale_factor=1, has_touch=True, is_mobile=True)
        self.p = self.ctx.new_page(); self.url = url; self.errors = []; self.outside = []
        self.p.on('pageerror', lambda e: self.errors.append(str(e).split('\n')[0]))
        self.p.on('request', lambda r: self.outside.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        self.p.on('requestfailed', lambda r: self.errors.append('failed to load ' + r.url.rsplit('/', 1)[-1]) if r.url.startswith('file:') and '/music/' not in r.url else None)      # the game plays on without its recordings; the music group looks after them
    def load(self, storage=None, keep=False):
        if not keep:
            self.p.goto(self.url); self.p.wait_for_timeout(200)
            self.p.evaluate("(s)=>{localStorage.clear();for(const k in s)localStorage.setItem(k,s[k])}", storage if storage is not None else {'ddwc.hints': 'hide'})
        self.p.reload(); self.p.wait_for_timeout(600)
        self.p.add_script_tag(path=str(HERE / 'harness.js'))
    def ev(self, js, arg=None): return self.p.evaluate(js, arg) if arg is not None else self.p.evaluate(js)
    def close(self): self.ctx.close()

ARGS = ['--no-sandbox', '--allow-file-access-from-files']          # the second lets a test read back the pixels it drew
def launch(pw):
    exe = os.environ.get('DDWC_CHROME')
    return pw.chromium.launch(executable_path=exe, args=ARGS) if exe else pw.chromium.launch(args=ARGS[1:])

# ---------- the checks: each returns a list of (group, name, ok, detail) ----------
def t_golden(b, url, name, spec, cap, golden):
    pg = Page(b, url); pg.load(); pg.ev("(s)=>RG.start(s)", spec); r = pg.ev(f"RG.drive({cap})")
    g = golden.get(name); ok = g is not None and g['fp'] == r['fp']
    det = 'no golden entry (run --update-golden)' if g is None else ('' if ok else f"now {r['end']} at {r['t']}s, units {r['units']}; golden {g['end']} at {g['t']}s, units {g['units']}")
    rows = [('golden', name, ok, det)] + extra_rows(pg, name); pg.close(); return rows, (name, r)

def t_same(b, url, name, spec, cap):
    pg = Page(b, url); pg.load()
    a = (pg.ev("(s)=>RG.start(s)", spec), pg.ev(f"RG.drive({cap})"))[1]; pg.ev("localStorage.removeItem('ddwc.daily')")      # which try of the day it is stands in a daily's match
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

def t_quit(b, url, name, spec, cap, only=None):
    """Pause, Save and quit, Resume with real taps, in the middle of a second of play: the menu names the match, and it ends as the unbroken one."""
    pg = Page(b, url); pg.p.set_default_timeout(4000); rows = []
    pg.load(); pg.ev("(s)=>RG.start(s)", spec); M = pg.ev(f"RG.moments({cap})"); U = M['end']; Uc = card_text(pg)
    at = dict(M['at']); T = U['t']; spare = [('early', round(T * .15)), ('late', round(T * .85)), ('half way', round(T * .5))]
    while len(at) < 3: k, v = spare.pop(0); at[k] = v
    for i, (what, P) in enumerate(sorted(at.items(), key=lambda x: x[1])):
        if only and what not in only: continue
        k = 3 + 5 * i; bad = []                                      # so many thirtieths of a second into the next second
        try:
            pg.ev("(localStorage.clear(),localStorage.setItem('ddwc.hints','hide'))"); pg.ev("(s)=>RG.start(s)", spec); pg.ev(f"(RG.drive({P}),RG.step(),RG.ticks({k}))")
            pg.ev("localStorage.setItem('regress.S',JSON.stringify({S:RG.S,spec:RG.spec}))"); want = pg.ev("render(),[saveLabel(),RG.fingerprint(DDWC.G),DDWC.G.time]")
            pg.p.tap('#bPause'); pg.p.tap('#psQuit')
            if not pg.ev("!!document.getElementById('rGo')&&!!document.getElementById('mFree')&&!ui.started"): raise Exception('Save and quit did not reach a menu with Resume')
            if i % 2: pg.p.tap('#mFree'); pg.p.tap('#pBack')              # look round the menu first
            else:                                                       # or close the game altogether
                pg.load(keep=True); pg.ev("(()=>{const o=JSON.parse(localStorage.getItem('regress.S'));Object.assign(RG.S,o.S);RG.spec=o.spec})()")
            lab = pg.ev("document.querySelector('#rGo small').textContent")
            if lab != want[0]: bad.append(f'the menu says {lab}, not {want[0]}')
            pg.p.tap('#rGo'); got = pg.ev("[RG.fingerprint(DDWC.G),DDWC.G.time]")
            if got != want[1:]: bad.append(f'resumed at {got}, saved at {want[1:]}')
            pg.ev("document.getElementById('go').click();ui.paused=true"); pg.ev("RG.sync()"); B = pg.ev(f"RG.drive({cap})"); Bc = card_text(pg)
            if B != U or Bc != Uc: bad.append(f'unbroken {U["end"]} {U["t"]}s {U["fp"]}; resumed {B["end"]} {B["t"]}s {B["fp"]}' + ('' if Bc == Uc else '; result card differs'))
        except Exception as e: bad.append(str(e).split('\n')[0][:200])
        rows.append(('save and quit', f'{name} · {what}, {P}.{k * 10 // 3:02d}s', not bad, '; '.join(bad)))
    rows += extra_rows(pg, name); pg.close(); return rows, None

SK = {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 4242}
def t_pause(b, url, quick):
    """The pause page's promises: what comes back after closing, a save that fails, abandoning, and the question before a saved match is replaced."""
    pg = Page(b, url); pg.p.set_default_timeout(4000); rows = []; ev = pg.ev; tap = lambda i: pg.p.tap('#' + i)
    def chk(n, ok, d=''): rows.append(('pause page', n, bool(ok), '' if ok else str(d)[:300]))
    line = lambda: ev("document.getElementById('psLine').textContent"); raw = lambda: ev("localStorage.getItem('ddwc.save')")
    mm = lambda t: f'{int(t // 60)}:{int(t % 60):02d}'
    def fresh(spec=SK, t=60): ev("(saveClear(),localStorage.removeItem('ddwc.campaign'))"); ev("(s)=>RG.start(s)", spec); ev(f"RG.drive({t})")
    # what is on the page, and where a match can be thrown away
    pg.load(); fresh(); tap('bPause')
    chk('the buttons, in order', ev("[...document.querySelectorAll('#ovCard button')].map(b=>b.textContent)") == ['Resume', 'Save and quit', 'Save', 'Help', 'Sound', 'Abandon match'], ev("document.getElementById('ovCard').innerText"))
    t0 = ev("DDWC.G.time"); pg.p.wait_for_timeout(300); chk('the match stands still', ev("DDWC.G.time") == t0 and ev("ui.paused"))
    tap('psHelp'); chk('Help has no way to lose the match, and leads back', not ev("/abandon|leave match/i.test(document.getElementById('ovCard').innerText)"), ev("document.getElementById('ovCard').innerText")[-200:])
    pg.p.locator('#go2').tap(); chk('Help leads back to the pause page', ev("!!document.getElementById('psQuit')"))
    tap('psGo'); pg.p.wait_for_timeout(300); chk('Resume plays on', ev("DDWC.G.time") > t0 and not ev("ui.paused"))
    # save, play on, close: normally (the page saves as it closes) and killed (the last automatic save stands)
    U = (ev("(s)=>RG.start(s)", SK), ev("RG.drive(900)"))[1]
    def back(cut):
        fresh(); tap('bPause'); tap('psSave'); s1 = line(); ok = [s1 == 'Saved at ' + mm(ev("DDWC.G.time"))]
        ev("(hideCard(),ui.paused=true,RG.drive(95),RG.step(),RG.ticks(4))"); ev("localStorage.setItem('regress.S',JSON.stringify({S:RG.S,spec:RG.spec}))")
        ev("(async()=>{ui.paused=false;while(ui.savedAt<94)await new Promise(requestAnimationFrame);ui.paused=true})()"); auto = ev("ui.savedAt")
        quiet = not ev("/sav/i.test(document.getElementById('toast').textContent)"); tap('bPause'); ok += [quiet, line() == 'Last saved at ' + mm(auto)]
        ev("(hideCard(),ui.paused=true,RG.sync())")
        if cut: ev("RG.drive(110)"); ev("saveNow=()=>false")                # the phone kills the app: nothing runs at the end
        else: ev("RG.step(),RG.ticks(11)"); ev("localStorage.setItem('regress.S',JSON.stringify({S:RG.S,spec:RG.spec}))")
        last = ev("DDWC.G.time"); pg.load(keep=True); ev("(()=>{const o=JSON.parse(localStorage.getItem('regress.S'));Object.assign(RG.S,o.S);RG.spec=o.spec})()")
        tap('rGo'); T = ev("DDWC.G.time"); ev("(hideCard(),ui.paused=true,RG.sync())"); return s1, auto, quiet, ok, last, T, ev("RG.drive(900)")
    s1, auto, quiet, ok, last, T, B = back(True)
    chk('Save says when', ok[0], s1); chk('the 30-second save shows on the page and nowhere else', all(ok[1:]), ok)
    chk('app killed · the later automatic save comes back, and ends as the unbroken match', T == auto and 95.6 > auto > 95.1 and last > T + 10 and B == U, f'saved {auto}, back at {T}; {B} vs {U}')
    s1, auto, quiet, ok, last, T, B = back(False)
    chk('page closed · the moment of closing comes back, and ends as the unbroken match', T == last and last > auto and B == U, f'closed at {last}, back at {T}; {B} vs {U}')
    # the hidden-page save, with the pause page open
    fresh(); tap('bPause'); ev("(Object.defineProperty(document,'visibilityState',{value:'hidden',configurable:true}),document.dispatchEvent(new Event('visibilitychange')))")
    chk('the hidden-page save shows on the page', line() == 'Last saved at ' + mm(ev("DDWC.G.time")) and raw(), line()); ev("delete document.visibilityState")
    # storage refused, and storage really full
    full = "(()=>{let s='x'.repeat(1<<20);for(let i=0;s.length;)try{localStorage.setItem('fill'+i,s);i++}catch(_){s=s.slice(0,s.length>>1)}})()"
    for what, brk, fix in [('refused', "(window._set=Storage.prototype.setItem,Storage.prototype.setItem=function(){throw new DOMException('no','QuotaExceededError')},0)", "(Storage.prototype.setItem=window._set,0)"), ('full', full, "for(const k of Object.keys(localStorage))if(k.startsWith('fill'))localStorage.removeItem(k)")]:
        fresh(); f0 = ev("RG.fingerprint(DDWC.G)"); ev(brk); tap('bPause'); tap('psQuit'); pg.p.wait_for_timeout(100)
        chk(f'storage {what} · Save and quit says so and stays', line() == 'Could not save on this device' and ev("ui.started&&ui.paused&&!document.getElementById('mFree')") and ev("RG.fingerprint(DDWC.G)") == f0, line())
        tap('psSave'); chk(f'storage {what} · Save says so', line() == 'Could not save on this device' and raw() is None, line())
        tap('psGo'); pg.p.wait_for_timeout(300); chk(f'storage {what} · the match plays on', ev("DDWC.G.time>60&&!ui.paused&&!DDWC.G.over"))
        tap('bPause'); chk(f'storage {what} · nothing claims to be saved', not ev("/saved at/i.test(document.getElementById('ovCard').innerText)"), line())
        ev(fix); tap('psSave'); chk(f'storage {what} · once there is room again, Save works', line().startswith('Saved at ') and raw(), line())
    # one tap on Abandon is taken back by any other button
    fresh(); tap('bPause'); tap('psDrop'); tap('psSave'); tap('psDrop'); chk('abandon · another button takes back the first tap', ev("ui.started&&!!document.getElementById('psDrop')"))
    # starting over a saved match: every Start button asks once; no keeps the save and the page, yes starts
    starts = [('skirmish', "(ui.mode='skirmish',freePlay())", '#go', '!G.td&&!G.cards&&!G.wb'), ('tower defence', "(ui.mode='td',freePlay())", '#go2', '!!G.td'), ('siege', "(ui.mode='td',freePlay())", '#go4', "!!G.td&&G.td.level==='siege'"), ('endless', "(ui.mode='td',freePlay())", '#go5', "!!G.td&&G.td.level==='endless'"), ('ladder', "deckPage({id:1})", '#dStart', '!!G.cards'), ('quick match', "deckPage({quick:'easy'})", '#dStart', '!!G.cards'),
              ('bonus gauntlet', "bonusCard(0)", '#cGo', '!!G.cards&&ui.tour===0'), ('bonus gauntlet, its deck page', "bonusPick(0)", '#dStart', '!!G.cards&&ui.tour===0'), ('bonus warband', "bonusCard(2)", '#cGo', '!!G.wb&&ui.tour===2'), ('warband', "(ui.mode='warband',wbBandPage(1))", '#wbStart', '!!G.wb'), ('campaign', "levelCard(1)", '#cGo', "ui.camp&&ui.camp.n===1"),
              ('bonus tower defence', "bonusCard(1)", '#cGo', '!!G.td&&ui.tour===1')]
    for n, js, sel, is_ in starts:
        bad = []
        try:
            fresh(t=30); tap('bPause'); tap('psQuit'); s0 = raw(); lab = ev("document.querySelector('#rGo small').textContent"); ev(f"(()=>{{{js}}})()")
            page = ev("document.getElementById('ovCard').innerHTML"); pg.p.locator(sel).first.tap()
            if ev("document.querySelectorAll('#ask').length") != 1 or ev("document.getElementById('askText').textContent") != 'This replaces your saved match: ' + lab: bad.append('no question')
            tap('askNo'); pg.p.wait_for_timeout(120)
            if raw() != s0 or ev("ui.started") or ev("!!document.getElementById('ask')") or ev("document.getElementById('ovCard').innerHTML") != page: bad.append('"no" changed something')
            pg.p.locator(sel).first.tap(); tap('askYes'); pg.p.wait_for_timeout(250)
            if not ev(f"(()=>{{const G=DDWC.G;return ui.started&&!ui.paused&&!document.getElementById('ask')&&document.getElementById('ov').style.display==='none'&&G.time<5&&({is_})}})()"): bad.append('"yes" did not start it')
            if raw() in (s0, None): bad.append('the new match did not take the slot')
            ev("(ui.paused=true,saveClear(),ui.started=false)"); ev(f"(()=>{{{js}}})()"); pg.p.locator(sel).first.tap()
            if ev("!!document.getElementById('ask')") or not ev("ui.started"): bad.append('asked with nothing saved')
        except Exception as e: bad.append(str(e).split('\n')[0][:160])
        rows.append(('pause page', 'starting over a saved match · ' + n, not bad, '; '.join(bad)))
    rows += extra_rows(pg, 'pause page'); pg.close(); return rows, None

LEVEL_JS = r"""(w)=>{const out=[];const G=()=>DDWC.G;const chk=(n,c,d)=>out.push([n,!!c,c?'':d||'']);
 for(const n of w.camp){const L=CAMPAIGN[n-1];RG.start({mode:'campaign',n});RG.drive(30);
   chk('campaign '+n+' · '+L.name, G().cap===L.limit&&G().maxTier===L.tier&&supplyMax(1)<=L.limit&&supplyMax(0)===SUPPLY_MAX&&G().tour.open===true&&supplyUsed(0)<=L.limit&&!Object.values(AI_LEVEL).includes(G().ai.L)&&Object.keys(L.red).every(k=>k in TOUR_RED)&&keepsOf(1).length===(L.keeps||[]).length+1&&(n<LEAD_FROM?G().lead==='locked':G().lead!=='locked')&&!G().over,
     'cap '+G().cap+' tier '+G().maxTier+' supply '+supplyUsed(0)+'/'+supplyMax(0)+' keeps '+keepsOf(1).length);
   for(const k in TEACH) if(TEACH[k]>n){const why=k==='marksman'||k==='mage'?unitLock(0,k):bldLock(0,k);chk('campaign '+n+' · '+k+' is locked and says when it comes',why&&why.includes('level '+TEACH[k]),why)}}
 for(const i of w.bonus){const B=BONUS[i];RG.start({mode:'bonus',i,seed:5});RG.drive(30);
   chk('bonus · '+B.name, ui.tour===i&&(B.game==='cards'?G().cards&&ui.pgLadder&&ui.pgLadder.id===B.ladder:B.game==='band'?G().wb&&G().wb.mission===B.mission:G().td&&G().td.level===B.level),'')}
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
   if(typeof PGT!=='undefined'){const K=k=>G().terrain[idx(k,PG.river[0])]!==WATER, open=pgCrossings(R).flatMap(([a,b])=>Array.from({length:b-a+1},(_,i)=>a+i));
     for(let x=0;x<PG.w;x++) if(K(x)!==open.includes(x)) bad.push('river at column '+x);
     if(C.side.some(S=>S.hand.length!==(R.hand||PG.hand)||S.hand.length+S.queue.length!==PG.deck)) bad.push('hand of '+C.side[0].hand.length);
     if(R.night){const b=blds(0).find(e=>e.pg==='tower');if(b&&pgGun(b).range>=PG.tower.range) bad.push('towers see as far as by day')}
     if(R.feast&&pgCostOf({k:'hero'})!==PGT.feast) bad.push('a hero costs '+pgCostOf({k:'hero'}));
     if(R.boss){const u=G().byId.get(C.boss.id);if(!u||!u.guard||u.maxHp<=UNIT[u.type].hp) bad.push('no boss')}
     if(!!R.relic!==!!C.relic||!!R.beast!==!!C.beast) bad.push('stone or beast');
     if(R.might&&G().players[1].shop[0]!==R.might) bad.push('red’s strength');
     for(const k of ladderTwists(R)) for(const n of [0,1]) if(!twistText(k,n,R)||/undefined|NaN|\[object/.test(twistText(k,n,R))) bad.push('the words for '+k)}
   const t0=C.side[1].rally;RG.drive(30);
   if(R.fog&&!G().fog.vis.some((v,i)=>!v)) bad.push('fog shows everything');
   if(!G().over&&C.side[1].played<1) bad.push('opponent played nothing in 30s');
   if(R.len&&G().time>R.len+(R.extra||0)+1) bad.push('clock');
   chk('ladder '+(typeof id==='number'?id+' · ':'')+def.name, !bad.length, bad.join('; '))}
 // what each twist of the second tier does, made to happen
 if(typeof PGT!=='undefined'){const put=(t,o,x,y)=>spawnUnit(t,o,x,y), T32=32, run=(id,f)=>{RG.start({mode:'ladder',id,seed:4});G().cards.side.forEach(S=>S.level=null);return f(G(),G().cards)}, lad=(n,id,f)=>{let r;try{r=run(id,f)}catch(e){r=String(e)}chk('twist · '+n,r===true,String(r))};
  const at=k=>LADDER.find(L=>(L.rules||{})[k]!=null).id;
  lad('the middle bridge leads straight to the Keep',LADDER.find(L=>L.rules&&L.rules.board==='three').id,()=>{const u=put('pg_warrior',0,9.5*T32,18*T32);pgMarch(u);return Math.abs(u.order.x-9.5*T32)<T32*2||'marches to '+u.order.x});
  lad('at night a marksman outranges a tower',at('night'),G=>{const t=G.ents.find(e=>e.pg==='tower'&&e.owner===1),u=put('pg_marksman',0,t.x,(t.ty+2)*T32+147);u.order={t:'attack',target:t.id};DDWC.fast(4);return u.hp===u.maxHp&&t.hp<t.maxHp||'marksman '+u.hp+', tower '+t.hp});
  lad('living walls mend after a pause',at('knit'),G=>{const t=G.ents.find(e=>e.pg==='tower'&&e.owner===1);t.hp-=100;t.lastHit=G.time;const h=t.hp;DDWC.fast(PGT.knitWait-1);const a=t.hp;DDWC.fast(5);return a===h&&t.hp>h+5||a+' then '+t.hp});
  lad('siege: level at the bell, red has held',at('siege'),G=>{DDWC.fast(200);return G.over&&G.over.winner===1&&G.over.how==='held'||JSON.stringify(G.over)});
  lad('crumbling walls end extra time',at('crumble'),(G,C)=>{kill(G.byId.get(C.boss.id));const b=G.ents.find(e=>e.pg==='tower'&&e.owner===1);b.hp-=30;DDWC.fast(400);return G.over&&G.over.winner===0&&G.over.how==='extra'||JSON.stringify(G.over)});
  lad('the stone goes to the last side alone beside it, and pays',at('relic'),(G,C)=>{delete C.rules.flow;const Q=C.relic,a=put('pg_warrior',0,Q.x,Q.y);a.guard={x:Q.x,y:Q.y};DDWC.fast(1);const o=Q.o;kill(a);DDWC.fast(1);const keeps=Q.o;C.side[0].rally=C.side[1].rally=0;DDWC.fast(PGT.relic.every*2);const more=C.side[0].rally-C.side[1].rally;const b=put('pg_warrior',1,Q.x,Q.y);b.guard={x:Q.x,y:Q.y};DDWC.fast(.2);return o===0&&keeps===0&&Math.abs(more-2)<.1&&Q.o===1||[o,keeps,more,Q.o].join()});
  lad('the beast fights both sides and pays the one that fells it',at('beast'),(G,C)=>{DDWC.fast(PGT.beast.first+1);const b=G.ents.find(e=>e.owner===2);if(!b)return 'no beast';const both=!!acquire(put('pg_warrior',0,b.x+20,b.y),99)&&!!acquire(put('pg_warrior',1,b.x-20,b.y),99);C.side[0].rally=2;hurt(b,1e5,{owner:0,hp:0,id:0});const r=C.side[0].rally;DDWC.fast(PGT.beast.back+1.5);return both&&r===2+PGT.beast.rally&&C.beast.felled[0]===1&&G.ents.some(e=>e.owner===2)||[both,r,C.beast.felled].join()});
  lad('the echo answers across the river',at('echo'),(G,C)=>{const S=C.side[0];S.rally=10;const i=S.hand.findIndex(c=>c.k==='warrior'||c.k==='marksman'||c.k==='goblins'||c.k==='mage');pgPlay(0,i,5*T32,20*T32);const n=()=>G.ents.filter(e=>e.kind==='unit'&&e.owner===1).length;DDWC.fast(PGT.echo-.3);const a=n();DDWC.fast(.6);return a===0&&n()>0||a+' then '+n()});
  lad('red’s second deck comes with its first lost building',at('turn'),(G,C)=>{const S=C.side[1],k=x=>[...x.hand,...x.queue].map(c=>c.k).sort().join(),a=k(S);S.rally=1;kill(G.ents.find(e=>e.pg==='tower'&&e.owner===1));DDWC.fast(.1);return k(S)!==a&&S.rally>=1+PGT.turnRally&&C.turned||a+' / '+k(S)+' / '+S.rally});
  for(const L of LADDER.filter(L=>L.rules&&L.rules.boss)){const B=L.rules.boss;lad('boss · '+B.name+' ('+B.trick+')',L.id,(G,C)=>{const u=G.byId.get(C.boss.id);
    if(B.trick==='fire'){const w=[0,1,2].map(i=>put('pg_warrior',0,9*T32+i*12,22*T32));w.forEach(x=>x.guard={x:x.x,y:x.y});DDWC.fast(B.first+.5);const ring=!!C.boss.tell;DDWC.fast(PGT.tell+.5);return ring&&w.every(x=>x.hp<x.maxHp)||ring+' '+w.map(x=>x.hp)}
    if(B.trick==='back'){DDWC.fast(B.out+.2);const m=!u.guard;kill(u);DDWC.fast(B.back-1);const gone=C.boss.id==null;DDWC.fast(1.5);return m&&gone&&C.boss.id!=null||[m,gone,C.boss.id].join()}
    const w=put('pg_warrior',0,9*T32,22*T32);kill(w);DDWC.fast(1.2);const g=G.ents.filter(e=>e.type==='pg_goblin'&&e.owner===1).length;kill(u);const w2=put('pg_warrior',0,9*T32,22*T32);DDWC.fast(B.every+1);const g1=G.ents.filter(e=>e.type==='pg_goblin'&&e.owner===1).length;kill(w2);DDWC.fast(1.2);return g===1&&G.ents.filter(e=>e.type==='pg_goblin'&&e.owner===1).length<=g1||g+' '+g1})}
 }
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

KEYS = ['ddwc.save', 'ddwc.campaign', 'ddwc.ladder', 'ddwc.hints', 'ddwc.mode', 'ddwc.map', 'ddwc.size', 'ddwc.mute', 'ddwc.pgdeck', 'ddwc.warband', 'ddwc.sound', 'ddwc.daily', 'ddwc.endless']
BAD = ['{not json', '"a string"', '12345', '[]', '{"won":"x","found":[1,2],"v":99}', 'null', '']
WALK = r"""(()=>{const steps=[];const click=id=>{const e=document.getElementById(id);if(!e)throw new Error('missing #'+id);e.click()};
  if(!document.getElementById('mFree')) return 'menu did not draw';
  click('mFree');const modes=['skirmish','td','cards'];if(document.querySelector('.modeb[data-mode="warband"]'))modes.unshift('warband');
  for(const m of modes){const b=document.querySelector('.modeb[data-mode="'+m+'"]');if(!b)return 'no '+m+' button';b.click();
    if(m==='warband'){const w=document.querySelector('[data-wb="1"]');if(!w)return 'mission list did not draw';w.click();if(!document.getElementById('wbStart'))return 'band page did not draw';click('pBack')}}
  const l=document.querySelector('[data-lad="1"]');if(l)l.click();if(!document.getElementById('dStart'))return 'deck page did not draw';
  click('pBack');click('pBack');click('cOpen');if(!document.querySelector('.lvl'))return 'level select did not draw';document.querySelector('.lvl[data-n]:not([disabled])').click();click('cSel');bonusCard(0);click('cSel');click('pBack');
  click('mDaily');if(!document.getElementById('dGo'))return 'the daily did not draw';const f=document.getElementById('dFold');if(f)f.click();click('pBack');
  click('mHelp');click('pBack');if(document.getElementById('mHeroes')){click('mHeroes');click('pBack')}
  return 'ok'})()"""

def t_storage(b, url, quick):
    rows = []; pg = Page(b, url)
    cases = [('every key = ' + repr(v), {k: v for k in KEYS}) for v in (BAD[:3] if quick else BAD)]
    if not quick: cases += [(k + ' = ' + repr(BAD[0]), {k: BAD[0]}) for k in KEYS]
    odd = lambda best: json.dumps({'v': 7, 'days': {str(int(time.time() // 86400) - i): best for i in range(3)}, 'run': {'from': 'x', 'last': None}})
    cases += [('a daily with odd days', {'ddwc.daily': odd({'id': 'gone', 'best': {'m': 3, 't': 9}, 'tries': 'x'})}), ('a daily with no days', {'ddwc.daily': odd(5)})]
    for name, st in cases:
        pg.errors.clear(); pg.load(st)
        try: r = pg.ev(WALK)
        except Exception as e: r = str(e).split('\n')[0]
        rows.append(('broken storage', name, r == 'ok' and not pg.errors, r if r != 'ok' else '; '.join(pg.errors)))
    rows += extra_rows(pg, 'broken storage', errors=False); pg.close(); return rows, None

MATCHES = {'skirmish': {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 5}, 'campaign': {'mode': 'campaign', 'n': 1},
           'tower defence': {'mode': 'td', 'waves': 10, 'seed': 5}, 'gauntlet': {'mode': 'ladder', 'id': 1, 'seed': 5}, 'warband': {'mode': 'warband', 'id': 5, 'heroes': 4}}
PAGES_JS = {
 'menu': "mainMenu()",
 'free play · skirmish': "(ui.mode='skirmish',freePlay())",
 'menu, a daily played': "(DAYAT(20811),DAYS(20811,12),mainMenu())",
 'menu, a daily played and a match saved': "(DAYAT(20812),DAYS(20812,12),RG.start({mode:'daily',day:20812}),RG.drive(9),ui.started=true,saveNow(),ui.started=false,menuPage())",
 **{f'the daily · {i + 1}': f"(DAYAT(20811+{i}),DAYS(20810+{i},9),dailyPage())" for i in range(4)},
 'the daily, first visit': "(DAYAT(20812),localStorage.removeItem('ddwc.daily'),dailyPage())",
 'the daily, thirty days open': "(DAYAT(20812),DAYS(20812,30),dailyPage(),document.getElementById('dFold').click())",
 **{f'match · daily {i + 1}': f"(DAYAT(20811+{i}),RG.start({{mode:'daily',day:20811+{i}}}),RG.drive(45))" for i in range(4)},
 **{f'result card · daily {i + 1}': f"(DAYAT(20811+{i}),DAYS(20810+{i},9),RG.start({{mode:'daily',day:20811+{i}}}),RG.drive(30),DDWC.G.cards?pgEnd(0,'extra'):DDWC.G.td?(DDWC.G.over={{winner:0}},hooks.onEvent('over',DDWC.G.over)):keepsOf(1).slice().forEach(kill),DDWC.fast(0.1))" for i in range(4)},
 'result card · daily lost': "(DAYAT(20813),DAYS(20812,9),RG.start({mode:'daily',day:20813}),DDWC.G.time=DDWC.G.daily.clock-1,DDWC.fast(2))",
 'share view · daily': "(DAYAT(20812),RG.start({mode:'daily',day:20812}),RG.drive(20),pgEnd(0,'extra'),shareArt().then(()=>new Promise(ok=>{const c=shareDraw(shareFacts());c.toBlob(b=>{shareView(c,b,'x.png');setTimeout(ok,300)})})))",
 'free play · tower defence': "(ui.mode='td',freePlay())",
 'free play · tower defence, an Endless best': "(localStorage.setItem('ddwc.endless','29'),ui.mode='td',freePlay())",
 'result card · endless': "(localStorage.removeItem('ddwc.endless'),RG.start({mode:'td',level:'endless',seed:5}),RG.drive(20),DDWC.G.td.wave=30,DDWC.G.time=3400,kill(DDWC.G.ents.find(e=>e.type==='keep')),DDWC.fast(0.1))",
 'free play · ladder': "(ui.mode='cards',freePlay())",
 'deck page': "deckPage({id:1})",
 'ladder, both tiers open': "(LADH([...Array(22).keys()].map(i=>i+1),['mirror','den']),ui.mode='cards',ui.lFold=[true,true],freePlay())",
 'ladder, all won': "(LADH([...Array(30).keys()].map(i=>i+1),SECRETS.map(S=>S.id)),ui.mode='cards',ui.lFold=null,freePlay())",
 'deck page · a boss': "deckPage({id:25})",
 'the climb': "(LADH([...Array(20).keys()].map(i=>i+1),['mirror'],23),climbPage())",
 'the climb, first visit': "(LADH([...Array(16).keys()].map(i=>i+1),[],0),climbPage())",
 'the climb, a high floor': "(LADH([...Array(30).keys()].map(i=>i+1),[],1249),climbPage())",
 'deck page · a boss floor': "deckPage({id:'climb-30'})",
 'menu, with the climb': "(LADH([...Array(16).keys()].map(i=>i+1),[],123),mainMenu())",
 'result card · a floor won': "(LADH([...Array(16).keys()].map(i=>i+1),SECRETS.map(S=>S.id),23),RG.start({mode:'ladder',id:'climb-24',seed:5}),RG.drive(20),pgEnd(0,'extra'))",
 'deck page · eight seats': "deckPage({id:28})",
 'match · gauntlet, a boss at night': "(RG.start({mode:'ladder',id:20,seed:5}),RG.drive(30))",
 'match · gauntlet, three cards': "(RG.start({mode:'ladder',id:22,seed:5}),RG.drive(20))",
 'result card · level 30': "(RG.start({mode:'ladder',id:30,seed:5}),RG.drive(20),pgEnd(0,'extra'))",
 'heroes and shop': "heroesPage()",
 'help': "helpPage()",
 'sound page': "soundPage()",
 'level select': "(TOUR([1,2,3,4,5,6]),levelSelect())",
 'level select, every chapter open': "(TOUR([...Array(20).keys()].map(i=>i+1),['gauntlet','gate']),ui.cFold=CHAPTERS.map(()=>true),levelSelect())",
 'menu, with the tour': "(TOUR([1,2,3,4]),LADH([...Array(16).keys()].map(i=>i+1),['mirror','den','fog'],12),ui.shopTotal=1234567,mainMenu())",
 **{f'bonus card {i}': f"bonusCard({i})" for i in range(5)},
 **{f'result card · bonus {i} won': f"(RG.start({{mode:'bonus',i:{i}}}),RG.drive(20),BONUS[{i}].game==='cards'?pgEnd(0,'keep'):kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===(BONUS[{i}].game==='td'?0:1))),DDWC.fast(0.1))" for i in (0, 1, 2)},
 'result card · a bonus lost twice': "(campMark('gate',false),RG.start({mode:'bonus',i:1}),RG.drive(20),kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===0)),DDWC.fast(0.1))",
 'result card · campaign win, a bonus opens': "(RG.start({mode:'campaign',n:4}),RG.drive(20),keepsOf(1).slice().forEach(kill),DDWC.fast(0.1))",
 'share view': "(RG.start({mode:'campaign',n:14}),RG.drive(20),keepsOf(1).slice().forEach(kill),DDWC.fast(0.1),shareArt().then(()=>new Promise(ok=>{const c=shareDraw(shareFacts());c.toBlob(b=>{shareView(c,b,'x.png');setTimeout(ok,300)})})))",
 'result card · skirmish win': "(RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5}),RG.drive(60),kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===1)),DDWC.fast(0.1))",
 'result card · ladder win': "(RG.start({mode:'ladder',id:2,seed:5}),RG.drive(20),pgEnd(0,'keep'))",
 'match · skirmish, Keep selected': "(RG.start({mode:'skirmish',map:'crags',size:'medium',level:'normal',seed:5}),RG.drive(60),select([DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===0).id]))",
 'match · skirmish, goblin selected': "(RG.start({mode:'skirmish',map:'crags',size:'medium',level:'normal',seed:5}),RG.drive(60),select([DDWC.G.ents.find(e=>e.type==='worker'&&e.owner===0).id]))",
 'match · tower defence': "(RG.start({mode:'td',waves:10,seed:5}),RG.drive(60))",
 'match · gauntlet': "(RG.start({mode:'gauntlet',level:'normal',seed:5}),RG.drive(20))",
 'match · skirmish, Forge selected': "(RG.start({mode:'skirmish',map:'wildwood',size:'medium',level:'normal',seed:7}),RG.drive(420),select([DDWC.G.ents.find(e=>e.type==='forge'&&e.owner===0).id]))",
 'match · tower defence, goblin selected': "(RG.start({mode:'td',waves:10,seed:5}),RG.drive(60),select([DDWC.G.ents.find(e=>e.type==='worker'&&e.owner===0).id]))",
 'match · gauntlet, extra time': "(()=>{for(let s=1;s<60;s++){RG.start({mode:'ladder',id:6,seed:s});RG.drive(200);if(DDWC.G.cards.extra&&!DDWC.G.over)break}})()",
 'match · campaign 1, a hint up': "(ui.hintsOff=false,RG.start({mode:'campaign',n:1}),ui.started=true,hintTick(),ui.hintsOff=true)",
 **{f'level card {n}': f"levelCard({n})" for n in (1, 3, 9, 16, 20)},
 'result card · campaign defeat': "(RG.start({mode:'campaign',n:8}),RG.drive(30),kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===0)),DDWC.fast(0.1))",
 'free play · warband': "(ui.mode='warband',freePlay())",
 'band page': "(ui.heroSlots=4,ui.heroPool=[1816,...RG.WBB.band(5,4).heroes.slice(1)].map(s=>({slot:s,play:false})),ui.wbPick=null,wbBandPage(5))",
 'match · warband, four heroes': "(RG.start({mode:'warband',id:5,heroes:4}),RG.drive(45))",
 **{f'pause page · {k}': f"(RG.start({json.dumps(v)}),RG.drive(30),pausePage())" for k, v in MATCHES.items()},
 'help in a match': "(RG.start({mode:'campaign',n:1}),helpCard())",
 'question over the saved match': "(RG.start({mode:'campaign',n:12}),RG.drive(30),ui.started=true,saveNow(),ui.started=false,ui.mode='skirmish',freePlay(),document.getElementById('go').click())",
 'result card · warband win': "(RG.start({mode:'warband',id:1,heroes:2}),RG.drive(900))",
}
def t_layout(b, url, size_name, quick, shots):
    rows = []; pg = Page(b, url, SIZES[size_name]); pg.load({'ddwc.hints': 'hide', 'ddwc.ladder': json.dumps({'won': [1, 2], 'found': ['mirror'], 'streak': None, 'stuck': None})})
    pg.ev("()=>{const old=localStorage.getItem('ddwc.ladder');window.LADH=(won,found,climb)=>localStorage.setItem('ddwc.ladder',JSON.stringify({won,found,streak:null,stuck:null,climb}));window.DAYAT=d=>{Date.now=()=>d*864e5+34e6};window.DAYS=(last,n)=>{const p={v:1,days:{},run:{from:last-n+1,last}};for(let d=last;d>last-n;d--)p.days[d]={id:dailyPlan(d).id,name:dailyPlan(d).name,tries:2,done:true,best:{won:d%3>0,m:7,t:161+d%90,w:0,f:d%5?0:1,n:d%2+1,b:[2,1]},wind:d%4?null:{won:true,m:10,t:300,w:2,f:0,n:2,b:[3,1]}};localStorage.setItem('ddwc.daily',JSON.stringify(p))};window.TOUR=(won,bonus)=>localStorage.setItem('ddwc.campaign',JSON.stringify({v:2,won,bonus:bonus||[],lost:{}}));window.LADO=()=>{localStorage.setItem('ddwc.ladder',old);localStorage.removeItem('ddwc.campaign')}}")
    for name, js in PAGES_JS.items():
        if quick and name not in ('menu', 'level select', 'level select, every chapter open', 'bonus card 0', 'share view', 'result card · bonus 0 won', 'sound page', 'free play · ladder', 'result card · ladder win', 'ladder, both tiers open', 'the climb', 'match · gauntlet, three cards', 'match · skirmish, Keep selected', 'match · gauntlet', 'band page', 'match · warband, four heroes', 'match · skirmish, goblin selected', 'pause page · skirmish', 'question over the saved match'): continue
        pg.ev(f"(()=>{{ui.started=false;{js};}})()"); pg.p.wait_for_timeout(250)
        r = pg.ev(pg.ev("RG.LAYOUT"))
        bad = []
        if r['small']: bad.append('under 44 px: ' + ', '.join(r['small'][:6]))
        if r['off']: bad.append('off screen: ' + ', '.join(r['off'][:6]))
        if r['over']: bad.append('; '.join(r['over']))
        if size_name == '393x852' and name.startswith('match') and r['panel'] > PANEL_MAX: bad.append(f"command panel covers {r['panel']:.0%} of the screen")
        if r['sideways']: bad.append('scrolls sideways')
        if name.startswith('menu') and pg.ev("document.getElementById('mFree').getBoundingClientRect().bottom>innerHeight"): bad.append('Free play is below the fold')
        if name.startswith(('menu', 'pause page', 'question', 'level card', 'bonus card')) and r['cardScrolls'] and 'match saved' not in name: bad.append('the card needs scrolling')
        if name.startswith('result') and r['cardScrolls']: bad.append('result card needs scrolling')
        if shots: pg.p.screenshot(path=str(Path(shots) / f"{size_name}-{name.replace(' · ', '-').replace(' ', '_').replace(',', '')}.png"))
        rows.append(('layout', f'{size_name} · {name}', not bad, '; '.join(bad))); pg.ev("LADO();ui.lFold=null;ui.cFold=null;ui.shopTotal=null")
    rows += extra_rows(pg, 'layout ' + size_name); pg.close(); return rows, None

def t_leave(b, url, size_name, quick):
    """In every mode, with real taps: Sound, Pause and Help are whole and big enough, Help opens, and Abandon match (two taps) drops the save and reaches a menu without Resume."""
    rows = []; pg = Page(b, url, SIZES[size_name]); pg.load(); pg.p.set_default_timeout(4000); w, h = SIZES[size_name]
    for name, spec in MATCHES.items():
        bad = []
        try:
            pg.ev("(s)=>{RG.start(s);RG.drive(5);hideCard()}", spec); pg.p.wait_for_timeout(120)
            for i in ('bMute', 'bPause', 'bHelp'):
                r = pg.p.locator('#' + i).bounding_box()
                if not r or r['x'] < 0 or r['y'] < 0 or r['x'] + r['width'] > w or r['y'] + r['height'] > h: bad.append(i + ' off screen')
                elif r['width'] < 44 or r['height'] < 44: bad.append(f"{i} {r['width']:.0f}x{r['height']:.0f}")
            pg.p.tap('#bHelp')
            if not pg.ev("ui.paused") or 'How to play' not in pg.ev("document.getElementById('ovCard').innerText.replace(/HOW TO PLAY/i,'How to play')"): bad.append('Help did not open')
            pg.p.tap('#go'); pg.p.tap('#bPause')
            if not pg.ev("ui.paused&&!!document.getElementById('psQuit')"): bad.append('Pause did not open the pause page')
            pg.p.tap('#psSave'); saved = pg.ev("localStorage.getItem('ddwc.save')!==null"); pg.p.tap('#psDrop')
            if not saved or not pg.ev("ui.started&&localStorage.getItem('ddwc.save')!==null"): bad.append('one tap on Abandon match was enough')
            pg.p.tap('#psDrop')
            if not pg.ev("!!document.getElementById('mFree')&&!ui.started"): bad.append('Abandon match did not reach the menu')
            if pg.ev("localStorage.getItem('ddwc.save')!==null||!!document.getElementById('rGo')"): bad.append('the save is still there')
        except Exception as e: bad.append(str(e).split('\n')[0][:120])
        rows.append(('help and leave', f'{size_name} · {name}', not bad, '; '.join(bad)))
    rows += extra_rows(pg, 'help and leave ' + size_name); pg.close(); return rows, None

SCENERY_JS = r"""(quick)=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G;
 const px=()=>{const d=terrainCv.getContext('2d').getImageData(0,0,terrainCv.width,terrainCv.height).data;let h=0x811c9dc5;const u=new Uint32Array(d.buffer);for(let i=0;i<u.length;i++)h=Math.imul(h^u[i],16777619);return h>>>0};
 const M=[['skirmish wildwood',{mode:'skirmish',map:'wildwood',size:'medium',level:'normal',seed:4242},330],['skirmish divide',{mode:'skirmish',map:'divide',size:'small',level:'normal',seed:12},240],['skirmish crags',{mode:'skirmish',map:'crags',size:'large',level:'normal',seed:5},240],
   ['skirmish deepwood',{mode:'skirmish',map:'deepwood',size:'small',level:'normal',seed:9},300],['tower defence',{mode:'td',waves:10,seed:777},260],['gauntlet, fog',{mode:'ladder',id:8,seed:81},70],['gauntlet, one bridge',{mode:'ladder',id:6,seed:7},70],['warband 3',{mode:'warband',id:3,heroes:4},40]];
 for(const [name,spec,t] of quick?[M[0],M[5]]:M){
   RG.start(spec);const made=firstTerrain();render();fieldTick(1e9);
   // drawing takes nothing from the match and changes nothing in it
   RG.drive(Math.round(t/2));fieldTick(1e9);render();const f=RG.fingerprint(G()),r0=G().rand.get();for(let i=0;i<20;i++)render();buildTerrain();render();
   chk('the match is untouched by its scenery · '+name,RG.fingerprint(G())===f&&G().rand.get()===r0,'the state or the random stream moved');
   // the ground kept up to date as the match went on is the ground painted afresh
   RG.drive(t);fieldTick(1e9);const live=px();let felled=0,odd=0;for(let i=0;i<made.length;i++)if(made[i]!==G().terrain[i]){if(made[i]===1&&G().terrain[i]===0)felled++;else odd++}
   buildTerrain();chk('painted as it goes = painted afresh · '+name,px()===live&&!odd,odd?odd+' tiles are not as the map was made':'pixels differ');
   // and it is the same after a save and a resume
   ui.started=true;const ok=saveNow(),keep=G();ui.started=false;mainMenu();saveResume();chk('the same ground after a resume · '+name,ok&&G()!==keep&&px()===live,'pixels differ');ui.paused=true;ui.started=false;saveClear();
   if(name==='skirmish wildwood') chk('felled trees leave stumps',felled>0&&made.length===G().terrain.length,felled+' felled');
 }
 // a red building the player has not seen leaves no mark on the ground
 RG.start(M[0][1]);RG.drive(20);fieldTick(1e9);const a=px(),k=G().ents.find(e=>e.type==='keep'&&e.owner===1),s=DDWC.findSpot(1,3,3);placeBuilding('training',1,s.tx,s.ty,true);fieldTick(1e9);chk('an unseen red building leaves no path or shadow',px()===a,'the ground changed');
 ui.fog=false;fieldTick(1e9);chk('a seen one does',px()!==a,'no change');ui.fog=true;
 // nothing decorative stands as tall as a tree or carries its dark outline
 const tall=Object.entries(DEC).filter(([k,V])=>V.some(d=>d.length>8||d[0].length>11));chk('small scenery is small',!tall.length,tall.map(t=>t[0]).join(','));
 for(const [k,V] of Object.entries(DEC)) for(const d of V) if(d.some(l=>l.length!==d[0].length)||[...d.join('')].some(c=>c!=='.'&&!'lmdf'.includes(c)&&!DEC_PAL[c])) chk('scenery picture '+k,false,'uneven rows or an unknown colour');
 // no unit is lost behind a building: one standing behind each kind is drawn through the roof
 for(const type of Object.keys(BLD)){RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'easy',seed:5});ui.fog=false;const d=BLD[type],q=type==='keep'?G().ents.find(e=>e.type==='keep'&&e.owner===0):(()=>{const f=DDWC.findSpot(0,d.w,d.h);return placeBuilding(type,0,f.tx,f.ty,true)})();
   const u=spawnUnit('warrior',1,q.x,q.ty*32-3);cam.z=1;centreOn(q.x,q.y);const real=drawUnit,faint=drawFaint;let n=0,seen=0;drawUnit=(x,y)=>{if(x===u)n++;return real(x,y)};drawFaint=(x,y)=>{if(x===u)seen++;return faint(x,y)};render();drawUnit=real;drawFaint=faint;const hid=bldTop(q)*2+5>COVER;
   chk('a unit behind a '+BLD[type].name+' shows through',n>=1&&(!hid||seen===1),n+' '+seen)}
 // and with real pixels: a soldier stood on open tiles just behind trees, rocks, ridges and buildings always shows a good part of itself
 for(const map of ['wildwood','divide','crags','deepwood']){RG.start({mode:'skirmish',map,size:'small',level:'easy',seed:5});RG.drive(3);ui.fog=false;cam.z=1;const seen=[];let least=[9,''];
  const grab=(x,y)=>{render();return ctx.getImageData((x-24-cam.x)*dpr,(y-40-cam.y)*dpr,48*dpr,52*dpr).data}, count=(x,y)=>{centreOn(x,y);const a=grab(x,y),u=spawnUnit('warrior',0,x,y);u.look=[.3,.3,.3];const b=grab(x,y);G().ents.pop();G().byId.delete(u.id);let n=0;for(let i=0;i<a.length;i+=4)if(Math.abs(a[i]-b[i])+Math.abs(a[i+1]-b[i+1])+Math.abs(a[i+2]-b[i+2])>24)n++;return n};
  const free=(x,y)=>inMap(x,y)&&!blocked(x,y), cover=(x,y)=>inMap(x,y)&&blocked(x,y);let open=0;
  for(let y=4;y<MH-4&&!open;y++)for(let x=4;x<MW-4;x++){let k=true;for(let j=-2;j<3;j++)for(let i=-2;i<3;i++)if(!free(x+i,y+j))k=false;if(k){open=count(x*32+16,y*32+16);break}}
  for(let y=2;y<MH-2;y++)for(let x=2;x<MW-2;x++)if(free(x,y)&&cover(x,y+1)&&(quickPick(x,y)||G().occ[(y+1)*MW+x])){const s=count(x*32+16,y*32+31)/open;seen.push(s);if(s<least[0])least=[s,x+','+y]}
  chk('behind cover on '+map+', at least a third of a unit shows ('+seen.length+' places, least '+Math.round(least[0]*100)+'%)',seen.length>20&&least[0]>=.33,'least '+least[0].toFixed(2)+' at '+least[1])}
 function quickPick(x,y){return (x*7+y*13)%(quick?9:4)===0}
 ui.fog=true;mainMenu();return out}"""
def t_scenery(b, url, quick):
    pg = Page(b, url); pg.load(); rows = [('scenery', n, ok, d) for n, ok, d in pg.ev(SCENERY_JS, quick)]
    rows += extra_rows(pg, 'scenery'); pg.close(); return rows, None

SOUND_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G;
 // every sound that can be asked for can be made, and every one that can be made is sane
 const Y=DDWC_SYNTH(), bad=[], play=SND.play; let n=0;
 for(const k in Y.BANK) for(const c of Y.CHOICE[k]?['a','b']:['a']) for(let v=0;v<Y.count(k);v++){const d=Y.make(k,v,c);n++;let p=0,ok=true;for(const x of d){if(!isFinite(x)){ok=false;break}p=Math.max(p,Math.abs(x))}
   if(!ok||p>.97||p<.1||Y.loud(d)<.05) bad.push(k+v+c+' peak '+p.toFixed(2)+' loud '+Y.loud(d).toFixed(3))}
 chk('all '+n+' pieces are made, none silent, broken or clipped',!bad.length,bad.join('; '));
 chk('the same piece twice is the same',Y.make('sword',2,'a').length>100&&JSON.stringify([...Y.make('mutter',1,'b')])===JSON.stringify([...Y.make('mutter',1,'b')]),'');
 const miss=Object.keys(SND.KIND).filter(k=>!Y.BANK[k]).concat(Object.values(SND.PLACES).flatMap(p=>[p.bed,...p.odd.map(o=>o[0])]).filter(k=>!Y.BANK[k]),SOUND_LIST.flatMap(g=>g[1].map(r=>r[0])).filter(k=>!SND.KIND[k]));
 chk('every name leads to a sound',!miss.length,miss.join(',')); const on=new Set(SOUND_LIST.flatMap(g=>g[1].map(r=>r[0]))), off=Object.keys(SND.KIND).filter(k=>!on.has(k)&&!SND.KIND[k].v===false&&!['scuff1','scuff2','lean','drumroll'].includes(k)); chk('every game sound is on the Sound page',!off.length,off.join(','));
 // what makes what: listen in on the calls
 let got=[]; SND.play=(k,o)=>{got.push(k);SND.st.uiAt=performance.now();return true}; SFX.muted=false; const heardNow=f=>{got=[];sndTouch=performance.now();f();return got};
 const expect=(name,f,want)=>{let g;try{g=heardNow(f)}catch(e){g=['error '+e.message]} const w=[].concat(want);chk(name+' · '+w.join(', '),w.every(x=>g.includes(x)),'heard '+(g.join(', ')||'nothing'))};
 RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'easy',seed:5}); RG.drive(3); ui.fog=false; ui.started=true; ui.paused=false; const K=()=>G().ents.find(e=>e.type==='keep'&&e.owner===0), P=G().players[0];
 const bl={}; for(const t of ['farm','training','forge','tavern','tower']){const s=DDWC.findSpot(0,BLD[t].w,BLD[t].h);bl[t]=placeBuilding(t,0,s.tx,s.ty,true)} bl.keep=K();
 for(const t in bl){select([]);expect('tap the '+BLD[t].name,()=>select([bl[t].id]),'s_'+t)}
 const gob=G().ents.find(e=>e.type==='worker'&&e.owner===0), w=[0,1,2,3,4].map(i=>spawnUnit('warrior',0,K().x+60+i*14,K().y+90)), foe=spawnUnit('warrior',1,K().x+90,K().y+130);
 select([]);expect('pick a goblin',()=>select([gob.id]),'p_goblin'); expect('pick a warrior',()=>select([w[0].id]),'p_one'); expect('pick an army',()=>select(w.map(u=>u.id)),'p_army');
 got=[];sndTouch=-1e9;select([gob.id]);chk('a selection no finger made is silent',!got.length,got.join());
 select(w.map(u=>u.id)); expect('order a move',()=>command(mySel(),null,K().x+200,K().y+140),'step'); expect('order an attack',()=>command(mySel(),foe,foe.x,foe.y),'toarms');
 select([gob.id]); expect('send to the mine',()=>command(mySel(),G().ents.find(e=>e.kind==='mine'),0,0),'towork');
 P.ore=P.timber=0; expect('no money',()=>say(train(0,K(),'worker')),'purse'); P.ore=P.timber=900; K().queue.length=0; expect('money',()=>say(train(0,K(),'worker')),'queue');
 select([gob.id]); startPlace('farm'); {const s=DDWC.findSpot(0,2,2);ui.placing.tx=s.tx;ui.placing.ty=s.ty} expect('place a building',confirmPlace,'stake'); startPlace('farm'); ui.placing.tx=K().tx;ui.placing.ty=K().ty; expect('place it on the Keep',confirmPlace,'nope'); cancelPlace();
 ui.paused=false; cam.z=1; const see=(x,y)=>{centreOn(x,y);render()}, shot=(st,far)=>{see(foe.x,foe.y);G().fx.push({k:'shot',x0:foe.x,y0:foe.y,x1:foe.x+40,y1:foe.y,t:.2,d:.2,st,far,owner:1});render()};
 expect('a bow',()=>shot('marksman',true),['bow','tok']); expect('a mage',()=>shot('mage',true),'bolt'); expect('a tower',()=>shot('tower',true),['towershot','tok']); {let s=0;for(let i=0;i<40;i++){const g=heardNow(()=>shot('warrior',false));if(g.includes('sword'))s++;else if(!g.includes('ring'))s=-99} chk('a blow is mostly not a ring',s>=26,s+' of 40')}
 see(gob.x,gob.y); expect('a goblin is hit',()=>{gob.lastHit=G().time+.01;render()},'squeak'); see(bl.farm.x,bl.farm.y); expect('timber is hit',()=>{bl.farm.lastHit=G().time+.02;render()},'woodhit'); see(bl.keep.x,bl.keep.y); expect('stone is hit',()=>{bl.keep.lastHit=G().time+.02;render()},'stonehit');
 expect('a troop falls',()=>kill(foe),'fall'); see(bl.tower.x,bl.tower.y); expect('a building falls',()=>kill(bl.tower),'crumble'); expect('research done',()=>hooks.onEvent('research',bl.forge),'ready'); expect('a building is finished',()=>hooks.onEvent('built',bl.farm),'built');
 expect('base attacked',()=>{hornAt=-99;alarmSeen=-99;P.alarm={x:K().x,y:K().y,time:G().time,bld:true};alarmCheck()},'alarm'); {const g=heardNow(()=>{alarmSeen=-99;alarmCheck()});chk('the horn does not nag',!g.includes('alarm'),g.join())}
 {const i=G().terrain.findIndex(t=>t===TREE);G().terrain[i]=GRASS;G().treeVer++;see((i%MW)*32,((i/MW)|0)*32);expect('a tree falls',()=>fieldTick(1e9),'treefall')}
 ui.fog=true; {const u=spawnUnit('warrior',1,WW-40,40);updateVision();const g=heardNow(()=>kill(u));chk('a death out of sight is silent',!g.length,g.join())}
 expect('the Keep falls: defeat',()=>{kill(K());DDWC.fast(.2)},['keepfall','defeat']);
 RG.start({mode:'gauntlet',level:'easy',seed:5}); ui.started=true; ui.paused=false; const S=G().cards.side[0]; S.rally=2.5; heardNow(()=>hud()); expect('Rally gains a point',()=>{S.rally=3.1;hud()},'rally'); expect('Rally full',()=>{S.rally=10;hud()},'rally_full');
 const card=(k)=>{S.rally=10;S.hand[0]=k==='hero'?{k:'hero',slot:1816,num:1816,cls:'W',play:false}:{k};pgTry(0,PG.w*16,24*32)}; for(const k of ['goblins','warrior','marksman','mage','hero','post']) expect('card · '+k,()=>card(k),['card_down',CARD_IN[k]]); S.rally=0; S.hand[0]={k:'mage'}; expect('card refused',()=>pgTry(0,PG.w*16,24*32),'card_no');
 for(const k of ['fire','mend','frost']) expect('spell · '+k,()=>{card(k);render()},k); {const t=G().ents.find(e=>e.pg==='tower'&&e.owner===1);expect('a red tower falls',()=>kill(t),['crumble','cheer']);const m=G().ents.find(e=>e.pg==='tower'&&e.owner===0);expect('a blue tower falls',()=>kill(m),['crumble','groan'])}
 RG.start({mode:'warband',id:5,heroes:4}); ui.started=true; ui.paused=false; for(const [k,s] of [['shrine','shrine'],['prisoners','freed'],['chest','chest'],['camp','camp']]) expect('warband · '+k,()=>hooks.onEvent('wb',{k}),s);
 {const h=G().ents.find(e=>e.owner===0&&UNIT[e.type].cls==='warrior'&&UNIT[e.type].hero);h.abT=0;see(h.x,h.y);expect('war cry',()=>{wbPress(h.id);render()},'warcry');expect('your hero falls',()=>kill(h),'herofall')}
 SND.play=play; ui.started=false; mainMenu(); return out}"""
def t_sound(b, url, quick):
    """sound.js: what is made, what calls it, and its manners. Whether it sounds good only a person can say."""
    pg = Page(b, url); pg.p.set_default_timeout(5000); rows = []; ev = pg.ev; spec = {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 4242}
    def chk(n, ok, d=''): rows.append(('sound', n, bool(ok), '' if ok else str(d)[:300]))
    state = lambda: ev("(()=>{const c=SND.st.ctx;return {ctx:!!c,state:c&&c.state,timer:!!SND.st.timer}})()")
    pg.load(); chk('nothing before the first tap', not state()['ctx'], state()); pg.p.tap('#mHelp'); pg.p.wait_for_timeout(300); s = state(); chk('a tap wakes it', s['state'] == 'running' and s['timer'], s)
    pg.p.tap('#pBack'); pg.p.wait_for_function("SND.st.made>40", timeout=20000); chk('sounds are made in the background', ev("SND.st.worker&&SND.inUse().bytes>1e5"))
    pg.p.tap('#sMute'); pg.p.wait_for_timeout(400); s = state(); chk('muted: suspended, and no clock', s['state'] == 'suspended' and not s['timer'] and ev("SND.play('sword')===false"), s)
    pg.load(keep=True); pg.p.tap('#mHelp'); pg.p.wait_for_timeout(300); chk('muted stays muted, and makes nothing at all', not state()['ctx'] and ev("SFX.muted"), state()); pg.p.tap('#pBack'); pg.p.tap('#sMute'); pg.p.wait_for_timeout(400); chk('one tap brings it back', state()['state'] == 'running', state())
    ev("(Object.defineProperty(document,'hidden',{value:true,configurable:true}),document.dispatchEvent(new Event('visibilitychange')))"); pg.p.wait_for_timeout(300); s = state(); chk('hidden: suspended, and no clock', s['state'] == 'suspended' and not s['timer'], s); ev("(delete document.hidden,document.dispatchEvent(new Event('visibilitychange')))")
    # a crowd: two hundred blows at once are a few voices, and never the same one twice running
    pg.p.wait_for_function("SND.st.buf.has('sword_6b')&&SND.st.ctx.state==='running'", timeout=20000); r = ev("""(async()=>{const c=SND.st.ctx,f=c.createBufferSource.bind(c),seq=[];let max=0;c.createBufferSource=()=>{const s=f();setTimeout(()=>{for(const [k,b] of SND.st.buf)if(b===s.buffer&&k.startsWith('sword_'))seq.push(k)},0);return s};
      for(let i=0;i<200;i++){SND.play('sword');SND.play('bow');SND.play('tok');SND.play('bolt');SND.play('fall');max=Math.max(max,SND.inUse().voices);if(i%4===0)await new Promise(r=>setTimeout(r,10))}delete c.createBufferSource;return {max,n:seq.length,twice:seq.filter((k,i)=>i&&k===seq[i-1]).length}})()""")
    chk('a thousand blows in half a second are at most 16 voices', 3 <= r['max'] <= 16, r); chk('the same blow is never heard twice running', r['n'] > 3 and r['twice'] == 0, r)
    # the match does not know: drawn and heard, or silent, it is the same match
    pg.load(); ev("(s)=>RG.start(s)", spec); U = ev("RG.drive(420)")
    pg.load(); pg.p.tap('#mHelp'); pg.p.wait_for_timeout(1500); ev("(s)=>RG.start(s)", spec)
    B = ev("(()=>{ui.fog=false;ui.started=true;while(!DDWC.G.over&&DDWC.G.time<420-1e-6){RG.step();DDWC.fast(1);ui.paused=false;render();hud();hearPlace();ui.paused=true}return RG.summary()})()")
    chk('a match drawn and heard ends as the silent one', B['t'] == U['t'] and B['units'] == U['units'] and B['end'] == U['end'], f'{B} vs {U}'); chk('and it was heard', ev("Object.values(SND.st.count).reduce((a,b)=>a+b,0)") > 5, ev("SND.st.count"))
    # volumes and choices are kept
    pg.load(); pg.p.tap('#sPage'); ev("(()=>{const r=document.querySelector('[data-vol=music]');r.value=25;r.oninput();document.querySelector('[data-g=goblin][data-c=b]').click()})()"); pg.load(keep=True); pg.p.tap('#sPage')
    chk('volumes and choices are kept', ev("document.querySelector('[data-vol=music]').value==='25'&&document.querySelector('[data-g=goblin][data-c=b]').getAttribute('aria-pressed')==='true'&&/music 25.*goblin B/.test(document.getElementById('snLine').textContent)"), ev("document.getElementById('snLine').textContent"))
    for d in ev("Object.keys(DEMOS)"):
        ev(f"document.querySelector('[data-demo={d}]').click()"); pg.p.wait_for_timeout(250); chk('scene · ' + d, ev("!!ui.demo")); ev(f"document.querySelector('[data-demo={d}]').click()"); chk('scene stops · ' + d, not ev("!!ui.demo"))
    pg.load(); rows += [('sound', n, ok, d) for n, ok, d in ev(SOUND_JS)]
    pg.errors.clear(); pg.p.route('**/sound.js', lambda r: r.abort()); pg.load(); ev("(s)=>{RG.start(s);RG.drive(60);ui.paused=false;render();hud();hearPlace();ui.paused=true;kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner===0));DDWC.fast(.1)}", spec)
    left = [e for e in pg.errors if 'sound.js' not in e]; chk('without sound.js the game plays on in silence', not left and ev("SND===null&&DDWC.G.over!==null"), left); pg.errors.clear()
    rows += extra_rows(pg, 'sound'); pg.close(); return rows, None

CLARITY_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,hint=()=>{hintTick();const h=document.getElementById('hint');return h.style.display==='none'?'':h.dataset.id};
 // hints: timber when nobody is on the trees; the attack with enough troops; each level its own, quiet once the level is won
 localStorage.removeItem('ddwc.campaign'); ui.hintsOff=false; RG.start({mode:'campaign',n:1}); let k=G().ents.find(e=>e.type==='keep'&&e.owner===0), seen=[];
 while(G().time<60){if(!k.queue.length)train(0,k,'worker');DDWC.fast(1);const h=hint();if(!seen.includes(h))seen.push(h)}
 chk('hint · timber when nobody is on the trees',seen.includes('timber'),seen.join(','));
 for(const w of G().ents.filter(e=>e.owner===0&&e.type==='worker').slice(0,2)) DDWC.gatherTimberNear(w); chk('hint · timber goes once two goblins are on the trees',hint()!=='timber',hint());
 for(const [t,w] of [['farm',2],['training',3]]){const f=DDWC.findSpot(0,w,w);placeBuilding(t,0,f.tx,f.ty,true)}
 for(let i=0;i<HINT_ARMY1;i++) spawnUnit('warrior',0,k.x+80+i*12,k.y+110); chk('hint · attack at '+HINT_ARMY1+' troops on level 1',hint()==='attack',hint()+' at '+G().time);
 for(let n=1;n<=CAMPAIGN.length;n++){const own=HINTS.filter(H=>H.level===n);chk('hint · level '+n+' has its own',own.length>=1&&(n===1||own.length<=2),own.length);
   const got=new Set(),txt=[];RG.start({mode:'campaign',n});for(let t=20;t<=(n===1?300:660)&&!G().over;t+=5){RG.drive(t);const h=hint();if(h){got.add(h);txt.push(document.getElementById('hint').textContent)}}
   chk('hint · level '+n+' shows at least one of its own, and no other level’s',got.size>0&&[...got].every(id=>own.some(H=>H.id===id))&&!txt.some(t=>/undefined|NaN|Infinity|\{/.test(t)),[...got].join()+' '+txt.find(t=>/undefined|NaN|Infinity|\{/.test(t)))}
 campSave({won:[1],bonus:[],lost:{}});RG.start({mode:'campaign',n:1});DDWC.fast(30);chk('hint · none on a level already won',hint()==='',hint());
 ui.hintsOff=true; hintTick();
 // the win before the hero comes names him; a defeat gives one line of advice
 RG.start({mode:'campaign',n:LEAD_FROM-1});RG.drive(5);keepsOf(1).slice().forEach(e=>kill(e));DDWC.fast(0.1);
 chk('level '+(LEAD_FROM-1)+' won · what comes next',/hero/.test((document.querySelector('.rnext')||{}).textContent),'no line');
 for(const [m,s] of [['level',{mode:'campaign',n:3}],['td',{mode:'bonus',i:1}]]){localStorage.removeItem('ddwc.campaign');RG.start(s);RG.drive(5);kill(G().ents.find(e=>e.type==='keep'&&e.owner===0));DDWC.fast(0.1);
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
 has('waves',['easy','normal'].map(l=>TD_LEVEL[l].waves).join(', ')+' or '+TD_LEVEL.hard.waves+' waves, or Siege: '+TD_LEVEL.siege.waves+' far bigger waves');has('endless','Endless has no last wave: it starts as Hard does and grows until your Keep falls, and your best is kept on this device');has('missions',WB_MISSIONS.length+' missions');has('health decides','more building health wins');for(const L of LADDER)for(const k of ladderTwists(ladderRules(L,{})))has('twist '+k+' ('+L.name+')',twistText(k,1,ladderRules(L,{})).replace(/\s+/g,' '));for(const b of BONUS)has('bonus '+b.name,b.name);
 chk('help · nothing undefined',!/undefined|NaN|\[object/.test(H),'');
 deckPage({id:1});chk('deck page · the goal',[...document.querySelectorAll('.lline')].some(p=>p.textContent==='Goal: Have more buildings standing at 3:00. Fell the Keep to win at once.'),[...document.querySelectorAll('.lline')].map(p=>p.textContent).join(' | '));
 mainMenu();return out}"""
TOUR_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,$=id=>document.getElementById(id),raw=()=>JSON.parse(localStorage.getItem('ddwc.campaign')||'null');
 const text=()=>$('ovCard').innerText.replace(/\s+/g,' '), wipe=()=>{for(const k of ['ddwc.campaign','ddwc.ladder','ddwc.warband'])localStorage.removeItem(k)};
 const end=(i,won)=>{const B=BONUS[i];RG.start({mode:'bonus',i});RG.drive(3);
   if(B.game==='cards') pgEnd(won?0:1,'keep'); else if(B.game==='band') won?kill(G().ents.find(e=>e.type==='keep'&&e.owner===1)):G().ents.filter(e=>e.owner===0&&e.kind==='unit').forEach(e=>kill(e));
   else if(won) win(0); else kill(G().ents.find(e=>e.type==='keep'&&e.owner===0)); DDWC.fast(1)};
 function win(w){G().over={winner:w};hooks.onEvent('over',G().over)}
 // old progress: twelve levels to twenty
 for(const [old,bonus,to,bon] of [[3,[3],6,'gate'],[6,[3,6],11,'gate,gauntlet'],[12,[3,6,9,12],20,'gate,gauntlet']]){
   localStorage.setItem('ddwc.campaign',JSON.stringify({won:Array.from({length:old},(_,i)=>i+1),bonus}));const p=campLoad();
   chk('old progress · '+old+' wins become '+to,p.won.length===to&&Math.max(...p.won)===to&&p.bonus.slice().sort().join()===bon.split(',').sort().join(),JSON.stringify(p));
   mainMenu();chk('old progress · '+old+' wins, the menu',text().includes('Campaign '+to+'/'+CAMPAIGN.length),text());
   levelSelect();chk('old progress · '+old+' wins, the page',to===20?text().includes('Every level is won'):document.querySelector('.nextup').dataset.n===String(to+1),text().slice(0,200))}
 // a bonus opens after its level and not before
 for(let i=0;i<BONUS.length;i++){const B=BONUS[i],upto=n=>campSave({won:Array.from({length:n},(_,k)=>k+1),bonus:[],lost:{}});
   upto(B.after-1);chk('bonus '+B.id+' · shut before level '+B.after,!bonusOpen(campLoad(),B),'');upto(B.after);chk('bonus '+B.id+' · open after level '+B.after,bonusOpen(campLoad(),B),'');
   ui.cFold=CHAPTERS.map(()=>true);levelSelect();document.querySelector('.lvl[data-b="'+i+'"]').click();const c=text();chk('bonus '+B.id+' · its card',c.includes(B.what)&&(!B.job||c.includes(B.job))&&!/undefined|NaN/.test(c),c);ui.cFold=null}
 chk('bonuses · the hero’s job is said once per kind of hero',BONUS.filter(B=>B.job).length===2,'');
 // the door at the end: once won, or lost twice; its numbers are the tables', its buttons go where they say
 const say={gauntlet:()=>(LADDER.length-1)+' more levels in '+PG_NAME+', and '+(SECRETS.length-ladderLoad().found.length)+' secrets',gate:()=>[10,15].join(', ')+' or '+TD_LEVEL.hard.waves+' waves, Siege or Endless',warband:()=>'Five more missions',kindler:()=>(LADDER.length-1)+' more levels in '+PG_NAME,court:()=>'The Endless Climb'};
 const there={gauntlet:()=>!!document.querySelector('[data-lad]'),gate:()=>ui.mode==='td'&&!!$('go2'),warband:()=>!!document.querySelector('[data-wb]'),kindler:()=>!!document.querySelector('[data-lad]'),court:()=>!!document.querySelector('[data-lad]')||!!document.querySelector('[data-floor]')};
 for(let i=0;i<BONUS.length;i++){const B=BONUS[i];wipe();
   end(i,true);const d=document.querySelector('.rdoor');let t=d&&d.textContent;chk('door '+B.id+' · won, with its numbers',t&&t.toLowerCase().includes(say[B.id]().toLowerCase()),t+' / '+say[B.id]());
   chk('door '+B.id+' · the bonus is marked won',raw()&&raw().bonus.includes(B.id),JSON.stringify(raw()));$('cSel').click();chk('door '+B.id+' · Campaign goes to the campaign',!!document.querySelector('.lvl[data-n]')&&ui.tour==null,'');
   end(i,true);$('cDoor').click();chk('door '+B.id+' · its button goes there',there[B.id](),text().slice(0,120));
   wipe();end(i,false);chk('door '+B.id+' · not after one loss',!document.querySelector('.rdoor')&&!!$('cAgain'),'');end(i,false);chk('door '+B.id+' · after the second loss',!!document.querySelector('.rdoor')&&!!$('cAgain')&&!campLoad().bonus.length,'')}
 wipe();end(0,true);chk('the Gauntlet bonus counts on the ladder',ladderLoad().won.includes(1),'');end(2,true);chk('the Warband bonus counts as its first mission',wbLoad().won.includes(1),'');
 localStorage.setItem('ddwc.ladder',JSON.stringify({won:Array.from({length:16},(_,i)=>i+1),found:[],streak:null,stuck:null}));end(4,true);chk('door stand · the climb is open',/how high can you go/.test(document.querySelector('.rdoor').textContent),'');$('cDoor').click();chk('door stand · to the climb',!!document.querySelector('[data-floor]'),text().slice(0,90));
 // one block of progress, from the tables; the community's burn only when it is a number
 wipe();campSave({won:[1,2,3,4],bonus:[],lost:{}});localStorage.setItem('ddwc.ladder',JSON.stringify({won:Array.from({length:16},(_,i)=>i+1),found:['mirror','den','fog'],streak:null,stuck:null,climb:12}));mainMenu();
 for(const w of ['Campaign 4/'+CAMPAIGN.length,'Gauntlet 16/'+LADDER.length,'Warband 0/'+WB_MISSIONS.length,'Secrets '+ladderLoad().found.length+'/'+SECRETS.length,'Climb floor 12']) chk('menu · '+w,text().includes(w),text());
 ui.shopTotal=null;burnLine();chk('menu · no burn line without a number',!/burned/.test(text()),'');ui.shopTotal=98765.4;burnLine();chk('menu · the burn line',/98[,.\s]?765 Gold burned by all players/.test(text()),text());ui.shopTotal=null;
 // several red Keeps: the match ends with the last one
 for(const L of CAMPAIGN){const n=CAMPAIGN.indexOf(L)+1;if(!L.keeps)continue;RG.start({mode:'campaign',n});RG.drive(2);const ks=keepsOf(1).slice();ks.forEach((x,i)=>{if(i<ks.length-1){kill(x);DDWC.fast(.2)}});const mid=!G().over;kill(ks[ks.length-1]);DDWC.fast(.2);chk('level '+n+' · all '+ks.length+' Keeps must fall',mid&&G().over&&G().over.winner===0,'')}
 // free play is as it was: none of the campaign's fields in it
 RG.start({mode:'skirmish',map:'divide',size:'small',level:'hard',seed:5});RG.drive(300);chk('skirmish · nothing of the campaign in it',!('tour' in G())&&G().ai.L===AI_LEVEL.hard&&!G().ents.some(e=>'raid' in e||e.order&&e.order.post),'');
 wipe();mainMenu();return out}"""
def t_tour(b, url, quick):
    """The campaign as the tour of the four modes: progress, doors, menu."""
    pg = Page(b, url); pg.load(); rows = [('the tour', n, ok, d) for n, ok, d in pg.ev(TOUR_JS)]
    if not quick:                                          # red comes when the card says it does: also through a forest, and past a second Keep
        for n in pg.ev("CAMPAIGN.map((L,i)=>i+1).filter(n=>CAMPAIGN[n-1].red.first<1e6)"):
            t, f = pg.ev("(n)=>{RG.start({mode:'campaign',n});const G=DDWC.G,f=G.ai.L.first;while(!DDWC.G.over&&!(G.ai.sent>0)&&G.time<f+240)MAPS[G.map].sealed?RG.drive(G.time+1):DDWC.fast(1);return [G.ai.sent>0?G.time:null,f]}", n)
            rows.append(('the tour', f'level {n} · the first attack sets out when the card says', t is not None and t <= f + 60 or n in pg.ev("CAMPAIGN.map((L,i)=>MAPS[L.map].sealed?i+1:0)") and t is not None, f'said {f}, came {t}'))
    rows += extra_rows(pg, 'the tour'); pg.close(); return rows, None

FAVOUR_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,b=document.getElementById('bFav'),text=()=>b.innerText.replace(/\s+/g,' '),off=()=>b.getAttribute('aria-disabled')==='true',
 count=f=>G().ents.filter(e=>!e.dead&&f(e)).length, army=()=>count(e=>e.kind==='unit'&&e.owner===0&&e.type!=='worker'), F=()=>RG.fingerprint(G());
 const specs={campaign:{mode:'campaign',n:3},skirmish:{mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5},gauntlet:{mode:'ladder',id:3,seed:5},warband:{mode:'warband',id:5,heroes:4}};
 let calls=0; ui.supplySpent=n=>{calls+=n;ui.supplies.stock-=n};
 const fell=()=>{kill(G().byId.get(G().wb.band[1].id));DDWC.fast(1)}, begin=(k,stock)=>{ui.supplies.stock=stock;RG.start(specs[k]);RG.drive(30);if(k==='warband')fell();calls=0;hud()};
 for(const k in specs){
   begin(k,0);let f=F();chk(k+' · nothing to spend: grey, and says where favours come from',off()&&/Heroes & shop/.test(text())&&b.getBoundingClientRect().width>=44&&b.getBoundingClientRect().height>=44,text());
   b.click();chk(k+' · nothing to spend: a tap changes nothing',F()===f&&calls===0,calls);
   begin(k,3);chk(k+' · one to spend: ready',!off()&&/Favour 3/.test(text()),text());
   const a=army(), C=G().cards, hand=C&&C.side[0].hand.slice(), all=C&&[...C.side[0].hand,...C.side[0].queue].map(c=>c.k).sort().join(), heroes=G().wb&&G().wb.band.filter(h=>G().byId.get(h.id)).length;
   b.click();
   if(C) chk(k+' · a new hand from the same deck',C.side[0].hand.every(c=>!hand.includes(c))&&[...C.side[0].hand,...C.side[0].queue].map(c=>c.k).sort().join()===all,'');
   else if(heroes) chk(k+' · a hero stands again, with his number',G().wb.band.filter(h=>G().byId.get(h.id)).length===heroes+1&&G().wb.band.every(h=>{const u=G().byId.get(h.id);return u&&u.heroSlot===h.slot}),'');
   else chk(k+' · troops at the Keep',army()===a+favourTroops(),a+' then '+army());
   chk(k+' · supplySpent once, with 1',calls===1&&ui.supplies.stock===2,calls);
   if(k==='warband')fell(); f=F();hud();chk(k+' · one a match',off()&&/Used/.test(text()),text());b.click();favour();chk(k+' · a second one does nothing',F()===f&&calls===1&&G().favours===1,calls)}
 delete ui.supplySpent;begin('campaign',2);b.click();chk('without supplySpent the count still goes down',ui.supplies.stock===1,ui.supplies.stock);
 ui.supplies.stock=1;RG.start(specs.warband);RG.drive(5);hud();chk('warband · nobody has fallen: grey',off()&&/Revive/.test(text()),text());const f0=F();b.click();chk('warband · nobody has fallen: a tap spends nothing',F()===f0&&ui.supplies.stock===1,'');
 {const u=G().byId.get(G().wb.band[0].id);u.hp=u.maxHp*.3;hud();const t=text();b.click();chk('warband · a badly hurt hero is healed',/Heal/.test(t)&&u.hp===u.maxHp&&ui.supplies.stock===0,t)}
 // tower defence: the favour is the supply tower, as before
 ui.supplies.stock=0;ui.supplies.towers=2;let tw=0;ui.towerSpent=n=>tw+=n;RG.start({mode:'td',waves:10,seed:5});DDWC.fast(2);hud();chk('tower defence · supply towers',!off()&&/2/.test(text()),text());
 b.click();chk('tower defence · a tap starts placing one',ui.placing&&ui.placing.type==='tower','');cancelPlace();for(let i=0;i<2;i++){const k=G().ents.find(e=>e.type==='keep'&&e.owner===0);out:for(let y=k.ty-6;y<k.ty+9;y++)for(let x=k.tx-6;x<k.tx+9;x++)if(canPlace('tower',x,y)){build(0,'tower',x,y,[]);break out}}hud();chk('tower defence · both used, each reported once',off()&&/Used/.test(text())&&tw===2,text()+' '+tw);
 delete ui.towerSpent;ui.supplies={towers:0,heroSlots:1};hud();RG.start(specs.campaign);RG.drive(5);hud();chk('a shop that knows no stock counts as none',off()&&/Heroes & shop/.test(text()),text());
 ui.supplies={towers:0,heroSlots:1,stock:0};mainMenu();return out}"""
def t_favours(b, url, quick):
    """Favours (supplies): what one does in each mode, the limit, and the line to the shop's side."""
    pg = Page(b, url); pg.load(); rows = [('favours', n, ok, d) for n, ok, d in pg.ev(FAVOUR_JS)]
    rows += extra_rows(pg, 'favours'); pg.close(); return rows, None

WIND_JS = r"""async()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,$=id=>document.getElementById(id),F=()=>RG.fingerprint(G()),rest=()=>new Promise(r=>setTimeout(r,0));
 const store=()=>JSON.stringify(['ddwc.campaign','ddwc.ladder','ddwc.warband'].map(k=>localStorage.getItem(k))), card=()=>$('ovCard').innerText.replace(/\s+/g,' ').trim(), wipe=()=>['ddwc.campaign','ddwc.ladder','ddwc.warband'].forEach(k=>localStorage.removeItem(k));
 const lose=()=>{if(G().cards) pgEnd(1,'extra'); else G().ents.filter(e=>e.owner===0&&(G().wb?e.kind==='unit':e.type==='keep')).forEach(e=>kill(e)); DDWC.fast(1)};
 const specs={campaign:{mode:'campaign',n:8},skirmish:{mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5},'tower defence':{mode:'td',waves:10,seed:5},gauntlet:{mode:'ladder',id:3,seed:5},climb:{mode:'ladder',id:'climb-1',seed:5},warband:{mode:'warband',id:5,heroes:4},'bonus gauntlet':{mode:'bonus',i:0},'bonus tower defence':{mode:'bonus',i:1},'bonus warband':{mode:'bonus',i:2}};
 for(const k in specs){wipe();ui.continueBuy=null;RG.start(specs[k]);RG.drive(k==='tower defence'?150:20);const s0=store();lose();await new Promise(r=>setTimeout(r,120));      // a frame first: drawing marks the puffs it has drawn
  
   const b=()=>$('cWind');chk(k+' · no wallet: says so',b()&&b().textContent==='Second wind needs a wallet',b()&&b().textContent);
   const c0=card(),f0=F();b().click();const shop=!!$('wallet');$('pBack').click();chk(k+' · no wallet: opens Heroes & shop, and Back comes back to the lost match',shop&&card()===c0&&F()===f0,card().slice(0,80));
   const asked=[];let res,rej;ui.continueBuy=n=>{asked.push(n);return new Promise((a,z)=>{res=a;rej=z})};windLabel();chk(k+' · the first costs 1',b().textContent==='Second wind · 1 Gold',b().textContent);
   const c1=card(),s1=store();b().click();b().click();await rest();chk(k+' · pending: it waits, and a second tap does nothing',asked.length===1&&/Waiting/.test(b().textContent)&&[...document.querySelectorAll('.rbtns button')].every(x=>x.disabled)&&G().over,asked.join());
   res(false);await rest();chk(k+' · false: nothing was spent, and the card is as it was',card()===c1.replace('1 Gold','1 Gold Nothing was spent.')&&[...document.querySelectorAll('.rbtns button')].every(x=>!x.disabled)&&F()===f0&&store()===s1,card());
   b().click();rej(new Error('x'));await rest();chk(k+' · no answer: it says so, and nothing goes on',/No answer from the wallet/.test(card())&&G().over,'');
   b().click();res('yes');await rest();chk(k+' · anything but true is a no',G().over&&/Nothing was spent/.test(card()),'');
   b().click();res(true);await rest();const up=G().wb?G().ents.some(e=>e.owner===0&&e.kind==='unit'&&UNIT[e.type].hero):G().ents.some(e=>e.type==='keep'&&e.owner===0);
   chk(k+' · true: the match goes on',!G().over&&up&&G().winds===1&&$('ov').style.display==='none'&&!!saveRead(),'');
   chk(k+' · the defeat is taken back',store()===s0||k==='climb'&&ladderLoad().winds===1&&ladderLoad().on===1,s0+' '+store());
   ui.paused=true;asked.length=0;for(let i=0;i<5;i++){DDWC.fast(k.includes('tower')?20:3);if(G().over)hideCard();else lose();if(!b())break;b().click();res(true);await rest();ui.paused=true}
   chk(k+' · it doubles, five at most',asked.join()==='2,4,8,16'&&G().over&&!b(),asked.join())}
 // a win and a draw offer none
 RG.start(specs.gauntlet);RG.drive(5);pgEnd(0,'keep');chk('a win offers none',!$('cWind'),'');RG.start(specs.gauntlet);RG.drive(5);pgEnd(-1,'health');chk('a draw offers none',!$('cWind'),'');
 // the shop's quiet line: after the second defeat on the same level, if there is one
 wipe();const L=()=>{RG.start(specs.campaign);RG.drive(5);lose();return (document.querySelector('.rshop')||{}).textContent};
 delete ui.shopHint;L();chk('two defeats, no line without shopHint',!L(),'');wipe();ui.shopHint=()=>'A <b>line</b>';chk('one defeat, no line',!L(),'');chk('two defeats, the shop’s line, as text',L()==='A <b>line</b>',L());delete ui.shopHint;
 // the Climb's unbroken run
 wipe();localStorage.setItem('ddwc.ladder',JSON.stringify({won:Array.from({length:16},(_,i)=>i+1),found:[],streak:null,stuck:null,climb:20}));
 const P=()=>ladderLoad(), floor=n=>{RG.start({mode:'ladder',id:'climb-'+n,seed:1});RG.drive(3)}, w=n=>{floor(n);pgEnd(0,'keep')}, st=()=>P().climb+'/'+P().run;
 chk('climb · old progress starts without a run',st()==='20/0',st());w(21);w(22);w(23);chk('climb · three floors in a row',st()==='23/3'&&/unbroken 3/.test(card()),st()+card());
 w(10);floor(10);pgEnd(1,'keep');chk('climb · a floor behind you changes nothing, won or lost',st()==='23/3',st());
 let buy;const cost=[];ui.continueBuy=n=>{cost.push(n);return Promise.resolve(true)};floor(24);pgEnd(1,'keep');chk('climb · a lost floor ends the run, not the best',st()==='23/0'&&/unbroken 3 ends here/.test(card()),st()+card());
 $('cWind').click();await rest();ui.paused=true;chk('climb · a second wind keeps it',st()==='23/3'&&!G().over,st());pgEnd(0,'keep');chk('climb · and it goes on',st()==='24/4',st());
 floor(25);pgEnd(1,'keep');$('cWind').click();await rest();ui.paused=true;pgEnd(0,'keep');chk('climb · the price runs on through the run',cost.join()==='1,2'&&st()==='25/5',cost.join()+' '+st());
 climbPage();chk('climb · shown beside the best floor',/floor 25 · unbroken 5/.test(card()),card().slice(0,200));mainMenu();chk('climb · and on the menu',/floor 25 · unbroken 5/.test(card()),card());
 floor(26);pgEnd(1,'keep');$('go').click();ui.paused=true;pgEnd(0,'keep');chk('climb · a free retry: the run begins again',st()==='26/1'&&P().winds===0,st());
 w(27);floor(28);ui.started=true;saveNow();ui.started=false;chk('climb · a floor saved and left waiting keeps the run',climbLeft().run===2,st());saveClear();chk('climb · a floor abandoned ends it',climbLeft().run===0&&P().climb===27,st());
 localStorage.setItem('ddwc.ladder',JSON.stringify({won:[],found:[],climb:3,run:-4,winds:'x',on:1.5}));chk('climb · nonsense in the run is dropped',P().run===0&&P().winds===0&&P().on===0,'');
 ui.continueBuy=null;wipe();mainMenu();return out}"""
def t_wind(b, url, quick):
    """The second wind: the button in all its states, what comes back, the price, the Climb's unbroken run."""
    pg = Page(b, url); pg.load(); rows = [('second wind', n, ok, d) for n, ok, d in pg.ev(WIND_JS)]
    rows += extra_rows(pg, 'second wind'); pg.close(); return rows, None

SHARE_JS = r"""async()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,$=id=>document.getElementById(id),rest=ms=>new Promise(r=>setTimeout(r,ms||0));
 const wipe=()=>['ddwc.campaign','ddwc.ladder','ddwc.warband'].forEach(k=>localStorage.removeItem(k)), LAD=o=>localStorage.setItem('ddwc.ladder',JSON.stringify({won:Array.from({length:22},(_,i)=>i+1),found:SECRETS.slice(0,7).map(S=>S.id),streak:null,stuck:null,climb:0,...o}));
 const lose=()=>{if(G().cards)pgEnd(1,'extra');else G().ents.filter(e=>e.owner===0&&(G().wb?e.kind==='unit':e.type==='keep')).forEach(e=>kill(e));DDWC.fast(1)}, win=()=>{if(G().cards)pgEnd(0,'keep');else if(G().td){G().over={winner:0};hooks.onEvent('over',G().over)}else keepsOf(1).slice().forEach(e=>kill(e));DDWC.fast(.2)};
 const play=(spec,t,end)=>{RG.start(spec);RG.drive(t);end();return shareFacts()};
 ui.shopMine=ui.shopTotal=null;ui.wallet='HyfkKYNotAWalletForThePictureXXXXXXXXXXUFGL';wipe();let F;
 // the brag line of each mode, with its numbers from the tables
 F=play({mode:'campaign',n:14},20,win);chk('campaign win',F.out==='Victory'&&F.brag==='Level 14 of '+CAMPAIGN.length&&F.name===CAMPAIGN[13].name&&/Campaign/.test(F.where),JSON.stringify(F));
 chk('no Gold known: no Gold line',F.mine===''&&F.all==='','');
 F=play({mode:'campaign',n:8},20,lose);chk('campaign defeat reads as one',F.out==='Defeat'&&!F.won&&F.brag==='Level 8 of '+CAMPAIGN.length,JSON.stringify(F));
 LAD();F=play({mode:'ladder',id:23,seed:5},20,win);chk('ladder level, and the secrets found',F.brag==='Level 23 of '+LADDER.length&&F.name===LADDER[22].name&&F.nums.some(([v,l])=>l==='Secrets found'&&v===ladderLoad().found.length+' of '+SECRETS.length),JSON.stringify(F));
 F=play({mode:'ladder',id:SECRETS[0].id,seed:5},10,win);chk('a hidden level',F.brag==='A secret level'&&F.name===SECRETS[0].name,JSON.stringify(F));
 F=play({mode:'gauntlet',level:'hard',seed:5},10,win);chk('a quick match',/^Won 3 – 3$/.test(F.brag)&&F.name==='Quick match',JSON.stringify(F));
 LAD({climb:22,run:8,winds:2});F=play({mode:'ladder',id:'climb-23',seed:1},10,win);chk('the Climb, its unbroken run and the second winds in it',F.brag==='Floor 23 · unbroken 9'&&/With 2 second winds in this run/.test(F.marks),JSON.stringify(F));
 LAD({climb:22,run:8});F=play({mode:'ladder',id:'climb-23',seed:1},10,lose);chk('the Climb, a floor lost',F.brag==='Floor 23'&&F.out==='Defeat'&&F.nums.some(x=>x[0]==='Floor 22'),JSON.stringify(F));
 F=play({mode:'warband',id:4,heroes:3},20,win);chk('the Warband',F.brag==='Mission 4 of '+WB_MISSIONS.length&&F.name===WB_MISSIONS[3].name&&F.lead,JSON.stringify(F));
 F=play({mode:'td',waves:20,seed:5},5,win);chk('tower defence held',F.brag==='20 of 20 waves held',JSON.stringify(F));F=play({mode:'td',level:'siege',waves:20,seed:5},5,win);chk('siege held',F.brag==='20 of 20 waves held'&&/The Road · Siege$/.test(F.where),JSON.stringify(F));F=play({mode:'td',waves:10,seed:5},90,lose);chk('tower defence lost',/^\d of 10 waves held$/.test(F.brag)&&F.out==='Defeat',JSON.stringify(F));
 F=play({mode:'bonus',i:1},5,win);chk('a campaign bonus',/Campaign bonus/.test(F.where)&&F.name===BONUS[1].name,JSON.stringify(F));
 F=play({mode:'skirmish',map:'crags',size:'small',level:'hard',seed:5},61,win);chk('skirmish',/^Won in 1:0\d$/.test(F.brag)&&/Hard enemy/.test(F.where),JSON.stringify(F));
 // honest marks
 RG.start({mode:'campaign',n:3});RG.drive(10);G().favours=1;lose();secondWind();win();F=shareFacts();chk('a second wind and a Favour are said',F.marks==='With 1 second wind and 1 '+FAVOUR.name,F.marks);
 ui.supplies.towers=3;RG.start({mode:'td',waves:10,seed:5});ui.supplies.towers=0;G().freeTowers=1;win();chk('supply towers count as Favours',shareFacts().marks==='With 2 '+FAVOUR.many,shareFacts().marks);
 // Gold: two numbers, and never a wallet's address
 ui.shopMine=1284.9;ui.shopTotal=98213.4;F=play({mode:'campaign',n:5},10,win);chk('the Gold lines',F.mine==='1,284 Gold burned'&&F.all==='98,213 Gold burned by all players',F.mine+' '+F.all);ui.shopMine=0;chk('none burned: no line of one’s own',shareFacts().mine===''&&shareFacts().all!=='','');
 chk('no wallet address in it',!JSON.stringify(F).includes(ui.wallet.slice(0,4))&&!JSON.stringify(F).includes(ui.wallet.slice(-4)),'');
 // the picture: its size, the hero's pixels sharp
 await shareArt();const cv=shareDraw(F),c=cv.getContext('2d'),d=c.getImageData(128,642,260,260).data;let sharp=0,n=0;for(let y=0;y<26;y++)for(let x=0;x<26;x++){const at=(X,Y)=>{const i=(Y*260+X)*4;return d[i]+','+d[i+1]+','+d[i+2]};n++;if(at(x*10+1,y*10+1)===at(x*10+8,y*10+8))sharp++}
 chk('the picture is 1080 by 1350',cv.width===1080&&cv.height===1350,cv.width+'x'+cv.height);chk('the portrait’s pixels are sharp',sharp===n&&new Set(Array.from({length:26},(_,x)=>d[(130*260+x*10+5)*4])).size>2,sharp+' of '+n);
 // sharing: a device that takes the picture
 const b=()=>$('rShare'), files=[]; let how='ok';
 const stub=(share,can)=>{Object.defineProperty(navigator,'canShare',{value:can,configurable:true});Object.defineProperty(navigator,'share',{value:share,configurable:true})};
 const tapShare=async()=>{b().click();for(let i=0;i<60&&(b()&&b().disabled);i++)await rest(50)};
 stub(async o=>{files.push(o);if(how!=='ok')throw Object.assign(new Error('x'),{name:how})},o=>!!(o.files&&o.files.length));
 b().click();b().click();for(let i=0;i<60&&b().disabled;i++)await rest(50);const f=files[0]&&files[0].files[0];chk('share: one PNG, once, and nothing else with it',files.length===1&&f&&f.type==='image/png'&&f.size>50000&&/^DDWC .*\.png$/.test(f.name)&&Object.keys(files[0]).join()==='files'&&!$('share'),files.length+' '+(f&&f.name+f.size));
 how='AbortError';await tapShare();chk('share: closed by the player, back on the card',!$('share')&&!b().disabled,'');
 how='NotAllowedError';await tapShare();chk('share: refused, the picture is shown instead',!!$('share'),'');$('shClose').click();
 stub(undefined,undefined);await tapShare();const im=document.querySelector('#share img');chk('no share: the picture itself',im&&im.complete&&im.naturalWidth===1080||im&&await im.decode().then(()=>im.naturalWidth===1080),'');
 const touch=!matchMedia('(hover:hover) and (pointer:fine)').matches;chk(touch?'touch: hold to save':'mouse: a download',touch?/Hold the picture to save it/.test($('share').innerText)&&!$('shSave'):$('shSave')&&$('shSave').download.endsWith('.png')&&$('shSave').href.startsWith('blob:'),$('share').innerText);
 $('shClose').click();chk('closed, the card is back',!$('share')&&!$('ovCard').inert,'');
 const tb=HTMLCanvasElement.prototype.toBlob;HTMLCanvasElement.prototype.toBlob=()=>{throw new Error('tainted')};await tapShare();chk('a picture that cannot be read back is still shown',!!document.querySelector('#share canvas'),'');HTMLCanvasElement.prototype.toBlob=tb;
 $('cMain')?$('cMain').click():mainMenu();chk('leaving the card closes it',!$('share'),'');ui.shopMine=ui.shopTotal=null;ui.wallet='';wipe();mainMenu();return out}"""
def t_share(b, url, quick):
    """The share picture: what it says in each mode, how it looks, and every way it can reach the player."""
    rows = []
    for mouse in (False, True):
        pg = Page(b, url)
        if mouse: pg.ctx.close(); pg.ctx = b.new_context(viewport={'width': 1180, 'height': 820}); pg.p = pg.ctx.new_page(); pg.p.on('pageerror', lambda e: pg.errors.append(str(e))); pg.p.on('request', lambda r: pg.outside.append(r.url) if not r.url.startswith(('file:', 'data:', 'blob:')) else None)
        pg.load(); rows += [('share', n + (' · mouse' if mouse else ''), ok, d) for n, ok, d in pg.ev(SHARE_JS) if not mouse or 'mouse' in n or 'share' in n or 'picture' in n]
        rows += extra_rows(pg, 'share'); pg.close()
    return rows, None

DAILY_JS = r"""async()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':String(d||'')]),G=()=>DDWC.G,$=id=>document.getElementById(id),rest=()=>new Promise(r=>setTimeout(r,0)),D0=20811,real=Date.now;
 const at=(d,h)=>{Date.now=()=>d*864e5+(h==null?12:h)*36e5}, raw=()=>localStorage.getItem('ddwc.daily'), card=()=>$('ovCard').innerText.replace(/\s+/g,' ').trim(), day=id=>{for(let d=D0;;d++)if(dailyPlan(d).id===id)return d}, has=id=>DAILY.some(K=>K.id===id);
 const others=()=>JSON.stringify(Object.keys(localStorage).filter(k=>k!=='ddwc.daily'&&k!=='ddwc.save').sort().map(k=>[k,localStorage.getItem(k)]));
 const end=won=>{if(G().cards)pgEnd(won?0:1,'extra');else if(G().td&&won){G().over={winner:0};hooks.onEvent('over',G().over)}else if(won)keepsOf(1).slice().forEach(e=>kill(e));else G().ents.filter(e=>e.owner===0&&(G().wb?e.kind==='unit':e.type==='keep')).forEach(e=>kill(e));DDWC.fast(1)};
 const play=(d,won,t,practice)=>{RG.start({mode:'daily',day:d,practice});RG.drive(t||5);end(won)};
 localStorage.removeItem('ddwc.daily');const o0=others();
 // the plan: from the date alone
 const plan=d=>{const {K,...P}=dailyPlan(d);return JSON.stringify(P)}, a=Array.from({length:14},(_,i)=>plan(D0+i));dailyPlans.clear();chk('a date gives the same plan again',a.every((p,i)=>p===plan(D0+i)),'');
 let same=0,odd='';const seen=new Set();for(let d=D0;d<D0+400;d++){const P=dailyPlan(d);if(P.id===dailyPlan(d+1).id)same++;if(!/^[A-Z][A-Za-z’' ]+$/.test(P.name)||/undefined/.test(P.name+P.tale+dailyGear(P)))odd=P.name+' '+P.tale;if(d<D0+30)seen.add(P.name)}
 chk('no kind two days running, over 400 days',!same,same);chk('names are names',!odd,odd);chk('thirty days, thirty names',seen.size===30,seen.size);
 {const row=DAILY.splice(1,1)[0];dailyPlans.clear();let bad=0;for(let d=D0;d<D0+60;d++)if(dailyPlan(d).id===dailyPlan(d+1).id||dailyPlan(d).id===row.id)bad++;chk('a kind taken out of the table: the rest go round',DAILY.length<2||!bad,bad);DAILY.splice(1,0,row);dailyPlans.clear()}
 for(const K of DAILY)chk('a kind has all it needs: '+K.id,K.what&&K.goal&&K.score&&K.mins>=3&&K.mins<=8,'');
 // a level field: seven days, begun by a player with everything and by one with nothing
 const poor=[],rich=[];for(let i=0;i<7;i++){RG.start({mode:'daily',day:D0+i});poor.push(RG.fingerprint({...G(),daily:null}))}
 const keep={l:ui.leader,s:ui.heroSlots,z:ui.size,m:ui.map,v:ui.level};ui.shop=[3,3,3,3];ui.heroSlots=4;ui.leader={slot:5,num:HD.num[5],cls:HD.cls[5],play:true};ui.size='large';ui.map='crags';ui.level='hard';ui.mode='td';
 for(let i=0;i<7;i++){RG.start({mode:'daily',day:D0+i});rich.push(RG.fingerprint({...G(),daily:null}))}
 chk('shop levels, leader, seats and settings change nothing in seven dailies',poor.join()===rich.join(),'');chk('no shop level in the match',G().players[0].shop.every(v=>!v),G().players[0].shop);
 RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5});chk('and apply as before in a skirmish',G().players[0].shop.join()==='3,3,3,3'&&!G().daily,G().players[0].shop);
 RG.start({mode:'gauntlet',level:'normal',seed:5});const g3=G().players[0].shop.join();RG.start({mode:'warband',id:2,heroes:2});chk('in The Gauntlet and The Warband too',g3==='3,3,3,3'&&G().players[0].shop.join()==='3,3,3,3',g3);
 ui.shop=null;ui.heroSlots=keep.s;ui.leader=keep.l;ui.size=keep.z;ui.map=keep.m;ui.level=keep.v;ui.mode='skirmish';localStorage.removeItem('ddwc.daily');const o1=others();
 // a week: the 24th won, the 25th tried twice, the 26th skipped, the 27th past midnight, the 28th
 at(D0);mainMenu();chk('nothing played: no streak, no mark',!/in a row|Played/.test(card()),card());const P0=dailyPlan(D0);
 chk('the button: the name, the kind, the length',$('mDaily').innerText.includes(P0.name)&&$('mDaily').innerText.includes(P0.K.what)&&/\d.minutes/.test($('mDaily').innerText)&&$('cOpen').nextElementSibling===$('mDaily'),$('mDaily').innerText);
 $('mDaily').click();chk('the day’s card says what it is, and that shop upgrades rest',[P0.name,P0.K.what,P0.K.goal,'Shop upgrades rest','Not played yet','midnight UTC'].every(t=>card().toLowerCase().includes(t.toLowerCase())),card());
 $('dGo').click();ui.paused=true;chk('Start begins the day’s fight',G().daily&&G().daily.day===D0&&G().daily.try===1&&ui.started,'');RG.spec={mode:'daily',day:D0};RG.drive(5);end(true);
 let p=dailyLoad();chk('24th: played, first try, streak 1',p.days[D0].done&&p.days[D0].best.won&&p.days[D0].best.n===1&&dailyStreak()===1,raw());chk('the card says so',/First try/.test(card()),card());
 let F=shareFacts();chk('the picture leads with the date and the score',F.brag==='Daily 24 Dec'&&F.brag2===dailyScore(P0.id,dailyResult())+' · first try'&&F.name===P0.name,JSON.stringify(F));
 at(D0+1);play(D0+1,false,30);const b1=JSON.stringify(dailyLoad().days[D0+1].best);chk('25th: a defeat counts as played',dailyStreak()===2,raw());play(D0+1,true,40);p=dailyLoad();chk('25th: the better of two tries is kept',p.days[D0+1].tries===2&&p.days[D0+1].best.won&&p.days[D0+1].best.n===2&&JSON.stringify(p.days[D0+1].best)!==b1,raw());
 chk('a second try is not called the first',!/first try/i.test(card())&&!/first try/.test(shareFacts().brag2),card());play(D0+1,false,5);chk('a worse try changes nothing but the count',JSON.stringify(dailyLoad().days[D0+1].best)===JSON.stringify(p.days[D0+1].best)&&/stays/.test(card()),card());
 at(D0+2);mainMenu();chk('26th, before playing: the streak still stands',dailyStreak()===2&&/2 days in a row/.test($('mDaily').innerText)&&!/Played/.test($('mDaily').innerText)&&/Daily 2 days in a row/.test($('prog').innerText.replace(/\s+/g,' ')),$('mDaily').innerText);
 at(D0+3);chk('27th, the 26th missed: it is over',dailyStreak()===0,dailyStreak());at(D0+3,23.99);RG.start({mode:'daily',day:D0+3});RG.drive(5);at(D0+4,.2);end(true);p=dailyLoad();
 chk('27th, ended after midnight: counts for the day it began',p.days[D0+3]&&p.days[D0+3].done&&!p.days[D0+4]&&dailyStreak()===1&&G().daily.day===D0+3&&/27 Dec/.test(card()),raw());chk('its “again” is practice now',$('go').textContent==='Practise it',$('go').textContent);
 play(D0+4,false);chk('28th: two in a row',dailyStreak()===2,raw());mainMenu();chk('the menu marks it',/Played/.test($('mDaily').innerText)&&/2 days in a row/.test($('mDaily').innerText),$('mDaily').innerText);
 // yesterday, for practice
 $('mDaily').click();chk('yesterday beside today, and the days before',card().includes(dailyPlan(D0+3).name)&&!!$('dYes')&&!!$('dFold'),card());$('dFold').click();chk('the days before, one line each',document.querySelectorAll('#dHist li').length===3,document.querySelectorAll('#dHist li').length);
 const r0=raw();$('dYes').click();ui.paused=true;chk('yesterday’s fight, as practice',G().daily.day===D0+3&&G().daily.practice,'');DDWC.fast(9);end(true);chk('practice writes nothing',raw()===r0&&/Practice/.test(card())&&!/first try/i.test(card())&&shareFacts().brag==='Practice 27 Dec',card());
 // the page left open over midnight
 at(D0+4);dailyPage();at(D0+5);$('dGo').click();chk('a page left open past midnight does not start the old day',ui.page==='daily'&&!ui.started&&card().includes(dailyPlan(D0+5).name),card().slice(0,80));
 // second wind and Favours
 localStorage.removeItem('ddwc.daily');ui.continueBuy=()=>Promise.resolve(true);let first=null;
 for(const K of DAILY){const d=day(K.id);at(d);RG.start({mode:'daily',day:d});RG.drive(30);end(false);const was=JSON.stringify(dailyLoad().days[d].best);$('cWind').click();await rest();await rest();ui.paused=true;const back=dailyLoad().days[d];
  chk(K.id+' · a second wind takes the defeat back, not the try',!G().over&&!!was&&!back.best&&!back.done&&back.tries===1,raw());DDWC.fast(1);if(!G().over)end(true);p=dailyLoad().days[d];chk(K.id+' · kept as a score with a second wind',p.wind&&p.wind.w===1&&!p.best&&/1 second wind/.test(shareFacts().marks)&&!/first try/.test(shareFacts().brag2),raw());
  play(d,false);p=dailyLoad().days[d];chk(K.id+' · a score without one stands above it',p.best&&!p.best.won&&p.wind.won,raw());dailyPage();chk(K.id+' · and both are listed',card().includes('With a second wind: '+dailyScore(K.id,p.wind).replace(/\s+/g,' ')),card())}
 if(has('sprint')){const d=day('sprint');at(d);RG.start({mode:'daily',day:d});const c=G().daily.clock;G().time=c-1;DDWC.fast(2);chk('against the clock: time runs out',G().over&&G().over.how==='clock'&&/Time is up/.test(card()),card());$('cWind').click();await rest();await rest();ui.paused=true;chk('and a second wind is more time',!G().over&&G().daily.clock===c+WIND.base.clock,G().daily.clock);
  hideCard();hud();chk('the top bar counts down',$('rTime').textContent===mmss(Math.ceil(G().daily.clock-G().time)),$('rTime').textContent)}
 if(has('purse')){const d=day('purse');at(d);RG.start({mode:'daily',day:d});chk('one purse: no mine, nothing on the trees',!G().ents.some(e=>e.kind==='mine')&&G().treeAmt.every(v=>!v)&&G().players[0].ore===dailyPlan(d).purse[0],'');for(let i=0;i<10;i++){sendWave();DDWC.fast(12)}
  const n=tdHeld(G().td);chk('waves called and not beaten are not held',G().over||n<G().td.wave,n+' of '+G().td.wave)}
 ui.continueBuy=null;const R=(won,m,t,w)=>({won,m,t,w:w||0});chk('the order of scores',dailyBetter(R(false,1,50),R(true,9,50,1))&&dailyBetter(R(true,1,90),R(false,9,50))&&dailyBetter(R(true,3,90),R(true,2,50))&&dailyBetter(R(true,3,50),R(true,3,90))&&dailyBetter(R(false,3,90),R(false,3,50))&&!dailyBetter(R(true,3,50),R(true,3,50)),'');
 // thirty days kept, and a row that outlives them
 localStorage.removeItem('ddwc.daily');for(let d=D0;d<D0+45;d++)dailyRecord(d,{won:true,m:1,t:60,w:0,f:0,n:1});at(D0+44);p=dailyLoad();chk('thirty days are kept, the row goes on',Object.keys(p.days).length===30&&dailyStreak()===45,Object.keys(p.days).length+' '+dailyStreak());
 localStorage.removeItem('ddwc.daily');for(const d of [0,1,3,4])dailyRecord(D0+d,{won:false,m:1,t:60,w:0,f:0,n:1});at(D0+4);const two=dailyStreak();dailyRecord(D0+2,{won:false,m:1,t:60,w:0,f:0,n:1});chk('a day finished late joins the row',two===2&&dailyStreak()===5,two+' '+dailyStreak());
 localStorage.removeItem('ddwc.daily');chk('no other key is touched',others()===o1&&others()===o0,others());Date.now=real;mainMenu();return out}"""
def t_daily(b, url, quick):
    """The daily: the plan from the date, a level field, scores, second winds, a week with a gap and a midnight, practice; and seven days on two devices."""
    pg = Page(b, url); pg.load(); rows = [('daily', n, ok, d) for n, ok, d in pg.ev(DAILY_JS)]
    two = Page(b, url, (393, 852)); two.load({'ddwc.hints': 'hide', 'ddwc.size': 'large', 'ddwc.map': 'crags', 'ddwc.mode': 'td'}); two.ev("(ui.shop=[2,1,3,2],ui.heroSlots=3)")
    for d in range(20811, 20811 + (4 if quick else 7)):
        js = f"(RG.start({{mode:'daily',day:{d}}}),RG.drive(900))"; A, B = pg.ev(js), two.ev(js); name = pg.ev(f"dailyPlan({d}).name")
        rows.append(('daily', f'day {d}, {name}: played out alike on two devices', A == B and A['end'] != 'cap', f'{A} vs {B}'))
    for x in (pg, two): x.errors[:] = [e for e in x.errors if 'TRACKS' not in e]      # shop levels without the shop's own file: only the message naming them has nothing to read
    rows += extra_rows(pg, 'daily') + extra_rows(two, 'daily'); pg.close(); two.close(); return rows, None

def t_clarity(b, url, quick):
    pg = Page(b, url); pg.load(); rows = [('clarity', n, ok, d) for n, ok, d in pg.ev(CLARITY_JS)]
    rows += extra_rows(pg, 'clarity'); pg.close(); return rows, None

# ---------- the Gauntlet ladder: how each hidden level is found, and old progress ----------
# For each hidden level: the level it is found on, what to do to the match before it ends, how it ends, and a near miss.
LADDER_JS = r"""()=>{const out=[];const G=()=>DDWC.G;const chk=(n,c,d)=>out.push([n,!!c,c?'':d||'']);
 const red=()=>pgBuildings(1), drop=(o,s)=>{const b=G().ents.find(e=>e.owner===o&&e.pg===s);kill(b)}, heroes=n=>{const S=G().cards.side[0],d=[...S.hand,...S.queue];d.forEach((c,i)=>{if(i<n)d[i]=pgHeroCard(1816+i);else if(c.k==='hero')d[i]={k:'warrior'}});S.hand=d.slice(0,S.hand.length);S.queue=d.slice(S.hand.length)};
 const spells=o=>{G().cards.spells=Object.assign({cast:{},fireHit:[0,0],fireKills:[0,0],healed:[0,0],frozen:[0,0],frozeMax:[0,0]},o)}, all=LADDER.map(L=>L.id);
 // id: [level, set the match so it is found, set it so it just misses]; each may return {how,winner,p (progress before)}
 const RIG={king:[2,()=>0,()=>drop(0,'tower')],lightning:[4,()=>{G().time=80},()=>{G().time=95}],commoners:[5,()=>heroes(0),()=>heroes(1)],
  mirror:[3,()=>({how:'health'}),()=>({how:'time'})],quiet:[9,()=>({winner:1,p:{won:[],found:[],streak:{id:9,n:2},stuck:null}}),()=>({winner:1,p:{won:[],found:[],streak:{id:9,n:1},stuck:null}})],
  night:[12,()=>({p:{won:all.filter(i=>i<12),found:[]}}),()=>({p:{won:all.filter(i=>i<11),found:[]}})],
  glass:[10,()=>{pgBuildings(0)[0].hp--},()=>{pgBuildings(0)[0].hp--;pgBuildings(0)[1].hp--}],warden2:[12,()=>0,()=>drop(0,'tower')],
  winter:[8,()=>spells({frozeMax:[6,0]}),()=>spells({frozeMax:[5,9]})],ash:[13,()=>spells({fireKills:[25,0]}),()=>spells({fireKills:[24,40]})]};
 const C=()=>G().cards, noSpells=()=>{const S=C().side[0];for(const L of [S.hand,S.queue])L.forEach((c,i)=>{if(pgSpell(c))L[i]={k:'warrior'}})};
 Object.assign(RIG,{den:[21,()=>{C().beast.felled=[2,0]},()=>{C().beast.felled=[1,3]}],hands:[20,noSpells,()=>{C().side[0].hand[0]={k:'mend'}}],choir:[26,()=>{C().relic.held=[60,0]},()=>{C().relic.held=[59,90]}],
  moonless:[18,()=>0,()=>drop(0,'tower')],straight:[17,()=>{drop(1,'keep');return {how:'keep'}},()=>{drop(1,'keep');drop(1,'tower');return {how:'keep'}}],silence:[27,()=>0,()=>drop(0,'tower')],
  meadow:['climb-10',()=>0,()=>drop(0,'tower')],clouds:['climb-25',()=>0,()=>({winner:1})]});
 const play=(id,f)=>{localStorage.removeItem('ddwc.ladder');RG.start({mode:'ladder',id,seed:3});RG.drive(6);const r=f()||{};if(r.p)localStorage.setItem('ddwc.ladder',JSON.stringify(r.p));pgEnd(r.winner!=null?r.winner:0,r.how||'time');return ladderLoad().found};
 for(const S of SECRETS){const R=RIG[S.id]; if(!R){chk('found · '+S.name,false,'no rig for '+S.id+' in tests/run.py');continue}
   const miss=play(R[0],R[2]).includes(S.id), hit=play(R[0],R[1]).includes(S.id), card=document.querySelector('.result').innerText.includes(S.name);
   mainMenu();ui.mode='cards';freePlay();const tile=!!document.querySelector('[data-lad="'+S.id+'"]');
   chk('found · '+S.name+' · '+S.how,hit&&!miss&&card&&tile,(hit?'':'not found; ')+(miss?'found on a near miss; ':'')+(card?'':'not on the result card; ')+(tile?'':'not on the ladder page'))}
 // the Endless Climb
 const row=n=>JSON.stringify(climbFloor(n)), go=(n,p)=>{localStorage.setItem('ddwc.ladder',JSON.stringify(p));RG.start({mode:'ladder',id:climbId(n),seed:999+n*3});};
 {const bad=[],names=new Set(),P0={won:[...all.slice(0,16)],found:[]};
  for(let n=1;n<=60;n++){const F=climbFloor(n);names.add(F.name);if(row(n)!==row(n)) bad.push(n+' differs');if(!!F.rules.boss!==(n%10===0)) bad.push(n+' boss');if(/undefined|NaN/.test(ladderLine(F,P0)+F.name+F.about)) bad.push(n+' words');
   const twice=[0,1].map(k=>{localStorage.setItem('ddwc.ladder',JSON.stringify(P0));RG.start({mode:'ladder',id:climbId(n),seed:n*100+k});const deck=JSON.stringify(G().cards.side.map(S=>[S.hand,S.queue]));RG.drive(20);return deck+RG.fingerprint(DDWC.G)});if(twice[0]!==twice[1]) bad.push(n+' is not the same match twice')}
  chk('climb · floors 1 to 60: the same floor and the same match every time, a boss on every tenth',!bad.length,bad.join('; '));chk('climb · sixty floors, sixty names',names.size===60,names.size+' names');
  const F=ladderDef(climbId(4321));chk('climb · floor 4321 still has a match in it',F&&F.rules.tough.every(v=>v>0&&v<3)&&(RG.start({mode:'ladder',id:climbId(4321),seed:1}),RG.drive(5),!G().over),JSON.stringify(F&&F.rules));
  go(7,{...P0,climb:6});RG.drive(5);pgEnd(1,'time');const lost=ladderLoad().climb, t1=document.querySelector('.rwhere').textContent;go(7,{...P0,climb:6});RG.drive(5);pgEnd(0,'time');const won=ladderLoad().climb, t2=document.querySelector('.rwhere').textContent;go(3,{...P0,climb:6});RG.drive(5);pgEnd(0,'time');
  chk('climb · a loss keeps the floor, a win moves up, an old floor changes nothing',lost===6&&won===7&&ladderLoad().climb===6,[lost,won,ladderLoad().climb].join());
  chk('climb · the result card says floor and best',/Floor 7 · your best is 6\./.test(t1)&&/Floor 7 · your best\./.test(t2),t1+' | '+t2);
  const shut=()=>{ui.mode='cards';ui.started=false;freePlay();return !document.getElementById('lClimb')};localStorage.setItem('ddwc.ladder',JSON.stringify({won:all.slice(0,15),found:[]}));const a=shut();localStorage.setItem('ddwc.ladder',JSON.stringify(P0));const b=shut();
  chk('climb · opens with level 16, and not before',a&&!b,a+' '+b);
  localStorage.setItem('ddwc.ladder',JSON.stringify({won:[1,'climb-3','nonsense',99],found:['climb-9','king'],climb:'7',streak:{id:'climb-2',n:2},stuck:'climb-1'}));const q=ladderLoad();chk('climb · nonsense in the saved progress is dropped',JSON.stringify([q.won,q.found,q.climb,q.streak,q.stuck])==='[[1],["king"],0,null,null]',JSON.stringify(q))}
 localStorage.setItem('ddwc.ladder',window.OLD);const p=ladderLoad(),o=JSON.parse(window.OLD);
 chk('old progress · every win and secret from before is kept',JSON.stringify([p.won,p.found,p.stuck])===JSON.stringify([o.won,o.found,o.stuck]),JSON.stringify(p));
 return out}"""
# what the ladder wrote before the retune: played on a page of main at ce02a8f and copied from its storage
OLD_LADDER = '{"won":[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,"king","mirror"],"found":["lightning","mirror","king","winter","ash","quiet","glass","night"],"streak":{"id":16,"n":1},"stuck":9}'
def t_ladder(b, url, quick):
    pg = Page(b, url); pg.load(); pg.ev("(o)=>{window.OLD=o}", OLD_LADDER); rows = [('ladder', n, ok, d) for n, ok, d in pg.ev(LADDER_JS)]
    pg.load(keep=True); n = pg.ev("[ladderLoad().found.length,(ui.mode='cards',freePlay(),document.querySelectorAll('.lvl.bonus').length)]")
    rows.append(('ladder', 'found levels are still there after a reload', n == [8, 8], str(n)))
    rows += extra_rows(pg, 'ladder'); pg.close(); return rows, None

# ---------- the recordings: served by a small server of our own, as tones of the right length, so that the checks are the same whether or not music/ is beside the page ----------
MUSIC_LEN = {'opening': 132.5, 'tavern': 121.4, 'camp': 97.5, 'march': 55.7, 'fight': 72.5, 'band': 85.1, 'road': 97.6, 'gauntlet': 136, 'win': 13.8, 'defeat': 12.1}      # seconds
ART_JS = r"""(quick)=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':JSON.stringify(d===undefined?'':d).slice(0,300)]),G=()=>DDWC.G;
 // written out here on purpose, not read from the game: what each level should look like
 const K=['keep-1-small','keep-2','keep-3','keep-4','keep-5-grand'], T=i=>[5,13,14,15,16,20,30].includes(i)?'tower-crystal':[9,24].includes(i)?'tower-ballista':'tower-stone';
 const won=n=>{const p=ladderLoad();p.won=LADDER.slice(0,n).map(L=>L.id).concat(SECRETS[0].id);ladderSave(p)}, go=(id,seed)=>RG.start({mode:'ladder',id,seed:seed||5});      // a hidden level among the won ones never counts
 const look=()=>{render();const o={};for(const e of G().ents)if(e.kind==='bld'){const a=pgArt(e),m=pgArt({...e,pg:undefined,ghost:true});(o[e.pg+e.owner]=o[e.pg+e.owner]||new Set()).add(a===m?a:a+', in the fog '+m)}return Object.fromEntries(Object.entries(o).map(([k,v])=>[k,[...v].join()]))};
 const is=(o,k0,k1,t)=>o.keep0===k0&&o.keep1===k1&&(o.tower0===undefined||o.tower0===t)&&(o.tower1===undefined||o.tower1===t);
 chk('the picture is loaded',ART.pg&&ART.pg.width,ART.pgNone); if(!ART.pg) return out;
 {const c=document.createElement('canvas');c.width=ART.pg.width;c.height=ART.pg.height;const g=c.getContext('2d');g.drawImage(ART.pg,0,0);const bad=[], at=(n,[x,y],w,h)=>{if(x<0||y<0||x+w>c.width||y+h>c.height){bad.push(n+' outside');return ''}const d=g.getImageData(x,y,w,h).data;let s='',k=0;for(let i=3;i<d.length;i+=4){const on=d[i]>127;k+=on;s+=on?1:0}if(k<w*h*.15)bad.push(n+' empty');return s};
  for(const n in PGB){const d=PGB[n];if(at(n+' blue',d.at[0],d.w,d.h)!==at(n+' red',d.at[1],d.w,d.h))bad.push(n+': blue and red differ in shape')} for(const f of PGB_FLAG)f.at.forEach((l,o)=>l.forEach((a,i)=>at('flag '+f.w+' '+o+i,a,f.w,f.h))); PGB_FIRE.at.forEach((a,i)=>at('flame '+i,a,PGB_FIRE.w,PGB_FIRE.h));
  chk('every building, flag and flame is in the picture, blue and red in one shape',!bad.length,bad)}
 {const bad=[];for(const L of LADDER){won(L.id-1);go(L.id);const o=look();if(!is(o,K[Math.min(4,Math.floor((L.id-1)/6))],K[Math.floor((L.id-1)/6)],T(L.id)))bad.push([L.id,o])} chk('every ladder level: its towers and both Keeps, also as remembered in the fog',!bad.length,bad)}
 {const r=[0,5,6,11,12,17,18,23,24,30].map(n=>{won(n);go(1);return look().keep0});chk('your Keep grows at 6, 12, 18 and 24 levels won',r.join()===[0,0,1,1,2,2,3,3,4,4].map(i=>K[i]).join(),r)}
 {won(0);const bad=[];for(const s of [...SECRETS.map(x=>({mode:'ladder',id:x.id,seed:5})),{mode:'gauntlet',level:'normal',seed:5},...BONUS.flatMap((B,i)=>B.game==='cards'?[{mode:'bonus',i}]:[])]){RG.start(s);const o=look();if(!is(o,K[2],K[2],s.mode==='bonus'?T(BONUS[s.i].ladder):'tower-stone'))bad.push([s,o])} ui.tour=null;chk('hidden levels, a quick match and the campaign bonuses: the middle Keep, and stone towers but for The Kindler',!bad.length,bad)}
 {const bad=[];for(const n of quick?[1,7]:[1,2,5,7,10,20,44]){go('climb-'+n,1);const o=look();if(!is(o,K[4],K[4],'tower-balcony'))bad.push([n,o])} chk('the Climb: the grandest Keep and balcony towers',!bad.length,bad)}
 {go(1);const b=placeBuilding('tower',1,13,8,true);b.pg='post';chk('a Watch post is the wooden one, also as remembered in the fog',pgArt(b)==='post-wood'&&pgArt({...b,pg:undefined,ghost:true})==='post-wood',pgArt(b))}
 {won(5);go(6);const a=look().keep0;won(6);const b=look().keep0;go(6,6);const c=look().keep0;chk('a win does not change your Keep before the next match',a===K[0]&&b===K[0]&&c===K[1],[a,b,c])}
 {const bad=[];won(20);for(const id of [1,8,9,16,18,30,'climb-1']){go(id);RG.drive(id===8?40:24);const g=G(),t=()=>RG.fingerprint({...g,fx:0}),a=t(),rand=g.rand;let n=0;g.rand=()=>{n++;return rand()};const b=(()=>{for(let i=0;i<3;i++)render();return 0})();g.rand=rand;if(t()!==a||n)bad.push([id,n])} chk('drawing leaves the match and its random numbers as they were',!bad.length,bad)}
 {const bad=[];for(const s of [{mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5},{mode:'td',waves:10,seed:5},{mode:'warband',id:5,heroes:4}]){RG.start(s);RG.drive(3);render();if(G().ents.some(e=>e.kind==='bld'&&(pgArt(e)!==null||PGB[bldArt(e)])))bad.push(s.mode)} chk('the other modes use none of The Gauntlet\u2019s buildings',!bad.length,bad)}
 {go(9);const px=()=>{const d=terrainCv.getContext('2d').getImageData(0,0,terrainCv.width,terrainCv.height).data;let h=0;for(let i=0;i<d.length;i++)h=Math.imul(h^d[i],16777619)|0;return h},im=ART.pg,a=px();ART.pg=null;fieldTick(1e9);const old=px();ART.pg=im;fieldTick(1e9);chk('a picture that comes late gets the same ground as one that was there',px()===a&&old!==a,'')}
 {go(30);const g=G(),t0=g.time,of=t=>{const d=ctx.drawImage,l=[];g.time=t;ctx.drawImage=function(im,...a){if(im===ART.pg)l.push(a.slice(0,2).join());return d.call(this,im,...a)};render();delete ctx.drawImage;g.time=t0;return l.join(' ')},f=[0,.1,.2,.3,.4,.5,.6].map(of);chk(CALM.matches?'with reduced motion flags and flames stand still':'flags and flames move',CALM.matches?new Set(f).size===1:new Set(f).size>2,new Set(f).size)}
 {const k=iconSrc('g:post-wood');chk('the Watch post card shows the wooden post',k&&pgIcon({k:'post'})==='g:post-wood','')}
 {const d=document.createElement('div');d.innerHTML=helpPg();chk('Help says a Keep\u2019s size is only for show',/only for show: it adds no health/.test(d.textContent),'')}
 ui.demo=null;mainMenu();return out}"""
ART_NONE_JS = r"""()=>{RG.start({mode:'ladder',id:9,seed:5});RG.drive(24);render();const b=DDWC.G.ents.filter(e=>e.kind==='bld');
 return [ART.pgNone===true&&!ART.pg&&b.every(e=>pgArt(e)===null&&bldTop(e)===BLD_TOP[e.type])&&!!iconSrc('g:post-wood'),RG.fingerprint({...DDWC.G,fx:0})]}"""
def t_art(b, url, quick):
    """The Gauntlet's own buildings: looks only. Without the picture the drawn ones stand in and the match is the same."""
    rows = []; chk = lambda n, ok, d='': rows.append(('gauntlet art', n, bool(ok), '' if ok else str(d)[:300])); pic = 'gauntlet-bld-1.png'
    pg = Page(b, url); pg.load(); rows += [('gauntlet art', n, ok, d) for n, ok, d in pg.ev(ART_JS, quick)]
    pg.load(); withpic = pg.ev("()=>{RG.start({mode:'ladder',id:9,seed:5});RG.drive(24);render();return RG.fingerprint({...DDWC.G,fx:0})}")
    pg.load(); pg.ev("()=>{const p=ladderLoad();p.won=LADDER.slice(0,20).map(L=>L.id);ladderSave(p);RG.start({mode:'ladder',id:9,seed:5});RG.drive(20);ui.started=true;saveNow()}")
    pg.load(keep=True); pg.p.click('#rGo'); pg.p.wait_for_timeout(150); got = pg.ev("[...new Set(DDWC.G.ents.filter(e=>e.kind==='bld'&&e.pg!=='post').map(e=>e.pg+e.owner+' '+pgArt(e)))].sort()")
    chk('a resumed match looks as it did', got == ['keep0 keep-4', 'keep1 keep-2', 'tower0 tower-ballista', 'tower1 tower-ballista'], got)
    rows += extra_rows(pg, 'gauntlet art'); pg.close()
    pg = Page(b, url); pg.p.emulate_media(reduced_motion='reduce'); pg.load(); still = [r for r in pg.ev(ART_JS, True) if 'reduced motion' in r[0]]
    chk('with reduced motion flags and flames stand still', len(still) == 1 and still[0][1], still); rows += extra_rows(pg, 'gauntlet art, reduced motion'); pg.close()
    pg = Page(b, url); pg.p.route('**/' + pic, lambda r: r.abort()); pg.load(); ok, without = pg.ev(ART_NONE_JS)
    chk('without the picture the drawn buildings stand in, on the card too', ok); chk('the match is the same with and without the picture', without == withpic, f'{withpic} with, {without} without')
    pg.errors[:] = [e for e in pg.errors if pic not in e]; rows += extra_rows(pg, 'gauntlet art, no picture'); pg.close()
    from urllib.parse import unquote, urlparse
    root = Path(unquote(urlparse(url).path)).parent; html = (root / 'index.html').read_text(encoding='utf-8'); sw = (root / 'sw.js').read_text(encoding='utf-8')
    chk('the picture is beside the game and in the offline list, under one name', (root / pic).exists() and f"im.src='{pic}'" in html and f"'{pic}'" in sw)
    return rows, None

BASE_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':JSON.stringify(d===undefined?'':d).slice(0,300)]),G=()=>DDWC.G;
 // written out here on purpose, not read from the game
 const ART1={keep:'keep1',farm:'farm1',training:'training1',forge:'forge1',tavern:'tavern2',tower:'tower1'}, MODES=[...['wildwood','divide','crags','deepwood'].map(map=>({mode:'skirmish',map,size:'small',level:'normal',seed:5})),{mode:'campaign',n:3},{mode:'td',waves:10,seed:5},{mode:'warband',id:5,heroes:4}];
 const all=o=>{for(const t of Object.keys(BLD)){if(t==='keep')continue;const q=findSpot(o,BLD[t].w,BLD[t].h);if(q)placeBuilding(t,o,q.tx,q.ty,true)}};
 chk('the picture is loaded',ART.base&&ART.base.width,ART.baseNone); if(!ART.base) return out;
 {const c=document.createElement('canvas');c.width=ART.base.width;c.height=ART.base.height;const g=c.getContext('2d');g.drawImage(ART.base,0,0);const bad=[],at=(n,[x,y],w,h)=>{if(x<0||y<0||x+w>c.width||y+h>c.height){bad.push(n+' outside');return ''}const d=g.getImageData(x,y,w,h).data;let m='',k=0;for(let i=3;i<d.length;i+=4){const o=d[i]>0;m+=o?1:0;k+=o}if(!k)bad.push(n+' empty');return m};
  for(const n in BB){const d=BB[n],a=at(n+' 0',d.at[0],d.w,d.h),b=at(n+' 1',d.at[1],d.w,d.h);if(!n.startsWith('mine')&&a!==b)bad.push(n+': blue and red differ in shape')} for(const f of BB_FLAG)f.at.forEach((l,o)=>l.forEach((a,i)=>at('flag '+o+i,a,f.w,f.h))); BB_SAIL.at.forEach((a,i)=>at('sail '+i,a,BB_SAIL.w,BB_SAIL.w));
  chk('every building, mine, flag and sail is in the picture, blue and red in one shape',!bad.length,bad)}
 {const bad=[];for(const s of MODES){RG.start(s);ui.fog=false;if(s.mode!=='warband'){all(0);all(1)}render();for(const e of G().ents){if(e.kind!=='bld')continue;const want=s.mode==='warband'&&e.type==='tower'?'tower2':ART1[e.type];if(bldArt(e)!==want||bldArt({...e,ghost:true})!==want)bad.push([s.map||s.mode,e.type,bldArt(e)])}} ui.fog=true;chk('every building in every main mode has its picture, also as remembered in the fog',!bad.length,bad)}
 const ART3={keep:['keep1','keep2','keep3'],farm:['farm1','farm2','farm3'],training:['training1','training2','training3'],forge:['forge1','forge2','forge3'],tavern:['tavern2','tavern2','tavern3'],tower:['tower1','tower2','tower3']}, hall=(o,n)=>{G().players[o].up.hall=n};
 {const bad=[];for(const s of MODES.filter(s=>s.mode!=='warband'&&s.mode!=='campaign')){RG.start(s);ui.fog=false;all(0);all(1);const own=t=>t!=='keep'&&(s.mode!=='td'||TD_UP[t]);for(const [a,b] of [[0,1],[1,0],[1,2],[2,1],[2,2]]){hall(0,a);hall(1,b);for(const l of [1,2,3]){for(const e of G().ents)if(e.kind==='bld'&&own(e.type))e.lvl=l;render();for(const e of G().ents)if(e.kind==='bld'&&bldArt(e)!==ART3[e.type][own(e.type)?l-1:e.owner?b:a])bad.push([s.map||s.mode,e.type,e.owner,a,b,l,bldArt(e)])}}} ui.fog=true;chk('a building shows its own level and a Keep its tier, in tower defence too',!bad.length,bad)}
 {const bad=[];CAMPAIGN.forEach((L,i)=>{RG.start({mode:'campaign',n:i+1});for(const o of [0,1]){const k=G().ents.find(e=>e.type==='keep'&&e.owner===o),want=o?Math.min((L.red&&L.red.hall||0)+1,L.tier||1):1;if(stageOf(k)!==want)bad.push([i+1,o,stageOf(k),want]);const was=G().players[o].up.hall;hall(o,2);if(stageOf(k)!==Math.min(3,G().maxTier))bad.push([i+1,o,'over the limit',stageOf(k)]);hall(o,was)}});chk('campaign: red starts at its own tier, and no base passes the level\u2019s limit',!bad.length,bad)}
 {RG.start(MODES[0]);const g=G(),e=g.ents.find(e=>e.type==='keep'&&e.owner===1),f=g.fog,see=v=>{f.vis.fill(0);if(v)for(let y=e.ty;y<e.ty+3;y++)for(let x=e.tx;x<e.tx+3;x++)f.vis[idx(x,y)]=1;render();const k=known(e);return k?(k.ghost?'g':'')+bldArt(k):null},l=[];
  l.push(see(0));see(1);f.mem.set(e.id,{...e,queue:[],research:null,ghost:true});l.push(see(1),see(0));hall(1,1);STAGE.dust=[];l.push(see(0));l.push(STAGE.dust.length);l.push(see(1),STAGE.dust.length);hall(1,2);l.push(see(1),STAGE.dust.length);l.push(see(0));STAGE.G=null;l.push(see(0));
  chk('red\u2019s base in the fog keeps the look it had when last seen, and shows no dust for what was missed',JSON.stringify(l)===JSON.stringify([null,'keep1','gkeep1','gkeep1',0,'keep2',0,'keep3',CALM.matches?0:1,'gkeep3','gkeep1']),l)}
 {RG.start(MODES[0]);all(0);render();const n=G().ents.filter(e=>e.kind==='bld'&&e.owner===0&&e.done).length;hall(0,1);for(const e of G().ents)if(e.kind==='bld'&&e.owner===0)e.lvl=2;render();const a=STAGE.dust.length;render();const b=STAGE.dust.length;G().time+=1;render();const c=STAGE.dust.length;RG.start(MODES[0]);render();chk('a puff of dust for each building, once, and gone in a second',CALM.matches?!a&&!b:a===n&&b===n&&!c&&!STAGE.dust.length,[n,a,b,c])}
 {const bad=[];ui.fog=false;for(const st of [0,1,2])for(const type of Object.keys(BLD)){RG.start(MODES[0]);ui.fog=false;hall(0,st);const d=BLD[type],q=type==='keep'?G().ents.find(e=>e.type==='keep'&&e.owner===0):(()=>{const f=findSpot(0,d.w,d.h);return placeBuilding(type,0,f.tx,f.ty,true)})(),u=spawnUnit('warrior',1,q.x,q.ty*32-3);q.lvl=st+1;cam.z=1;centreOn(q.x,q.y);const real=drawUnit,faint=drawFaint;let n=0,seen=0;drawUnit=(x,y)=>{if(x===u)n++;return real(x,y)};drawFaint=(x,y)=>{if(x===u)seen++;return faint(x,y)};render();drawUnit=real;drawFaint=faint;if(!n||bldTop(q)*2+5>COVER&&seen!==1)bad.push([type,st,n,seen])} ui.fog=true;chk('a unit behind a building shows through at every tier',!bad.length,bad)}
 {RG.start(MODES[0]);const w=G().ents.find(e=>e.type==='worker'&&e.owner===0),k=G().ents.find(e=>e.type==='keep'&&e.owner===0),ics=()=>[...document.querySelectorAll('#cmds [data-ic],#bHome [data-ic]')].map(c=>c.dataset.ic),l=[];for(const n of [0,1,2]){hall(0,n);select([w.id]);hud();l.push(ics().filter(x=>x.startsWith('b:')).every(x=>x.endsWith(':'+(x.startsWith('b:keep')?n+1:1)))&&ics().length>4);select([k.id]);hud();l.push(n===2||ics().includes('b:keep:'+(n+2)))} chk('the build buttons show a new building\u2019s look, the Keep button today\u2019s Keep, and the Keep upgrade the next one',l.every(Boolean),l)}
 {const bad=[];for(const size of ['small','large'])for(const s of MODES){if(s.mode!=='skirmish'&&size==='large')continue;RG.start({...s,size});const ms=G().ents.filter(e=>e.kind==='mine'),mid=ms.filter(m=>mineArt(m)==='mineMid'),near=ms.filter(m=>Math.hypot(m.x-WW/2,m.y-WH/2)<T*2);if(s.mode==='td'?mid.length:mid.length!==near.length||s.mode==='skirmish'&&mid.length!==1)bad.push([s.map||s.mode,size,mid.length])} chk('the mine in the middle of the map, and only that one, is the big one',!bad.length,bad)}
 {RG.start(MODES[0]);ui.fog=false;const m=G().ents.find(e=>e.kind==='mine'),of=n=>{const a=m.amount,d=ctx.drawImage;let g='';m.amount=n;ctx.drawImage=function(im,...a){if(im===ART.base)g=a.slice(0,2).join();return d.call(this,im,...a)};drawMine(m,false);delete ctx.drawImage;m.amount=a;return g};const k=mineArt(m);chk('a worked-out mine looks empty',of(5)===BB[k].at[0].join()&&of(0)===BB[k].at[1].join(),[of(5),of(0)]);ui.fog=true}
 {const bad=[];for(const s of MODES){RG.start(s);RG.drive(s.mode==='td'?60:90);render();const g=G();g.players.forEach(p=>p.up.hall=Math.min(2,p.up.hall+1));const fp=()=>RG.fingerprint({...g,fx:0}),a=fp(),rand=g.rand;let n=0;g.rand=()=>{n++;return rand()};for(let i=0;i<3;i++)render();fieldTick(1e9);g.rand=rand;if(fp()!==a||n)bad.push([s.map||s.mode,n])} chk('drawing leaves the match as it was and uses none of its chance',!bad.length,bad)}
 {RG.start(MODES[0]);all(0);const px=()=>{const d=terrainCv.getContext('2d').getImageData(0,0,terrainCv.width,terrainCv.height).data;let h=0;for(let i=0;i<d.length;i++)h=Math.imul(h^d[i],16777619)|0;return h},im=ART.base;fieldTick(1e9);const a=px();ART.base=null;render();fieldTick(1e9);const old=px();ART.base=im;fieldTick(1e9);chk('a picture that comes late gets the same ground as one in time',a===px()&&a!==old,[a,old,px()])}
 {RG.start(MODES[0]);all(0);hall(0,2);for(const e of G().ents)if(e.kind==='bld')e.lvl=3;render();const g=G(),t0=g.time,k=g.ents.find(e=>e.type==='keep'&&e.owner===0);centreOn(k.x,k.y);const of=t=>{const d=ctx.drawImage,l=[];g.time=t;ctx.drawImage=function(im,...a){if(im===ART.base)l.push(a.slice(0,2).join());return d.call(this,im,...a)};render();delete ctx.drawImage;g.time=t0;return l.join(' ')},f=[0,.1,.2,.3,.4,.5,.6].map(of);chk(CALM.matches?'with reduced motion the flags stand still':'the flags move and the windmill turns',(new Set(f).size===1)===!!CALM.matches&&new Set(f.join(' ').split(' ').filter(a=>BB_SAIL.at.some(s=>a===s.slice(0,1).concat(s[1]).join()))).size===(CALM.matches?1:4),[new Set(f).size,f[0]])}
 {RG.start(MODES[0]);const q=findSpot(0,2,2),b=placeBuilding('farm',0,q.tx,q.ty,false),bad=[];centreOn(b.x,b.y);for(const p of [0,.01,.3,.7,.99]){b.prog=p;b.hp=b.maxHp*.5;try{drawBuilding(b,true)}catch(e){bad.push(String(e))}} chk('a building site draws at every stage',!bad.length,bad)}
 {const bad=Object.keys(BLD).flatMap(t=>['',':1',':2',':3'].map(n=>t+n)).filter(t=>{const c=iconSrc('b:'+t);return !c||c.width!==c.height||c.width<48});chk('every building has a menu picture at every tier',!bad.length,bad)}
 mainMenu();return out}"""
BASE_RUN = "()=>{RG.start({mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5});RG.drive(120);render();return [DDWC.G.ents.filter(e=>e.kind==='bld').every(e=>bldArt(e)===null&&bldTop(e)===BLD_TOP[e.type])&&DDWC.G.ents.filter(e=>e.kind==='mine').every(m=>mineArt(m)===null)&&!!iconSrc('b:farm')&&!!iconSrc('b:farm:3'),RG.fingerprint({...DDWC.G,fx:0})]}"
def t_base(b, url, quick):
    """The main game's own buildings and mines: looks only, like The Gauntlet's."""
    rows = []; chk = lambda n, ok, d='': rows.append(('base art', n, bool(ok), '' if ok else str(d)[:300])); pic = 'base-bld-1.png'
    pg = Page(b, url); pg.load(); pg.p.wait_for_function('ART.base||ART.baseNone'); rows += [('base art', n, ok, d) for n, ok, d in pg.ev(BASE_JS)]
    pg.load(); pg.p.wait_for_function('ART.base||ART.baseNone'); _, withpic = pg.ev(BASE_RUN); rows += extra_rows(pg, 'base art'); pg.close()
    pg = Page(b, url); pg.p.emulate_media(reduced_motion='reduce'); pg.load(); pg.p.wait_for_function('ART.base||ART.baseNone'); still = [r for r in pg.ev(BASE_JS) if 'reduced motion' in r[0]]
    chk('with reduced motion the flags stand still', len(still) == 1 and still[0][1], still); rows += extra_rows(pg, 'base art, reduced motion'); pg.close()
    pg = Page(b, url); pg.p.route('**/' + pic, lambda r: r.abort()); pg.load(); pg.p.wait_for_function('ART.baseNone'); ok, without = pg.ev(BASE_RUN)
    chk('without the picture the drawn buildings and mines stand in, in the menus too', ok); chk('the match is the same with and without the picture', without == withpic, f'{withpic} with, {without} without')
    pg.errors[:] = [e for e in pg.errors if pic not in e]; rows += extra_rows(pg, 'base art, no picture'); pg.close()
    from urllib.parse import unquote, urlparse
    root = Path(unquote(urlparse(url).path)).parent; html = (root / 'index.html').read_text(encoding='utf-8'); sw = (root / 'sw.js').read_text(encoding='utf-8')
    chk('the picture is beside the game and in the offline list, under one name', (root / pic).exists() and f"im.src='{pic}'" in html and f"'{pic}'" in sw)
    return rows, None

def music_server(root):
    import http.server, threading, struct
    lacking, asked = set(), []
    def tone(sec): n = int(sec * 8000); return b'RIFF' + struct.pack('<I', 36 + n) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 1, 8000, 8000, 1, 8) + b'data' + struct.pack('<I', n) + (bytes(range(64, 192, 4)) * (n // 32 + 1))[:n]
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a): super().__init__(*a, directory=str(root))
        def log_message(self, *a): pass
        def do_GET(self):
            path = self.path.split('?')[0]
            if not path.startswith('/music/'): return super().do_GET()
            name = path[7:].removesuffix('.m4a'); asked.append(name)
            if name in lacking or name not in MUSIC_LEN: return self.send_error(404)
            d = tone(MUSIC_LEN[name]); self.send_response(200); self.send_header('Content-Type', 'audio/mp4'); self.send_header('Content-Length', str(len(d))); self.end_headers(); self.wfile.write(d)
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, lacking, asked

def t_music(b, url, quick):
    """The recordings in music/: when they are fetched, which one plays, where it joins, and what happens without them."""
    from urllib.parse import unquote, urlparse
    page = Path(unquote(urlparse(url).path)); srv, lacking, asked = music_server(page.parent); home = f'http://127.0.0.1:{srv.server_port}/'
    pg = Page(b, home + page.name); pg.p.set_default_timeout(15000); rows = []; ev = pg.ev; wait = pg.p.wait_for_timeout
    def chk(n, ok, d=''): rows.append(('music', n, bool(ok), '' if ok else str(d)[:300]))
    def until(js, ms=8000):
        try: pg.p.wait_for_function(js, timeout=ms); return True
        except Exception: return False
    at = lambda: ev("(()=>{const F=SND.st.file,p=F.cur;return {mode:F.mode,name:p&&p.n,pos:p&&p.seg.pos+SND.st.ctx.currentTime-p.seg.at,here:[...F.buf.keys()],rest:F.rest-SND.st.ctx.currentTime,tune:SND.st.band.mode,bars:!!SND.st.band.plan}})()")
    alone = lambda: ev("(ui.demo={ids:[]},0)")                   # the page no longer says what to play: the check does
    def play(mode, name, pos, opt='{}'): ev("SND.music('none')"); wait(700); ev(f"(SND.st.file.pos['{name}']={pos},SND.st.file.rest=0,SND.music('{mode}',{opt}))"); return until(f"SND.playing()==='{name}'")
    beside = page.parent / 'music'
    if beside.is_dir(): gap = [n for n in MUSIC_LEN if not (beside / (n + '.m4a')).is_file()]; chk('music/ holds all ten recordings', not gap, gap)
    # fetched only when needed
    pg.load(); wait(500); chk('nothing is fetched before the first tap', not asked, asked); pg.p.tap('#mHelp'); ok = until("SND.playing()==='opening'"); chk('the first tap brings the opening, and only that', ok and asked == ['opening'], (asked, at())); pg.p.tap('#pBack')
    wait(600); a = at(); chk('another page does not start it again', a['name'] == 'opening' and a['pos'] > .6, a)
    # the opening hands over to the tavern, which goes round
    alone(); play('menu', 'opening', 128.6); ok = until("SND.playing()==='tavern'"); a = at(); chk('the opening hands over to the tavern on its last chord', ok and a['pos'] < 1.5 and 'opening' not in a['here'], a)
    for mode, name in (('menu', 'tavern'), ('calm', 'camp'), ('march', 'march'), ('road', 'road'), ('band', 'band')):
        T = ev(f"SND.TRACK['{name}']"); play(mode, name, T['to'] - 1.6); wait(2600); a = at(); chk(f'{name} goes back to {T["from"]} s', a['name'] == name and T['from'] < a['pos'] < T['from'] + 3, a)
        chk(f'{name} fits its file', T['from'] > .04 and T['to'] + .02 < MUSIC_LEN[name], T)
    a = at(); chk('in a match the menu’s pieces are let go', not {'opening', 'tavern'} & set(a['here']), a)
    play('fight', 'fight', 71.2); wait(2600); a = at(); chk('the fight piece ends and begins again', a['name'] == 'fight' and 0 < a['pos'] < 3, a)
    play('calm', 'camp', 50); wait(500); ev("SND.music('fight')"); until("SND.playing()==='fight'"); ev("SND.music('calm')"); until("SND.playing()==='camp'"); a = at(); chk('back from a fight, the camp goes on where it was', 50 < a['pos'] < 53, a)
    play('calm', 'camp', 95); ev("SND.st.file.cur.pass=1"); wait(3000); a = at(); chk('after two rounds the camp rests, and the tune does not fill the gap', a['name'] is None and a['rest'] > 15 and not a['bars'], a)
    ev("SND.music('fight')"); chk('a fight does not wait for the rest', until("SND.playing()==='fight'", 1500), at())
    # the card battle ends with its clock
    bad = ev("""(()=>{const T=SND.TRACK.gauntlet,J=T.to-T.from,bad=[];for(const len of [45,60,90,120,150,180,210,225,240,300,420])for(let at=0;at<len-6;at+=3.7){const q=SND.cue({at,len}),left=q.left?T.to-q.pos+(q.left-1)*J+T.end-T.from:T.end-q.pos;if(q.pos<0||q.left&&q.pos>=T.to||Math.abs(at+left-(len-2.1))>.02)bad.push([len,at,q.pos,q.left,at+left])}return bad})()"""); chk('the Gauntlet piece ends two seconds before time, whatever the clock and wherever it is picked up', not bad, bad[:3])
    play('cards', 'gauntlet', 0, '{clock:{at:83.5,len:180}}'); wait(4500); a = at(); chk('and its jump is made', a['name'] == 'gauntlet' and 40 < a['pos'] < 46, a)
    # volume
    ev("SND.set('music',0)"); wait(900); chk('with the slider at nothing it stops', at()['name'] is None, at()); n = len(asked); ev("SND.music('march')"); wait(600); chk('and nothing is fetched', len(asked) == n, asked[n:]); ev("SND.set('music',45)"); chk('and turned up it is back', until("SND.playing()==='march'"), at())
    # in real matches
    def match(spec, secs=3): ev("SND.music('none')"); ev("(s)=>{ui.demo=null;RG.start(s);RG.drive(" + str(secs) + ");ui.paused=false;hearPlace();ui.paused=true;ui.demo={ids:[]}}", spec)
    for spec, name in (({'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'easy', 'seed': 5}, 'camp'), ({'mode': 'td', 'waves': 10, 'seed': 5}, 'road'), ({'mode': 'warband', 'id': 5, 'heroes': 4}, 'band'), ({'mode': 'gauntlet', 'level': 'easy', 'seed': 5}, 'gauntlet')):
        match(spec); chk(f"{spec['mode']} plays {name}", until(f"SND.playing()==='{name}'"), at())
    match({'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'easy', 'seed': 5})
    r = ev("""(()=>{const o={},G=DDWC.G,K=G.ents.find(e=>e.owner===0&&e.type==='keep'),now=()=>{hearPlace.look=0;hearPlace.mar=hearPlace.war=-99;SND.st.heat=0;ui.demo=null;ui.paused=false;hearPlace();ui.paused=true;const m=SND.st.file.mode;ui.demo={ids:[]};return m};ui.fog=true;o.still=now();
      const go=(own,x,y)=>{const u=[0,1,2,3,4].map(i=>spawnUnit('warrior',own,x+i*12,y));u.forEach(q=>q.order={t:'move',x:x+300,y});return u}, far=()=>{for(let y=0;y<MH;y++)for(let x=0;x<MW;x++)if(!seeAt(x*32+16,y*32+16)&&Math.hypot(x*32-K.x,y*32-K.y)>600)return [x*32+16,y*32+16]};
      let u=go(0,K.x,K.y+60);o.home=now();u.forEach(q=>{q.x+=600});o.out=now();u.forEach(q=>kill(q));G.ents=G.ents.filter(e=>!u.includes(e));const f=far();u=go(1,f[0],f[1]);o.hidden=now();u.forEach((q,i)=>{q.x=K.x+40+i*10;q.y=K.y+80});o.seen=now();u.forEach(q=>{q.order={t:'idle'}});
      SND.st.heat=20;ui.demo=null;ui.paused=false;hearPlace();o.fight=SND.st.file.mode;ui.paused=true;hearPlace();o.pause=SND.st.file.mode;ui.demo={ids:[]};return o})()""")
    chk('an attack is a march: your own once it is away from the Keep, red’s only once you can see it', r == {'still': 'calm', 'home': 'calm', 'out': 'march', 'hidden': 'calm', 'seen': 'march', 'fight': 'fight', 'pause': 'none'}, r)
    # the end of a match
    spec = {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'easy', 'seed': 5}
    fall = lambda own: ev(f"(()=>{{const got=[],f=SND.play;SND.play=(k,o)=>{{got.push(k);return f(k,o)}};ui.demo=null;kill(DDWC.G.ents.find(e=>e.type==='keep'&&e.owner==={own}));DDWC.fast(.2);SND.play=f;return got}})()")
    for own, name, old in ((1, 'win', 'victory'), (0, 'defeat', 'defeat')):
        match(spec); ev("SND.soon(['win','defeat'])"); until("SND.st.file.buf.has('win')&&SND.st.file.buf.has('defeat')"); got = fall(own); wait(700); chk(f'the closing bars for a {name}, in place of the old ones', at()['name'] == name and old not in got, (at(), got))
    chk('and then quiet', until("!SND.playing()", 16000) and at()['mode'] == 'none', at())
    match(spec); ev("SND.soon(['defeat'])"); until("SND.st.file.buf.has('defeat')"); fall(0); wait(400); ev("(secondWind(),hideCard(),ui.paused=false,hearPlace(),ui.paused=true,ui.demo={ids:[]})"); chk('a second wind stops them and goes on with the match', until("SND.playing()==='camp'", 4000), at())
    # the Sound page
    pg.load(); pg.p.tap('#sPage'); until("SND.playing()==='opening'"); wait(1200)
    for d in ev("Object.keys(DEMOS).filter(k=>k.startsWith('m_'))"): ev(f"document.querySelector('[data-demo={d}]').click()"); chk('on the Sound page · ' + d[2:], until(f"SND.playing()==='{d[2:]}'") and at()['pos'] < 2, at()); ev(f"document.querySelector('[data-demo={d}]').click()")
    a = at(); chk('with one piece in memory at a time', len(a['here']) <= 2, a); chk('and then the menu goes on where it was', until("SND.playing()==='opening'") and at()['pos'] > 1, at())
    # without the files, or some of them: the tune of today
    lacking.update(MUSIC_LEN); asked.clear(); pg.load(); pg.p.tap('#mHelp'); ok = until("SND.st.band.mode==='menu'&&!!SND.st.band.plan", 45000); chk('without the files the flute and the lute play', ok and at()['name'] is None, at()); n = len(asked); wait(1500); chk('and the files are not asked for again and again', len(asked) == n <= 2, asked)
    match(spec); wait(300); chk('in a match too', at()['tune'] == 'calm' and at()['name'] is None, at()); got = fall(0); chk('and at its end', 'defeat' in got, got)
    lacking.clear(); lacking.add('fight'); pg.load(); pg.p.tap('#mHelp'); wait(400); match(spec); until("SND.playing()==='camp'"); ev("SND.music('fight',{tune:'fight'})"); ok = until("!SND.playing()&&SND.st.band.mode==='fight'&&!!SND.st.band.plan", 45000); chk('with one file missing only that one falls back', ok, at()); ev("SND.music('calm')"); chk('and the next is there', until("SND.playing()==='camp'"), at())
    # muted players fetch nothing; the match does not know
    ev("(ui.demo=null)"); pg.load(); pg.p.tap('#sMute'); asked.clear(); pg.load(keep=True); pg.p.tap('#mHelp'); wait(800); chk('muted, nothing is fetched', not asked, asked)
    lacking.clear(); spec = {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 4242}; secs = 240 if quick else 420
    def through(heard):
        pg.load(); pg.p.tap('#mHelp') if heard else None; wait(800); ev("(s)=>RG.start(s)", spec); got = ev(f"(async()=>{{const names=new Set();let n=0;while(!DDWC.G.over&&DDWC.G.time<{secs}-1e-6){{RG.step();DDWC.fast(1);ui.demo=null;ui.paused=false;hud();hearPlace();ui.paused=true;ui.demo={{ids:[]}};if(SND.playing())names.add(SND.playing());if(++n%40===0)await new Promise(r=>setTimeout(r,20))}}return [RG.fingerprint(),RG.summary(),[...names]]}})()"); return got
    U, B = through(False), through(True)
    chk('a match with music ends as the silent one', B[:2] == U[:2] and not U[2] and 'camp' in B[2], f'{B} vs {U}')
    away = [u for u in pg.outside if not u.startswith(home)]; chk('every request goes to our own address', not away, away); pg.outside.clear(); pg.errors[:] = [e for e in pg.errors if 'music/' not in e]
    rows += extra_rows(pg, 'music'); pg.close(); srv.shutdown(); return rows, None

UP_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':JSON.stringify(d===undefined?'':d).slice(0,300)]),G=()=>DDWC.G;
 // written out here on purpose, not read from the game
 const COST={farm:[[40,10],[60,20]],training:[[80,40],[140,70]],forge:[[60,60],[110,110]],tower:[[70,60],[130,110]],tavern:[null,[140,100]]}, TIME={farm:[10,14],training:[20,28],forge:[20,28],tower:[16,24],tavern:[0,28]};
 const SK={mode:'skirmish',map:'wildwood',size:'small',level:'normal',seed:5,idle:true};
 const go=(s,hall)=>{RG.start(s||SK);const P=G().players[0];P.ore=P.timber=50000;if(hall!=null)P.up.hall=hall;return P};
 const put=(t,o)=>{const d=BLD[t],q=findSpot(o||0,d.w,d.h);return placeBuilding(t,o||0,q.tx,q.ty,true)};
 const wait=(f,max)=>{const t0=G().time;while(f()&&G().time-t0<(max||200))RG.drive(Math.round(G().time)+1);return Math.round(G().time-t0)};
 const TYPES=['farm','training','forge','tower','tavern'];
 {const bad=[];for(const s of [{mode:'warband',id:5,heroes:4},{mode:'ladder',id:16,seed:5}]){RG.start(s);const P=G().players[0];if(P){P.ore=P.timber=50000;P.up&&(P.up.hall=2)}for(const e of G().ents)if(e.kind==='bld'&&(bldNext(e)||upgrade(e.owner,e)===null||e.up))bad.push([s.mode,e.type])}
  chk('The Warband and The Gauntlet have no building levels',!bad.length,bad)}
 // tower defence: its own table, written out here on purpose
 {const TC={farm:[[40,10],[60,20]],forge:[[60,10],[110,15]],tower:[[70,10],[120,15]]},TT={farm:[10,14],forge:[20,28],tower:[16,24]},TD={mode:'td',waves:10,seed:5,idle:true},bad=[];
  for(const t in TC)for(const h of [0,1,2]){go(TD,h);const b=put(t);for(const l of [1,2]){b.lvl=l;b.up=null;const r=upgrade(0,b),w=l<=h?null:'Needs Keep upgrade '+(l===1?'I':'II');if(r!==w)bad.push([t,h,l,r])}}
  for(const t in TC)for(const to of [2,3]){const P=go(TD,2),b=put(t);if(to===3)b.lvl=2;const o=P.ore,w=P.timber,r=upgrade(0,b);if(r!==null||o-P.ore!==TC[t][to-2][0]||w-P.timber!==TC[t][to-2][1])bad.push([t,to,r,o-P.ore,w-P.timber]);const s=wait(()=>b.up);if(Math.abs(s-TT[t][to-2])>1||b.lvl!==to)bad.push([t,to,'time',s,b.lvl])}
  go(TD,2);{const b=put('farm');b.lvl=3;if(upgrade(0,b)!=='Nothing to upgrade here')bad.push('past 3');const k=G().ents.find(e=>e.type==='keep');if(upgrade(0,k)!=='Nothing to upgrade here')bad.push('keep')}
  {const P=go(TD,0),k=G().ents.find(e=>e.type==='keep'),l=[];for(let i=0;i<2;i++){const o=P.ore,w=P.timber;research(0,k,'hall');l.push(o-P.ore,w-P.timber);wait(()=>k.research)}if(l.join()!=='300,100,500,150'||P.up.hall!==2)bad.push(['Keep upgrade',l,P.up.hall])}
  chk('tower defence: Tower, Forge and Farm go to level 3 at their own prices, and the Keep is the gate there too',!bad.length,bad)}
 {const l=[],f=[],c=[];for(const lv of [1,2,3]){go({mode:'td',waves:10,seed:5,idle:true},2);const b=put('tower'),hp=b.maxHp;b.lvl=lv;const u=spawnUnit('warrior',1,b.x+40,b.y);u.maxHp=u.hp=9999;u.order={t:'hold'};b.cd=0;let n=0;while(u.hp===9999&&n++<200)updateBuilding(b,.05);l.push(9999-u.hp);
   const q=put('forge');q.lvl=lv;research(0,q,'weapons');f.push(wait(()=>q.research));const a=supplyCap(0);put('farm').lvl=lv;c.push(supplyCap(0)-a);select([b.id]);hud();if(!new RegExp('\\b'+Math.round(14*[1,1.2,1.4][lv-1])+'\\b').test(document.getElementById('info').innerText))l.push('info '+document.getElementById('info').innerText)}
  go({mode:'td',waves:10,seed:5,idle:true},2);const t=put('tower'),h=t.maxHp;upgrade(0,t);wait(()=>t.up);
  chk('tower defence: a Tower hits 20%, then 40% harder and gains no health, a Forge researches 25% and 50% faster, a Farm makes room for 8, 12 and 16',l.length===3&&Math.abs(l[1]/l[0]-1.2)<1e-9&&Math.abs(l[2]/l[0]-1.4)<1e-9&&t.maxHp===h&&Math.abs(f[0]-30)<=1&&Math.abs(f[1]-24)<=1&&Math.abs(f[2]-20)<=1&&c.join()==='8,12,16',[l,f,c,t.maxHp,h])}
 {go({mode:'td',waves:10,seed:5,idle:true},2);G().freeTowers=1;const q=RG.TDB.spots()[0],r=build(0,'tower',q.tx,q.ty,[]),b=G().ents.find(e=>e.type==='tower'&&e.owner===0);const ic=bldIcon('tower'),look=b&&(render(),bldArt(b));select([b.id]);hud();const B=[...document.querySelectorAll('#cmds button')].find(x=>/Upgrade to level/.test(x.innerText)),tx=B?B.innerText.replace(/\s+/g,' '):'',pi=B&&B.querySelector('[data-ic]').dataset.ic;B&&B.click();wait(()=>b.up);render();
  chk('tower defence: a free Tower arrives at level 1, whatever the Keep, and the button then takes it to level 2 in looks too',r===null&&b.done&&look==='tower1'&&ic==='b:tower:1'&&/Upgrade to level 2/.test(tx)&&/70/.test(tx)&&/\+20% damage/.test(tx)&&pi==='b:tower:2'&&b.lvl===2&&bldArt(b)==='tower2',[r,look,ic,tx,pi,b.lvl,bldArt(b)])}
 {const l=[],bad=[];for(const M of [...WB_MISSIONS.map(m=>m.id)]){RG.start({mode:'warband',id:M,heroes:4});ui.fog=false;render();for(const e of G().ents)if(e.kind==='bld'){l.push(M+bldArt(e));if(e.lvl||e.up||e.type==='tower'&&(e.maxHp!==300||bldGain(e,'dmg')!==1))bad.push([M,e.type,e.lvl,e.maxHp])}ui.fog=true}
  {let d=20811;while(dailyPlan(d).id!=='band')d++;RG.start({mode:'daily',day:d});for(const e of G().ents)if(e.type==='tower'&&stageLive(e)!==1)bad.push('daily')}
  chk('The Warband: camp towers look like level 2 on missions 5 and 6 only, and are as strong as they always were',!bad.length&&JSON.stringify([...new Set(l)].filter(x=>/tower/.test(x)))===JSON.stringify(['2tower1','3tower1','4tower1','5tower2','6tower2'])&&l.filter(x=>/keep/.test(x)).every(x=>/keep1/.test(x)),[l,bad])}
 {const bad=[];go(SK,0);for(const t of TYPES){const b=put(t),r=upgrade(0,b);if(r!=='Needs Keep upgrade '+(t==='tavern'?'II':'I')||b.up)bad.push([t,r])}
  go(SK,1);for(const t of TYPES){const b=put(t),r=upgrade(0,b);if(t==='tavern'?r!=='Needs Keep upgrade II':r!==null)bad.push([t,1,r]);if(t!=='tavern'){b.lvl=2;b.up=null;const r2=upgrade(0,b);if(r2!=='Needs Keep upgrade II')bad.push([t,'to 3',r2])}}
  go(SK,2);for(const t of TYPES){const b=put(t);b.lvl=3;const r=upgrade(0,b);if(r!=='Nothing to upgrade here')bad.push([t,'past 3',r])}
  {const k=G().ents.find(e=>e.type==='keep'&&e.owner===0),r=upgrade(0,k);if(r!=='Nothing to upgrade here')bad.push(['keep',r])}
  chk('the Keep is the gate: no building passes its side\u2019s tier, none passes level 3, and a Keep has no level',!bad.length,bad)}
 {const bad=[];for(const [n,top] of [[3,1],[9,2],[15,3]]){go({mode:'campaign',n,idle:true},2);G().players[0].up.hall=Math.min(2,G().maxTier-1);for(const t of ['farm','tower']){const b=put(t);for(let l=1;l<3;l++){b.lvl=l;b.up=null;const r=upgrade(0,b);select([b.id]);hud();const has=[...document.querySelectorAll('#cmds button')].some(x=>/Upgrade to level/.test(x.innerText));if(l+1<=top?r!==null||!has:r!=='Not in this match'||has)bad.push([n,t,l,r,has])}}}
  chk('campaign: a level\u2019s science limit holds for buildings too, and what it never reaches is not offered',!bad.length,bad)}
 {const bad=[];for(const t of TYPES)for(const to of t==='tavern'?[3]:[2,3]){const P=go(SK,2),b=put(t);if(to===3&&t!=='tavern')b.lvl=2;const o=P.ore,w=P.timber,r=upgrade(0,b),c=COST[t][to-2];if(r!==null||o-P.ore!==c[0]||w-P.timber!==c[1]||!b.up||b.up.to!==to)bad.push([t,to,r,o-P.ore,w-P.timber]);const o2=P.ore;if(upgrade(0,b)!=='Already being upgraded'||P.ore!==o2)bad.push([t,to,'twice']);const s=wait(()=>b.up);if(Math.abs(s-TIME[t][to-2])>1||b.lvl!==to||b.up)bad.push([t,to,'time',s,b.lvl])}
  {const P=go(SK,1),b=put('farm');P.ore=39;const r=upgrade(0,b);if(r!=='Not enough resources'||P.ore!==39||b.up)bad.push(['poor',r])}
  {go(SK,1);const q=findSpot(0,2,2),b=placeBuilding('farm',0,q.tx,q.ty,false),r=upgrade(0,b);if(r!=='Still under construction')bad.push(['site',r])}
  chk('each upgrade costs its price once, takes its time, and is refused without the ore or on a building site',!bad.length,bad)}
 {const P=go(SK,2),a=supplyCap(0),f=put('farm'),l=[supplyCap(0)-a];f.lvl=2;l.push(supplyCap(0)-a);f.lvl=3;l.push(supplyCap(0)-a);for(let i=0;i<8;i++)put('farm').lvl=3;l.push(supplyCap(0),supplyMax(0));
  chk('a Farm makes room for 8, 12 and 16, and the army limit still comes from the Keep',JSON.stringify(l.slice(0,3))==='[8,12,16]'&&l[3]===l[4]&&l[4]===80,l)}
 {const l=[];for(const lv of [1,2,3]){go(SK,2);const b=put('training');b.lvl=lv;put('farm');train(0,b,'warrior');l.push(wait(()=>b.queue.length))} const f=[];for(const lv of [1,2,3]){const P=go(SK,2),b=put('forge');b.lvl=lv;research(0,b,'weapons');f.push(wait(()=>b.research))}
  const near=(a,b)=>Math.abs(a-b)<=1;chk('a Training Ground trains, and a Forge researches, 25% and 50% faster',near(l[0],13)&&near(l[1],13/1.25)&&near(l[2],13/1.5)&&l[0]>l[1]&&l[1]>l[2]&&near(f[0],30)&&near(f[1],30/1.25)&&near(f[2],30/1.5)&&f[0]>f[1]&&f[1]>f[2],[l,f])}
 {const l=[];for(const lv of [1,2,3]){go(SK,2);const b=put('tower'),g=G();b.lvl=lv;const u=spawnUnit('warrior',1,b.x+40,b.y);u.maxHp=u.hp=9999;u.order={t:'hold'};b.cd=0;const h=u.hp;let n=0;while(u.hp===h&&n++<200)updateBuilding(b,.05);l.push(+(h-u.hp).toFixed(3))}
  go(SK,2);const b=put('tower');b.hp=200;upgrade(0,b);wait(()=>b.up);const h2=[b.hp,b.maxHp];upgrade(0,b);wait(()=>b.up);
  chk('a Tower hits half as hard again, then twice as hard, and gains 250 and 500 health, keeping the wounds it had',Math.abs(l[1]/l[0]-1.5)<1e-9&&Math.abs(l[2]/l[0]-2)<1e-9&&h2[0]===450&&h2[1]===750&&b.hp===700&&b.maxHp===1000,[l,h2,b.hp,b.maxHp])}
 {const l=[];for(const lv of [1,3]){const P=go(SK,2),b=put('tavern');put('farm');b.lvl=lv;const t=trainList(b)[0];train(0,b,t);wait(()=>b.queue.length);const h=G().ents.find(e=>e.kind==='unit'&&e.owner===0&&UNIT[e.type].hero);l.push(h?h.maxHp/UNIT[h.type].hp:0,h?h.hp===h.maxHp:0)}
  go(SK,2);const b=put('tavern');chk('a Tavern has one step, to level 3, and its heroes then have 15% more health',l[0]===1&&Math.abs(l[2]-1.15)<0.005&&l[1]&&l[3]&&bldNext(b)===3,l)}
 {go(SK,2);const b=put('training');put('farm');train(0,b,'warrior');const n0=G().ents.filter(e=>e.type==='warrior'&&e.owner===0).length,r=upgrade(0,b),t=train(0,b,'warrior'),q=b.queue.length;wait(()=>b.queue.length);const n1=G().ents.filter(e=>e.type==='warrior'&&e.owner===0).length;
  const f=put('forge');upgrade(0,f);const r2=research(0,f,'weapons'),w0=G().players[0].up.weapons;wait(()=>f.research||f.up||b.up);
  chk('a building works on while it is upgraded: it trains and researches as before',r===null&&t===null&&q===2&&n1===n0+2&&r2===null&&G().players[0].up.weapons===w0+1&&b.lvl===2&&f.lvl===2,[r,t,q,n1-n0,r2,b.lvl,f.lvl])}
 {go(SK,2);const b=put('farm'),g=G(),rand=g.rand;let n=0;g.rand=()=>{n++;return rand()};upgrade(0,b);for(let i=0;i<400;i++)updateBuilding(b,.05);g.rand=rand;const lv=b.lvl;const c=put('farm');upgrade(0,c);kill(c);RG.drive(Math.round(g.time)+20);
  chk('an upgrade uses none of the match\u2019s chance, and a building lost during one is simply lost',n===0&&lv===2&&!g.ents.includes(c)&&!g.byId.get(c.id),[n,lv])}
 {const P=go(SK,1),b=put('tower');ui.fog=false;select([b.id]);hud();const btn=()=>[...document.querySelectorAll('#cmds button')].find(x=>/Upgrade to level/.test(x.innerText)),B=btn(),tx=B?B.innerText.replace(/\s+/g,' '):'',ic=B&&B.querySelector('[data-ic]')?B.querySelector('[data-ic]').dataset.ic:'';
  const art0=bldArt(b);B&&B.click();hud();const B2=btn(),busy=B2?B2.innerText.replace(/\s+/g,' '):'',info1=document.getElementById('info').innerText;render();const bar=b.up&&b.up.prog===0;wait(()=>b.up);hud();render();const info2=document.getElementById('info').innerText.replace(/\s+/g,' '),B3=btn(),l3=B3?B3.innerText.replace(/\s+/g,' '):'';
  chk('the Upgrade button shows the next look, the price and the bonus, starts the upgrade, and the building then shows its level',/Upgrade to level 2/.test(tx)&&/70/.test(tx)&&/60/.test(tx)&&/\+50% damage/.test(tx)&&ic==='b:tower:2'&&bar&&/Upgrading/.test(busy)&&/upgrading/.test(info1)&&art0==='tower1'&&bldArt(b)==='tower2'&&/Level 2/.test(info2)&&/Upgrade to level 3/.test(l3)&&/Needs Keep upgrade II/.test(l3),[tx,ic,busy,info1,info2,l3,bldArt(b)]);ui.fog=true}
 {go(SK,2);const e=put('farm',1),f=G().fog,see=v=>{f.vis.fill(0);if(v)for(let y=e.ty;y<e.ty+2;y++)for(let x=e.tx;x<e.tx+2;x++)f.vis[idx(x,y)]=1;render();const k=known(e);return k?(k.ghost?'g':'')+bldArt(k):null},l=[];see(1);f.mem.set(e.id,{...e,queue:[],research:null,ghost:true});l.push(see(1),see(0));e.lvl=2;l.push(see(0));l.push(see(1));e.lvl=3;l.push(see(0),see(1));
  chk('a red building in the fog keeps the level it showed when last seen',JSON.stringify(l)===JSON.stringify(['farm1','gfarm1','gfarm1','farm2','gfarm2','farm3']),l)}
 {const bad=[];for(const s of [SK,{mode:'campaign',n:16,idle:false}]){RG.start({...s,idle:false});RG.drive(400);for(const e of G().ents)if(e.kind==='bld'&&e.owner===0&&(e.lvl||e.up))bad.push([s.mode,e.type,e.owner])} chk('the scripted players never upgrade a building, so they play as they always did',!bad.length,bad)}
 // red: a base of its own, ore to spare, and the clock past its first attack
 const red=(level,hall,ore,f)=>{RG.start({...SK,level});const g=G(),P=g.players[1];P.up.hall=hall;g.time=Math.max(g.time,g.ai.L.first+1);const bs=['tower','training','forge','farm','tavern'].map(t=>put(t,1));P.ore=ore;P.timber=5000;if(f)f(g,bs);aiTick();return bs};
 {const l=[];let bs=red('hard',1,5000);l.push(bs.filter(b=>b.up).map(b=>b.type+b.up.to).join());aiTick();l.push(bs.filter(b=>b.up).length);
  bs=red('hard',0,5000);l.push(bs.filter(b=>b.up).length);bs=red('hard',1,299);l.push(bs.filter(b=>b.up).length);
  bs=red('easy',1,5000);l.push(bs.filter(b=>b.up).length);bs=red('easy',2,5000);l.push(bs.filter(b=>b.up).map(b=>b.type+b.up.to).join());
  bs=red('hard',2,5000,(g,bs)=>{for(const b of bs)if(b.type!=='tavern')b.lvl=3;spawnUnit('hero_warrior',1,bs[0].x,bs[0].y+40)});l.push(bs.filter(b=>b.up).map(b=>b.type+b.up.to).join());
  bs=red('hard',1,5000,(g,bs)=>{bs[0].lvl=2;bs[1].queue.push('warrior');bs[2].research={key:'weapons',prog:0,time:30}});l.push(bs.filter(b=>b.up).map(b=>b.type+b.up.to).join());
  bs=red('hard',1,5000,g=>{g.time=g.ai.L.first-5});l.push(bs.filter(b=>b.up).length);
  chk('red upgrades one building at a time, towers first, with ore to spare and never past its tier; Easy stays a level behind; a busy building is upgraded all the same',JSON.stringify(l)===JSON.stringify(['tower2',1,0,0,0,'tower2','tavern3','training2',0]),l)}
 {RG.start({...SK,level:'hard',idle:false,size:'medium',seed:7});const g=G();g.players[1].up.hall=1;g.players[1].ore=3000;g.players[1].timber=3000;g.time=g.ai.L.first+1;const t=put('tower',1);RG.drive(Math.round(g.time)+60);const bad=g.ents.filter(e=>e.kind==='bld'&&e.owner===1&&(e.lvl||1)>tierOf(1));
  chk('in a match red\u2019s upgrade finishes, its Tower then hits harder, and nothing of red\u2019s passes its tier',t.lvl===2&&t.maxHp===750&&bldGain(t,'dmg')===1.5&&!bad.length,[t.lvl,t.maxHp,bad.length])}
 {const bad=[];for(const s of [{mode:'td',waves:10,seed:5},{mode:'ladder',id:16,seed:5},{mode:'warband',id:6,heroes:4}]){RG.start(s);RG.drive(200);for(const e of G().ents)if(e.kind==='bld'&&(e.lvl||e.up))bad.push([s.mode,e.type])} chk('the scripted tower defence player, The Gauntlet and The Warband never have a level, however long the match',!bad.length,bad)}
 // the words: Help, the level cards, the hint on level 9, the tier button
 {const h=helpRts().replace(/<[^>]+>/g,'');
  chk('Help explains building levels with the real numbers, and no longer says the whole base follows the Keep',/Building levels:/.test(h)&&/room for 12, then 16/.test(h)&&/25%, then 50% faster/.test(h)&&/50% harder, then twice as hard/.test(h)&&/15% more health/.test(h)&&/works on while it is upgraded/.test(h)&&/Not in The Gauntlet or The Warband/.test(h)&&!/Not in tower defence/.test(h)&&/go to level 2 and hit 20% harder, and after the next to level 3 and 40%/.test(h)&&/free ones as well/.test(h)&&!/whole base/.test(h)&&!/undefined|NaN/.test(h),h.slice(h.indexOf('Science'),h.indexOf('Science')+900))}
 chk('the cards for levels 9 and 15 say buildings can go to level 2 and 3',/buildings can go to level 2/.test(CAMPAIGN[8].news)&&/level 3 for your buildings/.test(CAMPAIGN[14].news)&&CAMPAIGN.every((L,i)=>i===8||i===14||!/level [23]/.test(L.news)),[CAMPAIGN[8].news,CAMPAIGN[14].news]);
 {localStorage.removeItem('ddwc.campaign');RG.start({mode:'campaign',n:9});const P=G().players[0],h={done:{}};P.ore=P.timber=50000;const l=[];
  put('farm');l.push(hintRule('bldup',h).join());P.up.hall=1;l.push(hintRule('bldup',h).join());const f=G().ents.find(e=>e.owner===0&&e.type==='farm');upgrade(0,f);l.push(hintRule('bldup',h).join());
  const H=HINTS.find(x=>x.id==='bldup');
  chk('level 9 hints at upgrading a building once the Keep is upgraded, and stops when one is',l.join(' ')==='false,false true,false true,true'&&H&&H.level===9&&/upgrade it too/.test(H.text),l)}
 {const nx=k=>{const P=G().players[0];return buttons([k],k,P,supplyUsed(0),supplyCap(0)).find(b=>b.cls==='next')};
  go(SK,0);const k=G().ents.find(e=>e.owner===0&&e.type==='keep'),n1=nx(k);G().players[0].up.hall=1;const n2=nx(k);G().players[0].up.hall=2;const n3=nx(k);
  RG.start({mode:'td',waves:10,seed:5});const kt=G().ents.find(e=>e.owner===0&&e.type==='keep'),nt=nx(kt);
  chk('the Keep’s "Tier" line names the building level the next Keep upgrade opens, in tower defence too',n1&&/building level 2$/.test(n1.sub)&&n2&&/building level 3$/.test(n2.sub)&&!n3&&nt&&/^building level 2$/.test(nt.sub)&&/Tier 1 · Army limit 40/.test(infoHtml([kt],kt,G().players[0])),[n1&&n1.sub,n2&&n2.sub,n3&&n3.sub,nt&&nt.sub])}
 mainMenu();return out}"""
SIEGE_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':JSON.stringify(d===undefined?'':d).slice(0,300)]),G=()=>DDWC.G,$=i=>document.getElementById(i),card=()=>$('ovCard').innerText.replace(/\s+/g,' ');
 const row=(l,ns)=>{const R=TD_LEVEL[l];return [R.waves,R.first,R.gap,R.hp,...ns.map(n=>R.size(n))].join()};
 // written out here on purpose, not read from the game
 chk('its own numbers',row('siege',[1,5,10,15,20])==='20,75,3,0.23,10,18,32,52,76',row('siege',[1,5,10,15,20]));
 chk('Easy, Normal and Hard are as they were',row('easy',[1,5,10])==='10,75,30,0.07,3,7,12'&&row('normal',[1,8,15])==='15,75,25,0.09,4,14,24'&&row('hard',[1,10,20])==='20,75,25,0.12,5,19,35'&&Object.keys(TD_LEVEL).join()==='easy,normal,hard,siege,endless',[row('easy',[1,5,10]),row('normal',[1,8,15]),row('hard',[1,10,20])]);
 {const bad=[];for(const m of ['skirmish','td']){ui.mode=m;freePlay();const b=[...document.querySelectorAll('.starts .go')].map(x=>x.id+' '+x.innerText.replace(/\s+/g,' '));if(b.length!==(m==='td'?5:3)||!!$('siegeNote')!==(m==='td')||/Siege/.test(b.join())!==(m==='td'))bad.push(b)}
  chk('the fourth button is there in tower defence only, first visit included',!bad.length&&/^Siege · 20 waves · about \d+ minutes$/.test($('go4').innerText.replace(/\s+/g,' '))&&!$('go4').disabled,bad)}
 {const l=[];for(const [id,lv] of [['go','easy'],['go2','normal'],['go3','hard'],['go4','siege']]){ui.started=false;ui.mode='td';freePlay();$(id).click();l.push(G().td.level===lv&&ui.started&&G().map==='road')}chk('each button starts its own strength',l.every(Boolean),l)}
 {ladderLoad();ui.mode='cards';freePlay();const a=/Siege/.test(card());const L=[];for(let d=20811;d<20900;d++){const P=dailyPlan(d);if(P.id==='purse'){dailyBoot(d);L.push(G().td.level+(G().td.rules?'':' no rules'))}}bonusStart(1);L.push(G().td.level+' bonus');chk('not in The Gauntlet, the daily or the campaign’s bonus',!a&&L.length>1&&!/siege/.test(L.join()),[a,L.slice(0,4)])}
 {const l=[];for(const [w,re] of [[0,/held all 20 waves/],[1,/fell on wave 3 of 20/]]){RG.start({mode:'td',level:'siege',waves:20,seed:5});RG.drive(20);G().td.wave=w?3:20;G().time=900;ui.paused=false;G().over={winner:w};hooks.onEvent('over',G().over);const t=card();l.push(re.test(t)&&/The Road · 20 waves · Siege/.test(t)&&!/undefined|NaN/.test(t)||t)}chk('the result card names it, won and lost',l.every(x=>x===true),l)}
 {RG.start({mode:'td',level:'siege',waves:20,seed:5});RG.drive(90);ui.paused=true;const P=saveLabel();chk('the pause page names it',/^Tower defence · Siege · wave 1 of 20 · /.test(P),P);RG.start({mode:'td',waves:20,seed:5});RG.drive(90);chk('and still names Hard by its waves',/^Tower defence · 20 waves · wave 1 of 20 · /.test(saveLabel()),saveLabel())}
 mainMenu();return out}"""
ENDLESS_JS = r"""()=>{const out=[],chk=(n,c,d)=>out.push([n,!!c,c?'':JSON.stringify(d===undefined?'':d).slice(0,300)]),G=()=>DDWC.G,$=i=>document.getElementById(i),card=()=>$('ovCard').innerText.replace(/\s+/g,' ');
 const K='ddwc.endless',best=()=>localStorage.getItem(K),L=TD_LEVEL.endless,H=TD_LEVEL.hard,S=TD_LEVEL.siege,go=(t=20)=>{RG.start({mode:'td',level:'endless',seed:5});RG.drive(t)},two=x=>Math.round(x*100)/100;
 // the Keep falls while wave n is out
 const fall=n=>{go();G().td.wave=n;G().td.next=null;G().time=900;ui.paused=false;kill(G().ents.find(e=>e.type==='keep'&&e.owner===0));DDWC.fast(.1);return card()};
 // written out here on purpose, not read from the game
 const now=[1,10,11,15,16,20,25,26,40].map(n=>[L.size(n),two(L.tough(n)),L.rest(n),two(L.pace(n))].join('/')).join(' ');
 chk('its own numbers',L.first===75&&L.waves===Infinity&&now==='5/1/25/0.9 19/2.08/12/0.9 23/2.33/3/0.87 39/3.33/3/0.75 43/3.58/3/0.72 59/3.82/3/0.6 79/4.39/3/0.6 80/4.66/3/0.6 80/14.74/3/0.6',now);
 {const bad=[];for(let n=1;n<=10;n++)if(L.size(n)!==H.size(n)||Math.abs(L.tough(n)-(1+H.hp*(n-1)))>1e-9||n<10&&L.rest(n)!==H.gap||L.pace(n)!==.9)bad.push(n);chk('up to wave 10 it is Hard',!bad.length,bad)}
 {const bad=[];for(let n=2;n<=300;n++)if(!(L.tough(n)>L.tough(n-1))||L.size(n)<L.size(n-1)||L.size(n)>80||L.rest(n)<3||L.pace(n)<.6)bad.push(n);chk('it grows at every wave, and never sends more than 80 troops',!bad.length,bad)}
 localStorage.removeItem(K);
 {const b=()=>[...document.querySelectorAll('.starts .go')].map(x=>x.innerText.replace(/\s+/g,' '));ui.mode='skirmish';freePlay();const a=b();ui.mode='td';freePlay();const c=b();localStorage.setItem(K,'1');freePlay();const d=b();localStorage.setItem(K,'29');freePlay();const e=b();localStorage.removeItem(K);
  chk('the fifth button, in tower defence only, says your best once there is one',!/Endless/.test(a.join())&&c[4]==='Endless · waves without end'&&d[4]==='Endless · your best: 1 wave'&&e[4]==='Endless · your best: 29 waves'&&e.length===5,[a,c,d,e])}
 {ui.started=false;ui.mode='td';freePlay();$('go5').click();chk('it starts an Endless match on The Road',G().td.level==='endless'&&ui.started&&G().map==='road',G().td.level)}
 {go(74);const t=[];const say=()=>$('toast').textContent;DDWC.fast(3);hud();t.push(say());const n1=$('nWave').textContent;ui.paused=true;const P=saveLabel();G().td.wave=24;G().td.next=G().time;G().td.queue=[];DDWC.fast(.1);hud();t.push(say());
  chk('nothing says "of N": the counter, the message and the pause page',n1==='1'&&$('nWave').textContent==='25'&&t[0]==='Wave 1'&&t[1]==='Wave 25 · a hero leads it'&&/^Tower defence · Endless · wave 1 · \d+:\d\d$/.test(P),[n1,t,P]);
  chk('a hero leads every fifth wave for good, and the wave is as big as it should be',G().td.queue.length===80-1&&/^hero_/.test(G().td.queue[G().td.queue.length-1]),G().td.queue.length)}
 {go();const D=G().td;D.wave=400;D.next=null;D.queue=[];DDWC.fast(.1);const ore=G().players[0].ore,a=!G().over&&D.next!=null,b=sendWave();chk('no wave is the last, and the next can always be called early',a&&b>=3&&G().players[0].ore===ore+b,[G().over,D.next,b]);DDWC.fast(.1);chk('and it comes',D.wave===401&&D.queue.length>70,D.wave)}
 {const a=fall(12),w=best(),win=document.querySelector('.result').className,b=fall(9),x=best(),c=fall(12),d=fall(14),y=best();
  chk('the result card: waves held, a new best, or the best so far',/You held 11 waves\. A new best!/.test(a)&&/You held 8 waves\. Your best is 11\./.test(b)&&/You held 11 waves\. Your best is 11\./.test(c)&&/You held 13 waves\. A new best!/.test(d),[a,b,c,d]);
  chk('the record is kept, and only a better run changes it',w==='11'&&x==='11'&&y==='13',[w,x,y]);
  chk('it is not a defeat',/ENDLESS/i.test(document.querySelector('.result h1').textContent)&&win==='result win'&&![a,b].some(t=>/defeat|Infinity|undefined|NaN| of \d/i.test(t)),[win,b]);
  const F=shareFacts();chk('the share picture says so too',F.brag==='13 waves held · Endless'&&F.out==='Endless'&&F.won,F);
  $('go').click();chk('Play again starts another',!G().over&&G().td.level==='endless'&&G().td.wave===0&&ui.started,G().td)}
 {localStorage.removeItem(K);const a=fall(1);chk('a run that held nothing sets no record',/You held 0 waves\./.test(a)&&!/best/.test(a)&&best()===null,[a,best()]);go();G().td.wave=40;mainMenu();chk('leaving a run sets none either',best()===null,best())}
 {const l=[];for(const v of ['x','-3','2.5','null','1e999','[]','']){localStorage.setItem(K,v);l.push(endlessBest())}localStorage.setItem(K,'7');l.push(endlessBest());localStorage.removeItem(K);chk('a broken record reads as none',l.join()==='0,0,0,0,0,0,0,7',l)}
 {fall(12);const w=secondWind();hideCard();ui.paused=true;DDWC.fast(13);chk('a second wind goes on with the wave that broke through',w&&!G().over&&G().td.wave===12&&G().td.queue.length>0,[w,G().td.wave]);localStorage.removeItem(K)}
 // Towers on both sides of the last stretch wall in the spot the troops make for: they must come all the same
 {go(1);let n=0;for(const y of [18,23])for(const x of [7,9,11,13])if(canPlace('tower',x,y)){placeBuilding('tower',0,x,y,true);n++}const k=G().ents.find(e=>e.type==='keep'),shut=!findPath(62*32,6.5*32,k.x,k.y);DDWC.fast(260);chk('Towers all round the Keep do not stop the waves at the gate',shut&&G().td.wave>=2,[n,shut,G().td.wave,G().ents.filter(e=>e.owner===1).map(e=>e.x/32|0)])}
 {const r=[];for(const lv of ['easy','normal','hard','siege']){boot(7,lv,'road');ui.started=true;ui.paused=true;let n=0;for(const y of [18,23])for(const x of [7,9,11,13])if(canPlace('tower',x,y)){placeBuilding('tower',0,x,y,true);n++}const k=G().ents.find(e=>e.type==='keep'),shut=!findPath(62*32,6.5*32,k.x,k.y);DDWC.fast(400);r.push([lv,n,shut,G().td.wave,G().over?1:0])}chk('nor in Easy, Normal, Hard or Siege',r.every(x=>x[1]===8&&x[2]&&(x[3]>=2||x[4])),r)}
 {ladderLoad();ui.mode='cards';freePlay();const L=[];for(let d=20811;d<20900;d++)if(dailyPlan(d).id==='purse'){dailyBoot(d);L.push(G().td.level)}bonusStart(1);L.push(G().td.level);chk('not in the daily or the campaign’s bonus',L.length>1&&!/endless/.test(L.join()),L)}
 mainMenu();return out}"""
def t_endless(b, url, quick):
    """Tower defence with no last wave: its numbers, its button, its record and its words, and that it never ends but with the Keep."""
    pg = Page(b, url); pg.load(); rows = [('endless', n, ok, d) for n, ok, d in pg.ev(ENDLESS_JS)]; rows += extra_rows(pg, 'endless'); pg.close()
    for size in ((393, 852), (820, 1180), (1180, 820)):
        pg = Page(b, url, size); pg.load(); r = pg.ev("()=>{ui.mode='td';freePlay();return [...document.querySelectorAll('.starts .go')].map(x=>{const r=x.getBoundingClientRect();return [r.top|0,r.bottom|0]})}")
        rows.append(('endless', f'all five buttons are in view without scrolling, {size[0]}x{size[1]}', len(r) == 5 and all(a >= 0 and z <= size[1] for a, z in r), str(r))); pg.close()
    return rows, None
def t_siege(b, url, quick):
    """The fourth tower defence strength: its numbers, its button, its name everywhere, and the three others left alone."""
    pg = Page(b, url); pg.load(); rows = [('siege', n, ok, d) for n, ok, d in pg.ev(SIEGE_JS)]; rows += extra_rows(pg, 'siege'); pg.close(); return rows, None
def t_upgrades(b, url, quick):
    """A building's own level: the rules, the button, and a save."""
    g = 'building levels'; pg = Page(b, url); pg.load(); pg.p.wait_for_function('ART.base||ART.baseNone'); rows = [(g, n, ok, d) for n, ok, d in pg.ev(UP_JS)]; pg.p.wait_for_load_state('networkidle'); pg.p.wait_for_timeout(600); pg.p.wait_for_load_state('networkidle')      # the menu's pictures, or leaving the page cuts them off
    # a save keeps a level and an upgrade under way
    pg.load(); pg.ev("(s)=>RG.start(s)", {'mode': 'skirmish', 'map': 'wildwood', 'size': 'small', 'level': 'normal', 'seed': 5, 'idle': True})
    pg.ev("(()=>{const G=DDWC.G,P=G.players[0];P.ore=P.timber=5000;P.up.hall=2;const put=t=>{const d=BLD[t],q=findSpot(0,d.w,d.h);return placeBuilding(t,0,q.tx,q.ty,true)};const a=put('farm');a.lvl=3;const t=put('tower');upgrade(0,t);RG.drive(5);localStorage.setItem('regress.S',JSON.stringify({S:RG.S,spec:RG.spec}));ui.started=true;saveNow()})()")
    was = pg.ev("DDWC.G.ents.filter(e=>e.kind==='bld'&&e.owner===0).map(e=>[e.type,e.lvl||1,e.up?[e.up.to,+e.up.prog.toFixed(4),e.up.time]:0,e.maxHp])")
    pg.load(keep=True); pg.ev("(()=>{const o=JSON.parse(localStorage.getItem('regress.S'));Object.assign(RG.S,o.S);RG.spec=o.spec})()")
    if pg.ev("!!document.getElementById('rGo')"):
        pg.p.click('#rGo'); pg.p.wait_for_timeout(150); pg.ev("document.getElementById('go').click();ui.paused=true")
        now = pg.ev("DDWC.G.ents.filter(e=>e.kind==='bld'&&e.owner===0).map(e=>[e.type,e.lvl||1,e.up?[e.up.to,+e.up.prog.toFixed(4),e.up.time]:0,e.maxHp])")
        end = pg.ev("(()=>{RG.drive(40);const G=DDWC.G,t=G.ents.find(e=>e.type==='tower'&&e.owner===0);return [t.lvl,t.maxHp,supplyCap(0)]})()")
        ok = now == was and any(r[2] for r in was) and end == [2, 750, 26]
        rows.append((g, 'a saved match comes back with its levels and the upgrade under way, which then finishes', ok, '' if ok else f'saved {was}; resumed {now}; then {end}'))
    else: rows.append((g, 'a saved match comes back with its levels and the upgrade under way, which then finishes', False, 'no Resume on the menu'))
    rows += extra_rows(pg, g); pg.close()
    return rows, None

def extra_rows(pg, where, errors=True):
    rows = []
    if errors and pg.errors: rows.append(('page errors', where, False, '; '.join(dict.fromkeys(pg.errors))[:300]))
    if pg.outside: rows.append(('outside requests', where, False, ', '.join(dict.fromkeys(pg.outside))[:300]))
    return rows

# ---------- running ----------
GROUP = {'golden': 'golden', 'same': 'same seed twice', 'resume': 'save and resume', 'levels': 'every level starts', 'storage': 'broken storage', 'layout': 'layout', 'leave': 'help and leave', 'quit': 'save and quit', 'pause': 'pause page', 'scenery': 'scenery', 'clarity': 'clarity', 'tour': 'the tour', 'favours': 'favours', 'wind': 'second wind', 'share': 'share', 'daily': 'daily', 'ladder': 'ladder', 'sound': 'sound', 'music': 'music', 'art': 'gauntlet art', 'base': 'base art', 'upgrades': 'building levels', 'siege': 'siege', 'endless': 'endless'}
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
                              'leave': lambda: t_leave(b, url, *a), 'quit': lambda: t_quit(b, url, *a), 'pause': lambda: t_pause(b, url, *a), 'scenery': lambda: t_scenery(b, url, *a), 'clarity': lambda: t_clarity(b, url, *a), 'tour': lambda: t_tour(b, url, *a), 'favours': lambda: t_favours(b, url, *a), 'wind': lambda: t_wind(b, url, *a), 'share': lambda: t_share(b, url, *a), 'daily': lambda: t_daily(b, url, *a), 'ladder': lambda: t_ladder(b, url, *a), 'sound': lambda: t_sound(b, url, *a), 'music': lambda: t_music(b, url, *a), 'art': lambda: t_art(b, url, *a), 'base': lambda: t_base(b, url, *a), 'upgrades': lambda: t_upgrades(b, url, *a), 'siege': lambda: t_siege(b, url, *a), 'endless': lambda: t_endless(b, url, *a)}[kind]()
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
        b = launch(pw); version = b.version; pg = Page(b, url); pg.load(); lad = ladder_ids(pg.ev); days = daily_specs(pg.ev); pg.close(); b.close()
    gver = golden.pop('_browser', None)
    if gver and gver != version and want('golden'): print(f'note: golden.json was made with Chromium {gver}, this is {version}; if every golden match fails and nothing else does, see tests/README.md')
    jobs = []
    if want('golden'):
        specs = golden_specs(o.quick)
        for i in (lad if not o.quick else [1, 6, 8, 12, 'king']): specs.append((f'ladder {i}', {'mode': 'ladder', 'id': i, 'seed': 500}, 400))
        for i in ([1, 10] if o.quick else [1, 5, 10, 17, 20, 30, 44, 60]): specs.append((f'climb {i}', {'mode': 'ladder', 'id': f'climb-{i}', 'seed': 1}, 400))
        jobs += [('golden', s) for s in specs]
    if want('same'):
        for s in ([RESUME_SPECS[0], RESUME_SPECS[5]] if o.quick else RESUME_SPECS + days): jobs.append(('same', s))
    if want('resume'):
        for s in ([RESUME_SPECS[1], RESUME_SPECS[5], days[0]] if o.quick else RESUME_SPECS + days): jobs.append(('resume', (*s, [0.5] if o.quick else [0.1, 0.5, 0.9])))
    if want('levels'): jobs.append(('levels', (o.quick,)))
    if want('storage'): jobs.append(('storage', (o.quick,)))
    if want('layout'): jobs += [('layout', (s, o.quick, o.shots)) for s in SIZES]
    if want('leave'): jobs += [('leave', (s, o.quick)) for s in SIZES]
    if want('quit'): jobs += [('quit', (*s, ('mid-fight',) if o.quick else None)) for s in QUIT_SPECS + [d for d in days if 'wind' not in d[1]] if not o.quick or s[0] in ('skirmish', 'campaign 1', 'tower defence', 'gauntlet · ladder 16', 'warband 5')]
    if want('pause'): jobs.append(('pause', (o.quick,)))
    if want('scenery'): jobs.append(('scenery', (o.quick,)))
    if want('sound'): jobs.append(('sound', (o.quick,)))
    if want('music'): jobs.append(('music', (o.quick,)))
    if want('art'): jobs.append(('art', (o.quick,)))
    if want('base'): jobs.append(('base', (o.quick,)))
    if want('upgrades'): jobs.append(('upgrades', (o.quick,)))
    if want('siege'): jobs.append(('siege', (o.quick,)))
    if want('endless'): jobs.append(('endless', (o.quick,)))
    if want('clarity'): jobs.append(('clarity', (o.quick,)))
    if want('tour'): jobs.append(('tour', (o.quick,)))
    if want('favours'): jobs.append(('favours', (o.quick,)))
    if want('wind'): jobs.append(('wind', (o.quick,)))
    if want('share'): jobs.append(('share', (o.quick,)))
    if want('daily'): jobs.append(('daily', (o.quick,)))
    if want('ladder'): jobs.append(('ladder', (o.quick,)))
    # longest first, spread over the workers
    weight = {'golden': 2, 'same': 3, 'resume': 8, 'levels': 6, 'storage': 4, 'layout': 4, 'leave': 3, 'quit': 5, 'pause': 9, 'scenery': 9, 'clarity': 6, 'tour': 4, 'favours': 2, 'wind': 3, 'share': 3, 'daily': 5, 'ladder': 3, 'sound': 9, 'music': 9, 'art': 5, 'base': 5, 'upgrades': 5, 'siege': 2, 'endless': 3}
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
    order = ['golden', 'same seed twice', 'save and resume', 'save and quit', 'pause page', 'every level starts', 'broken storage', 'layout', 'help and leave', 'clarity', 'the tour', 'favours', 'second wind', 'share', 'daily', 'ladder', 'scenery', 'gauntlet art', 'base art', 'building levels', 'siege', 'endless', 'sound', 'music', 'page errors', 'outside requests']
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
