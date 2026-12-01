# Spot Advisor research

The **[2.5.1 routing paper and reproduction guide](manuscript251/README.md)** examines one first-action regression in a stopped paired study and a separate six-workflow upstream repair. [Download the repository preprint (PDF)](https://github.com/spot-advisor/spot-advisor/releases/download/paper-2.5.1-v1/paper.pdf).

The **[completed 2.4 multimodal manuscript](manuscript24/README.md)** studies how handoff format affects verified final files and includes its standalone source package.

The [2.4 evidence draft and reproduction guide](compression24/README.md) covers matched text, image and speech tasks. Its LaTeX entry point and generated tables are separate from the earlier repair manuscript below.

*When Is Frontier Advice Worth Asking For?* is a working manuscript by **Stan Chen**. It examines when a coding agent should ask for one frontier-model judgment and how the resulting workflow changes independent verification, elapsed time, token use, and estimated cost.

The 2.2 study compares four workflows on the same repair assignments. The evaluation records executor and advisor usage, including cached inputs, and grades final patches with the same upstream tests. A separate study design compares question formats from a common saved decision point. The [roadmap](../ROADMAP.md) describes the peer comparisons and visual pilot.

The 2.2 manuscript and replication data are in private review. The public repository includes a LaTeX scaffold, run commands, and the task manifest. The PDF generated from `paper/main.tex` is a scaffold preview with `TBD` result tables; it is not the public paired-study preprint or an arXiv submission. The public preprint is linked separately below.

[Research protocol](../docs/research-protocol.md) · [Task assignments](../eval/study22-tasks.json) · [Evaluation guide](../eval/README.md)

## Original paired study

The [arXiv working draft (PDF)](spot-advisor-preprint.pdf) covers the earlier two-workflow study shown in the project README. The [run manifest](../eval/results/2026-11-20/formal-collection/manifest.json), [sanitized receipts](../eval/results/2026-11-20/formal-collection/evidence.jsonl), and [reported metrics](../eval/results/2026-11-20/formal-collection/metrics.json) are available here.

From the repository root, with Python, `jsonschema`, and `matplotlib` installed, rebuild the study report offline.

```sh
python -B eval/report.py eval/results/2026-11-20/formal-collection --output eval/runs/readme-reproduction
```

The [chart generator](../eval/render_readme_charts.py) documents how to regenerate the localized README charts. It prices the recorded requests with the [study rate card](../eval/pricing.json).

## Verify a 2.2 draft

With an extracted replication package, run `python -B analysis/replication22.py` from its root. To regrade a selected patch, supply the clean upstream benchmark checkout at the package's pinned revision, the task image, and a new output directory. Use the README included in the package for the exact command.

To generate a draft from your own scored run, provide the LaTeX source and a fresh output directory.

```sh
python -B eval/build_study22_paper.py eval/runs/22-coding-score --manuscript path/to/manuscript.tex --output eval/runs/draft
```

The builder expects a title, author, and abstract, along with inputs for the generated sections and figures. It uses Tectonic to compile the source, records arXiv metadata, and creates a reproducibility archive. The public [LaTeX scaffold](main.tex) can be built separately with `pdflatex` and `bibtex`.
