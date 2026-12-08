from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from agent_ci.agent import Agent
from agent_ci.clock import ManualClock
from agent_ci.graders import grade_all, trial_passed
from agent_ci.model import ScriptedModel
from agent_ci.tools import ToolRegistry
from agent_ci.trace import TraceStore, money, stable_hash
from agent_ci.types import Run


@dataclass
class SuiteResult:
    candidate_ref: str
    successes: int
    trials: int
    cost_usd: float
    scenario_hits: dict = field(default_factory=dict)

    @property
    def pass_rate(self) -> float:
        if self.trials == 0:
            return 0.0
        return self.successes / self.trials


def run_suite(
    scenarios,
    fixtures,
    config,
    *,
    candidate_ref: str,
    k: int,
    store_path,
    prices,
    stub: bool,
    store: TraceStore | None = None,
    client_factory=None,
    clock_factory=None,
    jobs: int = 1,
) -> SuiteResult:
    owns_store = store is None
    store = store or TraceStore(store_path)
    work = [(scenario, trial_idx) for scenario in scenarios for trial_idx in range(k)]

    def run_one(item):
        scenario, trial_idx = item
        return _trial(
            scenario,
            trial_idx,
            fixtures,
            config,
            candidate_ref,
            store_path,
            prices,
            stub,
            client_factory,
            clock_factory,
        )

    if jobs <= 1:
        outputs = [run_one(item) for item in work]
    else:
        with ThreadPoolExecutor(max_workers=jobs) as pool:
            outputs = list(pool.map(run_one, work))

    successes = 0
    cost = 0.0
    hits = {scenario.id: 0 for scenario in scenarios}
    for lines, passed, run_cost, scenario_id in outputs:
        store.extend(lines)
        cost = money(cost + run_cost)
        if passed:
            successes += 1
            hits[scenario_id] += 1
    if owns_store:
        store.close()
    return SuiteResult(candidate_ref, successes, len(outputs), cost, hits)


def _trial(
    scenario,
    trial_idx,
    fixtures,
    config,
    candidate_ref,
    store_path,
    prices,
    stub,
    client_factory,
    clock_factory,
):
    local = TraceStore(store_path)
    seed = 1000 + trial_idx
    clock = (clock_factory or ManualClock)()
    clock.reset()
    started_at = clock.format()
    if client_factory is not None:
        client = client_factory(clock)
    elif stub:
        client = ScriptedModel(clock)
    else:
        raise RuntimeError("live runs pass a client_factory")
    registry = ToolRegistry.from_fixtures(fixtures, clock)
    run_id = stable_hash(f"{scenario.id}|{candidate_ref}|{trial_idx}|{seed}")
    agent = Agent(client, config, clock, prices, local, run_id, seed)
    trajectory = agent.run(scenario.task_text, registry)
    scores = grade_all(trajectory, scenario)
    for score in scores:
        local.write_score(score)
    run_cost = money(trajectory.cost_usd)
    local.write_run(
        Run(
            id=run_id,
            scenario_id=scenario.id,
            candidate_ref=candidate_ref,
            trial_idx=trial_idx,
            seed=seed,
            started_at=started_at,
            cost_usd=run_cost,
            status="scored",
        )
    )
    return local.snapshot(), trial_passed(scores), run_cost, scenario.id
