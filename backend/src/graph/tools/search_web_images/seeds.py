"""Random starting points for the creative references.

The references must not follow the project: they are random associations meant to push the
person's imagination somewhere unexpected. Each kind has its own pool; one seed per kind is
drawn at random and the planner turns it into a precise, photographable subject.
"""

from backend.src.graph.tools.search_web_images.schemas import ImageCategory

BUILDINGS = (
    "lighthouse", "observatory", "covered market", "monastery", "boathouse", "greenhouse",
    "grain silo", "bathhouse", "railway station", "teahouse", "cave dwelling", "treehouse",
    "windmill", "fortress", "chapel", "caravanserai", "pagoda", "cooling tower", "stilt house",
    "opera house", "water tower", "bridge house", "lido pool", "mosque", "bunker",
    "cannery", "ice house", "schoolhouse", "hangar", "cathedral",
)  # fmt: skip

AREAS = (
    "salt flat", "terraced rice fields", "night market street", "slot canyon", "fishing harbour",
    "bamboo forest", "abandoned quarry", "inner courtyard", "floating village", "glacier cave",
    "mangrove", "hillside favela", "old town alley", "desert oasis", "volcanic crater",
    "tidal flat", "hanging gardens", "underground metro hall", "rooftop city", "fjord village",
    "cemetery garden", "vineyard slope", "railway yard", "stepwell", "lava field",
    "city square at dusk", "reed lake", "mountain pass", "botanical garden", "ship graveyard",
)  # fmt: skip

CONCEPTS = (
    "tide", "murmuration of starlings", "origami", "coral reef", "hand loom weaving",
    "bioluminescence", "kaleidoscope", "ant colony", "lightning storm", "paper lanterns",
    "spider web with dew", "soap bubbles", "mycelium network", "dry stone wall", "kintsugi",
    "tree rings", "beehive honeycomb", "sand dunes ripples", "stained glass light",
    "shadow play", "river delta from above", "ice crystals", "folded rock strata",
    "pottery kiln fire", "fog in a forest", "shoal of fish", "basket weaving", "northern lights",
    "clockwork mechanism", "rope knots",
)  # fmt: skip

POOLS: dict[ImageCategory, tuple[str, ...]] = {
    ImageCategory.BUILDING: BUILDINGS,
    ImageCategory.AREA: AREAS,
    ImageCategory.CONCEPT: CONCEPTS,
}
