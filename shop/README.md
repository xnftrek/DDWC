# DDWC shop (Rattle), version 2

The Gold sink for DDWC, written in Rattle and compiled to Solana sBPF with rattlec. Devnet only.

- `shop.rt`: the program. Its header comment lists instructions and records.
- `lib/`: rattlec's `cpi.rt`, `token.rt` and `system.rt` helpers, copied from the compiler repo.
- `shop.idl.json`: Anchor-format IDL for generating a client.
- `tests/ddwc_shop.rs`: six tests that run the program in Solana's VM (litesvm) against the real SPL Token program.
- `client/`: devnet scripts. `devnet-upgrade.mjs` upgrades the deployed program in place, `devnet-smoke.mjs` sets prices once and makes test purchases, `devnet-grant.mjs` gives a wallet devnet SOL and test Gold. They read keys from `keys/`, which is never committed.
- `devnet-state.json`: public addresses of the devnet deployment.

## What it sells

Everything a player owns is one 64-byte record, so a player pays account rent once (with the first purchase, in the same transaction) and only the network fee after that. Gold is burned with SPL Token's Burn; the program holds no Gold and no SOL.

| Item | Price in Gold |
|---|---|
| Hero slots, up to 8 | 1, then 10, 20, 40, 80, 160, 320, 640 |
| Four upgrade tracks, 5 levels each | 10, 20, 40, 80, 160 |
| Supply towers, pack of 5 | 25 |

Prices live in the Config record and the admin can change them with `set_prices`.

Version 1 sold a separate record per unlocked hero. Version 2 dropped that: a hero slot is a count, and which heroes a wallet owns is read from the heroes themselves. Version 2 uses new record seeds (`config2`, `player2`), so version 1 records are ignored.

## Build

    git clone https://github.com/RattleSolana/rattlec && cd rattlec && cargo build --release
    ./target/release/rattlec build path/to/shop.rt -o shop.so --idl shop.idl.json --idl-format anchor

Built and tested on 2026-12-21 with rattlec 0.4.0 at commit 109dccc. The compiler changes daily; rebuild and rerun the tests after updating it.

## Test

Copy `tests/ddwc_shop.rs` into rattlec's `harness/tests/`, point its `SHOP` constant at `shop.rt`, then:

    cd harness && cargo test --release --test ddwc_shop

## Status

Devnet-only software, not audited. rattlec is an unaudited research preview and does not run Rattle's prover. Prices double per level in a plain loop with no overflow check; the admin limits (at most 16 slots and 16 levels) keep sane prices far from overflow, but an absurd base price set by the admin could wrap. The program is upgradeable by its deployer. Do not deploy to mainnet as it stands.
