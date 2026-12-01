"""PSO con inercia constante, mejor global y claves aleatorias para FHCP."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from math import isfinite
from pathlib import Path
from random import Random

from fhcp import Graph, load_hcp
from random_keys import clip_key, decode_keys
from search import SearchResult, SearchRun, export_route


@dataclass(frozen=True)
class PSOConfig:
    particles: int = 40
    inertia: float = 0.70
    cognitive: float = 1.40
    social: float = 1.40
    max_velocity: float = 0.20

    def __post_init__(self) -> None:
        if type(self.particles) is not int or self.particles < 1:
            raise ValueError("El número de partículas debe ser un entero positivo")
        if not isfinite(self.inertia) or self.inertia < 0:
            raise ValueError("La inercia debe ser finita y no negativa")
        positive = (self.cognitive, self.social, self.max_velocity)
        if not all(isfinite(value) and value > 0 for value in positive):
            raise ValueError("Los coeficientes y el límite de velocidad deben ser positivos y finitos")


@dataclass(frozen=True)
class Particle:
    position: tuple[float, ...]
    velocity: tuple[float, ...]
    personal_best: tuple[float, ...]
    personal_cost: int


def move_particle(
    particle: Particle, global_best: tuple[float, ...], rng: Random, config: PSOConfig,
) -> tuple[tuple[float, ...], tuple[float, ...]]:
    """Devuelve la posición y la velocidad después de aplicar los límites."""
    position = []
    velocity = []
    limit = config.max_velocity
    for x, previous_v, personal, social in zip(
        particle.position, particle.velocity, particle.personal_best, global_best,
    ):
        r1, r2 = rng.random(), rng.random()
        proposed_v = (
            config.inertia * previous_v
            + config.cognitive * r1 * (personal - x)
            + config.social * r2 * (social - x)
        )
        if not isfinite(proposed_v):
            raise ValueError("La velocidad calculada debe ser finita")
        bounded_v = min(limit, max(-limit, proposed_v))
        proposed_x = x + bounded_v
        bounded_x = clip_key(proposed_x)
        position.append(bounded_x)
        velocity.append(bounded_v if bounded_x == proposed_x else 0.0)
    return tuple(position), tuple(velocity)


def solve_pso(
    graph: Graph,
    *,
    seed: int,
    max_evaluations: int = 10_000,
    max_seconds: float = 10.0,
    config: PSOConfig = PSOConfig(),
) -> SearchResult:
    """Busca un ciclo con PSO y devuelve el resultado común del experimento."""
    run = SearchRun(graph, max_evaluations, max_seconds)
    rng = Random(seed)
    n = graph.n
    swarm: list[Particle] = []

    for _ in range(config.particles):
        if not run.can_continue():
            return run.result()
        position = tuple(rng.random() for _ in range(n))
        velocity = tuple(rng.uniform(-config.max_velocity, config.max_velocity) for _ in range(n))
        cost = run.evaluate(decode_keys(position, n))
        if cost is None:
            return run.result()
        swarm.append(Particle(position, velocity, position, cost))

    if not run.can_continue():
        return run.result()
    best = min(swarm, key=lambda particle: particle.personal_cost)
    global_best, global_cost = best.personal_best, best.personal_cost

    while run.can_continue():
        next_swarm: list[Particle] = []
        for particle in swarm:
            if not run.can_continue():
                return run.result()
            position, velocity = move_particle(particle, global_best, rng, config)
            cost = run.evaluate(decode_keys(position, n))
            if cost is None:
                return run.result()
            if cost < particle.personal_cost:
                next_swarm.append(Particle(position, velocity, position, cost))
            else:
                next_swarm.append(Particle(position, velocity, particle.personal_best, particle.personal_cost))

        swarm = next_swarm
        # min conserva el primer índice en empate. La memoria previa exige una mejora estricta.
        best = min(swarm, key=lambda particle: particle.personal_cost)
        if best.personal_cost < global_cost:
            global_best, global_cost = best.personal_best, best.personal_cost

    return run.result()


def main() -> int:
    parser = argparse.ArgumentParser(description="Busca un ciclo hamiltoniano con PSO y claves aleatorias")
    parser.add_argument("archivo", type=Path)
    parser.add_argument("--semilla", type=int, default=101)
    parser.add_argument("--evaluaciones", type=int, default=10_000)
    parser.add_argument("--segundos", type=float, default=10.0)
    parser.add_argument("--salida", type=Path, help="guardar el resultado completo en JSON")
    args = parser.parse_args()

    try:
        graph = load_hcp(args.archivo)
        config = PSOConfig()
        result = solve_pso(
            graph, seed=args.semilla, max_evaluations=args.evaluaciones,
            max_seconds=args.segundos, config=config,
        )
        payload = asdict(result)
        payload.update(
            route=export_route(graph, result), success=result.success,
            graph_name=graph.name, graph_sha256=graph.sha256, algorithm="PSO",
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
