use cosmwasm_std::{
    entry_point, from_json, to_json_binary, to_json_vec, Addr, BankMsg, Binary, Coin, Deps,
    DepsMut, Empty, Env, MessageInfo, Response, StdError, StdResult,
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
struct Escrow {
    first: Addr,
    second: Addr,
    payee: Addr,
    funds: Coin,
    state: u8,
}
const KEY: &[u8] = b"release";

fn load(deps: Deps) -> StdResult<Escrow> {
    from_json(
        deps.storage
            .get(KEY)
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
    let escrow = Escrow {
        first,
        second,
        payee,
        funds: funds.clone(),
        state: 0,
    };
    deps.storage.set(KEY, &to_json_vec(&escrow)?);
    Ok(Response::new())
}

#[entry_point]
pub fn execute(deps: DepsMut, _: Env, info: MessageInfo, _: Empty) -> StdResult<Response> {
    if !info.funds.is_empty() {
        return Err(StdError::generic_err("unexpected funds"));
    }
    let mut escrow = load(deps.as_ref())?;
    escrow.state = policy::sated_rule(
        escrow.state,
        info.sender == escrow.first,
        info.sender == escrow.second,
    )
    .map_err(|_| StdError::generic_err("approval rejected"))?;
    deps.storage.set(KEY, &to_json_vec(&escrow)?);
    let mut response = Response::new();
    if escrow.state == 3 {
        response = response.add_message(BankMsg::Send {
            to_address: escrow.payee.into_string(),
            amount: vec![escrow.funds],
        });
    }
    Ok(response)
}

#[entry_point]
pub fn query(deps: Deps, _: Env, _: Empty) -> StdResult<Binary> {
    to_json_binary(&load(deps)?.state)
}
