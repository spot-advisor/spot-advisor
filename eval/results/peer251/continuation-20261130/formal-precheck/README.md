# Formal study precheck

This is a pre-authorization check, not permission to start the formal study. The [actual main roster](main-roster.json) has 48 distinct families, 24 in each domain, and all 144 assigned primary cells. The sealed confirmation file was only hashed against its prior commitment; its identities, uniqueness and complete design were not checked. [Main precheck](main-precheck.json) · [Checker report](checker-result.json)

The R&D checker verified 43 frozen artifact hashes against the [main-only packet](main-precheck-packet.json). Because that packet has no full `design` field, the check does not establish the 64-family design. A later [public-set check](../holdout-inference/README.md) showed that, if the registered split is valid and disjoint, its 16 confirmation identities are inferable from the public bank and main assignment, even though the confirmation file was never opened. Spot Advisor returned `REWORK`: preserve the original registration and separately preregister a fresh non-inferable confirmation set before formal dispatch. [Planning review](../formal-plan-review.json) · [Integrity review](../formal-integrity-review.json) · [Plan](../../../../../docs/plans/spot-advisor-2.5.1-formal-authorization.md)

The [model configuration](model-config.json) links the five separate Luna Max/Astra High calibrations to their native provider receipts. These are pilot checks, not completed paired formal comparisons. Human time and handoffs are unmeasured.

From the repository root, verify the public main structure, model routes and saved hashes without opening the sealed confirmation file or calling a model:

```sh
python -B eval/results/peer251/continuation-20261130/formal-precheck/verify.py
```

The command reports `main_cells: 144`, `confirmation_design: unverified` and `formal_collection_authorized: false`. It does not reproduce the full 43-file checker run because the sealed confirmation file and local registration paths are intentionally absent from this public evidence package.
