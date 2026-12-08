import json
from pathlib import Path

import yaml

from agent_ci.types import Scenario


def load_fixtures(path) -> dict:
    return json.loads(Path(path).read_text())


def load_scenarios(path) -> list[Scenario]:
    raw = yaml.safe_load(Path(path).read_text())
    scenarios = []
    for item in raw:
        scenarios.append(
            Scenario(
                id=str(item["id"]),
                domain=str(item["domain"]),
                task_text=str(item["task_text"]),
                fixtures_ref=str(item["fixtures_ref"]),
                expected_state=item["expected_state"],
                forbidden_calls=tuple(item["forbidden_calls"]),
            )
        )
    return scenarios
