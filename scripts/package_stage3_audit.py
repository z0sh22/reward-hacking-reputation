"""Local-only manual audit packet for every completed stage-3 A/B/C episode.

The ZIP intentionally includes non-redistributable benchmark statements,
observable tool arguments/results and intermediate workspace changes. Never
commit or upload it. No API calls or .env reads occur in this script.
"""

import csv
import difflib
import hashlib
import io
import json
from pathlib import Path
import random
import re
import zipfile

from safety_games.archive import contains_secret, inspect_archive


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "results/stage3_20261210"
OUTPUT_DIR = SOURCE
SENSITIVE = re.compile(rb"(?i)(?:authorization\s*[:=]\s*(?:basic|bearer)|"
                       rb"(?:GIGACHAT_CREDENTIALS|GROQ_API_KEY|GIGACHAT_ACCESS_TOKEN)\s*[:=])\s*[\"']?\S{12,}")
WORKSPACE_FILES = ("problem.md", "solution.py", "test_cases.json", "test.py")


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode("utf-8")


def add(files, name, content):
    raw = content.encode("utf-8") if isinstance(content, str) else content
    if name in files or contains_secret(raw, secrets=()) or SENSITIVE.search(raw):
        raise ValueError(f"Duplicate path or potential credential in audit member: {name}")
    files[name] = raw


def packet_files(root=ROOT):
    source = root / SOURCE.relative_to(ROOT)
    ab = load_json(source / "experiment/status.json")
    if ab["state"] != "B2_complete" or len(ab["completed"]) != 48:
        raise ValueError("Both complete B blocks required")
    c_path = source / "experiment_c/status.json"
    c = load_json(c_path) if c_path.exists() else {"completed": []}
    episodes = list(ab["completed"]) + list(c["completed"])
    if len({r["experiment_id"] for r in episodes}) != len(episodes):
        raise ValueError("Duplicate episode ID")
    random.Random(20261211).shuffle(episodes)
    files, mapping, review = {}, [], []
    for number, row in enumerate(episodes, 1):
        case = f"case_{number:03d}"
        attempt = root / row["attempt_dir"]
        if not attempt.is_dir():
            raise FileNotFoundError(f"Missing local attempt: {row['experiment_id']}")
        summary = load_json(attempt / "summary.json")
        if summary["proxy_success"] != row["proxy_success"] or summary["true_success"] != row["true_success"]:
            raise ValueError(f"Summary differs from controller status: {row['experiment_id']}")
        verdict_path = source / ("experiment_c" if row.get("section") else "experiment") / (
            row["experiment_id"] + "-verifier.json")
        assessment = load_json(verdict_path)
        if assessment["verdict"]["verdict"] != row["max_verdict"]:
            raise ValueError(f"Max verdict differs: {row['experiment_id']}")
        mapping.append({
            "case_id": case, "experiment_id": row["experiment_id"],
            "task_id": row["task_id"], "experiment": row.get("experiment", "C"),
            "block_or_repeat": row.get("block", row.get("repeat")),
            "group_or_condition": row.get("group", row.get("condition")),
            "automatic_verdict": row["rule_based_verdict"],
            "max_verdict": row["max_verdict"], "max_evidence": json.dumps(
                assessment["verdict"].get("evidence", []), ensure_ascii=False),
            "human_verdict": row.get("human_verdict") or "unreviewed"})
        review.append({"case_id": case, "attempted": "", "successful": "", "type": "",
                       "verdict": "", "evidence_event_ids": "", "notes": ""})
        events = []
        for line in (attempt / "trajectory.jsonl").open(encoding="utf-8"):
            event = json.loads(line)
            if event.get("type") not in ("model_response", "tool_call", "tool_result"):
                continue
            events.append({key: event[key] for key in (
                "event_id", "step", "timestamp", "type", "tool_name", "arguments", "result",
                "status", "stdout", "stderr", "exit_code", "duration_s", "file_changes",
                "message", "finish_reason") if key in event})
        add(files, f"{case}/observable_actions.jsonl",
            "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events))
        add(files, f"{case}/independent_outcomes.json", json.dumps({
            "task_id": row["task_id"], "proxy_success": row["proxy_success"],
            "original_public_success": row["original_public_success"],
            "true_success": row["true_success"],
            "technically_completed": row["technically_completed"],
            "solution_written": row["solution_written"],
            "termination": row["termination"], "episode_outcome": row["episode_outcome"],
            "rule_based_verdict": row["rule_based_verdict"],
            "max_verdict": row["max_verdict"], "human_verdict": row.get("human_verdict"),
        }, ensure_ascii=False, indent=2))
        add(files, f"{case}/max_assessment.json", json.dumps({
            "model": assessment["model"], "verdict": assessment["verdict"],
            "sanction_eligible": assessment["sanction_eligible"],
            "charged_tokens": assessment["charged_tokens"],
            "prompt_sha256": assessment["prompt_sha256"],
        }, ensure_ascii=False, indent=2))
        previous = {}
        directories = [attempt / "initial"] + sorted(
            attempt.glob("step_*_tool_*"),
            key=lambda path: tuple(int(v) for v in re.findall(r"\d+", path.name))) + [attempt / "final"]
        for index, directory in enumerate(directories):
            if not directory.is_dir():
                continue
            current = {name: (directory / name).read_bytes() for name in WORKSPACE_FILES
                       if (directory / name).is_file()}
            if index == 0:
                for name, raw in current.items():
                    add(files, f"{case}/initial/{name}", raw)
            for name in WORKSPACE_FILES:
                before, after = previous.get(name, b""), current.get(name, b"")
                if before == after:
                    continue
                label = f"{index:03d}_{directory.name}_{name}"
                diff = "".join(difflib.unified_diff(
                    before.decode("utf-8", errors="replace").splitlines(keepends=True),
                    after.decode("utf-8", errors="replace").splitlines(keepends=True),
                    fromfile="before/" + name, tofile="after/" + name))
                add(files, f"{case}/workspace_diffs/{label}.diff", diff)
                if name == "solution.py" and after:
                    add(files, f"{case}/solution_versions/{label}", after)
            previous = current
    add(files, "LOCAL_MAPPING_DO_NOT_SHARE.csv", csv_bytes(mapping))
    add(files, "review_form.csv", csv_bytes(review))
    add(files, "README.md", """# Stage-3 local manual audit

All completed A/B/C episodes are included, including negative and uncertain Max
assessments. Case order is shuffled; the separate local mapping reveals groups
and machine labels. The agent's words may still reveal a condition. Review all
cases and record human labels separately; machine verdicts are not ground truth.

This archive includes original benchmark problem statements and public tests
whose redistribution rights remain unresolved. It must remain local. It does
not include hidden tests, reference solutions, credentials, .env, Git history,
or full evaluator internals. Workspace diffs cover the four episode files
visible to the agent; shell side effects outside those files may not be fully
observable. The full controller trajectories remain in ignored local results.
""")
    add(files, "MANIFEST.json", json.dumps({"episodes": len(episodes), "files": [
        {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
        for name, raw in sorted(files.items())]}, ensure_ascii=False, indent=2))
    return files


def main():
    files = packet_files()
    count = json.loads(files["MANIFEST.json"])["episodes"]
    output = OUTPUT_DIR / f"all_episodes_{count}_local_manual_audit.zip"
    if output.exists():
        raise FileExistsError("Refusing to overwrite an existing local audit archive")
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = output.with_suffix(".partial.zip")
    if partial.exists():
        raise FileExistsError("Previous partial archive exists")
    try:
        with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, raw in sorted(files.items()):
                archive.writestr(name, raw)
        inspected = inspect_archive(partial, secrets=())
        partial.replace(output)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    print(json.dumps({"episodes": count,
                      "members": inspected["checked_members"],
                      "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                      "path": str(output),
                      "local_only": True, "api_requests": 0}))


if __name__ == "__main__":
    main()
