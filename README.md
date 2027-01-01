# DDWC

A fan-made, old-school strategy game for the DeFi Dungeons community. Gather, build, train an army and lead it with a hero from your wallet. Gold spent in the game's shop is burned.

**Play:** https://ddwc.xnftrek.com/

Status: prototype. Single player against an AI, touch-first for iPad, mouse and keyboard also work.

## What is here

- `index.html`: the whole game, plain JavaScript in one file.
- `heroes.png`, `heroes.js`: a snapshot of the DeFi Dungeons hero collection (portraits, class, owner, in-play flag) taken on 2026-12-20.
- `traits.png`, `traits.js`: portrait layers used to compose faces for ordinary troops.
- `shop/`: the Gold shop, a Solana program written in Rattle, live on Solana mainnet. See `shop/README.md`.

## Notes

- Hero art belongs to DeFi Dungeons and its holders. This is an unofficial fan project.
- The shop burns real Gold, and a purchase cannot be undone. The program was reviewed before release but has had no professional audit.

## Live connection

On the game site the start screen can:

- **Look up a wallet's heroes.** Ownership comes from the archive snapshot in this repository. A live lookup is tried first against Solana's public endpoint, which currently refuses browser requests, so the snapshot is what you see.
- **Connect a wallet** (Solflare, Phantom or Backpack, where the browser has one) and use the **Gold shop**: hero slots, four upgrade tracks and Favours. Purchases burn real Gold on mainnet.

No API key is published with the site. Files: `net.js` (wallet, lookup, shop client), `addrs.txt` (hero addresses in archive order), `vendor/` (pinned copy of @solana/web3.js 1.99.0).

On devnet a hero is represented by a test copy whose name is the real hero's address. `shop/client/devnet-grant.mjs` gives a wallet devnet SOL, test Gold and test copies.

Warrior #1816 is the free leader for everyone. Any other hero must be unlocked in the shop by a connected wallet, and shop upgrades apply only while connected.
