"""The search evaluation set is well formed and scored as ADR 0056 says (E9.4)."""

from __future__ import annotations

from collections import Counter

from tests.fixtures.search_eval.loader import EvalQuery, load_corpus, load_queries
from tests.fixtures.search_eval.scoring import THRESHOLD, TOP, score


def _query(id: str, expect: str | None, category: str = "mots_rares") -> EvalQuery:
    return EvalQuery(id, category, "q", "archived", expect)


def test_the_set_holds_fifty_queries_on_pages_that_exist():
    queries = load_queries()
    pages = {page.key: page for doc in load_corpus() for page in doc.pages}

    assert len(queries) == 50
    assert len({q.id for q in queries}) == 50
    assert len(pages) == sum(len(doc.pages) for doc in load_corpus())
    for query in queries:
        if query.expect is not None:
            assert query.expect in pages, query.id
            assert pages[query.expect].archived == (query.state == "archived"), query.id
        else:
            assert query.unanswerable or query.known_limit, query.id


def test_the_set_covers_every_kind_of_query():
    counts = Counter(q.category for q in load_queries())

    assert set(counts) == {
        "accents", "flexions", "expressions", "plusieurs_mots", "mots_rares",
        "titre_et_texte", "nombres", "brouillons", "sans_reponse", "limite_connue",
    }  # fmt: skip
    assert counts["sans_reponse"] == 6
    assert counts["limite_connue"] == 2


def test_a_page_is_found_when_it_is_among_the_first_five_only():
    queries = [_query("a", "p1"), _query("b", "p2"), _query("c", "p3"), _query("d", "p4")]
    ranked = {
        "a": ["p1"],
        "b": ["x"] * (TOP - 1) + ["p2"],  # fifth: found
        "c": ["x"] * TOP + ["p3"],  # sixth: missed
        "d": [],  # absent: missed
    }

    report = score(queries, ranked)

    assert (report.answered, report.found) == (4, 2)
    assert [(m.query.id, m.rank) for m in report.misses] == [("c", TOP + 1), ("d", None)]
    assert report.rate == 0.5
    assert not report.passed


def test_the_threshold_and_the_queries_without_an_answer():
    queries = [_query(str(i), "p") for i in range(10)] + [
        _query("n", None, "sans_reponse"),
        _query("l", None, "limite_connue"),
    ]
    ranked: dict[str, list[str]] = {str(i): ["p"] for i in range(10)} | {"n": [], "l": ["p"]}

    report = score(queries, ranked)
    assert report.rate == 1.0
    assert report.passed
    assert report.limits_found == ("l",)  # reported, never scored
    assert "Limites connues : 1/1" not in report.render()

    ranked["9"] = []
    assert score(queries, ranked).rate == THRESHOLD
    assert score(queries, ranked).passed

    ranked["8"] = []
    assert not score(queries, ranked).passed

    ranked["8"], ranked["n"] = ["p"], ["p"]  # something found where nothing is expected
    assert not score(queries, ranked).passed
