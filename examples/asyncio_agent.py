"""Concurrent asyncio tasks. Each task records its own run, and gathered tool calls stay inside it.

python examples/asyncio_agent.py
runproof report --project asyncio-example
"""

import asyncio

from runproof import RunProof, current_run


async def fetch(source: str, order_id: str) -> str:
    with current_run().tool(f"fetch_{source}", read_only=True, operation_key=order_id):
        await asyncio.sleep(0.01)
        return f"{source}:{order_id}"


async def answer(client: RunProof, case_id: str, order_id: str) -> str:
    with client.run(name="answer", case_id=case_id) as run:
        parts = await asyncio.gather(fetch("orders", order_id), fetch("carrier", order_id))
        run.evaluate(passed=parts == [f"orders:{order_id}", f"carrier:{order_id}"])
        return " ".join(parts)


async def main() -> None:
    with RunProof(project="asyncio-example") as client:
        cases = {"case-001": "A1", "case-002": "B2", "case-003": "C3"}
        for line in await asyncio.gather(*(answer(client, c, o) for c, o in cases.items())):
            print(line)


if __name__ == "__main__":
    asyncio.run(main())
