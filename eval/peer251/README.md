# Matched advisor evaluation

The [registration](../../docs/plans/spot-advisor-2.5.1-benchmark.md) specifies the target design. The [collection recovery plan](../../docs/plans/spot-advisor-2.5.1-collection-recovery.md) records verifier recovery, and the [parity amendment](../../docs/plans/spot-advisor-2.5.1-astra-parity-amendment.md) restores the requested matched model before formal assignments. The [measured release evidence](../results/peer251/README.md) reports the earlier disposition.

Use Python 3.11+, Git, Docker and the local Subroute gateway on port 4000. Replaying a published report uses the Python standard library and spends zero model tokens.

```sh
python -B -m eval.peer251.report
python -B -m pytest -q -p no:cacheprovider tests/test_peer251.py
```

Approved pilot input bytes are also packaged for offline integrity replay. Pass the installed R&D workflow checker's path; the command reconstructs the bytes in a temporary directory and does not call a model:

```sh
python -B -m eval.peer251.replay_frozen_bundle eval/results/peer251/continuation-20261130/calibration-astra-approval/frozen-inputs.json --checker <rd-workflow>/scripts/study_integrity.py
```

The output reports the packet hashes, frozen artifact counts and, when included, reconciled assignment counts. A checksum mismatch, unsafe archive path or failed integrity check returns an error. The bundles contain only the disjoint public pilots, not the sealed confirmation assignment.

## Real clients

Install the Oracle package in the ignored study directory. Clone the named sources to the matching subdirectories of `eval/runs/peer251/` and check out their registered revisions. The clients check revisions before running. For Second Opinion, the runner sends a blind task and patch to the installed Claude Code counterpart, then requires a shell action and a nonempty review summary before submission. The retained trace supports review of whether the findings were actually checked. The earlier release's counterpart-style pilot did not enforce those steps.

| Directory | Upstream and revision |
| --- | --- |
| `oracle` | [Oracle v0.23.1](https://github.com/steipete/oracle/tree/0a064e7b604df933f84e64f0b5a69f1b178dee78/skills/oracle-advisor) |
| `pal` | [PAL MCP chat](https://github.com/BeehiveInnovations/pal-mcp-server/tree/7afc7c1cc96e23992c8f105f960132c657883bb1) |
| `second-opinion` | [Second Opinion](https://github.com/jensvanbellen/second-opinion/tree/d73fea96a33821bfc75e097d832eeb421057545c) |
| `more-itertools` | [Upstream regression used for the active repair control](https://github.com/more-itertools/more-itertools/commit/71e070b35d8c136484e91189719c2a4eccd36fc3) |

```sh
npm install --ignore-scripts --no-audit --no-fund --prefix eval/runs/peer251/vendor @steipete/oracle@0.23.1
uv venv --python 3.13 eval/runs/peer251/pal-venv
```

Install `mcp>=1.19,<2` and PAL's own `requirements.txt` in the PAL environment. Install the MCP client library in the driving Python environment for live PAL calls. Put each peer's home and session data outside the participant checkout. The harness writes only to its ignored run directory. Its local bridge forwards generations to Subroute, adds a per-attempt receipt tag, bounds output, and reserves the applicable USD amount in SQLite. The gateway's native terminal callback records provider model, effort, ID, cap and token counts. Missing evidence retains its reservation.

The bridge follows gateway receipt logs throughout each client session and settles matching receipts immediately, then reconciles again on exit. The follower reconnects if the container is replaced; it does not fabricate a receipt if a log disappears before capture. An interrupted pilot and its outstanding holds are documented in the collection recovery plan. To test replacement without touching the shared gateway, preinstall `python:3.12-alpine` and opt in to `tests/test_peer251.py::test_receipt_follower_with_real_container_replacement` by setting `SPOT_ADVISOR_DOCKER_TEST=1`.

Oracle's pinned CLI accepts the chosen model through a recognized profile and its local `apiModel` override. The bridge rejects an outbound request whose model differs from the registered route, and the native receipt records the effective model.

The [recorded Astra preflight](../results/peer251/continuation-20261130/preflight-astra.json) includes exact client revisions and native receipts. To repeat a peer check in a prepared study directory, run `python -B eval/peer251/preflight-astra.py oracle new-run` (replace `oracle` with `spot`, `pal`, `history`, or `second-opinion`); it creates a new ignored folder and uses the pilot budget. A fresh study directory can check the executor with `python -B eval/peer251/preflight-luna.py`. These checks make real paid requests.

## Sources, graders and pilots

Use the pinned [SWE-bench Pro source](https://github.com/scaleapi/SWE-bench_Pro-os/tree/66f92766bba642462d4bbe5479e83f91f9211862). The custody directory and hidden graders must stay outside the executor's workspace. Download source snapshots before grading and keep their raw bytes. Each source has an official URL and a digest. A later fetch of a changing documentation page may need the archived snapshot to match.

```sh
python -B -m eval.peer251.sources --manifest eval/runs/peer251/source-manifest.json
python -B -m eval.peer251.controls --output eval/runs/peer251/controls-lookup
python -B -m eval.peer251.episode --pilot lookup --arm solo --folder eval/runs/peer251/replay-lookup-solo
python -B -m eval.peer251.repair_canary controls
python -B -m eval.peer251.repair_canary spot
```

To repeat these repair controls, select a new directory with `repair_canary controls --output <new-directory>`. This command refuses to overwrite an existing record.

The compulsory-consultation repair control runs the same upstream bug and grader with each client. Use `solo`, `spot`, `oracle`, `pal`, `second-opinion`, `history`, `spot-tiered` or `oracle-tiered`. The pinned Python Docker image and public repository sources are required. The terminal log reader expects the local container name `subroute-gateway-1`. Do not use a public service or change model family to work around a failed peer preflight.

New calibrations retain the advisor's actual output in the ignored run directory and record its SHA-256 in the canary. Export checks that digest before including it; inspect and redact outputs before making them public.

For the formal study, `register.py` records the two split commitments, source bytes, upstream verifier trees, container digests and policy-model map. Primary arms and fixed-model peers use Luna Max for execution and Astra 6.2 High for advice; the separately labelled policy arms use their registered tiers. `study.py run-family` requires the exact registration's controls, forecast and Advisor authorization. `study.py seal-main` freezes the 144 primary episode grades, artifacts, costs and paired scores before the confirmation file can be used. The paired scorer accepts the normalized primary roster, episodes, receipt ledger and blind-grade directory as separate inputs. See the registration and amendments for thresholds, budget buckets and failure treatment.

The authorization JSON carries the registration SHA-256, the Advisor verdict and provider receipt, the relative `evidence_dir`, SHA-256 digests for its `controls.json` and `pilot.json` under `controls`, and the forecast reproduced by `report.py`. Collection verifies each source control, the named upstream repair results on both patches, and the projected spend from pilot receipts. It also checks the live ledger's settled charges and unresolved holds against each frozen bucket before assigning work.

Episodes and Docker controls take a shared nonblocking study lock. An unqualified verifier stops the assigned family before another arm dispatches. Run `study.py regrade` with the same lock, authorization, split, family, arm and SWE source to judge the saved patch in a fresh container without another model call. Each attempt is kept under the episode's `regrades/` directory. A qualified regrade is selected by hash; the original grade, episode and all cost receipts remain available. List the two matching serialized control records under `control_repeats` in the authorization. [Collection recovery](../../docs/plans/spot-advisor-2.5.1-collection-recovery.md)

Before moving to another formal arm, the runner checks the action trace, that every recorded dispatch has a settled, correctly routed provider receipt and that no dispatch is missing from the episode. An unknown receipt stops the family until it is reconciled; resuming uses the saved episode rather than dispatching it again.

The amended cost forecast excludes interrupted or unclosed pilots and requires completed native receipts on the registered model and effort. Their known costs and outstanding holds remain in the full pilot ledger even when the episode cannot supply a forecast cell. For each advisor cell, the estimate adds five times the higher of its compulsory-consultation calibration and its full observed pilot advisor spend to the pilot total. Astra forecasts require Astra calibrations for fixed arms and Sol calibrations for policy arms, because the assigned policy decisions include both Terra and the higher-priced Sol tier. This deliberately double-counts observed consultations and remains an estimate, not a guaranteed ceiling.

The [incomplete-response recovery plan](../../docs/plans/spot-advisor-2.5.1-incomplete-recovery.md) retains the original timed patch endpoint and reports clean, submitted delivery separately. A Luna Max executor now reserves a 32,768-token output ceiling before dispatch; a conflicting explicit ceiling is rejected rather than silently changed. Terminal incomplete or failed events do not execute partial tool calls or trigger an automatic retry. New forecast exports add an explicit allowance for additional executor output across the observed call count. More calls or different inputs can still exceed that estimate; the live ledger enforces the actual bucket limits.

New primary reports include delivery outcomes and recorded handoff information separately from the original patch-based gates. The main delivery report is sealed before confirmation. `eval.peer251.delivery.paired_delivery_gate` compares a caller-supplied, registered family set and leaves missing outcomes or an absent successful baseline unresolved. A no-loss result describes only that matched sample; selecting a tier still requires a separately registered, sufficiently powered comparison and review. Human monitoring and time saved remain unmeasured unless captured independently.
