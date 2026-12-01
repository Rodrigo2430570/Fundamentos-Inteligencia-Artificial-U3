import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from de import DEConfig, Individual, solve_de, trial_keys
from fhcp import load_hcp, verify_cycle
from random_keys import decode_keys
from search import export_route


class TestDE(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(Path(__file__).with_name("ejemplo.hcp"))

    def test_decodifica_empates_y_rechaza_claves_invalidas(self):
        self.assertEqual(decode_keys((0.2, 0.2, 0.8, 0.4), 4), (0, 1, 3, 2))
        self.assertEqual(decode_keys((1, 1, 0, 0), 4), (2, 3, 0, 1))
        for keys in ((0.2,), (0.2, float("nan")), (0.2, float("inf"))):
            with self.subTest(keys=keys), self.assertRaises(ValueError):
                decode_keys(keys, 2)

    def test_tres_donantes_recorte_y_componente_forzada(self):
        population = [
            Individual((0.9, 0.1, 0.4), 3),
            Individual((0.2, 0.3, 0.4), 3),
            Individual((1.0, 0.0, 0.6), 3),
            Individual((0.0, 1.0, 0.2), 3),
        ]
        rng = Mock()
        rng.sample.return_value = [0, 1, 2]
        rng.randrange.return_value = 0
        rng.random.return_value = 0.5
        keys = trial_keys(population, 1, rng, DEConfig(crossover_probability=0))
        self.assertEqual(keys, (1.0, 0.3, 0.4))
        rng.sample.assert_called_once_with(range(3), 3)
        keys = trial_keys(population, 1, rng, DEConfig(crossover_probability=1))
        self.assertEqual(keys[:2], (1.0, 0.0))
        self.assertAlmostEqual(keys[2], 0.6)

    def test_generacion_sincrona_acepta_empates_y_respeta_tope(self):
        empty = replace(self.graph, neighbors=(frozenset(),) * self.graph.n, edge_count=0)
        replacement = (0.0,) * empty.n
        snapshots = []

        def propose(population, index, rng, config):
            snapshots.append(tuple(individual.keys for individual in population))
            return replacement

        with patch("de.trial_keys", side_effect=propose):
            result = solve_de(empty, seed=101, max_evaluations=9, config=DEConfig(population_size=4))

        self.assertEqual((result.stop_reason, result.evaluations, result.cost), ("evaluaciones", 9, 6))
        self.assertFalse(result.success)
        self.assertEqual(len(snapshots), 5)
        self.assertEqual(snapshots[:4], [snapshots[0]] * 4)
        self.assertNotIn(replacement, snapshots[0])
        self.assertEqual(snapshots[4], (replacement,) * 4)

    def test_ciclo_verificado_despues_de_inicializar(self):
        result = solve_de(self.graph, seed=101)
        self.assertTrue(result.success)
        self.assertEqual(result.cost, 0)
        self.assertGreater(result.verified_evaluation, DEConfig().population_size)
        self.assertTrue(verify_cycle(self.graph, result.route))
        self.assertEqual(export_route(self.graph, result), (1, 2, 3, 6, 5, 4))


if __name__ == "__main__":
    unittest.main()
