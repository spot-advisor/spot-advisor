# Spot Advisor North Star

**Maximize the number of repairs that pass independent checks by the deadline for each dollar spent.** A small coding agent owns the patch and tests. Spend frontier tokens only when one focused, tool-free judgment can change what the agent does next. The developer should receive a working repair without stepping in.

## When advice earns its cost

Try the cheapest decisive local check first. If it settles the issue, keep working locally. If two credible fixes remain, send the smallest packet that preserves the conflicting evidence. Ask for one distinguishing check, apply the answer and grade the patch independently. Keep repository access, execution and verification with the caller.

Use two comparisons on identical assignments. **Astra alone** sets the cost of handing over the whole job. **Luna alone** tests whether buying advice helps the same executor. Keep the [Luna scorecard](https://github.com/spot-advisor/spot-advisor/blob/f63ce65d4ef4e45849740f7788e31121587815b8/docs/plans/spot-advisor-luna-scorecard.md) intact. Require its quality, timeliness and added-value checks before adopting a cost winner. Return to local execution for cases where it matches the outcome for less. Compare focused and generic questions at the same unresolved fork before broadening a trigger.

## How to choose

Per arm, divide the cost of **all attempts** by distinct repairs independently passed on time without rescue. Include intake, execution, advice, retries, recovery and grading. Keep failures in spending and in the assigned count. Savings against each eligible baseline equal `1 − candidate cost per pass / baseline cost per pass`. Missing material costs, no qualifying passes or a zero baseline cost leave savings unknown.

Rank qualifying routes by lowest whole-task dollars, then total tokens. Show time to first verified result and final grade, frontier use, hands-on minutes and interventions. Separate actual cost from frozen API-equivalent estimates. A smaller advice bill can hide expensive retries or a late patch. No-call cases stay in the comparison.

The [historical cohort](../eval/results/2026-11-20/formal-collection/manifest.json) lacks a Luna-only comparison. The [next check](GOAL.md) prepares the comparison needed to separate the value of advice from the choice of executor. Luna is the current test case. A local executor through Ollama requires its own pinned model digest, quantization, hardware, runtime and matched frontier comparison. Local parity and savings remain open.

For example, ask an agent to fix the expiry boundary in the [diagnostic fixture](../eval/diagnostic_cases.py). A check that distinguishes zero from missing expiry earns a direct fix. At a genuine fork, preview the question before sending anything.

```sh
python skills/advisor/scripts/ask_expert.py --preview --protocol v3 --compact-graph --decision-kind single_check --question "Expiry zero and a missing expiry take the same branch. Which check separates the two fixes?"
```

This compact preview makes zero live requests. Only the independent grade on the original assertions and held-out cases earns a pass. See the [roadmap](../ROADMAP.md) and [research protocol](research-protocol.md).

Use [Second Brain](GOAL.md#second-brain-review) to learn which decisions are worth paying for. At each review, compare consultation and no-call cases by failure mode, total cost and time through independent grading. A cheaper answer earns a policy change only if fresh matched repairs still clear the quality and deadline requirements.

## What earns another experiment

The project owner funds the research. For the separate local-model test, start with one reproducible fork and one easy case where the executor can skip advice. Cap this first comparison at those two cases and a spend limit recorded in the manifest. If delivery or grading fails, repair that path first. If focused advice shows a promising difference, test it on fresh matched tasks before changing defaults. If the executor alone performs as well for fewer dollars, keep the local path. For independent reuse, publish a replayable case with its grader and observe whether another agent can use the skill on a second task unaided. These are proposed investment criteria. The monthly budget, idle spend and sustainable support time are unmeasured.

## Decision contract

```northstar-json
{
  "version": 1,
  "status": "draft",
  "stage": "pre-pmf",
  "job": "A small executor completes and verifies an assigned task by its deadline without a human rescue.",
  "unit_cost": "Whole-task USD per qualifying completion is unknown for a matched local-versus-frontier cohort.",
  "funding": "Owner statement: I fund the research myself. Record the authorized batch cap before metered runs. Runway is unknown.",
  "value": {
    "id": "verified-completion",
    "rule": "Per frozen cohort and arm, divide distinct assignments independently passed by deadline without human rescue by all assigned tasks. Count once per manifest assignment. Late, rescued, missing and failed runs stay in the denominator.",
    "counter": "time-to-correct"
  },
  "economic": {
    "id": "cost-per-completion",
    "rule": "Sum attributable USD across all attempts in the arm, including prefix, executor, advisor, retries, verification, local electricity and allocated hardware, subscription and support costs. Divide by qualifying completions. Publish allocation assumptions and separate actual spend from API-equivalent estimates. Missing material inputs or zero completions yield unknown.",
    "counter": "unassisted-parity"
  },
  "supporting": [
    {
      "id": "unassisted-parity",
      "rule": "Report the paired difference and uncertainty in verified-completion versus frontier-only on identical tasks, with raw counts. Require the prespecified quality margin before crediting savings. Report rescues and missing grades for each arm."
    },
    {
      "id": "time-to-correct",
      "rule": "From assignment through independent grade, report the elapsed time by which half of all assigned tasks qualify. If fewer than half qualify before the deadline, report median unreached. Include waits and autonomous recovery."
    },
    {
      "id": "tokens-per-completion",
      "rule": "Divide measured input and output tokens across all attempts by qualifying completions, counting cached and reasoning tokens once. Split executor and advisor usage, identify model tokenizers, and report missing receipts. Incomplete totals or zero completions yield unknown. Track development tokens separately."
    }
  ],
  "non_goals": [
    {"decision": "Keep repository access and execution with the caller. Preserve one tool-free turn per consultation.", "signals": ["workspace-reading advisor", "advisor council", "always consult"]},
    {"decision": "Keep model-specific findings scoped to the measured executor and task family.", "signals": ["universal frontier parity", "free local inference"]}
  ],
  "tests": {
    "pivot": {"result": "pass", "reason": "For one expiry assignment, submitting the same independently passing patch via CLI, UI or manual relay counts once. A person choosing the fix is a rescue and earns zero."},
    "economic_link": {"result": "unknown", "reason": "On the next capped batch, reconcile receipts and local costs. Check whether the same self-funded dollars buy more timely verified completions at frontier-comparable quality. Independent local evidence and a repeat funding decision are pending."},
    "anti_gaming": {"result": "pass", "reason": "A retry cannot add a completion. Dropping a slow case keeps it in the assigned denominator. A cheap weak model losing hard cases fails the paired quality check. Hold adoption when either counter deteriorates beyond its preregistered guardrail."}
  },
  "roles": {
    "founder": "Fund a bounded comparison that could change the next investment.",
    "product": "Choose the lowest-dollar workflow that clears the quality and deadline checks, then compare tokens.",
    "engineering": "Keep a no-call path and link each dispatched question to its revision, receipt, cost and final grade.",
    "user": "Let the agent finish unaided and inspect the resulting patch and independent check."
  }
}
```
