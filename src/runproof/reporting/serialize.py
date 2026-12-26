"""Stable, versioned JSON. Decimals are strings, so that amounts stay exact."""

from __future__ import annotations

import json
from dataclasses import fields, is_dataclass
from decimal import Decimal
from pathlib import PurePath
from typing import Any

from ..domain.results import Comparison, Report

_PATH_FIELDS = {"input_path", "baseline_path", "candidate_path"}


def to_data(obj: Any) -> Any:
    if is_dataclass(obj) and not isinstance(obj, type):
        data = {f.name: to_data(getattr(obj, f.name)) for f in fields(obj)}
        for name in _PATH_FIELDS & data.keys():
            if data[name] is not None:  # exported files must not reveal local directories
                data[name] = PurePath(data[name]).name
        if isinstance(obj, Comparison):
            data = {"report_type": "comparison", "decision": obj.decision, "exit_code": obj.exit_code, **data}
        elif isinstance(obj, Report):
            data = {"report_type": "analysis", **data}
        return data
    if isinstance(obj, Decimal):
        return f"{obj.normalize():f}" if obj else "0"
    if isinstance(obj, (list, tuple)):
        return [to_data(item) for item in obj]
    return obj


def to_json(obj: Report | Comparison) -> str:
    return json.dumps(to_data(obj), indent=2, ensure_ascii=False, allow_nan=False) + "\n"
