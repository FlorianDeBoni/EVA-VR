import random
from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.infra.tracing import generation, usage_details
from backend.src.graph.tools.search_web_images.schemas import (
    AnglePlan,
    ImageCategory,
    SearchAngle,
)
from backend.src.graph.tools.search_web_images.seeds import POOLS
from backend.src.settings.envManager import EnvKeyName, EnvManager
from backend.src.settings.LogManager import LogManager

# What each slot means for the model.
KIND_HELP = {
    ImageCategory.BUILDING: "a BUILDING: one real, specific, striking building or interior",
    ImageCategory.AREA: "an AREA: one real place that is not a building (landscape, "
    "street, square, natural or urban site)",
    ImageCategory.CONCEPT: "a CONCEPT: a phenomenon, craft, material or idea shown "
    "in a real photograph (not a space)",
}

SYSTEM_PROMPT = """You feed a creativity workshop with random inspiration. You will be given \
{count} random seed words, one per slot (the kinds may repeat). For each slot, turn the seed into ONE precise subject \
that can be found as a real photograph on the web.

Rules:
- The subjects must have nothing in common: different worlds, scales, cultures, eras, \
materials and moods. Surprise the person.
- Take the seed as a starting point, then choose a specific, visually striking real example \
(a named place, a particular craft, a precise phenomenon), not the generic version.
- Ignore any project, room or workshop context: the references are deliberately unrelated to \
what the person asked. Do not try to make them fit.
- search_terms: 3 to 6 concrete, photo-friendly keywords. Never add 'AI', 'render', \
'concept art' or 'illustration': we want real photographs.
- Answer in slot order."""


class AnglePlannerService:
    """Draws random, unrelated inspiration subjects to use as web-image searches.

        planner = get_angle_planner_service()
        angles = planner.plan(3)  # random subjects, any mix of kinds

    The subjects never depend on the project: a seed word is drawn at random from the pools of
    all kinds (see seeds.py) and the model turns it into a precise, photographable subject. Uses the
    GPT_COMPLETION_MODEL of .env.backend unless a model is passed; pass `rng` to make the
    draw reproducible. If the model fails, the raw seeds are used as the search terms.
    """

    def __init__(
        self,
        client: OpenAI | None = None,
        model: str | None = None,
        rng: random.Random | None = None,
    ) -> None:
        self._client = client
        self._model = model
        self._rng = rng or random.SystemRandom()
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = AIClient.from_env().get_client()
        return self._client

    @property
    def model(self) -> str:
        return self._model or EnvManager.get_env_variable(EnvKeyName.KEY_GPT_COMPLETION_MODEL)

    def draw_seeds(self, count: int) -> list[tuple[ImageCategory, str]]:
        """Pick `count` distinct (kind, seed) slots at random from all the pools together.

        No fixed mix: the kinds come out of the draw, so a set can be three buildings or
        three concepts.
        """
        everything = [(kind, seed) for kind, seeds in POOLS.items() for seed in seeds]
        return self._rng.sample(everything, min(count, len(everything)))

    def plan(self, count: int = 3) -> list[SearchAngle]:
        """Return `count` random, unrelated subjects (never an empty list)."""
        slots = self.draw_seeds(count)
        listing = "\n".join(
            f"Slot {i}: {KIND_HELP[kind]}. Seed: {seed}" for i, (kind, seed) in enumerate(slots, 1)
        )
        try:
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT.format(count=count)},
                {"role": "user", "content": listing},
            ]
            with generation("angle-planner", model=self.model, input=messages) as span:
                resp = self.client.beta.chat.completions.parse(
                    model=self.model,
                    messages=messages,
                    response_format=AnglePlan,
                    temperature=1.0,
                )
                span.update(
                    output=resp.choices[0].message.parsed,
                    usage_details=usage_details(getattr(resp, "usage", None)),
                )
            planned = resp.choices[0].message.parsed.angles[:count]
        except Exception:  # noqa: BLE001 - search must still work without the planner
            self.logger.warning("Angle planning failed, using the raw seeds", exc_info=True)
            planned = []

        angles = [
            angle.model_copy(update={"category": kind})
            for angle, (kind, _) in zip(planned, slots, strict=False)
        ]
        for kind, seed in slots[len(angles) :]:
            angles.append(
                SearchAngle(label=seed, search_terms=seed, category=kind, rationale="Random seed.")
            )
        return angles


@lru_cache(maxsize=1)
def get_angle_planner_service() -> AnglePlannerService:
    """Shared default service instance."""
    return AnglePlannerService()
