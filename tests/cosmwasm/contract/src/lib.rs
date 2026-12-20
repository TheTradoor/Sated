use cosmwasm_std::{entry_point, from_json, to_json_binary, Binary, Deps, DepsMut, Empty, Env, MessageInfo, Response, StdError, StdResult};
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

#[cfg(feature="rust-state-first")]
fn rust_deferred<E>(
    state: u8,
    issuing: bool,
    issuer: impl FnOnce() -> Result<bool, E>,
    holder: impl FnOnce() -> Result<bool, E>,
) -> Result<Option<u8>, E> {
    if state != u8::from(!issuing) { return Ok(None); }
    let eligible = if issuing { issuer()? } else { holder()? };
    Ok(if eligible { Some(state + 1) } else { None })
}

fn key(id: &str) -> StdResult<Vec<u8>> {
    if id.is_empty() || id.len() > 32 { return Err(StdError::generic_err("invalid id")); }
    let mut key = Vec::with_capacity(8 + id.len());
    key.extend_from_slice(b"voucher/");
    key.extend_from_slice(id.as_bytes());
    Ok(key)
}
fn read(deps: Deps, key: &[u8]) -> StdResult<Voucher> {
    let Some(mut bytes) = deps.storage.get(key) else { return Ok(Voucher::default()); };
    // Valid legacy JSON cannot end with a raw 0x00, 0x01 or 0x02 byte.
    let Some(&state @ 0..=2) = bytes.last() else { return from_json(bytes); };
    bytes.pop();
    let holder = String::from_utf8(bytes).map_err(|_| StdError::generic_err("invalid holder encoding"))?;
    Ok(Voucher { holder, state })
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
        Action::Issue{id,holder} => {
            if holder.is_empty() { return Err(StdError::generic_err("empty voucher holder")); }
            // addr_validate succeeds only for an already normalized address.
            deps.api.addr_validate(&holder)?;
            (id, Some(holder))
        }
        Action::Redeem{id} => (id,None),
    };
    let key = key(&id)?;
    let mut r = read(deps.as_ref(), &key)?;
    // Issue uses the stored issuer. Redeem uses the holder of this voucher.
    // The shared policy's inactive role is a don't-care, exhaustively tested.
    let actor = info.sender.as_bytes();
    #[cfg(any(feature="rust-state-first",feature="sated-deferred"))]
    let state = {
        let issuer = || -> StdResult<bool> {
            let issuer = deps.storage.get(b"issuer").ok_or_else(|| StdError::generic_err("missing issuer"))?;
            Ok(issuer.as_slice() == actor)
        };
        let held = || -> StdResult<bool> { Ok(r.holder.as_bytes() == actor) };
        let issuing = holder.is_some();
        #[cfg(feature="sated-deferred")]
        use policy::sated_rule as step;
        #[cfg(not(feature="sated-deferred"))]
        use rust_deferred as step;
        let Some(value) = step(r.state, issuing, issuer, held)? else {
            return Err(StdError::generic_err("invalid transition"));
        };
        value
    };
    #[cfg(not(any(feature="rust-state-first",feature="sated-deferred")))]
    let state = {
        let eligible = if holder.is_some() {
            deps.storage.get(b"issuer").ok_or_else(|| StdError::generic_err("missing issuer"))?.as_slice() == actor
        } else {
            r.holder.as_bytes() == actor
        };
        #[cfg(feature="sated")]
        let Ok(state) = policy::sated_rule(r.state, holder.is_some(), eligible, eligible) else {
            return Err(StdError::generic_err("invalid transition"));
        };
        #[cfg(all(not(feature="sated"), not(feature="rust-factored")))]
        let state = match (r.state, holder.is_some()) {
            (0,true) if eligible => 1,
            (1,false) if eligible => 2,
            _ => return Err(StdError::generic_err("invalid transition")),
        };
        #[cfg(all(not(feature="sated"), feature="rust-factored"))]
        let state = {
            if !eligible || r.state != u8::from(holder.is_none()) {
                return Err(StdError::generic_err("invalid transition"));
            }
            r.state + 1
        };
        state
    };
    if let Some(holder)=holder {r.holder=holder;}
    r.state=state;
    // Successful transitions can produce only the persisted states 1 and 2.
    let mut bytes = r.holder.into_bytes();
    bytes.push(r.state);
    deps.storage.set(&key, &bytes);
    Ok(Response::new())
}
#[entry_point]
pub fn query(deps: Deps, _: Env, msg: Query) -> StdResult<Binary> {
    to_json_binary(&read(deps,&key(&msg.id)?)?)
}
