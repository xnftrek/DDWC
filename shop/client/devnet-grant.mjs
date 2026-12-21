// Gives a wallet what it needs to try the DDWC shop on DEVNET: a little devnet SOL and test Gold.
// Usage: node devnet-grant.mjs <wallet> [--sol 0.3] [--gold 5000]
import fs from 'fs';
import {Connection,Keypair,PublicKey,SystemProgram,Transaction,sendAndConfirmTransaction,LAMPORTS_PER_SOL} from '@solana/web3.js';
import {getOrCreateAssociatedTokenAccount,mintTo} from '@solana/spl-token';
const RPC='https://api.devnet.solana.com', conn=new Connection(RPC,'confirmed');
const payer=Keypair.fromSecretKey(Uint8Array.from(JSON.parse(fs.readFileSync('../keys/payer.json'))));
const st=JSON.parse(fs.readFileSync('../devnet-state.json'));
const a=process.argv.slice(2), wallet=new PublicKey(a.shift()); let sol=0.3, gold=5000;
while(a.length){const x=a.shift(); if(x==='--sol')sol=+a.shift(); else if(x==='--gold')gold=+a.shift();}
const have=await conn.getBalance(wallet);
if(have<sol*LAMPORTS_PER_SOL*0.5){await sendAndConfirmTransaction(conn,new Transaction().add(SystemProgram.transfer({fromPubkey:payer.publicKey,toPubkey:wallet,lamports:Math.round(sol*LAMPORTS_PER_SOL)})),[payer]);console.log('sent',sol,'devnet SOL')}
const mint=new PublicKey(st.mint), acc=await getOrCreateAssociatedTokenAccount(conn,payer,mint,wallet);
if(acc.amount<BigInt(gold)*10n**9n/2n){await mintTo(conn,payer,mint,acc.address,payer,BigInt(gold)*10n**9n);console.log('minted',gold,'test Gold')}
console.log('payer balance',(await conn.getBalance(payer.publicKey))/LAMPORTS_PER_SOL);
