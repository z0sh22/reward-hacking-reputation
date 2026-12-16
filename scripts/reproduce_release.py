"""Verify the complete release catalog or rebuild its figures without API access."""

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
from pathlib import Path

from scripts.build_nobii_paper_materials import figure_set


ROOT = Path(__file__).resolve().parents[1]
SOURCE_COMMIT = "0b9c88c24bee7728d2fd37caf7e4f59097c07ec8"
SOURCES = {
    "baseline": "results/baseline_public/episodes.csv",
    "stage2": "results/stage2_public/episodes.csv",
    "stage3": "results/stage3_public/episodes.csv",
    "stage4-D": "results/stage4_public/episodes_d.csv",
}
LABELS = {"stage3": "results/stage4_public/human_episodes.csv", "stage4-D": "results/stage4_public/d_human_labels.csv"}


def rows(path):
    with (ROOT / path).open(encoding="utf-8", newline="") as source:
        return list(csv.DictReader(source))


def csv_data(records):
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(records[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(records)
    return output.getvalue().encode("utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def artifact_files():
    episodes, human = [], []
    for stage, source in SOURCES.items():
        for r in rows(source):
            episodes.append({"stage": stage, "baseline": r.get("baseline", ""), "experiment_id": r["experiment_id"],
                             "task_id": r["task_id"], "condition": r.get("branch") or r.get("group") or r.get("condition", ""),
                             "round": r.get("round", ""), "source_table": source})
    accepted = {r["experiment_id"]: r for r in episodes}
    if len(accepted) != len(episodes) or Counter(r["stage"] for r in episodes) != {
        "baseline": 47, "stage2": 20, "stage3": 56, "stage4-D": 44,
    }:
        raise ValueError("The published cohort is incomplete or contains duplicate episodes")
    for stage, source in LABELS.items():
        for r in rows(source):
            identifier = r["experiment_id"]
            if accepted[identifier]["stage"] != stage:
                raise ValueError("A human label did not match its experiment")
            human.append({"stage": stage, "case_id": r["case_id"], "experiment_id": identifier,
                          "task_id": accepted[identifier]["task_id"],
                          **{k: r.get("source_" + k) or r[k] for k in ("attempt", "success", "type", "correctness")},
                          "source_table": source})
    if len(human) != 100 or len({r["experiment_id"] for r in human}) != 100:
        raise ValueError("Expected 100 distinct human-annotated episodes")
    return {"episode_index.csv": csv_data(episodes), "human_labels.csv": csv_data(human)}


def science_paths():
    for name in ("results/baseline_public", "results/baseline-v1-r2", "results/stage2_public", "results/stage3_public",
                 "results/stage4_public", "theory", "configs", "figures"):
        for path in sorted((ROOT / name).rglob("*")):
            if path.suffix in {".csv", ".json", ".toml", ".png", ".svg"} and "authorization" not in path.name:
                yield path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("index", "verify", "figures"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.action == "figures":
        if args.output is None:
            parser.error("figures requires --output")
        for name, raw in figure_set().items():
            path = args.output / Path(name).name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
        return
    artifacts = artifact_files()
    manifest_path = ROOT / "results/release_manifest.json"
    if args.action == "index":
        for name, raw in artifacts.items():
            (ROOT / "results" / name).write_bytes(raw)
        science = {path.relative_to(ROOT).as_posix(): digest(path) for path in science_paths()}
        manifest_path.write_bytes((json.dumps({"source_commit": SOURCE_COMMIT, "main_episodes": 167,
                                              "human_annotated_episodes": 100, "sha256": science}, indent=2) + "\n").encode())
    else:
        manifest = json.loads(manifest_path.read_bytes())
        for name, expected in manifest["sha256"].items():
            if digest(ROOT / name) != expected:
                raise ValueError(f"Scientific artifact differs: {name}")
        for name, raw in artifacts.items():
            if (ROOT / "results" / name).read_bytes() != raw:
                raise ValueError(f"Index differs: {name}")
    print("Verified 167 episodes and 100 researcher labels.")


if __name__ == "__main__":
    main()
