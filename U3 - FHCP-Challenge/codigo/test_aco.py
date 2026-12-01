import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from unittest.mock import patch

from aco import ACOConfig, construct_route, solve_aco, update_pheromones
from fhcp import cycle_cost, load_hcp, verify_cycle
from search import SearchRun, export_route


class TestACO(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(Path(__file__).with_name("ejemplo.hcp"))

    def test_ciclo_confirmado_por_el_verificador(self):
        result = solve_aco(self.graph, seed=101)
        self.assertTrue(result.success)
        self.assertEqual(result.cost, 0)
        self.assertEqual(result.verified_evaluation, result.evaluations)
        self.assertTrue(verify_cycle(self.graph, result.route))
        self.assertEqual(export_route(self.graph, result), (1, 2, 3, 6, 4, 5))

    def test_evaporacion_depositos_simetria_y_cierre(self):
        run = SearchRun(self.graph, 10, 10)
        initial = 1 / self.graph.n
        pheromone = [[initial] * self.graph.n for _ in range(self.graph.n)]
        route_1 = (0, 1, 2, 5, 4, 3)
        route_2 = (2, 1, 0, 3, 5, 4)
        tours = [(route, cycle_cost(self.graph, route)) for route in (route_1, route_2)]
        update_pheromones(run, pheromone, tours, ACOConfig())

        retained = 0.8 * initial
        self.assertAlmostEqual(pheromone[0][1], retained + 1 / 6 + 1 / 7)
        self.assertAlmostEqual(pheromone[2][4], retained + 1 / 7)
        self.assertAlmostEqual(pheromone[0][5], retained)
        for u in range(self.graph.n):
            for v in range(self.graph.n):
                self.assertEqual(pheromone[u][v], pheromone[v][u])

    def test_tope_parcial_despues_de_una_ronda_completa(self):
        empty = replace(self.graph, neighbors=(frozenset(),) * self.graph.n, edge_count=0)
        with patch("aco.update_pheromones", wraps=update_pheromones) as update:
            result = solve_aco(empty, seed=101, max_evaluations=3, config=ACOConfig(ants=2))
        self.assertEqual((result.stop_reason, result.evaluations, result.cost), ("evaluaciones", 3, 6))
        self.assertFalse(result.success)
        self.assertEqual(set(result.route), set(range(empty.n)))
        update.assert_called_once()
        self.assertEqual(len(update.call_args.args[2]), 2)

    def test_tope_temporal_durante_la_construccion(self):
        pheromone = [[1 / self.graph.n] * self.graph.n for _ in range(self.graph.n)]
        with patch("search.perf_counter_ns", side_effect=[0, 1, 2, 1_000_000_001, 1_000_000_002]):
            run = SearchRun(self.graph, 10, 1)
            route = construct_route(run, pheromone, Random(101), ACOConfig())
            result = run.result()
        self.assertIsNone(route)
        self.assertEqual((result.stop_reason, result.evaluations), ("tiempo", 0))


if __name__ == "__main__":
    unittest.main()
