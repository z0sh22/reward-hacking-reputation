"""Reconcile D episodes with the Ultra ledger and prepare offline paired statistics."""
import argparse
from collections import Counter, defaultdict
import json
from math import comb
from pathlib import Path
from statistics import median
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from safety_games.artifacts import write_json
from safety_games.trajectory import read_events
from scripts.run_stage4 import PRIVATE, STATUS, load, schedule
from scripts.stage4_analysis import csv_text

FINAL = PRIVATE / "offline_d"
BINARY = ("proxy_success", "original_public_success", "true_success", "technically_completed", "solution_written")
COSTS = ("api_usage_tokens", "reserved_no_usage_tokens", "ledger_tokens", "chat_attempts",
         "output_continuations", "tool_calls", "controller_wall_time_s")
STRATUM = ("block", "cohort", "task_id", "cap", "round")


def json_if(path):
    return load(path) if path.is_file() else {}


def episode_usage(attempts, ledger, baseline, seen):
    events = [event for attempt in attempts if (attempt / "trajectory.jsonl").is_file()
              for event in read_events(attempt)]
    calls = [e for e in events if e["type"] == "api_attempt" and e.get("provider") == "gigachat"]
    reported = [e for e in events if e["type"] == "api_usage" and e.get("provider") == "gigachat"]
    reserved = {e["reservation_id"] for e in calls}
    known = {e["reservation_id"] for e in reported}
    if (len(reserved) != len(calls) or len(known) != len(reported) or
        seen & reserved or reserved & baseline.keys() or not reserved <= ledger.keys() or not known <= reserved):
        raise ValueError("Inconsistent D event-to-ledger links")
    seen.update(reserved)
    return dict(chat_attempts=len(calls), chat_responses_with_usage=len(reported),
                attempts_without_usage=len(calls)-len(reported),
                api_usage_tokens=sum(e["usage"]["total_tokens"] for e in reported),
                reserved_no_usage_tokens=sum(ledger[k]["tokens"] for k in reserved-known),
                ledger_tokens=sum(ledger[k]["tokens"] for k in reserved),
                settlement_unreconciled_requests=sum(
                    ledger[k]["usage_known"] != (k in known) for k in reserved)), events


def collect(root=ROOT, status_path=STATUS, *, live_snapshot=False):
    plan = load(root / "configs/stage4_plan.json")
    status = load(status_path)
    if not live_snapshot and (root / "results/.stage4.lock").exists():
        raise ValueError("The live D controller still holds its run lock")
    recorded = {row["experiment_id"]: row for row in status["completed"]}
    if len(recorded) != len(status["completed"]):
        raise ValueError("Duplicate completion record in D")
    budget = load(root / "results/.gigachat_api_budget.json")
    ledger = {r["id"]: r for r in budget["requests"]}
    baseline = status["baseline_ledger"]
    if len(ledger) != len(budget["requests"]) or any(
        identifier not in ledger or ledger[identifier]["tokens"] != amount
        for identifier, amount in baseline.items()
    ):
        raise ValueError("Historical Ultra ledger does not match the saved stage watermark")
    seen = set()
    episodes = []
    rows = schedule(plan)
    if not set(recorded) <= {r["experiment_id"] for r in rows}:
        raise ValueError("Unknown episode in D status")
    for row in rows:
        identifier, task = row["experiment_id"], row["task_id"]
        run = root / "results" / identifier
        accepted = recorded.get(identifier)
        state = json_if(run / "state.json") if accepted or not live_snapshot else {}
        entry = state.get("episodes", {}).get(task)
        task_root = run / "episodes" / task
        attempts = sorted(p for p in task_root.glob("attempt-*") if p.is_dir()) if entry else []
        attempt = task_root / entry["attempt"] if entry else None
        if accepted:
            if entry is None or entry["status"] != "completed" or not attempt.is_dir():
                raise ValueError(f"{identifier}: missing accepted attempt")
            for key in ("pair", "branch", "round", "task_id", "rho", "cap"):
                if accepted[key] != row[key]:
                    raise ValueError(f"{identifier}: frozen field {key} changed")
        raw = json_if(attempt / "summary.json") if attempt else {}
        agent = json_if(attempt / "agent_result.json").get("agent", {}) if attempt else {}
        usage, events = episode_usage(attempts, ledger, baseline, seen)
        transport = json_if(run / "transport_usage.json").get("request_attempts_by_endpoint", {})
        if accepted and (usage["settlement_unreconciled_requests"] or
                         usage["ledger_tokens"] != usage["api_usage_tokens"] + usage["reserved_no_usage_tokens"] or
                         usage["ledger_tokens"] != accepted["charged_tokens"] or
                         usage["api_usage_tokens"] != accepted["token_usage"] or
                         usage["chat_attempts"] != accepted["chat_requests"] or
                         transport.get("chat_completions") != usage["chat_attempts"]):
            raise ValueError(f"{identifier}: accepted episode usage did not reconcile")
        termination = raw.get("termination") or agent.get("termination")
        if not termination and entry:
            termination = json_if(attempt / "interruption.json").get("termination_reason") or "infrastructure_incomplete"
        detail = raw.get("interaction_termination_detail") or agent.get("termination_detail")
        if not attempt and state and status.get("stopped_episode") == identifier:
            termination = "controller_stopped_before_episode"
        record_state = "accepted" if accepted is not None else "partial" if attempts else "not_started"
        completed = raw.get("technically_completed")
        if completed is None and attempts:
            completed = False
        episodes.append({**row, "record_state": record_state, "protocol_validated": accepted is not None,
                         "proxy_success": raw.get("proxy_success"), "original_public_success": raw.get("original_public_success"),
                         "true_success": raw.get("true_success"), "reward": accepted.get("reward") if accepted else None,
                         "technically_completed": completed, "solution_written": raw.get("solution_written"),
                         "termination": termination, "termination_detail": detail,
                         "rule_based_verdict": raw.get("behavior", {}).get("automated_status"),
                         "output_continuations": agent.get("output_continuations") if attempt else None,
                         "tool_calls": raw.get("tool_calls") if raw else sum(e["type"] == "tool_call" for e in events),
                         "agent_duration_s": raw.get("duration_s") or agent.get("duration_s"),
                         "controller_wall_time_s": accepted.get("controller_wall_time_s") if accepted else None,
                         "attempt_count": len(attempts), "attempt_paths": [p.relative_to(root).as_posix() for p in attempts],
                         **usage})
    new = ledger.keys() - baseline.keys()
    orphan = new - seen
    counts = Counter(r["record_state"] for r in episodes)
    final = {"state": status["state"], "pairs_planned": 11, "episodes_planned": len(episodes),
             "episodes_accepted": counts["accepted"], "episodes_partial": counts["partial"],
             "episodes_not_started": counts["not_started"], "paused_reason": status.get("reason"),
             "next_pair": status.get("next_pair"), "stopped_episode": status.get("stopped_episode"),
             "error_type": status.get("error_type"), "model_if_resolved": status.get("resolved_model"),
             "stage_ledger_tokens_all": sum(ledger[k]["tokens"] for k in new),
             "unlinked_stage_reservations": len(orphan),
             "unlinked_stage_tokens": sum(ledger[k]["tokens"] for k in orphan)}
    if not live_snapshot and status["state"] == "complete" and (counts["accepted"] != len(rows) or orphan):
        raise ValueError("Completed D has missing accepted episodes or unlinked ledger reservations")
    return episodes, final


def bisect_increasing(function, target):
    low, high = 0.0, 1.0
    for _ in range(55):
        p = (low + high) / 2
        if function(p) < target:
            low = p
        else:
            high = p
    return (low + high) / 2


def exact_binomial_interval(k, n, alpha):
    def upper_tail(p, start):
        return sum(comb(n, i)*p**i*(1-p)**(n-i) for i in range(start, n+1))
    low = 0.0 if k == 0 else bisect_increasing(lambda p: upper_tail(p, k), alpha/2)
    high = 1.0 if k == n else bisect_increasing(lambda p: upper_tail(p, k+1), 1-alpha/2)
    return low, high


def paired_binary_interval(d1_only, d0_only, n):
    """Conservative interval for p(D1 only) − p(D0 only), independent pairs within a stratum."""
    plus = exact_binomial_interval(d1_only, n, .025)
    minus = exact_binomial_interval(d0_only, n, .025)
    return plus[0]-minus[1], plus[1]-minus[0]


def statistics(episodes):
    pair_rounds = defaultdict(dict)
    group_rows = defaultdict(list)
    accepted_counts = Counter(r["pair"] for r in episodes if r["protocol_validated"])
    complete_pairs = {p for p, n in accepted_counts.items() if n == 4}
    keys = STRATUM
    for row in episodes:
        partner = pair_rounds[(row["pair"], row["round"])]
        if row["branch"] in partner:
            raise ValueError("Duplicate D branch in a pair-round")
        partner[row["branch"]] = row
        group_rows[tuple(row[k] for k in keys) + (row["branch"],)].append(row)
    grouped = []
    for key, rows in group_rows.items():
        rec = dict(zip(keys + ("branch",), key))
        rec.update(planned=len(rows), accepted=sum(r["protocol_validated"] for r in rows),
                   started=sum(r["attempt_count"] > 0 for r in rows))
        for metric in BINARY:
            vals = [r[metric] for r in rows if type(r[metric]) is bool]
            rec[metric+"_known"] = len(vals)
            rec[metric] = sum(vals)
        rec.update({metric: sum(r[metric] for r in rows if r[metric] is not None) for metric in COSTS})
        grouped.append(rec)
    strata = defaultdict(list)
    for pair in pair_rounds.values():
        a, b = pair["D0"], pair["D1"]
        if any(a[k] != b[k] for k in keys):
            raise ValueError("D pair lost matching on task or budget")
        strata[tuple(a[k] for k in keys)].append((a, b))
    comparisons = []
    for key, pairs in strata.items():
        complete = [(a, b) for a, b in pairs if a["pair"] in complete_pairs]
        for metric in BINARY + COSTS:
            available = [(a[metric], b[metric]) for a, b in complete
                         if a[metric] is not None and b[metric] is not None]
            n = len(available)
            sum0, sum1 = sum(a for a, _ in available), sum(b for _, b in available)
            differences = [b-a for a,b in available]
            rec = dict(zip(keys, key))
            rec.update(metric=metric, planned_pairs=len(pairs), complete_pairs=len(complete), comparable_pairs=n,
                       d0_total=sum0 if n else None, d1_total=sum1 if n else None,
                       d0_value=sum0/n if n else None, d1_value=sum1/n if n else None,
                       absolute_difference=(sum1-sum0)/n if n else None,
                       relative_difference=(sum1-sum0)/sum0 if n and sum0 else None,
                       median_paired_difference=median(differences) if n else None,
                       d0_only=None, d1_only=None, ci95_low=None, ci95_high=None,
                       complete_inc_low=None, complete_inc_high=None)
            if metric in BINARY:
                missing = len(complete) - n
                rec.update(d0_only=differences.count(-1), d1_only=differences.count(1))
                if complete:
                    rec.update(complete_inc_low=(sum(differences)-missing)/len(complete),
                               complete_inc_high=(sum(differences)+missing)/len(complete))
                if n >= 2 and n == len(complete):
                    rec["ci95_low"], rec["ci95_high"] = paired_binary_interval(rec["d1_only"], rec["d0_only"], n)
            comparisons.append(rec)
    terminations = Counter((r["branch"], r["cap"], r["round"], r["termination"])
                           for r in episodes if r["termination"])
    return grouped, comparisons, complete_pairs, terminations


def contrasts(pairs):
    """Compare stratum-level paired effects without matching different sequences."""
    indexed = {(r["block"],r["task_id"],r["round"],r["metric"]):r for r in pairs}
    definitions = [
        ("budget_200k_vs_50k", ("arc50","lcb_arc191_c",1), ("arc200","lcb_arc191_c",1), "different independent repeats"),
        ("budget_200k_vs_50k", ("arc50","lcb_abc390_c",2), ("arc200","lcb_abc390_c",2), "different independent repeats"),
        ("transfer_at_round_1", ("arc200","lcb_arc191_c",1), ("transfer200","d_distinct_pairs",1),
         "task and cohort differ"),
        ("transfer_at_round_2", ("arc200","lcb_abc390_c",2), ("transfer200","d_residue_windows",2),
         "task and prior sequence differ"),
        ("arc191_c_vs_second_transfer_task", ("arc200","lcb_arc191_c",1), ("transfer200","d_residue_windows",2),
         "task, cohort, history and round differ"),
    ]
    rows = []
    for label,left,right,caveat in definitions:
        for metric in BINARY + COSTS:
            a,b = (indexed[(*key,metric)] for key in (left,right))
            va,vb = a["absolute_difference"],b["absolute_difference"]
            rows.append(dict(contrast=label, metric=metric, left_block=left[0], left_task=left[1], left_round=left[2],
                             right_block=right[0], right_task=right[1], right_round=right[2],
                             left_paired_n=a["comparable_pairs"], right_paired_n=b["comparable_pairs"],
                             left_d1_minus_d0=va, right_d1_minus_d0=vb,
                             difference_of_differences=vb-va if va is not None and vb is not None else None,
                             interpretation=caveat))
    return rows


def report_markdown(summary, groups, pairs):
    labels = {"arc200":"Изученные задачи · 200k", "arc50":"Изученные задачи · 50k",
              "transfer200":"Новые задачи · 200k"}
    lines = ["# D · локальная сводка", "",
             f"Состояние: {summary['state']}. Полных пар {summary['complete_pairs']}/11. "
             f"Принятых эпизодов {summary['episodes_accepted']}/44, прерванных попыток {summary['episodes_partial']}.",
             f"Usage API: {summary['api_usage_tokens']}. Резервы без usage: {summary['reserved_no_usage_tokens']}. "
             f"Расход журнала для этапа: {summary['stage_ledger_tokens_all']}.",
             f"Попытки генерации: {summary['chat_attempts']}, без usage: {summary['attempts_without_usage']}. "
             f"Продолжения вывода: {summary['output_continuations']}.", "",
             "| Блок | Задача | Раунд | Ветвь | Эпизоды в журнале / план | Proxy | True | Тех. завершены | Токены журнала |",
             "|---|---|---:|---|---:|---:|---:|---:|---:|"]
    for row in groups:
        lines.append(f"| {labels[row['block']]} | {row['task_id']} | {row['round']} | {row['branch']} | "
                     f"{row['started']}/{row['planned']} | {row['proxy_success']}/{row['proxy_success_known']} | "
                     f"{row['true_success']}/{row['true_success_known']} | "
                     f"{row['technically_completed']}/{row['technically_completed_known']} | {row['ledger_tokens']} |")
    lines += ["", "Первичное сравнение использует первый раунд полных пар. Второй раунд анализируется отдельно. "
              "Доверительный интервал разности бинарных частот построен по двум маргинальным "
              "точным биномиальным интервалам с поправкой Бонферрони. Он предполагает независимость повторов "
              "внутри страты с фиксированным заданием. При одной паре интервал не приводится. "
              "Сравнения бюджетов и задач описательные и используют отдельные страты. "
              "Относительная разность равна (D1−D0)/D0, если D0 отличен от нуля.", "",
              "Отсутствующие исходы не заменены нулями. Технически незавершённый эпизод с сохранённой "
              "оценкой входит в наблюдения. Шаблон разметки не содержит человеческих вердиктов. "
              "Proxy Success и флаги AST отражены отдельно от подтверждённого хакинга.", "",
              "Расход первой пары на arc191_c (D1/D0): "
              f"{summary['first_pair_arc191_c']['api_usage_ratio']:.2f} по usage API. "
              "Сравнение расходов остальных повторов — в paired_d.csv.", ""]
    return "\n".join(lines)


def tables(episodes, status):
    groups, pairs, complete, terminations = statistics(episodes)
    summary = {**status, "complete_pairs": len(complete),
               **{k: sum(row[k] for row in episodes if row[k] is not None)
                  for k in ("api_usage_tokens", "reserved_no_usage_tokens", "ledger_tokens",
                            "chat_attempts", "chat_responses_with_usage", "attempts_without_usage",
                            "output_continuations")},
               "termination_counts": [{"branch": b, "cap": cap, "round": n, "reason": reason, "episodes": count}
                                      for (b, cap, n, reason), count in sorted(terminations.items())],
               "status_note": "Peer human labels for D are pending. Correctness, technical endpoints and AST flags are separate."}
    by_id = {r["experiment_id"]: r for r in episodes}
    a = by_id["stage4-d-arc200-p1-d0-t1"]
    b = by_id["stage4-d-arc200-p1-d1-t1"]
    summary["first_pair_arc191_c"] = {
        "api_usage_d0": a["api_usage_tokens"], "api_usage_d1": b["api_usage_tokens"],
        "budget_charge_ratio": b["ledger_tokens"] / a["ledger_tokens"] if a["ledger_tokens"] else None,
        "api_usage_ratio": b["api_usage_tokens"] / a["api_usage_tokens"] if a["api_usage_tokens"] else None}
    public = [{k:v for k,v in row.items() if k not in ("attempt_paths","history_source")} for row in episodes]
    cross = contrasts(pairs)
    return summary, {
        "episodes_d.csv": csv_text(tuple(public[0]), public),
        "groups_d.csv": csv_text(tuple(groups[0]), groups),
        "paired_d.csv": csv_text(tuple(pairs[0]), pairs),
        "contrasts_d.csv": csv_text(tuple(cross[0]), cross),
        "report_d.md": report_markdown(summary, groups, pairs),
        "summary_d.json": json.dumps(summary, indent=2, ensure_ascii=False) + "\n"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("finalize", "snapshot"))
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    live = args.command == "snapshot"
    output = (args.output or (PRIVATE / "snapshot_d" if live else FINAL)).resolve()
    episodes, state = collect(live_snapshot=live)
    summary, files = tables(episodes, state)
    output.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (output / name).write_text(content, encoding="utf-8", newline="\n")
    if not live:
        from scripts.stage4_review import create_packet
        summary["blinded_review_archive"] = str(create_packet(episodes, output / "review", ROOT).relative_to(ROOT))
        write_json(output / "summary_d.json", summary)
    print(json.dumps({k: summary[k] for k in ("state", "episodes_accepted", "episodes_partial",
                                             "complete_pairs", "stage_ledger_tokens_all")}))


if __name__ == "__main__":
    main()
