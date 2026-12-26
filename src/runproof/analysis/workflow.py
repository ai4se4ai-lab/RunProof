"""A partial view of what one run did, derived from its spans."""

from __future__ import annotations

from dataclasses import dataclass

from ..domain.records import RunRecord, SpanRecord

DISCLAIMER = (
    "Partial runtime view: it shows what this run did, not every path the agent could take. "
    "Neighbouring operations do not imply a data dependency."
)


@dataclass(frozen=True, slots=True)
class WorkflowNode:
    span: SpanRecord
    depth: int
    concurrent_with: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class WorkflowView:
    """Nodes in observed start order, with siblings that overlapped in time."""

    run_id: str
    nodes: tuple[WorkflowNode, ...]
    disclaimer: str = DISCLAIMER


def workflow_view(run: RunRecord) -> WorkflowView:
    children: dict[str | None, list[SpanRecord]] = {}
    for span in run.spans:
        children.setdefault(span.parent_id, []).append(span)
    overlaps: dict[str, list[str]] = {s.span_id: [] for s in run.spans}
    for group in children.values():
        ordered = sorted(group, key=lambda s: s.start_offset_ns)
        active: list[SpanRecord] = []
        for span in ordered:
            active = [a for a in active if a.start_offset_ns + a.duration_ns > span.start_offset_ns]
            for other in active:
                overlaps[span.span_id].append(other.span_id)
                overlaps[other.span_id].append(span.span_id)
            active.append(span)
    nodes: list[WorkflowNode] = []
    stack = [(s, 0) for s in reversed(children.get(None, []))]
    while stack:
        span, depth = stack.pop()
        nodes.append(WorkflowNode(span, depth, tuple(overlaps[span.span_id])))
        stack += [(child, depth + 1) for child in reversed(children.get(span.span_id, []))]
    return WorkflowView(run.run_id, tuple(nodes))
