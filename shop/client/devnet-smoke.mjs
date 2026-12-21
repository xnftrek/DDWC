// Shop v2 on DEVNET: one-time setup (if needed), then a throwaway wallet buys a slot, an upgrade and a tower pack.
import fs from 'fs';
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,TransactionInstruction,sendAndConfirmTransaction,LAMPORTS_PER_SOL} from '@solana/web3.js';
import {getOrCreateAssociatedTokenAccount,mintTo,TOKEN_PROGRAM_ID} from '@solana/spl-token';
const c=new Connection('https://api.devnet.solana.com','confirmed');
const retry=async f=>{for(let t=0;;t++){try{return await f()}catch(e){if(t>6||/custom program error|0x1\b/.test(String(e.message)))throw e;await new Promise(r=>setTimeout(r,2500*(t+1)))}}};
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const st=JSON.parse(fs.readFileSync('../devnet-state.json')), program=new PublicKey(st.program), mint=new PublicKey(st.mint);
const G=10n**9n, u64=n=>{const b=Buffer.alloc(8);b.writeBigUInt64LE(BigInt(n));return b};
const [config]=PublicKey.findProgramAddressSync([Buffer.from('config2')],program);
const PRICES=[1n*G,10n*G,8n,10n*G,5n,25n*G,5n];   // slot first, slot next (doubling), max slots, upgrade base (doubling), max level, tower pack price, pack size
const ix=(tag,args,keys)=>new TransactionInstruction({programId:program,keys,data:Buffer.concat([Buffer.from([tag]),...args])});
const k=(pubkey,w,s=false)=>({pubkey,isWritable:w,isSigner:s});
if(!(await retry(()=>c.getAccountInfo(config)))){
  const sig=await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(ix(0,PRICES.map(u64),[k(payer.publicKey,true,true),k(config,true),k(mint,false),k(SystemProgram.programId,false)])),[payer]));
  console.log('setup',sig.slice(0,10)+'…'); st.config2=config.toBase58(); st.version=2; fs.writeFileSync('../devnet-state.json',JSON.stringify(st,null,1));
}
const user=Keypair.generate();
await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(SystemProgram.transfer({fromPubkey:payer.publicKey,toPubkey:user.publicKey,lamports:0.01*LAMPORTS_PER_SOL})),[payer]));
const ata=await retry(()=>getOrCreateAssociatedTokenAccount(c,payer,mint,user.publicKey));
await retry(()=>mintTo(c,payer,mint,ata.address,payer,100n*G));
const [player]=PublicKey.findProgramAddressSync([Buffer.from('player2'),user.publicKey.toBuffer()],program);
const buyKeys=[k(user.publicKey,false,true),k(config,true),k(mint,true),k(ata.address,true),k(player,true),k(TOKEN_PROGRAM_ID,false)];
const join=ix(2,[],[k(user.publicKey,true,true),k(player,true),k(SystemProgram.programId,false)]);
const sol0=await retry(()=>c.getBalance(user.publicKey));
const read=async()=>{const [p,cf,t]=await retry(()=>c.getMultipleAccountsInfo([player,config,ata.address]));const r=(d,o)=>d.readBigUInt64LE(o);
  return {levels:[0,1,2,3].map(i=>Number(r(p.data,8+8*i))),slots:Number(r(p.data,40)),towers:Number(r(p.data,48)),burned:Number(r(p.data,56)/G),gold:Number(r(t.data,64)/G),shopTotal:Number(r(cf.data,128)/G),purchases:Number(r(cf.data,136)),playerBytes:p.data.length}};
await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(join,ix(3,[],buyKeys)),[user]));   // first purchase: record and first slot in one transaction
const sol1=await retry(()=>c.getBalance(user.publicKey)); console.log('first slot (with record):',JSON.stringify(await read()),'SOL spent',(sol0-sol1)/1e9);
await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(ix(3,[],buyKeys),ix(4,[Buffer.from([0])],buyKeys),ix(4,[Buffer.from([0])],buyKeys),ix(5,[],buyKeys)),[user]));   // several purchases, one fee
const sol2=await retry(()=>c.getBalance(user.publicKey)); console.log('slot 2 + Combat 1,2 + tower pack:',JSON.stringify(await read()),'SOL spent',(sol1-sol2)/1e9);
let refused='no'; try{await sendAndConfirmTransaction(c,new Transaction().add(ix(4,[Buffer.from([9])],buyKeys)),[user])}catch(e){refused=/0x1770/.test(JSON.stringify(e.logs||e.message))?'yes (NoSuchTrack)':'yes: '+String(e.message).slice(0,80)}
console.log('bad track refused:',refused);
