"""Describe how a pair of trace files was produced, so that unrelated changes become visible."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..domain.records import clean_label
from ..errors import DataError

MANIFEST_SCHEMA_VERSION = "1.0"


@dataclass(frozen=True, slots=True)
class VariantManifest:
    path: str
    sha256: str | None
    model: str | None
    seed: int | None
    configuration: tuple[tuple[str, str], ...]
    intervention: str | None = None


@dataclass(frozen=True, slots=True)
class Manifest:
    dataset_version: str
    oracle_version: str
    intervention: str
    changed_settings: tuple[str, ...]
    synthetic: bool
    variants: tuple[tuple[str, VariantManifest], ...]
    price_path: str | None = None
    price_sha256: str | None = None

    def intervention_for(self, file_name: str) -> str:
        entry = self.variant_for(file_name)
        return (entry[1].intervention if entry else None) or self.intervention

    def variant_for(self, file_name: str) -> tuple[str, VariantManifest] | None:
        return next(((k, v) for k, v in self.variants if v.path == file_name), None)


def _file_name(value: Any, field: str) -> str:
    text = clean_label(value, field)
    if "/" in text or "\\" in text or text in (".", ".."):
        raise ValueError(f"{field} must be a file name next to the manifest")
    return text


def _digest(value: Any) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str) or len(value) != 64 or set(value) - set("0123456789abcdef"):
        raise ValueError("sha256 must be 64 lowercase hexadecimal characters")
    return value


def parse_manifest(data: Any) -> Manifest:
    try:
        if not isinstance(data, dict) or data.get("kind") != "runproof-manifest":
            raise ValueError("not a RunProof manifest")
        if data.get("schema_version") != MANIFEST_SCHEMA_VERSION:
            raise ValueError(f"unsupported version (this release reads {MANIFEST_SCHEMA_VERSION})")
        variants = []
        raw_variants = data.get("variants")
        if not isinstance(raw_variants, dict) or not raw_variants:
            raise ValueError("variants must be a non-empty object")
        for label, item in raw_variants.items():
            settings = item.get("configuration") or {}
            if not isinstance(settings, dict):
                raise ValueError("configuration must be an object")
            seed = item.get("seed")
            if seed is not None and (isinstance(seed, bool) or not isinstance(seed, int)):
                raise ValueError("seed must be an integer")
            variants.append(
                (
                    clean_label(label, "variant"),
                    VariantManifest(
                        path=_file_name(item.get("path"), "variant path"),
                        sha256=_digest(item.get("sha256")),
                        model=None if item.get("model") is None else clean_label(item["model"], "model"),
                        seed=seed,
                        configuration=tuple(sorted((str(k), str(v)) for k, v in settings.items())),
                        intervention=None
                        if item.get("intervention") is None
                        else clean_label(item["intervention"], "intervention"),
                    ),
                )
            )
        prices = data.get("price_table") or {}
        return Manifest(
            dataset_version=clean_label(data.get("dataset_version"), "dataset_version"),
            oracle_version=clean_label(data.get("oracle_version"), "oracle_version"),
            intervention=clean_label(data.get("intervention"), "intervention"),
            changed_settings=tuple(str(x) for x in data.get("changed_settings") or ()),
            synthetic=data.get("synthetic") is True,
            variants=tuple(variants),
            price_path=None if not prices else _file_name(prices.get("path"), "price table path"),
            price_sha256=_digest(prices.get("sha256")) if prices else None,
        )
    except (ValueError, AttributeError, TypeError) as exc:
        raise DataError(f"invalid manifest: {exc}" if type(exc) is ValueError else "invalid manifest") from None


def compare_manifests(
    baseline: tuple[Manifest, str] | None, candidate: tuple[Manifest, str] | None
) -> tuple[list[str], list[str]]:
    """Return (blocking problems, confounders) for two (manifest, file name) pairs."""
    if baseline is None or candidate is None:
        return [], []
    problems: list[str] = []
    confounders: list[str] = []
    left, right = baseline[0], candidate[0]
    if left.dataset_version != right.dataset_version:
        problems.append("The manifests name different dataset versions.")
    if left.oracle_version != right.oracle_version:
        problems.append("The manifests name different oracle versions.")
    first, second = left.variant_for(baseline[1]), right.variant_for(candidate[1])
    if first is None or second is None:
        return problems, confounders
    declared = set(left.changed_settings) | set(right.changed_settings)
    a, b = dict(first[1].configuration), dict(second[1].configuration)
    a |= {"model": str(first[1].model), "seed": str(first[1].seed)}
    b |= {"model": str(second[1].model), "seed": str(second[1].seed)}
    for key in sorted(set(a) | set(b)):
        if a.get(key) != b.get(key) and key not in declared:
            confounders.append(f"The setting '{key}' differs but is not part of the declared intervention.")
    return problems, confounders
