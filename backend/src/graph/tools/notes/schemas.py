from dataclasses import dataclass
from typing import Annotated

from langchain_core.tools import InjectedToolCallId
from langgraph.prebuilt import InjectedState
from pydantic import BaseModel, Field


@dataclass(frozen=True)
class DeferredNote:
    """Something the user said that only matters in a later step."""

    id: int
    step: int  # number of the step that will deal with it
    content: str
    asked: bool = False  # True once that step asked whether it still applies


class NoteInput(BaseModel):
    """One remark to keep for a later step."""

    step: int = Field(
        ge=2,
        le=4,
        description="Step it belongs to: 2 concept, 3 spatial organization, 4 details",
    )
    content: str = Field(min_length=1, description="The remark, short, in the user's language")


class UpdateNotesInput(BaseModel):
    """Arguments of the `update_notes` tool."""

    add: list[NoteInput] | None = Field(default=None, description="New notes to keep")
    remove: list[int] | None = Field(
        default=None, description="Ids of the notes that are dealt with or no longer apply"
    )
    # Injected by the graph, hidden from the model.
    state: Annotated[dict, InjectedState]
    tool_call_id: Annotated[str, InjectedToolCallId]
