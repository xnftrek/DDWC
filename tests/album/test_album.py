# Tests the album's gatekeeper and page against `wrangler dev` on :8787. The gatekeeper's network is a fake here (:8790),
# and the page's is intercepted, so nothing reaches mainnet and nothing is sent.
import json,os,base64,threading,time,urllib.request,urllib.error,datetime,http.server,sys
from nacl.signing import SigningKey
MINT='GoLDDDNBPD72mSCYbC75GoFZ1e97Uczakp8yNi7JHrK4';TOKEN='TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA';MEMO='MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr';NOTE='ddwc-album-1'
A='123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
def b58(b):
    n=int.from_bytes(b,'big');s=''
    while n:n,r=divmod(n,58);s=A[r]+s
    return '1'*(len(b)-len(b.lstrip(b'\0')))+s
def unb58(s):
    n=0
    for c in s:n=n*58+A.index(c)
    return n.to_bytes(64,'big')
BURNS={};SIGS={};CALLS=[]
def tx(wallet,gold=1000,memo=NOTE,err=None,kind='burnChecked',mint=MINT):
    amt=str(gold*10**9);info={'account':'x','authority':wallet,'mint':mint}
    if kind=='burn':info['amount']=amt
    else:info['tokenAmount']={'amount':amt,'decimals':9}
    ins=[{'program':'spl-token','programId':TOKEN,'parsed':{'info':info,'type':kind}}]
    if memo is not None:ins.append({'program':'spl-memo','programId':MEMO,'parsed':memo})
    return {'meta':{'err':err},'transaction':{'message':{'instructions':ins}}}
def chain(wallet,listed=True,**k):
    s=b58(os.urandom(64));BURNS[s]=tx(wallet,**k)
    if listed:SIGS.setdefault(wallet,[]).insert(0,{'signature':s,'err':k.get('err'),'memo':None if k.get('memo',NOTE) is None else '[12] '+k.get('memo',NOTE)})
    return s
class H(http.server.BaseHTTPRequestHandler):
    def log_message(s,*a):pass
    def do_POST(s):
        q=json.loads(s.rfile.read(int(s.headers['content-length'])));m,p=q['method'],q['params'];CALLS.append(m)
        r=BURNS.get(p[0]) if m=='getTransaction' else SIGS.get(p[0],[]) if m=='getSignaturesForAddress' else None
        b=json.dumps({'jsonrpc':'2.0','id':1,'result':r}).encode();s.send_response(200);s.send_header('content-type','application/json');s.send_header('content-length',str(len(b)));s.end_headers();s.wfile.write(b)
srv=http.server.ThreadingHTTPServer(('127.0.0.1',8790),H);threading.Thread(target=srv.serve_forever,daemon=True).start()
BASE='http://127.0.0.1:8787';HOST='127.0.0.1:8787'
def call(path,body=None,cookie=None,method=None,headers=None):
    h=dict(headers or {});
    if cookie:h['cookie']=cookie
    if body is not None:h['content-type']='application/json'
    r=urllib.request.Request(BASE+path,None if body is None else (body if isinstance(body,bytes) else json.dumps(body).encode()),h,method=method)
    try:x=urllib.request.urlopen(r)
    except urllib.error.HTTPError as e:x=e
    d=x.read();return x.status,dict((k.lower(),v) for k,v in x.headers.items()),d
def who():
    k=SigningKey.generate();return k,b58(bytes(k.verify_key))
def msg(wallet,host=HOST,when=None,head='DDWC album: One More Stone'):
    when=when or datetime.datetime.now(datetime.timezone.utc)
    return '\n'.join([head,'Signing this proves the wallet is yours. It is free and sends nothing.','Wallet: '+wallet,'Site: '+host,'Date: '+when.strftime('%Y-%m-%dT%H:%M:%S.000Z')])
def ask(k,wallet,m=None,hint=None,sig=None):
    m=m or msg(wallet);b={'wallet':wallet,'message':m,'signature':base64.b64encode(sig or k.sign(m.encode()).signature).decode()}
    if hint:b['tx']=hint
    s,h,d=call('/album/api/unlock',b);j=json.loads(d);return s,j.get('reason') or ('ok' if j.get('ok') else '?'),(h.get('set-cookie') or '').split(';')[0]
bad=[];n=[0]
def ok(name,v,d=''):
    n[0]+=1
    if not v:bad.append(name);print('FAIL',name,d)
now=datetime.datetime.now(datetime.timezone.utc);day=datetime.timedelta(days=1)

# ---- the gatekeeper ----
ok('track without a pass is refused',call('/album/api/track/01')[0]==401)
k,w=who();ok('no purchase: not let in',ask(k,w)[:2]==(402,'no-burn'))
ok('garbage body',call('/album/api/unlock',b'{nope')[0]==400)
k,w=who();chain(w);k2,w2=who()
ok('wrong key signed it',ask(k2,w)[:2]==(401,'bad-signature'))
ok('message names another wallet',ask(k,w,m=msg(w2))[0]==400)
ok('message for another site',ask(k,w,m=msg(w,host='evil.example'))[0]==400)
ok('another heading',ask(k,w,m=msg(w,head='Something else'))[0]==400)
ok('31 days old',ask(k,w,m=msg(w,when=now-31*day))[:2]==(401,'expired'))
ok('from the future',ask(k,w,m=msg(w,when=now+day))[:2]==(401,'expired'))
ok('29 days old is fine',ask(k,w,m=msg(w,when=now-29*day))[1]=='ok')
for name,kw in [('burn by someone else',None),('999 Gold',{'gold':999}),('failed transaction',{'err':{'InstructionError':[0,'x']}}),('no note',{'memo':None}),('another note',{'memo':'ddwc-album-2'}),('another token',{'mint':'So11111111111111111111111111111111111111112'})]:
    k,w=who()
    if kw is None:o,ow=who();s=chain(ow);r=ask(k,w,hint=s)
    else:s=chain(w,**kw);r=ask(k,w);r2=ask(k,w,hint=s);ok(name+' (given by hand)',r2[:2]==(402,'no-burn'),r2)
    ok(name,r[:2]==(402,'no-burn'),r)
k,w=who();s=chain(w);st,why,c=ask(k,w);ok('a real purchase is found without help',(st,why)==(200,'ok') and c.startswith('ddwc_album='),(st,why))
j=json.loads(call('/album/api/status',cookie=c)[2]);ok('status with the pass',j['unlocked'] and j['wallet']==w,j)
ok('status without',not json.loads(call('/album/api/status')[2])['unlocked'])
size=os.path.getsize('/Users/cptspike/DDWC/album/tracks/01.m4a')
st,h,d=call('/album/api/track/01',cookie=c);ok('whole track',st==200 and len(d)==size and h['content-type']=='audio/mp4' and d==open('/Users/cptspike/DDWC/album/tracks/01.m4a','rb').read(),(st,len(d)))
st,h,d=call('/album/api/track/01',cookie=c,headers={'range':'bytes=100-299'});ok('a part',st==206 and len(d)==200 and h.get('content-range')==f'bytes 100-299/{size}',(st,h.get('content-range')))
st,h,d=call('/album/api/track/01',cookie=c,headers={'range':'bytes=-50'});ok('the end',st==206 and len(d)==50 and h.get('content-range')==f'bytes {size-50}-{size-1}/{size}',(st,h.get('content-range')))
st,h,d=call('/album/api/track/01',cookie=c,headers={'range':'bytes=1000-'});ok('from a point on',st==206 and len(d)==size-1000,(st,len(d)))
st,h,d=call('/album/api/track/11',cookie=c,method='HEAD');ok('HEAD',st==200 and d==b'' and int(h['content-length'])==os.path.getsize('/Users/cptspike/DDWC/album/tracks/11.m4a'),(st,h.get('content-length')))
for t in ('00','12','99','1','abc','01.m4a','../01'):ok('no track '+t,call('/album/api/track/'+t,cookie=c)[0] in (404,400),t)
st,h,d=call('/album/api/track/09?download=1',cookie=c,headers={'range':'bytes=0-9'});ok('download: offered as a file with its name',h.get('content-disposition')=='attachment; filename="One More Stone - 09 - Battle High.m4a"',h.get('content-disposition'))
ok('playing is not a download',call('/album/api/track/09',cookie=c,headers={'range':'bytes=0-9'})[1].get('content-disposition')=='inline')
ok('download without a pass is refused',call('/album/api/track/09?download=1')[0]==401)
j=json.loads(call('/album/api/health')[2]);ok('storage check: all eleven there',j=={'ok':True,'storage':True,'missing':[]},j)
ok('private caching only','private' in call('/album/api/track/02',cookie=c,headers={'range':'bytes=0-9'})[1]['cache-control'])
p=json.loads(base64.urlsafe_b64decode(c.split('=',1)[1]+'=='));k3,w3=who()
forge=lambda q:'ddwc_album='+base64.urlsafe_b64encode(json.dumps(q).encode()).decode().rstrip('=')
ok('the pass round-trips',call('/album/api/track/01',cookie=forge(p),headers={'range':'bytes=0-9'})[0]==206)
ok('pass with the wallet swapped',call('/album/api/track/01',cookie=forge({**p,'w':w3}))[0]==401)
m3=msg(w3);ok("someone else's pass pointing at this purchase",call('/album/api/track/01',cookie=forge({'w':w3,'m':m3,'s':base64.b64encode(k3.sign(m3.encode()).signature).decode(),'t':s}))[0]==401)
ok('garbage pass',call('/album/api/track/01',cookie='ddwc_album=zzzz')[0]==401)
old=msg(w,when=now-31*day);ok('an expired pass',call('/album/api/track/01',cookie=forge({**p,'m':old,'s':base64.b64encode(k.sign(old.encode()).signature).decode()}))[0]==401)
ok("another buyer cannot borrow this purchase",ask(k3,w3,hint=s)[:2]==(402,'no-burn'))
k,w=who();s=chain(w,listed=False,kind='burn');ok('not in the list: not found',ask(k,w)[:2]==(402,'no-burn'));ok('found when given by hand, plain burn',ask(k,w,hint=s)[1]=='ok')
ok('forgetting clears the pass','Max-Age=0' in call('/album/api/lock',{})[1].get('set-cookie',''))
ok('unknown path',call('/album/api/nope')[0]==404);ok('the game still loads',call('/')[0]==200 and call('/album/')[0]==200)
ok('the gatekeeper is not served as a file',call('/album/worker.js')[0]==404)
print('gatekeeper:',n[0],'checks,',len(bad),'failed');g0=n[0]

# ---- the page, in a browser ----
from playwright.sync_api import sync_playwright
HEL='https://norrie-k6uju1-fast-mainnet.helius-app.com'
WALLET_JS="""(async()=>{const seed=Uint8Array.from(%s),pk8=new Uint8Array([0x30,0x2e,2,1,0,0x30,5,6,3,0x2b,0x65,0x70,4,0x22,4,0x20,...seed]);
const key=await crypto.subtle.importKey('pkcs8',pk8,{name:'Ed25519'},false,['sign']);const sign=async m=>new Uint8Array(await crypto.subtle.sign({name:'Ed25519'},key,m));
window.__mode='ok';window.phantom={solana:{publicKey:null,on(){},async connect(){this.publicKey=new solanaWeb3.PublicKey('%s');return {publicKey:this.publicKey}},
 async signMessage(m){return {signature:await sign(m)}},
 async signTransaction(tx){const W=solanaWeb3,me=this.publicKey;if(__mode==='reject')throw new Error('no');
  if(__mode==='more'){const d=Uint8Array.from(tx.instructions[0].data);new DataView(d.buffer).setBigUint64(1,2000000000000n,true);tx.instructions[0].data=d}
  if(__mode==='note'){tx.instructions[1].data=new TextEncoder().encode('ddwc-album-9')}
  if(__mode==='extra')tx.add(W.SystemProgram.transfer({fromPubkey:me,toPubkey:new W.PublicKey('11111111111111111111111111111112'),lamports:1}));
  if(__mode==='twice')tx.add(tx.instructions[0]);
  if(__mode==='guard'){tx.instructions.unshift(W.ComputeBudgetProgram.setComputeUnitPrice({microLamports:1000}));tx.add(new W.TransactionInstruction({programId:new W.PublicKey('L2TExMFKdjpN9kozasaurPirfHy9P8sbXoAN1qA3S95'),data:Uint8Array.from([5,1,2,3]),keys:[{pubkey:me,isSigner:false,isWritable:false}]}))}
  if(__mode==='guardwrite')tx.add(new W.TransactionInstruction({programId:new W.PublicKey('L2TExMFKdjpN9kozasaurPirfHy9P8sbXoAN1qA3S95'),data:Uint8Array.from([1,1]),keys:[{pubkey:me,isSigner:false,isWritable:false}]}));
  tx.addSignature(me,await sign(tx.serializeMessage()));return tx}}}})();"""
class Net:
    def __init__(s,wallet,gold=5000,takes=1000,fee=5000):s.w=wallet;s.gold=gold;s.takes=takes;s.fee=fee;s.sent=0;s.acct=b58(os.urandom(32))
    def data(s,g):d=bytearray(165);d[64:72]=(g*10**9).to_bytes(8,'little');return [base64.b64encode(bytes(d)).decode(),'base64']
    def handle(s,route):
        q=json.loads(route.request.post_data);m,p=q['method'],q['params']
        if m=='getTokenAccountsByOwner':r={'value':[{'pubkey':s.acct,'account':{'owner':TOKEN,'data':{'parsed':{'info':{'tokenAmount':{'amount':str(s.gold*10**9)}}}}}}]}
        elif m=='getLatestBlockhash':r={'value':{'blockhash':b58(os.urandom(32)),'lastValidBlockHeight':200}}
        elif m=='getMultipleAccounts':r={'value':[{'lamports':10**9,'data':['','base64']},{'lamports':1,'data':s.data(s.gold)}]}
        elif m=='simulateTransaction':r={'value':{'err':None,'accounts':[{'lamports':10**9-s.fee,'data':['','base64']},{'lamports':1,'data':s.data(s.gold-s.takes)}]}}
        elif m=='sendTransaction':
            raw=base64.b64decode(p[0]);sig=b58(raw[1:65]);s.sent+=1;BURNS[sig]=tx(s.w);SIGS.setdefault(s.w,[]).insert(0,{'signature':sig,'err':None,'memo':'[12] '+NOTE});r=sig
        elif m=='getSignatureStatuses':r={'value':[{'confirmationStatus':'confirmed','err':None}]}
        elif m=='getBlockHeight':r=100
        else:r=None
        route.fulfill(status=200,content_type='application/json',body=json.dumps({'jsonrpc':'2.0','id':1,'result':r}))
URL='http://localhost:8787/album/'
with sync_playwright() as pw:
    br=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',args=['--autoplay-policy=no-user-gesture-required'])
    errs=[]
    def open_(key,wallet,net,ctx=None):
        ctx=ctx or br.new_context(viewport={'width':393,'height':852},accept_downloads=True);pg=ctx.new_page();pg.on('pageerror',lambda e:errs.append(str(e)))
        pg.on('console',lambda m:m.type=='error' and 'status of 40' not in m.text and errs.append(m.text))
        pg.add_init_script(WALLET_JS%(list(bytes(key)),wallet));pg.route(HEL+'/**',net.handle);pg.goto(URL);pg.wait_for_function('window.phantom');return ctx,pg
    T=lambda pg,i:pg.inner_text('#'+i)
    vis=lambda pg,i:pg.is_visible('#'+i)
    def connect(pg):pg.click('#connect');pg.wait_for_function("document.getElementById('buy').hidden===false||document.getElementById('open').hidden===false||document.getElementById('say').className==='bad'")
    def playing(pg,nth,want):
        pg.click(f'#tracks li:nth-child({nth}) button')
        try:pg.wait_for_function("t=>document.getElementById('time').textContent.endsWith('/ '+t)",arg=want,timeout=8000);return True
        except Exception:return T(pg,'time')
    # a visitor
    k,w=who();net=Net(w);ctx,pg=open_(k,w,net)
    ok('visitor: locked',vis(pg,'locked') and not vis(pg,'open') and 'previews' in T(pg,'listTitle'))
    ok('visitor: eleven tracks, no download arrows',pg.locator('#tracks li').count()==11 and pg.locator('#tracks a.dl:visible').count()==0)
    r=playing(pg,1,'0:30');ok('visitor: a preview plays, 30 s',r is True,r)
    r=playing(pg,11,'0:30');ok('visitor: the last preview plays',r is True,r)
    ok('visitor: the cover loads',pg.evaluate("document.getElementById('cover').naturalWidth")==1000)
    pg.screenshot(path='album-locked.png',full_page=True)
    connect(pg);ok('no purchase: Buy is offered',vis(pg,'buy') and pg.is_enabled('#buy') and '5,000 Gold' in T(pg,'say'),T(pg,'say'))
    # wallets that hand back something else: nothing may be sent
    for mode,want in [('reject','Not approved'),('more','changed amount'),('note','changed note'),('extra','an added step'),('twice','wrong number of steps'),('guardwrite','an added step')]:
        pg.evaluate("m=>{window.__mode=m}",mode);pg.click('#buy');pg.wait_for_function("document.getElementById('say').className==='bad'")
        ok('wallet '+mode+': refused',want in T(pg,'say') and net.sent==0 and pg.is_enabled('#buy'),T(pg,'say'))
    for f,v,want in [('takes',2000,'not 1,000'),('takes',0,'not 1,000'),('fee',2*10**7,'more than expected')]:
        old=getattr(net,f);setattr(net,f,v);pg.evaluate("window.__mode='ok'");pg.click('#buy');pg.wait_for_function("document.getElementById('say').className==='bad'")
        ok(f'last look {f}={v}: refused',want in T(pg,'say') and net.sent==0,T(pg,'say'));setattr(net,f,old)
    # a real purchase, with the wallet's own protection steps added
    pg.evaluate("window.__mode='guard'");pg.click('#buy');pg.wait_for_selector('#open',state='visible',timeout=20000)
    ok('purchase: album opens, sent once',net.sent==1 and T(pg,'who')==w and not vis(pg,'locked') and T(pg,'listTitle')=='Tracks',(net.sent,T(pg,'who')))
    r=playing(pg,1,'1:36');ok('owner: track 1 plays in full',r is True,r)
    ok('owner: eleven download arrows',pg.locator('#tracks a.dl:visible').count()==11)
    with pg.expect_download() as dl:pg.click('#tracks li:nth-child(9) a.dl')
    f=dl.value;ok('owner: a download arrives, whole and named',f.suggested_filename=='One More Stone - 09 - Battle High.m4a' and os.path.getsize(f.path())==os.path.getsize('/Users/cptspike/DDWC/album/tracks/09.m4a'),f.suggested_filename)
    r=playing(pg,10,'5:29');ok('owner: track 10 plays in full',r is True,r)
    import zipfile
    with pg.expect_download(timeout=30000) as dl:pg.click('#all')
    z=zipfile.ZipFile(dl.value.path());names=z.namelist()
    ok('owner: the album arrives as one zip',dl.value.suggested_filename=='One More Stone.zip' and len(names)==11 and z.testzip() is None and names[8]=='One More Stone/09 - Battle High.m4a',names[:2])
    ok('owner: every track in the zip is whole',all(z.read(nm)==open('/Users/cptspike/DDWC/album/tracks/%02d.m4a'%(i+1),'rb').read() for i,nm in enumerate(names)))
    ok('owner: the page says so','One More Stone.zip' in T(pg,'say'),T(pg,'say'))
    pg.evaluate("document.getElementById('seek').value=900;document.getElementById('seek').onchange()");pg.wait_for_timeout(700)
    ok('owner: seeking works',T(pg,'time').startswith('4:5') or T(pg,'time').startswith('5:0'),T(pg,'time'))
    pg.screenshot(path='album-open.png',full_page=True)
    pg.reload();pg.wait_for_selector('#open',state='visible');ok('reload: still open, no wallet needed',T(pg,'who')==w)
    # the owner carries the album to a browser with no wallet (after the reload the page must ask for a fresh signature)
    pg.click('#carry');pg.wait_for_selector('#carried',state='visible');link=pg.input_value('#link')
    ok('album link: made after a fresh signature',link.startswith('http://localhost:8787/album/#pass=') and len(link)>300,link[:60])
    bare=br.new_context(viewport={'width':393,'height':852},accept_downloads=True);bp=bare.new_page();bp.on('pageerror',lambda e:errs.append(str(e)));bp.goto(link);bp.wait_for_selector('#open',state='visible')
    ok('album link: opens the album where there is no wallet',T(bp,'who')==w and '#' not in bp.url and 'open in this browser' in T(bp,'say'),bp.url)
    r=playing(bp,9,'1:12');ok('album link: a full track plays there',r is True,r)
    with bp.expect_download() as dl:bp.click('#tracks li:nth-child(2) a.dl')
    ok('album link: downloads work there',dl.value.suggested_filename=='One More Stone - 02 - The Goblin Yard.m4a')
    bp.reload();bp.wait_for_selector('#open',state='visible');ok('album link: that browser remembers it',T(bp,'who')==w)
    bp2=br.new_context().new_page();bp2.goto(link[:-40]+'A'*40);bp2.wait_for_function("document.getElementById('say').className==='bad'")
    ok('album link: a damaged one is refused','did not work' in T(bp2,'say') and bp2.is_visible('#locked'),T(bp2,'say'))
    bp3=br.new_context().new_page();bp3.goto(URL);bp3.click('#connect');bp3.wait_for_function("document.getElementById('say').className==='bad'")
    ok('no wallet: says how to get in','Open in another browser' in T(bp3,'say'),T(bp3,'say'))
    # the same wallet on another device
    net2=Net(w);ctx2,pg2=open_(k,w,net2);ok('other device: locked at first',vis(pg2,'locked'))
    pg2.click('#connect');pg2.wait_for_selector('#open',state='visible');ok('other device: opens without paying',net2.sent==0 and T(pg2,'who')==w)
    pg.click('#forget');pg.wait_for_selector('#locked',state='visible')
    ok('forget: the arrows are gone',pg.locator('#tracks a.dl:visible').count()==0)
    ok('forget: locked again',pg.evaluate("fetch('/album/api/track/01').then(r=>r.status)")==401 and vis(pg,'connect'))
    ok('forget: the other device is untouched',pg2.evaluate("fetch('/album/api/track/01',{headers:{range:'bytes=0-9'}}).then(r=>r.status)")==206)
    # a wallet with too little Gold
    k,w=who();net=Net(w,gold=500);ctx3,pg3=open_(k,w,net);connect(pg3);ok('poor wallet: Buy stays off',vis(pg3,'buy') and not pg3.is_enabled('#buy') and 'costs 1,000' in T(pg3,'say'),T(pg3,'say'))
    s=chain(w,listed=False);pg3.click('#byHand summary');pg3.fill('#tx','not-a-transaction');pg3.click('#useTx');pg3.wait_for_function("document.getElementById('say').className==='bad'")
    ok('by hand: nonsense refused','not a purchase' in T(pg3,'say'),T(pg3,'say'))
    pg3.fill('#tx',s);pg3.click('#useTx');pg3.wait_for_selector('#open',state='visible');ok('by hand: a real one opens it',T(pg3,'who')==w)
    ok('no page errors',not errs,errs[:3]);br.close()
print('page:',n[0]-g0,'checks');print('TOTAL',n[0],'checks,',len(bad),'failed',bad)
