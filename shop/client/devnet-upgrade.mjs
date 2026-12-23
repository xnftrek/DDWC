// Upgrade the devnet shop program in place from ../shop.so. Devnet only.
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,TransactionInstruction,sendAndConfirmTransaction,SYSVAR_RENT_PUBKEY,SYSVAR_CLOCK_PUBKEY} from '@solana/web3.js';
import fs from 'fs';
const c=new Connection('https://api.devnet.solana.com','confirmed');
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const LOADER=new PublicKey('BPFLoaderUpgradeab1e11111111111111111111111');
const program=new PublicKey(JSON.parse(fs.readFileSync('../devnet-state.json')).program);
const so=fs.readFileSync('../shop.so');
const [pdata]=PublicKey.findProgramAddressSync([program.toBuffer()],LOADER);
const pd=await c.getAccountInfo(pdata); const cap=pd.data.length-45;
const auth=pd.data[12]===1?new PublicKey(pd.data.subarray(13,45)).toBase58():'none';
console.log('program data capacity',cap,'new size',so.length,'authority is payer:',auth===payer.publicKey.toBase58());
// Only the reviewed file may be uploaded. After any rebuild, a reviewer matches the new bytes to the source first, and this line changes with the review.
const REVIEWED='72dde0bd18f5ba724edf4d58de64380ce3ac63c5101013aaf5e79f482bd7e1cc';
{const {createHash}=await import('crypto');const sha=createHash('sha256').update(so).digest('hex');
 if(sha!==REVIEWED){console.log('STOP: shop.so is',sha,'\nnot the reviewed program',REVIEWED);process.exit(1)}}
if(auth!==payer.publicKey.toBase58()) process.exit(1);
if(so.length>cap){console.log('The program needs',so.length-cap,'more bytes: run  node devnet-extend.mjs',so.length-cap+4096,' first (an upgrade shrinks the space back to the program\'s size).');process.exit(1)}
const u32=n=>{const b=Buffer.alloc(4);b.writeUInt32LE(n);return b}, u64=n=>{const b=Buffer.alloc(8);b.writeBigUInt64LE(BigInt(n));return b};
const retry=async f=>{for(let t=0;;t++){try{return await f()}catch(e){if(t>8)throw e;await new Promise(r=>setTimeout(r,2500*(t+1)))}}};
const BF='../keys/buffer.json';const fresh=!fs.existsSync(BF);const buffer=fresh?Keypair.generate():Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync(BF))));if(fresh)fs.writeFileSync(BF,JSON.stringify([...buffer.secretKey]));const space=37+so.length;
const lam=await retry(()=>c.getMinimumBalanceForRentExemption(space));
if(!(await retry(()=>c.getAccountInfo(buffer.publicKey)))) await sendAndConfirmTransaction(c,new Transaction().add(
  SystemProgram.createAccount({fromPubkey:payer.publicKey,newAccountPubkey:buffer.publicKey,lamports:lam,space,programId:LOADER}),
  new TransactionInstruction({programId:LOADER,keys:[{pubkey:buffer.publicKey,isSigner:false,isWritable:true},{pubkey:payer.publicKey,isSigner:false,isWritable:false}],data:u32(0)})),[payer,buffer]);
const CH=900; const chunks=[]; for(let o=0;o<so.length;o+=CH) chunks.push(o);
const write=async o=>{const part=so.subarray(o,o+CH);for(let t=0;t<6;t++){try{await sendAndConfirmTransaction(c,new Transaction().add(new TransactionInstruction({programId:LOADER,keys:[{pubkey:buffer.publicKey,isSigner:false,isWritable:true},{pubkey:payer.publicKey,isSigner:true,isWritable:false}],data:Buffer.concat([u32(1),u32(o),u64(part.length),part])})),[payer]);return}catch(e){await new Promise(r=>setTimeout(r,1500*(t+1)))}}throw new Error('write failed at '+o)};
let have=(await retry(()=>c.getAccountInfo(buffer.publicKey))).data.subarray(37);
for(const o of chunks){if(Buffer.compare(have.subarray(o,o+CH),so.subarray(o,o+CH))===0)continue;await write(o);await new Promise(r=>setTimeout(r,350))}
const b=await retry(()=>c.getAccountInfo(buffer.publicKey)); console.log('buffer matches file:',Buffer.compare(b.data.subarray(37),so)===0);
if(Buffer.compare(b.data.subarray(37),so)!==0) process.exit(1);
const sig=await retry(()=>sendAndConfirmTransaction(c,new Transaction().add(new TransactionInstruction({programId:LOADER,keys:[
  {pubkey:pdata,isSigner:false,isWritable:true},{pubkey:program,isSigner:false,isWritable:true},{pubkey:buffer.publicKey,isSigner:false,isWritable:true},{pubkey:payer.publicKey,isSigner:false,isWritable:true},
  {pubkey:SYSVAR_RENT_PUBKEY,isSigner:false,isWritable:false},{pubkey:SYSVAR_CLOCK_PUBKEY,isSigner:false,isWritable:false},{pubkey:payer.publicKey,isSigner:true,isWritable:false}],data:u32(3)})),[payer]));fs.unlinkSync(BF);
console.log('upgraded',sig.slice(0,12)+'…','payer SOL',(await c.getBalance(payer.publicKey))/1e9);
