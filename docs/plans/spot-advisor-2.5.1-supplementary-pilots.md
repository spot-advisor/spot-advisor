# 2.5.1 supplementary repair pilots

The budget decision still lacks three repair cells: tiered Spot, tiered Oracle and the Second Opinion workflow. Run one disjoint NodeBB pilot for each to estimate its cost, retaining every result and request. The earlier Luna-only NodeBB pilot is the baseline. This is a forecast input, not an efficacy comparison or a substitute for the sealed confirmation study.

**Caller and request:** Codex: “Run the missing tiered Spot repair pilot and verify its grade and model receipts.”
**Invocation:** `python -B -m eval.peer251.episode --pilot repair --arm spot-tiered --folder eval/runs/peer251/native-repair-spot-tiered-astra --swe-source eval/runs/peer251/swe-source`
**Expected result:** `episode.json` records the outcome, dispatches and grade hash; `grade.json` and native ledger receipts independently establish the test and model results. A failure is recorded, not silently replaced. No UI is required.

## Protocol

Use the same NodeBB pilot instance, pristine image, public tool access, 900-second ceiling and five consultation opportunities for all three runs. The tiered arms select Sol High for `tool_choice`; the Second Opinion counterpart uses Astra High. Each executor uses Luna Max. Their role is supplementary: the fixed peer comparisons remain Astra matched. Second Opinion must receive a blind public checkout; later qualification requires every reported finding to be mapped to an observed executor check and disposition, not merely a nonempty review summary.

Freeze the pilot source, grader, controls, roster, settings, rate card and model map in a pre-study integrity packet. The two serialized control pairs must accept the known-good patch on 173 tests and reject the unchanged patch. Obtain a Spot Advisor acceptance of the exact packet hash before dispatch and check the packet and remaining $15 pilot allowance before each run. Keep the previous paid costs and all unresolved holds. Use the pinned SWE source in the ignored `swe-source` directory; the participant only sees its sandboxed public checkout.

Record terminal outcomes and every native receipt, including errors. Stop before another assignment if a receipt is unknown or an infrastructure error leaves the outcome uncertain; do not silently retry or discard failed runs. Check the packet and reconcile the three assignments before recomputing the forecast. A budget estimate is not a guaranteed cap; formal collection still needs its own frozen registration, controls, budget checks and critical Advisor authorization.
