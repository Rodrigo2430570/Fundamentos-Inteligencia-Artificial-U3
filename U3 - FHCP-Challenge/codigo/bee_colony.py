"""Artificial Bee Colony discreto con intercambio guiado para grafos FHCP."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random

from fhcp import Graph, load_hcp
from search import SearchResult, SearchRun, export_route, swap


@dataclass(frozen=True)
class ABCConfig:
    sources: int = 20
    limit: int = 50

    def __post_init__(self) -> None:
        if type(self.sources) is not int or self.sources < 2:
            raise ValueError("ABC necesita al menos dos fuentes")
        if type(self.limit) is not int or self.limit < 1:
            raise ValueError("El límite de intentos sin mejora debe ser un entero positivo")


@dataclass
class FoodSource:
    route: tuple[int, ...]
    cost: int
    trials: int = 0

    def consider(self, route: tuple[int, ...], cost: int) -> None:
        """Acepta empates y reinicia el contador ante una mejora estricta."""
        if cost < self.cost:
            self.trials = 0
        else:
            self.trials += 1
        if cost <= self.cost:
            self.route, self.cost = route, cost


def guided_swap(route: tuple[int, ...], donor: tuple[int, ...], rng: Random) -> tuple[int, ...]:
    """Alinea una posición discrepante mediante un intercambio."""
    different = [i for i, (u, v) in enumerate(zip(route, donor)) if u != v]
    if not different:
        return swap(route, rng)
    position = rng.choice(different)
    other = route.index(donor[position])
    candidate = list(route)
    candidate[position], candidate[other] = candidate[other], candidate[position]
    return tuple(candidate)


def improve_source(run: SearchRun, sources: list[FoodSource], index: int, rng: Random) -> None:
    donor_index = rng.randrange(len(sources) - 1)
    if donor_index >= index:
        donor_index += 1
    source = sources[index]
    candidate = guided_swap(source.route, sources[donor_index].route, rng)
    cost = run.evaluate(candidate)
    if cost is not None:
        source.consider(candidate, cost)


def solve_abc(
    graph: Graph,
    *,
    seed: int,
    max_evaluations: int = 10_000,
    max_seconds: float = 10.0,
    config: ABCConfig = ABCConfig(),
) -> SearchResult:
    """Busca un ciclo con ABC y devuelve el resultado común del experimento."""
    run = SearchRun(graph, max_evaluations, max_seconds)
    rng = Random(seed)
    vertices = range(graph.n)
    indices = range(config.sources)
    sources: list[FoodSource] = []

    for _ in indices:
        if not run.can_continue():
            return run.result()
        route = tuple(rng.sample(vertices, graph.n))
        cost = run.evaluate(route)
        if cost is None:
            return run.result()
        sources.append(FoodSource(route, cost))

    while run.can_continue():
        for index in indices:
            if not run.can_continue():
                return run.result()
            improve_source(run, sources, index, rng)

        if not run.can_continue():
            return run.result()
        weights = [1 / (1 + source.cost) for source in sources]
        for _ in indices:
            if not run.can_continue():
                return run.result()
            index = rng.choices(indices, weights=weights, k=1)[0]
            improve_source(run, sources, index, rng)

        if not run.can_continue():
            return run.result()
        highest_trials = max(source.trials for source in sources)
        if highest_trials >= config.limit:
            tied = [i for i in indices if sources[i].trials == highest_trials]
            index = rng.choice(tied)
            route = tuple(rng.sample(vertices, graph.n))
            cost = run.evaluate(route)
            if cost is None:
                return run.result()
            sources[index] = FoodSource(route, cost)

    return run.result()


def main() -> int:
    parser = argparse.ArgumentParser(description="Busca un ciclo hamiltoniano con ABC discreto")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("--semilla", type=int, default=101)
    parser.add_argument("--evaluaciones", type=int, default=10_000)
    parser.add_argument("--segundos", type=float, default=10.0)
    parser.add_argument("--salida", type=Path, help="guardar el resultado completo en JSON")
    args = parser.parse_args()

    try:
        graph = load_hcp(args.archivo)
        config = ABCConfig()
        result = solve_abc(
            graph, seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, config=config,
        )
        payload = asdict(result)
        payload.update(
            route=export_route(graph, result), success=result.success,
            graph_name=graph.name, graph_sha256=graph.sha256, algorithm="ABC",
            seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos,
            parameters={**asdict(config), "onlookers": config.sources},
        )
        if args.salida:
            args.salida.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        fields = ("success", "cost", "evaluations", "elapsed_ns", "stop_reason", "route")
        print(json.dumps({key: payload[key] for key in fields}, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
