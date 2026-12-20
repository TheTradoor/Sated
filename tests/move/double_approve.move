script {
    use release_addr::two_approvals;

    fun main(caller: &signer, funder: address) {
        two_approvals::approve(caller, funder);
        two_approvals::approve(caller, funder);
    }
}
