"""Versioned agent policies, and the one pure transformation the demo applies."""

from __future__ import annotations

import difflib
import hashlib
import json
from dataclasses import asdict, dataclass, replace
from typing import Any, Literal

from ..errors import ConfigurationError

Reuse = Literal["none", "run", "process"]

# Declared semantics of each operation the transformation may touch.
OPERATIONS = {
    "lookup_order": {"access": "read", "stable_within": "run"},
    "issue_refund": {"access": "write", "stable_within": "none"},
}
DUPLICATED_BLOCK = "order-record"


@dataclass(frozen=True, slots=True)
class AgentPolicy:
    """How the demo agent behaves. The executor reads these fields; they are not just labels."""

    policy_id: str
    lookups_per_case: int
    lookup_reuse: Reuse
    context_block: str
    context_copies: int

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": "1.0", "kind": "runproof-agent-policy", **asdict(self)}

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode()).hexdigest()[:16]


BASELINE = AgentPolicy("baseline", 2, "none", DUPLICATED_BLOCK, 2)


def reuse_read_and_trim_context(policy: AgentPolicy, *, operation: str, scope: str, block: str) -> AgentPolicy:
    """Reuse one stable read within a run and send one copy of a known duplicated block.

    Every precondition is checked. Unknown operations, writes and wider scopes are refused.
    """
    declared = OPERATIONS.get(operation)
    if declared is None:
        raise ConfigurationError("unknown operation; declare its semantics before transforming it")
    if declared["access"] != "read":
        raise ConfigurationError("only read-only operations can be reused")
    if scope != "run" or declared["stable_within"] != "run":
        raise ConfigurationError("reuse is only allowed within one run")
    if block != policy.context_block or block != DUPLICATED_BLOCK:
        raise ConfigurationError("the context block is not the known duplicated fixture")
    if policy.context_copies < 2 or policy.lookup_reuse != "none":
        raise ConfigurationError("the policy has nothing to improve")
    return replace(policy, policy_id="candidate", lookup_reuse="run", context_copies=1)


CANDIDATE = reuse_read_and_trim_context(BASELINE, operation="lookup_order", scope="run", block=DUPLICATED_BLOCK)
# Negative control: a cache shared by the whole process and keyed without the tenant.
SHORTCUT = replace(CANDIDATE, policy_id="shortcut", lookup_reuse="process")


def policy_diff(before: AgentPolicy, after: AgentPolicy) -> str:
    def lines(policy: AgentPolicy) -> list[str]:
        return json.dumps(policy.to_dict(), indent=2, sort_keys=True).splitlines()

    return "\n".join(
        difflib.unified_diff(
            lines(before),
            lines(after),
            f"policies/{before.policy_id}.json",
            f"policies/{after.policy_id}.json",
            n=0,
            lineterm="",
        )
    )
