import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from fhcp import load_hcp, verify_cycle
from sa import SAConfig, solve_sa
from search import export_route


class TestSA(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(Path(__file__).with_name("ejemplo.hcp"))

    def test_ciclo_verificado_despues_de_inicializar(self):
        result = solve_sa(self.graph, seed=101)
        self.assertTrue(result.success)
        self.assertEqual(result.cost, 0)
        self.assertGreater(result.verified_evaluation, 1)
        self.assertEqual(result.verified_evaluation, result.evaluations)
        self.assertTrue(verify_cycle(self.graph, result.route))
        self.assertEqual(export_route(self.graph, result), (1, 2, 3, 6, 4, 5))

    def test_bloques_y_tope_de_evaluaciones(self):
        empty = replace(self.graph, neighbors=(frozenset(),) * self.graph.n, edge_count=0)
        config = SAConfig()
        cases = (
            (101, config.initial_temperature),
            (102, config.initial_temperature * config.alpha),
            (10_000, config.final_temperature),
        )
        for limit, expected_temperature in cases:
            with self.subTest(limit=limit):
                result = solve_sa(empty, seed=101, max_evaluations=limit)
                self.assertEqual(result.stop_reason, "evaluaciones")
                self.assertEqual(result.evaluations, limit)
                self.assertEqual(result.final_temperature, expected_temperature)
                self.assertFalse(result.success)

    def test_aceptacion_de_empeoramiento_y_conservacion_del_mejor(self):
        initial = (2, 1, 0, 3, 5, 4)
        worse = (1, 2, 0, 3, 5, 4)

        def exchange_first_two(route, rng):
            return (route[1], route[0], *route[2:])

        for draw, expected_current in ((0.79, worse), (0.81, initial)):
            with self.subTest(draw=draw), patch("sa.Random") as random_class, patch(
                "sa.swap", side_effect=exchange_first_two
            ) as swap:
                rng = random_class.return_value
                rng.sample.return_value = initial
                rng.random.return_value = draw
                result = solve_sa(self.graph, seed=101, max_evaluations=3)
                self.assertEqual(swap.call_args_list[1].args[0], expected_current)
                self.assertEqual((result.route, result.cost), (initial, 1))


if __name__ == "__main__":
    unittest.main()
