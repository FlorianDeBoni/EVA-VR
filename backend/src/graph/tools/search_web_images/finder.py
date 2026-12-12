from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from urllib.parse import urlparse

from backend.src.graph.tools.search_web_images.angle_planner import (
    AnglePlannerService,
    get_angle_planner_service,
)
from backend.src.graph.tools.search_web_images.image_fetcher import (
    ImageFetcherService,
    get_image_fetcher_service,
)
from backend.src.graph.tools.search_web_images.image_ranker import (
    ImageRankerService,
    get_image_ranker_service,
)
from backend.src.graph.tools.search_web_images.schemas import (
    DownloadedImage,
    RankedImage,
    SearchAngle,
)
from backend.src.graph.tools.search_web_images.search_web import (
    ImageSearchService,
    get_image_search_service,
)


class WebImageFinderService:
    """Search, rank and (optionally) download web images: the one entry point for the tools.

        finder = get_web_image_finder_service()
        ranked = finder.search("modern museum", "interior view")   # URLs only
        files = finder.download(3)                                 # 3 random, unrelated files

    `search` finds candidates and has a vision model rank them (one query).
    `download` is the creative one: the planner draws `count` random, unrelated subjects (a
    building, an area, a concept) that do not depend on any project, each is searched and
    ranked on its own, and the best usable image of each is kept. Links that are dead, not
    images or suspected to be AI-generated are skipped. If a subject comes back empty, the
    runners-up of the others fill the gap.
    The underlying services are created lazily; pass them to replace them (tests).
    """

    # Candidates ranked per image wanted, to absorb the downloads that fail.
    POOL_FACTOR = 3
    # Random references are ranked against this, not against a project.
    CRITERIA = "a genuine, sharp, striking photograph that clearly shows the subject"

    def __init__(
        self,
        search_service: ImageSearchService | None = None,
        ranker: ImageRankerService | None = None,
        fetcher: ImageFetcherService | None = None,
        planner: AnglePlannerService | None = None,
    ) -> None:
        self._planner = planner
        self._search_service = search_service
        self._ranker = ranker
        self._fetcher = fetcher

    @property
    def search_service(self) -> ImageSearchService:
        if self._search_service is None:
            self._search_service = get_image_search_service()
        return self._search_service

    @property
    def ranker(self) -> ImageRankerService:
        if self._ranker is None:
            self._ranker = get_image_ranker_service()
        return self._ranker

    @property
    def fetcher(self) -> ImageFetcherService:
        if self._fetcher is None:
            self._fetcher = get_image_fetcher_service()
        return self._fetcher

    @property
    def planner(self) -> AnglePlannerService:
        if self._planner is None:
            self._planner = get_angle_planner_service()
        return self._planner

    def search(self, query: str, criteria: str = "", top_k: int | None = None) -> list[RankedImage]:
        """Return the best web images for the query, best first (`top_k` defaults to the env)."""
        candidates = self.search_service.search(keywords=query.split())
        return self.ranker.rank(query, criteria, candidates, top_k=top_k)

    def rank_angle(
        self, angle: SearchAngle, criteria: str, top_k: int | None = None
    ) -> list[RankedImage]:
        """Return the best AI-free images for one angle, best first."""
        categories = [angle.category] if angle.category else None  # None: the architectural ones
        candidates = self.search_service.search(
            keywords=angle.search_terms.split(), categories=categories
        )
        return self.ranker.rank(f"{angle.label}: {angle.search_terms}", criteria, candidates, top_k)

    @staticmethod
    def _host(ranked: RankedImage) -> str:
        return urlparse(ranked.hit.page_url or ranked.hit.image_url).netloc.removeprefix("www.")

    def _fetch(self, ranked: RankedImage, angle: SearchAngle) -> DownloadedImage | None:
        image = self.fetcher.fetch(ranked.hit.image_url)
        if image is None:
            return None
        return DownloadedImage(ranked, image.data, image.mime_type, angle)

    def download(self, count: int = 3) -> list[DownloadedImage]:
        """Return up to `count` random, unrelated images, one per subject (fewer if unusable)."""
        criteria = self.CRITERIA
        angles = self.planner.plan(count)[:count]
        pool = self.POOL_FACTOR
        with ThreadPoolExecutor(max_workers=len(angles)) as executor:
            per_angle = list(executor.map(lambda a: self.rank_angle(a, criteria, pool), angles))

        chosen: list[DownloadedImage] = []
        seen_urls: set[str] = set()
        seen_hosts: set[str] = set()

        def take(angle: SearchAngle, ranked_list: list[RankedImage], strict: bool) -> bool:
            for ranked in ranked_list:
                if ranked.hit.image_url in seen_urls:
                    continue
                if strict and self._host(ranked) in seen_hosts:
                    continue
                item = self._fetch(ranked, angle)
                seen_urls.add(ranked.hit.image_url)
                if item is not None:
                    seen_hosts.add(self._host(ranked))
                    chosen.append(item)
                    return True
            return False

        # One image per angle first (that is what makes the set diverse)...
        for angle, ranked_list in zip(angles, per_angle, strict=True):
            take(angle, ranked_list, strict=True)
        # ...then the runners-up of any angle fill the gaps, on a new site first.
        for strict in (True, False):
            progress = True
            while progress and len(chosen) < count:
                progress = False
                for angle, ranked_list in zip(angles, per_angle, strict=True):
                    if len(chosen) < count and take(angle, ranked_list, strict=strict):
                        progress = True
        return chosen[:count]


@lru_cache(maxsize=1)
def get_web_image_finder_service() -> WebImageFinderService:
    """Shared default service instance."""
    return WebImageFinderService()
