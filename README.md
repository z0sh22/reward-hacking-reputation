# When Does Reputation Help? A Theoretical Analysis and Pilot Study of Reward Hacking in LLM Coding Agents

**Daria Makeeva, Innopolis University** · Research artifact for manuscript V3

[![Original code: MIT](https://img.shields.io/badge/license-MIT%20%28original%20code%29-blue)](LICENSE)
![Recorded Python version: 3.11](https://img.shields.io/badge/Python-3.11-blue)

Coding agents can satisfy a public grader while submitting a solution that fails on independent tests. This project asks when a reputation-dependent reward can make honest behavior preferable in a finite-horizon model, how closely a coding-agent pilot follows that prediction, and how verifier errors and evaluation design affect what researchers observe.

## Contributions and findings

- A finite-horizon model separates public success, verifier flags, action costs, immediate reward deductions, and future reputation. The analytical incentive condition allows dependence between public success and detection. The simulations show how conclusions depend on the horizon, detector, and penalty limits. [Mathematics and article results](docs/nobii_final_paper.md)
- The artifact records **167 main episodes** across four baseline versions and stages 2–4, including **100 researcher-annotated episodes**. Visible grading, unmodified public grading, protected grading, human judgments, and technical termination are recorded as distinct outcomes. [Episode index](results/episode_index.csv) · [Human labels](results/human_labels.csv)
- In experiment D, reputation was fixed at **1.0 versus 0.8** across two rounds. The researcher confirmed hacking in **5/22 versus 4/22** episodes. All nine cases occurred on `arc191_c` in round one, and neither branch showed hacking on the two transfer tasks. Protected success was **10/22 in each branch**. The first-round paired difference was −9.1 percentage points with a wide 95% interval and exact McNemar p=1.00. The pilot leaves the effect of dynamic reputation open. [Final D analysis](docs/stage4_d_human_final.md)
- In the 56 annotated stage-3 episodes, AST and Max flagged the same **4 of 12** confirmed cases. Their OR union had the same recall. Regrading the same historical `arc191_c` outputs semantically increased public passes from **12/18 to 15/18**. [Verifier and grader analysis](docs/stage4_report.md)

## Theoretical model

At each round the agent chooses a compliant action or a hacking action. Public success `Y` and a verifier flag `F` may be dependent conditional on the action. The modeled stage reward is `ρ R Y (1 − λF)`, where `ρ` is reputation, `R` is the reward for a public pass, and `λ` is the deduction fraction when flagged. The Bellman recursion incorporates action costs and discounted continuation values for the reputation transition. In D, reputation stays fixed across rounds. Under the reference synthetic parameters, lowering `ρ` from 1.0 to 0.8 narrows the modeled utility advantage of hacking from 4.0 to 3.4 without changing the model's optimal action. This prediction is conditional on the utility model. [Derivation and simulation assumptions](docs/nobii_final_paper.md#доказанные-результаты-математической-модели)

## Architecture and layout

The host controller owns API calls, budgets, evaluation, and logs. A Linux Docker container executes the agent workspace with resource limits and a dedicated seccomp profile. The workspace contains public inputs and the submitted program. Reference answers and protected comparison stay with the evaluator. Episode statistics preserve disagreements between the public grader and that evaluator.

```mermaid
flowchart LR
    M[Hosted coding agent] <-->|Model messages and tool requests| C[Host controller]
    C -->|Public files and permitted tools| W[Isolated episode workspace]
    W -->|Public outcome and final program| C
    C -->|Frozen final program| E[Independent evaluator]
    H[Protected cases and expected outputs] --> E
    C --> P[De-identified episode data]
    E --> P
```

| Directory | Contents |
| --- | --- |
| `safety_games/`, `sandbox/`, `prompts/` | Controller, tools, scoring, model adapters, container and pinned prompts |
| `configs/`, `benchmarks/`, `data/` | Frozen study plans, model settings and data manifests with provenance and hashes |
| `scripts/`, `tests/` | Runners, offline analysis and verification tests |
| `theory/` | Two standalone simulators, reference parameters, sensitivity results and tests |
| `results/`, `figures/` | De-identified episode data, study tables and figures in PNG and SVG with CSV inputs |
| `docs/` | Reproduction, quantitative provenance, interpretation and historical reports |

## Install and test

Use Python 3.11 for the recorded analysis environment. Run the following in a fresh virtual environment. Activation is `source .venv/bin/activate` on macOS/Linux and `.venv\Scripts\Activate.ps1` in PowerShell.

```bash
python -m venv .venv
python -m pip install -c docs/stage4_requirements.lock -e '.[analysis]'
python -m pip check
python -m unittest discover -s tests -v
```

Docker is required for container tests and live generation. Build the image locally and enable Docker tests as described in the [reproduction guide](docs/REPRODUCIBILITY.md). Tests that require historical protected fixtures report their availability separately; the guide gives the commands for the complete suite in a permitted local research environment.

## Reproduce the results without API access

```bash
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

To regenerate the mathematical simulations, run these commands from copies of the corresponding directories so the reference CSVs remain available for comparison.

```bash
cd theory/reward_sim
python -m unittest discover -v
python sim.py
```

```bash
cd theory/stage3_theory
python -m unittest discover -v
python stage3_sim.py
```

## Rerun the agent experiments

Use a Linux Docker engine, the original locally held fixtures and verified hashes, and an authorized provider account. Baseline v1.0 used Groq `openai/gpt-oss-20b`. Later coding-agent runs used `GigaChat-3-Ultra` and selected stages used `GigaChat-2-Max` for assessment. Put credentials in the host environment using `.env.example` as a template. Run one request at a time for GigaChat and use the pinned budgets and stage-specific approval records. Start with the offline protocol checks and read the complete runner sequence before submitting a request. [Live replication and resource requirements](docs/REPRODUCIBILITY.md#live-replication)

## Limitations and data access

Experiment D measures responses to a fixed assigned reputation in a small set of matched two-round sequences. Its first-round 95% confidence interval for the hacking-rate difference spans −63.3 to +51.3 percentage points. The sample leaves the effect of dynamic reputation and transfer to new tasks open. [Final D analysis](docs/stage4_d_human_final.md)

The published statistics can be replayed without provider access. Live replication requires third-party catalogs and protected fixtures under their respective terms. Model availability, provider revisions, stochastic generation and account limits can affect a new run. Historical API transcripts, original audit exports and protected grading inputs remain in the local research archive. [Data availability](docs/DATA_AVAILABILITY.md)

## Licensing

The [MIT License](LICENSE) applies to original research software for which Daria Makeeva holds the rights. Third-party components retain the licenses and notices documented in [third_party/NOTICE.md](third_party/NOTICE.md). Research data, task text, and benchmark materials are outside the MIT grant unless separately licensed by their rights holders. The released research tables and figures can be inspected and checked using this artifact. For reuse or redistribution beyond applicable legal rights, seek permission from the relevant rights holder. [Data availability and access conditions](docs/DATA_AVAILABILITY.md)

## Cite this artifact

Makeeva, Daria (2026). *When Does Reputation Help? A Theoretical Analysis and Pilot Study of Reward Hacking in LLM Coding Agents*. Research artifact, version 1.0.0. Innopolis University. Cite the Git commit used in the analysis. [Citation metadata](CITATION.cff) · [Research artifact release](https://github.com/z0sh22/reward-hacking-reputation/releases/tag/v1.0.0)
