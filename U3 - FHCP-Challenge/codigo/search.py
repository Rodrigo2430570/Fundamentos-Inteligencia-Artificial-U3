"""Presupuesto, evaluación y registro compartidos por las búsquedas FHCP."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from random import Random
from time import perf_counter_ns

from fhcp import Graph, cycle_cost, verify_cycle


def swap(route: tuple[int, ...], rng: Random) -> tuple[int, ...]:
    """Intercambia dos posiciones distintas elegidas de manera uniforme."""
    i, j = rng.sample(range(len(route)), 2)
    changed = list(route)
    changed[i], changed[j] = changed[j], changed[i]
    return tuple(changed)


@dataclass(frozen=True)
class Improvement:
    evaluation: int
    elapsed_ns: int
    cost: int


@dataclass(frozen=True)
class SearchResult:
    route: tuple[int, ...] | None
    cost: int | None
    evaluations: int
    elapsed_ns: int
    stop_reason: str
    verified_at_ns: int | None
    verified_evaluation: int | None
    evaluation_times_ns: tuple[int, ...]
    improvements: tuple[Improvement, ...]

    @property
    def success(self) -> bool:
        return self.verified_at_ns is not None


class SearchRun:
    def __init__(self, graph: Graph, max_evaluations: int, max_seconds: float):
        if graph.n < 3:
            raise ValueError("La búsqueda requiere al menos tres vértices")
        if type(max_evaluations) is not int or max_evaluations < 1:
            raise ValueError("El tope de evaluaciones debe ser un entero positivo")
        if not isfinite(max_seconds) or max_seconds <= 0:
            raise ValueError("El tope de tiempo debe ser positivo y finito")
        self.graph = graph
        self.max_evaluations = max_evaluations
        self.limit_ns = int(max_seconds * 1_000_000_000)
        self.evaluations = 0
        self.route: tuple[int, ...] | None = None
        self.cost: int | None = None
        self.stop_reason: str | None = None
        self.verified_at_ns: int | None = None
        self.verified_evaluation: int | None = None
        self.evaluation_times_ns: list[int] = []
        self.improvements: list[Improvement] = []
        self.started_ns = perf_counter_ns()

    def can_continue(self) -> bool:
        if self.stop_reason is None:
            if perf_counter_ns() - self.started_ns >= self.limit_ns:
                self.stop_reason = "tiempo"
            elif self.evaluations >= self.max_evaluations:
                self.stop_reason = "evaluaciones"
        return self.stop_reason is None

    def evaluate(self, route: tuple[int, ...]) -> int | None:
        if not self.can_continue():
            return None
        self.evaluations += 1
        cost = cycle_cost(self.graph, route)
        elapsed = perf_counter_ns() - self.started_ns
        if elapsed > self.limit_ns:
            self.stop_reason = "tiempo"
            return None

        self.evaluation_times_ns.append(elapsed)
        if self.cost is None or cost < self.cost:
            self.cost = cost
            self.route = route
            self.improvements.append(Improvement(self.evaluations, elapsed, cost))

        if cost == 0:
            if not verify_cycle(self.graph, route):
                raise RuntimeError("El verificador rechazó una candidata de costo cero")
            verified_at = perf_counter_ns() - self.started_ns
            if verified_at <= self.limit_ns:
                self.stop_reason = "ciclo_verificado"
                self.verified_at_ns = verified_at
                self.verified_evaluation = self.evaluations
            else:
                self.stop_reason = "tiempo"
        elif self.evaluations == self.max_evaluations:
            self.stop_reason = "evaluaciones"
        return cost

    def result(self) -> SearchResult:
        if self.stop_reason is None:
            raise RuntimeError("La búsqueda aún no tiene un motivo de parada")
        elapsed = perf_counter_ns() - self.started_ns
        return SearchResult(
            route=self.route,
            cost=self.cost,
            evaluations=self.evaluations,
            elapsed_ns=elapsed,
            stop_reason=self.stop_reason,
            verified_at_ns=self.verified_at_ns,
            verified_evaluation=self.verified_evaluation,
            evaluation_times_ns=tuple(self.evaluation_times_ns),
            improvements=tuple(self.improvements),
        )


def export_route(graph: Graph, result: SearchResult) -> tuple[int, ...] | None:
    """Recupera etiquetas originales y canonicaliza un ciclo confirmado."""
    if result.route is None:
        return None
    labels = tuple(graph.labels[i] for i in result.route)
    if result.success:
        start = labels.index(min(labels))
        labels = labels[start:] + labels[:start]
        labels = min(labels, labels[:1] + labels[:0:-1])
    return labels
