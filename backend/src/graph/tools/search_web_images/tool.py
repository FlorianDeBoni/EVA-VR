import base64

from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.types import Command

from backend.services.conceptDesignService import get_concept_design_service
from backend.src.graph.tools.concept_design.schemas import ConceptDesign, ReferenceImage
from backend.src.graph.tools.search_web_images.finder import get_web_image_finder_service
from backend.src.graph.tools.search_web_images.schemas import SearchWebImagesInput

# Reference images found and shown to the user.
REFERENCE_COUNT = 3


def _result(tool_call_id: str, text: str, concept: ConceptDesign | None = None) -> Command:
    """Answer the model, and refresh the graph state's concept design when it changed."""
    update: dict = {"messages": [ToolMessage(content=text, tool_call_id=tool_call_id)]}
    if concept is not None:
        update["concept_design"] = concept
    return Command(update=update)


@tool("search_web_images", args_schema=SearchWebImagesInput)
def search_web_images(state: dict, tool_call_id: str) -> Command:
    """Show 3 random reference photos to spark associations: a building, an area, a concept.

    Takes no argument: the 3 subjects are drawn at random and deliberately unrelated to the
    project and to the user's answers, to widen creativity. Only real photographs (no
    AI-generated images) are kept, saved as 'Reference 1' to 'Reference 3'. The user sees them
    right away and you see them in your next message. Calling it again draws 3 new random
    subjects and replaces the previous references.
    """
    found = get_web_image_finder_service().download(REFERENCE_COUNT)
    images = [
        ReferenceImage(
            position=position,
            image_b64=base64.b64encode(item.data).decode(),
            mime_type=item.mime_type,
            title=item.ranked.hit.title,
            source_url=item.ranked.hit.image_url,
            page_url=item.ranked.hit.page_url,
        )
        for position, item in enumerate(found, start=1)
    ]

    if not images:
        return _result(
            tool_call_id,
            "No usable image found this time. Call the tool again to draw new random subjects.",
        )

    service = get_concept_design_service()
    service.replace_reference_images(state["session_id"], images)
    listing = "\n".join(
        f"Reference {i.position}: {i.title or 'untitled'} (score {item.ranked.score:.2f}, "
        f"{item.ranked.reason})"
        + (f" [{item.angle.category}: {item.angle.label}]" if item.angle else "")
        for i, item in zip(images, found, strict=True)
    )
    return _result(
        tool_call_id,
        f"Found {len(images)} reference images, now shown to the user:\n{listing}",
        service.get_concept_design(state["session_id"]),
    )
