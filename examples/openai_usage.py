"""Copy token usage from an OpenAI response. Runs offline with a synthetic response.

python -m pip install "PATH_TO_RUNPROOF[openai]"
python examples/openai_usage.py
runproof report --project openai-example

In a real application, replace ``synthetic_response()`` with your own call, for example
``openai.OpenAI().responses.create(model=..., input=...)``. RunProof never makes the request for you.
"""

from openai.types.responses import ResponseUsage

from runproof import RunProof
from runproof.adapters.openai import record_usage


class SyntheticResponse:
    """The two fields this example needs from a Responses API result."""

    output_text = "Your order was delivered."
    usage = ResponseUsage.model_validate(
        {
            "input_tokens": 120,
            "output_tokens": 9,
            "total_tokens": 129,
            "input_tokens_details": {"cached_tokens": 64, "cache_write_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        }
    )


def synthetic_response() -> SyntheticResponse:
    return SyntheticResponse()


if __name__ == "__main__":
    with RunProof(project="openai-example") as client, client.run(case_id="case-001") as run:
        with run.model("example-model", provider="openai") as call:
            response = synthetic_response()
            found = record_usage(call, response)
        run.evaluate(passed="delivered" in response.output_text)
    print("input", found.input_tokens, "cached", found.cached_input_tokens, "output", found.output_tokens)
    print("not reported by the provider:", ", ".join(found.missing) or "nothing")
