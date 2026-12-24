// Shop v3 on DEVNET: one-time setup (if needed), a check that the shop is ours, then a throwaway wallet makes real purchases
// and tries the things version 3 must refuse. Devnet only.
import fs from 'fs';
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,TransactionInstruction,sendAndConfirmTransaction,LAMPORTS_PER_SOL} from '@solana/web3.js';
import {getOrCreateAssociatedTokenAccount,mintTo,TOKEN_PROGRAM_ID} from '@solana/spl-token';
const c=new Connection('https://api.devnet.solana.com','confirmed');
const retry=async f=>{for(let t=0;;t++){try{return await f()}catch(e){if(t>6||/custom program error|0x1\b/.test(String(e.message)))throw e;await new Promise(r=>setTimeout(r,2500*(t+1)))}}};
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const st=JSON.parse(fs.readFileSync('../devnet-state.json')), program=new PublicKey(st.program), mint=new PublicKey(st.mint);
const G=10n**9n, u64=n=>{const b=Buffer.alloc(8);b.writeBigUInt64LE(BigInt(n));return b};
const [config]=PublicKey.findProgramAddressSync([Buffer.from('config3')],program);
const PRICES=[1n*G,10n*G,8n,10n*G,5n,5n*G,5n];    // slot first, slot next (doubling), max slots, upgrade base (doubling), max level, pack price, pack size (favours: 5 for 5 Gold)
const ix=(tag,args,keys)=>new TransactionInstruction({programId:program,keys,data:Buffer.concat([Buffer.from([tag]),...args])});
const k=(pubkey,w,s=false)=>({pubkey,isWritable:w,isSigner:s});
if(!(await retry(()=>c.getAccountInfo(config)))){
  const sig=await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(ix(0,PRICES.map(u64),[k(payer.publicKey,true,true),k(config,true),k(mint,false),k(SystemProgram.programId,false)])),[payer]));
  console.log('setup',sig.slice(0,10)+'…'); st.config3=config.toBase58(); st.version=3; fs.writeFileSync('../devnet-state.json',JSON.stringify(st,null,1));
}
// Never trust a shop somebody else may have set up: read it back and stop unless the admin and prices are ours.
{const d=(await retry(()=>c.getAccountInfo(config))).data, admin=new PublicKey(d.subarray(8,40)).toBase58(), got=[72,80,88,96,104,112,120].map(o=>d.readBigUInt64LE(o));
 const good=d.length===152&&admin===payer.publicKey.toBase58()&&got.every((v,i)=>v===PRICES[i]);
 console.log('Config',config.toBase58(),'bytes',d.length,'admin is ours:',admin===payer.publicKey.toBase58(),'prices as intended:',got.every((v,i)=>v===PRICES[i]),'paused:',d.readBigUInt64LE(144)!==0n);
 if(!good){console.log('STOP: this Config is not what we set up.');process.exit(1)}}
const user=Keypair.generate();
await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(SystemProgram.transfer({fromPubkey:payer.publicKey,toPubkey:user.publicKey,lamports:0.01*LAMPORTS_PER_SOL})),[payer]));
const ata=await retry(()=>getOrCreateAssociatedTokenAccount(c,payer,mint,user.publicKey));
await retry(()=>mintTo(c,payer,mint,ata.address,payer,200n*G));
const [player]=PublicKey.findProgramAddressSync([Buffer.from('player2'),user.publicKey.toBuffer()],program);
const buyKeys=[k(user.publicKey,false,true),k(config,true),k(mint,true),k(ata.address,true),k(player,true),k(TOKEN_PROGRAM_ID,false)];
const join=ix(2,[],[k(user.publicKey,true,true),k(player,true),k(SystemProgram.programId,false)]);
const slot=(max,have)=>ix(3,[u64(max),u64(have)],buyKeys), upgrade=(track,max,have)=>ix(4,[Buffer.from([track]),u64(max),u64(have)],buyKeys), towers=(max,min,have)=>ix(5,[u64(max),u64(min),u64(have)],buyKeys);
const sol0=await retry(()=>c.getBalance(user.publicKey));
const read=async()=>{const [p,cf,t]=await retry(()=>c.getMultipleAccountsInfo([player,config,ata.address]));const r=(d,o)=>d.readBigUInt64LE(o);
  return {levels:[0,1,2,3].map(i=>Number(r(p.data,8+8*i))),slots:Number(r(p.data,40)),towers:Number(r(p.data,48)),burned:Number(r(p.data,56)/G),gold:Number(r(t.data,64)/G),shopTotal:Number(r(cf.data,128)/G),purchases:Number(r(cf.data,136))}};
const send=(who,...ixs)=>sendAndConfirmTransaction(c,new Transaction().add(...ixs),[who]);
const refused=async(label,want,who,...ixs)=>{let r='NOT REFUSED'; try{await send(who,...ixs)}catch(e){const s=JSON.stringify(e.logs||e.transactionLogs||'')+String(e.message);r=s.includes('0x'+want.toString(16))?'refused ('+want+')':'refused, but not with '+want+': '+String(e.message).slice(0,90)} console.log(label+':',r)};
await retry(()=>send(user,join,slot(1n*G,0)));   // first purchase: record and first slot in one transaction
const sol1=await retry(()=>c.getBalance(user.publicKey)); console.log('first slot (with record):',JSON.stringify(await read()),'SOL spent',(sol0-sol1)/1e9);
await refused('the same purchase again (second tap)',6005,user,slot(1n*G,0));
await refused('slot 2 while agreeing to pay only 1 Gold',6004,user,slot(1n*G,1));
await refused('the old shape with no arguments',101,user,ix(3,[],buyKeys));
await retry(()=>send(user,slot(10n*G,1),upgrade(0,10n*G,0),upgrade(0,20n*G,1),towers(5n*G,5,0)));   // several purchases, one fee
const sol2=await retry(()=>c.getBalance(user.publicKey)); console.log('slot 2 + Combat 1,2 + tower pack:',JSON.stringify(await read()),'SOL spent',(sol1-sol2)/1e9);
await refused('bad track',6000,user,upgrade(9,10n*G,0));
await refused('a player pausing the shop',2017,user,ix(6,[u64(1)],[k(user.publicKey,false,true),k(config,true)]));
// Whatever happens between pausing and reopening, the shop is reopened: a test must never leave it shut.
await retry(()=>send(payer,ix(6,[u64(1)],[k(payer.publicKey,false,true),k(config,true)])));
try{await refused('a purchase while paused',6006,user,slot(20n*G,2))}
finally{await retry(()=>send(payer,ix(6,[u64(0)],[k(payer.publicKey,false,true),k(config,true)])));
  console.log('reopened; paused now:',(await retry(()=>c.getAccountInfo(config))).data.readBigUInt64LE(144)!==0n)}
await retry(()=>send(user,slot(20n*G,2)));
console.log('after reopening, slot 3:',JSON.stringify(await read()));
const pd=await c.getAccountInfo(PublicKey.findProgramAddressSync([program.toBuffer()],new PublicKey('BPFLoaderUpgradeab1e11111111111111111111111'))[0]);
console.log('program capacity',pd.data.length-45,'payer SOL',(await c.getBalance(payer.publicKey))/1e9);
