"""A small shipping-quote agent with three versions. It runs offline with a scripted model.

python app.py baseline     looks up each parcel twice
python app.py candidate    looks up each parcel once
python app.py shortcut     even cheaper, but keeps lookups between customers and quotes wrong prices

Each command records .runproof/shipping-<version>.jsonl. Token counts are simulated word counts.
"""

import json
import sys
from pathlib import Path

from runproof import RunProof, RunProofConfig, current_run

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
VERSIONS = ("baseline", "candidate", "shortcut")


def find_parcel(case: dict) -> dict:
    """The agent's only tool. Parcel numbers are unique per customer, not globally."""
    with current_run().tool("find_parcel", read_only=True, operation_key=(case["customer"], case["parcel"])):
        return {"weight_kg": case["weight_kg"], "zone": case["zone"]}


def scripted_model(prompt: str, parcel: dict) -> str:
    """Stand-in for a model that follows the price rule in the prompt."""
    return f"{5 + 2 * parcel['weight_kg'] * parcel['zone']} EUR"


def quote(case: dict, version: str, shared: dict) -> str:
    if version == "baseline":
        find_parcel(case)
        parcel = find_parcel(case)
    elif version == "candidate":
        parcel = find_parcel(case)
    else:
        if case["parcel"] not in shared:  # bug: the key leaves out the customer
            shared[case["parcel"]] = find_parcel(case)
        parcel = shared[case["parcel"]]
    record = f"parcel {case['parcel']} weight {parcel['weight_kg']} zone {parcel['zone']}"
    copies = 2 if version == "baseline" else 1
    prompt = " ".join(["Price is 5 plus 2 times weight times zone.", *[record] * copies])
    with current_run().model("scripted-model", operation="write_quote") as call:
        answer = scripted_model(prompt, parcel)
        call.usage(input_tokens=len(prompt.split()), output_tokens=len(answer.split()), source="synthetic")
    return answer


def write_manifest(folder: Path) -> None:
    """Describe the trace files, so that every later comparison finds the price table by itself."""
    folder.mkdir(exist_ok=True)
    (folder / "prices.json").write_bytes((HERE / "prices.json").read_bytes())
    variants = {v: {"path": f"shipping-{v}.jsonl", "model": "scripted-model"} for v in VERSIONS}
    variants["shortcut"]["intervention"] = "Keep parcel lookups between customers"
    manifest = {
        "schema_version": "1.0", "kind": "runproof-manifest", "synthetic": True, "dataset_version": "quotes-v1",
        "oracle_version": "price-list-v1", "intervention": "Look up each parcel once and send its record once",
        "changed_settings": [], "price_table": {"path": "prices.json"}, "variants": variants,
    }  # fmt: skip
    (folder / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")


def main(version: str) -> None:
    write_manifest(Path(".runproof"))
    path = Path(".runproof") / f"shipping-{version}.jsonl"
    path.unlink(missing_ok=True)  # one file per version and run of this script
    config = RunProofConfig(project="shipping", path=path, synthetic=True)
    shared: dict = {}
    passed = 0
    with RunProof(config=config) as client:
        for case in CASES:
            with client.run(name="quote", case_id=case["case_id"], variant=version) as run:
                correct = quote(case, version, shared) == case["expected"]
                run.evaluate(passed=correct, evaluator="price-list")
            passed += correct
    print(f"{version}: {passed} of {len(CASES)} quotes correct, traces in {path.as_posix()}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in VERSIONS:
        sys.exit(f"usage: python app.py {{{','.join(VERSIONS)}}}")
    main(sys.argv[1])
