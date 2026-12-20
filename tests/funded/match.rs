pub fn sated_rule(state: u8, first: bool, second: bool) -> Result<u8, u8> {
    match (state, first, second) {
        (0, true, false) => Ok(1),
        (0, false, true) => Ok(2),
        (1, false, true) | (2, true, false) => Ok(3),
        _ => Err(1),
    }
}
