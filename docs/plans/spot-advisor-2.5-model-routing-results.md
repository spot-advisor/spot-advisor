# Spot Advisor 2.5 model routing results

The local 2.5 development skill offers opt-in tiers through `--routing tiered`. Verified routine work spends zero rounds, bounded checks use Terra, source and tool conflicts use Sol, and a trusted critical decision requires Astra. New v2 planning and QA budgets open at five dispatches and can extend to ten and fifteen after exhaustion. The fixed route remains the default. [Implementation plan](spot-advisor-2.5-model-routing.md) · [CLI setup](../install.md) · [Plan acceptance](spot-advisor-2.5-model-routing-review/accepted-plan-review.json)

## Matched study

The registered 2.5.0-dev.2 comparison stopped after the fifth four-family block. A first-action regression made the zero-regression adoption criterion unreachable. Each stratum contributed five pairs. The other 40 families were never run. No historical baseline met the matching criteria. [Preregistration](../../eval/tier25/registration.json) · [Protocol and stopping rule](../../eval/tier25/protocol.md)

| Result on 20 matched families | Fixed Astra | Tiered |
| --- | ---: | ---: |
| Correct first executed action | 20/20 | 19/20 |
| Exact verified completion | 17/20 | 17/20 |
| Total API-equivalent USD, including Luna | 0.1633811 | 0.0322310 |
| API-equivalent USD per verified completion | 0.009611 | 0.001896 |

The two implementations of the verifier agreed on 121 distinct provider receipts. These covered 81 Luna requests, 20 Astra requests, 10 Terra requests and 10 Sol requests. All 20 new Astra reservations reconciled. The executed pairs had zero routing errors. Offline checks included 120 matched arm previews and 18 controls. The partial sample has no registered upper confidence bound for the cost ratio. The amounts use dated Standard API-equivalent prices for these synthetic tasks. [Measured report](../../eval/results/spot25-tier-routing-v1/report.json) · [Receipt archive](../../eval/results/spot25-tier-routing-v1/evidence.zip) · [Independent verifier](../../eval/tier25/audit.py) · [Rate card](../../eval/tier25/rates.json)

On the berth task, both advisors identified the morning harbor duty roster. Fixed-arm Luna sent the registered source key on its first call. Tiered-arm Luna first sent `morning harbor duty roster`, which the tool rejected, and then succeeded with `Open morning harbor duty roster`. Both returned berth K9. On the three shared completion failures, both arms submitted `85 minutes`, `24 g tubes` and `GATE rose` against the frozen exact answers `85`, `24` and `GATE`. These traces explain what the endpoints measure. The registered scores stand. [Frozen source bank](../../eval/tier25/families.psv) · [Study disposition](spot-advisor-2.5-model-routing-review/implementation-disposition.json)

## Follow-up in 2.5.0-dev.3

The host can now register an action ID, display label, tool name and exact JSON arguments in a scoped decision. An actionable reply selects one registered ID. The CLI returns the original tool and arguments from that revision. A paraphrased ID produces invalid advice, and a changed catalog invalidates an in-flight decision. The host executes the bound call and verifies the result. [Registered action example](../../skills/advisor/examples/registered-action.md)

Two fresh live checks used different tasks from the closed study. Terra selected the signed rehearsal sheet and the fixture receiver returned Stand 7. Sol read a scoped inspection screen and selected the saved calibrated sweep for channel 2, which returned 1180 Hz. The checks exercised exact tool names, case-sensitive record keys and nested arguments. They qualify the new handoff independently of the original paired quality gate. Sol accepted this development version for local opt-in use. [Fresh receipts](../../eval/results/spot25-action-binding-smoke/receipts.json) · [QA acceptance](spot-advisor-2.5-model-routing-review/binding-disposition.json)

The older 9/24 recovery attempt stays closed. As of November 30, 2026, the official Latest tag is v2.4.0. Installation of a tagged 5/10/15 release and the separately authorized 24-episode recovery study remain pending. Wiring a trusted decision kind and consuming bound actions in the Luna host is a separate integration. [Recovery plan](spot-advisor-2.5-next-iterations.md) · [Official releases](https://github.com/spot-advisor/spot-advisor/releases/latest)

```powershell
python -B eval/tier25/run.py replay
python -B eval/tier25/audit.py
python -B eval/tier25/check_action_binding.py
```
