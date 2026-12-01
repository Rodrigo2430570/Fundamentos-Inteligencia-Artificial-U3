import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fhcp import cycle_cost, load_hcp, verify_cycle
from ga import GAConfig, ox1, solve_ga
from search import SearchRun, export_route


class TestGA(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(Path(__file__).with_name("ejemplo.hcp"))

    def test_ox1_usa_orden_circular(self):
        first = (1, 2, 3, 4, 5, 6)
        second = (4, 1, 6, 2, 5, 3)
        self.assertEqual(ox1(first, second, 2, 3), (6, 2, 3, 4, 5, 1))

    def test_encuentra_ciclo_despues_de_inicializar(self):
        result = solve_ga(self.graph, seed=101)
        self.assertTrue(result.success)
        self.assertEqual(result.cost, 0)
        self.assertGreater(result.verified_evaluation, GAConfig().population_size)
        self.assertEqual(result.verified_evaluation, result.evaluations)
        self.assertTrue(verify_cycle(self.graph, result.route))
        self.assertEqual(export_route(self.graph, result), (1, 2, 3, 6, 5, 4))

    def test_presupuesto_a_media_generacion(self):
        empty = replace(self.graph, neighbors=(frozenset(),) * self.graph.n, edge_count=0)
        result = solve_ga(empty, seed=7, max_evaluations=42)
        self.assertEqual((result.stop_reason, result.evaluations), ("evaluaciones", 42))
        self.assertEqual(len(result.evaluation_times_ns), 42)
        self.assertEqual(cycle_cost(empty, result.route), empty.n)
        self.assertFalse(result.success)

    def test_ultima_evaluacion_puede_confirmar_ciclo(self):
        run = SearchRun(self.graph, 1, 10)
        self.assertEqual(run.evaluate((0, 1, 2, 5, 4, 3)), 0)
        self.assertEqual(run.result().verified_evaluation, 1)

    def test_evaluacion_fuera_de_plazo_no_se_admite(self):
        with patch("search.perf_counter_ns", side_effect=[0, 1, 1_000_000_001, 1_000_000_002]):
            run = SearchRun(self.graph, 10, 1)
            self.assertIsNone(run.evaluate((0, 1, 2, 5, 4, 3)))
            result = run.result()
        self.assertEqual((result.stop_reason, result.evaluations), ("tiempo", 1))
        self.assertEqual(result.evaluation_times_ns, ())
        self.assertIsNone(result.route)
        self.assertFalse(result.success)

    def test_verificacion_fuera_de_plazo_no_cuenta_como_exito(self):
        with patch("search.perf_counter_ns", side_effect=[0, 1, 2, 1_000_000_001, 1_000_000_002]):
            run = SearchRun(self.graph, 10, 1)
            self.assertEqual(run.evaluate((0, 1, 2, 5, 4, 3)), 0)
            result = run.result()
        self.assertEqual((result.stop_reason, result.cost), ("tiempo", 0))
        self.assertFalse(result.success)


if __name__ == "__main__":
    unittest.main()
