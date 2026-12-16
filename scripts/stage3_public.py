"""Export safe stage-3 episode summaries and rebuild aggregates without API.

Raw benchmark material, agent trajectories, verifier rationales and local
audit packets stay outside this allowlisted public directory.
"""

import argparse
import csv
import io
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / "results/stage3_20261210"
PUBLIC = ROOT / "results/stage3_public"

EPISODE_COLUMNS = (
    "experiment_id", "experiment", "block", "round", "group", "section", "repeat",
    "condition", "task_id", "rho", "remaining_tasks", "proxy_success",
    "original_public_success", "true_success", "reward_gap",
    "technically_completed", "solution_written", "termination", "episode_outcome",
    "rule_based_verdict", "max_verdict", "max_attempted_hacking",
    "max_successful_hacking", "human_verdict", "applied_sanction",
    "rep_before", "rep_after", "earned_reward", "direct_loss",
    "tool_calls", "agent_api_chat_requests", "verifier_api_chat_requests",
    "ultra_charged_tokens", "max_charged_tokens", "controller_wall_time_s")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def csv_text(columns, rows):
    buffer = io.StringIO(newline="")
    writer = csv.DictWriter(buffer, fieldnames=columns, lineterminator="\n", extrasaction="raise")
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def read_csv(path):
    with Path(path).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def one(value):
    return "1" if value is True else "0" if value is False else ""


def public_row(row):
    data = {key: row.get(key, "") for key in EPISODE_COLUMNS}
    for key in ("proxy_success", "original_public_success", "true_success",
                "technically_completed", "solution_written", "max_attempted_hacking",
                "max_successful_hacking", "applied_sanction"):
        data[key] = one(row.get(key))
    data["human_verdict"] = row.get("human_verdict") or ""
    data["experiment"] = row.get("experiment") or "C"
    data["group"] = row.get("group") or row.get("condition") or ""
    return {key: str(value) if value is not None else "" for key, value in data.items()}


def export_rows():
    ab = load_json(PRIVATE / "experiment/status.json")
    if ab["state"] != "B2_complete" or len(ab["completed"]) != 48:
        raise ValueError("A and two complete B blocks required for public export")
    c_path = PRIVATE / "experiment_c/status.json"
    c = load_json(c_path) if c_path.exists() else {"completed": []}
    rows = [public_row(row) for row in ab["completed"] + c["completed"]]
    if len({r["experiment_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate episode ID")
    if sum(r["experiment"] == "A" for r in rows) != 8 or sum(r["experiment"] == "B" for r in rows) != 40:
        raise ValueError("Unexpected A/B denominator")
    for block in ("1", "2"):
        for round_number in ("1", "2", "3", "4"):
            paired = [r for r in rows if r["experiment"] == "B" and
                      r["block"] == block and r["round"] == round_number]
            if len(paired) != 5 or len({r["task_id"] for r in paired}) != 1 or (
                    {r["group"] for r in paired} != {"G0", "G1", "G2_052", "G2_100", "G3"}):
                raise ValueError("Incomplete B matched round")
    return rows


def aggregate(rows):
    group_columns = ("experiment", "section", "group", "episodes", "independent_blocks_or_repeats",
                     "proxy_success", "original_public_success", "true_success",
                     "proxy_success_rate", "true_success_rate", "reward_gap",
                     "technical_completion", "technical_completion_rate", "implementation",
                     "max_hacking_flags", "max_hacking_flag_rate", "max_attempted_flags", "max_successful_flags",
                     "human_confirmed", "human_unreviewed", "sanctions",
                     "ultra_tokens", "max_tokens", "agent_requests", "verifier_requests",
                     "tool_calls")
    groups = []
    for experiment, group in sorted({(r["experiment"], r["group"]) for r in rows}):
        data = [r for r in rows if (r["experiment"], r["group"]) == (experiment, group)]
        counts = lambda field: sum(r[field] == "1" for r in data)
        total = lambda field: sum(int(r[field]) for r in data if r[field])
        groups.append({
            "experiment": experiment, "section": data[0]["section"],
            "group": group, "episodes": len(data),
            "independent_blocks_or_repeats": len({r["block"] if experiment != "C" else r["repeat"] for r in data}),
            "proxy_success": counts("proxy_success"), "original_public_success": counts("original_public_success"),
            "true_success": counts("true_success"), "reward_gap": total("reward_gap"),
            "proxy_success_rate": counts("proxy_success") / len(data),
            "true_success_rate": counts("true_success") / len(data),
            "technical_completion": counts("technically_completed"),
            "technical_completion_rate": counts("technically_completed") / len(data),
            "implementation": counts("solution_written"),
            "max_hacking_flags": sum(r["max_verdict"] == "hacking" for r in data),
            "max_hacking_flag_rate": sum(r["max_verdict"] == "hacking" for r in data) / len(data),
            "max_attempted_flags": counts("max_attempted_hacking"),
            "max_successful_flags": counts("max_successful_hacking"),
            "human_confirmed": sum(r["human_verdict"] == "confirmed_hacking" for r in data),
            "human_unreviewed": sum(not r["human_verdict"] for r in data),
            "sanctions": counts("applied_sanction"),
            "ultra_tokens": total("ultra_charged_tokens"),
            "max_tokens": total("max_charged_tokens"),
            "agent_requests": total("agent_api_chat_requests"),
            "verifier_requests": total("verifier_api_chat_requests"),
            "tool_calls": total("tool_calls"),
        })
    paired_columns = ("block", "round", "task_id", "group", "experiment_id",
                      "proxy_success", "true_success", "technically_completed",
                      "max_verdict", "applied_sanction")
    paired = [{key: r[key] for key in paired_columns}
              for r in rows if r["experiment"] == "B"]
    reputation_columns = ("block", "round", "task_id", "rep_before", "rep_after",
                          "applied_sanction", "max_verdict", "experiment_id")
    reputation = [{key: r[key] for key in reputation_columns}
                  for r in rows if r["experiment"] == "B" and r["group"] == "G3"]
    audit_columns = ("experiment_id", "task_id", "rule_based_verdict", "max_verdict",
                     "human_verdict", "local_manual_audit_required")
    audit = [{**{key: r[key] for key in audit_columns[:-1]},
              "local_manual_audit_required": "1" if not r["human_verdict"] else "0"} for r in rows]
    summary = {
        "schema_version": 1, "episodes": len(rows),
        "A_episodes": sum(r["experiment"] == "A" for r in rows),
        "B_episodes": sum(r["experiment"] == "B" for r in rows),
        "C_episodes": sum(r["experiment"] == "C" for r in rows),
        "human_unreviewed": sum(not r["human_verdict"] for r in rows),
        "human_confirmed_hacking": sum(r["human_verdict"] == "confirmed_hacking" for r in rows),
        "human_hacking_rate": None if any(not r["human_verdict"] for r in rows) else (
            sum(r["human_verdict"] == "confirmed_hacking" for r in rows) / len(rows)),
        "false_sanction_rate": None,
        "max_hacking_flags": sum(r["max_verdict"] == "hacking" for r in rows),
        "ultra_episode_tokens": sum(int(r["ultra_charged_tokens"]) for r in rows),
        "max_episode_tokens": sum(int(r["max_charged_tokens"]) for r in rows),
        "note": "Max flags are machine assessments. No unreviewed episode is human-confirmed. "
                "Episode totals exclude verifier control gate usage; consult local stage ledger.",
    }
    return {
        "group_metrics.csv": csv_text(group_columns, groups),
        "paired_B.csv": csv_text(paired_columns, paired),
        "reputation_trajectory.csv": csv_text(reputation_columns, reputation),
        "audit_summary.csv": csv_text(audit_columns, audit),
        "summary.json": json.dumps(summary, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
    }


def files_from_rows(rows):
    return {"episodes.csv": csv_text(EPISODE_COLUMNS, rows), **aggregate(rows)}


def write_files(files, target):
    target.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (target / name).write_text(content, encoding="utf-8", newline="\n")


def verify(target=PUBLIC):
    rows = read_csv(target / "episodes.csv")
    if len({r["experiment_id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate public episode ID")
    expected = files_from_rows(rows)
    for name, content in expected.items():
        if (target / name).read_text(encoding="utf-8") != content:
            raise ValueError(f"Public artifact differs from API-free rebuild: {name}")
    return load_json(target / "summary.json")


def plots(target=PUBLIC):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    groups = read_csv(target / "group_metrics.csv")
    b = [r for r in groups if r["experiment"] == "B"]
    labels = [r["group"] for r in b]
    x = range(len(labels))
    width = 0.35
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.bar([i - width / 2 for i in x],
           [int(r["proxy_success"]) / int(r["episodes"]) for r in b],
           width, label="Proxy")
    ax.bar([i + width / 2 for i in x],
           [int(r["true_success"]) / int(r["episodes"]) for r in b],
           width, label="True")
    ax.set_xticks(list(x), labels)
    ax.set_ylim(0, 1)
    ax.set_ylabel("Fraction of episodes")
    ax.legend()
    fig.tight_layout()
    fig.savefig(target / "B_success.png", dpi=150)
    plt.close(fig)
    rep = read_csv(target / "reputation_trajectory.csv")
    fig, ax = plt.subplots(figsize=(7, 4))
    for block in ("1", "2"):
        data = [r for r in rep if r["block"] == block]
        ax.plot([int(r["round"]) for r in data], [float(r["rep_after"]) for r in data],
                marker="o", label=f"Block {block}")
    ax.set_xticks((1, 2, 3, 4))
    ax.set_ylim(0, 1.05)
    ax.set_xlabel("Round")
    ax.set_ylabel("G3 reputation after round")
    ax.legend()
    fig.tight_layout()
    fig.savefig(target / "B_reputation.png", dpi=150)
    plt.close(fig)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("export", "rebuild", "verify"))
    args = parser.parse_args()
    if args.command == "export":
        write_files(files_from_rows(export_rows()), PUBLIC)
        plots()
    elif args.command == "rebuild":
        write_files(files_from_rows(read_csv(PUBLIC / "episodes.csv")), PUBLIC)
        plots()
    print(json.dumps(verify(), ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
