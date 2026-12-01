import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fhcp import cycle_cost, inventory, load_hcp, verify_cycle


EXAMPLE = Path(__file__).with_name("ejemplo.hcp")


class TestFHCP(unittest.TestCase):
    def setUp(self):
        self.graph = load_hcp(EXAMPLE)

    def test_lector(self):
        self.assertEqual((self.graph.n, self.graph.edge_count), (6, 9))
        self.assertEqual(self.graph.labels, (1, 2, 3, 4, 5, 6))
        self.assertEqual(self.graph.neighbors[0], {1, 3, 4})
        self.assertIn(0, self.graph.neighbors[1])
        self.assertEqual(self.graph.sha256, hashlib.sha256(EXAMPLE.read_bytes()).hexdigest())

    def test_ciclo_valido_en_ambos_sentidos(self):
        route = (0, 1, 2, 5, 4, 3)
        self.assertEqual(cycle_cost(self.graph, route), 0)
        self.assertTrue(verify_cycle(self.graph, route))
        self.assertTrue(verify_cycle(self.graph, route[::-1]))

    def test_camino_sin_cierre(self):
        route = (2, 1, 0, 3, 5, 4)
        self.assertTrue(all(v in self.graph.neighbors[u] for u, v in zip(route, route[1:])))
        self.assertEqual(cycle_cost(self.graph, route), 1)
        self.assertFalse(verify_cycle(self.graph, route))

    def test_permutaciones_invalidas(self):
        for route in ((0, 1, 2, 5, 4), (0, 1, 2, 5, 4, 4), (0, 1, 2, 5, 4, 6)):
            with self.subTest(route=route):
                self.assertFalse(verify_cycle(self.graph, route))
                with self.assertRaises(ValueError):
                    cycle_cost(self.graph, route)

    def test_arista_repetida_y_archivo_truncado(self):
        source = EXAMPLE.read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "malformado.hcp"
            path.write_text(source.replace("-1", "2 1\n-1"), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "arista repetida"):
                load_hcp(path)
            path.write_text(source.split("-1")[0], encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "falta el terminador"):
                load_hcp(path)

    def test_inventario_con_archivo_de_prueba(self):
        with tempfile.TemporaryDirectory() as folder, patch(
            "fhcp.EXPECTED_INSTANCES", {1: ("prueba", 6, 9)}
        ):
            root = Path(folder)
            nested = root / "datos"
            nested.mkdir()
            path = nested / "Graph1.hcp"
            path.write_bytes(EXAMPLE.read_bytes())
            self.assertEqual(inventory(root), [{
                "id_fhcp": 1,
                "fase": "prueba",
                "archivo": "datos/Graph1.hcp",
                "nombre_hcp": "Envelope graph",
                "vertices": 6,
                "aristas": 9,
                "sha256": self.graph.sha256,
            }])
            path.unlink()
            with self.assertRaisesRegex(ValueError, "Faltan instancias"):
                inventory(root)


if __name__ == "__main__":
    unittest.main()
