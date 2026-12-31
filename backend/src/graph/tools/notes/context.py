"""What the agents are told about the notes, and when a note counts as asked.

With no note, `render_notes` is empty and `mark_asked` does nothing: the step runs as if
notes did not exist.
"""

from dataclasses import replace

from langchain_core.messages import AIMessage

from backend.services.notesService import get_notes_service
from backend.src.graph.state import GraphState
from backend.src.graph.steps import Step
from backend.src.graph.tools.notes.schemas import DeferredNote

_STEP_NAMES = {2: "concept design", 3: "spatial organization", 4: "details"}

_AFTER_ANSWER = (
    "call `update_notes` to remove all these notes (confirmed or not), then use only what "
    "they confirmed."
)

# How each step opens when something was noted for it.
_OPENINGS = {
    Step.CONCEPT_DESIGN: (
        "Open the step as usual (search and present the reference images), but your only "
        "question is whether these notes still apply: do not ask about the references yet. "
        f"Once they answer, {_AFTER_ANSWER} Then ask about the references."
    ),
    Step.SPATIAL_DESIGN: (
        "Before anything else: no research, no draft and no picture yet. Thank them in one "
        "sentence for validating the previous step, say in one sentence what this one is "
        "about, and ask whether these notes still apply. Once they answer, "
        f"{_AFTER_ANSWER} Then make your first draft and its picture, without thanking again."
    ),
}
_OPENINGS[Step.DETAILED_DESIGN] = _OPENINGS[Step.SPATIAL_DESIGN]


def _lines(notes: list[DeferredNote]) -> str:
    return "\n".join(f"- id {note.id}: {note.content}" for note in notes)


def notes_to_ask(state: GraphState, step: Step) -> list[DeferredNote]:
    """The notes of `step` the user was not asked about yet."""
    return [n for n in state.get("deferred_notes", []) if n.step == step and not n.asked]


def render_notes(state: GraphState, step: Step) -> str:
    """The `{{notes}}` block of the prompt of `step`: empty when there is no note."""
    notes = state.get("deferred_notes", [])
    blocks = []

    to_ask = notes_to_ask(state, step)
    if to_ask:
        blocks.append(
            "# Noted earlier for this step: ask first\n\n"
            f"{_lines(to_ask)}\n\n"
            f"{_OPENINGS[step]} Ask about all of them in one short question, do not apply any "
            "before the answer, and never take a yes to this question as a validation. This "
            "comes before the usual opening described below."
        )

    asked = [n for n in notes if n.step == step and n.asked]
    if asked:
        blocks.append(
            "# Noted earlier for this step: already asked\n\n"
            f"{_lines(asked)}\n\n"
            f"Do not ask again. If the person has answered, {_AFTER_ANSWER}"
        )

    later = [n for n in notes if n.step > step]
    if later:
        lines = "\n".join(
            f"- id {n.id} (step {n.step}, {_STEP_NAMES[n.step]}): {n.content}" for n in later
        )
        blocks.append(
            "# Already noted for later steps\n\n"
            f"{lines}\n\n"
            "Do not apply them now and do not note them again. If the person takes one back "
            "or changes it, update the notes."
        )

    return "\n\n".join(blocks)


def mark_asked(state: GraphState, step: Step, response: AIMessage) -> dict:
    """The state update once the agent has answered the user: its pending notes were asked."""
    pending = notes_to_ask(state, step)
    if not pending or response.tool_calls:
        return {}
    notes = [replace(n, asked=True) if n in pending else n for n in state["deferred_notes"]]
    get_notes_service().save_notes(state["session_id"], notes)
    return {"deferred_notes": notes}
