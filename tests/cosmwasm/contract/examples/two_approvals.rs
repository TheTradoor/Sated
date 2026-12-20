use cosmwasm_std::{
    entry_point, from_json, to_json_binary, to_json_vec, Addr, BankMsg, Binary, Coin, Deps,
    DepsMut, Empty, Env, MessageInfo, Response, StdError, StdResult, Storage,
};
use serde::{Deserialize, Serialize};

mod policy {
    include!(env!("SATED_RELEASE_KERNEL"));
}

#[derive(Deserialize)]
#[serde(deny_unknown_fields)]
pub struct Config {
    first: String,
    second: String,
    payee: String,
}
#[derive(Serialize, Deserialize)]
struct LegacyEscrow {
    first: Addr,
    second: Addr,
    payee: Addr,
    funds: Coin,
    state: u8,
}
const LEGACY: &[u8] = b"release";
const STATE: &[u8] = b"\0state";
const PAYOUT: &[u8] = b"\0payout";

fn role_key(sender: &Addr) -> Vec<u8> {
    [b"@".as_slice(), sender.as_bytes()].concat()
}

fn state(storage: &dyn Storage) -> StdResult<Option<u8>> {
    match storage.get(STATE).as_deref() {
        Some([value]) => Ok(Some(*value)),
        None => Ok(None),
        _ => Err(StdError::generic_err("invalid stored approval state")),
    }
}

fn approve(state: u8, first: bool, second: bool) -> StdResult<u8> {
    policy::sated_rule(state, first, second).map_err(|_| StdError::generic_err("approval rejected"))
}

#[derive(Serialize, Deserialize)]
struct Payout {
    payee: Addr,
    funds: Coin,
}

impl Payout {
    fn send(self) -> BankMsg {
        BankMsg::Send {
            to_address: self.payee.into_string(),
            amount: vec![self.funds],
        }
    }
}

fn legacy(deps: Deps) -> StdResult<LegacyEscrow> {
    from_json(
        deps.storage
            .get(LEGACY)
            .ok_or_else(|| StdError::not_found("release"))?,
    )
}

#[entry_point]
pub fn instantiate(deps: DepsMut, env: Env, info: MessageInfo, msg: Config) -> StdResult<Response> {
    let [funds] = &info.funds[..] else {
        return Err(StdError::generic_err("one funded denomination required"));
    };
    let first = deps.api.addr_validate(&msg.first)?;
    let second = deps.api.addr_validate(&msg.second)?;
    let payee = deps.api.addr_validate(&msg.payee)?;
    if funds.amount.is_zero()
        || first == second
        || first == payee
        || second == payee
        || first == env.contract.address
        || second == env.contract.address
        || payee == env.contract.address
    {
        return Err(StdError::generic_err("invalid release configuration"));
    }
    let payout = to_json_vec(&Payout {
        payee,
        funds: funds.clone(),
    })?;
    deps.storage.set(&role_key(&first), &[1]);
    deps.storage.set(&role_key(&second), &[2]);
    deps.storage.set(PAYOUT, &payout);
    deps.storage.set(STATE, &[0]);
    Ok(Response::new())
}

#[entry_point]
pub fn execute(deps: DepsMut, _: Env, info: MessageInfo, _: Empty) -> StdResult<Response> {
    if !info.funds.is_empty() {
        return Err(StdError::generic_err("unexpected funds"));
    }
    if let Some(current) = state(deps.storage)? {
        let role = deps.storage.get(&role_key(&info.sender));
        let (first, second) = match role.as_deref() {
            Some([1]) => (true, false),
            Some([2]) => (false, true),
            None => (false, false),
            _ => return Err(StdError::generic_err("invalid stored approver")),
        };
        let next = approve(current, first, second)?;
        let mut response = Response::new();
        if next == 3 {
            let payout = deps
                .storage
                .get(PAYOUT)
                .ok_or_else(|| StdError::not_found("payout"))?;
            response = response.add_message(from_json::<Payout>(payout)?.send());
        }
        deps.storage.set(STATE, &[next]);
        return Ok(response);
    }

    // Existing JSON escrows retain their original layout and balances.
    let mut escrow = legacy(deps.as_ref())?;
    escrow.state = approve(
        escrow.state,
        info.sender == escrow.first,
        info.sender == escrow.second,
    )?;
    deps.storage.set(LEGACY, &to_json_vec(&escrow)?);
    let mut response = Response::new();
    if escrow.state == 3 {
        response = response.add_message(
            Payout {
                payee: escrow.payee,
                funds: escrow.funds,
            }
            .send(),
        );
    }
    Ok(response)
}

#[entry_point]
pub fn query(deps: Deps, _: Env, _: Empty) -> StdResult<Binary> {
    let current = match state(deps.storage)? {
        Some(value) => value,
        None => legacy(deps)?.state,
    };
    to_json_binary(&current)
}

#[cfg(test)]
#[path = "support/legacy_release_tests.rs"]
mod legacy_release_tests;
