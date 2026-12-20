// Account headers are 8-byte aligned by the Solana loader.
typedef struct {
    uint8_t duplicate, signer, writable, executable;
    uint32_t original_length;
    uint8_t key[32], owner[32];
    uint64_t lamports, length;
    uint64_t state[];
} Account;
_Static_assert(sizeof(Account) == 88, "aligned account header");
static const uint8_t first[32] = {$first};
static const uint8_t second[32] = {$second};
static const uint8_t payee[32] = {$payee};
static const uint8_t escrow[32] = {$escrow};
static int same(const uint8_t *a, const uint8_t *b) {
    return __builtin_memcmp(a, b, 32) == 0;
}
static uint8_t *after_account(Account *a) {
    return (uint8_t *)a->state + ((a->length + 7) & ~UINT64_C(7)) + 10240 + 8;
}
uint64_t entrypoint(uint64_t *input) {
    if (*input != 3) return 1;
    Account *vault = (Account *)(input + 1);
    if (vault->duplicate != 255 || !vault->writable || vault->executable ||
        vault->length != 8 || !same(vault->key, escrow)) return 1;
    Account *actor = (Account *)after_account(vault);
    if (actor->duplicate != 255 || !actor->signer || actor->length > 10 * 1024 * 1024) return 1;
    Account *to = (Account *)after_account(actor);
    if (to->duplicate != 255 || !to->writable || to->executable ||
        to->length > 10 * 1024 * 1024 || !same(to->key, payee)) return 1;
    uint64_t *instruction = (uint64_t *)after_account(to);
    if (*instruction != 0 || !same(vault->owner, (const uint8_t *)(instruction + 1))) return 1;
    if (vault->state[0] > 2) return 1;
    SatedContext ctx = {.remaining = $budget};
    int next = sated_fn_approve(&ctx, vault->state[0], same(actor->key, first), same(actor->key, second));
    if (ctx.status) return 1;
    const uint64_t amount = UINT64_C($amount);
    if (vault->lamports < amount) return 1;
    if (next == 3) {
        if (to->lamports > UINT64_MAX - amount) return 1;
        vault->lamports -= amount;
        to->lamports += amount;
    }
    vault->state[0] = (uint64_t)next;
    return 0;
}
