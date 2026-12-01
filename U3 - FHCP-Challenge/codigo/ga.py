"""Algoritmo genético generacional con torneo, OX1, intercambio y elitismo."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random

from fhcp import Graph, load_hcp
from search import SearchResult, SearchRun, export_route, swap


@dataclass(frozen=True)
class GAConfig:
    population_size: int = 40
    tournament_size: int = 3
    crossover_probability: float = 0.90
    mutation_probability: float = 0.20
    elite_count: int = 2

    def __post_init__(self) -> None:
        sizes = (self.population_size, self.tournament_size, self.elite_count)
        if any(type(size) is not int for size in sizes):
            raise ValueError("El tamaño de población, el torneo y las élites requieren enteros")
        if not 1 <= self.elite_count < self.population_size:
            raise ValueError("Se requiere al menos una élite y espacio para descendientes")
        if self.tournament_size < 1:
            raise ValueError("El torneo requiere al menos un participante")
        for probability in (self.crossover_probability, self.mutation_probability):
            if not 0 <= probability <= 1:
                raise ValueError("Las probabilidades deben estar entre 0 y 1")


@dataclass(frozen=True)
class Individual:
    route: tuple[int, ...]
    cost: int


def ox1(first: tuple[int, ...], second: tuple[int, ...], left: int, right: int) -> tuple[int, ...]:
    """Copia el tramo [left, right] y llena en orden circular desde right+1."""
    child = list(first)
    copied = set(first[left:right + 1])
    donor_order = second[right + 1:] + second[:right + 1]
    open_positions = list(range(right + 1, len(first))) + list(range(left))
    for position, vertex in zip(open_positions, (v for v in donor_order if v not in copied)):
        child[position] = vertex
    return tuple(child)


def tournament(population: list[Individual], size: int, rng: Random) -> tuple[int, ...]:
    contestants = [rng.choice(population) for _ in range(size)]
    best_cost = min(individual.cost for individual in contestants)
    winners = [individual for individual in contestants if individual.cost == best_cost]
    return rng.choice(winners).route


def solve_ga(
    graph: Graph,
    *,
    seed: int,
    max_evaluations: int = 10_000,
    max_seconds: float = 10.0,
    config: GAConfig = GAConfig(),
) -> SearchResult:
    """Busca un ciclo y conserva la mejor candidata evaluada antes del tope."""
    run = SearchRun(graph, max_evaluations, max_seconds)
    rng = Random(seed)
    vertices = range(graph.n)
    population: list[Individual] = []
    for _ in range(config.population_size):
        if not run.can_continue():
            return run.result()
        route = tuple(rng.sample(vertices, graph.n))
        cost = run.evaluate(route)
        if cost is None:
            return run.result()
        population.append(Individual(route, cost))

    while run.can_continue():
        next_population = sorted(population, key=lambda individual: individual.cost)[:config.elite_count]
        while len(next_population) < config.population_size:
            if not run.can_continue():
                return run.result()
            first = tournament(population, config.tournament_size, rng)
            second = tournament(population, config.tournament_size, rng)
            crossing = rng.random() < config.crossover_probability
            if crossing:
                left, right = sorted(rng.sample(vertices, 2))
            for parent, donor in ((first, second), (second, first)):
                if len(next_population) == config.population_size:
                    break
                if not run.can_continue():
                    return run.result()
                child = ox1(parent, donor, left, right) if crossing else parent
                if rng.random() < config.mutation_probability:
                    child = swap(child, rng)
                cost = run.evaluate(child)
                if cost is None:
                    return run.result()
                next_population.append(Individual(child, cost))
        population = next_population
    return run.result()


def main() -> int:
    parser = argparse.ArgumentParser(description="Busca un ciclo hamiltoniano con GA")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("--semilla", type=int, default=101)
    parser.add_argument("--evaluaciones", type=int, default=10_000)
    parser.add_argument("--segundos", type=float, default=10.0)
    parser.add_argument("--salida", type=Path, help="guardar el resultado completo en JSON")
    args = parser.parse_args()

    try:
        graph = load_hcp(args.archivo)
        config = GAConfig()
        result = solve_ga(
            graph, seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, config=config,
        )
        payload = asdict(result)
        payload.update(
            route=export_route(graph, result), success=result.success,
            graph_name=graph.name, graph_sha256=graph.sha256, algorithm="GA",
            seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, parameters=asdict(config),
        )
        if args.salida:
            args.salida.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        summary = {key: payload[key] for key in ("success", "cost", "evaluations", "elapsed_ns", "stop_reason", "route")}
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
