//! The DDWC Gold shop in Solana's VM, against the real SPL Token program.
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
const CORE: &str = "CoREENxT6tW1HoK8ypY1SxRMZTcVPm7R94rH4PZNhX7d";
const SHOP: &str = concat!(env!("CARGO_MANIFEST_DIR"), "/../../ddwc-shop/shop.rt"); // adjust to where shop.rt lives
type R = Result<Vec<String>, (String, Vec<String>)>;

fn key(s: &str) -> Address { Address::from_str(s).unwrap() }
fn u64s(v: &[u64]) -> Vec<u8> { v.iter().flat_map(|x| x.to_le_bytes()).collect() }
fn rd(d: &[u8], at: usize) -> u64 { u64::from_le_bytes(d[at..at + 8].try_into().unwrap()) }

struct T { svm: LiteSVM, id: Address, admin: Keypair, mint: Address, collection: Address, config: Address }

fn mint_data(supply: u64) -> Vec<u8> { let mut d = vec![0u8; 82]; d[36..44].copy_from_slice(&supply.to_le_bytes()); d[44] = 9; d[45] = 1; d }
fn token_data(mint: &Address, owner: &Address, amount: u64) -> Vec<u8> {
    let mut d = vec![0u8; 165]; d[0..32].copy_from_slice(mint.as_ref()); d[32..64].copy_from_slice(owner.as_ref());
    d[64..72].copy_from_slice(&amount.to_le_bytes()); d[108] = 1; d
}
fn hero_data(owner: &Address, collection: &Address) -> Vec<u8> {
    let mut d = vec![0u8; 217]; d[0] = 1; d[1..33].copy_from_slice(owner.as_ref()); d[33] = 2; d[34..66].copy_from_slice(collection.as_ref()); d
}
fn send(t: &mut T, signers: &[&Keypair], tag: u8, args: Vec<u8>, accounts: Vec<AccountMeta>) -> R {
    let ix = Instruction { program_id: t.id, accounts, data: [vec![tag], args].concat() };
    t.svm.expire_blockhash();
    let tx = Transaction::new(signers, Message::new(&[ix], Some(&signers[0].pubkey())), t.svm.latest_blockhash());
    t.svm.send_transaction(tx).map(|m| m.logs).map_err(|e| (format!("{:?}", e.err), e.meta.logs))
}
fn ok(r: R) -> Vec<String> { r.unwrap_or_else(|(e, l)| panic!("{e} {l:#?}")) }
fn fails_with(r: R, code: u32) { let (e, l) = r.expect_err("should fail"); assert!(e.contains(&format!("Custom({code})")), "{e} {l:#?}"); }

const SUPPLY: u64 = 600_000_000_000;
fn setup() -> T {
    let elf = rattlec::compile_file(SHOP).unwrap_or_else(|e| panic!("{SHOP}:{e}"));
    let mut svm = LiteSVM::new().with_mainnet_features();
    let id = Address::new_unique();
    svm.add_program(id, &elf).unwrap();
    let admin = Keypair::new();
    svm.airdrop(&admin.pubkey(), 10_000_000_000).unwrap();
    let (mint, collection) = (Address::new_unique(), Address::new_unique());
    svm.set_account(mint, Account { lamports: 1_000_000_000, data: mint_data(SUPPLY), owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let (config, _) = Address::find_program_address(&[b"config"], &id);
    let mut t = T { svm, id, admin, mint, collection, config };
    let a = t.admin.insecure_clone();
    let metas = vec![AccountMeta::new(a.pubkey(), true), AccountMeta::new(config, false), AccountMeta::new_readonly(mint, false), AccountMeta::new_readonly(collection, false), AccountMeta::new_readonly(Address::default(), false)];
    ok(send(&mut t, &[&a], 0, u64s(&[1000, 100, 50, 3]), metas));
    t
}
struct P { user: Keypair, gold: Address, player: Address }
fn player(t: &mut T, gold_amount: u64) -> P {
    let user = Keypair::new();
    t.svm.airdrop(&user.pubkey(), 10_000_000_000).unwrap();
    let gold = Address::new_unique();
    t.svm.set_account(gold, Account { lamports: 1_000_000_000, data: token_data(&t.mint, &user.pubkey(), gold_amount), owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let (player, _) = Address::find_program_address(&[b"player", user.pubkey().as_ref()], &t.id);
    ok(send(t, &[&user], 2, vec![], vec![AccountMeta::new(user.pubkey(), true), AccountMeta::new(player, false), AccountMeta::new_readonly(Address::default(), false)]));
    P { user, gold, player }
}
fn hero(t: &mut T, owner: &Address, collection: &Address, program: &str) -> Address {
    let h = Address::new_unique();
    t.svm.set_account(h, Account { lamports: 1_000_000, data: hero_data(owner, collection), owner: key(program), executable: false, rent_epoch: 0 }).unwrap();
    h
}
fn unlock(t: &mut T, p: &P, gold: Address, hero: Address) -> R {
    let (rec, _) = Address::find_program_address(&[b"hero", p.user.pubkey().as_ref(), hero.as_ref()], &t.id);
    let m = vec![AccountMeta::new(p.user.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(t.mint, false), AccountMeta::new(gold, false),
        AccountMeta::new_readonly(hero, false), AccountMeta::new(rec, false), AccountMeta::new_readonly(key(TOKEN), false), AccountMeta::new_readonly(Address::default(), false)];
    let u = p.user.insecure_clone(); send(t, &[&u], 3, vec![], m)
}
fn upgrade(t: &mut T, p: &P, gold: Address, track: u8) -> R {
    let m = vec![AccountMeta::new_readonly(p.user.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(t.mint, false), AccountMeta::new(gold, false),
        AccountMeta::new(p.player, false), AccountMeta::new_readonly(key(TOKEN), false)];
    let u = p.user.insecure_clone(); send(t, &[&u], 4, vec![track], m)
}
fn gold(t: &T, k: &Address) -> u64 { rd(&t.svm.get_account(k).unwrap().data, 64) }
fn supply(t: &T) -> u64 { rd(&t.svm.get_account(&t.mint).unwrap().data, 36) }
fn cfg(t: &T, at: usize) -> u64 { rd(&t.svm.get_account(&t.config).unwrap().data, at) }
fn level(t: &T, p: &P, track: usize) -> u64 { rd(&t.svm.get_account(&p.player).unwrap().data, 40 + 8 * track) }

#[test]
fn unlocking_a_hero_burns_gold_once() {
    let mut t = setup();
    let p = player(&mut t, 5000);
    let (u, c) = (p.user.pubkey(), t.collection);
    let h = hero(&mut t, &u, &c, CORE);
    let logs = ok(unlock(&mut t, &p, p.gold, h));
    assert!(logs.iter().any(|l| l.contains("Program data:")), "{logs:#?}");
    assert_eq!((gold(&t, &p.gold), supply(&t)), (4000, SUPPLY - 1000));       // burned, not moved: supply fell
    assert_eq!((cfg(&t, 136), cfg(&t, 144)), (1000, 1));                      // total_burned, unlocks
    let (rec, _) = Address::find_program_address(&[b"hero", u.as_ref(), h.as_ref()], &t.id);
    let d = t.svm.get_account(&rec).unwrap().data;
    assert_eq!((&d[8..40], &d[40..72]), (u.as_ref(), h.as_ref()));
    assert!(unlock(&mut t, &p, p.gold, h).is_err(), "the same hero can't be unlocked twice by one wallet");
    assert_eq!(gold(&t, &p.gold), 4000);
}

#[test]
fn only_your_own_hero_of_this_collection() {
    let mut t = setup();
    let p = player(&mut t, 5000);
    let (u, c) = (p.user.pubkey(), t.collection);
    let other = hero(&mut t, &Address::new_unique(), &c, CORE);
    fails_with(unlock(&mut t, &p, p.gold, other), 6001);
    let foreign = hero(&mut t, &u, &Address::new_unique(), CORE);
    fails_with(unlock(&mut t, &p, p.gold, foreign), 6002);
    let fake = hero(&mut t, &u, &c, TOKEN);
    assert!(unlock(&mut t, &p, p.gold, fake).is_err(), "an account not owned by Metaplex Core is refused");
    let hh = hero(&mut t, &u, &c, CORE); let mut short = t.svm.get_account(&hh).unwrap(); short.data.truncate(40);
    let s = Address::new_unique(); t.svm.set_account(s, short).unwrap();
    fails_with(unlock(&mut t, &p, p.gold, s), 6000);
    assert_eq!((gold(&t, &p.gold), supply(&t), cfg(&t, 136)), (5000, SUPPLY, 0), "nothing burned by refused unlocks");
}

#[test]
fn upgrades_climb_in_price_and_stop_at_the_cap() {
    let mut t = setup();
    let p = player(&mut t, 10_000);
    for (i, price) in [100u64, 150, 200].iter().enumerate() {
        let before = gold(&t, &p.gold);
        ok(upgrade(&mut t, &p, p.gold, 2));
        assert_eq!((before - gold(&t, &p.gold), level(&t, &p, 2)), (*price, i as u64 + 1));
    }
    fails_with(upgrade(&mut t, &p, p.gold, 2), 6004);                         // max level 3
    fails_with(upgrade(&mut t, &p, p.gold, 4), 6003);                         // tracks are 0..3
    ok(upgrade(&mut t, &p, p.gold, 0));
    assert_eq!((level(&t, &p, 0), level(&t, &p, 1), level(&t, &p, 2), level(&t, &p, 3)), (1, 0, 3, 0));
    assert_eq!((supply(&t), cfg(&t, 136), cfg(&t, 152)), (SUPPLY - 550, 550, 4));
    assert_eq!(rd(&t.svm.get_account(&p.player).unwrap().data, 72), 550);     // the player's own total
}

#[test]
fn no_gold_no_upgrade_and_no_one_elses_gold() {
    let mut t = setup();
    let poor = player(&mut t, 60);
    assert!(upgrade(&mut t, &poor, poor.gold, 0).is_err());
    assert_eq!((level(&t, &poor, 0), gold(&t, &poor.gold), supply(&t)), (0, 60, SUPPLY));
    let rich = player(&mut t, 10_000);
    assert!(upgrade(&mut t, &poor, rich.gold, 0).is_err(), "can't spend another wallet's Gold");
    assert_eq!((gold(&t, &rich.gold), level(&t, &poor, 0)), (10_000, 0));
    // another player's record can't be passed as your own
    let m = vec![AccountMeta::new_readonly(poor.user.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(t.mint, false), AccountMeta::new(poor.gold, false),
        AccountMeta::new(rich.player, false), AccountMeta::new_readonly(key(TOKEN), false)];
    let u = poor.user.insecure_clone();
    assert!(send(&mut t, &[&u], 4, vec![0], m).is_err());
    // a different mint's tokens don't count as Gold
    let fake_mint = Address::new_unique();
    t.svm.set_account(fake_mint, Account { lamports: 1_000_000_000, data: mint_data(1_000_000), owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let fake_gold = Address::new_unique();
    t.svm.set_account(fake_gold, Account { lamports: 1_000_000_000, data: token_data(&fake_mint, &rich.user.pubkey(), 1_000_000), owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let m = vec![AccountMeta::new_readonly(rich.user.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(fake_mint, false), AccountMeta::new(fake_gold, false),
        AccountMeta::new(rich.player, false), AccountMeta::new_readonly(key(TOKEN), false)];
    let u = rich.user.insecure_clone();
    assert!(send(&mut t, &[&u], 4, vec![0], m).is_err(), "only the configured Gold mint is accepted");
    assert_eq!(level(&t, &rich, 0), 0);
}

#[test]
fn only_the_admin_sets_prices() {
    let mut t = setup();
    let p = player(&mut t, 10_000);
    let u = p.user.insecure_clone(); let config = t.config;
    assert!(send(&mut t, &[&u], 1, u64s(&[1, 1, 0, 100]), vec![AccountMeta::new_readonly(u.pubkey(), true), AccountMeta::new(config, false)]).is_err());
    assert_eq!(cfg(&t, 112), 100);
    let a = t.admin.insecure_clone();
    ok(send(&mut t, &[&a], 1, u64s(&[2000, 300, 0, 5]), vec![AccountMeta::new_readonly(a.pubkey(), true), AccountMeta::new(config, false)]));
    assert_eq!((cfg(&t, 104), cfg(&t, 112), cfg(&t, 120), cfg(&t, 128)), (2000, 300, 0, 5));
    fails_with(send(&mut t, &[&a], 1, u64s(&[0, 300, 0, 5]), vec![AccountMeta::new_readonly(a.pubkey(), true), AccountMeta::new(config, false)]), 6005);
    ok(upgrade(&mut t, &p, p.gold, 1)); ok(upgrade(&mut t, &p, p.gold, 1));
    assert_eq!(gold(&t, &p.gold), 10_000 - 600, "a step of 0 makes prices flat");
    // setup can't be run a second time
    let metas = vec![AccountMeta::new(a.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new_readonly(t.mint, false), AccountMeta::new_readonly(t.collection, false), AccountMeta::new_readonly(Address::default(), false)];
    assert!(send(&mut t, &[&a], 0, u64s(&[1, 1, 1, 1]), metas).is_err());
}
