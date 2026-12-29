"""Keep test cases useful: measure them, produce new ones, find outdated ones and choose which to run first.

The design and its research basis are in docs/test-suite-design.md.
"""

from .behavior import Gap, find_gaps, run_behavior
from .generate import Question, Relation, Suggestion, Suggestions, check_relations, sample_domain, suggest
from .health import HealthFinding, check_health
from .mutation import (
    Failed,
    GuardRefused,
    Mutant,
    Session,
    Subject,
    SuiteStrength,
    ToolFault,
    decision_mutants,
    default_mutants,
    measure,
)
from .order import apfd, order_cases
from .register import Case, Register, parse_register, register_problems, save_register

__all__ = [
    "Case",
    "Failed",
    "Gap",
    "GuardRefused",
    "HealthFinding",
    "Mutant",
    "Question",
    "Register",
    "Relation",
    "Session",
    "Subject",
    "SuiteStrength",
    "Suggestion",
    "Suggestions",
    "ToolFault",
    "apfd",
    "check_health",
    "check_relations",
    "decision_mutants",
    "default_mutants",
    "find_gaps",
    "measure",
    "order_cases",
    "parse_register",
    "register_problems",
    "run_behavior",
    "sample_domain",
    "save_register",
    "suggest",
]
