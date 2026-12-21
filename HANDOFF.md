# Sated development handoff

## Checkpoint
Branch `docs/stock-api-evidence` starts at [main 972d3d5](https://github.com/TheTradoor/Sated/commit/972d3d5acdf55738d4bddd419015c94ca1cb9d92). No open PRs or issues at review time.

## Changes
Added the six audited HTTP throughput and latency summaries and retry outcomes to [the stock API comparison](docs/stock-api.md#measured-http-results). The direct PostgreSQL control remains separately documented.

## Verification
The [successful main run](https://github.com/TheTradoor/Sated/actions/runs/50852811851) produced [artifact 17460587198](https://github.com/TheTradoor/Sated/actions/runs/50852811851/artifacts/17460587198). Its downloaded ZIP matched GitHub's SHA-256 digest. Compared load.json, wire.json and scenarios.json with the repository fixtures using cmp. Checked all 24 case/variant entries in correctness.json against the expected final stock and journal counts. Running `python3 tools/audit_stock_results.py /tmp/sated-check/load` reconciled 41,472 receipts, 36 rounds and six medians. These checks reused CI evidence. The live service, compiler suite and proof were not rerun locally.

## Blockers
No separate public website with published stock figures was identified for comparison. Website parity remains unverified.

## Next
For [roadmap item 8](docs/roadmap.md), start editor diagnostics. The current tests contain no language-server or editor diagnostic suite. Add a failing integration test for a malformed Sated file, expose its parser diagnostic with the correct editor range, and verify that fixing the source clears the diagnostic. If the public benchmark page becomes available, compare its figures against its named run.
