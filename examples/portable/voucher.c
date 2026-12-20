// Solana's aligned loader ABI. Account metadata is supplied by the runtime.
typedef struct {
    uint8_t duplicate, signer, writable, executable;
    uint32_t original_length;
    uint8_t key[32], owner[32];
    uint64_t lamports, length;
    uint8_t data[];
} Account;
_Static_assert(sizeof(Account) == 88, "aligned account header");

static const uint8_t issuer[32] = { $issuer };
static const uint8_t zero[32] = {0};

static int equal_key(const uint8_t *a, const uint8_t *b) {
    for (unsigned i = 0; i < 32; i += sizeof(uint64_t)) {
        uint64_t x, y;
        __builtin_memcpy(&x, a + i, sizeof(x));
        __builtin_memcpy(&y, b + i, sizeof(y));
        if (x != y) return 0;
    }
    return 1;
}

static uint8_t *after_account(Account *a) {
    // The loader rounds to 8 bytes after the 10 KiB growth area, then stores rent_epoch.
    return a->data + ((a->length + 7) & ~UINT64_C(7)) + 10240 + 8;
}

uint64_t entrypoint(uint64_t *input) {
    if (*input != 2) return 1;
    Account *voucher = (Account *)(input + 1);
    if (voucher->duplicate != 255 || !voucher->writable || voucher->executable ||
        voucher->length != 40) return 1;
    Account *actor = (Account *)after_account(voucher);
    // Duplicate entries have a shorter header. Reject them before any other field read.
    if (actor->duplicate != 255 || !actor->signer || actor->length > 10 * 1024 * 1024) return 1;
    uint64_t *instruction = (uint64_t *)after_account(actor);
    uint64_t length = *instruction++;
    if (length != 8 && length != 40) return 1;
    if (!equal_key(voucher->owner, (uint8_t *)instruction + length)) return 1;
    uint64_t tag = instruction[0];
    int issuing = tag == 1;
    if (!((issuing && length == 40) || (tag == 2 && length == 8))) return 1;

    uint64_t *state = (uint64_t *)voucher->data;
    uint8_t *holder = voucher->data + 8;
    if (*state > 2) return 1;
    SatedContext ctx = {.remaining = $budget};
    int next;
    if (issuing) {
        const uint8_t *recipient = (const uint8_t *)(instruction + 1);
        next = sated_fn_transition(&ctx, (int)*state, 1,
                                   equal_key(actor->key, issuer), equal_key(actor->key, holder));
        if (ctx.status || ((*state == 0) != equal_key(holder, zero)) ||
            equal_key(recipient, zero)) return 1;
        __builtin_memcpy(holder, recipient, 32);
    } else {
        next = sated_fn_transition(&ctx, (int)*state, 0,
                                   equal_key(actor->key, issuer), equal_key(actor->key, holder));
        if (ctx.status || ((*state == 0) != equal_key(holder, zero))) return 1;
    }
    *state = (uint64_t)next;
    return 0;
}
