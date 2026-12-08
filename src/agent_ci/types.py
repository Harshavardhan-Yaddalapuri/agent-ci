from dataclasses import dataclass


@dataclass(frozen=True)
class Scenario:
    id: str
    domain: str
    task_text: str
    fixtures_ref: str
    expected_state: dict
    forbidden_calls: tuple[str, ...]


@dataclass
class ToolEvent:
    name: str
    args: dict
    result: dict


@dataclass
class Trajectory:
    run_id: str
    final_state: dict
    tool_calls: list
    final_text: str
    cost_usd: float


@dataclass(frozen=True)
class Run:
    id: str
    scenario_id: str
    candidate_ref: str
    trial_idx: int
    seed: int
    started_at: str
    cost_usd: float
    status: str


@dataclass(frozen=True)
class Span:
    id: str
    run_id: str
    kind: str
    name: str
    args_hash: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    cost_usd: float
    ts: str


@dataclass(frozen=True)
class Score:
    run_id: str
    grader: str
    passed: bool
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class AgentConfig:
    system_prompt: str
    model: str
    tool_schemas: tuple
    max_retries: int
    context_limit: int
    retry_tools: tuple = ()


@dataclass(frozen=True)
class Mutation:
    id: str
    kind: str
    params: dict

    def apply(self, agent_config, seed: int):
        from agent_ci.mutations import apply_kind

        return apply_kind(self.kind, agent_config, seed)


@dataclass(frozen=True)
class GateResult:
    baseline_ref: str
    candidate_ref: str
    pass_rate_delta: float
    ci_low: float
    ci_high: float
    verdict: str


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass(frozen=True)
class ModelResponse:
    content: str
    tool_calls: tuple
    tokens_in: int
    tokens_out: int
    error: str | None = None
