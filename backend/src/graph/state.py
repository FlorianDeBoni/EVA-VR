from typing import Annotated, TypedDict
from uuid import UUID

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from backend.src.graph.tools.concept_design.schemas import ConceptDesign
from backend.src.graph.tools.detailed_design.schemas import DetailedDesign
from backend.src.graph.tools.gather_information.schemas import InformationToGather
from backend.src.graph.tools.notes.schemas import DeferredNote
from backend.src.graph.tools.spatial_design.schemas import SpatialDesign


class GraphState(TypedDict):
    """State shared by the main graph and every subgraph (same schema, no mapping)."""

    messages: Annotated[list[AnyMessage], add_messages]
    # Session whose row the tools update.
    session_id: UUID
    # What is known so far; kept in sync with the database by the tools.
    information: InformationToGather
    # Progress of the concept design step; kept in sync with the database by its tools.
    concept_design: ConceptDesign
    # The spatial design draft (and its validation); kept in sync with the database by its tools.
    spatial_design: SpatialDesign
    # The detailed design draft (and its validation); kept in sync with the database by its tools.
    detailed_design: DetailedDesign
    # What the user said about later steps; kept in sync with the database.
    deferred_notes: list[DeferredNote]
