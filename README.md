# DDWC

A fan-made, old-school strategy game for the DeFi Dungeons community. Gather, build, train an army and lead it with a hero from your wallet. Gold spent in the game's shop is burned.

**Play:** https://xnftrek.github.io/DDWC/

Status: prototype. Single player against an AI, touch-first for iPad, mouse and keyboard also work.

## What is here

- `index.html`: the whole game, plain JavaScript in one file.
- `heroes.png`, `heroes.js`: a snapshot of the DeFi Dungeons hero collection (portraits, class, owner, in-play flag) taken on 2026-12-20.
- `traits.png`, `traits.js`: portrait layers used to compose faces for ordinary troops.
- `shop/`: the Gold shop, a Solana program written in Rattle, deployed on devnet only. See `shop/README.md`.

## Notes

- Hero art belongs to DeFi Dungeons and its holders. This is an unofficial fan project.
- The shop is unaudited devnet software. No real Gold is involved yet.

## Live connection (devnet test)

On the GitHub Pages site the start screen can:

- **Look up a wallet's heroes.** Ownership comes from the archive snapshot in this repository. A live lookup is tried first against Solana's public endpoint, which currently refuses browser requests, so the snapshot is what you see.
- **Connect a wallet** (Solflare, Phantom or Backpack, where the browser has one) and use the **Gold shop on devnet**: unlock a hero as leader and buy the four upgrade tracks with test Gold. Purchases burn test Gold. Nothing touches mainnet.

No API key is published with the site. Files: `net.js` (wallet, lookup, shop client), `addrs.txt` (hero addresses in archive order), `vendor/` (pinned copy of @solana/web3.js 1.99.0).

On devnet a hero is represented by a test copy whose name is the real hero's address. `shop/client/devnet-grant.mjs` gives a wallet devnet SOL, test Gold and test copies.

Goblin #11050 is the free leader for everyone. Any other hero must be unlocked in the shop by a connected wallet, and shop upgrades apply only while connected.
