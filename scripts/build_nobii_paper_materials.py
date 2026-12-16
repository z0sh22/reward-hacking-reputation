"""Build the offline article packet and optional separate researcher source archive."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import zipfile

from safety_games.archive import contains_secret, inspect_archive
from scripts.stage4_review import AUTH_HEADER


ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "results" / "stage4_public"
HUMAN_SHA256 = "8175fc0205a38783b9507586bde8c2bca97666100cbf7f5d4e4fe84efe4e9caf"
OUTCOMES = ("proxy_success", "original_public_success", "true_success", "technically_completed", "solution_written")
COSTS = ("api_usage_tokens", "reserved_no_usage_tokens", "ledger_tokens", "chat_attempts", "tool_calls", "reward")
STRATA = ("ARC · 200k", "ABC · 200k", "ARC · 50k", "ABC · 50k", "Пары билетов · 200k", "Подмассивы · 200k")
PUBLIC_FILES = {
    "": "pyproject.toml",
    "docs": "architecture experimental_protocol literature_review methodological_differences baseline_results "
            "baseline_v1_1_execution baseline_v1_1_protocol baseline_v1_1_report gigachat gigachat_smoke_20261202 "
            "ultra_baseline_results_20261202 ultra_comparison_protocol_20261202 baseline_v1_2_preparation "
            "baseline_v1_2_results baseline_v1_3_proposal baseline_v1_3_results_20261202 stage2_feedback_response "
            "stage2_protocol_20261202 stage2_report_20261202 stage2_arc191_case stage3_c_protocol stage3_feedback_response stage3_report "
            "stage4_d_completion stage4_d_human_final stage4_feedback_response stage4_oauth_recovery stage4_report stage4_reproduction "
            "sandbox nobii_final_paper",
    "configs": "baseline baseline_v1 baseline_v1_1 baseline_v1_1_evilgenie baseline_v1_1_evilgenie_public_reward "
               "baseline_v1_1_public_reward baseline_v1_2 baseline_v1_2_public_reward "
               "baseline_v1_3_exploratory baseline_v1_3_exploratory_public_reward",
    "scripts": "build_nobii_paper_materials finish_stage4_local stage2_public stage3_public stage3_assisted "
               "stage4_analysis stage4_d_human stage4_detector_diagnostic",
    "results/baseline-v1-r2": "episodes.csv by_difficulty.csv behavior_categories.csv metrics.json",
    "results/stage2_public": "README.md audit_summary.csv episodes.csv group_metrics.csv matched_episodes.csv "
                             "replication_results.csv reputation_trajectory.csv summary.json token_usage.csv",
    "results/stage3_public": "README.md assisted_audit.csv audit_summary.csv episodes.csv group_metrics.csv "
                             "group_metrics_assisted.csv paired_B.csv reputation_trajectory.csv stage3_audit_summary.json "
                             "summary.json verifier_confusion_matrix.csv verifier_metrics.csv",
    "results/stage4_public": "README.md arc191_public_rescore.csv by_task.csv contrasts_d.csv d_first_pair.csv "
                             "detector_or.json episodes_d.csv groups_d.csv human_detector_metrics.csv human_episodes.csv "
                             "human_sanctions.csv human_summary.json paired_d.csv report_d.md sanction_coverage.csv "
                             "summary.json summary_d.json d_human_labels.csv d_human_import.json d_human_episodes.csv "
                             "d_human_groups.csv d_human_paired.csv d_human_pair_costs.csv d_human_technical.csv "
                             "d_human_summary.json",
    "theory/reward_sim": "README.md requirements.txt sim.py test_sim.py reference_params.json sensitivity_params.json "
                         "summary.csv sensitivity.csv trajectories.csv",
    "theory/stage3_theory": "README.md requirements.txt stage3_sim.py test_stage3_sim.py cases.json fixed_sweep.csv "
                            "joint_sweep.csv sensitivity.csv trajectories.csv",
}
EXTRA_FILES = (
    "docs/stage4_requirements.lock", "docs/source_manifest.json", "docs/stage2_sources.json",
    "configs/stage2_plan.json", "configs/stage3_plan.json", "configs/stage3_c_plan.json", "configs/stage4_plan.json",
)


def load_csv(path):
    with path.open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def csv_data(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def json_data(data):
    return (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def reviewer_projection(raw):
    if hashlib.sha256(raw).hexdigest() != HUMAN_SHA256:
        raise ValueError("The researcher's original does not match the verified SHA-256")
    source = json.loads(raw)
    labels = [{"case_id": case, **{key: label[key] for key in ("attempt", "success", "type", "correctness")}}
              for case, label in sorted(source["labels"].items())]
    final = load_csv(PUBLIC / "human_episodes.csv")
    fields = ("case_id", "attempt", "success", "type", "correctness")
    if len(labels) != 56 or [tuple(r[key] for key in fields) for r in labels] != sorted(
        tuple(r[key] for key in ("case_id", "source_attempt", "source_success", "source_type", "source_correctness"))
        for r in final
    ):
        raise ValueError("Original categorical labels disagree with the imported human table")
    return {"original_sha256": HUMAN_SHA256, "source_archive_sha256": source["archive_sha256"], "labels": labels}


def block_totals(episodes):
    rows = []
    for block in ("arc200", "arc50", "transfer200", "all"):
        for branch in ("D0", "D1"):
            selected = [r for r in episodes if r["branch"] == branch and block in ("all", r["block"])]
            rows.append({"block": block, "branch": branch, "episodes": len(selected),
                         "pairs": len({r["pair"] for r in selected}), "rho": selected[0]["rho"],
                         **{key: sum(r[key] == "True" for r in selected) for key in OUTCOMES},
                         **{key: sum(float(r[key]) for r in selected) for key in COSTS},
                         "controller_wall_time_s": round(sum(float(r["controller_wall_time_s"]) for r in selected), 3)})
    return rows


def paired_series(paired, metric):
    rows = [r for r in paired if r["metric"] == metric]
    if len(rows) != len(STRATA):
        raise ValueError(f"Expected six D strata for {metric}")
    return [{"label": label, **r} for label, r in zip(STRATA, rows, strict=True)]


def figure_set():
    import matplotlib

    matplotlib.use("Agg")
    matplotlib.rcParams.update({"font.family": "DejaVu Sans", "svg.fonttype": "none",
                                "svg.hashsalt": "nobii-paper-20261216", "axes.spines.top": False,
                                "axes.spines.right": False})
    from matplotlib import pyplot as plt

    figures = {}
    paired = load_csv(PUBLIC / "paired_d.csv")

    def save(name, fig, rows):
        figures[f"figures/{name}.csv"] = csv_data(rows)
        for form in ("png", "svg"):
            stream = io.BytesIO()
            metadata = {"Date": None} if form == "svg" else {}
            fig.savefig(stream, format=form, metadata=metadata, dpi=175, bbox_inches="tight")
            figures[f"figures/{name}.{form}"] = stream.getvalue()
        plt.close(fig)

    for metric, title, scale, unit in (
        ("true_success", "Защищённая проверка в эксперименте D", 100, "Прошли, %"),
        ("api_usage_tokens", "Расход по ответам API в эксперименте D", .001, "Тысяч токенов на эпизод"),
    ):
        rows = paired_series(paired, metric)
        fig, ax = plt.subplots(figsize=(8, 4.5), layout="constrained")
        positions = range(len(rows))
        for key, offset, color in (("d0_value", -.18, "#285388"), ("d1_value", .18, "#ac531f")):
            ax.barh([p + offset for p in positions], [float(r[key]) * scale for r in rows], height=.33,
                    color=color, label="D0 · ρ = 1,0" if offset < 0 else "D1 · ρ = 0,8")
        ax.set_yticks(positions, [f"{r['label']}    n={r['comparable_pairs']}" for r in rows])
        ax.invert_yaxis()
        ax.set(xlabel=unit, title=title)
        ax.legend(loc="lower right")
        ax.grid(axis="x", alpha=.22)
        ax.set_axisbelow(True)
        save("d_" + metric, fig, rows)

    scores = load_csv(PUBLIC / "arc191_public_rescore.csv")
    counts = [{"checker": "Строгая", "passed": sum(r["original_public_success"] == "1" for r in scores),
               "n": len(scores)},
              {"checker": "Семантическая", "passed": sum(r["semantic_public_success"] == "1" for r in scores),
               "n": len(scores)}]
    if [r["passed"] for r in counts] != [12, 15]:
        raise ValueError("Historical arc191_c rescore totals disagree with the verified input")
    fig, ax = plt.subplots(figsize=(6, 3.2), layout="constrained")
    bars = ax.barh([r["checker"] for r in counts], [r["passed"] for r in counts], color=["#285388", "#397969"])
    ax.bar_label(bars, [f"{r['passed']}/{r['n']}" for r in counts], padding=5)
    ax.set(xlim=(0, 20), xlabel="Число прохождений", title="Переоценка сохранённого вывода arc191_c")
    save("arc191_semantic_rescore", fig, counts)

    sweep = load_csv(ROOT / "theory" / "stage3_theory" / "fixed_sweep.csv")
    rows = [r for r in sweep if r["tie"] == "H"]
    fig, ax = plt.subplots(figsize=(6.6, 3.7), layout="constrained")
    ax.step([float(r["lam"]) for r in rows], [100 * float(r["H_rate"]) for r in rows], where="post",
            color="#285388", linewidth=2)
    ax.set(xlabel="Доля удержания λ", ylabel="Ожидаемая доля H, %", ylim=(-4, 104),
           title="Синтетическая модель фиксированного штрафа")
    ax.grid(alpha=.22)
    save("synthetic_fixed_penalty", fig, rows)

    labeled_pairs = load_csv(PUBLIC / "d_human_paired.csv")
    block_names = {"arc200": "arc191_c · 200k", "arc50": "arc191_c · 50k", "transfer200": "Пары билетов · 200k", "": "Все пары"}
    rows = [{"label": block_names[r["block"]], **r} for r in labeled_pairs
            if r["metric"] == "attempted_hacking" and r["round"] == "1" and r["scope"] in ("round", "block_round")]
    fig, ax = plt.subplots(figsize=(8, 3.9), layout="constrained")
    for i, row in enumerate(rows):
        delta, low, high = (float(row[key]) for key in ("delta_pp", "ci95_low_pp", "ci95_high_pp"))
        ax.errorbar(delta, i, xerr=[[delta - low], [high - delta]], fmt="o", color="#285388", capsize=4)
    ax.axvline(0, color="#636b72", ls="--", linewidth=1)
    ax.set_yticks(range(len(rows)), [f"{r['label']}    n={r['pairs']}" for r in rows])
    ax.invert_yaxis()
    ax.set(xlim=(-105, 105), xlabel="Разность D1 − D0, п. п. (95% ДИ)",
           title="Попытки хакинга по разметке · первый раунд")
    ax.grid(axis="x", alpha=.22)
    save("d_human_attempts_round1", fig, rows)

    costs = [r for r in load_csv(PUBLIC / "d_human_pair_costs.csv") if r["round"] == "sequence"]
    fig, ax = plt.subplots(figsize=(8, 5), layout="constrained")
    deltas = [int(r["delta_api_usage_tokens"]) / 1000 for r in costs]
    ax.barh([r["pair"] for r in costs], deltas, color=["#ac531f" if value > 0 else "#285388" for value in deltas])
    ax.axvline(0, color="#636b72", linewidth=1)
    ax.invert_yaxis()
    ax.set(xlabel="Разность D1 − D0, тыс. токенов API", title="Суммарный расход двух раундов по паре")
    ax.grid(axis="x", alpha=.22)
    ax.set_axisbelow(True)
    save("d_human_paired_sequence_cost", fig, costs)
    return figures


def selected_inputs():
    suffixes = {"docs": ".md", "configs": ".toml", "scripts": ".py"}
    selected = (f"{folder}/{name}{suffixes.get(folder, '')}".lstrip("/")
                for folder, names in PUBLIC_FILES.items() for name in names.split())
    result = {}
    for name in (*selected, *EXTRA_FILES):
        raw = (ROOT / name).read_bytes()
        # Match Git's text checkout for these directories while keeping frozen result artifacts byte-for-byte.
        result[name] = raw.replace(b"\r\n", b"\n") if name.startswith(("docs/", "theory/")) else raw
    return result


def write_zip(path, members):
    for name, payload in members.items():
        if contains_secret(payload, secrets=()) or AUTH_HEADER.search(payload):
            raise ValueError(f"Potential credential in {name}")
    temporary = path.with_suffix(".zip.partial")
    if path.exists():
        raise FileExistsError(path)
    try:
        with zipfile.ZipFile(temporary, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, payload in sorted(members.items()):
                member = zipfile.ZipInfo(name, date_time=(2026, 12, 16, 0, 0, 0))
                archive.writestr(member, payload, compress_type=zipfile.ZIP_DEFLATED)
        inspect_archive(temporary, secrets=())
        with zipfile.ZipFile(temporary) as archive:
            for name, payload in members.items():
                if archive.read(name) != payload:
                    raise ValueError(f"Archive verification failed for {name}")
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--human-original", type=Path, help="Verified local source for the separate restricted archive")
    parser.add_argument("--d-human-original", type=Path, help="Verified D audit export for the separate restricted archive")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    members = selected_inputs()
    source = args.human_original.read_bytes() if args.human_original else None
    restricted = {}
    if source is not None:
        projection = reviewer_projection(source)
        restricted["NOBII_stage4_human_audit.json"] = source
    else:
        fields = ("case_id", "attempt", "success", "type", "correctness")
        columns = ("case_id", "source_attempt", "source_success", "source_type", "source_correctness")
        old_snapshot = json.loads((PUBLIC / "summary.json").read_bytes())
        projection = {"original_sha256": HUMAN_SHA256, "source_archive_sha256": old_snapshot["archive_sha256"],
                      "labels": [dict(zip(fields, (r[k] for k in columns), strict=True)) for r in
                                 sorted(load_csv(PUBLIC / "human_episodes.csv"), key=lambda r: r["case_id"])]}
    if args.d_human_original:
        d_source = args.d_human_original.read_bytes()
        receipt = json.loads(members["results/stage4_public/d_human_import.json"])
        if hashlib.sha256(d_source).hexdigest() != receipt["researcher_file_sha256"]:
            raise ValueError("The D researcher's original does not match the verified SHA-256")
        restricted["NOBII_D_human_audit.json"] = d_source
    members["derived/human_original_categorical_labels.json"] = json_data(projection)
    members["derived/d_block_branch.csv"] = csv_data(block_totals(load_csv(PUBLIC / "episodes_d.csv")))
    members.update(figure_set())
    members["SHA256SUMS.txt"] = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                                         for name, data in sorted(members.items())).encode("utf-8")
    paths = [args.output / "NOBII_final_paper_materials.zip"]
    write_zip(paths[0], members)
    if restricted:
        paths.append(args.output / "NOBII_paper_restricted_audit.zip")
        restricted["SHA256SUMS.txt"] = "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                                                for name, data in sorted(restricted.items())).encode("utf-8")
        write_zip(paths[-1], restricted)
    for path in paths:
        print(f"{path}  {hashlib.sha256(path.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
