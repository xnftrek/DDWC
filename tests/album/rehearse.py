# Rehearses the album purchase for the game wallet against real mainnet, without signing or sending, using the page's own code.
import re,json
from playwright.sync_api import sync_playwright
src=open('/Users/cptspike/DDWC/album/site/album/index.html').read()
with sync_playwright() as pw:
    b=pw.chromium.launch(executable_path='/Applications/Google Chrome.app/Contents/MacOS/Google Chrome');pg=b.new_page()
    # the same page, with its inner values made reachable for this test only
    hooked=src.replace("label();\napi('status')","window.__t={steps,build,gold,rpc,b64,amountOf,set:(w,a)=>{wallet=w;account=a}};label();\napi('status')");assert hooked!=src
    pg.route('http://localhost:8787/album/',lambda r:r.fulfill(status=200,content_type='text/html',body=hooked));pg.goto('http://localhost:8787/album/')
    print(json.dumps(pg.evaluate("""async()=>{const t=__t,w='7TZj9hw36NYD5a5UGnzs18gFX5k8LdxzmAPrJsjim7ov';t.set(w,null);const a=await t.gold();t.set(w,a);
      const bh=(await t.rpc('getLatestBlockhash',[{commitment:'confirmed'}])).value,tx=t.build(bh),raw=tx.serialize({requireAllSignatures:false,verifySignatures:false});
      const o={encoding:'base64',commitment:'confirmed'},pre=(await t.rpc('getMultipleAccounts',[[w,a.address,'GoLDDDNBPD72mSCYbC75GoFZ1e97Uczakp8yNi7JHrK4'],o])).value;
      const v=(await t.rpc('simulateTransaction',[t.b64(raw),{encoding:'base64',sigVerify:false,replaceRecentBlockhash:true,commitment:'confirmed',accounts:{encoding:'base64',addresses:[w,a.address,'GoLDDDNBPD72mSCYbC75GoFZ1e97Uczakp8yNi7JHrK4']}}])).value;
      const sup=x=>new DataView(Uint8Array.from(atob(x.data[0]),c=>c.charCodeAt(0)).buffer).getBigUint64(36,true);
      return {account:a.address,had:String(a.amount/1000000000n),err:v.err,goldTaken:String((t.amountOf(pre[1])-t.amountOf(v.accounts[1]))/1000000000n),supplyDrop:String((sup(pre[2])-sup(v.accounts[2]))/1000000000n),
        feeLamports:pre[0].lamports-v.accounts[0].lamports,bytes:raw.length,logs:v.logs}}"""),indent=1));b.close()
