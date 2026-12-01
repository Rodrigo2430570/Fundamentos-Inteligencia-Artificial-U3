"""Ejecuta y registra el protocolo FHCP del punto 7."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import platform
from dataclasses import asdict
from pathlib import Path
from random import Random
from time import perf_counter_ns

from aco import ACOConfig, solve_aco
from bee_colony import ABCConfig, solve_abc
from de import DEConfig, solve_de
from fhcp import Graph, inventory, load_hcp
from ga import GAConfig, solve_ga
from pso import PSOConfig, solve_pso
from sa import SAConfig, solve_sa
from search import export_route


METHODS = {
    "GA": (solve_ga, GAConfig()),
    "SA": (solve_sa, SAConfig()),
    "ACO": (solve_aco, ACOConfig()),
    "ABC": (solve_abc, ABCConfig()),
    "DE": (solve_de, DEConfig()),
    "PSO": (solve_pso, PSOConfig()),
}
SEEDS = {"demo": (101,), "piloto": (101, 102), "principal": range(1001, 1021)}
ORDER_SEED = 20261113
MAX_EVALUATIONS = 10_000
MAX_SECONDS = 10.0
CSV_FIELDS = (
    "orden_real", "orden_plan", "intento", "fase", "id_fhcp", "archivo", "sha256",
    "vertices", "aristas", "algoritmo", "semilla_base", "semilla_efectiva",
    "max_evaluaciones", "max_segundos", "exito", "motivo_parada", "evaluaciones",
    "costo", "costo_normalizado", "tiempo_ns", "verificacion_ns", "evaluacion_ciclo",
    "temperatura_final", "error", "duracion_error_ns", "detalle_json",
)


def load_instances(phase: str, data: Path | None) -> tuple[list[dict], dict[int | None, Graph]]:
    if phase == "demo":
        path = Path(__file__).with_name("ejemplo.hcp")
        graph = load_hcp(path)
        return [{
            "id_fhcp": None, "fase": "demo", "archivo": path.name, "nombre_hcp": graph.name,
            "vertices": graph.n, "aristas": graph.edge_count, "sha256": graph.sha256,
        }], {None: graph}

    if data is None:
        raise ValueError("Indica la carpeta de grafos extraídos con --datos")
    records = inventory(data, phase)
    graphs = {}
    for record in records:
        graph = load_hcp(data / record["archivo"])
        if graph.sha256 != record["sha256"]:
            raise ValueError(f"El archivo cambió durante la carga: {record['archivo']}")
        graphs[record["id_fhcp"]] = graph
    return records, graphs


def make_plan(phase: str, records: list[dict]) -> list[dict]:
    plan = []
    for record in records:
        graph_id = record["id_fhcp"]
        for algorithm in METHODS:
            for seed in SEEDS[phase]:
                plan.append({
                    **record, "algoritmo": algorithm, "semilla_base": seed,
                    "semilla_efectiva": 100_000 * (graph_id or 0) + seed,
                    "max_evaluaciones": MAX_EVALUATIONS, "max_segundos": MAX_SECONDS,
                })
    Random(ORDER_SEED).shuffle(plan)
    for order, job in enumerate(plan, start=1):
        job["orden_plan"] = order
    return plan


def parameters(algorithm: str, graph: Graph) -> dict:
    config = METHODS[algorithm][1]
    values = asdict(config)
    if algorithm == "ACO":
        values["initial_pheromone"] = 1 / graph.n
    elif algorithm == "ABC":
        values["onlookers"] = config.sources
    elif algorithm == "SA":
        values["alpha"] = config.alpha
    return values


def environment() -> dict:
    processor = platform.processor()
    cpu_info = Path("/proc/cpuinfo")
    if not processor and cpu_info.is_file():
        for line in cpu_info.read_text(encoding="utf-8", errors="replace").splitlines():
            key, _, value = line.partition(":")
            if key.strip() == "model name":
                processor = value.strip()
                break
    return {
        "python": platform.python_version(), "implementacion": platform.python_implementation(),
        "sistema": platform.platform(), "arquitectura": platform.machine(),
        "procesador": processor or None,
    }


def write_json(path: Path, value: dict) -> None:
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(path)


def run_job(job: dict, graph: Graph) -> dict:
    algorithm = job["algoritmo"]
    solver, config = METHODS[algorithm]
    detail = {**job, "parametros": parameters(algorithm, graph)}
    started = perf_counter_ns()
    try:
        result = solver(
            graph, seed=job["semilla_efectiva"], max_evaluations=job["max_evaluaciones"],
            max_seconds=job["max_segundos"], config=config,
        )
        detail.update(
            exito=result.success, motivo_parada=result.stop_reason,
            evaluaciones=result.evaluations, costo=result.cost,
            costo_normalizado=result.cost / graph.n if result.cost is not None else None,
            tiempo_ns=result.elapsed_ns, verificacion_ns=result.verified_at_ns,
            evaluacion_ciclo=result.verified_evaluation, ruta=export_route(graph, result),
            temperatura_final=getattr(result, "final_temperature", None),
            tiempos_evaluaciones_ns=result.evaluation_times_ns,
            mejoras=[asdict(event) for event in result.improvements],
        )
    except Exception as exc:
        detail.update(
            motivo_parada="error", error=f"{type(exc).__name__}: {exc}",
            duracion_error_ns=perf_counter_ns() - started,
        )
    return detail


def write_csv(output: Path, rows: list[dict]) -> None:
    temporary = output / "corridas.tmp"
    with temporary.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    temporary.replace(output / "corridas.csv")


def run_batch(phase: str, data: Path | None, output: Path, resume: bool) -> int:
    instances, graphs = load_instances(phase, data)
    plan = make_plan(phase, instances)
    source = Path(__file__).resolve().parent
    modules = ("experimento", "fhcp", "search", "random_keys", "ga", "sa", "aco", "bee_colony", "de", "pso")
    manifest = {
        "fase": phase, "semilla_orden": ORDER_SEED, "entorno": environment(),
        "fuentes_sha256": {
            module + ".py": hashlib.sha256((source / (module + ".py")).read_bytes()).hexdigest()
            for module in modules
        },
        "parametros_base": {name: asdict(config) for name, (_, config) in METHODS.items()},
        "instancias": instances, "plan": plan,
    }
    settings = output / "lote.json"
    attempts = output / "intentos"
    rows: list[dict] = []
    completed: set[int] = set()
    attempts_per_job: dict[int, int] = {}

    if resume:
        if json.loads(settings.read_text(encoding="utf-8")) != manifest:
            raise ValueError("El lote guardado difiere en fase, archivos, entorno o código. Usa otra salida")
        for path in sorted(attempts.glob("*.json")):
            row = json.loads(path.read_text(encoding="utf-8"))
            index = row["orden_plan"]
            rows.append(row)
            attempts_per_job[index] = row["intento"]
            if row["motivo_parada"] != "error":
                completed.add(index)
    else:
        output.mkdir(parents=True, exist_ok=False)
        write_json(settings, manifest)

    attempts.mkdir(exist_ok=True)
    try:
        for job in plan:
            index = job["orden_plan"]
            if index in completed:
                continue
            detail = run_job(job, graphs[job["id_fhcp"]])
            order = len(rows) + 1
            path = attempts / f"{order:06d}.json"
            detail.update(orden_real=order, intento=attempts_per_job.get(index, 0) + 1,
                          detalle_json=path.relative_to(output).as_posix())
            write_json(path, detail)
            rows.append(detail)
            reason = detail["motivo_parada"]
            if reason != "error":
                completed.add(index)
            graph_name = job["nombre_hcp"]
            print(f"[{index}/{len(plan)}] {job['algoritmo']} · {graph_name} · {reason}", flush=True)
    finally:
        write_csv(output, rows)

    print(f"Corridas válidas {len(completed)}/{len(plan)}. Resultados en {output}")
    return 0 if len(completed) == len(plan) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Ejecuta los seis métodos del protocolo FHCP")
    parser.add_argument("fase", choices=SEEDS)
    parser.add_argument("--datos", type=Path, help="carpeta con los .hcp extraídos")
    parser.add_argument("--salida", type=Path, required=True, help="carpeta nueva para este lote")
    parser.add_argument("--reanudar", action="store_true", help="retomar la carpeta del mismo lote")
    args = parser.parse_args()
    try:
        return run_batch(args.fase, args.datos, args.salida, args.reanudar)
    except KeyboardInterrupt:
        print("Lote interrumpido. Usa --reanudar con los mismos argumentos para continuar.")
        return 130
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
