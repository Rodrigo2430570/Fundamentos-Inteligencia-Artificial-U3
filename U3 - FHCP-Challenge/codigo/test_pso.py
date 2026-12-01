import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fhcp import load_hcp, verify_cycle
from pso import PSOConfig, Particle, move_particle, solve_pso
from random_keys import decode_keys
from search import export_route


class TestPSO(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(Path(__file__).with_name("ejemplo.hcp"))

    def test_velocidad_y_posicion_con_limites(self):
        particle = Particle((0.95, 0.05, 0.5, 0.5), (0.2, -0.2, 0.2, -0.1), (1, 0, 1, 0.7), 2)
        rng = Mock()
        rng.random.return_value = 0.5
        position, velocity = move_particle(particle, (1, 0, 1, 0.6), rng, PSOConfig())
        self.assertEqual(position[:3], (1.0, 0.0, 0.7))
        self.assertEqual(velocity[:3], (0.0, 0.0, 0.2))
        self.assertAlmostEqual(position[3], 0.64)
        self.assertAlmostEqual(velocity[3], 0.14)
        self.assertEqual(rng.random.call_count, 8)
        self.assertEqual(decode_keys(position, 4), (1, 3, 2, 0))

    def test_memorias_sincronas_empates_y_tope_parcial(self):
        def keys_for(route):
            keys = [0.0] * self.graph.n
            for rank, vertex in enumerate(route, start=1):
                keys[vertex] = rank / (self.graph.n + 1)
            return tuple(keys)

        cost_1_a = keys_for((0, 1, 2, 3, 5, 4))
        cost_1_b = keys_for((0, 1, 2, 4, 5, 3))
        cost_1_c = keys_for((0, 1, 5, 2, 3, 4))
        cost_2_b = keys_for((0, 1, 2, 3, 4, 5))
        cost_2_c = keys_for((0, 1, 2, 4, 3, 5))
        cost_3 = keys_for((0, 1, 3, 4, 2, 5))
        proposals = (cost_1_a, cost_1_b, cost_3, cost_1_c, cost_2_b, cost_1_c, cost_1_a)
        zero_velocity = (0.0,) * self.graph.n

        with patch("pso.Random") as random_class, patch(
            "pso.move_particle", side_effect=[(p, zero_velocity) for p in proposals],
        ) as move:
            random_class.return_value.random.side_effect = cost_3 + cost_2_b + cost_2_c
            random_class.return_value.uniform.return_value = 0.0
            result = solve_pso(self.graph, seed=101, max_evaluations=10, config=PSOConfig(particles=3))

        calls = [call.args for call in move.call_args_list]
        self.assertEqual([args[1] for args in calls], [cost_2_b] * 3 + [cost_1_a] * 4)
        third = calls[5][0]
        self.assertEqual((third.position, third.personal_best, third.personal_cost), (cost_3, cost_2_c, 2))
        first = calls[6][0]
        self.assertEqual((first.position, first.personal_best, first.personal_cost), (cost_1_c, cost_1_a, 1))
        self.assertEqual((result.stop_reason, result.evaluations, result.cost), ("evaluaciones", 10, 1))
        self.assertFalse(result.success)

    def test_ciclo_verificado_despues_de_inicializar(self):
        result = solve_pso(self.graph, seed=105)
        self.assertTrue(result.success)
        self.assertEqual(result.cost, 0)
        self.assertGreater(result.verified_evaluation, PSOConfig().particles)
        self.assertTrue(verify_cycle(self.graph, result.route))
        self.assertEqual(export_route(self.graph, result), (1, 2, 3, 6, 4, 5))


if __name__ == "__main__":
    unittest.main()
