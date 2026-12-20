pub fn sated_rule(state: u8, first: bool, second: bool) -> Result<u8, u8> {
    match state {
        0 if first != second => Ok(if first { 1 } else { 2 }),
        1 if second && !first => Ok(3),
        2 if first && !second => Ok(3),
        _ => Err(1),
    }
}
