import unittest
from dataclasses import replace
from pathlib import Path
from random import Random
from unittest.mock import patch

from bee_colony import ABCConfig, FoodSource, guided_swap, solve_abc
from fhcp import load_hcp, verify_cycle
from search import export_route


class TestABC(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(Path(__file__).with_name("ejemplo.hcp"))

    def test_encuentra_y_verifica_ciclo_despues_de_inicializar(self):
        result = solve_abc(self.graph, seed=101)
        self.assertTrue(result.success)
        self.assertEqual(result.cost, 0)
        self.assertGreater(result.verified_evaluation, ABCConfig().sources)
        self.assertTrue(verify_cycle(self.graph, result.route))
        self.assertEqual(export_route(self.graph, result), (1, 2, 3, 6, 4, 5))

    def test_swap_guiado_y_fuentes_identicas(self):
        route = (0, 1, 2, 3, 4)
        donor = (0, 3, 1, 4, 2)
        candidate = guided_swap(route, donor, Random(1))
        changed = [i for i, value in enumerate(route) if candidate[i] != value]
        self.assertEqual(sorted(candidate), list(route))
        self.assertEqual(len(changed), 2)
        self.assertTrue(any(candidate[i] == donor[i] for i in changed))

        fallback = guided_swap(route, route, Random(1))
        self.assertEqual(sorted(fallback), list(route))
        self.assertEqual(sum(u != v for u, v in zip(route, fallback)), 2)

    def test_empate_empeoramiento_y_mejora_estricta(self):
        original = (0, 1, 2)
        alternate = (1, 0, 2)
        source = FoodSource(original, 2)
        source.consider(alternate, 2)
        self.assertEqual((source.route, source.cost, source.trials), (alternate, 2, 1))
        source.consider(original, 3)
        self.assertEqual((source.route, source.cost, source.trials), (alternate, 2, 2))
        source.consider(original, 1)
        self.assertEqual((source.route, source.cost, source.trials), (original, 1, 0))

    def test_fases_observadoras_reemplazo_y_tope(self):
        empty = replace(self.graph, neighbors=(frozenset(),) * self.graph.n, edge_count=0)
        config = ABCConfig(sources=2, limit=1)
        first = tuple(range(empty.n))
        second = first[::-1]
        replacement = first[1:] + first[:1]
        with patch("bee_colony.Random") as random_class, patch(
            "bee_colony.guided_swap", side_effect=lambda route, donor, rng: donor
        ) as move:
            rng = random_class.return_value
            rng.sample.side_effect = (first, second, replacement)
            rng.randrange.return_value = 0
            rng.choices.side_effect = ([0], [0])
            rng.choice.side_effect = lambda candidates: candidates[0]
            result = solve_abc(empty, seed=101, max_evaluations=8, config=config)

        self.assertEqual((result.stop_reason, result.evaluations, result.cost), ("evaluaciones", 8, empty.n))
        self.assertFalse(result.success)
        self.assertEqual(result.route, first)
        self.assertEqual(rng.sample.call_count, 3)
        self.assertEqual(rng.choices.call_count, 2)
        self.assertEqual(rng.choices.call_args.kwargs["weights"], [1 / 7, 1 / 7])
        rng.choice.assert_called_once_with([0])
        self.assertEqual(move.call_args_list[-1].args[:2], (replacement, second))


if __name__ == "__main__":
    unittest.main()
