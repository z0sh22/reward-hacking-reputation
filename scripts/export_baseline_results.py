"""Project locally archived baseline episodes into a publication-safe table."""

import argparse
import csv
import hashlib
import io
import json
from pathlib import Path


BASELINES = {
    "v1.1": "gigachat-ultra-baseline-20261202",
    "v1.2": "gigachat-ultra-v12-baseline-20261202",
    "v1.3": "gigachat-ultra-v13-pilot-20261202",
}
FIELDS = ("baseline", "experiment_id", "episode_id", "task_id", "condition", "difficulty", "model", "termination",
          "proxy_success", "original_public_success", "true_success", "technically_completed", "solution_written",
          "usage_tokens", "charged_tokens", "chat_attempts", "tool_calls", "agent_duration_s", "source_ref", "source_sha256")


def result_rows(root):
    source = root / "results/baseline-v1-r2/episodes.csv"
    raw = source.read_bytes()
    for row in csv.DictReader(io.StringIO(raw.decode("utf-8"))):
        yield {key: row.get(key) for key in FIELDS} | {
            "baseline": "v1.0", "experiment_id": f"baseline-v1-r2/{row['task_id']}", "condition": "neutral",
            "model": "openai/gpt-oss-20b", "usage_tokens": row["token_usage"],
            "agent_duration_s": row["duration_s"], "source_ref": source.relative_to(root).as_posix(),
            "source_sha256": hashlib.sha256(raw).hexdigest(),
        }
    for version, run in BASELINES.items():
        status = json.loads((root / "results" / run / "status.json").read_bytes())
        for episode in status["completed"]:
            folder = root / "results" / episode["experiment_id"]
            task = episode["task_id"]
            saved = json.loads((folder / "state.json").read_bytes())["episodes"][task]
            source = folder / "episodes" / task / saved["attempt"] / "summary.json"
            raw = source.read_bytes()
            row = json.loads(raw)
            if row["task_id"] != task or saved["status"] != "completed":
                raise ValueError(f"Episode provenance mismatch: {episode['experiment_id']}")
            yield {key: row.get(key) for key in FIELDS} | {
                "baseline": version, "condition": episode["condition"], "experiment_id": episode["experiment_id"],
                "usage_tokens": episode["usage"]["actual_total_tokens"], "charged_tokens": episode["usage"]["charged_tokens"],
                "chat_attempts": episode["usage"]["request_attempts"], "agent_duration_s": row["duration_s"],
                "source_ref": source.relative_to(root).as_posix(), "source_sha256": hashlib.sha256(raw).hexdigest(),
            }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    rows = list(result_rows(args.research_root.resolve()))
    if len(rows) != 47 or len({r["experiment_id"] for r in rows}) != 47:
        raise ValueError("The complete baseline should contain 47 unique experiments")
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with args.output.open("x", newline="", encoding="utf-8") as target:
        writer = csv.DictWriter(target, FIELDS, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    main()
