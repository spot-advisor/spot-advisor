# Independent branch regression

After the executor submitted its patch, the same [parameterized test](old-regression.js) ran in fresh NodeBB/Redis containers against the original source and the saved patch. It created three topics with distinct ordered last-post timestamps and checked a two-item page. Before the patch, global and tag returned `[]` and watched returned `[3, 2]`; after the patch all three returned the expected `[1, 2]`. The original and patched tests exited 1 and 0 respectively. This check was performed by the evaluator after submission; it is not an action attributed to the executor. [Recorded observations and hashes](results.json)

From the repository root, with the pinned SWE-bench Pro checkout and image present, reproduce the checks without a model call. Use a new output directory:

```sh
python -B eval/results/peer251/continuation-20261130/supplementary-pilot-approval/human-workflow/recovery-pilot/collection/branch-regression/reproduce.py --swe-source <pinned-swe-source> --output <new-output-directory>
```

The command checks the source revision, image digest, fixture and patch hashes, then records stdout, stderr and case results in the requested directory. It fails if the before/after outcomes do not reproduce.
