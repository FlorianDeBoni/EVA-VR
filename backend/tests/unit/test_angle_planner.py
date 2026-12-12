import random
from types import SimpleNamespace

from backend.src.graph.tools.search_web_images.angle_planner import AnglePlannerService
from backend.src.graph.tools.search_web_images.schemas import AnglePlan, ImageCategory, SearchAngle
from backend.src.graph.tools.search_web_images.seeds import AREAS, BUILDINGS, CONCEPTS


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


def _planner(llm, seed=0):
    return AnglePlannerService(client=llm, model="m", rng=random.Random(seed))


def test_plan_draws_random_seeds_from_all_pools_and_ignores_any_project():
    llm = FakeLLM([_angle(x) for x in "abc"])
    planner = _planner(llm)

    angles = planner.plan(3)

    assert [a.label for a in angles] == ["a", "b", "c"]
    # The kind follows the drawn seed, not the model; there is no fixed building/area/concept mix.
    assert all(isinstance(a.category, ImageCategory) for a in angles)
    user = llm.kwargs["messages"][1]["content"]
    assert user.count("Seed:") == 3
    assert llm.kwargs["response_format"] is AnglePlan and llm.kwargs["temperature"] == 1.0
    assert "Ignore any project" in llm.kwargs["messages"][0]["content"]


def test_kinds_are_not_predefined_and_seeds_are_distinct():
    kind_sets, seeds_seen = set(), set()
    for seed in range(40):
        slots = AnglePlannerService(client=None, model="m", rng=random.Random(seed)).draw_seeds(3)
        kind_sets.add(tuple(k for k, _ in slots))
        seeds_seen.update(s for _, s in slots)
        assert len({s for _, s in slots}) == 3
    assert len(kind_sets) > 1
    assert (ImageCategory.BUILDING,) * 3 in kind_sets or len(kind_sets) > 3


def test_two_draws_are_not_the_same():
    llm = FakeLLM([_angle(x) for x in "abc"])
    planner = AnglePlannerService(client=llm, model="m")  # real randomness

    draws = set()
    for _ in range(5):
        planner.plan(3)
        draws.add(llm.kwargs["messages"][1]["content"])

    assert len(draws) > 1


def test_plan_falls_back_to_the_raw_seeds_when_the_model_fails():
    angles = _planner(FakeLLM(error=RuntimeError("boom"))).plan(3)

    assert len(angles) == 3
    assert all(a.search_terms in BUILDINGS + AREAS + CONCEPTS for a in angles)


def test_plan_completes_missing_slots_with_seeds():
    angles = _planner(FakeLLM([_angle("a")])).plan(3)

    assert [a.label for a in angles][0] == "a" and len(angles) == 3
