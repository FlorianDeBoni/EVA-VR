"""Helpers to put calls made with the OpenAI SDK in the Langfuse traces.

The agents' calls (ChatOpenAI) are traced by the LangGraph callback handler, see
`TracingService`. The calls made with the OpenAI SDK itself (embeddings, images, the structured
outputs of the image search) are not, so they are wrapped here. `langfuse.openai` is not used:
it patches the SDK for the whole process, so every ChatOpenAI call would be traced twice and
its cost counted twice.

Inside a traced run, a generation nests under the tool that makes it. Outside one (the
ingestion script), it is a trace of its own. With tracing off, everything here does nothing.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, Literal

from langfuse import get_client


@contextmanager
def generation(
    name: str,
    *,
    model: str,
    input: Any = None,
    kind: Literal["generation", "embedding"] = "generation",
    metadata: dict | None = None,
) -> Iterator[Any]:
    """A Langfuse observation around one model call; fill it with `.update(...)`.

    with generation("embedding", model=m, kind="embedding") as span:
        response = client.embeddings.create(...)
        span.update(usage_details=usage_details(response.usage))
    """
    with get_client().start_as_current_observation(
        as_type=kind, name=name, model=model, input=input, metadata=metadata
    ) as span:
        yield span


def usage_details(usage: Any) -> dict[str, int]:
    """The token counts of an OpenAI `usage` object, as Langfuse names them (`input`, `output`).

    Chat and embeddings say `prompt_tokens` / `completion_tokens`, images say `input_tokens` /
    `output_tokens`. A response without usage gives an empty dict.
    """
    if usage is None:
        return {}
    details = {}
    for key, names in (
        ("input", ("prompt_tokens", "input_tokens")),
        ("output", ("completion_tokens", "output_tokens")),
    ):
        for name in names:
            value = getattr(usage, name, None)
            if isinstance(value, int):
                details[key] = value
                break
    return details
