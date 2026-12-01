import argparse
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path

from crawler import (
    Blocked, COLUMNS, CrawlError, Crawler, Document,
    discover_links, extract_anime, normalize_url, parse_args, write_csv,
)


def ficha(title="Serie &amp; ejemplo", summary="Un viaje, con &quot;amigos&quot;.", extra=""):
    return f'''<html><article class="anime-single">
      <h1 class="title">{title}</h1>
      <p class="genres"><span><a href="/directorio?genero=accion">Acci&oacute;n</a></span>
        <a href="/directorio?genero=aventura">Aventuras</a>
        <a href="/directorio?genero=accion">Acci&oacute;n</a></p>
      <p class="sinopsis">{summary}<br>Segunda parte.</p>
    </article><aside><p class="sinopsis">Texto ajeno</p></aside>{extra}</html>'''


class FakeHTTP:
    def __init__(self, pages):
        self.pages = pages
        self.calls = []
        self.requests = 0

    def load_robots(self, data_dir):
        pass

    def get(self, url):
        self.calls.append(url)
        self.requests += 1
        value = self.pages[url]
        if isinstance(value, Exception):
            raise value
        return value.encode("utf-8"), "utf-8", url


class ExtractionTests(unittest.TestCase):
    def test_fields_entities_nested_tags_and_scope(self):
        anime = extract_anime(Document(ficha()))
        self.assertEqual(anime.titulo, "Serie & ejemplo")
        self.assertEqual(anime.resena, 'Un viaje, con "amigos". Segunda parte.')
        self.assertEqual(anime.generos, ["Acción", "Aventuras"])

    def test_incomplete_and_placeholder_are_not_records(self):
        for html in ("<h1>Directorio</h1>", ficha().replace('class="genres"', 'class="otro"'),
                     ficha(summary="Nuestro equipo esta ocupado, no tenemos un resumen aun.")):
            with self.subTest(html=html[:50]), self.assertRaises(CrawlError):
                extract_anime(Document(html))

    def test_double_encoded_entities_are_plain_text(self):
        anime = extract_anime(Document(ficha(
            title="JoJo&amp;#039;s &amp;deg;",
            summary="La &amp;quot;historia&amp;quot;.",
        )))
        self.assertEqual(anime.titulo, "JoJo's °")
        self.assertEqual(anime.resena, 'La "historia". Segunda parte.')

    def test_urls_are_normalized_and_scoped(self):
        self.assertEqual(normalize_url("/anime/serie/?utm_source=x#episodes"), "https://tioanime.com/anime/serie")
        self.assertEqual(normalize_url("/directorio?p=01"), "https://tioanime.com/directorio")
        self.assertEqual(normalize_url("/directorio?p=2&genero=accion"),
                         "https://tioanime.com/directorio?genero=accion&p=2")
        for url in ("https://evil.test/anime/a", "https://tioanime.com.evil.test/anime/a", 
                    "https://user@tioanime.com/anime/a", "/ver/serie-1", "javascript:alert(1)",
                    "/directorio?p=-1", "/directorio?q=a", "#", "/directorio?genero="):
            with self.subTest(url=url):
                self.assertIsNone(normalize_url(url))

    def test_discovery_ignores_comments_scripts_ads_episodes_duplicates(self):
        html = '''<a href="/anime/dos">Dos</a><a href="/anime/dos#x">Dos</a>
          <a href="/directorio?genero=accion">Acción</a>
          <a href="/directorio?p=2" rel="next">Siguiente</a>
          <!-- <a href="/anime/comentado">No existe</a> -->
          <script>var x='<a href="/anime/script">JS</a>';</script>
          <a href="https://otro.test/anime/ad">Anuncio</a>
          <a href="/anime/no-seguir" rel="nofollow">No</a><a href="/ver/dos-1">Episodio</a>'''
        self.assertEqual(discover_links(Document(html), "https://tioanime.com/anime/uno"), [
            "https://tioanime.com/anime/dos", "https://tioanime.com/directorio?genero=accion",
            "https://tioanime.com/directorio?p=2",
        ])

    def test_csv_preserves_quotes_accents_and_exact_columns(self):
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "animes.csv"
            write_csv(output, {"url": {"titulo": "Serie, edición", "resena": 'Una "reseña"\ncon saltos',
                                       "generos": ["Acción", "Fantasía"]}})
            self.assertTrue(output.read_bytes().startswith(b"\xef\xbb\xbf"))
            with output.open(encoding="utf-8-sig", newline="") as stream:
                reader = csv.DictReader(stream)
                rows = list(reader)
                self.assertEqual(reader.fieldnames, list(COLUMNS))
            self.assertEqual(rows[0]["reseña"], 'Una "reseña"\ncon saltos')
            self.assertEqual(rows[0]["generos"], "Acción | Fantasía")

    def test_cli_enforces_requested_range(self):
        self.assertEqual(parse_args([]).limite, 500)
        for args in (["--limite", "499"], ["--limite", "1001"], ["--pausa", "0"]):
            with self.subTest(args=args), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                parse_args(args)


class TraversalTests(unittest.TestCase):
    def make_args(self, folder, limit=2, max_pages=50):
        return argparse.Namespace(url="https://tioanime.com/", limite=limit,
                                  salida=Path(folder) / "animes.csv", datos=Path(folder),
                                  pausa=1.0, timeout=5.0, reintentos=0, max_paginas=max_pages)

    def test_traversal_resume_and_related_links(self):
        home, directory = "https://tioanime.com/", "https://tioanime.com/directorio"
        one, two = "https://tioanime.com/anime/uno", "https://tioanime.com/anime/dos"
        pages = {home: '<a href="/anime/uno">Uno</a>', directory: '<a href="/anime/dos">Dos</a>',
                 one: ficha("Uno", extra='<a href="/anime/dos">Relacionado</a>'), two: ficha("Dos")}
        with tempfile.TemporaryDirectory() as folder:
            first = Crawler(self.make_args(folder, max_pages=2))
            first.http = FakeHTTP(pages)
            self.assertEqual(first.run(), 2)
            self.assertEqual(len(first.records), 1)
            second = Crawler(self.make_args(folder))
            second.http = FakeHTTP(pages)
            self.assertEqual(second.run(), 0)
            self.assertEqual(second.http.calls, [two])
            self.assertEqual(len(second.records), 2)
            self.assertTrue(json.loads((Path(folder) / "reporte.json").read_text())["objetivo_cumplido"])
            sources = json.loads((Path(folder) / "fuentes.json").read_text())
            self.assertTrue(all((Path(folder) / source["html"]).exists() for source in sources))

    def test_block_is_checkpointed_and_never_bypassed(self):
        home = "https://tioanime.com/"
        with tempfile.TemporaryDirectory() as folder:
            crawler = Crawler(self.make_args(folder))
            crawler.http = FakeHTTP({home: Blocked("HTTP 403")})
            self.assertEqual(crawler.run(), 2)
            state = json.loads((Path(folder) / "estado.json").read_text())
            self.assertEqual(state["indices_pendientes"][0], home)
            self.assertEqual(state["visitadas"], [])

    def test_duplicate_title_does_not_count_twice(self):
        home, directory = "https://tioanime.com/", "https://tioanime.com/directorio"
        one, two = "https://tioanime.com/anime/uno", "https://tioanime.com/anime/alias"
        pages = {home: '<a href="/anime/uno">Uno</a><a href="/anime/alias">Alias</a>',
                 directory: "", one: ficha("Igual"), two: ficha("IGUAL")}
        # Eliminar directorios por genero de esta prueba para agotar el grafo.
        pages[one] = pages[one].replace('/directorio?genero=', '/ignorado?genero=')
        pages[two] = pages[two].replace('/directorio?genero=', '/ignorado?genero=')
        with tempfile.TemporaryDirectory() as folder:
            crawler = Crawler(self.make_args(folder))
            crawler.http = FakeHTTP(pages)
            self.assertEqual(crawler.run(), 2)
            self.assertEqual(len(crawler.records), 1)
            self.assertIn("duplicado", crawler.errors[two])


if __name__ == "__main__":
    unittest.main()
