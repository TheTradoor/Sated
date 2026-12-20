pub fn sated_rule(state: u8, first: bool, second: bool) -> Result<u8, u8> {
    let incoming = if first { 1 } else { 2 };
    if state & (0xfc | incoming) != 0 {
        return Err(1);
    }
    if first == second {
        return Err(1);
    }
    Ok(state | incoming)
}
