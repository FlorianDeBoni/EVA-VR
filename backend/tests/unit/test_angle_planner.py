from types import SimpleNamespace

from backend.src.graph.tools.search_web_images.angle_planner import AnglePlannerService
from backend.src.graph.tools.search_web_images.schemas import AnglePlan, SearchAngle


def _angle(label):
    return SearchAngle(label=label, search_terms=f"{label} x", category="interior", rationale="r")


class FakeLLM:
    def __init__(self, angles=None, error=None):
        self.angles, self.error, self.kwargs = angles, error, None
        self.beta = SimpleNamespace(
            chat=SimpleNamespace(completions=SimpleNamespace(parse=self._parse))
        )

    def _parse(self, **kwargs):
        self.kwargs = kwargs
        if self.error:
            raise self.error
        plan = AnglePlan(angles=self.angles)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=plan))])


def test_plan_asks_for_count_different_angles_and_truncates():
    llm = FakeLLM([_angle(x) for x in "abcd"])

    angles = AnglePlannerService(client=llm, model="m").plan("museum", "bright", 3)

    assert [a.label for a in angles] == ["a", "b", "c"]
    assert llm.kwargs["model"] == "m" and llm.kwargs["response_format"] is AnglePlan
    assert "3 search angles" in llm.kwargs["messages"][0]["content"]
    assert "museum" in llm.kwargs["messages"][1]["content"]


def test_plan_falls_back_to_the_brief_when_the_model_fails():
    angles = AnglePlannerService(client=FakeLLM(error=RuntimeError("boom")), model="m").plan(
        "museum", "", 3
    )

    assert len(angles) == 1 and angles[0].search_terms == "museum" and angles[0].category is None
