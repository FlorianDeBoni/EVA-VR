from pydantic import BaseModel, Field


class SearchResearchInput(BaseModel):
    """Arguments of the `search_research` tool."""

    query: str = Field(
        min_length=1,
        description=(
            "One precise question or topic, in English (the corpus is in English), "
            "e.g. 'effect of natural daylight on divergent thinking in open offices'"
        ),
    )
    top_k: int = Field(default=5, ge=1, le=8, description="How many pages to return")
