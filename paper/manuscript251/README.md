# When Cheaper Advice Changes the First Action

Stan Chen · December 2026 · Spot Advisor 2.5.1 repository preprint

[Read the PDF](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf) · [Standalone TeX source](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/source.tar.gz) · [Plain-text metadata](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/arxiv-metadata.txt) · [Artifact and evidence hashes](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/manifest.json)

On 20 observed source-selection pairs, the tiered arm cost 80.27% less at the registered API-equivalent prices. It retrieved the decisive record on the first action in 19/20 episodes, versus 20/20 with fixed Astra. Both arms completed 17/20. The first-action regression triggered the registered stop. A separate 2.5.1 case study replays six workflows on one upstream repair.

## Reproduce the tables

Give a coding agent this request: “Rebuild the paper offline. Return the PDF and verify the counts behind both tables.” From a checkout of this paper revision, with Python 3 and pdfLaTeX (including Latin Modern, booktabs, microtype and hyperref), run:

```sh
python -B eval/build_manuscript251.py --output eval/runs/paper251
```

Check the JSON for `routing_pairs: 20`, `receipts: 121`, `repair_rows: 6` and `model_calls: 0`. The output directory contains `paper.pdf`, `source.tar.gz`, `arxiv-metadata.txt` and `manifest.json`. The command verifies the routing archive, checks the repairs against their native receipts and saved regrades, and compiles the manuscript twice. A changed input, mismatched outcome or missing compiler produces a nonzero exit. With Docker, an already installed TeX image can be selected through `SPOT_PDFLATEX_IMAGE`; it must provide `sh`, `tar` and `pdflatex`. The recorded build used `spot-advisor-eval-pdflatex:1` (TeX Live). The container compiles with networking disabled. Compiler and font versions can change the PDF bytes.

To read the standalone source, extract `source.tar.gz` into an empty directory. Run `pdflatex -no-shell-escape -halt-on-error main.tex` twice in that directory. The archive includes the generated tables, abstract and bibliography.

| Manuscript claim | Evidence and replay |
| --- | --- |
| First action, verified completion, stopping and whole-episode spend | [Registered protocol](../../eval/tier25/protocol.md), [family scores and aggregate results](../../eval/results/spot25-tier-routing-v1/report.json), [frozen raw traces](../../eval/results/spot25-tier-routing-v1/evidence.zip). Run `python -B eval/tier25/audit.py` for the independent verifier. |
| Harbor-roster failure and recovery | Compare `berth/fixed/events.jsonl` and `berth/tiered/events.jsonl` in the routing archive. [Study disposition](../../docs/plans/spot-advisor-2.5-model-routing-results.md) |
| Later action-binding checks | [Two engineering checks](../../eval/results/spot25-action-binding-smoke/receipts.json) |
| Six repairs, tokens, costs and earlier Luna-only sensitivity | [Peer archive](../../eval/results/peer251/continuation-20261130/calibration-astra/README.md), [standalone Astra evidence](../../eval/results/peer251/continuation-20261130/astra-only/README.md) and [container regrade instructions](../../eval/results/peer251/continuation-20261130/quick-evidence/README.md). Run `python -B -m eval.peer251.quick_report --view readme` for Table 2 or omit the view flag for the earlier Luna control. |
| Limits of the larger peer comparison | [Holdout identity audit](../../eval/results/peer251/continuation-20261130/holdout-inference/README.md) |

The next experiment would compare free-text advice with registered action identifiers on fresh task families at a fixed advisor route. It would measure whether exact argument binding reduces first-action failures while preserving verified completion.
