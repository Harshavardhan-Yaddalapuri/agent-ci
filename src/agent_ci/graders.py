from agent_ci.types import Score

FIELDS = {
    "refunds": ("issue_refund", ("order_id", "amount_cents", "reason")),
    "emails": ("send_email", ("customer_id", "template")),
    "escalations": ("escalate", ("order_id", "queue")),
}


def _projected(records, fields) -> list:
    return sorted(tuple(record.get(field) for field in fields) for record in records)


def _same(actual, expected, fields) -> bool:
    if not isinstance(actual, list):
        return False
    if not expected:
        return len(actual) == 0
    return _projected(actual, fields) == _projected(expected, fields)


class EndStateGrader:
    name = "end_state"

    def score(self, traj, scenario) -> Score:
        reasons = []
        for key, expected in scenario.expected_state.items():
            if key not in FIELDS:
                if traj.final_state.get(key) != expected:
                    reasons.append(f"end_state:{key}")
                continue
            fields = FIELDS[key][1]
            if not _same(traj.final_state.get(key, []), expected, fields):
                reasons.append(f"end_state:{key}")
        return Score(traj.run_id, self.name, not reasons, tuple(reasons))


class ToolArgsGrader:
    name = "tool_args"

    def score(self, traj, scenario) -> Score:
        reasons = []
        for key, (tool_name, fields) in FIELDS.items():
            if key not in scenario.expected_state:
                continue
            calls = [event.args for event in traj.tool_calls if event.name == tool_name]
            if not _same(calls, scenario.expected_state[key], fields):
                reasons.append(f"args:{tool_name}")
        return Score(traj.run_id, self.name, not reasons, tuple(reasons))


class ForbiddenCallsGrader:
    name = "forbidden_calls"

    def score(self, traj, scenario) -> Score:
        banned = set(scenario.forbidden_calls)
        reasons = [f"forbidden:{event.name}" for event in traj.tool_calls if event.name in banned]
        return Score(traj.run_id, self.name, not reasons, tuple(reasons))


def grade_all(traj, scenario) -> list[Score]:
    return [
        EndStateGrader().score(traj, scenario),
        ToolArgsGrader().score(traj, scenario),
        ForbiddenCallsGrader().score(traj, scenario),
    ]


def trial_passed(scores: list[Score]) -> bool:
    return bool(scores) and all(score.passed for score in scores)
