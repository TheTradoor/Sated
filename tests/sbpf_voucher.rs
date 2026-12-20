// Replay the same cases as the Ethereum test with real signatures and persistent accounts.
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_instruction_error::InstructionError;
use solana_keypair::Keypair;
use solana_signer::Signer;
use solana_transaction::Transaction;
use solana_transaction_error::TransactionError;
use std::{collections::BTreeMap, env, fs, process::Command};

fn measured(vm: &mut LiteSVM, payer: &Keypair, extra: &[&Keypair], ixs: &[Instruction])
    -> (Result<(), TransactionError>, u64)
{
    // Even two identical redemption instructions must be separate, valid transactions.
    vm.expire_blockhash();
    let mut signers = vec![payer];
    signers.extend_from_slice(extra);
    let tx = Transaction::new_signed_with_payer(ixs, Some(&payer.pubkey()), &signers, vm.latest_blockhash());
    match vm.send_transaction(tx) {
        Ok(meta) => (Ok(()), meta.compute_units_consumed),
        Err(err) => (Err(err.err), err.meta.compute_units_consumed),
    }
}
fn send(vm: &mut LiteSVM, payer: &Keypair, extra: &[&Keypair], ixs: &[Instruction])
    -> Result<(), TransactionError> {
    measured(vm, payer, extra, ixs).0
}

fn create(vm: &mut LiteSVM, payer: &Keypair, program: Address) -> Address {
    let account = Keypair::new();
    // SystemProgram::CreateAccount: discriminator, lamports, space, owner.
    let mut data = 0u32.to_le_bytes().to_vec();
    data.extend(vm.minimum_balance_for_rent_exemption(40).to_le_bytes());
    data.extend(40u64.to_le_bytes());
    data.extend(program.as_ref());
    let ix = Instruction {
        program_id: Address::default(),
        accounts: vec![AccountMeta::new(payer.pubkey(), true), AccountMeta::new(account.pubkey(), true)],
        data,
    };
    send(vm, payer, &[&account], &[ix]).unwrap();
    account.pubkey()
}

fn operation(program: Address, voucher: Address, actor: Address, holder: Option<Address>) -> Instruction {
    let mut data = if holder.is_some() { 1u64 } else { 2u64 }.to_le_bytes().to_vec();
    if let Some(key) = holder { data.extend(key.as_ref()); }
    Instruction {
        program_id: program,
        accounts: vec![AccountMeta::new(voucher, false), AccountMeta::new_readonly(actor, true)],
        data,
    }
}

fn snapshot(vm: &LiteSVM, keys: &BTreeMap<&str, Address>) -> Vec<Account> {
    keys.values().map(|key| vm.get_account(key).unwrap()).collect()
}

fn rejected(result: Result<(), TransactionError>, instruction: u8) {
    assert_eq!(result, Err(TransactionError::InstructionError(instruction, InstructionError::Custom(1))));
}

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let mut vm = LiteSVM::new(); // Keep signature verification enabled.
    let program = Address::new_unique();
    let payer = Keypair::new();
    // Fixed public test identities keep key-comparison paths equal across ports.
    let actors = BTreeMap::from([("issuer", Keypair::new_from_array([1;32])), ("alice", Keypair::new_from_array([2;32])), ("bob", Keypair::new_from_array([3;32]))]);
    let issuer = &actors["issuer"];
    let mut builder = Command::new("python");
    builder.arg(&args[0]);
    if let Some(port) = args.get(3) { builder.args(["--implementation", port]); }
    let build = builder.args(["--target", "sbpf", "--issuer",
                                            &issuer.pubkey().to_string(), "-o", &args[1]]).status().unwrap();
    assert!(build.success());
    vm.add_program(program, &fs::read(&args[1]).unwrap()).unwrap();
    vm.airdrop(&payer.pubkey(), 1_000_000_000).unwrap();
    for actor in actors.values() { vm.airdrop(&actor.pubkey(), 2_000_000).unwrap(); }
    let cases = fs::read_to_string(&args[2]).unwrap();
    let mut keys = BTreeMap::new();
    for row in cases.lines().skip(1) {
        let name = row.split(',').nth(1).unwrap();
        keys.entry(name).or_insert_with(|| create(&mut vm, &payer, program));
    }
    let mut expected: BTreeMap<_, _> = keys.keys().map(|&key| (key, vec![0; 40])).collect();
    let mut failures = 0;
    for row in cases.lines().skip(1) {
        let fields: Vec<_> = row.split(',').collect();
        let [op, id, actor, recipient, outcome] = fields[..] else { panic!("{row}"); };
        let actor = &actors[actor];
        let holder = match op {
            "issue" if recipient == "zero" => Some(Address::default()),
            "issue" => Some(actors[recipient].pubkey()),
            "redeem" => None,
            _ => panic!("{row}"),
        };
        let before = snapshot(&vm, &keys);
        let ix = operation(program, keys[id], actor.pubkey(), holder);
        let (result, cu) = measured(&mut vm, &payer, &[actor], &[ix]);
        println!("case,{row},{cu}");
        match outcome {
            "reject" => {
                rejected(result, 0);
                assert_eq!(before, snapshot(&vm, &keys), "{row}");
                failures += 1;
            }
            "ok" => {
                result.unwrap();
                let record = expected.get_mut(id).unwrap();
                if let Some(key) = holder {
                    record[..8].copy_from_slice(&1u64.to_le_bytes());
                    record[8..].copy_from_slice(key.as_ref());
                } else {
                    record[..8].copy_from_slice(&2u64.to_le_bytes());
                }
            }
            _ => panic!("{row}"),
        }
        for (id, key) in &keys { assert_eq!(vm.get_account(key).unwrap().data, expected[id], "{row}"); }
    }

    let fresh = create(&mut vm, &payer, program);
    keys.insert("fresh", fresh);
    let alice = &actors["alice"];
    let issue = operation(program, fresh, issuer.pubkey(), Some(alice.pubkey()));
    let redeem = operation(program, fresh, alice.pubkey(), None);

    let before = snapshot(&vm, &keys);
    let mut unsigned = issue.clone();
    unsigned.accounts[1].is_signer = false;
    rejected(send(&mut vm, &payer, &[], &[unsigned]), 0);
    assert_eq!(before, snapshot(&vm, &keys));
    let mut readonly = issue.clone();
    readonly.accounts[0].is_writable = false;
    rejected(send(&mut vm, &payer, &[issuer], &[readonly]), 0);
    assert_eq!(before, snapshot(&vm, &keys));
    let mut bad_length = issue.clone();
    bad_length.data.pop();
    rejected(send(&mut vm, &payer, &[issuer], &[bad_length]), 0);
    assert_eq!(before, snapshot(&vm, &keys));
    let foreign = create(&mut vm, &payer, Address::new_unique());
    keys.insert("foreign", foreign);
    let before = snapshot(&vm, &keys);
    rejected(send(&mut vm, &payer, &[issuer], &[operation(program, foreign, issuer.pubkey(), Some(alice.pubkey()))]), 0);
    assert_eq!(before, snapshot(&vm, &keys));

    send(&mut vm, &payer, &[issuer], &[issue]).unwrap();
    let before = snapshot(&vm, &keys);
    let mut unsigned = redeem.clone();
    unsigned.accounts[1].is_signer = false;
    rejected(send(&mut vm, &payer, &[], &[unsigned]), 0);
    assert_eq!(before, snapshot(&vm, &keys));
    rejected(send(&mut vm, &payer, &[alice], &[redeem.clone(), redeem.clone()]), 1);
    assert_eq!(before, snapshot(&vm, &keys));
    send(&mut vm, &payer, &[alice], &[redeem]).unwrap();
    assert_eq!(&vm.get_account(&fresh).unwrap().data[..8], &2u64.to_le_bytes());
    println!("{} shared voucher scenarios; {failures} unchanged on rejection; signer and transaction rollback checks passed",
             cases.lines().skip(1).count());
}
