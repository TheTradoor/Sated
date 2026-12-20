pub fn sated_rule(state: u8, first: bool, second: bool) -> Result<u8, u8> {
    let role = if first { 1 } else { 2 };
    if first == second || state > 2 || state & role != 0 {
        return Err(1);
    }
    Ok(state | role)
}
