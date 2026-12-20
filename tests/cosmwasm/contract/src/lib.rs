use cosmwasm_std::{entry_point, from_json, to_json_binary, to_json_vec, Binary, Deps, DepsMut, Empty, Env, MessageInfo, Response, StdError, StdResult};
use serde::{Deserialize, Serialize};

#[cfg(feature="sated")]
mod policy { include!(env!("SATED_VOUCHER_KERNEL")); }

#[derive(Deserialize)]
#[serde(rename_all="snake_case", deny_unknown_fields)]
pub enum Action { Issue { id: String, holder: String }, Redeem { id: String } }
#[derive(Deserialize)]
pub struct Query { id: String }
#[derive(Deserialize, Serialize, Default)]
pub struct Voucher { holder: String, state: u8 }

fn key(id: &str) -> StdResult<Vec<u8>> {
    if id.is_empty() || id.len() > 32 { return Err(StdError::generic_err("invalid id")); }
    Ok([b"voucher/",id.as_bytes()].concat())
}
fn read(deps: Deps, key: &[u8]) -> StdResult<Voucher> {
    deps.storage.get(key).map(from_json).transpose().map(Option::unwrap_or_default)
}
#[entry_point]
pub fn instantiate(deps: DepsMut, _: Env, info: MessageInfo, _: Empty) -> StdResult<Response> {
    if !info.funds.is_empty() { return Err(StdError::generic_err("unexpected funds")); }
    deps.storage.set(b"issuer",info.sender.as_bytes());
    Ok(Response::new())
}
#[entry_point]
pub fn execute(deps: DepsMut, _: Env, info: MessageInfo, action: Action) -> StdResult<Response> {
    if !info.funds.is_empty() { return Err(StdError::generic_err("unexpected funds")); }
    let (id, holder) = match action {
        Action::Issue{id,holder} => (id,Some(deps.api.addr_validate(&holder)?.into_string())),
        Action::Redeem{id} => (id,None),
    };
    let key = key(&id)?;
    let mut r = read(deps.as_ref(), &key)?;
    let issuer = deps.storage.get(b"issuer").ok_or_else(|| StdError::generic_err("missing issuer"))?;
    let authorized = issuer == info.sender.as_bytes();
    let owns = info.sender.as_str() == r.holder;
    #[cfg(feature="sated")]
    let Ok(state) = policy::sated_rule(r.state, holder.is_some(), authorized, owns) else {
        return Err(StdError::generic_err("invalid transition"));
    };
    #[cfg(not(feature="sated"))]
    let state = match (r.state,holder.is_some()) {
        (0,true) if authorized => 1,
        (1,false) if owns => 2,
        _ => return Err(StdError::generic_err("invalid transition")),
    };
    if let Some(holder)=holder {r.holder=holder;}
    r.state=state;
    deps.storage.set(&key,&to_json_vec(&r)?);
    Ok(Response::new())
}
#[entry_point]
pub fn query(deps: Deps, _: Env, msg: Query) -> StdResult<Binary> {
    to_json_binary(&read(deps,&key(&msg.id)?)?)
}
