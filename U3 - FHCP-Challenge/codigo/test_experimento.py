import csv
import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import experimento
from fhcp import EXPECTED_INSTANCES, inventory, load_hcp, verify_cycle


EXAMPLE = Path(__file__).with_name("ejemplo.hcp")


class TestExperimento(unittest.TestCase):
    def test_planes_oficiales(self):
        for phase, size in (("piloto", 24), ("principal", 600)):
            with self.subTest(phase=phase):
                records = [
                    {"id_fhcp": graph_id, "fase": phase}
                    for graph_id, spec in EXPECTED_INSTANCES.items() if spec[0] == phase
                ]
                plan = experimento.make_plan(phase, records)
                self.assertEqual(len(plan), size)
                self.assertEqual(plan, experimento.make_plan(phase, records))
                combinations = set()
                for job in plan:
                    graph_id = job["id_fhcp"]
                    seed = job["semilla_base"]
                    self.assertEqual(job["semilla_efectiva"], graph_id * 100_000 + seed)
                    self.assertEqual((job["max_evaluaciones"], job["max_segundos"]), (10_000, 10.0))
                    combinations.add((graph_id, seed, job["algoritmo"]))
                self.assertEqual(len(combinations), size)

    def test_inventario_por_fase(self):
        with TemporaryDirectory() as temp, patch("fhcp.EXPECTED_INSTANCES", {
            2: ("piloto", 6, 9), 1: ("principal", 6, 9),
        }):
            data = Path(temp)
            (data / "Graph2.hcp").write_bytes(EXAMPLE.read_bytes())
            records = inventory(data, "piloto")
            self.assertEqual([record["id_fhcp"] for record in records], [2])
            with self.assertRaisesRegex(ValueError, "Graph 1"):
                inventory(data)

    def test_demo_registra_error_y_reanuda_misma_semilla(self):
        graph = load_hcp(EXAMPLE)
        solver, config = experimento.METHODS["SA"]

        def fail(*args, **kwargs):
            raise RuntimeError("Error de prueba")

        with TemporaryDirectory() as temp, redirect_stdout(io.StringIO()):
            output = Path(temp) / "demo"
            with patch.dict(experimento.METHODS, {"SA": (fail, config)}):
                self.assertEqual(experimento.run_batch("demo", None, output, False), 1)
            self.assertEqual(experimento.run_batch("demo", None, output, True), 0)
            self.assertEqual(experimento.run_batch("demo", None, output, True), 0)

            with (output / "corridas.csv").open(newline="", encoding="utf-8") as stream:
                rows = list(csv.DictReader(stream))
            self.assertEqual(len(rows), 7)
            self.assertEqual([int(row["orden_real"]) for row in rows], list(range(1, 8)))
            sa_attempts = [row for row in rows if row["algoritmo"] == "SA"]
            self.assertEqual([row["intento"] for row in sa_attempts], ["1", "2"])
            self.assertEqual([row["semilla_efectiva"] for row in sa_attempts], ["101", "101"])
            self.assertEqual(sa_attempts[0]["motivo_parada"], "error")
            for row in rows:
                detail = json.loads((output / row["detalle_json"]).read_text(encoding="utf-8"))
                if detail["motivo_parada"] == "error":
                    self.assertIn("Error de prueba", detail["error"])
                    continue
                self.assertTrue(detail["exito"])
                self.assertEqual(detail["costo_normalizado"], 0)
                self.assertTrue(verify_cycle(graph, tuple(label - 1 for label in detail["ruta"])))
                self.assertLessEqual(detail["verificacion_ns"], 10_000_000_000)
                self.assertEqual(detail["evaluacion_ciclo"], detail["evaluaciones"])
                self.assertTrue(detail["parametros"])
                self.assertTrue(detail["mejoras"])


if __name__ == "__main__":
    unittest.main()
