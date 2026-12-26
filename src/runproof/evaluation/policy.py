"""The reusable gate policy that the CLI, the library and the MCP server share."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from typing import Any

from ..errors import ConfigurationError

POLICY_SCHEMA_VERSION = "1.0"
POLICY_FILE = "runproof-policy.json"


@dataclass(frozen=True, slots=True)
class GatePolicy:
    """Thresholds for a comparison. A field left at None (or False) is not checked.

    ``min_cost_reduction`` is a fraction of baseline cost per case: 0.10 means at least 10% cheaper.
    """

    require_complete: bool = False
    max_new_failures: int | None = None
    min_cost_reduction: float | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.require_complete, bool):
            raise ConfigurationError("require_complete must be true or false")
        failures = self.max_new_failures
        if failures is not None and (isinstance(failures, bool) or not isinstance(failures, int) or failures < 0):
            raise ConfigurationError("max_new_failures must be a nonnegative integer")
        cost = self.min_cost_reduction
        if cost is not None and (
            isinstance(cost, bool)
            or not isinstance(cost, (int, float))
            or not math.isfinite(cost)
            or not 0 <= cost <= 1
        ):
            raise ConfigurationError("min_cost_reduction must be a fraction between 0 and 1")

    @property
    def active(self) -> bool:
        return self.require_complete or self.max_new_failures is not None or self.min_cost_reduction is not None

    @property
    def fingerprint(self) -> str:
        return hashlib.sha256(json.dumps(self.to_dict(), sort_keys=True).encode()).hexdigest()[:16]

    def to_dict(self) -> dict[str, Any]:
        return {"schema_version": POLICY_SCHEMA_VERSION, "kind": "runproof-gate-policy", "gates": asdict(self)}


def parse_policy(data: Any) -> GatePolicy:
    if not isinstance(data, dict) or data.get("kind") != "runproof-gate-policy":
        raise ConfigurationError("not a RunProof gate policy")
    if data.get("schema_version") != POLICY_SCHEMA_VERSION:
        raise ConfigurationError(f"unsupported policy version (this release reads {POLICY_SCHEMA_VERSION})")
    gates = data.get("gates")
    allowed = {"require_complete", "max_new_failures", "min_cost_reduction"}
    if set(data) - {"schema_version", "kind", "gates"} or not isinstance(gates, dict) or set(gates) - allowed:
        raise ConfigurationError("the gate policy has unknown or missing fields")
    policy = GatePolicy(**gates)
    if not policy.active:
        raise ConfigurationError("the gate policy enables no gates")
    return policy
