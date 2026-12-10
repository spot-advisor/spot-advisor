# Native Luna worker token trial on a Codex installer change

Exploratory paired development pilot on one real maintenance task. Source revision `23108917e34676f815b420f38af3089f73c3a107`. This case is independent of historical README and MiniBot timing observations. The four candidate patches remain in isolated checkouts.

## Assignment supplied to each parent

On this checkout, add a machine-readable successful installation receipt to integrations/codex/install.py. With --json, stdout must contain exactly one JSON object, status="installed" and hooks_path naming the absolute hooks.json actually written. Preserve the existing default human output and avoid reporting success when installation fails. Describe the invocation in docs/codex-setup.md with --json and hooks_path. Scope: those two files. Verify the actual CLI with a disposable Codex home. Return the result briefly. Do not commit, push, change global config or open a release.

## Arms and decision

Run four fresh native `gpt-6-luna` parents, each in a separate pristine checkout with the same source and task. Order of launch: High solo, Max delegated, Max solo, High delegated. For solo, complete both deliverables in the calling thread. For delegated, use native child workers on the two disjoint deliverables, give them only their scopes, and verify the integrated result in the parent. Pin the arm effort on parent and children. Keep normal consulting available by the same rule in every arm, and include any such usage. The actual automatic High/Max routing smoke is separate from these deliberately forced arms.

Allow 12 minutes per arm from its parent task start. Preserve late receipts and failed arms, make no replacement or third retry. Run independently with the same tools and ceiling of two child workers. Record concurrency, service tier when attested, warm cache, slot limits and missing metering as limitations. One pass per cell; no statistical superiority claim. Compare architecture at fixed effort and effort at fixed architecture.

Primary endpoint: total observed model input plus output on independently passing work, one terminal cumulative receipt per contributing thread plus separately metered external Advisor calls. Input already includes cached input and output already includes reasoning. Do not count parent aggregate and children twice. Report cached input and input less cache separately, parent-only totals, incomplete calls, wall time, failures and P90 as unestimable for a single task. If every contributor cannot be reconciled, mark the savings unknown. Only report lower token use for a quality-matched pair, with counts and percentage; do not generalize to production. The speed target for a future default is at least 20% less verified total time without worse hard grades. Retain complete negative results.

## Independent grade

The frozen grader runs the actual installer for fresh JSON mode, repeat installation, human mode and a missing dependency. It checks file contents, absolute path, stable machine-readable output and documentation. The control procedure runs a known-good reference change in a disposable copy and a deliberately wrong receipt path. Both must grade as intended before dispatch. The study reviewer must accept the hash of the frozen packet. The four workers get only their clean production checkouts, not the reference solution or grader.

