object "Sated" {
    code {
        if callvalue() { revert(0, 0) }
        datacopy(0, dataoffset("Runtime"), datasize("Runtime"))
        return(0, datasize("Runtime"))
    }
    object "Runtime" { code {
        if or(callvalue(), iszero(eq(calldatasize(), 68))) { revert(0, 0) }
        if iszero(eq(shr(224, calldataload(0)), 0xd342ee0e)) { revert(0, 0) }
        let a := calldataload(4)
        let b := calldataload(36)
        if shr(64, or(a,b)) { revert(0, 0) }
        if lt(a,b) {
            mstore(0, shl(224, 0x2283b3b2))
            mstore(4, 1)
            mstore(36, 1)
            revert(0, 68)
        }
        mstore(0, sub(a,b))
        return(0,32)
    }}
}
