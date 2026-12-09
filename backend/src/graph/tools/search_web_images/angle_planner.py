from functools import lru_cache

from openai import OpenAI

from backend.infra.AIClient import AIClient
from backend.src.graph.tools.search_web_images.schemas import AnglePlan, SearchAngle
from backend.src.settings.envManager import EnvKeyName, EnvManager
from backend.src.settings.LogManager import LogManager

SYSTEM_PROMPT = """You help architects and designers find inspiring reference photographs.
Given a design brief, propose {count} search angles for a web image search. The angles must be
RADICALLY different from one another, so that the {count} resulting photos widen the designer's
creativity instead of showing the same thing three times.

Make them differ on as many axes as possible: building type or program, era or style, culture and
geography, materials, scale, light and mood, and category (building / interior / installation).
Each angle must still answer the brief; a reference may reinterpret it laterally (another
typology, another culture, a nature or craft analogy) but never ignore it.

For each angle give concrete, photo-friendly search keywords (3-6 words, real places, styles or
materials) and never add 'AI', 'render', 'concept art' or 'illustration': we want real photographs
of real places."""


class AnglePlannerService:
    """Turns one brief into several deliberately different image-search directions.

        planner = get_angle_planner_service()
        angles = planner.plan("calm meditation space", "natural light", 3)

    Uses the GPT_COMPLETION_MODEL of .env.backend unless a model is passed.
    If the model fails, it falls back to one angle that is the brief itself.
    """

    def __init__(self, client: OpenAI | None = None, model: str | None = None) -> None:
        self._client = client
        self._model = model
        self.logger = LogManager.get_logger(__name__)

    @property
    def client(self) -> OpenAI:
        if self._client is None:
            self._client = AIClient.from_env().get_client()
        return self._client

    @property
    def model(self) -> str:
        return self._model or EnvManager.get_env_variable(EnvKeyName.KEY_GPT_COMPLETION_MODEL)

    def plan(self, query: str, criteria: str, count: int) -> list[SearchAngle]:
        """Return up to `count` distinct angles for the brief (never an empty list)."""
        try:
            resp = self.client.beta.chat.completions.parse(
                model=self.model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT.format(count=count)},
                    {
                        "role": "user",
                        "content": (
                            f"Brief: {query}\nWhat a good image looks like: {criteria or 'any'}"
                        ),
                    },
                ],
                response_format=AnglePlan,
            )
            angles = resp.choices[0].message.parsed.angles[:count]
        except Exception:  # noqa: BLE001 - search must still work without the planner
            self.logger.warning("Angle planning failed, using the brief as is", exc_info=True)
            angles = []
        return angles or [
            SearchAngle(
                label=query,
                search_terms=query,
                rationale="The brief itself.",
            )
        ]


@lru_cache(maxsize=1)
def get_angle_planner_service() -> AnglePlannerService:
    """Shared default service instance."""
    return AnglePlannerService()
