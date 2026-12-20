# DDWC shop (Rattle)

The Gold sink for DDWC, written in Rattle and compiled to Solana sBPF with rattlec.

- `shop.rt`: the program. Its header comment lists instructions and records.
- `lib/`: rattlec's `cpi.rt`, `token.rt` and `system.rt` helpers, copied from the compiler repo.
- `shop.so`: the compiled program (not deployed anywhere yet).
- `shop.idl.json`: Anchor-format IDL for generating a client.
- `tests/ddwc_shop.rs`: five tests that run the program in Solana's VM (litesvm) against the real SPL Token program.

## Build

    git clone https://github.com/RattleSolana/rattlec && cd rattlec && cargo build --release
    ./target/release/rattlec build path/to/shop.rt -o shop.so --idl shop.idl.json --idl-format anchor

Built and tested on 2026-12-20 with rattlec 0.4.0 at commit 109dccc. The compiler changes daily; rebuild and rerun the tests after updating it.

## Test

Copy `tests/ddwc_shop.rs` into rattlec's `harness/tests/`, point its `SHOP` constant at `shop.rt`, then:

    cd harness && cargo test --release --test ddwc_shop

## Status

Devnet-only software. rattlec is unaudited and does not run Rattle's prover, so the `ensures` clause in `shop.rt` is documentation, not a checked proof. Prices in the tests (1000 / 100 / +50 per level / 3 levels) are placeholders.
