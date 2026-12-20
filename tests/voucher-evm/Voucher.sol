// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;

contract Voucher {
    address private issuingAccount;
    struct Record { address holder; uint8 state; }
    mapping(bytes32 => Record) private records;
    error SatedFault(uint8 code, uint32 site);

    constructor() { issuingAccount = msg.sender; }

    function issuer() external view returns (address) {
        require(msg.data.length == 4);
        return issuingAccount;
    }
    function voucher(bytes32 id) external view returns (address, uint8) {
        require(msg.data.length == 36);
        Record memory r = records[id];
        return (r.holder, r.state);
    }
    function issue(bytes32 id, address holder) external {
        require(msg.data.length == 68 && holder != address(0));
        if (msg.sender != issuingAccount || records[id].state != 0) revert SatedFault(1, 1);
        records[id] = Record(holder, 1);
    }
    function redeem(bytes32 id) external {
        require(msg.data.length == 36);
        Record storage r = records[id];
        if (r.state != 1 || r.holder != msg.sender) revert SatedFault(1, 1);
        r.state = 2;
    }
}
