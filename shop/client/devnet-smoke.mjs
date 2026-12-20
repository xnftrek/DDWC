// Sets up and exercises the DDWC shop on devnet: test Gold, a test hero collection, then setup, join, unlock, upgrades.
// Usage: node devnet-smoke.mjs   (reads ../keys, writes ../devnet-state.json; safe to rerun)
import fs from 'fs';
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,TransactionInstruction,sendAndConfirmTransaction} from '@solana/web3.js';
import {createMint,getOrCreateAssociatedTokenAccount,mintTo,TOKEN_PROGRAM_ID,getMint,getAccount} from '@solana/spl-token';
import {createUmi} from '@metaplex-foundation/umi-bundle-defaults';
import {mplCore,createCollection,create,fetchCollection} from '@metaplex-foundation/mpl-core';
import {generateSigner,keypairIdentity,publicKey as umiPk} from '@metaplex-foundation/umi';
const RPC='https://api.devnet.solana.com', conn=new Connection(RPC,'confirmed');
const kp=f=>Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync(f))));
const payer=kp('../keys/payer.json'), PROGRAM=kp('../keys/program.json').publicKey;
const STATE='../devnet-state.json', st=fs.existsSync(STATE)?JSON.parse(fs.readFileSync(STATE)):{}; const save=()=>fs.writeFileSync(STATE,JSON.stringify(st,null,1));
const GOLD=10n**9n, u64=v=>{const b=Buffer.alloc(8);b.writeBigUInt64LE(BigInt(v));return b};
const pda=(...s)=>PublicKey.findProgramAddressSync(s,PROGRAM)[0];
const m=(pubkey,isWritable=false,isSigner=false)=>({pubkey,isWritable,isSigner});
async function send(name,tag,args,keys,expectFail){
  const ix=new TransactionInstruction({programId:PROGRAM,keys,data:Buffer.concat([Buffer.from([tag]),...args])});
  try{const sig=await sendAndConfirmTransaction(conn,new Transaction().add(ix),[payer]);if(expectFail)throw new Error(name+' should have failed');console.log('OK  ',name,sig);(st.txs??={})[name]=sig;save();return sig}
  catch(e){const logs=e.logs||e.transactionLogs||[];const msg=(String(e.message).match(/custom program error: (0x[0-9a-f]+)/)||[])[1]||String(e.message).slice(0,90);
    if(expectFail){console.log('REFUSED as expected:',name,msg);return null} console.log('FAIL',name,msg,logs.slice(-6));throw e}
}
const umi=createUmi(RPC).use(mplCore());umi.use(keypairIdentity(umi.eddsa.createKeypairFromSecretKey(payer.secretKey)));
if(!st.collection){const c=generateSigner(umi);await createCollection(umi,{collection:c,name:'DDWC Test Heroes',uri:'https://example.com/ddwc-test-collection.json'}).sendAndConfirm(umi);st.collection=c.publicKey;save();console.log('collection',st.collection)}
if(!st.hero){const a=generateSigner(umi);const col=await fetchCollection(umi,umiPk(st.collection));await create(umi,{asset:a,collection:col,name:'DDWC Test Hero #1',uri:'https://example.com/ddwc-test-hero-1.json'}).sendAndConfirm(umi);st.hero=a.publicKey;save();console.log('hero',st.hero)}
if(!st.strangerHero){const a=generateSigner(umi);const col=await fetchCollection(umi,umiPk(st.collection));await create(umi,{asset:a,collection:col,owner:generateSigner(umi).publicKey,name:'DDWC Test Hero #2',uri:'https://example.com/ddwc-test-hero-2.json'}).sendAndConfirm(umi);st.strangerHero=a.publicKey;save();console.log('stranger hero',st.strangerHero)}
if(!st.mint){st.mint=(await createMint(conn,payer,payer.publicKey,null,9)).toBase58();save();console.log('test Gold mint',st.mint)}
const mint=new PublicKey(st.mint), collection=new PublicKey(st.collection), hero=new PublicKey(st.hero);
const gold=(await getOrCreateAssociatedTokenAccount(conn,payer,mint,payer.publicKey)).address;st.gold=gold.toBase58();
if(!st.minted){await mintTo(conn,payer,mint,gold,payer,10000n*GOLD);st.minted=true;save();console.log('minted 10,000 test Gold')}
const config=pda(Buffer.from('config')), player=pda(Buffer.from('player'),payer.publicKey.toBuffer()), SYS=SystemProgram.programId;
st.program=PROGRAM.toBase58();st.config=config.toBase58();st.player=player.toBase58();save();
if(!await conn.getAccountInfo(config)) await send('setup',0,[u64(1000n*GOLD),u64(100n*GOLD),u64(50n*GOLD),u64(3)],[m(payer.publicKey,true,true),m(config,true),m(mint),m(collection),m(SYS)]);
if(!await conn.getAccountInfo(player)) await send('join',2,[],[m(payer.publicKey,true,true),m(player,true),m(SYS)]);
const unlockKeys=h=>[m(payer.publicKey,true,true),m(config,true),m(mint,true),m(gold,true),m(h),m(pda(Buffer.from('hero'),payer.publicKey.toBuffer(),h.toBuffer()),true),m(TOKEN_PROGRAM_ID),m(SYS)];
const supply0=(await getMint(conn,mint)).supply;
if(!await conn.getAccountInfo(pda(Buffer.from('hero'),payer.publicKey.toBuffer(),hero.toBuffer()))) await send('unlock_hero',3,[],unlockKeys(hero));
await send('unlock_again',3,[],unlockKeys(hero),true);
await send('unlock_someone_elses_hero',3,[],unlockKeys(new PublicKey(st.strangerHero)),true);
const upKeys=[m(payer.publicKey,false,true),m(config,true),m(mint,true),m(gold,true),m(player,true),m(TOKEN_PROGRAM_ID)];
const lv=async()=>{const d=(await conn.getAccountInfo(player)).data;return [0,1,2,3].map(i=>Number(d.readBigUInt64LE(40+8*i)))};
const before=await lv();
if(before[0]<3) await send('buy_upgrade_combat_L'+(before[0]+1),4,[Buffer.from([0])],upKeys);
if(before[3]<3) await send('buy_upgrade_luck_L'+(before[3]+1),4,[Buffer.from([3])],upKeys);
await send('buy_upgrade_bad_track',4,[Buffer.from([9])],upKeys,true);
const c=(await conn.getAccountInfo(config)).data, sup=(await getMint(conn,mint)).supply, bal=(await getAccount(conn,gold)).amount;
const g=v=>(Number(v)/1e9).toLocaleString('en');
console.log(JSON.stringify({program:st.program,levels:await lv(),config:{unlock_price:g(c.readBigUInt64LE(104)),upgrade_base:g(c.readBigUInt64LE(112)),step:g(c.readBigUInt64LE(120)),max_level:Number(c.readBigUInt64LE(128)),total_burned:g(c.readBigUInt64LE(136)),unlocks:Number(c.readBigUInt64LE(144)),upgrades:Number(c.readBigUInt64LE(152))},test_gold_supply:g(sup),burned_this_run:g(supply0-sup),wallet_gold:g(bal)},null,1));
