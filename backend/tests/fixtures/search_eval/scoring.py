"""The score of the search evaluation set, without I/O (E9.4, ROAD-04, ADR 0056).

The criterion of the pilot: the right page is among the first five results for at least 90 % of
the queries that have an expected page. Queries without an answer must return nothing; the known
limits (a page found by its title alone, ADR 0054) are reported, never scored.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from tests.fixtures.search_eval.loader import EvalQuery

__all__ = ["THRESHOLD", "TOP", "EvalReport", "Miss", "score"]

TOP = 5
THRESHOLD = 0.9


@dataclass(frozen=True, slots=True)
class Miss:
    query: EvalQuery
    rank: int | None  # 1-based rank of the expected page, None when absent from the results


@dataclass(frozen=True, slots=True)
class EvalReport:
    answered: int
    found: int
    misses: tuple[Miss, ...]
    by_category: Mapping[str, tuple[int, int]]  # category -> (found, total)
    unanswerable: int
    unanswerable_empty: int
    limits_found: tuple[str, ...]  # ids of known limits the engine now answers
    limits: int

    @property
    def rate(self) -> float:
        return self.found / self.answered if self.answered else 0.0

    @property
    def passed(self) -> bool:
        return self.rate >= THRESHOLD and self.unanswerable_empty == self.unanswerable

    def render(self) -> str:
        lines = [
            f"Jeu d'évaluation de la recherche : {self.found}/{self.answered} "
            f"({self.rate:.0%}) dans les {TOP} premiers (seuil {THRESHOLD:.0%})",
        ]
        for category, (found, total) in sorted(self.by_category.items()):
            lines.append(f"  {category:<16} {found}/{total}")
        lines.append(
            f"Sans réponse attendue : {self.unanswerable_empty}/{self.unanswerable} sans résultat"
        )
        lines.append(
            f"Limites connues : {self.limits - len(self.limits_found)}/{self.limits} "
            "toujours non trouvées"
        )
        for miss in self.misses:
            where = "absente" if miss.rank is None else f"rang {miss.rank}"
            lines.append(
                f"  RATÉ {miss.query.id} [{miss.query.category}] {miss.query.text!r} -> "
                f"{miss.query.expect} ({where})"
            )
        return "\n".join(lines)


def score(queries: Sequence[EvalQuery], ranked: Mapping[str, Sequence[str]]) -> EvalReport:
    """`ranked` maps a query id to the page keys of its results, best first."""
    totals: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    misses: list[Miss] = []
    answered = found = unanswerable = empty = limits = 0
    limits_found: list[str] = []
    for query in queries:
        results = list(ranked[query.id])
        if query.known_limit:
            limits += 1
            if results:
                limits_found.append(query.id)
        elif query.expect is None:
            unanswerable += 1
            empty += 0 if results else 1
        else:
            answered += 1
            totals[query.category][1] += 1
            rank = results.index(query.expect) + 1 if query.expect in results else None
            if rank is not None and rank <= TOP:
                found += 1
                totals[query.category][0] += 1
            else:
                misses.append(Miss(query, rank))
    return EvalReport(
        answered=answered,
        found=found,
        misses=tuple(misses),
        by_category={name: (counts[0], counts[1]) for name, counts in totals.items()},
        unanswerable=unanswerable,
        unanswerable_empty=empty,
        limits_found=tuple(limits_found),
        limits=limits,
    )
