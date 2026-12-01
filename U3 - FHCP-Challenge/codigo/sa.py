"""Recocido simulado con intercambio uniforme y enfriamiento geométrico."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from math import exp, isfinite, log
from pathlib import Path
from random import Random

from fhcp import Graph, load_hcp
from search import SearchResult, SearchRun, export_route, swap


@dataclass(frozen=True)
class SAConfig:
    initial_temperature: float = -1 / log(0.80)
    final_temperature: float = 0.05
    proposals_per_block: int = 100
    reductions: int = 99

    def __post_init__(self) -> None:
        temperatures = (self.initial_temperature, self.final_temperature)
        if not all(isfinite(t) and t > 0 for t in temperatures):
            raise ValueError("Las temperaturas deben ser positivas y finitas")
        if self.final_temperature >= self.initial_temperature:
            raise ValueError("La temperatura final debe ser menor que la inicial")
        counts = (self.proposals_per_block, self.reductions)
        if any(type(count) is not int or count < 1 for count in counts):
            raise ValueError("Las propuestas por bloque y las reducciones requieren enteros positivos")

    @property
    def alpha(self) -> float:
        return (self.final_temperature / self.initial_temperature) ** (1 / self.reductions)


@dataclass(frozen=True)
class SAResult(SearchResult):
    final_temperature: float


def solve_sa(
    graph: Graph,
    *,
    seed: int,
    max_evaluations: int = 10_000,
    max_seconds: float = 10.0,
    config: SAConfig = SAConfig(),
) -> SAResult:
    """Busca un ciclo con Metropolis y devuelve la mejor candidata admitida."""
    run = SearchRun(graph, max_evaluations, max_seconds)
    rng = Random(seed)
    temperature = config.initial_temperature
    alpha = config.alpha
    proposals = 0
    if run.can_continue():
        current = tuple(rng.sample(range(graph.n), graph.n))
        current_cost = run.evaluate(current)
        while current_cost is not None and run.can_continue():
            block = proposals // config.proposals_per_block
            if block >= config.reductions:
                next_temperature = config.final_temperature
            else:
                next_temperature = config.initial_temperature * alpha**block

            candidate = swap(current, rng)
            candidate_cost = run.evaluate(candidate)
            if candidate_cost is None:
                break
            temperature = next_temperature
            proposals += 1
            delta = candidate_cost - current_cost
            if delta <= 0 or rng.random() < exp(-delta / temperature):
                current, current_cost = candidate, candidate_cost

    return SAResult(**vars(run.result()), final_temperature=temperature)


def main() -> int:
    parser = argparse.ArgumentParser(description="Busca un ciclo hamiltoniano con recocido simulado")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("--semilla", type=int, default=101)
    parser.add_argument("--evaluaciones", type=int, default=10_000)
    parser.add_argument("--segundos", type=float, default=10.0)
    parser.add_argument("--salida", type=Path, help="guardar el resultado completo en JSON")
    args = parser.parse_args()

    try:
        graph = load_hcp(args.archivo)
        config = SAConfig()
        result = solve_sa(
            graph, seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, config=config,
        )
        payload = asdict(result)
        payload.update(
            route=export_route(graph, result), success=result.success,
            graph_name=graph.name, graph_sha256=graph.sha256, algorithm="SA",
            seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, parameters={**asdict(config), "alpha": config.alpha},
        )
        if args.salida:
            args.salida.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        fields = ("success", "cost", "evaluations", "elapsed_ns", "stop_reason", "route", "final_temperature")
        print(json.dumps({key: payload[key] for key in fields}, ensure_ascii=False, indent=2))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.exit(2, f"Error: {exc}\n")
    return 0 if result.success else 1


if __name__ == "__main__":
    raise SystemExit(main())
