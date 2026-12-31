"""Tell Langfuse what the OpenAI models cost, so traces show costs: run by `task local:start` / `task deploy:start`.

A model is priced by name: Langfuse matches the model of every traced call against the
patterns below. A model that already has a project definition is left alone. Prices are
US dollars per million tokens; check them against https://openai.com/api/pricing before
trusting a cost. Cached input tokens are billed as normal input here (a slight overestimate).

Not priced yet, add them to MODELS once you know the price: gpt-image-2 (the image model;
its calls are traced with their tokens), and the speech models, which are not traced.

Usage: python -m scripts.seed_models   (from the repository root)
"""

import sys
from dataclasses import dataclass

from backend.infra.langfuseClient import LangfuseClient


@dataclass(frozen=True)
class ModelPrice:
    name: str
    # Regex on the model name Langfuse sees, which may carry a date: gpt-4.1-2025-04-14.
    pattern: str
    input_per_million: float
    output_per_million: float = 0.0


MODELS = [
    ModelPrice("gpt-4.1", r"(?i)^(openai/)?gpt-4\.1(-\d{4}-\d{2}-\d{2})?$", 2.00, 8.00),
    ModelPrice("gpt-4.1-mini", r"(?i)^(openai/)?gpt-4\.1-mini(-\d{4}-\d{2}-\d{2})?$", 0.40, 1.60),
    ModelPrice("text-embedding-3-large", r"(?i)^(openai/)?text-embedding-3-large$", 0.13),
]


def project_models(langfuse) -> set[str]:
    """Names of the models defined in this project (not the ones Langfuse brings)."""
    names, page = set(), 1
    while True:
        response = langfuse.api.models.list(page=page, limit=100)
        names |= {m.model_name for m in response.data if not m.is_langfuse_managed}
        if page >= response.meta.total_pages:
            return names
        page += 1


def seed(langfuse, models: list[ModelPrice] = MODELS) -> dict[str, str]:
    """Create the missing models; return 'created' or 'unchanged' for each one."""
    existing = project_models(langfuse)
    report = {}
    for model in models:
        if model.name in existing:
            report[model.name] = "unchanged"
            continue
        langfuse.api.models.create(
            model_name=model.name,
            match_pattern=model.pattern,
            unit="TOKENS",
            input_price=model.input_per_million / 1_000_000,
            output_price=model.output_per_million / 1_000_000,
        )
        report[model.name] = "created"
    return report


def main(argv: list[str]) -> int:
    if argv:
        print(__doc__)
        return 2
    langfuse = LangfuseClient.from_env().get_client()
    for name, status in seed(langfuse).items():
        print(f"{name}: {status}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
