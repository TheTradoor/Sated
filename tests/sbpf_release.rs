// Fund an escrow, sign each authorization and check transaction-level rollback in LiteSVM.
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_instruction_error::InstructionError;
use solana_keypair::Keypair;
use solana_signer::Signer;
use solana_transaction::Transaction;
use solana_transaction_error::TransactionError;
use std::{env, fs, process::Command};

fn main() {
    let args: Vec<_> = env::args().skip(1).collect();
    let cases = fs::read_to_string(&args[2]).unwrap();
    let keys: Vec<_> = (1..=6).map(|i| Keypair::new_from_array([i; 32])).collect();
    let (first, second, other) = (&keys[0], &keys[1], &keys[2]);
    let payee = keys[3].pubkey();
    let escrow = keys[4].pubkey();
    let payer = &keys[5];
    let amount = 250_000u64;
    assert!(Command::new("python")
        .args([
            &args[0],
            "--target",
            "sbpf",
            "--first",
            &first.pubkey().to_string(),
            "--second",
            &second.pubkey().to_string(),
            "--payee",
            &payee.to_string(),
            "--escrow",
            &escrow.to_string(),
            "--amount",
            &amount.to_string(),
            "-o",
            &args[1]
        ])
        .status()
        .unwrap()
        .success());
    let program = Address::new_unique();
    let code = fs::read(&args[1]).unwrap();
    let mut checked = 0;
    for order in ["forward", "reverse"] {
        let mut vm = LiteSVM::new();
        vm.add_program(program, &code).unwrap();
        for key in [&first, &second, &other, &payer] {
            vm.airdrop(&key.pubkey(), 10_000_000).unwrap();
        }
        vm.airdrop(&payee, 2_000_000).unwrap();
        let rent = vm.minimum_balance_for_rent_exemption(8);
        vm.set_account(
            escrow,
            Account {
                lamports: rent + amount,
                data: vec![0; 8],
                owner: program,
                executable: false,
                rent_epoch: 0,
            },
        )
        .unwrap();
        let ix = |actor, recipient, signed| Instruction {
            program_id: program,
            data: vec![],
            accounts: vec![
                AccountMeta::new(escrow, false),
                AccountMeta::new_readonly(actor, signed),
                AccountMeta::new(recipient, false),
            ],
        };
        for (signed, recipient) in [(false, payee), (true, other.pubkey())] {
            vm.expire_blockhash();
            let signers = if signed {
                vec![payer, first]
            } else {
                vec![payer]
            };
            let tx = Transaction::new_signed_with_payer(
                &[ix(first.pubkey(), recipient, signed)],
                Some(&payer.pubkey()),
                &signers,
                vm.latest_blockhash(),
            );
            assert_eq!(
                vm.send_transaction(tx).unwrap_err().err,
                TransactionError::InstructionError(0, InstructionError::Custom(1))
            );
            assert_eq!(vm.get_account(&escrow).unwrap().data, vec![0; 8]);
            assert_eq!(vm.get_balance(&escrow), Some(rent + amount));
        }
        for row in cases.lines().skip(1) {
            let fields: Vec<_> = row.split(',').collect();
            let [sequence, role, calls, accepted, state, paid] = fields[..] else {
                panic!("{row}")
            };
            if sequence != order {
                continue;
            }
            let actor = match role {
                "first" => first,
                "second" => second,
                "other" => other,
                _ => panic!("{role}"),
            };
            let count: usize = calls.parse().unwrap();
            let instructions = vec![ix(actor.pubkey(), payee, true); count];
            vm.expire_blockhash();
            let tx = Transaction::new_signed_with_payer(
                &instructions,
                Some(&payer.pubkey()),
                &[payer, actor],
                vm.latest_blockhash(),
            );
            let result = vm.send_transaction(tx);
            if accepted == "1" {
                result.unwrap();
            } else {
                assert_eq!(
                    result.unwrap_err().err,
                    TransactionError::InstructionError(
                        (count - 1) as u8,
                        InstructionError::Custom(1)
                    ),
                    "{row}"
                );
            }
            let record = vm.get_account(&escrow).unwrap();
            assert_eq!(
                u64::from_le_bytes(record.data.try_into().unwrap()),
                state.parse::<u64>().unwrap(),
                "{row}"
            );
            let sent = paid.parse::<u64>().unwrap() * amount;
            assert_eq!(record.lamports, rent + amount - sent, "{row}");
            assert_eq!(vm.get_balance(&payee), Some(2_000_000 + sent), "{row}");
            checked += 1;
        }
    }
    assert_eq!(checked, cases.lines().skip(1).count());
    println!("{checked} shared scenarios passed, including rollback of native lamport transfers. ELF {} bytes",code.len());
}
