"""Exceptions that RunProof raises on purpose. Messages never contain captured content."""

from __future__ import annotations


class RunProofError(Exception):
    """Base class for every intentional RunProof error."""


class ConfigurationError(RunProofError, ValueError):
    """An option, path, label, threshold or policy is invalid."""


class DataError(RunProofError, ValueError):
    """A trace, price table or manifest is unreadable or violates its schema."""


class InstrumentationError(RunProofError):
    """Raised only in strict mode when recording fails and no application error is active."""
