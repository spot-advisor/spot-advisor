# Confirmation identity inference

The public task bank contains 64 non-pilot families and the published main assignment contains 48 distinct families drawn from that bank. If the original registered split is valid and disjoint, the other 16 identities are inferable from those public files. The original confirmation file was never opened or enumerated in this check, but its intended identity secrecy cannot be claimed. No formal family was scored.

The [count-only proof](proof.json) records the public input hashes and the candidate revision. The [Spot Advisor review](advisor-review.json), receipt `resp_02b7b99ce90aec24016b0e4203d61c87d083be6870407a8f01`, returned `REWORK`: retain the original registration and commitments, and separately preregister a fresh non-inferable confirmation set before formal dispatch. A digest alone does not hide identities that public files reveal. This review does not authorize the formal study.

Reproduce the public counts and review binding without reading or printing the confirmation assignment:

```sh
python -B eval/results/peer251/continuation-20261130/holdout-inference/verify.py
```

The command reports 64 public candidates, 48 main families, 16 inferable remaining identities, `confirmation_file_read: false`, and `advisor_verdict: REWORK`. It does not verify the actual confirmation assignment or its task content.
