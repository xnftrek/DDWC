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
const SHOP: &str = "/home/claude/ddwc-shop/shop.rt";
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

const SUPPLY: u64 = 600_000_000_000;
const SYS: &str = "11111111111111111111111111111111";
// slot_first, slot_next, max_slots, upgrade_base, max_level, pack_price, pack_size
const PRICES: [u64; 7] = [1, 10, 8, 10, 5, 25, 5];
fn setup() -> T {
    let elf = rattlec::compile_file(SHOP).unwrap_or_else(|e| panic!("{SHOP}:{e}"));
    let mut svm = LiteSVM::new().with_mainnet_features();
    let id = Address::new_unique();
    svm.add_program(id, &elf).unwrap();
    let admin = Keypair::new();
    svm.airdrop(&admin.pubkey(), 10_000_000_000).unwrap();
    let mint = Address::new_unique();
    svm.set_account(mint, Account { lamports: 1_000_000_000, data: mint_data(SUPPLY), owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let (config, _) = Address::find_program_address(&[b"config2"], &id);
    let mut t = T { svm, id, admin, mint, config };
    let a = t.admin.insecure_clone();
    let metas = vec![AccountMeta::new(a.pubkey(), true), AccountMeta::new(config, false), AccountMeta::new_readonly(mint, false), AccountMeta::new_readonly(key(SYS), false)];
    ok(send(&mut t, &[&a], 0, u64s(&PRICES), metas));
    t
}
struct P { user: Keypair, gold: Address, player: Address }
fn wallet(t: &mut T, gold_amount: u64) -> P {
    let user = Keypair::new();
    t.svm.airdrop(&user.pubkey(), 10_000_000_000).unwrap();
    let gold = Address::new_unique();
    let d = token_data(&t.mint, &user.pubkey(), gold_amount);
    t.svm.set_account(gold, Account { lamports: 1_000_000_000, data: d, owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let (player, _) = Address::find_program_address(&[b"player2", user.pubkey().as_ref()], &t.id);
    P { user, gold, player }
}
fn join(t: &mut T, p: &P) -> R {
    let u = p.user.insecure_clone();
    send(t, &[&u], 2, vec![], vec![AccountMeta::new(u.pubkey(), true), AccountMeta::new(p.player, false), AccountMeta::new_readonly(key(SYS), false)])
}
fn player(t: &mut T, gold_amount: u64) -> P { let p = wallet(t, gold_amount); ok(join(t, &p)); p }
fn buy(t: &mut T, p: &P, gold: Address, tag: u8, args: Vec<u8>) -> R {
    let u = p.user.insecure_clone();
    let metas = vec![AccountMeta::new_readonly(u.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(t.mint, false), AccountMeta::new(gold, false),
        AccountMeta::new(p.player, false), AccountMeta::new_readonly(key(TOKEN), false)];
    send(t, &[&u], tag, args, metas)
}
fn gold(t: &T, k: &Address) -> u64 { rd(&t.svm.get_account(k).unwrap().data, 64) }
fn supply(t: &T) -> u64 { rd(&t.svm.get_account(&t.mint).unwrap().data, 36) }
fn cfg(t: &T, at: usize) -> u64 { rd(&t.svm.get_account(&t.config).unwrap().data, at) }
fn pl(t: &T, p: &P, at: usize) -> u64 { rd(&t.svm.get_account(&p.player).unwrap().data, at) }
// Player: 8 header, levels 8..40, slots 40, towers 48, burned 56. Config: total_burned 128, purchases 136.
const SLOTS: usize = 40; const TOWERS: usize = 48; const BURNED: usize = 56; const TOTAL: usize = 128; const COUNT: usize = 136;

#[test]
fn slots_cost_one_then_ten_doubling_and_stop_at_eight() {
    let mut t = setup();
    let p = player(&mut t, 5000);
    let want = [1u64, 10, 20, 40, 80, 160, 320, 640];
    let mut spent = 0;
    for (i, w) in want.iter().enumerate() {
        ok(buy(&mut t, &p, p.gold, 3, vec![]));
        spent += w;
        assert_eq!(gold(&t, &p.gold), 5000 - spent, "slot {}", i + 1);
        assert_eq!(pl(&t, &p, SLOTS), i as u64 + 1);
    }
    assert_eq!(spent, 1271);
    assert_eq!(supply(&t), SUPPLY - 1271);
    assert_eq!(cfg(&t, TOTAL), 1271);
    assert_eq!(cfg(&t, COUNT), 8);
    assert_eq!(pl(&t, &p, BURNED), 1271);
    fails_with(buy(&mut t, &p, p.gold, 3, vec![]), 6002);
    assert_eq!(gold(&t, &p.gold), 5000 - 1271);
}

#[test]
fn upgrades_double_per_level_and_stop_at_the_cap() {
    let mut t = setup();
    let p = player(&mut t, 5000);
    let want = [10u64, 20, 40, 80, 160];
    let mut spent = 0;
    for w in want { ok(buy(&mut t, &p, p.gold, 4, vec![2])); spent += w; assert_eq!(gold(&t, &p.gold), 5000 - spent); }
    assert_eq!(pl(&t, &p, 8 + 16), 5);
    assert_eq!(pl(&t, &p, 8), 0);
    fails_with(buy(&mut t, &p, p.gold, 4, vec![2]), 6001);
    fails_with(buy(&mut t, &p, p.gold, 4, vec![4]), 6000);
    ok(buy(&mut t, &p, p.gold, 4, vec![0]));
    assert_eq!(pl(&t, &p, 8), 1);
    assert_eq!(gold(&t, &p.gold), 5000 - 310 - 10);
    assert_eq!(supply(&t), SUPPLY - 320);
}

#[test]
fn a_tower_pack_adds_five_for_twenty_five() {
    let mut t = setup();
    let p = player(&mut t, 100);
    ok(buy(&mut t, &p, p.gold, 5, vec![]));
    ok(buy(&mut t, &p, p.gold, 5, vec![]));
    assert_eq!(pl(&t, &p, TOWERS), 10);
    assert_eq!(gold(&t, &p.gold), 50);
    assert_eq!(pl(&t, &p, BURNED), 50);
}

#[test]
fn one_gold_coin_is_enough_to_start() {
    let mut t = setup();
    let p = player(&mut t, 1);
    ok(buy(&mut t, &p, p.gold, 3, vec![]));
    assert_eq!(pl(&t, &p, SLOTS), 1);
    assert_eq!(gold(&t, &p.gold), 0);
    assert!(buy(&mut t, &p, p.gold, 3, vec![]).is_err());
    assert_eq!(pl(&t, &p, SLOTS), 1);
}

#[test]
fn no_gold_no_purchase_and_no_one_elses_gold_or_record() {
    let mut t = setup();
    let poor = player(&mut t, 5);
    let rich = player(&mut t, 5000);
    assert!(buy(&mut t, &poor, poor.gold, 4, vec![0]).is_err());
    assert_eq!(pl(&t, &poor, 8), 0);
    // someone else's Gold account
    assert!(buy(&mut t, &poor, rich.gold, 4, vec![0]).is_err());
    assert_eq!(gold(&t, &rich.gold), 5000);
    // someone else's record, paying with your own Gold
    let mixed = P { user: rich.user.insecure_clone(), gold: rich.gold, player: poor.player };
    assert!(buy(&mut t, &mixed, rich.gold, 4, vec![0]).is_err());
    assert_eq!(pl(&t, &poor, 8), 0);
    // a look-alike mint and Gold account
    let fake = Address::new_unique();
    t.svm.set_account(fake, Account { lamports: 1_000_000_000, data: mint_data(SUPPLY), owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let fake_gold = Address::new_unique();
    let d = token_data(&fake, &poor.user.pubkey(), 9999);
    t.svm.set_account(fake_gold, Account { lamports: 1_000_000_000, data: d, owner: key(TOKEN), executable: false, rent_epoch: 0 }).unwrap();
    let u = poor.user.insecure_clone();
    let metas = vec![AccountMeta::new_readonly(u.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(fake, false), AccountMeta::new(fake_gold, false),
        AccountMeta::new(poor.player, false), AccountMeta::new_readonly(key(TOKEN), false)];
    assert!(send(&mut t, &[&u], 4, vec![0], metas).is_err());
    // a look-alike token program
    let metas = vec![AccountMeta::new_readonly(u.pubkey(), true), AccountMeta::new(t.config, false), AccountMeta::new(t.mint, false), AccountMeta::new(poor.gold, false),
        AccountMeta::new(poor.player, false), AccountMeta::new_readonly(Address::new_unique(), false)];
    assert!(send(&mut t, &[&u], 3, vec![], metas).is_err());
    assert_eq!(pl(&t, &poor, SLOTS), 0);
    // no record yet
    let fresh = wallet(&mut t, 100);
    assert!(buy(&mut t, &fresh, fresh.gold, 3, vec![]).is_err());
    assert_eq!(gold(&t, &fresh.gold), 100);
    // joining twice
    assert!(join(&mut t, &poor).is_err());
    assert_eq!(supply(&t), SUPPLY);
}

#[test]
fn only_the_admin_sets_prices() {
    let mut t = setup();
    let p = player(&mut t, 5000);
    let u = p.user.insecure_clone();
    let cfgk = t.config;
    assert!(send(&mut t, &[&u], 1, u64s(&[1, 1, 8, 1, 5, 1, 1000]), vec![AccountMeta::new_readonly(u.pubkey(), true), AccountMeta::new(cfgk, false)]).is_err());
    let a = t.admin.insecure_clone();
    fails_with(send(&mut t, &[&a], 1, u64s(&[0, 10, 8, 10, 5, 25, 5]), vec![AccountMeta::new_readonly(a.pubkey(), true), AccountMeta::new(cfgk, false)]), 6003);
    fails_with(send(&mut t, &[&a], 1, u64s(&[1, 10, 17, 10, 5, 25, 5]), vec![AccountMeta::new_readonly(a.pubkey(), true), AccountMeta::new(cfgk, false)]), 6003);
    ok(send(&mut t, &[&a], 1, u64s(&[2, 10, 8, 30, 5, 25, 5]), vec![AccountMeta::new_readonly(a.pubkey(), true), AccountMeta::new(cfgk, false)]));
    ok(buy(&mut t, &p, p.gold, 3, vec![]));
    ok(buy(&mut t, &p, p.gold, 4, vec![1]));
    assert_eq!(gold(&t, &p.gold), 5000 - 2 - 30);
    // setup cannot be run twice
    let metas = vec![AccountMeta::new(a.pubkey(), true), AccountMeta::new(cfgk, false), AccountMeta::new_readonly(t.mint, false), AccountMeta::new_readonly(key(SYS), false)];
    assert!(send(&mut t, &[&a], 0, u64s(&PRICES), metas).is_err());
}
