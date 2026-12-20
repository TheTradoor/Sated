    fun sated_rule(state: u8, issuing: bool, issuer: bool, holder: bool): u8 {
        if (issuing) {
            assert!(state == 0 && issuer, E_TRANSITION);
            1
        } else {
            assert!(state == 1 && holder, E_TRANSITION);
            2
        }
    }
