// Run alongside the unmodified, locked Rootbit benchmark in the same LiteSVM version.
use std::io::Write;
use litesvm::LiteSVM;
use solana_account::Account;
use solana_address::Address;
use solana_instruction::{AccountMeta, Instruction};
use solana_instruction_error::InstructionError;
use solana_keypair::Keypair;
use solana_signer::Signer;
use solana_transaction::Transaction;
use solana_transaction_error::TransactionError;

fn main() {
    let args: Vec<_> = std::env::args().skip(1).collect();
    let pid = Address::from([42; 32]);
    let key = Address::new_unique();
    let payer = Keypair::new();
    let mut vm = LiteSVM::new().with_sigverify(false).with_transaction_history(0);
    vm.airdrop(&payer.pubkey(), 10_000_000_000).unwrap();
    vm.add_program(pid, &std::fs::read(&args[0]).unwrap()).unwrap();
    let mut count = 0;
    let mut run = |label: &str, owner: Address, length: usize, accounts: Vec<AccountMeta>,
                   data: Vec<u8>, expected: Option<Vec<u8>>| {
        vm.set_account(key, Account {
            owner, data: vec![0xff; length], lamports: 10_000_000, rent_epoch: u64::MAX,
            ..Default::default()
        }).unwrap();
        let ix = Instruction { program_id: pid, accounts, data };
        let mut tx = Transaction::new_with_payer(&[ix], Some(&payer.pubkey()));
        tx.message.recent_blockhash = vm.latest_blockhash();
        let result = vm.send_transaction(tx);
        let actual = vm.get_account(&key).unwrap().data;
        count += 1;
        if let Some(output) = expected {
            result.unwrap_or_else(|e| panic!("{label}: {e:?}"));
            assert_eq!(actual, output, "{label}");
            Some(actual)
        } else {
            let err = result.expect_err(label);
            assert_eq!(err.err, TransactionError::InstructionError(0, InstructionError::Custom(1)), "{label}");
            assert_eq!(actual, vec![0xff; length], "{label}: failed transaction changed output");
            None
        }
    };
    let rw = || vec![AccountMeta::new(key, false)];
    if args[1] == "--proportions" {
        let max = u64::MAX;
        for d in [0u64, 1, 2, (1 << 40) - 1, 1 << 40, (1 << 63) - 1, 1 << 63, max] {
            for a in [0, 1, d / 2, d.saturating_sub(1), d, d.saturating_add(1), max] {
                for b in [0, 1, d, max] {
                    for c in [0, 1, d.saturating_sub(1), d, d.saturating_add(1), max] {
                        let ratio = |x| (u128::from(a) * u128::from(x))
                            .checked_div(u128::from(d)).and_then(|v| u64::try_from(v).ok());
                        let input = [a, b, c, d].iter().flat_map(|v| v.to_le_bytes()).collect();
                        let expected = ratio(b).zip(ratio(c))
                            .map(|(x,y)| [x.to_le_bytes(), y.to_le_bytes()].concat());
                        run(&format!("proportions({a},{b},{c},{d})"), pid, 16, rw(), input, expected);
                    }
                }
            }
        }
        println!("{count} checked two-output proportion transactions");
        return;
    }
    if args[1] == "--wrap-add" {
        let max = u64::MAX;
        for a in [0, 1, 2, 1 << 63, max - 1, max] {
            for b in [0, 1, 2, max - a, (max - a).saturating_add(1), max] {
                let input = [a.to_le_bytes(), b.to_le_bytes()].concat();
                run(&format!("wrap_add({a},{b})"), pid, 8, rw(), input,
                    Some(a.wrapping_add(b).to_le_bytes().to_vec()));
            }
        }
        println!("{count} checked modular word sums");
        return;
    }
    if args[1] == "--reserve" {
        let amounts = [0, 1, 5, 12, u64::MAX - 1, u64::MAX];
        for available in amounts {
            for requested in amounts {
                let input = [available.to_le_bytes(), requested.to_le_bytes()].concat();
                let expected = available.checked_sub(requested).map(|n| n.to_le_bytes().to_vec());
                run(&format!("reserve({available}, {requested})"), pid, 8, rw(), input, expected);
            }
        }
        println!("{count} checked inventory reservations");
        return;
    }
    if args[1] == "--muldiv" || args[1] == "--muldiv-up" {
        let round_up = args[1] == "--muldiv-up";
        let m = u64::MAX;
        for (a, b, d) in [
            (0u64, m, 0u64), (m, m, 0), (0, m, m), (m, m, 1),
            (m, m, m), (m - 1, m - 1, m - 2), (1 << 63, 2, 1),
            (m / 2, 2, 3), (m / 2, 2, 4), (1 << 32, 1 << 32, 2),
        ] {
            let n = u128::from(a) * u128::from(b);
            let divisor = u128::from(d);
            let expected = n.checked_div(divisor).and_then(|q| {
                let rounded = q + u128::from(round_up && n % divisor != 0);
                u64::try_from(rounded).ok().map(|v| u128::from(v).to_le_bytes().to_vec())
            });
            let input = [a.to_le_bytes(), b.to_le_bytes(), d.to_le_bytes()].concat();
            run(&format!("{}({a},{b},{d})", args[1]), pid, 16, rw(), input, expected);
        }
        println!("{count} checked {} boundary transactions", args[1]);
        return;
    }
    if args[1] == "--fixed" || args[1] == "--fixed-compact" {
        let d: u64 = args[2].parse().unwrap();
        let mut observations = args.get(3).map(|path| {
            std::fs::OpenOptions::new().create(true).append(true).open(path).unwrap()
        });
        let max = u64::MAX;
        let mut cases = vec![
            (0, max, max), (1, max, 0), (max, 1, 1), (max, max, max),
            (d, max, 0), (d, max, d.saturating_sub(1)), (d, max, d),
            (d.saturating_sub(1), max, max), (d.saturating_add(1), max, 0),
        ];
        // Exact multiples and adjacent remainders at each 32-bit limb boundary.
        for q in [1, (1 << 32) - 1, 1 << 32, (1 << 32) + 1, max - 1] {
            for bias in [0, 1, d.saturating_sub(1), d] {
                cases.push((d, q, bias));
            }
        }
        let mut state = 0x43c2_54a1_291f_97bdu64;
        let mut word = || {
            state ^= state << 13;
            state ^= state >> 7;
            state ^= state << 17;
            state
        };
        for _ in 0..128 {
            let (a, b, bias) = (word(), word(), word());
            cases.push((a, b, bias));
            cases.push((a, b % d.max(1), bias));
        }
        for (a, b, bias) in cases {
            // A word product plus a word bias always fits in u128.
            let n = u128::from(a) * u128::from(b) + u128::from(bias);
            let expected = n.checked_div(u128::from(d)).and_then(|q| u64::try_from(q).ok());
            let input = [a, b, bias, 0].map(u64::to_le_bytes).concat();
            let output = run(&format!("({a}*{b}+{bias})/{d}"), pid, 8, rw(), input,
                expected.map(|q| q.to_le_bytes().to_vec()));
            if let Some(file) = observations.as_mut() {
                let value = output.map(|bytes| u64::from_le_bytes(bytes.try_into().unwrap()).to_string())
                    .unwrap_or_else(|| "reject".to_owned());
                writeln!(file, "{d},{a},{b},{bias},{value}").unwrap();
            }
        }
        if args[1] == "--fixed-compact" && d == 1_000_000_000_000_000_000 {
            let radix = 1_000_000_000;
            let first_overflow = (1u64 << 32) * radix;
            let mut squares = vec![0, 1, max];
            for boundary in [radix, radix * 2, d - radix, d, first_overflow] {
                squares.extend([boundary - 1, boundary, boundary + 1]);
            }
            for _ in 0..256 {
                squares.extend([word() % d, word()]);
            }
            for a in [0, 1, 1 << 32, max / 2, 1 << 63, max - 1, max] {
                let room = max - a;
                for b in [0, 1, room.saturating_sub(1), room, room.saturating_add(1), max] {
                    let expected = a.checked_add(b).map(|v| v.to_le_bytes().to_vec());
                    let input = [a, b, 0, 3].map(u64::to_le_bytes).concat();
                    run(&format!("add({a},{b})"), pid, 8, rw(), input, expected);
                }
            }
            let bound = 1u64 << 60;
            for a in [d, bound - 1, bound, bound + 1, max] {
                for b in [0, d, bound - 1, bound, bound + 1, max] {
                    let q = u128::from(a) * u128::from(b) / u128::from(d);
                    let expected = u64::try_from(q).ok().map(|v| v.to_le_bytes().to_vec());
                    let input = [a, b, 0, 0].map(u64::to_le_bytes).concat();
                    run(&format!("decimal({a},{b})/{d}"), pid, 8, rw(), input, expected);
                }
            }
            for a in squares {
                let q = u128::from(a) * u128::from(a) / u128::from(d);
                let expected = u64::try_from(q).ok().map(|v| v.to_le_bytes().to_vec());
                let input = [a, 0, 0, 2].map(u64::to_le_bytes).concat();
                run(&format!("square({a})/{d}"), pid, 8, rw(), input, expected);
            }
        }
        if d == 0 {
            for a in [0, 1, 2, (1 << 32) - 1, 1 << 32, max - 1, max] {
                let limit = max / a.max(1);
                for b in [0, 1, limit, limit.saturating_add(1), max] {
                    let input = [a, b, 0, 1].map(u64::to_le_bytes).concat();
                    let expected = a.checked_mul(b).map(|q| q.to_le_bytes().to_vec());
                    run(&format!("{a}*{b}"), pid, 8, rw(), input, expected);
                }
            }
        }
        println!("{count} checked fixed-scale transactions (scale {d})");
        return;
    }
    if args[1] == "--division" {
        let mut check_div = |a: u128, d: u128| {
            let expected = a.checked_div(d).map(|q| q.to_le_bytes().to_vec());
            let input = [a.to_le_bytes(), d.to_le_bytes()].concat();
            run(&format!("{a}/{d}"), pid, 16, rw(), input, expected);
        };
        // Cover every possible leading bit of a two-digit denominator.
        // High words around d exercise both fitting and full-width quotients.
        let mut divisors = vec![0, 1, 2, (1 << 32) - 1, 1 << 32, u64::MAX as u128,
                                1 << 64, (1 << 64) + 1, u128::MAX];
        for bit in 32..64 {
            divisors.extend([(1u128 << bit) - 1, 1u128 << bit, (1u128 << bit) + 1]);
        }
        // With high = d-1 the first quotient digit estimate can be base + 1
        // while the correct digit is base - 1.
        divisors.push(0x80000000ffffffff);
        divisors.sort_unstable();
        divisors.dedup();
        for d in divisors {
            let word = d as u64;
            for hi in [0, 1, (1 << 32) - 1, 1 << 32, (1 << 32) + 1,
                       word.saturating_sub(1), word, word.saturating_add(1), u64::MAX] {
                for lo in [0, 1, u32::MAX as u64, 1u64 << 63, u64::MAX] {
                    let a = (u128::from(hi) << 64) | u128::from(lo);
                    check_div(a, d);
                }
            }
        }
        // Exercise the quotient clamp one word below, at and above the
        // divisor's high-digit prefix, while keeping the high word below d.
        for dh in [1u128, 65535, 65536, u32::MAX as u128] {
            let prefix = dh << 32;
            let d = prefix + 2;
            for high in [prefix - 1, prefix, prefix + 1] {
                for low in [0, u64::MAX as u128] {
                    check_div((high << 64) | low, d);
                }
            }
        }
        // Small upper digits and large lower digits force large corrections.
        // Check both sides of exact multiples and the carry between quotient digits.
        let base = 1u128 << 32;
        let max_word = u128::from(u64::MAX);
        for d in [base + 1, 2 * base - 1, 4 * base - 3, 0x80000000ffffffff, max_word] {
            for q in [base - 1, base, base + 1, max_word - 1, max_word] {
                let exact = q * d;
                for n in [exact - 1, exact, exact + 1] {
                    check_div(n, d);
                }
            }
        }
        println!("{count} checked u128 division transactions");
        return;
    }
    let vectors = std::fs::read_to_string(&args[1]).unwrap();
    for line in vectors.lines() {
        let n: Vec<u64> = line.split(',').map(|s| s.parse().unwrap()).collect();
        assert_eq!(n.len(), 16);
        let bytes = |slice: &[u64]| slice.iter().flat_map(|v| v.to_le_bytes()).collect::<Vec<_>>();
        run(line, pid, 48, rw(), bytes(&n[..10]), (n[10] == 1).then(|| bytes(&n[10..])));
    }
    let mut valid = vec![0_u8; 80];
    valid[0] = 10;
    run("no account", pid, 48, vec![], valid.clone(), None);
    run("extra account", pid, 48, vec![AccountMeta::new(key,false); 2], valid.clone(), None);
    if args.get(2).map(String::as_str) == Some("--account-flags") {
        // A signer sets a nonzero header byte outside the adapter's writable mask.
        let mut vault_output = vec![0_u8; 48];
        vault_output[0] = 1;
        run("writable signer", pid, 48, vec![AccountMeta::new(key, true)],
            valid.clone(), Some(vault_output));
        run("read-only signer", pid, 48, vec![AccountMeta::new_readonly(key, true)],
            valid.clone(), None);
    }
    run("read only", pid, 48, vec![AccountMeta::new_readonly(key,false)], valid.clone(), None);
    for i in [0, 8, 16, 24] {
        let mut owner = [42; 32];
        owner[i] ^= 1;
        run("foreign owner", Address::from(owner), 48, rw(), valid.clone(), None);
    }
    for n in [0, 47, 49, 56] {
        run("account length", pid, n, rw(), valid.clone(), None);
    }
    for n in [0, 79, 81, 88] {
        let mut data = valid.clone();
        data.resize(n, 0);
        run("instruction length", pid, 48, rw(), data, None);
    }
    println!("{} transactions checked for {}", count, args[0]);
}
