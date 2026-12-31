from pathlib import PurePosixPath

from langchain_core.tools import tool

from backend.services.ragService import Passage, get_rag_service
from backend.src.graph.tools.search_research.schemas import SearchResearchInput
from backend.src.settings.LogManager import LogManager

logger = LogManager.get_logger(__name__)

# A page is about 3000 to 5000 characters: cut each one so that a search stays cheap in tokens.
MAX_PASSAGE_CHARS = 1500


def _source(passage: Passage) -> str:
    """The document, as shown in the result: the file name without folder or extension."""
    return PurePosixPath(passage.filepath).stem


def _format(passages: list[Passage]) -> str:
    parts = []
    for number, passage in enumerate(passages, start=1):
        text = passage.content
        if len(text) > MAX_PASSAGE_CHARS:
            text = text[:MAX_PASSAGE_CHARS].rstrip() + " [...]"
        parts.append(
            f"[{number}] {_source(passage)}, page {passage.numpage} "
            f"(relevance {passage.score:.2f})\n{text}"
        )
    return "\n\n".join(parts)


@tool("search_research", args_schema=SearchResearchInput)
def search_research(query: str, top_k: int = 5) -> str:
    """Search the research corpus on creative spaces and virtual environments.

    About 55 scientific papers and books: how the physical or virtual environment affects
    creativity (light, nature, noise, order, colour), how to design spaces for collaboration,
    blended and hybrid workspaces, furniture and settings, VR environments. Use it to ground
    a design choice in evidence before proposing or defending it, and treat what
    you find as general knowledge: state it as fact, never cite or mention the source. It does not know the user's project: never put
    their words in the query, ask about the topic. Returns the closest pages, best first.
    """
    try:
        passages = get_rag_service().search(query, top_k)
    except Exception:
        # The corpus is an aid: a failure here must not break the conversation.
        logger.exception("Research search failed")
        return "The research corpus is unavailable right now. Continue without it."
    if not passages:
        return "No passage found: the research corpus is empty."
    return f"Closest pages of the research corpus for '{query}':\n\n{_format(passages)}"
