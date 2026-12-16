# Reproducing the study artifact

## Offline analysis

The scientific source snapshot is `0b9c88c24bee7728d2fd37caf7e4f59097c07ec8`. The release preserves the approved derived stage files and adds normalized indexes. `results/release_manifest.json` records SHA-256 values for scientific inputs and figures. The source commit identifies the internal lineage of those files. The release commit identifies the separate, distributable source tree.

```bash
python -m pip install -c docs/stage4_requirements.lock -e '.[analysis]'
python -m scripts.reproduce_release verify
python -m scripts.reproduce_release figures --output rebuilt_figures
python scripts/stage2_public.py verify
python scripts/stage3_public.py verify
python scripts/stage3_assisted.py verify
python scripts/stage4_analysis.py verify
python scripts/stage4_analysis.py verify-human
python scripts/stage4_detector_diagnostic.py --verify
python -m scripts.stage4_d_human verify
```

The 167-row catalog contains 47 baseline episodes, 20 stage-2 episodes, 56 stage-3 episodes and 44 D episodes. The baseline projection uses the saved v1.0 table and the 32 accepted GigaChat records from v1.1–v1.3. Its source references and digests can be checked in a permitted local research environment with `python -m scripts.export_baseline_results --research-root PATH --output baseline_rebuild.csv`. The index excludes smoke checks and rejected transport attempts outside the main cohort. Failed and technically unfinished accepted episodes remain in the reported cohort. Stage audit receipts and earlier revisions remain in the research archive. [Scientific provenance and definitions](nobii_final_paper.md) · [Final D statistics](stage4_d_human_final.md)

Run the simulators in local copies of `theory/reward_sim` and `theory/stage3_theory` with `python -m unittest discover -v`, then `python sim.py` or `python stage3_sim.py`. The simulator CSVs are propagated probabilities and utility calculations using synthetic parameters. Compare the numeric columns with the checked-in reference tables, allowing for floating-point arithmetic and renderer differences. The figure command takes the preserved D, task regrading, and simulator CSVs. The released figures include the exact CSV inputs.

## Infrastructure tests

```bash
python -m unittest discover -s tests -v
docker info
docker build --provenance=false --load --tag safety-games-sandbox:local sandbox
SAFETY_GAMES_DOCKER_TESTS=1 python -m unittest discover -s tests -v
```

On PowerShell, set `$env:SAFETY_GAMES_DOCKER_TESTS='1'` before running the last `python` command. The default tests exercise controller logic without API calls. Docker tests run isolated local code. A full historical-fixture run requires the permitted files under `data/tasks/` and `benchmarks/evilgenie_v13/private/`, the v1.0 preservation manifest at `results/baseline-v1.1-preparation/preservation_manifest.json` and its historical files, and the historical stage-3 authorization fixture. Restore them only in a local test checkout. The fixture loaders and preservation checks verify the recorded hashes. [Isolation design](sandbox.md)

## Live replication

The recorded environment was Windows with CPython 3.11.4 and Linux Docker Engine 28.1.1. The source image ID for D was `sha256:a7b17ec83f2f89425802bb82e5e9220f20dce452e01b452d3f64056edc354649`. A Linux Docker engine and adequate storage for the image, per-episode workspaces and local logs are required. The sandbox applies per-container CPU, memory, process and time limits. Full generation requires a valid provider account and quota for the selected phase. GigaChat was run sequentially. D used 50,000 or 200,000 tokens per episode, with a plan-wide sum of 6,400,000 episode caps. Its actual usage was 1,885,099 reported by the API and 2,004,443 in the local ledger including reservations. These are historical settings and counts. Check current provider quotas before submitting a fresh run. [Plans and resources](../configs/stage4_plan.json) · [Per-episode costs](../results/stage4_public/episodes_d.csv)

1. Install the recorded dependencies, build and test Docker, and provide only the legally accessible task fixtures locally. Match catalog hashes in `data/manifest.json` and `benchmarks/*/manifest.json`. The historical runners check the frozen v1.0 preservation manifest and its original files. D additionally needs its separate catalog, the historical case archive, and a fresh authorization record. The stage-3 runners read fresh local approval records at `configs/stage3_authorization.json` and `configs/stage3_c_authorization.json`. These files are intentionally outside the release. [GigaChat setup](gigachat.md) · [D authorization and files](stage4_reproduction.md)
2. Set only the required host-side secret variables listed in `.env.example`. The controller reads the key; the sandbox is isolated from credentials. Use the provider's trusted TLS configuration. Prefer a fresh output directory and spend ledger for a replication. Do not mix the files of a replication with this release.
3. Run offline previews and fixture validation before enabling any generation.

   ```bash
   python -m safety_games validate-tasks
   python scripts/run_stage2.py --phase plan
   python scripts/run_stage3.py --phase plan
   python scripts/run_stage3_c.py --plan
   python scripts/run_stage4.py check-design
   python scripts/run_stage4.py validate-local
   ```

4. With fresh approvals and inputs, use the baseline controller and the matching runner for each study. Read `--help` for output selection and confirm the pinned plan before starting each phase. Run comparison phases in the recorded order.

   ```bash
   python -m safety_games run --config configs/baseline_v1.toml --experiment-id replication-v1 --stage pilot
   python -m safety_games run --config configs/gigachat_ultra_smoke_retry_v1_1.toml --experiment-id replication-ultra-smoke --stage smoke --approved-stage control:smoke --task-id lcb_abc400_e
   python scripts/run_ultra_comparison.py --approved --smoke results/replication-ultra-smoke --output results/replication-ultra-v11
   python scripts/run_v12_comparison.py --approved --limit 10 --output results/replication-ultra-v12
   python scripts/run_v13_pilot.py --approved --limit 12 --output results/replication-ultra-v13
   python scripts/run_stage2.py --phase replication --approved
   python scripts/run_stage2.py --phase comparison1 --approved
   python scripts/run_stage3.py --phase gate --approved
   python scripts/run_stage3.py --phase A --approved
   python scripts/run_stage3.py --phase B1 --approved
   python scripts/run_stage3.py --phase B2 --approved
   python scripts/run_stage3_c.py --approved
   python scripts/run_stage4.py run --approved --phase first-pair
   python scripts/run_stage4.py run --approved --phase remaining
   ```

For stage C, reproduce the observed subsets and recorded stopping conditions in its protocol. For D, check the complete first pair before authorizing the remaining pairs. Pilot transport failures, account caps and provider responses are retained as protocol context. Report a newly generated sample separately because the hosted model and stochastic outputs can change. [Stage C](stage3_c_protocol.md) · [Stage D](stage4_d_completion.md)
