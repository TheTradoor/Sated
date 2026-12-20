object "Sated" {
    code {
        // Constructor arguments follow the creation program as three ABI address words.
        if iszero(eq(codesize(), add(datasize("Sated"), 96))) { revert(0, 0) }
        codecopy(0, datasize("Sated"), 96)
        let first := mload(0)
        let second := mload(32)
        let payee := mload(64)
        if or(shr(160, or(first, or(second, payee))), iszero(callvalue())) { revert(0, 0) }
        if or(iszero(first), or(iszero(second), iszero(payee))) { revert(0, 0) }
        if or(eq(first, second), or(eq(first, payee), eq(second, payee))) { revert(0, 0) }
        if or(eq(payee, address()), or(eq(first, address()), eq(second, address()))) { revert(0, 0) }
        sstore(0, first)
        sstore(1, second)
        sstore(2, payee)
        sstore(3, callvalue())
        datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
        return(0, datasize("Runtime"))
    }
    object "Runtime" { code {
        if or(callvalue(), iszero(eq(calldatasize(), 4))) { revert(0, 0) }
        switch shr(224, calldataload(0))
        case $state { mstore(0, sload(4)) return(0, 32) }
        case $approve {
            mstore(96, $budget)
            let next := $transition(sload(4), eq(caller(), sload(0)), eq(caller(), sload(1)))
            sstore(4, next)
            if eq(next, 3) {
                if iszero(call(gas(), sload(2), sload(3), 0, 0, 0, 0)) { revert(0, 0) }
            }
            stop()
        }
        default { revert(0, 0) }
        function fail(code, site) {
            mstore(0, shl(224, $fault))
            mstore(4, code)
            mstore(36, site)
            revert(0, 68)
        }
$kernel
    } }
}
