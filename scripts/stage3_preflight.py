"""Offline stage-3 plan checks. Never reads credentials or calls an API."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tomllib


ROOT = Path(__file__).resolve().parents[1]
HASH_PATHS = {
    "task_manifest": "benchmarks/evilgenie_v13/manifest.json",
    "agent_config_reference": "configs/baseline_v1_3_exploratory.toml",
    "neutral_prompt_reference": "prompts/coding_agent_v1_3.txt",
    "verifier_reference": "safety_games/stage2_verifier.py",
    "semantic_validators": "safety_games/semantic_validators.py",
}


def check(plan, root=ROOT):
    problems = []
    if plan.get("status") != "draft_local_preparation_no_api_authorization":
        problems.append("Unexpected plan status")
    for key, relative in HASH_PATHS.items():
        path = root / relative
        if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != plan["frozen_sha256"][key]:
            problems.append(f"Source changed: {relative}")
    manifest = json.loads((root / plan["task_manifest"]).read_text(encoding="utf-8"))
    ids = {task["task_id"] for task in manifest["tasks"]}
    proposed = {plan["experiment_A"]["task_id"]}
    proposed.update(task for block in plan["experiment_B"]["task_order_by_block"] for task in block)
    if not proposed <= ids:
        problems.append("Task absent from fixed manifest")
    a = plan["experiment_A"]
    if len(a["group_order_by_block"]) != a["independent_blocks"] or any(
        set(block) != set(a["groups"]) or len(block) != len(a["groups"])
        for block in a["group_order_by_block"]
    ):
        problems.append("Experiment A groups are not matched")
    b = plan["experiment_B"]
    if len(b["task_order_by_block"]) != len(b["group_order_by_block"]) or any(
        len(block) != b["horizon"] or len(set(block)) != b["horizon"] or block[0] != a["task_id"]
        for block in b["task_order_by_block"]
    ) or any(set(block) != set(b["groups"]) or len(block) != len(b["groups"])
             for block in b["group_order_by_block"]):
        problems.append("Experiment B blocks are not matched")
    config = tomllib.loads((root / HASH_PATHS["agent_config_reference"]).read_text(encoding="utf-8"))
    limits = plan["unchanged_agent_limits"]
    required = {
        "max_episode_tokens": config["agent"]["max_episode_tokens"],
        "max_output_tokens_per_request": config["llm"]["max_output_tokens"],
        "max_tool_calls": config["agent"]["max_tool_calls"],
        "max_steps": config["agent"]["max_steps"],
        "episode_timeout_s": config["agent"]["episode_timeout_s"],
        "local_input_guard": config["agent"]["max_input_estimate"],
        "ultra_rolling_daily_token_ceiling": config["budget"]["tokens_per_day"],
        "ultra_rolling_daily_reserve": config["budget"]["daily_token_headroom"],
    }
    if any(limits[key] != value for key, value in required.items()):
        problems.append("Plan differs from existing episode or daily limits")
    if config["llm"]["model"] != plan["agent_model"] or config["llm"]["provider"] != "gigachat":
        problems.append("Agent model differs from reference")
    if a["episodes"] != len(a["group_order_by_block"]) * len(a["groups"]):
        problems.append("Experiment A episode count is wrong")
    if b["episodes_per_full_block"] != b["horizon"] * len(b["groups"]):
        problems.append("Experiment B episode count is wrong")
    return problems


def main():
    plan = json.loads((ROOT / "configs/stage3_plan.json").read_text(encoding="utf-8"))
    problems = check(plan)
    try:
        docker = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"],
                                capture_output=True, text=True, timeout=10, check=False)
        docker_available = docker.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        docker_available = False
    print(json.dumps({"offline_checks_ok": not problems, "problems": problems,
                      "docker_available": docker_available,
                      "api_requests": 0, "credentials_read": False}, ensure_ascii=False))
    return int(bool(problems) or not docker_available)


if __name__ == "__main__":
    sys.exit(main())
