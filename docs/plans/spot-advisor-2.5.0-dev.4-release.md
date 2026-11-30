# Spot Advisor 2.5.0-dev.4 release plan

Ship the search guidance, optional model routing and quiet review profiles together as a prerelease. The question for this release is whether a user can install the same tested skill from either repository or the official site, choose a profile, and verify which version runs.

## What ships

| Decision | Behavior |
| --- | --- |
| When to consult | A verified routine task can finish locally. If plausible queries, sources or tool actions would change the answer, ask for one next action and a check. Two searches with the same unresolved gap are a reason to consult before a third. The executor performs the search and checks the source. |
| Review allowance | Start with the optional `deep` profile for fewer interruptions. Planning shares five calls across revisions. Each QA revision has five. An operator can extend an exhausted pool to ten, then fifteen. Use `balanced` for a hard cap of three, with the last call reserved for a critical decision. |
| Advisor model | Fixed routing is the installation default. With `--routing tiered`, an unpinned ordinary lookup uses Terra, a source conflict uses Sol and a critical decision requires Astra. The host supplies the decision kind. |
| Failure handling | On an ordinary failure the quiet profiles let the executor continue locally. A critical action waits for affirmative review on current evidence. An identical consultation can reuse its recorded result. |

The deterministic executor completed 24/24 cases with quiet five, 21/24 with the original policy and 21/24 with quiet three. A live native confirmation missed one of six cases when a context hook timed out. A later fixture replay with the longer local-hook deadline completed all six. Retain opt-in rollout. Autonomous Luna search quality and general workload savings need separate measurements. [Registered comparison](spot-advisor-2.5-balanced-defaults.md) · [Scored records](../../eval/results/spot25-balanced-defaults/report.json) · [Routing study](spot-advisor-2.5-model-routing-results.md)

## Publication and verification

The planning Advisor requested the two missing ZIP examples and a checksum comparison across all three download locations. After the package correction, Sol accepted this plan for candidate verification in receipt `resp_0e80f3bee0d35330016b0dbf6fe9cc87d0ae4053d4575a5454`.

1. Start from product and evidence commit `5842caca`. Both product repositories last published stable `v2.4.0` and their `main` branches started at `89a412d`. Use a clean release worktree.
2. Package the five tracked files in `skills/advisor`, including both linked examples. Build the bilingual site and checksum once from the candidate. Each page must label the prerelease, pin its install commands and link the stable release. Keep the historical cost figures tied to their original study.
3. Run the full Python suite, the defaults scorer and an installation smoke test. Check the English and Chinese pages, both host selectors, offline preview, release assets and relative documentation links. Obtain three independent Advisor checks on the final commit, including the release decision.
4. Fast-forward both remote `main` branches and push the same annotated `v2.5.0-dev.4` tag. Publish a prerelease with identical `advisor.zip` and `SHA256SUMS` on each. Verify the peeled tags, public downloads, prerelease flags and stable Latest designation on both repositories.
5. Dispatch the official site's Pages workflow. It builds from the product's `main`. Compare the public English page, Chinese page and downloadable ZIP against the tested build. An upload or a green workflow alone cannot establish which bytes visitors receive.

An installation can return to the stable skill by using `v2.4.0` in the pinned Skills CLI command. The source installer also retains the previous installed skill and prints its backup path for `--restore-from`. The release tag identifies the published bytes. Any later correction receives its own revision. [Installation and host setup](../install.md) · [Source installer](../../scripts/install_skill.py) · [Stable release](https://github.com/spot-advisor/spot-advisor/releases/tag/v2.4.0)
