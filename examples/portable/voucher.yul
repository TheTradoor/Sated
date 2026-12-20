object "Sated" {
    code {
        if callvalue() { revert(0, 0) }
        sstore(0, caller())
        datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
        return(0, datasize("Runtime"))
    }
    object "Runtime" {
        code {
            if callvalue() { revert(0, 0) }
            if lt(calldatasize(), 4) { revert(0, 0) }
            let out := memoryguard(128)
            mstore(96, $budget)
            switch shr(224, calldataload(0))
            case $issue {
                if iszero(eq(calldatasize(), 68)) { revert(0, 0) }
                let holder := calldataload(36)
                if or(iszero(holder), shr(160, holder)) { revert(0, 0) }
                let authorized := eq(caller(), sload(0))
                $issue_preflight
                let slot := voucherSlot(calldataload(4))
                let current := sload(slot)
                let next := $transition(shr(160, current), 1, authorized, 0)
                sstore(slot, or(shl(160, next), holder))
                stop()
            }
            case $redeem {
                if iszero(eq(calldatasize(), 36)) { revert(0, 0) }
                let slot := voucherSlot(calldataload(4))
                let current := sload(slot)
                let holder := and(current, sub(shl(160, 1), 1))
                let next := $transition(shr(160, current), 0, 0, eq(caller(), holder))
                sstore(slot, or(shl(160, next), holder))
                stop()
            }
            case $voucher {
                if iszero(eq(calldatasize(), 36)) { revert(0, 0) }
                let current := sload(voucherSlot(calldataload(4)))
                mstore(out, and(current, sub(shl(160, 1), 1)))
                mstore(add(out, 32), shr(160, current))
                return(out, 64)
            }
            case $issuer {
                if iszero(eq(calldatasize(), 4)) { revert(0, 0) }
                mstore(out, sload(0))
                return(out, 32)
            }
            default { revert(0, 0) }

            function voucherSlot(id) -> slot {
                // mapping(bytes32 => packed voucher) rooted at storage slot 1.
                mstore(0, id)
                mstore(32, 1)
                slot := keccak256(0, 64)
            }
            function fail(code, site) {
                mstore(0, shl(224, $fault))
                mstore(4, code)
                mstore(36, site)
                revert(0, 68)
            }
$kernel
        }
    }
}
