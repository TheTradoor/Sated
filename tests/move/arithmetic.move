module safety::arithmetic {
    fun add(a: u8, b: u8): u8 { a + b }
    fun sub(a: u8, b: u8): u8 { a - b }
    fun narrow(a: u16): u8 { (a as u8) }

    #[test] fun add_ok() { assert!(add(254, 1) == 255, 1) }
    #[test] fun sub_ok() { assert!(sub(1, 1) == 0, 1) }
    #[test] fun narrow_ok() { assert!(narrow(255) == 255, 1) }
    #[test, expected_failure(arithmetic_error, location = Self)]
    fun add_overflow() { let _ = add(255, 1); }
    #[test, expected_failure(arithmetic_error, location = Self)]
    fun sub_underflow() { let _ = sub(0, 1); }
    #[test, expected_failure(arithmetic_error, location = Self)]
    fun narrow_overflow() { let _ = narrow(256); }
}
