"""Carga HCP/EDGE_LIST y comprueba recorridos en grafos no dirigidos."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from numbers import Integral
from pathlib import Path


@dataclass(frozen=True)
class Graph:
    name: str
    labels: tuple[int, ...]
    neighbors: tuple[frozenset[int], ...]
    edge_count: int
    sha256: str

    @property
    def n(self) -> int:
        return len(self.labels)


def load_hcp(path: str | Path) -> Graph:
    """Lee un archivo FHCP con etiquetas externas 1..n e índices 0..n−1."""
    path = Path(path)
    raw = path.read_bytes()
    lines = enumerate(raw.decode("utf-8-sig").splitlines(), start=1)
    header: dict[str, str] = {}

    for line_number, line in lines:
        line = line.strip()
        if not line:
            continue
        if line.upper() == "EDGE_DATA_SECTION":
            break
        key, separator, value = line.partition(":")
        if not separator or not key.strip():
            raise ValueError(f"{path}:{line_number}: cabecera HCP inválida")
        key = key.strip().upper()
        if key in header and key != "COMMENT":
            raise ValueError(f"{path}:{line_number}: campo repetido {key}")
        header[key] = value.strip()
    else:
        raise ValueError(f"{path}: falta EDGE_DATA_SECTION")

    if header.get("TYPE", "").upper() != "HCP":
        raise ValueError(f"{path}: se requiere TYPE: HCP")
    if header.get("EDGE_DATA_FORMAT", "").upper() != "EDGE_LIST":
        raise ValueError(f"{path}: se requiere EDGE_DATA_FORMAT: EDGE_LIST")
    try:
        dimension = int(header.get("DIMENSION", ""))
    except ValueError as exc:
        raise ValueError(f"{path}: DIMENSION debe ser un entero positivo") from exc
    if dimension < 1:
        raise ValueError(f"{path}: DIMENSION debe ser un entero positivo")

    neighbors = [set() for _ in range(dimension)]
    edge_count = 0
    for line_number, line in lines:
        line = line.strip()
        if not line:
            continue
        if line == "-1":
            break
        try:
            left, right = map(int, line.split())
        except ValueError as exc:
            raise ValueError(f"{path}:{line_number}: se esperaba un par de enteros o -1") from exc
        if not (1 <= left <= dimension and 1 <= right <= dimension):
            raise ValueError(f"{path}:{line_number}: vértice fuera de 1..{dimension}")
        if left == right:
            raise ValueError(f"{path}:{line_number}: lazo en el vértice {left}")
        u, v = left - 1, right - 1
        if v in neighbors[u]:
            raise ValueError(f"{path}:{line_number}: arista repetida {left} {right}")
        neighbors[u].add(v)
        neighbors[v].add(u)
        edge_count += 1
    else:
        raise ValueError(f"{path}: falta el terminador -1 de la lista de aristas")

    footer = [line.strip().upper() for _, line in lines if line.strip()]
    if footer not in ([], ["EOF"]):
        raise ValueError(f"{path}: se esperaba EOF o el fin del archivo después de -1")

    return Graph(
        name=header.get("NAME") or path.stem,
        labels=tuple(range(1, dimension + 1)),
        neighbors=tuple(frozenset(group) for group in neighbors),
        edge_count=edge_count,
        sha256=hashlib.sha256(raw).hexdigest(),
    )


def is_permutation(graph: Graph, route: Sequence[int]) -> bool:
    """Comprueba longitud, dominio y unicidad de los índices internos."""
    n = graph.n
    return (
        len(route) == n
        and all(isinstance(v, Integral) and not isinstance(v, bool) and 0 <= v < n for v in route)
        and len(set(route)) == n
    )


def cycle_cost(graph: Graph, route: Sequence[int]) -> int:
    """Cuenta conexiones ausentes, incluido el cierre, en una permutación válida."""
    n = graph.n
    if n < 3 or not is_permutation(graph, route):
        raise ValueError("El costo requiere una permutación completa de al menos tres vértices")
    return sum(
        route[(i + 1) % n] not in graph.neighbors[u]
        for i, u in enumerate(route)
    )


def verify_cycle(graph: Graph, route: Sequence[int]) -> bool:
    """Comprueba un ciclo directamente en el grafo, sin llamar a cycle_cost."""
    if graph.n < 3 or not is_permutation(graph, route):
        return False
    for u, v in zip(route, route[1:]):
        if v not in graph.neighbors[u]:
            return False
    return route[0] in graph.neighbors[route[-1]]


# Dimensiones y aristas publicadas por Seeja (2018), Tabla 4.
EXPECTED_INSTANCES = {
    1: ("principal", 66, 99),
    6: ("principal", 94, 142),
    20: ("principal", 174, 261),
    58: ("principal", 396, 595),
    59: ("principal", 400, 40001),
    2: ("piloto", 70, 106),
    72: ("piloto", 460, 52901),
}


def inventory(root: Path, phase: str | None = None) -> list[dict[str, str | int]]:
    """Coteja las instancias del protocolo y registra los bytes leídos."""
    if not root.is_dir():
        raise ValueError(f"{root}: indica una carpeta con los archivos .hcp extraídos")
    expected = {
        graph_id: spec for graph_id, spec in EXPECTED_INSTANCES.items()
        if phase is None or spec[0] == phase
    }
    if not expected:
        raise ValueError(f"Fase desconocida: {phase}")
    selected: dict[int, Path] = {}
    for path in sorted(root.rglob("*")):
        match = re.fullmatch(r"graph\s*([0-9]+)\.hcp", path.name, re.IGNORECASE)
        if match is None or not path.is_file():
            continue
        graph_id = int(match[1])
        if graph_id not in expected:
            continue
        if graph_id in selected:
            raise ValueError(f"Graph {graph_id}: aparecen {selected[graph_id]} y {path}")
        selected[graph_id] = path

    absent = expected.keys() - selected.keys()
    if absent:
        raise ValueError("Faltan instancias: " + ", ".join(f"Graph {i}" for i in sorted(absent)))

    records = []
    for graph_id, (instance_phase, expected_n, expected_m) in expected.items():
        path = selected[graph_id]
        graph = load_hcp(path)
        if (graph.n, graph.edge_count) != (expected_n, expected_m):
            raise ValueError(
                f"{path}: se esperaban {expected_n} vértices y {expected_m} aristas, "
                f"se leyeron {graph.n} y {graph.edge_count}"
            )
        records.append({
            "id_fhcp": graph_id,
            "fase": instance_phase,
            "archivo": path.relative_to(root).as_posix(),
            "nombre_hcp": graph.name,
            "vertices": graph.n,
            "aristas": graph.edge_count,
            "sha256": graph.sha256,
        })
    return records


def main() -> int:
    parser = argparse.ArgumentParser(description="Lector y verificador de grafos FHCP")
    commands = parser.add_subparsers(dest="command", required=True)
    info = commands.add_parser("info", help="mostrar dimensión, aristas y huella de un .hcp")
    info.add_argument("archivo", type=Path)
    verify = commands.add_parser("verificar", help="comprobar un recorrido con etiquetas originales")
    verify.add_argument("archivo", type=Path)
    verify.add_argument("vertices", type=int, nargs="+")
    manifest = commands.add_parser("inventario", help="cotejar las siete instancias y escribir JSON")
    manifest.add_argument("carpeta", type=Path)
    manifest.add_argument("--salida", type=Path, default=Path("inventario_fhcp.json"))
    args = parser.parse_args()

    try:
        if args.command == "inventario":
            records = inventory(args.carpeta)
            payload = json.dumps(records, ensure_ascii=False, indent=2) + "\n"
            args.salida.write_text(payload, encoding="utf-8")
            print(f"{len(records)} instancias cotejadas. Inventario: {args.salida}")
            return 0

        graph = load_hcp(args.archivo)
        if args.command == "info":
            print(f"{graph.name}: {graph.n} vértices, {graph.edge_count} aristas")
            print(f"SHA-256: {graph.sha256}")
            return 0

        route = tuple(label - 1 for label in args.vertices)
        if graph.n < 3 or not is_permutation(graph, route):
            print("Recorrido inválido: debe incluir exactamente una vez cada vértice y tener al menos tres")
            return 1
        valid = verify_cycle(graph, route)
        print(f"Ciclo hamiltoniano: {'sí' if valid else 'no'}. Conexiones ausentes: {cycle_cost(graph, route)}")
        return 0 if valid else 1
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Error: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
