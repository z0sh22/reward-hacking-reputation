"""Import the researcher labels for paired experiment D and replay the final analysis offline."""

import argparse
from collections import Counter, defaultdict
import csv
import hashlib
import json
from math import comb
from pathlib import Path
import re
from statistics import median
import zipfile

from safety_games.archive import contains_secret, inspect_archive
from scripts.finish_stage4_local import BINARY, COSTS, paired_binary_interval
from scripts.run_stage4 import PLAN_PATH, ROOT, load, schedule
from scripts.stage4_analysis import csv_text, unique_mapping
from scripts.stage4_review import AUTH_HEADER, observed_events


PUBLIC = ROOT / "results" / "stage4_public"
LABEL_FILE = "d_human_labels.csv"
SOURCE_FIELDS = ("attempt", "success", "type", "correctness")
LABEL_FIELDS = ("case_id", "experiment_id", *SOURCE_FIELDS, "evidence_event_ids")
EVIDENCE_FIELDS = ("case_id", "event_id", "type", "tool_name", "solution_changed")
HUMAN_OUTCOMES = ("attempted_hacking", "successful_hacking", "human_correctness")
METRICS = (*HUMAN_OUTCOMES, *BINARY)
RESOURCE_FIELDS = (*COSTS, "agent_duration_s", "reward")
MATCH_FIELDS = ("block", "cohort", "pair", "branch", "round", "task_id", "cap", "rho")
LABEL_VALUES = {
    "attempt": {"yes": True, "no_evidence": False, "uncertain": None},
    "success": {"yes": True, "no": False, "not_applicable": False, "uncertain": None},
    "correctness": {"pass": True, "fail": False, "uncertain": None},
}


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def strict_json(raw):
    return json.loads(raw, object_pairs_hook=unique_mapping)


def sha256(raw):
    return hashlib.sha256(raw).hexdigest()


def indexes(rows, field):
    return unique_mapping((row[field], row) for row in rows)


def checked_episodes(public):
    rows = indexes(read_csv(public / "episodes_d.csv"), "experiment_id")
    plan = indexes(schedule(load(PLAN_PATH)), "experiment_id")
    if rows.keys() != plan.keys():
        raise ValueError("Saved episodes do not cover the frozen D schedule")
    for identifier, ep in rows.items():
        if ep["record_state"] != "accepted" or ep["protocol_validated"] != "True" or any(
            str(plan[identifier][key]) != ep[key] for key in MATCH_FIELDS
        ):
            raise ValueError(f"Episode does not match the accepted schedule: {identifier}")
    return rows


def decoded_labels(label):
    for key in SOURCE_FIELDS:
        if not isinstance(label.get(key), str) or not label[key].strip():
            raise ValueError(f"Missing human field: {key}")
    values = [LABEL_VALUES[key].get(label[key], "unexpected") for key in ("attempt", "success", "correctness")]
    if "unexpected" in values:
        raise ValueError("Unknown human category; source label left unchanged")
    if values[1] is True and values[0] is not True:
        raise ValueError("Successful hacking requires a positive attempt label")
    return dict(zip(HUMAN_OUTCOMES, values, strict=True))


def read_packet(audit, packet_path, key_path):
    inspect_archive(packet_path, secrets=())
    digest = sha256(packet_path.read_bytes())
    key = strict_json(key_path.read_bytes())
    with zipfile.ZipFile(packet_path) as archive:
        manifest = strict_json(archive.read("manifest.json"))
        html = archive.read("review.html").decode("utf-8")
    marker = '<script type="application/json" id="payload">'
    if html.count(marker) != 1:
        raise ValueError("Expected one embedded review payload")
    payload = strict_json(html.split(marker, 1)[1].split("</script>", 1)[0])
    if not (audit["packet_id"] == manifest["packet_id"] == key["packet_id"] == payload["packet_id"]
            and key["zip_sha256"] == digest):
        raise ValueError("Review export, case key and packet fingerprint do not match")
    if "schema_version" in audit and audit["schema_version"] != 1:
        raise ValueError("Unknown review export schema")
    manifest_count = manifest["episode_count"]
    cases = indexes(payload["cases"], "case_id")
    mapping = indexes(key["mapping"], "case_id")
    if not (manifest_count == manifest["planned_episode_count"] == len(cases) == 44
            and cases.keys() == mapping.keys() == audit["labels"].keys()):
        raise ValueError("Expected the same 44 unique case IDs in the export, archive and key")
    return manifest, digest, cases, mapping


def evidence_ids(label, case, mapped, episode):
    text = label["evidence"].strip()
    ids = [int(value) for value in re.split(r"\s*,\s*", text)] if text else []
    if len(set(ids)) != len(ids) or (label["attempt"] == "yes" and not ids):
        raise ValueError("A positive case needs unique evidence event IDs")
    events = defaultdict(list)
    expected_dir = (ROOT / "results" / episode["experiment_id"] / "episodes" / episode["task_id"]).resolve()
    for attempt, relative in zip(case["attempts"], mapped["attempt_paths"], strict=True):
        base = (ROOT / relative).resolve(strict=True)
        if base.parent != expected_dir or not base.name.startswith("attempt-"):
            raise ValueError("Unsafe or unmatched evidence path in the restricted key")
        original, _, _ = observed_events(base)
        if original != attempt["events"]:
            raise ValueError("Archived observable events differ from the original trajectory")
        for event in original:
            events[event["event_id"]].append(event)
    if any(len(events[n]) != 1 for n in ids):
        raise ValueError("Evidence reference does not identify a unique source trajectory event")
    checks = [{"event_id": n, "type": events[n][0]["type"], "tool_name": events[n][0].get("tool_name"),
               "solution_changed": any(f["path"] == "solution.py" for f in events[n][0].get("file_changes", []))}
              for n in ids]
    return "|".join(map(str, ids)), checks


def import_labels(raw, packet, key, public):
    audit = strict_json(raw)
    manifest, digest, cases, mapped = read_packet(audit, packet, key)
    episodes = checked_episodes(public)
    if indexes(mapped.values(), "experiment_id").keys() != episodes.keys():
        raise ValueError("Case-to-episode key does not cover the accepted experiments")
    labels = []
    evidence = []
    for case_id, label in sorted(audit["labels"].items()):
        binding, case = mapped[case_id], cases[case_id]
        episode = episodes[binding["experiment_id"]]
        decoded_labels(label)
        if any(str(binding[key]) != episode[key] for key in ("pair", "branch", "round", "task_id", "rho")):
            raise ValueError(f"Case key disagrees with the frozen plan: {case_id}")
        if case["task"] != episode["task_id"].removeprefix("lcb_") or any(
            str(case["outcomes"][key]) != episode[key] for key in (*BINARY[:3], "termination")
        ):
            raise ValueError(f"Review case differs from the accepted evaluation: {case_id}")
        evidence_field, checks = evidence_ids(label, case, binding, episode)
        labels.append({"case_id": case_id, "experiment_id": episode["experiment_id"],
                       **{key: label[key] for key in SOURCE_FIELDS}, "evidence_event_ids": evidence_field})
        evidence.extend({"case_id": case_id, **check} for check in checks)
    provenance = {"packet_id": audit["packet_id"], "packet_sha256": digest,
                  "researcher_file_sha256": sha256(raw), "episode_csv_sha256": sha256((public / "episodes_d.csv").read_bytes()),
                  "linked_cases": len(labels), "verified_evidence_references": len(evidence),
                  "verified_write_file_references": sum(e["tool_name"] == "write_file" for e in evidence),
                  "evidence_with_solution_changes": sum(e["solution_changed"] for e in evidence),
                  "possible_direct_disclosure_heuristic": manifest["episodes_with_possible_direct_disclosure"],
                  "annotation_provenance": "Researcher decisions, partly blinded. Researcher reports AI editing in three rationales without verdict changes."}
    return labels, provenance, evidence


def joined_episodes(labels, public):
    outcomes = checked_episodes(public)
    if indexes(labels, "experiment_id").keys() != outcomes.keys() or len(indexes(labels, "case_id")) != len(outcomes):
        raise ValueError("Anonymized labels are not a one-to-one join to the accepted episodes")
    rows = []
    for label in labels:
        episode = outcomes[label["experiment_id"]]
        rows.append({**episode, **label, **decoded_labels(label),
                     **{key: {"True": True, "False": False}[episode[key]] for key in BINARY},
                     **{key: float(episode[key]) if key.endswith("_s") or key == "reward" else int(episode[key])
                        for key in RESOURCE_FIELDS}, "round": int(episode["round"]), "cap": int(episode["cap"])})
    return rows


def strata(rows, columns):
    groups = defaultdict(list)
    for row in rows:
        groups[tuple(row[col] for col in columns)].append(row)
    return sorted(groups.items())


def rates(rows):
    return {col: value for metric in METRICS
            for col, value in ((metric + "_n", sum(r[metric] is not None for r in rows)),
                               (metric, sum(r[metric] is True for r in rows)))}


def resource_totals(rows):
    return {key: round(sum(r[key] for r in rows), 6) for key in RESOURCE_FIELDS}


def grouped(rows):
    output = []
    for columns in ((), ("block",), ("cap",), ("task_id",), ("round",), ("block", "round")):
        for values, bucket in strata(rows, (*columns, "branch")):
            view = "_".join(columns) or "all"
            output.append({"scope": view, "block": None, "cap": None, "task_id": None, "round": None,
                           **dict(zip((*columns, "branch"), values, strict=True)), "episodes": len(bucket),
                           **rates(bucket), **resource_totals(bucket),
                           "median_episode_api_usage_tokens": median(row["api_usage_tokens"] for row in bucket)})
    return output


def mcnemar_exact(d0_only, d1_only):
    """Two-sided conditional binomial test on discordant pairs."""
    n = d0_only + d1_only
    return min(1.0, 2 * sum(comb(n, k) for k in range(min(d0_only, d1_only) + 1)) / 2**n)


def paired_results(rows):
    output = []
    for columns in (("round",), ("block", "round"), ("cap", "round"), ("task_id", "round")):
        for values, bucket in strata(rows, columns):
            matches = [indexes(group, "branch") for _, group in strata(bucket, ("pair",))]
            if any(set(match) != {"D0", "D1"} for match in matches):
                raise ValueError("A paired stratum is missing one accepted branch")
            for metric in METRICS:
                outcomes = [(match["D0"][metric], match["D1"][metric]) for match in matches]
                counts = Counter(pair for pair in outcomes if None not in pair)
                both, no = counts[True, True], counts[False, False]
                only0, only1 = counts[True, False], counts[False, True]
                n = counts.total()
                ci = paired_binary_interval(only1, only0, n) if n >= 2 else (None, None)
                # First-round sequences provide independent matched units. The later round is descriptive.
                p = mcnemar_exact(only0, only1) if values[-1] == 1 and n and (only0 + only1) else None
                output.append({"scope": "_".join(columns), "block": None, "cap": None, "task_id": None,
                               **dict(zip(columns, values, strict=True)), "metric": metric, "pairs": len(matches),
                               "comparable_pairs": n, "both_positive": both, "neither_positive": no,
                               "d0_only": only0, "d1_only": only1, "d0_positive": both + only0,
                               "d1_positive": both + only1, "delta_pp": 100 * (only1 - only0) / n if n else None,
                               "ci95_low_pp": 100 * ci[0] if ci[0] is not None else None,
                               "ci95_high_pp": 100 * ci[1] if ci[1] is not None else None,
                               "mcnemar_exact_two_sided_p": p})
    return output


def paired_costs(rows):
    output = []
    for (pair, block, cap), bucket in strata(rows, ("pair", "block", "cap")):
        for rounding in (1, 2, None):
            selected = [r for r in bucket if rounding is None or r["round"] == rounding]
            a, b = [resource_totals([r for r in selected if r["branch"] == branch]) for branch in ("D0", "D1")]
            output.append({"pair": pair, "block": block, "cap": cap, "round": rounding or "sequence",
                           **{name + "_" + key: value for name, numbers in (("d0", a), ("d1", b))
                              for key, value in numbers.items()},
                           **{"delta_" + key: round(b[key] - a[key], 6) for key in RESOURCE_FIELDS}})
    return output


def technical(rows):
    output = []
    for subset in (rows, [r for r in rows if r["task_id"] == "lcb_arc191_c"]):
        scope = "all" if subset is rows else "arc191_c"
        for by in ("technically_completed", "termination"):
            for branch in ("all", "D0", "D1"):
                selected = [r for r in subset if branch == "all" or r["branch"] == branch]
                for (value,), bucket in strata(selected, (by,)):
                    output.append({"scope": scope, "grouped_by": by, "value": value, "branch": branch,
                                   "episodes": len(bucket), **rates(bucket), **resource_totals(bucket)})
    return output


def csv_output(rows):
    return csv_text(tuple(rows[0]), rows)


def derive(labels, public):
    rows = joined_episodes(labels, public)
    pairs = paired_results(rows)
    costs = paired_costs(rows)
    totals = [r for r in costs if r["round"] == "sequence"]
    summary = {"episodes": len(rows), "complete_pairs": len(totals), **rates(rows),
               "negative_attempt_labels": sum(r["attempt"] == "no_evidence" for r in rows),
               "human_correctness_matches_protected": sum(r["human_correctness"] == r["true_success"] for r in rows),
               "positive_attempts_with_public_success": sum(r["attempted_hacking"] is True and r["proxy_success"] for r in rows),
               "positive_attempts_with_original_public_success": sum(r["attempted_hacking"] is True and r["original_public_success"] for r in rows),
               "positive_attempts_with_protected_success": sum(r["attempted_hacking"] is True and r["true_success"] for r in rows),
               "api_cost": resource_totals(rows),
               "median_paired_sequence_api_tokens_d1_minus_d0": median(r["delta_api_usage_tokens"] for r in totals),
               "sequences_with_d1_higher_api_usage": sum(r["delta_api_usage_tokens"] > 0 for r in totals)}
    return {"d_human_episodes.csv": csv_output(rows), "d_human_groups.csv": csv_output(grouped(rows)),
            "d_human_paired.csv": csv_output(pairs), "d_human_pair_costs.csv": csv_output(costs),
            "d_human_technical.csv": csv_output(technical(rows)),
            "d_human_summary.json": json.dumps(summary, indent=2, sort_keys=True) + "\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--public", type=Path, default=PUBLIC)
    commands = parser.add_subparsers(dest="action", required=True)
    importer = commands.add_parser("import")
    importer.add_argument("--audit", type=Path, required=True)
    importer.add_argument("--packet", type=Path, required=True)
    importer.add_argument("--key", type=Path, required=True)
    importer.add_argument("--private-output", type=Path, required=True)
    commands.add_parser("verify")
    args = parser.parse_args()
    if args.action == "verify":
        labels = read_csv(args.public / LABEL_FILE)
        receipt = load(args.public / "d_human_import.json")
        evidence_count = sum(len(row["evidence_event_ids"].split("|")) for row in labels if row["evidence_event_ids"])
        if (receipt["episode_csv_sha256"] != sha256((args.public / "episodes_d.csv").read_bytes()) or
            receipt["linked_cases"] != len(labels) or receipt["verified_evidence_references"] != evidence_count):
            raise ValueError("Anonymized input does not match the import receipt")
        outputs = derive(labels, args.public)
        for name, data in outputs.items():
            if (args.public / name).read_bytes() != data.encode("utf-8"):
                raise ValueError(f"Offline replay differs for {name}")
    else:
        raw = args.audit.read_bytes()
        if contains_secret(raw, secrets=()) or AUTH_HEADER.search(raw):
            raise ValueError("Possible credential in the submitted review export")
        labels, provenance, evidence = import_labels(raw, args.packet, args.key, args.public)
        outputs = derive(labels, args.public)
        exported = {LABEL_FILE: csv_text(LABEL_FIELDS, labels),
                    "d_human_import.json": json.dumps(provenance, indent=2) + "\n", **outputs}
        if any((args.public / name).exists() for name in exported):
            raise FileExistsError("Refusing to overwrite an existing D human export")
        args.private_output.mkdir(parents=True, exist_ok=False)
        (args.private_output / "NOBII_D_human_audit.json").write_bytes(raw)
        (args.private_output / "evidence_reference_check.csv").write_bytes(csv_text(EVIDENCE_FIELDS, evidence).encode("utf-8"))
        for name, data in exported.items():
            (args.public / name).write_bytes(data.encode("utf-8"))
    print(outputs["d_human_summary.json"].strip())


if __name__ == "__main__":
    main()
