script {
    use voucher::registry;

    fun main(holder: &signer, id: vector<u8>) {
        registry::apply(holder, false, copy id, @0x0);
        registry::apply(holder, false, id, @0x0);
    }
}
