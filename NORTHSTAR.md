# Spot Advisor North Star

**Help a small model, including one running locally through Ollama, finish the same task correctly as a frontier cloud model, with less money, fewer tokens and less time.** The executor owns the work. When a critical decision survives the available local checks, it can buy one compact, tool-free opinion, act on it and verify the result. The person who assigned the task should be able to come back to a finished result.

## How to choose

Protect the rate of independently verified, uninterrupted completions. A reproducible gain in that rate can justify extra spend within the research budget. At comparable quality and within the same deadline, choose lower whole-task dollars first, then fewer total tokens. Inspect elapsed time through verification before adoption. If a cheaper method misses the deadline, it lost that task. Set the quality margin, deadline and spend cap before seeing results.

**Measure the critical decision before widening the trigger.** At the same failing checkpoint, compare the small executor continuing alone, receiving generic advice, and receiving one focused opinion. Give each the same remaining budget and a blinded grader. Separately run the frontier model from the start of the same task to test the owner's whole-task parity goal. Pin the local model digest, quantization, Ollama version, hardware and task revision. Existing cloud-model runs establish a comparison method. Local-model parity and savings remain open questions. Preserve previously registered study thresholds. [Research roadmap](ROADMAP.md) · [Evaluation protocol](docs/research-protocol.md)

For example, ask an agent to fix the expiry boundary in the [diagnostic fixture](eval/diagnostic_cases.py). A local check that resolves the bug earns a direct fix. At an unresolved fork the agent can run `python skills/advisor/scripts/ask_expert.py --protocol v2 --question "Expiry zero and a missing expiry take the same branch. Which boundary check distinguishes the two fixes?"` Pass the resulting patch to the independent grader. A timely pass on the original assertions and held-out cases counts once. A plausible reply, a receipt, or a green test after changing its expectation earns zero. Frontier takeover is allowed as an experimental comparator and recorded in its own arm.

## What earns another experiment

The project owner describes the funding directly. "I fund the research myself." Start with one reproducible fork and one easy case where the executor can skip advice. Cap this first comparison at those two cases and a spend limit recorded in the manifest. If delivery or grading fails, repair that path first. If focused advice shows a promising difference, test it on fresh matched tasks before changing defaults. If the executor alone performs as well for fewer dollars, keep the local path. For independent reuse, publish a replayable case with its grader and observe whether another agent can use the skill on a second task unaided. These are proposed investment criteria. The monthly budget, idle spend and sustainable support time are unmeasured.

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
