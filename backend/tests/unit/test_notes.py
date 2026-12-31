from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from backend.services import notesService as service_module
from backend.services.errors import SessionNotFoundError
from backend.services.notesService import NotesService
from backend.src.graph.steps import Step
from backend.src.graph.subgraphs.spatial_design.graph import SpatialDesignGraph
from backend.src.graph.tools.concept_design.schemas import ConceptDesign
from backend.src.graph.tools.gather_information.schemas import InformationToGather
from backend.src.graph.tools.notes import context
from backend.src.graph.tools.notes import tool as tools
from backend.src.graph.tools.notes.schemas import DeferredNote
from backend.src.graph.tools.spatial_design.schemas import SpatialDesign
from backend.tests.unit.fakes import FakeConceptService, FakeNotesService

POUFS = DeferredNote(id=1, step=4, content="poufs")
ZONE = DeferredNote(id=2, step=3, content="a quiet corner")


@pytest.fixture
def notes_service(monkeypatch):
    service = FakeNotesService()
    monkeypatch.setattr(tools, "get_notes_service", lambda: service)
    monkeypatch.setattr(context, "get_notes_service", lambda: service)
    return service


def _state(notes=(), validated_steps=0):
    """A session whose first `validated_steps` steps are done."""
    return {
        "messages": [HumanMessage("hello")],
        "session_id": uuid4(),
        "information": InformationToGather(
            "architects", 5, "brainstorm", "ideas", [], validated_steps >= 1
        ),
        "concept_design": ConceptDesign(3, 1, validated_steps >= 2),
        "spatial_design": SpatialDesign([], [], validated_steps >= 3),
        "deferred_notes": list(notes),
    }


# ---- tool


def test_a_remark_about_a_later_step_is_saved(notes_service):
    command = tools.update_notes.func(
        state=_state(), tool_call_id="c1", add=[{"step": 4, "content": " poufs "}]
    )

    assert command.update["deferred_notes"] == [POUFS]
    assert notes_service.saved == [[POUFS]]
    assert "Noted for later: poufs." in command.update["messages"][0].content


def test_the_current_step_and_duplicates_are_not_noted(notes_service):
    state = _state([POUFS], validated_steps=2)

    command = tools.update_notes.func(
        state=state,
        tool_call_id="c1",
        add=[{"step": 3, "content": "two rooms"}, {"step": 4, "content": "poufs"}],
    )

    assert notes_service.saved == []
    assert "deferred_notes" not in command.update
    assert "two rooms" in command.update["messages"][0].content


def test_notes_are_removed_by_id(notes_service):
    command = tools.update_notes.func(state=_state([POUFS, ZONE]), tool_call_id="c1", remove=[1])

    assert command.update["deferred_notes"] == [ZONE]
    assert "Removed: poufs." in command.update["messages"][0].content


def test_a_call_without_changes_saves_nothing(notes_service):
    command = tools.update_notes.func(state=_state(), tool_call_id="c1")

    assert notes_service.saved == []
    assert command.update["messages"][0].content == "Nothing to change."


# ---- prompt block


def test_without_notes_the_prompt_block_is_empty(notes_service):
    for step in Step:
        assert context.render_notes(_state(), step) == ""
        assert context.mark_asked(_state(), step, AIMessage(content="hi")) == {}
    assert notes_service.saved == []


def test_a_note_is_only_listed_until_its_step_starts():
    block = context.render_notes(_state([POUFS]), Step.CONCEPT_DESIGN)

    assert "Already noted for later steps" in block
    assert "ask first" not in block


@pytest.mark.parametrize(
    ("step", "opening"),
    [
        (Step.CONCEPT_DESIGN, "reference images"),
        (Step.SPATIAL_DESIGN, "no draft and no picture yet"),
        (Step.DETAILED_DESIGN, "no draft and no picture yet"),
    ],
)
def test_the_step_of_a_note_asks_about_it_first(step, opening):
    note = DeferredNote(id=1, step=step.value, content="poufs")

    block = context.render_notes(_state([note]), step)

    assert "ask first" in block
    assert "poufs" in block
    assert opening in block


def test_a_note_counts_as_asked_once_the_agent_answered(notes_service):
    state = _state([POUFS, ZONE])
    tool_call = AIMessage(content="", tool_calls=[{"name": "x", "args": {}, "id": "c1"}])

    assert context.mark_asked(state, Step.DETAILED_DESIGN, tool_call) == {}
    update = context.mark_asked(state, Step.DETAILED_DESIGN, AIMessage(content="Still poufs?"))

    assert [(n.id, n.asked) for n in update["deferred_notes"]] == [(1, True), (2, False)]
    assert notes_service.saved == [update["deferred_notes"]]
    block = context.render_notes({**state, **update}, Step.DETAILED_DESIGN)
    assert "already asked" in block
    assert "ask first" not in block


# ---- in a step's graph


class FakeLLM:
    def __init__(self, *responses):
        self._responses = list(responses)

    def bind_tools(self, tools, **kwargs):
        return self

    def invoke(self, messages):
        return self._responses.pop(0)


class FakePrompts:
    def get(self, name, **variables):
        self.variables = variables
        return name


def _run_spatial(notes):
    prompts = FakePrompts()
    graph = SpatialDesignGraph(
        llm=FakeLLM(AIMessage(content="question")),
        prompt_service=prompts,
        concept_service=FakeConceptService(),
    ).graph
    state = _state(notes, validated_steps=2)
    state["spatial_design"] = SpatialDesign([], [], False)
    return graph.invoke(state), prompts.variables


def test_a_step_with_notes_asks_before_drafting(notes_service):
    result, variables = _run_spatial([ZONE])

    assert "a quiet corner" in variables["notes"]
    assert "ask about the noted remarks first" in variables["status"]
    assert result["deferred_notes"][0].asked is True


def test_a_step_without_notes_runs_as_usual(notes_service):
    _, variables = _run_spatial([])

    assert variables["notes"] == ""
    assert "record a first draft now" in variables["status"]
    assert notes_service.saved == []


# ---- service


class FakeClient:
    def __init__(self, row):
        self.queries = []
        self._row = row

    @contextmanager
    def connection(self):
        def execute(sql, params):
            self.queries.append((sql, params))
            return SimpleNamespace(fetchone=lambda: self._row)

        yield SimpleNamespace(execute=execute)


def test_the_service_reads_and_writes_the_session_row():
    stored = {"id": 1, "step": 4, "content": "poufs", "asked": False}
    client = FakeClient({"deferred_notes": [stored], "id": "s"})
    service = NotesService(client=client)
    session_id = uuid4()

    assert service.get_notes(session_id) == [POUFS]
    service.save_notes(session_id, [POUFS])

    assert client.queries[1][1][0].obj == [stored]
    assert client.queries[1][1][1] == session_id


@pytest.mark.parametrize(
    "call", [lambda s: s.get_notes(uuid4()), lambda s: s.save_notes(uuid4(), [])]
)
def test_the_service_refuses_an_unknown_session(call):
    with pytest.raises(SessionNotFoundError):
        call(NotesService(client=FakeClient(None)))


def test_the_shared_service_is_cached_and_builds_its_client_from_env(monkeypatch):
    monkeypatch.setattr(service_module.DatabaseClient, "from_env", classmethod(lambda cls: "db"))
    service_module.get_notes_service.cache_clear()

    assert service_module.get_notes_service() is service_module.get_notes_service()
    assert service_module.get_notes_service().client == "db"
    service_module.get_notes_service.cache_clear()
