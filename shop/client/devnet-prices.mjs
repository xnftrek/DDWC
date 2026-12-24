// Shop v3 on DEVNET: the admin sets the prices (instruction 1), then a throwaway wallet buys four packs in one transaction.
// Favours: a pack of 5 for 5 Gold, so one Favour is one Gold. Devnet only.
import fs from 'fs';
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,TransactionInstruction,sendAndConfirmTransaction,LAMPORTS_PER_SOL} from '@solana/web3.js';
import {getOrCreateAssociatedTokenAccount,mintTo,TOKEN_PROGRAM_ID} from '@solana/spl-token';
const c=new Connection('https://api.devnet.solana.com','confirmed');
const retry=async f=>{for(let t=0;;t++){try{return await f()}catch(e){if(t>6||/custom program error|0x1\b/.test(String(e.message)))throw e;await new Promise(r=>setTimeout(r,2500*(t+1)))}}};
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const st=JSON.parse(fs.readFileSync('../devnet-state.json')), program=new PublicKey(st.program), mint=new PublicKey(st.mint);
const G=10n**9n, u64=n=>{const b=Buffer.alloc(8);b.writeBigUInt64LE(BigInt(n));return b};
const [config]=PublicKey.findProgramAddressSync([Buffer.from('config3')],program);
const PRICES=[1n*G,10n*G,8n,10n*G,5n,5n*G,5n];   // slot first, slot next, max slots, upgrade base, max level, pack price, pack size
const ix=(tag,args,keys)=>new TransactionInstruction({programId:program,keys,data:Buffer.concat([Buffer.from([tag]),...args])});
const k=(pubkey,w,s=false)=>({pubkey,isWritable:w,isSigner:s});
const cfg=async()=>{const d=(await retry(()=>c.getAccountInfo(config))).data;return {admin:new PublicKey(d.subarray(8,40)).toBase58(),p:[72,80,88,96,104,112,120].map(o=>d.readBigUInt64LE(o)),paused:d.readBigUInt64LE(144)!==0n,burned:Number(d.readBigUInt64LE(128))/1e9}};
let now=await cfg(); console.log('before',now.p.join(),'admin ours',now.admin===payer.publicKey.toBase58(),'paused',now.paused);
if(now.admin!==payer.publicKey.toBase58()){console.log('STOP: not our shop');process.exit(1)}
if(!now.p.every((v,i)=>v===PRICES[i])){
  const sig=await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(ix(1,PRICES.map(u64),[k(payer.publicKey,false,true),k(config,true)])),[payer]));
  console.log('set_prices',sig.slice(0,10)+'…'); now=await cfg()}
console.log('after ',now.p.join(),'as intended',now.p.every((v,i)=>v===PRICES[i]));
if(process.argv[2]!=='test') process.exit(0);
const user=Keypair.generate();
await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(SystemProgram.transfer({fromPubkey:payer.publicKey,toPubkey:user.publicKey,lamports:0.01*LAMPORTS_PER_SOL})),[payer]));
const ata=await retry(()=>getOrCreateAssociatedTokenAccount(c,payer,mint,user.publicKey));
await retry(()=>mintTo(c,payer,mint,ata.address,payer,30n*G));
const [player]=PublicKey.findProgramAddressSync([Buffer.from('player2'),user.publicKey.toBuffer()],program);
const keys=[k(user.publicKey,false,true),k(config,true),k(mint,true),k(ata.address,true),k(player,true),k(TOKEN_PROGRAM_ID,false)];
const join=ix(2,[],[k(user.publicKey,true,true),k(player,true),k(SystemProgram.programId,false)]);
const pack=have=>ix(5,[u64(5n*G),u64(5),u64(have)],keys);
const tx=new Transaction().add(join,pack(0),pack(5),pack(10),pack(15));
const sig=await retry(()=>sendAndConfirmTransaction(c,tx,[user]));
const d=(await c.getAccountInfo(player)).data, bal=(await c.getTokenAccountBalance(ata.address)).value.uiAmount;
console.log('four packs in one transaction',sig.slice(0,10)+'…','towers',d.readBigUInt64LE(48),'burned',Number(d.readBigUInt64LE(56))/1e9,'Gold left',bal,'bytes',tx.serialize().length);
try{await sendAndConfirmTransaction(c,new Transaction().add(pack(15)),[user]);console.log('STALE COUNT ACCEPTED: wrong')}catch(e){console.log('same pack again refused:',/0x1775/.test(e.message)?'6005 CountChanged':e.message.slice(0,80))}
