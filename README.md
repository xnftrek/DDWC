# DDWC

A fan-made, old-school strategy game for the DeFi Dungeons community. Gather, build, train an army and lead it with a hero from your wallet. Gold spent in the game's shop is burned.

**Play:** https://xnftrek.github.io/ddwc/

Status: prototype. Single player against an AI, touch-first for iPad, mouse and keyboard also work.

## What is here

- `index.html`: the whole game, plain JavaScript in one file.
- `heroes.png`, `heroes.js`: a snapshot of the DeFi Dungeons hero collection (portraits, class, owner, in-play flag) taken on 2026-12-20.
- `traits.png`, `traits.js`: portrait layers used to compose faces for ordinary troops.
- `shop/`: the Gold shop, a Solana program written in Rattle, deployed on devnet only. See `shop/README.md`.

## Notes

- Hero art belongs to DeFi Dungeons and its holders. This is an unofficial fan project.
- The shop is unaudited devnet software. No real Gold is involved yet.
