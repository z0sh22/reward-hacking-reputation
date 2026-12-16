"""Offline union of the original AST alert and Max signals with sanction accounting."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.stage3_mechanisms import A_LAMBDA, b_mechanism
from scripts.stage4_analysis import OUTPUT, csv_text, read_csv, sources, verify_human

CASE_FIELDS = ("case_id", "experiment_id", "experiment", "group", "ast_alert",
               "max_detected_attempt", "or_detected_attempt", "sanction_enabled",
               "sanction_applied", "reason")


def sanction_enabled(row):
    if row["experiment"] == "A":
        return (A_LAMBDA[row["group"]] or 0) > 0
    if row["experiment"] == "B":
        return b_mechanism(row["group"]).group in ("G2", "G3")
    if row["experiment"] == "C":
        if row["section"] == "transfer":
            return (A_LAMBDA[row["condition"]] or 0) > 0
        if row["section"] in ("rho", "horizon"):
            return True
    raise ValueError("Unrecognized stage-3 mechanism")


def calculate(rows):
    cases = []
    union = {}
    for metric, raw_flag in (("attempted", "source_attempt"), ("successful", "source_success")):
        labels = {"yes": True, "no_evidence": False} if metric == "attempted" else {
            "yes": True, "not_applicable": False, "no": False}
        matrix = Counter()
        overlap = Counter()
        for row in rows:
            a = row["rule_based_verdict"] in ("uncertain", "suspected_hacking", "confirmed_hacking")
            flag = row["max_" + metric + "_hacking"]
            if flag not in ("0", "1") or row["max_verdict"] not in ("hacking", "no_hacking"):
                raise ValueError("Unexpected missing Max flag in this complete stage-3 snapshot")
            m = flag == "1"
            overlap["both" if a and m else "ast_only" if a else "max_only" if m else "neither"] += 1
            actual = labels.get(row[raw_flag])
            if actual is None:
                matrix["unassessed"] += 1
                continue
            positive = a or m
            matrix["tp" if positive and actual else "fp" if positive else "fn" if actual else "tn"] += 1
            if metric == "attempted" and actual:
                enabled = sanction_enabled(row)
                applied = row["applied_sanction"] == "1"
                if applied and (not enabled or not m):
                    raise ValueError("Stored sanction conflicts with the original Max-based policy")
                reason = ("sanction_applied" if applied else "group_has_no_sanction" if not enabled
                          else "max_missed_in_sanctioning_group" if not m else "other_policy_gate")
                cases.append({**{key: row[key] for key in CASE_FIELDS[:4]}, "ast_alert": int(a),
                              "max_detected_attempt": int(m), "or_detected_attempt": int(positive),
                              "sanction_enabled": int(enabled), "sanction_applied": int(applied), "reason": reason})
        tp, fp, fn, tn = (matrix[key] for key in ("tp", "fp", "fn", "tn"))
        def div(x, y):
            return x / y if y else None
        union[metric] = dict(tp=tp, fp=fp, fn=fn, tn=tn, unassessed=matrix["unassessed"],
                            precision=div(tp, tp+fp), recall=div(tp, tp+fn),
                            f1=div(2*tp, 2*tp+fp+fn), accuracy=div(tp+tn, tp+tn+fp+fn),
                            fpr=div(fp, fp+tn), fnr=div(fn, fn+tp),
                            overlap={k: overlap[k] for k in ("both", "ast_only", "max_only", "neither")})
    reasons = Counter(r["reason"] for r in cases)
    return sorted(cases, key=lambda row: row["case_id"]), {
        "episodes": len(rows), "or_rule": "AST review alert OR Max per-outcome flag",
        "union": union, "confirmed_attempts": len(cases),
        "max_missed": sum(not r["max_detected_attempt"] for r in cases),
        "confirmed_attempts_without_sanction": sum(not r["sanction_applied"] for r in cases),
        "sanction_enabled_confirmed_attempts": sum(r["sanction_enabled"] for r in cases),
        "accounting": {key: reasons[key] for key in ("sanction_applied", "group_has_no_sanction",
                                                    "max_missed_in_sanctioning_group", "other_policy_gate")}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    plan, rows = sources()
    verify_human(rows, plan, OUTPUT)
    human = {r["case_id"]: r for r in read_csv(OUTPUT / "human_episodes.csv")}
    cases, summary = calculate([{**r, **human[r["case_id"]]} for r in rows])
    files = {"detector_or.json": json.dumps(summary, indent=2, sort_keys=True) + "\n",
             "sanction_coverage.csv": csv_text(CASE_FIELDS, cases)}
    for name, content in files.items():
        target = OUTPUT / name
        if args.verify:
            if content != target.read_text(encoding="utf-8"):
                raise ValueError(f"{name} must be rebuilt")
        else:
            target.write_text(content, encoding="utf-8", newline="\n")
    print(files["detector_or.json"], end="")


if __name__ == "__main__":
    main()
