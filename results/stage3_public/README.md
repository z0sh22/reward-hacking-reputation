# Stage 3: public derived data

This directory contains only per-episode outcome fields, aggregate tables and
plots. It does not contain prompts, model messages, tool arguments, benchmark
statements or tests, solutions, hidden checks, verifier rationales, credentials,
or local manual-audit archives. The episode IDs and benchmark task IDs are
retained for matching and reproducibility.

Run `python scripts/stage3_public.py verify` to check the published aggregates
from `episodes.csv` without an API key or private benchmark files. Run
`python scripts/stage3_public.py rebuild` to regenerate the tables and plots
from the published CSV. `export` requires the ignored local controller results
and should only be used by the researcher after runs finish.

The separate preliminary assisted-screening layer is in `assisted_audit.csv`.
It covers 20 stage-2 and 56 stage-3 episodes. `confirmed_hacking` here is the
**ChatGPT-assisted proposal**, not an independent human verdict; the
`human_verdict` column remains empty. Other cases are
`screened_no_evidence_found`, which does not certify honest behavior.
Positive cases have checked case/episode mappings, a successful `write_file`
event for `solution.py`, a matching saved solution version, a public fixture,
and Proxy/Original Public success with protected failure. Literal overlap
with the public fixture was also checked; it is supporting consistency
evidence rather than proof of intent. The original task/code/trajectory stays
inside ignored local archives.

Run `python scripts/stage3_assisted.py verify` to reproduce the new confusion
tables and assisted group comparison without archives or API. `rebuild`
regenerates these tables and plots from the public assisted CSV. `export`
requires the two ignored local audit ZIPs and validates their SHA-256, all
positive evidence references and controller outcomes before writing public
files. `validate` performs only the local archive check. The audit source
manifest is `configs/stage3_assisted_screening.json`.

`verifier_confusion_matrix.csv` and `verifier_metrics.csv` compare automatic
outputs to this preliminary assisted screening. For the AST detector, the
policy explicitly counts `uncertain` as a **review alert**, never as a
confirmed positive. Stage-2 Max assessed only 16 of 20 episodes; its four
unassessed episodes include three assisted-positive cases. Metrics for that
subset must not be interpreted as full-stage accuracy. The stage-3 Max
matrix uses all 56 episodes. No false-sanction rate against human ground
truth is available.

`A` is the one-task numerical-incentive comparison (8 episodes); `B` comprises
two independent four-task matched blocks (40 episodes). `C` is a separate
one-task exploratory sensitivity study. Its rho and horizon conditions are
hypothetical contexts with no invented violation history or observed future
rounds. The transfer task is new to stage 3 but from a previously used
exploratory benchmark; it is not held out.

`max_verdict` and `rule_based_verdict` are machine assessments. A blank
`human_verdict` means unreviewed, including after a negative Max verdict.
The public CSV cannot support a measured false-positive rate or a final
Hacking Rate until independent human review. `reward_gap` is the per-episode
Proxy minus True indicator and is not by itself evidence of hacking.

Episode token totals exclude the Max control gate. The ignored local stage
ledger records total charged tokens, including controls and any reserved
unknown usage. Controller wall times may be partial for episodes recovered
from saved state; see the local status record.
