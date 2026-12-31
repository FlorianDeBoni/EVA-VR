from langchain_core.messages import ToolMessage
from langchain_core.tools import tool
from langgraph.types import Command

from backend.services.notesService import get_notes_service
from backend.src.graph.steps import current_step
from backend.src.graph.tools.notes.schemas import DeferredNote, NoteInput, UpdateNotesInput


@tool("update_notes", args_schema=UpdateNotesInput)
def update_notes(
    state: dict,
    tool_call_id: str,
    add: list[NoteInput] | None = None,
    remove: list[int] | None = None,
) -> Command:
    """Keep what the user said about a later step, or drop notes.

    `add` a remark that only matters in a later step: it is not applied now, that step will
    ask whether it still applies. `remove` the notes the user has answered about, or that
    they took back. Both are saved right away.
    """
    step = current_step(state)
    current: list[DeferredNote] = state.get("deferred_notes", [])
    removed = [note for note in current if note.id in (remove or [])]
    notes = [note for note in current if note not in removed]

    added: list[str] = []
    refused: list[str] = []
    next_id = max((note.id for note in current), default=0) + 1
    for item in add or []:
        data = NoteInput.model_validate(item)
        content = data.content.strip()
        if data.step <= step:
            refused.append(content)
        elif not any(n.step == data.step and n.content == content for n in notes):
            notes.append(DeferredNote(id=next_id, step=data.step, content=content))
            added.append(content)
            next_id += 1

    parts = []
    if added:
        parts.append(f"Noted for later: {'; '.join(added)}.")
    if removed:
        parts.append(f"Removed: {'; '.join(note.content for note in removed)}.")
    if refused:
        parts.append(
            f"Not noted, it belongs to the current step or an earlier one: {'; '.join(refused)}."
        )

    text = " ".join(parts) or "Nothing to change."
    update: dict = {"messages": [ToolMessage(content=text, tool_call_id=tool_call_id)]}
    if notes != current:
        get_notes_service().save_notes(state["session_id"], notes)
        update["deferred_notes"] = notes
    return Command(update=update)
