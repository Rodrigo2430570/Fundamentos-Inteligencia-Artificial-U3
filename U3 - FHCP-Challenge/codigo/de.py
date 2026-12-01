"""DE/rand/1/bin con claves aleatorias para el ciclo hamiltoniano."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path
from random import Random

from fhcp import Graph, load_hcp
from random_keys import clip_key, decode_keys
from search import SearchResult, SearchRun, export_route


@dataclass(frozen=True)
class DEConfig:
    population_size: int = 40
    differential_weight: float = 0.50
    crossover_probability: float = 0.90

    def __post_init__(self) -> None:
        if type(self.population_size) is not int or self.population_size < 4:
            raise ValueError("DE requiere una población de al menos cuatro integrantes")
        if not 0 < self.differential_weight <= 2:
            raise ValueError("El factor diferencial debe estar en (0, 2]")
        if not 0 <= self.crossover_probability <= 1:
            raise ValueError("La probabilidad de cruce debe estar en [0, 1]")


@dataclass(frozen=True)
class Individual:
    keys: tuple[float, ...]
    cost: int


def trial_keys(
    population: list[Individual], index: int, rng: Random, config: DEConfig,
) -> tuple[float, ...]:
    """Forma una propuesta con una base aleatoria y una diferencia de vectores."""
    positions = rng.sample(range(len(population) - 1), 3)
    # El muestreo usa un rango sin el objetivo. Recupera los índices reales.
    donor_indices = [i if i < index else i + 1 for i in positions]
    base, left, right = (population[i].keys for i in donor_indices)
    target = population[index].keys
    forced = rng.randrange(len(target))
    proposal = list(target)
    for j, (a, b, c) in enumerate(zip(base, left, right)):
        if rng.random() < config.crossover_probability or j == forced:
            proposal[j] = clip_key(a + config.differential_weight * (b - c))
    return tuple(proposal)


def solve_de(
    graph: Graph,
    *,
    seed: int,
    max_evaluations: int = 10_000,
    max_seconds: float = 10.0,
    config: DEConfig = DEConfig(),
) -> SearchResult:
    """Evalúa permutaciones y actualiza la población al cerrar cada generación."""
    run = SearchRun(graph, max_evaluations, max_seconds)
    rng = Random(seed)
    n = graph.n
    population: list[Individual] = []

    for _ in range(config.population_size):
        if not run.can_continue():
            return run.result()
        keys = tuple(rng.random() for _ in range(n))
        cost = run.evaluate(decode_keys(keys, n))
        if cost is None:
            return run.result()
        population.append(Individual(keys, cost))

    while run.can_continue():
        next_population = []
        for index, target in enumerate(population):
            if not run.can_continue():
                return run.result()
            keys = trial_keys(population, index, rng, config)
            cost = run.evaluate(decode_keys(keys, n))
            if cost is None:
                return run.result()
            next_population.append(Individual(keys, cost) if cost <= target.cost else target)
        population = next_population

    return run.result()


def main() -> int:
    parser = argparse.ArgumentParser(description="Busca un ciclo hamiltoniano con DE y claves aleatorias")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("--semilla", type=int, default=101)
    parser.add_argument("--evaluaciones", type=int, default=10_000)
    parser.add_argument("--segundos", type=float, default=10.0)
    parser.add_argument("--salida", type=Path, help="guardar el resultado completo en JSON")
    args = parser.parse_args()

    try:
        graph = load_hcp(args.archivo)
        config = DEConfig()
        result = solve_de(
            graph, seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, config=config,
        )
        payload = asdict(result)
        payload.update(
            route=export_route(graph, result), success=result.success,
            graph_name=graph.name, graph_sha256=graph.sha256, algorithm="DE",
            seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, parameters=asdict(config),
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
