//! Reference voucher with the same account and instruction layout as the Sated adapter.
#![cfg_attr(feature = "pin", no_std)]
const ISSUER: &[u8; 32] = include_bytes!(concat!(env!("OUT_DIR"), "/issuer.bin"));

fn transition(record: &mut [u8], actor: &[u8], ix: &[u8]) -> Option<()> {
    let (status, holder) = record.split_at_mut_checked(8)?;
    if holder.len() != 32 || ix.len() < 8 { return None; }
    let state = u64::from_le_bytes(status.try_into().ok()?);
    if (state == 0) != (holder == [0; 32]) { return None; }
    match (u64::from_le_bytes(ix[..8].try_into().ok()?), state, ix.len()) {
        (1, 0, 40) if actor == ISSUER && ix[8..] != [0; 32] => {
            holder.copy_from_slice(&ix[8..]);
            status.copy_from_slice(&1u64.to_le_bytes());
        }
        (2, 1, 8) if actor == holder => status.copy_from_slice(&2u64.to_le_bytes()),
        _ => return None,
    }
    Some(())
}

#[cfg(feature = "native")]
mod native {
    use solana_account_info::AccountInfo;
    use solana_program_error::{ProgramError::Custom, ProgramResult};
    use solana_pubkey::Pubkey;
    solana_program_entrypoint::entrypoint!(process);
    fn process(pid: &Pubkey, accounts: &[AccountInfo], ix: &[u8]) -> ProgramResult {
        let [record, actor] = accounts else {return Err(Custom(1))};
        if !record.is_writable || record.executable || record.owner != pid || !actor.is_signer ||
           actor.key == record.key { return Err(Custom(1)); }
        super::transition(&mut record.try_borrow_mut_data()?, actor.key.as_ref(), ix).ok_or(Custom(1))
    }
}

#[cfg(feature = "pin")]
mod pin {
    use pinocchio::{entrypoint::{InstructionContext, MaybeAccount}, error::ProgramError::Custom, ProgramResult};
    pinocchio::lazy_program_entrypoint!(process);
    pinocchio::no_allocator!();
    pinocchio::nostd_panic_handler!();
    fn process(mut ctx: InstructionContext) -> ProgramResult {
        if ctx.remaining() != 2 { return Err(Custom(1)); }
        let MaybeAccount::Account(mut record) = ctx.next_account()? else {return Err(Custom(1))};
        let MaybeAccount::Account(actor) = ctx.next_account()? else {return Err(Custom(1))};
        let ix = ctx.instruction_data()?;
        if !record.is_writable() || record.executable() || !record.owned_by(ctx.program_id()?) ||
           !actor.is_signer() {return Err(Custom(1));}
        let mut data = record.try_borrow_mut()?;
        super::transition(&mut data, actor.address().as_ref(), ix).ok_or(Custom(1))
    }
}
