#pragma version 0.4.3
issuing_account: address
records: HashMap[bytes32, uint256]

@deploy
def __init__():
    self.issuing_account = msg.sender

@external
@view
def issuer() -> address:
    assert len(msg.data) == 4
    return self.issuing_account

@external
@view
def voucher(id: bytes32) -> (address, uint8):
    assert len(msg.data) == 36
    r: uint256 = self.records[id]
    return convert(r & convert(max_value(uint160), uint256), address), convert(r >> 160, uint8)

@internal
@pure
def rejected():
    raw_revert(concat(method_id("SatedFault(uint8,uint32)"), abi_encode(convert(1, uint8), convert(1, uint32))))

@external
def issue(id: bytes32, holder: address):
    assert len(msg.data) == 68 and holder != empty(address)
    if msg.sender != self.issuing_account or self.records[id] >> 160 != 0:
        self.rejected()
    self.records[id] = (1 << 160) | convert(holder, uint256)

@external
def redeem(id: bytes32):
    assert len(msg.data) == 36
    r: uint256 = self.records[id]
    if r >> 160 != 1 or convert(r & convert(max_value(uint160), uint256), address) != msg.sender:
        self.rejected()
    self.records[id] = (2 << 160) | convert(msg.sender, uint256)
