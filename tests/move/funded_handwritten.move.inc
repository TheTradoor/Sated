    fun sated_rule(state: u8, first: bool, second: bool): u8 {
        assert!(first != second, E_APPROVAL);
        let role = if (first) { 1u8 } else { 2u8 };
        assert!(state <= 2 && ((state & role) == 0), E_APPROVAL);
        state | role
    }
