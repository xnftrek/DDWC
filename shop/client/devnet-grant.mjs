// Gives a wallet what it needs to try the DDWC shop on DEVNET: a little devnet SOL, test Gold, and test copies of heroes.
// A test copy is a devnet Core asset in the test collection whose name is the real (mainnet) hero's address.
// Usage: node devnet-grant.mjs <wallet> [--sol 0.3] [--gold 5000] [mainnet hero address ...]
import fs from 'fs';
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,sendAndConfirmTransaction,LAMPORTS_PER_SOL} from '@solana/web3.js';
import {getOrCreateAssociatedTokenAccount,mintTo} from '@solana/spl-token';
import {createUmi} from '@metaplex-foundation/umi-bundle-defaults';
import {mplCore,create,fetchCollection} from '@metaplex-foundation/mpl-core';
import {generateSigner,keypairIdentity,publicKey as umiPk} from '@metaplex-foundation/umi';
const RPC='https://api.devnet.solana.com', conn=new Connection(RPC,'confirmed');
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const st=JSON.parse(fs.readFileSync('../devnet-state.json'));
const a=process.argv.slice(2), wallet=new PublicKey(a.shift()); let sol=0.3, gold=5000; const heroes=[];
while(a.length){const x=a.shift(); if(x==='--sol')sol=+a.shift(); else if(x==='--gold')gold=+a.shift(); else heroes.push(new PublicKey(x).toBase58())}
const have=await conn.getBalance(wallet);
if(have<sol*LAMPORTS_PER_SOL*0.5){await sendAndConfirmTransaction(conn,new Transaction().add(SystemProgram.transfer({fromPubkey:payer.publicKey,toPubkey:wallet,lamports:Math.round(sol*LAMPORTS_PER_SOL)})),[payer]);console.log('sent',sol,'devnet SOL')}
const mint=new PublicKey(st.mint), acc=await getOrCreateAssociatedTokenAccount(conn,payer,mint,wallet);
if(acc.amount<BigInt(gold)*10n**9n/2n){await mintTo(conn,payer,mint,acc.address,payer,BigInt(gold)*10n**9n);console.log('minted',gold,'test Gold')}
const CORE=new PublicKey('CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d');
const mine=await conn.getProgramAccounts(CORE,{filters:[{memcmp:{offset:1,bytes:wallet.toBase58()}},{memcmp:{offset:34,bytes:st.collection}}]});
const names=new Set(mine.map(x=>{const d=x.account.data;return d.subarray(70,70+d.readUInt32LE(66)).toString()}));
const umi=createUmi(RPC).use(mplCore());umi.use(keypairIdentity(umi.eddsa.createKeypairFromSecretKey(payer.secretKey)));
const col=await fetchCollection(umi,umiPk(st.collection));
for(const h of heroes){ if(names.has(h)){console.log('copy exists',h);continue}
  const s=generateSigner(umi);await create(umi,{asset:s,collection:col,owner:umiPk(wallet.toBase58()),name:h,uri:'https://xnftrek.github.io/DDWC/'}).sendAndConfirm(umi);console.log('test copy',h,'->',s.publicKey)}
console.log('payer balance',(await conn.getBalance(payer.publicKey))/LAMPORTS_PER_SOL);
