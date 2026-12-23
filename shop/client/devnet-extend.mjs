// Give the devnet shop program more room, so an upgrade can be larger than today's program. Devnet only.
//   node devnet-extend.mjs 24000
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,TransactionInstruction,sendAndConfirmTransaction} from '@solana/web3.js';
import fs from 'fs';
const add=Number(process.argv[2]||0); if(!(add>0&&add<=100000)){console.log('usage: node devnet-extend.mjs <bytes>');process.exit(1)}
const c=new Connection('https://api.devnet.solana.com','confirmed');
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const LOADER=new PublicKey('BPFLoaderUpgradeab1e11111111111111111111111');
const program=new PublicKey(JSON.parse(fs.readFileSync('../devnet-state.json')).program);
const [pdata]=PublicKey.findProgramAddressSync([program.toBuffer()],LOADER);
const cap=async()=>(await c.getAccountInfo(pdata)).data.length-45;
const before=await cap(); console.log('capacity before',before);
const data=n=>{const b=Buffer.alloc(8);b.writeUInt32LE(n,0);b.writeUInt32LE(add,4);return b};
const keys=checked=>[{pubkey:pdata,isSigner:false,isWritable:true},{pubkey:program,isSigner:false,isWritable:true},
  ...(checked?[{pubkey:payer.publicKey,isSigner:true,isWritable:false}]:[]),
  {pubkey:SystemProgram.programId,isSigner:false,isWritable:false},{pubkey:payer.publicKey,isSigner:true,isWritable:true}];
// 6 = ExtendProgram; 9 = ExtendProgramChecked (the upgrade authority signs), which newer clusters require
for(const [n,checked] of [[9,true],[6,false]]){
  try{const sig=await sendAndConfirmTransaction(c,new Transaction().add(new TransactionInstruction({programId:LOADER,keys:keys(checked),data:data(n)})),[payer]);console.log(checked?'extended (checked)':'extended',sig.slice(0,12)+'…');break}
  catch(e){console.log((checked?'checked':'plain')+' form refused:',String(e.message).split('\n')[0].slice(0,160))}
}
console.log('capacity after',await cap(),'payer SOL',(await c.getBalance(payer.publicKey))/1e9);
