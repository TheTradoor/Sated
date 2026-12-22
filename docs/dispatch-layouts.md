# Finance dispatcher layout experiment

Starting at Sated 843e0d4, we compiled the complete finance dispatcher three ways. The experiment groups adjacent tags with the same arm before choosing the lower or upper midpoint of each comparison tree. The upper-single control uses the upper midpoint with individual tag leaves. The production compiler keeps its existing layout.

The input corpus, initial account state, six-word oracle check, Rootbit ELF and locked LiteSVM 0.18.1 runner follow the [v2 comparison](sbpf-v2-rootbit35.md). For each seed we ran Rootbit again and compared its entire CU log byte-for-byte with that baseline. All candidate transactions used the unchanged runner. Each ELF passed 1,886 account, rejection, rollback and arithmetic edge transactions in the separate finance suite.

| Layout | ELF bytes | Mean CU | P95 CU | Wins | Ties | Losses |
|---|---:|---:|---:|---:|---:|---:|
| Rootbit v3.5 preview | 8,392 | 139.96325 | 359 | | | |
| Sated production | 9,776 | 132.00202 | 311 | 50,203 | 315 | 89,482 |
| Lower midpoint, grouped | 9,368 | 134.74456 | 314 | 46,927 | 803 | 92,270 |
| Upper midpoint, grouped or individual | 9,384 | 134.33047 | 314 | 50,518 | 215 | 89,267 |

The table covers seed 350035. On seed 3763404382 the lower layout won 46,885, tied 795 and lost 92,320. The upper layout won 50,511, tied 227 and lost 89,262. Both had P95 of 313 CU against production's 310. All three candidates lost all 10,000 vesting inputs on each seed. The [full results](dispatch-layout-results.csv) include every operation's means, nearest-rank P95s, strict paired outcomes and both ELF sizes.

The upper layout gained 315 strict receipt-claim wins on the primary seed. It also increased input-fee and output-fee swap means by 8 and 18 CU respectively. Both upper experiments produced byte-identical ELFs, so explicitly grouping the leaves had no independent effect with that midpoint. The swap body branches on the operation tag. An experiment that specializes this argument before generating each arm could separate the effect of constant propagation from dispatch order.

## Reproduce

Use the toolchain and paired evidence directories from the [production replay](sbpf-v2-rootbit35.md). Extract its archive as BASE, set SATED_PLATFORM_TOOLS to Anza v1.57 and RUNNER to the absolute path to the locked decisions binary. Run from a clean Sated checkout with a fresh output directory.

```sh
python tools/profile_dispatch_ranges.py "$SATED_PLATFORM_TOOLS" /tmp/dispatch-layouts
for layout in lower upper upper-single; do
  for seed in primary holdout; do
    ref="$BASE"
    if [ "$seed" = holdout ]; then ref="$BASE/holdout"; fi
    out="/tmp/dispatch-layouts/$layout/$seed"
    mkdir -p "$out/bin/sated" "$out/bin/rootbit"
    cp "$ref/full.csv" "$out/"
    cp "$ref/bin/rootbit/full.so" "$out/bin/rootbit/"
    cp "/tmp/dispatch-layouts/$layout/program.so" "$out/bin/sated/full.so"
    (cd "$out" && "$RUNNER" --full rootbit >rootbit.csv && "$RUNNER" --full sated >sated.csv)
    cmp "$out/rootbit.csv" "$ref/rootbit.csv"
    python tools/score_rootbit35.py "$out"
  done
done
```

The expected lower ELF SHA-256 is `5b9a8b4608144f09c3ebcfa7469d73a5b9cbea5812ab2981027a32332e07ab3f`. Both upper ELFs have SHA-256 `06bf0f86ad9dacf5bae458818a5ac682e6c7e2b831909c977d580f5a3501f7cc`.
