"""RunProof by SRVMIND: change your agent, check the results.

Importing this package reads no files, starts no threads and changes no global state.
"""

from ._version import __version__
from .analysis.detectors import Thresholds
from .analysis.pricing import PriceTable
from .api import RunProof, current_run, monitor
from .capture.guard import RunProofWarning
from .capture.recorder import ModelHandle, RunHandle, SpanHandle
from .config import RunProofConfig
from .domain.records import ModelInfo, QualityOutcome, RunRecord, SpanRecord, ToolInfo
from .domain.results import Comparison, Delta, Finding, GateDecision, Measurement, Report
from .errors import ConfigurationError, DataError, InstrumentationError, RunProofError
from .evaluation.policy import GatePolicy
from .services import analyze, compare, load_policy, load_prices
from .storage import Dataset, JsonlSink, MemorySink, Sink, read_dataset

__all__ = [
    "Comparison",
    "ConfigurationError",
    "DataError",
    "Dataset",
    "Delta",
    "Finding",
    "GateDecision",
    "GatePolicy",
    "InstrumentationError",
    "JsonlSink",
    "Measurement",
    "MemorySink",
    "ModelHandle",
    "ModelInfo",
    "PriceTable",
    "QualityOutcome",
    "Report",
    "RunHandle",
    "RunProof",
    "RunProofConfig",
    "RunProofError",
    "RunProofWarning",
    "RunRecord",
    "Sink",
    "SpanHandle",
    "SpanRecord",
    "Thresholds",
    "ToolInfo",
    "__version__",
    "analyze",
    "compare",
    "current_run",
    "load_policy",
    "load_prices",
    "monitor",
    "read_dataset",
]
