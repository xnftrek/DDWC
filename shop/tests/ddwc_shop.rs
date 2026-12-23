//! Tests for DDWC shop version 3, run in Solana's VM (litesvm) against the real SPL Token program.
//! They compile shop.rt as it is, so they test the exact program that is deployed: the admin is the built-in
//! devnet admin (its devnet keypair is read from KEYS, never printed) and Gold is the built-in devnet test mint.
//! The second half comes from the security review of 2026-12-23 (opus-handoff/security/ddwc_shop_security.rs),
//! adapted to the new purchase arguments.
//!     cargo test --release --test ddwc_shop
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_keypair::Keypair;
use solana_message::Message;
use solana_signer::Signer;
use solana_transaction::Transaction;
use std::str::FromStr;

const TOKEN: &str = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA";
const SHOP: &str = "/home/claude/ddwc-shop/shop.rt";   // point this at shop.rt
const KEYS: &str = "/home/claude/ddwc-shop/keys/payer.json";
const ADMIN: &str = "EEANFdia3i3BuFKXTjuZNmeaKScDrbuwcguw1qoWVBBp";
const MINT: &str = "FG6S4VWG6NGZGkSm9nLHDkim58frXMAGWf47DJdw24Nk";
type R = Result<Vec<String>, (String, Vec<String>)>;

fn key(s: &str) -> Address { Address::from_str(s).unwrap() }
fn u64s(v: &[u64]) -> Vec<u8> { v.iter().flat_map(|x| x.to_le_bytes()).collect() }
fn rd(d: &[u8], at: usize) -> u64 { u64::from_le_bytes(d[at..at + 8].try_into().unwrap()) }

struct T { svm: LiteSVM, id: Address, admin: Keypair, mint: Address, config: Address }

fn mint_data(supply: u64) -> Vec<u8> { let mut d = vec![0u8; 82]; d[36..44].copy_from_slice(&supply.to_le_bytes()); d[44] = 9; d[45] = 1; d }
fn token_data(mint: &Address, owner: &Address, amount: u64) -> Vec<u8> {
    let mut d = vec![0u8; 165]; d[0..32].copy_from_slice(mint.as_ref()); d[32..64].copy_from_slice(owner.as_ref());
    d[64..72].copy_from_slice(&amount.to_le_bytes()); d[108] = 1; d
}
fn send(t: &mut T, signers: &[&Keypair], tag: u8, args: Vec<u8>, accounts: Vec<AccountMeta>) -> R {
    let ix = Instruction { program_id: t.id, accounts, data: [vec![tag], args].concat() };
    t.svm.expire_blockhash();
    let tx = Transaction::new(signers, Message::new(&[ix], Some(&signers[0].pubkey())), t.svm.latest_blockhash());
    t.svm.send_transaction(tx).map(|m| m.logs).map_err(|e| (format!("{:?}", e.err), e.meta.logs))
}
fn ok(r: R) -> Vec<String> { r.unwrap_or_else(|(e, l)| panic!("{e} {l:#?}")) }
fn fails_with(r: R, code: u32) { let (e, l) = r.expect_err("should fail"); assert!(e.contains(&format!("Custom({code})")), "{e} {l:#?}"); }


const G: u64 = 1_000_000_000;
const SUPPLY: u64 = 600_000 * G;
const SYS: &str = "11111111111111111111111111111111";
const TOKEN22: &str = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb";
/// slot_first, slot_next, max_slots, upgrade_base, max_level, pack_price, pack_size: the live prices, in Gold's 9 decimals.
const REAL: [u64; 7] = [G, 10 * G, 8, 10 * G, 5, 25 * G, 5];
const ANY: u64 = u64::MAX;      // "I will pay whatever it costs": only for tests that are about something else
// Errors
const NO_TRACK: u32 = 6000; const MAX_LEVEL: u32 = 6001; const MAX_SLOTS: u32 = 6002; const BAD_PRICES: u32 = 6003;
const PRICE_CHANGED: u32 = 6004; const COUNT_CHANGED: u32 = 6005; const PAUSED: u32 = 6006; const PACK_CHANGED: u32 = 6007;
const WRONG_ADDRESS: u32 = 2006;

fn admin_key() -> Keypair {
    let v: Vec<u8> = std::fs::read_to_string(KEYS).expect("the devnet admin keypair").trim().trim_start_matches('[').trim_end_matches(']').split(',').map(|x| x.trim().parse().unwrap()).collect();
    let k = Keypair::try_from(&v[..]).unwrap();
    assert_eq!(k.pubkey(), key(ADMIN), "KEYS is not the built-in admin");
    k
}
fn put(svm: &mut LiteSVM, at: Address, data: Vec<u8>, owner: Address) {
    svm.set_account(at, Account { lamports: 1_000_000_000, data, owner, executable: false, rent_epoch: 0 }).unwrap();
}
/// The program deployed and not yet set up.
fn bare() -> T {
    let elf = rattlec::compile_file(SHOP).unwrap_or_else(|e| panic!("{SHOP}:{e}"));
    let mut svm = LiteSVM::new().with_mainnet_features();
    let id = Address::new_unique();
    svm.add_program(id, &elf).unwrap();
    let admin = admin_key();
    svm.airdrop(&admin.pubkey(), 10 * G).unwrap();
    let mint = key(MINT);
    put(&mut svm, mint, mint_data(SUPPLY), key(TOKEN));
    let (config, _) = Address::find_program_address(&[b"config3"], &id);
    T { svm, id, admin, mint, config }
}
fn run_setup(t: &mut T, who: &Keypair, mint: Address, prices: &[u64]) -> R {
    let metas = vec![AccountMeta::new(who.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new_readonly(mint, false), AccountMeta::new_readonly(key(SYS), false)];
    send(t, &[who], 0, u64s(prices), metas)
}
fn setup() -> T { let mut t = bare(); let (a, m) = (t.admin.insecure_clone(), t.mint); ok(run_setup(&mut t, &a, m, &REAL)); t }
fn set_prices_as(t: &mut T, who: &Keypair, prices: &[u64]) -> R {
    let c = t.config;
    send(t, &[who], 1, u64s(prices), vec![AccountMeta::new_readonly(who.pubkey(), true), AccountMeta::new(c, false)])
}
fn set_prices(t: &mut T, prices: &[u64]) -> R { let a = t.admin.insecure_clone(); set_prices_as(t, &a, prices) }
fn pause_as(t: &mut T, who: &Keypair, flag: u64) -> R {
    let c = t.config;
    send(t, &[who], 6, u64s(&[flag]), vec![AccountMeta::new_readonly(who.pubkey(), true), AccountMeta::new(c, false)])
}
struct P { user: Keypair, gold: Address, player: Address }
fn wallet(t: &mut T, gold_amount: u64) -> P {
    let user = Keypair::new();
    t.svm.airdrop(&user.pubkey(), 10 * G).unwrap();
    let gold = Address::new_unique();
    let d = token_data(&t.mint, &user.pubkey(), gold_amount);
    put(&mut t.svm, gold, d, key(TOKEN));
    let (player, _) = Address::find_program_address(&[b"player2", user.pubkey().as_ref()], &t.id);
    P { user, gold, player }
}
fn join(t: &mut T, p: &P) -> R {
    let u = p.user.insecure_clone();
    send(t, &[&u], 2, vec![], vec![AccountMeta::new(u.pubkey(), true), AccountMeta::new(p.player, false), AccountMeta::new_readonly(key(SYS), false)])
}
fn player(t: &mut T, gold_amount: u64) -> P { let p = wallet(t, gold_amount); ok(join(t, &p)); p }
fn metas(t: &T, p: &P, gold: Address) -> Vec<AccountMeta> {
    vec![AccountMeta::new_readonly(p.user.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(t.mint, false), AccountMeta::new(gold, false),
        AccountMeta::new(p.player, false), AccountMeta::new_readonly(key(TOKEN), false)]
}
fn buy(t: &mut T, p: &P, gold: Address, tag: u8, args: Vec<u8>) -> R { let (u, m) = (p.user.insecure_clone(), metas(t, p, gold)); send(t, &[&u], tag, args, m) }
/// buy_slot(max_price, expected_slots)
fn slot(t: &mut T, p: &P, max: u64, have: u64) -> R { buy(t, p, p.gold, 3, u64s(&[max, have])) }
/// buy_upgrade(track, max_price, expected_level)
fn upgrade(t: &mut T, p: &P, track: u8, max: u64, have: u64) -> R { buy(t, p, p.gold, 4, [vec![track], u64s(&[max, have])].concat()) }
/// buy_towers(max_price, min_towers, expected_towers)
fn towers(t: &mut T, p: &P, max: u64, min: u64, have: u64) -> R { buy(t, p, p.gold, 5, u64s(&[max, min, have])) }
fn gold(t: &T, k: &Address) -> u64 { rd(&t.svm.get_account(k).unwrap().data, 64) }
fn supply(t: &T) -> u64 { rd(&t.svm.get_account(&t.mint).unwrap().data, 36) }
fn cfg(t: &T, at: usize) -> u64 { rd(&t.svm.get_account(&t.config).unwrap().data, at) }
fn pl(t: &T, p: &P, at: usize) -> u64 { rd(&t.svm.get_account(&p.player).unwrap().data, at) }
// Player: 8 header, levels 8..40, slots 40, towers 48, burned 56. Config: total_burned 128, purchases 136, paused 144; 152 bytes.
const SLOTS: usize = 40; const TOWERS: usize = 48; const BURNED: usize = 56; const TOTAL: usize = 128; const COUNT: usize = 136; const PAUSE: usize = 144;
const SLOT_PRICES: [u64; 8] = [1, 10, 20, 40, 80, 160, 320, 640];
const LEVEL_PRICES: [u64; 5] = [10, 20, 40, 80, 160];

// ---------------------------------------------------- what the shop sells ----------------------------------------------------

#[test]
fn slots_cost_one_then_ten_doubling_and_stop_at_eight() {
    let mut t = setup();
    let p = player(&mut t, 5000 * G);
    let mut spent = 0;
    for (i, w) in SLOT_PRICES.iter().enumerate() {
        ok(slot(&mut t, &p, w * G, i as u64));                 // exactly the shown price is enough
        spent += w * G;
        assert_eq!(gold(&t, &p.gold), 5000 * G - spent, "slot {}", i + 1);
        assert_eq!(pl(&t, &p, SLOTS), i as u64 + 1);
    }
    assert_eq!(spent, 1271 * G);
    assert_eq!(supply(&t), SUPPLY - spent);
    assert_eq!((cfg(&t, TOTAL), cfg(&t, COUNT), pl(&t, &p, BURNED)), (spent, 8, spent));
    fails_with(slot(&mut t, &p, ANY, 8), MAX_SLOTS);
    assert_eq!(gold(&t, &p.gold), 5000 * G - spent);
}

#[test]
fn upgrades_double_per_level_and_stop_at_the_cap() {
    let mut t = setup();
    let p = player(&mut t, 5000 * G);
    let mut spent = 0;
    for (i, w) in LEVEL_PRICES.iter().enumerate() { ok(upgrade(&mut t, &p, 2, w * G, i as u64)); spent += w * G; assert_eq!(gold(&t, &p.gold), 5000 * G - spent); }
    assert_eq!((pl(&t, &p, 8 + 16), pl(&t, &p, 8)), (5, 0));
    fails_with(upgrade(&mut t, &p, 2, ANY, 5), MAX_LEVEL);
    fails_with(upgrade(&mut t, &p, 4, ANY, 0), NO_TRACK);
    ok(upgrade(&mut t, &p, 0, 10 * G, 0));
    assert_eq!(pl(&t, &p, 8), 1);
    assert_eq!(supply(&t), SUPPLY - 320 * G);
}

#[test]
fn a_tower_pack_adds_five_for_twenty_five() {
    let mut t = setup();
    let p = player(&mut t, 100 * G);
    ok(towers(&mut t, &p, 25 * G, 5, 0));
    ok(towers(&mut t, &p, 25 * G, 5, 5));
    assert_eq!((pl(&t, &p, TOWERS), gold(&t, &p.gold), pl(&t, &p, BURNED)), (10, 50 * G, 50 * G));
}

#[test]
fn one_gold_coin_is_enough_to_start() {
    let mut t = setup();
    let p = player(&mut t, G);
    ok(slot(&mut t, &p, G, 0));
    assert_eq!((pl(&t, &p, SLOTS), gold(&t, &p.gold)), (1, 0));
    assert!(slot(&mut t, &p, ANY, 1).is_err());
    assert_eq!(pl(&t, &p, SLOTS), 1);
}

#[test]
fn every_item_burns_the_displayed_price_in_nine_decimals() {
    let mut t = setup();
    let p = player(&mut t, 10_000 * G);
    let mut left = 10_000 * G;
    for (i, w) in SLOT_PRICES.iter().enumerate() { ok(slot(&mut t, &p, w * G, i as u64)); left -= w * G; assert_eq!(gold(&t, &p.gold), left); }
    for track in 0..4u8 { for (i, w) in LEVEL_PRICES.iter().enumerate() { ok(upgrade(&mut t, &p, track, w * G, i as u64)); left -= w * G; assert_eq!(gold(&t, &p.gold), left); } }
    ok(towers(&mut t, &p, 25 * G, 5, 0)); left -= 25 * G;
    assert_eq!(gold(&t, &p.gold), left);
    assert_eq!(cfg(&t, TOTAL), 10_000 * G - left);
}

// ---------------------------------------------------- not paying ----------------------------------------------------

#[test]
fn no_gold_no_purchase_and_no_one_elses_gold_or_record() {
    let mut t = setup();
    let poor = player(&mut t, 5 * G);
    let rich = player(&mut t, 5000 * G);
    assert!(upgrade(&mut t, &poor, 0, ANY, 0).is_err());
    assert_eq!(pl(&t, &poor, 8), 0);
    // someone else's Gold account
    assert!(buy(&mut t, &poor, rich.gold, 4, [vec![0], u64s(&[ANY, 0])].concat()).is_err());
    assert_eq!(gold(&t, &rich.gold), 5000 * G);
    // someone else's record, paying with your own Gold
    let mixed = P { user: rich.user.insecure_clone(), gold: rich.gold, player: poor.player };
    assert!(upgrade(&mut t, &mixed, 0, ANY, 0).is_err());
    assert_eq!(pl(&t, &poor, 8), 0);
    // a look-alike mint and Gold account: refused because the mint is not the built-in address
    let fake = Address::new_unique();
    put(&mut t.svm, fake, mint_data(SUPPLY), key(TOKEN));
    let fake_gold = Address::new_unique();
    let d = token_data(&fake, &poor.user.pubkey(), 9999 * G);
    put(&mut t.svm, fake_gold, d, key(TOKEN));
    let u = poor.user.insecure_clone();
    let mut m = metas(&t, &poor, fake_gold);
    m[2] = AccountMeta::new(fake, false);
    assert!(send(&mut t, &[&u], 4, [vec![0], u64s(&[ANY, 0])].concat(), m).is_err());
    // a look-alike token program
    let mut m = metas(&t, &poor, poor.gold);
    m[5] = AccountMeta::new_readonly(Address::new_unique(), false);
    assert!(send(&mut t, &[&u], 3, u64s(&[ANY, 0]), m).is_err());
    assert_eq!(pl(&t, &poor, SLOTS), 0);
    // no record yet
    let fresh = wallet(&mut t, 100 * G);
    assert!(slot(&mut t, &fresh, ANY, 0).is_err());
    assert_eq!(gold(&t, &fresh.gold), 100 * G);
    // joining twice
    assert!(join(&mut t, &poor).is_err());
    // the old instruction shapes (no arguments) are refused
    assert!(buy(&mut t, &rich, rich.gold, 3, vec![]).is_err());
    assert!(buy(&mut t, &rich, rich.gold, 4, vec![0]).is_err());
    assert!(buy(&mut t, &rich, rich.gold, 5, vec![]).is_err());
    assert_eq!(supply(&t), SUPPLY);
}

#[test]
fn frozen_delegated_repeated_and_read_only_accounts() {
    let mut t = setup();
    let p = player(&mut t, 100 * G);
    let q = wallet(&mut t, 100 * G);
    // frozen
    let mut d = token_data(&t.mint, &p.user.pubkey(), 100 * G);
    d[108] = 2;
    put(&mut t.svm, p.gold, d, key(TOKEN));
    fails_with(slot(&mut t, &p, ANY, 0), 2013);
    // somebody else's Gold, with the buyer approved as delegate
    let mut d = token_data(&t.mint, &q.user.pubkey(), 100 * G);
    d[72] = 1;
    d[76..108].copy_from_slice(p.user.pubkey().as_ref());
    d[121..129].copy_from_slice(&(100 * G).to_le_bytes());
    put(&mut t.svm, q.gold, d, key(TOKEN));
    fails_with(buy(&mut t, &p, q.gold, 3, u64s(&[ANY, 0])), 2010);
    // the same account twice, and a record passed read-only
    let d = token_data(&t.mint, &p.user.pubkey(), 100 * G);
    put(&mut t.svm, p.gold, d, key(TOKEN));
    let (u, c) = (p.user.insecure_clone(), t.config);
    let good = metas(&t, &p, p.gold);
    let mut twice = good.clone();
    twice[4] = AccountMeta::new(c, false);
    fails_with(send(&mut t, &[&u], 3, u64s(&[ANY, 0]), twice), 2001);
    let mut ro = good.clone();
    ro[4] = AccountMeta::new_readonly(p.player, false);
    fails_with(send(&mut t, &[&u], 3, u64s(&[ANY, 0]), ro), 2003);
    assert_eq!((gold(&t, &p.gold), pl(&t, &p, SLOTS)), (100 * G, 0));
}

// ---------------------------------------------------- the review's findings ----------------------------------------------------

/// Finding 1. Only the built-in admin can set up a fresh shop, and only for the built-in Gold mint.
#[test]
fn finding_1_a_stranger_cannot_set_up_a_fresh_shop() {
    let mut t = bare();
    let e = Keypair::new();
    t.svm.airdrop(&e.pubkey(), G).unwrap();
    let m = t.mint;
    fails_with(run_setup(&mut t, &e, m, &REAL), WRONG_ADDRESS);                     // a stranger, the right mint
    let fake = Address::new_unique();
    put(&mut t.svm, fake, mint_data(G), key(TOKEN));
    fails_with(run_setup(&mut t, &e, fake, &REAL), WRONG_ADDRESS);                  // a stranger, his own mint
    let a = t.admin.insecure_clone();
    fails_with(run_setup(&mut t, &a, fake, &REAL), WRONG_ADDRESS);                  // the admin, a wrong mint
    let m22 = Address::new_unique();
    put(&mut t.svm, m22, mint_data(G), key(TOKEN22));
    fails_with(run_setup(&mut t, &a, m22, &REAL), WRONG_ADDRESS);                   // the admin, a Token-2022 mint
    assert!(t.svm.get_account(&t.config).map_or(true, |c| c.data.is_empty()), "nothing was set up");
    ok(run_setup(&mut t, &a, m, &REAL));                                            // the admin, Gold
    assert!(run_setup(&mut t, &a, m, &REAL).is_err());                              // and only once
    assert_eq!(&t.svm.get_account(&t.config).unwrap().data[8..40], a.pubkey().as_ref());
}

/// Finding 2. The player signs at 1 Gold; the price becomes 5,000 Gold before the transaction runs.
#[test]
fn finding_2_a_purchase_never_burns_more_than_the_player_was_shown() {
    let mut t = setup();
    let p = player(&mut t, 10_000 * G);
    ok(set_prices(&mut t, &[5_000 * G, 10 * G, 8, 50 * G, 5, 100 * G, 1]));
    fails_with(slot(&mut t, &p, G, 0), PRICE_CHANGED);
    fails_with(upgrade(&mut t, &p, 0, 10 * G, 0), PRICE_CHANGED);
    fails_with(towers(&mut t, &p, 25 * G, 5, 0), PACK_CHANGED);                     // fewer towers in the pack than shown
    fails_with(towers(&mut t, &p, 25 * G, 1, 0), PRICE_CHANGED);
    assert_eq!((gold(&t, &p.gold), pl(&t, &p, SLOTS), pl(&t, &p, 8), pl(&t, &p, TOWERS)), (10_000 * G, 0, 0, 0));
    ok(set_prices(&mut t, &REAL));
    ok(slot(&mut t, &p, G, 0));                                                     // a lower or equal price is fine
    ok(slot(&mut t, &p, 500 * G, 1));
    assert_eq!(gold(&t, &p.gold), 10_000 * G - 11 * G);
}

/// Finding 2. No base price above 100,000 Gold, so nothing can reach a number that wraps.
#[test]
fn prices_have_a_ceiling() {
    let mut t = setup();
    let top = 100_000 * G;
    for i in [0usize, 1, 3, 5] { let mut v = REAL; v[i] = top + 1; fails_with(set_prices(&mut t, &v), BAD_PRICES); }
    fails_with(set_prices(&mut t, &[1 << 63, 1 << 63, 16, 1 << 63, 16, 1 << 63, 1000]), BAD_PRICES);
    fails_with(set_prices(&mut t, &[u64::MAX; 7]), BAD_PRICES);
    ok(set_prices(&mut t, &[top, top, 16, top, 16, top, 1000]));                    // the largest allowed
    let p = player(&mut t, u64::MAX);
    let mut have = 0;
    while have < 16 { ok(slot(&mut t, &p, ANY, have)); have += 1; }                 // 100,000 doubled 14 times still fits
    for l in 0..16 { ok(upgrade(&mut t, &p, 3, ANY, l)); }
    assert_eq!(pl(&t, &p, BURNED), top + top * ((1u64 << 15) - 1) + top * ((1u64 << 16) - 1));
}

/// Finding 4. The same purchase sent twice (a second tap, a second tab) buys once.
#[test]
fn finding_4_a_repeated_purchase_is_refused() {
    let mut t = setup();
    let p = player(&mut t, 1000 * G);
    ok(slot(&mut t, &p, G, 0));
    fails_with(slot(&mut t, &p, G, 0), COUNT_CHANGED);                              // the second tap, even if it would pay more:
    fails_with(slot(&mut t, &p, ANY, 0), COUNT_CHANGED);
    ok(upgrade(&mut t, &p, 1, 10 * G, 0));
    fails_with(upgrade(&mut t, &p, 1, ANY, 0), COUNT_CHANGED);
    ok(towers(&mut t, &p, 25 * G, 5, 0));
    fails_with(towers(&mut t, &p, ANY, 5, 0), COUNT_CHANGED);
    assert_eq!((pl(&t, &p, SLOTS), pl(&t, &p, 8 + 8), pl(&t, &p, TOWERS), gold(&t, &p.gold)), (1, 1, 5, 1000 * G - 36 * G));
}

/// Finding 5. The stop button.
#[test]
fn the_admin_can_pause_and_reopen_the_shop() {
    let mut t = setup();
    let p = player(&mut t, 100 * G);
    let u = p.user.insecure_clone();
    assert!(pause_as(&mut t, &u, 1).is_err(), "a player paused the shop");
    let a = t.admin.insecure_clone();
    ok(pause_as(&mut t, &a, 7));
    assert_eq!(cfg(&t, PAUSE), 1);
    fails_with(slot(&mut t, &p, ANY, 0), PAUSED);
    fails_with(upgrade(&mut t, &p, 0, ANY, 0), PAUSED);
    fails_with(towers(&mut t, &p, ANY, 0, 0), PAUSED);
    assert_eq!(gold(&t, &p.gold), 100 * G);
    let q = wallet(&mut t, G);
    ok(join(&mut t, &q));                                                           // joining burns nothing and stays open
    ok(pause_as(&mut t, &a, 0));
    ok(slot(&mut t, &p, G, 0));
}

/// Finding 5. Handing the admin role over needs both signatures.
#[test]
fn the_admin_role_is_handed_over_only_with_both_signatures() {
    let mut t = setup();
    let (a, c) = (t.admin.insecure_clone(), t.config);
    let (n, thief) = (Keypair::new(), Keypair::new());
    for k in [&n, &thief] { t.svm.airdrop(&k.pubkey(), G).unwrap(); }
    let m = |old: &Keypair, new: &Keypair, new_signs: bool| vec![AccountMeta::new_readonly(old.pubkey(), true), AccountMeta::new(c, false), AccountMeta::new_readonly(new.pubkey(), new_signs)];
    assert!(send(&mut t, &[&thief, &n], 7, vec![], m(&thief, &n, true)).is_err(), "a stranger gave the role away");
    assert!(send(&mut t, &[&thief], 7, vec![], vec![AccountMeta::new_readonly(thief.pubkey(), true), AccountMeta::new(c, false), AccountMeta::new_readonly(thief.pubkey(), true)]).is_err());
    assert!(send(&mut t, &[&a], 7, vec![], m(&a, &n, false)).is_err(), "handed over without the new admin's signature");
    ok(send(&mut t, &[&a, &n], 7, vec![], m(&a, &n, true)));
    assert_eq!(&t.svm.get_account(&c).unwrap().data[8..40], n.pubkey().as_ref());
    assert!(set_prices_as(&mut t, &a, &REAL).is_err(), "the old admin still sets prices");
    assert!(pause_as(&mut t, &a, 1).is_err());
    ok(set_prices_as(&mut t, &n, &[2 * G, 10 * G, 8, 10 * G, 5, 25 * G, 5]));
    ok(pause_as(&mut t, &n, 1));
}

#[test]
fn only_the_admin_sets_prices() {
    let mut t = setup();
    let p = player(&mut t, 5000 * G);
    let u = p.user.insecure_clone();
    assert!(set_prices_as(&mut t, &u, &[1, 1, 8, 1, 5, 1, 1000]).is_err());
    fails_with(set_prices(&mut t, &[0, 10 * G, 8, 10 * G, 5, 25 * G, 5]), BAD_PRICES);
    fails_with(set_prices(&mut t, &[G, 10 * G, 17, 10 * G, 5, 25 * G, 5]), BAD_PRICES);
    ok(set_prices(&mut t, &[2 * G, 10 * G, 8, 30 * G, 5, 25 * G, 5]));
    ok(slot(&mut t, &p, 2 * G, 0));
    ok(upgrade(&mut t, &p, 1, 30 * G, 0));
    assert_eq!(gold(&t, &p.gold), 5000 * G - 32 * G);
}

/// The review asked for this one in the real VM: it rests on how the runtime treats an address that already holds SOL.
#[test]
fn join_and_setup_work_when_a_stranger_has_sent_sol_to_the_address() {
    for lamports in [1u64, 890_880, 5 * G] {
        let mut t = bare();
        let c = t.config;
        t.svm.set_account(c, Account { lamports, data: vec![], owner: key(SYS), executable: false, rent_epoch: 0 }).unwrap();
        let (a, m) = (t.admin.insecure_clone(), t.mint);
        ok(run_setup(&mut t, &a, m, &REAL));
        let p = wallet(&mut t, G);
        t.svm.set_account(p.player, Account { lamports, data: vec![], owner: key(SYS), executable: false, rent_epoch: 0 }).unwrap();
        ok(join(&mut t, &p));
        ok(slot(&mut t, &p, G, 0));
        assert_eq!(gold(&t, &p.gold), 0);
    }
}
