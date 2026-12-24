# DDWC shop (Rattle), version 3

The Gold sink for DDWC, written in Rattle and compiled to Solana sBPF with rattlec. Devnet only.

- `shop.rt`: the program. Its header comment lists instructions and records.
- `lib/`: rattlec's `cpi.rt`, `token.rt` and `system.rt` helpers, copied from the compiler repo.
- `shop.idl.json`: Anchor-format IDL for generating a client.
- `tests/ddwc_shop.rs`: 22 tests that run **the file `shop.so` itself** (checked against its SHA-256, not a fresh compile) in Solana's VM (litesvm) against the real SPL Token program. They need no key: signature checking is off in the VM, the program's own signer checks are not. They include the tests from both security reviews of 2026-12-23. Needs the rattlec harness crates and `sha2`; set `SHOP_SO` to the file.
- `client/`: devnet scripts, with exact package versions and a lockfile (`npm ci`). `devnet-upgrade.mjs` upgrades the deployed program in place; `devnet-extend.mjs <bytes>` gives it more room first when a build is larger (an upgrade shrinks the room back to the program's size); `devnet-smoke.mjs` sets the shop up once, checks that its admin and prices are ours, then makes test purchases and tries what must be refused; `devnet-grant.mjs` gives a wallet devnet SOL and test Gold. They read keys from `keys/`, which is never committed.
- `devnet-state.json`: public addresses of the devnet deployment.

## What version 3 changed (security review, 2026-12-23)

- **The first admin and the Gold mint are written into the program.** Only that admin can run `setup`, and only for that mint. This build is for devnet: admin `EEANFdia…VBBp`, test mint `FG6S4V…24Nk`. A mainnet build changes both addresses and is a different program that needs its own review.
- **Every purchase says the most it will pay and how many the player has now**: `buy_slot(max_price, expected_slots)`, `buy_upgrade(track, max_price, expected_level)`, `buy_towers(max_price, min_towers, expected_towers)`. A price that went up (6004), the same purchase a second time (6005) or a smaller tower pack (6007) is refused and burns nothing.
- **No base price above 100,000 Gold.**
- **`set_paused(flag)`** stops and reopens every purchase (6006). **`set_admin()`** hands the admin role over; the old and the new admin both sign.
- Settings live in a new record, seeds `config3` (152 bytes: version 2's layout plus `paused` at 144). Players' records are unchanged (`player2`), so everything bought under version 2 is kept. The shop's "total burned" counter started again at 0; version 2's total (124 test Gold) is still in the old `config2` record.

## What it sells

Everything a player owns is one 64-byte record, so a player pays account rent once (with the first purchase, in the same transaction) and only the network fee after that. Gold is burned with SPL Token's Burn; the program holds no Gold and no SOL.

| Item | Price in Gold |
|---|---|
| Hero slots, up to 8 | 1, then 10, 20, 40, 80, 160, 320, 640 |
| Four upgrade tracks, 5 levels each | 10, 20, 40, 80, 160 |
| Favours (the record calls them towers), pack of 5 | 5 |

Prices live in the Config record and the admin can change them with `set_prices`.

Version 1 sold a separate record per unlocked hero. Version 2 dropped that: a hero slot is a count, and which heroes a wallet owns is read from the heroes themselves.

## Build

    git clone https://github.com/RattleSolana/rattlec && cd rattlec && cargo build --release
    ./target/release/rattlec build path/to/shop.rt -o shop.so --idl shop.idl.json --idl-format anchor

Version 3 built and tested on 2026-12-23 with rattlec 0.4.0 at commit 109dccc: `shop.so` is 69,200 bytes, SHA-256 beginning `72dde0bd18f5ba724edf`, and is byte-identical to what is deployed on devnet. The compiler changes daily; rebuild and rerun the tests after updating it.

## Test

Copy `tests/ddwc_shop.rs` into rattlec's `harness/tests/`, point its `SHOP` constant at `shop.rt`, then:

    cd harness && cargo test --release --test ddwc_shop

## The reviewed program

The Rattle rule for this shop: **the file is the program.** What is deployed is the reviewed `shop.so`, byte for byte. Nobody rebuilds "to be safe"; any change, even the same source with a newer compiler, needs a new match of bytecode to source by a reviewer who did not write the change, before it is deployed. `devnet-upgrade.mjs` refuses to upload any other file.

| | |
|---|---|
| File | `shop.so`, 69,200 bytes, 6,847 instructions |
| SHA-256 | `72dde0bd18f5ba724edf4d58de64380ce3ac63c5101013aaf5e79f482bd7e1cc` |
| Source | `shop.rt` with `lib/` as committed at `f8c39f6` (unchanged since) |
| Compiler | rattlec 0.4.0, https://github.com/RattleSolana/Rattle-Svm at commit `109dccc01e11351735b1d96b33fba8f4c6960118` (2026-12-19), built with rustc 1.97.0 |
| Command | `rattlec build shop.rt -o shop.so --idl shop.idl.json --idl-format anchor` |
| Built-in admin | `EEANFdia3i3BuFKXTjuZNmeaKScDrbuwcguw1qoWVBBp` (devnet) |
| Built-in Gold mint | `FG6S4VWG6NGZGkSm9nLHDkim58frXMAGWf47DJdw24Nk` (devnet test mint) |
| Deployed | devnet `BQD8VkfZFo2EWaYvtidRgE5ZRNCeJX585dJVN7mpCDRa`, read back and compared on 2026-12-23 |
| Reviewed | twice on 2026-12-23: `opus-handoff/security-review.md` (version 2) and `security-review-2.md` (these bytes, fully matched to the source) |

A second build from a clean copy of the source on the same machine gave the same bytes. A build on a second machine has not been done yet.

**The mainnet build** differs in the two built-in addresses only. The second review's `opus-handoff/security/v3/mainnet_build.py` predicts its SHA-256 from this file and the two mainnet addresses (184 bytes change: the admin once and the mint twice as bytes, and both as text). Build, compare with the prediction, and deploy only on MATCH. The admin address must be 44 characters long.

## Status

Devnet-only software. Reviewed once by an independent reviewer on 2026-12-23 (version 2 bytes, matched to the source); version 3 fixes that review's findings 1, 2, 4 and 5; the same reviewer then matched version 3's bytes to its source in full and could not repeat any of them. rattlec is an unaudited research preview and does not run Rattle's prover. Every doubling is overflow-checked by the compiler, and the price ceiling keeps prices far from the limit. The program is upgradeable by its deployer, one plain-file key that is also the admin: before real Gold that must become a multisig and a hardware wallet. Do not deploy to mainnet as it stands.
