from backend.src.graph.tools.generate_image.schemas import GeneratedImage
from backend.src.graph.tools.search_web_images import finder as module
from backend.src.graph.tools.search_web_images.finder import WebImageFinderService
from backend.src.graph.tools.search_web_images.schemas import (
    ImageCategory,
    ImageHit,
    RankedImage,
    SearchAngle,
)


def _ranked(n):
    hit = ImageHit(
        f"t{n}", f"https://img/{n}.jpg", "", f"https://page{n}.com/{n}", 800, 600, "interior", 1
    )
    return RankedImage(hit=hit, score=1 - int(str(n)[-1]) / 10, reason=f"r{n}")


class FakeSearch:
    def __init__(self):
        self.calls = []

    def search(self, keywords, categories=None):
        self.calls.append((keywords, categories))
        return ["candidate"]


class FakeRanker:
    """Ranks angle a's images as img/<a>0, img/<a>1... so each angle has its own pool."""

    def __init__(self):
        self.seen = []

    def rank(self, query, criteria, candidates, top_k=None):
        self.seen.append((query, criteria, candidates, top_k))
        tag = query.split(":")[0]
        return [_ranked(f"{tag}{n}") for n in range(top_k or 3)]


class FakeFetcher:
    def __init__(self, broken=()):
        self.broken = set(broken)
        self.fetched = []

    def fetch(self, url):
        self.fetched.append(url)
        return None if url in self.broken else GeneratedImage(url.encode(), "image/jpeg")


class FakePlanner:
    def __init__(self, labels=("a", "b", "c")):
        self.labels = labels
        self.seen = None

    def plan(self, query, criteria, count):
        self.seen = (query, criteria, count)
        return [
            SearchAngle(
                label=x, search_terms=f"{x} terms", category=ImageCategory.BUILDING, rationale="r"
            )
            for x in self.labels
        ]


def _finder(fetcher=None, planner=None, ranker=None):
    return WebImageFinderService(
        search_service=FakeSearch(),
        ranker=ranker or FakeRanker(),
        fetcher=fetcher or FakeFetcher(),
        planner=planner or FakePlanner(),
    )


def test_search_ranks_the_candidates_of_the_query():
    search, ranker = FakeSearch(), FakeRanker()
    finder = WebImageFinderService(search_service=search, ranker=ranker)

    result = finder.search("modern museum", "interior")

    assert search.calls == [(["modern", "museum"], None)]
    assert ranker.seen[0][:3] == ("modern museum", "interior", ["candidate"])
    assert len(result) == 3


def test_download_returns_one_image_per_angle_in_angle_order():
    planner, ranker = FakePlanner(), FakeRanker()
    finder = _finder(planner=planner, ranker=ranker)

    result = finder.download("studio", "calm", 3)

    assert planner.seen == ("studio", "calm", 3)
    assert [d.angle.label for d in result] == ["a", "b", "c"]
    assert [d.ranked.hit.image_url for d in result] == [f"https://img/{x}0.jpg" for x in "abc"]
    assert result[0].data == b"https://img/a0.jpg" and result[0].mime_type == "image/jpeg"
    # Each angle is searched with its own terms and category, and ranked against it.
    assert {q for q, *_ in ranker.seen} == {f"{x}: {x} terms" for x in "abc"}
    assert all(c == "calm" and k == WebImageFinderService.POOL_FACTOR for _, c, _, k in ranker.seen)
    assert finder.search_service.calls[0][1] == [ImageCategory.BUILDING]


def test_download_falls_back_to_the_runner_up_of_an_angle_with_a_broken_link():
    fetcher = FakeFetcher(broken={"https://img/b0.jpg"})
    finder = _finder(fetcher=fetcher)

    result = finder.download("studio", "", 3)

    assert [d.angle.label for d in result] == ["a", "b", "c"]
    assert result[1].ranked.hit.image_url == "https://img/b1.jpg"


def test_download_never_picks_the_same_site_twice_while_others_exist():
    class SameHostRanker(FakeRanker):
        def rank(self, query, criteria, candidates, top_k=None):
            tag = query.split(":")[0]
            hits = []
            for n in range(2):
                hit = ImageHit(
                    f"{tag}{n}",
                    f"https://img/{tag}{n}.jpg",
                    "",
                    f"https://{'same' if n == 0 else tag}.com/p",
                    800,
                    600,
                    "interior",
                    1,
                )
                hits.append(RankedImage(hit, 1 - n / 10, "r"))
            return hits

    result = _finder(ranker=SameHostRanker()).download("studio", "", 3)

    hosts = {d.ranked.hit.page_url for d in result}
    assert len(result) == 3 and len(hosts) == 3


def test_download_fills_missing_angles_with_runners_up_of_the_others():
    finder = _finder(planner=FakePlanner(labels=("a",)))

    result = finder.download("studio", "", 3)

    assert [d.ranked.hit.image_url for d in result] == [f"https://img/a{n}.jpg" for n in range(3)]


def test_download_returns_fewer_images_when_not_enough_are_usable():
    fetcher = FakeFetcher(broken={f"https://img/{x}{n}.jpg" for x in "abc" for n in range(9)})

    assert _finder(fetcher=fetcher).download("studio", "", 3) == []


def test_services_are_built_lazily_and_shared_finder_is_cached(monkeypatch):
    built = []
    for name in ("search", "ranker", "fetcher", "planner"):
        attr = {
            "search": "get_image_search_service",
            "ranker": "get_image_ranker_service",
            "fetcher": "get_image_fetcher_service",
            "planner": "get_angle_planner_service",
        }[name]
        monkeypatch.setattr(module, attr, lambda n=name: built.append(n) or n)
    finder = WebImageFinderService()
    assert not built

    assert (finder.search_service, finder.ranker, finder.fetcher, finder.planner) == (
        "search",
        "ranker",
        "fetcher",
        "planner",
    )
    assert finder.fetcher is finder.fetcher and built == ["search", "ranker", "fetcher", "planner"]

    module.get_web_image_finder_service.cache_clear()
    assert module.get_web_image_finder_service() is module.get_web_image_finder_service()
