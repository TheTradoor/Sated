pub fn sated_rule(state: u8, first: bool, second: bool) -> Result<u8, u8> {
    let role = 2 - u8::from(first);
    if first == second || (state != 0 && state != (3 ^ role)) { return Err(1); }
    Ok(state | role)
}
