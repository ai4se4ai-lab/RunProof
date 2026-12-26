"""Record LangGraph nodes as spans. Works with any framework that calls plain node functions."""

from __future__ import annotations

import functools
import importlib.util
import inspect
from collections.abc import Callable
from typing import Any, TypeVar, cast

from ..api import current_run
from ..errors import ConfigurationError

F = TypeVar("F", bound=Callable[..., Any])


def require_langgraph() -> None:
    """Fail with installation help when LangGraph is absent."""
    if importlib.util.find_spec("langgraph") is None:
        raise ConfigurationError("LangGraph is not installed. Install the 'langgraph' extra from your RunProof wheel")


def traced_node(name: str) -> Callable[[F], F]:
    """Wrap a node function. The span attaches to the run that is active around ``graph.invoke``.

    State passed to and returned from the node is never recorded.
    """

    def decorate(func: F) -> F:
        if inspect.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_node(*args: Any, **kwargs: Any) -> Any:
                with current_run().span(name):
                    return await func(*args, **kwargs)

            return cast("F", async_node)

        @functools.wraps(func)
        def node(*args: Any, **kwargs: Any) -> Any:
            with current_run().span(name):
                return func(*args, **kwargs)

        return cast("F", node)

    return decorate
