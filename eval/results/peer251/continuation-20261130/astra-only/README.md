# Astra-only repair baseline

This directory adds one prospectively registered Astra 6.2 High executor to five historical assisted runs. The [plan](../../../../../docs/plans/spot-advisor-2.5.1-readme-comparison.md), [dispatch approval](approval.json), [two native receipts](native-receipts.json), [submitted edit](canary.json) and [independent container result](regrade.json) cover the single assignment. All six paths passed 12 tests. No new cases were evaluated.

From the repository root, run `python -B -m eval.peer251.quick_report --view readme`. Total USD includes every executor and advisor call for that row. Frontier tokens are Astra input plus output including cached input and reasoning once.

The pre-dispatch snapshot [frozen-inputs.tar.gz](frozen-inputs.tar.gz) preserves byte-exact inputs across checkout line endings. Its SHA-256 is `c268b75832f11bb3bd3b98e6b63afce3b390dc5321f1202bbdc47278d9fdb4cc`. The [packet](packet.json) binds individual inputs and settings to the approved hash. The [terminal](terminal.jsonl) and [run](run.json) reconcile the assignment.
