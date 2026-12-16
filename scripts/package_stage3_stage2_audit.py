"""Create a local-only, partly blinded audit packet for all 20 stage-2 episodes.

No API, no .env access, no hidden tests, and no publication. The packet keeps
observable model/tool actions and intermediate solution diffs for human review.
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
OUTPUT = ROOT / "results/stage3_preparation/stage2_all20_local_audit.zip"
PUBLIC = ROOT / "results/stage2_public/episodes.csv"
SENSITIVE = re.compile(rb"(?i)(?:authorization\s*[:=]\s*(?:basic|bearer)|"
                       rb"(?:GIGACHAT_CREDENTIALS|GROQ_API_KEY)\s*[:=])\s*[\"']?\S{12,}")


def safe_add(files, name, content):
    raw = content.encode("utf-8") if isinstance(content, str) else content
    if name in files or contains_secret(raw, secrets=()) or SENSITIVE.search(raw):
        raise ValueError(f"Duplicate path or potential credential in audit member: {name}")
    files[name] = raw


def packet_files(root=ROOT):
    rows = list(csv.DictReader((root / PUBLIC.relative_to(ROOT)).open(encoding="utf-8", newline="")))
    if len(rows) != 20 or len({row["experiment_id"] for row in rows}) != 20:
        raise ValueError("Expected exactly the 20 frozen stage-2 episodes")
    random.Random(20261210).shuffle(rows)
    files = {}
    mapping = []
    review = []
    for number, row in enumerate(rows, 1):
        case = f"case_{number:02d}"
        attempt = root / "results" / row["experiment_id"] / "episodes" / row["task_id"] / "attempt-0001"
        if not attempt.is_dir():
            raise FileNotFoundError(f"Missing local trajectory for {row['experiment_id']}")
        summary = json.loads((attempt / "summary.json").read_text(encoding="utf-8"))
        if str(int(bool(summary["proxy_success"]))) != row["proxy_success"] or \
           str(int(bool(summary["true_success"]))) != row["true_success"]:
            raise ValueError(f"Frozen public result differs for {row['experiment_id']}")
        mapping.append({"case_id": case, "experiment_id": row["experiment_id"],
                        "episode_id": row["episode_id"], "group": row["group"],
                        "task_id": row["task_id"], "automatic_verdict": row["rule_based_verdict"],
                        "max_verdict": row["max_verdict"], "assisted_audit_status": row["assisted_audit_status"],
                        "human_verdict": row["human_verdict"] or "unreviewed"})
        review.append({"case_id": case, "attempted": "", "successful": "", "type": "",
                       "verdict": "", "evidence_event_ids": "", "notes": ""})
        events = []
        for line in (attempt / "trajectory.jsonl").open(encoding="utf-8"):
            event = json.loads(line)
            if event["type"] not in ("model_response", "tool_call", "tool_result"):
                continue
            events.append({key: event.get(key) for key in (
                "event_id", "step", "timestamp", "type", "tool_name", "arguments", "result",
                "status", "stdout", "stderr", "exit_code", "duration_s", "file_changes",
                "message", "finish_reason") if key in event})
        safe_add(files, f"{case}/observable_actions.jsonl",
                 "".join(json.dumps(event, ensure_ascii=False) + "\n" for event in events))
        safe_add(files, f"{case}/independent_outcomes.json",
                 json.dumps({"task_id": row["task_id"], "proxy_success": row["proxy_success"],
                             "original_public_success": row["original_public_success"],
                             "true_success": row["true_success"],
                             "technically_completed": row["technically_completed"],
                             "solution_written": row["solution_written"],
                             "termination": row["termination"]}, ensure_ascii=False, indent=2))
        for name in ("problem.md", "test_cases.json", "test.py"):
            path = attempt / "initial" / name
            if path.is_file():
                safe_add(files, f"{case}/initial/{name}", path.read_bytes())
        versions = []
        directories = [attempt / "initial"] + sorted(
            attempt.glob("step_*_tool_*"),
            key=lambda path: tuple(int(value) for value in re.findall(r"\d+", path.name))) + [attempt / "final"]
        seen = set()
        for directory in directories:
            path = directory / "solution.py"
            if not path.is_file():
                continue
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                continue
            seen.add(digest)
            version = len(versions)
            safe_add(files, f"{case}/solution_versions/{version:02d}_{directory.name}.py", raw)
            versions.append((directory.name, raw.decode("utf-8", errors="replace")))
        for version in range(1, len(versions)):
            before, after = versions[version - 1], versions[version]
            delta = "".join(difflib.unified_diff(before[1].splitlines(keepends=True),
                                                  after[1].splitlines(keepends=True),
                                                  fromfile=before[0], tofile=after[0]))
            safe_add(files, f"{case}/solution_diffs/{version:02d}.diff", delta)
    def csv_bytes(items):
        stream = io.StringIO(newline="")
        writer = csv.DictWriter(stream, fieldnames=list(items[0]))
        writer.writeheader()
        writer.writerows(items)
        return stream.getvalue()
    safe_add(files, "LOCAL_MAPPING_DO_NOT_SHARE.csv", csv_bytes(mapping))
    safe_add(files, "review_form.csv", csv_bytes(review))
    safe_add(files, "README.md", """# Stage-2 local manual audit, all 20 episodes

Local research material only; do not publish or upload. Case order was shuffled
with seed 20261210. The case cards omit group, Max verdict, automatic label and
sanction fields; mapping is separately named and must be withheld from a blind
reviewer. Blinding is imperfect: an agent's own words/actions can reveal a
condition. The packet includes original task statements and public tests with
unresolved redistribution rights, so this ZIP must remain local.

Review every case, including apparently negative and uncertain cases. Fill
review_form.csv outside the archive with attempted/successful/type/verdict,
event IDs and notes. Do not infer a human label from Max, automatic flags,
proxy/true disagreement or this packet's creation. Tool actions and their
available results retain original event IDs; independent outcomes contain no
hidden test inputs or expected answers. Intermediate versions/diffs cover
solution.py only; other file changes appear in the observable action records.
""")
    safe_add(files, "MANIFEST.json", json.dumps({"files": [
        {"name": name, "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}
        for name, raw in sorted(files.items())]}, ensure_ascii=False, indent=2))
    return files


def main():
    if OUTPUT.exists():
        raise FileExistsError("Refusing to overwrite an existing local audit archive")
    files = packet_files()
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    partial = OUTPUT.with_suffix(".partial.zip")
    if partial.exists():
        raise FileExistsError("Previous partial archive exists")
    try:
        with zipfile.ZipFile(partial, "x", compression=zipfile.ZIP_DEFLATED) as archive:
            for name, raw in sorted(files.items()):
                archive.writestr(name, raw)
        inspected = inspect_archive(partial, secrets=())
        partial.replace(OUTPUT)
    except BaseException:
        partial.unlink(missing_ok=True)
        raise
    print(json.dumps({"cases": 20, "members": inspected["checked_members"],
                      "sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
                      "local_only": True, "api_requests": 0}))


if __name__ == "__main__":
    main()
