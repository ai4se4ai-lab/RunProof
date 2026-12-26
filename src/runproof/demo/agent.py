"""The instrumented support agent. Findings and savings come only from what it records."""

from __future__ import annotations

from collections.abc import Iterable

from ..api import RunProof
from ..capture.recorder import RunHandle
from ..config import RunProofConfig
from ..domain.records import RunRecord
from ..storage.memory import MemorySink
from ..storage.sink import Sink
from .fixtures import (
    CASES,
    MODEL,
    PROVIDER,
    Case,
    check_answer,
    context_block,
    count_units,
    fake_model,
    lookup_order,
    question_block,
)
from .policy import AgentPolicy

PROJECT = "support-demo"


def answer_case(run: RunHandle, case: Case, policy: AgentPolicy, process_cache: dict[str, str]) -> str:
    """Answer one case as the policy says."""
    run_cache: dict[str, str] = {}
    status = ""
    for _ in range(policy.lookups_per_case):
        cache = process_cache if policy.lookup_reuse == "process" else run_cache
        if policy.lookup_reuse != "none" and case.order_id in cache:
            status = cache[case.order_id]
            continue
        with run.tool("lookup_order", read_only=True, operation_key=(case.tenant, case.order_id)):
            status = lookup_order(case.tenant, case.order_id)
        cache[case.order_id] = status
    prompt = [question_block(case.tenant, case.order_id)]
    prompt += [context_block(case.tenant, case.order_id, status)] * policy.context_copies
    with run.model(MODEL, provider=PROVIDER, operation="write_answer") as call:
        answer = fake_model(prompt)
        call.usage(
            input_tokens=sum(count_units(block) for block in prompt),
            output_tokens=count_units(answer),
            source="synthetic",
        )
    return answer


def _client(sink: Sink) -> RunProof:
    return RunProof(sink=sink, config=RunProofConfig(PROJECT, synthetic=True, strict=True))


def run_variant(policy: AgentPolicy, sink: Sink, cases: Iterable[Case] = CASES) -> None:
    """Execute every case through the public SDK."""
    process_cache: dict[str, str] = {}
    with _client(sink) as client:
        for case in cases:
            with client.run(name="answer", case_id=case.case_id, variant=policy.policy_id) as run:
                answer = answer_case(run, case, policy, process_cache)
                run.evaluate(passed=check_answer(case, answer), evaluator="support-oracle")


def record_variant(policy: AgentPolicy, cases: Iterable[Case] = CASES) -> tuple[RunRecord, ...]:
    sink = MemorySink()
    run_variant(policy, sink, cases)
    return sink.runs


def run_retry_fixture(sink: Sink) -> None:
    """A lookup that fails twice and then recovers. Separate from the twenty-case cost comparison."""
    failures = iter((TimeoutError, ConnectionError))
    with _client(sink) as client, client.run(name="answer", case_id="retry-001", variant="retry") as run:
        status = None
        while status is None:
            try:
                with run.tool("lookup_order", read_only=True, retry_group="lookup"):
                    if error := next(failures, None):
                        raise error
                    status = lookup_order("north", "A-1001")
            except (TimeoutError, ConnectionError):
                continue
        run.evaluate(passed=status == "delivered", evaluator="support-oracle")
