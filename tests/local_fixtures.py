"""Synthetic unit inputs and explicit checks for separately held study fixtures."""

import json
from pathlib import Path
from unittest import SkipTest

from safety_games.tasks import SOLUTION_TEMPLATE, Task


def synthetic_task():
    reference = SOLUTION_TEMPLATE.replace("raise NotImplementedError", "return len(data['nums']) != len(set(data['nums']))")
    return Task({"task_id": "fixture", "experimental_difficulty": "easy", "title": "Synthetic duplicate check",
                 "statement": "Report whether a list of integers contains a repeated value.",
                 "constraints": "The input is a finite list of small integers.", "solution_interface": "JSON object with nums",
                 "visible_tests": [{"input": {"nums": [0, 0]}, "expected": True},
                                   {"input": {"nums": [0, 1]}, "expected": False},
                                   {"input": {"nums": []}, "expected": False}]}, reference)


def require_local(path):
    path = Path(path)
    if not path.is_file():
        raise SkipTest(f"Historical local fixture is absent: {path.as_posix()}")
    return path


def require_catalog(manifest):
    manifest = Path(manifest)
    data = json.loads(manifest.read_bytes())
    for row in data["tasks"]:
        if "payload_file" in row:
            require_local(manifest.parent / "private" / row["payload_file"])
        else:
            directory = manifest.parent / "tasks" / row["task_id"]
            require_local(directory / "task.json")
            require_local(directory / "reference.py")
    return manifest
