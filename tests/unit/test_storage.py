"""Schema round trips, corrupt input and safe files."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from runproof import ConfigurationError, DataError, JsonlSink, MemorySink, RunProof, read_dataset
from runproof.domain.records import encode_run, run_from_dict, run_to_dict
from runproof.storage import reader
from runproof.storage.files import atomic_write

from ..conftest import ROOT, make_run, make_span

posix = pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
SCHEMA = ROOT / "src/runproof/schemas/trace-v1.schema.json"


def full_run():
    tool = make_span(read_only=True, operation=1, retry_group=2, attempt=3, status="error", error_class="TimeoutError")
    model = make_span("m", "model", provider="p", input_tokens=0, output_tokens=5, cached_input_tokens=0,
                      charge=__import__("decimal").Decimal("0.010"), charge_currency="USD", parent_id=tool.span_id)  # fmt: skip
    return make_run(repetition_id="r1", spans=(tool, model), synthetic=True)


def write(path, *lines):
    Path(path).write_bytes(b"".join(line if isinstance(line, bytes) else encode_run(line) for line in lines))


def test_round_trip_preserves_zero_and_unknown():
    run = full_run()
    again = run_from_dict(json.loads(encode_run(run)))
    assert again == run
    assert again.spans[1].model.input_tokens == 0 and again.spans[1].model.cache_write_tokens is None


def test_records_match_the_published_schema():
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text())
    jsonschema.Draft202012Validator.check_schema(schema)
    validator = jsonschema.Draft202012Validator(schema)
    validator.validate(run_to_dict(full_run()))
    validator.validate(run_to_dict(make_run(None, None, None)))
    validator.validate(json.loads((ROOT / "docs/examples/trace.json").read_text()))
    broken = run_to_dict(full_run()) | {"extra": 1}
    assert not validator.is_valid(broken)


def mutate(**changes):
    data = run_to_dict(full_run())
    for path, value in changes.items():
        target = data
        *parents, last = path.split("__")
        for p in parents:
            target = target[int(p)] if p.isdigit() else target[p]
        if value is KeyError:
            del target[last]
        else:
            target[last] = value
    return data


@pytest.mark.parametrize(
    "changes",
    [
        {"schema_version": "2.0"}, {"record_type": "x"}, {"run_id": "nope"}, {"run_id": KeyError}, {"duration_ns": -1},
        {"duration_ns": 1.5}, {"duration_ns": True}, {"status": "done"}, {"started_at": "2026-01-01T00:00:00"},
        {"started_at": 5}, {"started_at": "x"}, {"unknown_field": 1}, {"quality": {"passed": 1}}, {"quality": []},
        {"spans": {}}, {"spans__0__parent_id": "f" * 16}, {"spans__1__tool": {"read_only": True}},
        {"spans__1__model__charge": None}, {"spans__1__model__charge": "NaN"}, {"spans__1__model__usage_source": "x"},
        {"spans__0__error_class": "has spaces"}, {"case_id": "a\nb"}, {"case_id": "x" * 201}, {"project": ""},
        {"truncated": 0}, {"spans__0__tool__operation": -1},
    ],
)  # fmt: skip
def test_invalid_records_are_rejected_without_echoing_data(changes):
    with pytest.raises(DataError) as caught:
        run_from_dict(mutate(**changes))
    assert "has spaces" not in str(caught.value) and caught.value.__cause__ is None


def test_duplicate_span_ids_are_rejected():
    data = run_to_dict(full_run())
    data["spans"][1]["span_id"] = data["spans"][0]["span_id"]
    with pytest.raises(DataError, match="unique"):
        run_from_dict(data)
    with pytest.raises(DataError):
        run_from_dict([])


def test_problems_are_reported_by_line_number_only():
    good, other = make_run("a"), make_run("b")
    write("t.jsonl", good, b'{"CANARY": 1}\n', b"\n", b"not json CANARY\n", good, b'{"a": NaN}\n', b'{"a":1,"a":2}\n',
          b"\xff\n", other, encode_run(make_run("c"))[:-20])  # fmt: skip
    data = read_dataset("t.jsonl")
    assert [r.case_id for r in data.runs] == ["a", "b"]
    assert [(i.line, i.code) for i in data.issues] == [
        (2, "invalid_record"), (4, "invalid_json"), (5, "duplicate_run_id"), (6, "invalid_json"), (7, "invalid_json"),
        (8, "invalid_json"), (10, "partial_trailing_line"),
    ]  # fmt: skip
    assert "CANARY" not in repr(data.issues)
    with pytest.raises(DataError, match="line 2") as caught:
        read_dataset("t.jsonl", strict=True)
    assert "CANARY" not in str(caught.value)


def test_limits(monkeypatch):
    write("t.jsonl", make_run("a"), make_run("b"), make_run("c"))
    monkeypatch.setattr(reader, "MAX_RUNS", 2)
    with pytest.raises(DataError, match="more than 2 runs"):
        read_dataset("t.jsonl")
    monkeypatch.setattr(reader, "MAX_RUNS", 10)
    long = make_run("long", spans=[make_span("x" * 200) for _ in range(20)])
    write("t.jsonl", make_run("a"), long, make_run("b"))
    monkeypatch.setattr(reader, "MAX_LINE_BYTES", 2_000)
    data = read_dataset("t.jsonl")
    assert [r.case_id for r in data.runs] == ["a", "b"] and data.issues[0].code == "oversized_record"
    with pytest.raises(DataError, match="limit"):
        reader.open_regular(Path("t.jsonl"), 10)


def test_unusable_paths():
    with pytest.raises(DataError, match="not found"):
        read_dataset("missing.jsonl")
    Path("empty").mkdir()
    with pytest.raises(DataError, match="no .jsonl"):
        read_dataset("empty")
    with pytest.raises(DataError):
        reader.open_regular(Path("empty"))


@posix
def test_symbolic_links_and_special_files_are_refused():
    write("real.jsonl", make_run())
    os.symlink("real.jsonl", "link.jsonl")
    with pytest.raises(DataError, match="symbolic"):
        read_dataset("link.jsonl")
    os.mkfifo("pipe.jsonl")
    with pytest.raises(DataError, match="regular"):
        read_dataset("pipe.jsonl")
    before = Path("real.jsonl").read_bytes()
    with pytest.raises(OSError, match="symbolic"):
        JsonlSink(Path("link.jsonl")).write(make_run())
    with pytest.raises(ConfigurationError, match="symbolic"):
        atomic_write(Path("link.jsonl"), b"x")
    with pytest.raises(OSError):
        JsonlSink(Path("/dev/null")).write(make_run())
    assert Path("real.jsonl").read_bytes() == before


@posix
def test_files_are_private_and_ignored_by_git():
    with RunProof("support") as client, client.run():
        pass
    assert stat.S_IMODE(os.stat(".runproof").st_mode) == 0o700
    assert stat.S_IMODE(os.stat(".runproof/support.jsonl").st_mode) == 0o600
    assert "*" in Path(".runproof/.gitignore").read_text().splitlines()


def test_atomic_write_cleans_up_after_failure(monkeypatch):
    Path("out.txt").write_text("old")
    monkeypatch.setattr(os, "replace", lambda *a: (_ for _ in ()).throw(OSError("no")))
    with pytest.raises(OSError):
        atomic_write(Path("out.txt"), b"new")
    assert os.listdir(".") == ["out.txt"] and Path("out.txt").read_text() == "old"


def test_process_shards_and_later_chdir(tmp_path):
    client = RunProof("p", process_shards=True)
    with client.run(case_id="a"):
        pass
    os.chdir(tmp_path)
    with client.run(case_id="b"):
        pass
    client.flush()
    client.close()
    data = read_dataset(tmp_path / "work/.runproof/p.jsonl")
    assert len(data.runs) == 2 and ".shard-" in data.files[0].name


def test_memory_sink_is_bounded():
    sink = MemorySink(max_runs=2)
    for name in "abc":
        sink.write(make_run(name))
    assert [r.case_id for r in sink.runs] == ["b", "c"] and sink.discarded == 1
