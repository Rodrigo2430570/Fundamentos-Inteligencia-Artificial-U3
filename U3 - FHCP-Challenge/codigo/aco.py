"""Ant System con depósito por recorrido completo para grafos FHCP."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
from random import Random

from fhcp import Graph, load_hcp
from search import SearchResult, SearchRun, export_route


@dataclass(frozen=True)
class ACOConfig:
    ants: int = 16
    alpha: float = 1.0
    beta: float = 8.0
    evaporation: float = 0.20
    deposit_scale: float = 1.0

    def __post_init__(self) -> None:
        if type(self.ants) is not int or self.ants < 1:
            raise ValueError("El número de hormigas debe ser un entero positivo")
        if not all(isfinite(x) and x >= 0 for x in (self.alpha, self.beta)):
            raise ValueError("Los exponentes de feromona y heurística deben ser finitos y no negativos")
        if not 0 < self.evaporation < 1:
            raise ValueError("La fracción de evaporación debe estar entre 0 y 1")
        if not isfinite(self.deposit_scale) or self.deposit_scale <= 0:
            raise ValueError("La escala de depósito debe ser positiva y finita")


def construct_route(
    run: SearchRun, pheromone: list[list[float]], rng: Random, config: ACOConfig,
) -> tuple[int, ...] | None:
    """Construye una permutación y consulta el presupuesto en cada paso."""
    if not run.can_continue():
        return None
    unvisited = list(range(run.graph.n))
    route = [unvisited.pop(rng.randrange(len(unvisited)))]
    missing_weight = 0.5 ** config.beta

    while unvisited:
        if not run.can_continue():
            return None
        current = route[-1]
        neighbors = run.graph.neighbors[current]
        row = pheromone[current]
        weights = [
            row[vertex] ** config.alpha * (1.0 if vertex in neighbors else missing_weight)
            for vertex in unvisited
        ]
        index = rng.choices(range(len(unvisited)), weights=weights, k=1)[0]
        route.append(unvisited.pop(index))
    return tuple(route)


def update_pheromones(
    run: SearchRun,
    pheromone: list[list[float]],
    tours: list[tuple[tuple[int, ...], int]],
    config: ACOConfig,
) -> None:
    """Evapora y deposita la contribución de cada hormiga de la ronda."""
    retention = 1.0 - config.evaporation
    for row in pheromone:
        if not run.can_continue():
            return
        for j, amount in enumerate(row):
            row[j] = retention * amount

    for route, cost in tours:
        if not run.can_continue():
            return
        amount = config.deposit_scale / (run.graph.n + cost)
        previous = route[-1]
        for current in route:
            total = pheromone[previous][current] + amount
            pheromone[previous][current] = total
            pheromone[current][previous] = total
            previous = current


def solve_aco(
    graph: Graph,
    *,
    seed: int,
    max_evaluations: int = 10_000,
    max_seconds: float = 10.0,
    config: ACOConfig = ACOConfig(),
) -> SearchResult:
    """Busca con Ant System y devuelve el resultado común del experimento."""
    run = SearchRun(graph, max_evaluations, max_seconds)
    rng = Random(seed)
    initial_pheromone = 1.0 / graph.n
    pheromone: list[list[float]] = []
    for vertex in range(graph.n):
        if not run.can_continue():
            return run.result()
        row = [initial_pheromone] * graph.n
        row[vertex] = 0.0
        pheromone.append(row)

    while run.can_continue():
        tours = []
        for _ in range(config.ants):
            route = construct_route(run, pheromone, rng, config)
            if route is None:
                return run.result()
            cost = run.evaluate(route)
            if cost is None:
                return run.result()
            tours.append((route, cost))
        if run.can_continue():
            update_pheromones(run, pheromone, tours, config)
    return run.result()


def main() -> int:
    parser = argparse.ArgumentParser(description="Busca un ciclo hamiltoniano con Ant System")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("--semilla", type=int, default=101)
    parser.add_argument("--evaluaciones", type=int, default=10_000)
    parser.add_argument("--segundos", type=float, default=10.0)
    parser.add_argument("--salida", type=Path, help="guardar el resultado completo en JSON")
    args = parser.parse_args()

    try:
        graph = load_hcp(args.archivo)
        config = ACOConfig()
        result = solve_aco(
            graph, seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, config=config,
        )
        payload = asdict(result)
        payload.update(
            route=export_route(graph, result), success=result.success,
            graph_name=graph.name, graph_sha256=graph.sha256, algorithm="ACO",
            seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos,
            parameters={**asdict(config), "initial_pheromone": 1.0 / graph.n},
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
