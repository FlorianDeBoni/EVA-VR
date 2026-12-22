import re
from types import SimpleNamespace

from scripts import seed_models
from scripts.seed_models import MODELS, ModelPrice, seed


class FakeModels:
    def __init__(self, existing=()):
        self.created = []
        self._existing = [
            SimpleNamespace(model_name=name, is_langfuse_managed=managed)
            for name, managed in existing
        ]

    def list(self, page, limit):
        return SimpleNamespace(data=self._existing, meta=SimpleNamespace(total_pages=1))

    def create(self, **kwargs):
        self.created.append(kwargs)


def langfuse(models):
    return SimpleNamespace(api=SimpleNamespace(models=models))


def test_seed_creates_the_missing_models_with_prices_per_token():
    models = FakeModels()

    report = seed(langfuse(models), [ModelPrice("m", "^m$", 2.0, 8.0)])

    assert report == {"m": "created"}
    assert models.created == [
        {
            "model_name": "m",
            "match_pattern": "^m$",
            "unit": "TOKENS",
            "input_price": 2.0e-6,
            "output_price": 8.0e-6,
        }
    ]


def test_seed_leaves_the_models_the_project_already_defines_but_not_langfuses_own():
    models = FakeModels(existing=[("mine", False), ("theirs", True)])

    report = seed(
        langfuse(models), [ModelPrice("mine", "^mine$", 1), ModelPrice("theirs", "^theirs$", 1)]
    )

    assert report == {"mine": "unchanged", "theirs": "created"}
    assert [m["model_name"] for m in models.created] == ["theirs"]


def test_patterns_match_the_dated_names_openai_answers_with_and_not_the_others():
    by_name = {m.name: re.compile(m.pattern) for m in MODELS}

    assert by_name["gpt-4.1"].match("gpt-4.1-2025-04-14")
    assert not by_name["gpt-4.1"].match("gpt-4.1-mini-2025-04-14")
    assert by_name["gpt-4.1-mini"].match("gpt-4.1-mini-2025-04-14")
    assert by_name["text-embedding-3-large"].match("text-embedding-3-large")


def test_main_prints_each_status_and_refuses_arguments(monkeypatch, capsys):
    monkeypatch.setattr(
        seed_models.LangfuseClient,
        "from_env",
        classmethod(lambda cls: SimpleNamespace(get_client=lambda: langfuse(FakeModels()))),
    )

    assert seed_models.main([]) == 0
    assert "gpt-4.1: created" in capsys.readouterr().out
    assert seed_models.main(["x"]) == 2
