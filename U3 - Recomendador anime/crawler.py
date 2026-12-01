"""Crawler HTTP de metadatos de TioAnime. Solo utiliza la biblioteca estandar."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import logging
import re
import time
import unicodedata
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html import unescape
from html.parser import HTMLParser
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from urllib.robotparser import RobotFileParser


ORIGIN = "https://tioanime.com"
USER_AGENT = "CatalogoHTTP/1.0 (educational metadata crawler)"
COLUMNS = ("titulo de la serie", "reseña", "generos")
LOG = logging.getLogger("crawler")
VOID_TAGS = frozenset("area base br col embed hr img input link meta param source track wbr".split())


class CrawlError(Exception):
    """Error que se puede explicar al usuario sin un traceback."""


class Blocked(CrawlError):
    """El servidor denego el acceso; el recorrido debe detenerse."""


def normalize_url(href: str, base: str = ORIGIN + "/") -> str | None:
    """Admite solamente inicio, fichas y directorios del mismo sitio."""
    if not href or href.startswith("#"):
        return None
    try:
        parts = urlsplit(urljoin(base, href))
        if (parts.scheme not in {"http", "https"}
                or parts.hostname not in {"tioanime.com", "www.tioanime.com"}
                or parts.username or parts.password or parts.port not in {None, 80, 443}):
            return None
        path = parts.path.rstrip("/") or "/"
        if re.fullmatch(r"/anime/[a-zA-Z0-9_-]+", path):
            return ORIGIN + path
        if path == "/":
            return ORIGIN + "/" if not parts.query else None
        if path != "/directorio":
            return None
        params = dict(parse_qsl(parts.query, keep_blank_values=True))
        if set(params) - {"p", "genero"}:
            return None
        clean: dict[str, str] = {}
        if "genero" in params:
            if not re.fullmatch(r"[a-z0-9-]+", params["genero"]):
                return None
            clean["genero"] = params["genero"]
        if "p" in params:
            if not params["p"].isdigit() or not 1 <= int(params["p"]) <= 10000:
                return None
            if int(params["p"]) > 1:
                clean["p"] = str(int(params["p"]))
        return urlunsplit(("https", "tioanime.com", path, urlencode(clean), ""))
    except ValueError:
        return None


def is_title(url: str) -> bool:
    return urlsplit(url).path.startswith("/anime/")


def clean_text(value: str) -> str:
    # Algunas fichas antiguas publican entidades codificadas mas de una vez.
    for _ in range(3):
        decoded = unescape(value)
        if decoded == value:
            break
        value = decoded
    return " ".join(value.split())


def text_key(value: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", value.casefold())
                   if not unicodedata.combining(c))


@dataclass
class Node:
    tag: str
    attrs: dict[str, str]
    children: list[Node | str] = field(default_factory=list)

    def find_all(self, tag: str | None = None, css_class: str | None = None):
        for child in self.children:
            if isinstance(child, Node):
                if ((tag is None or child.tag == tag)
                        and (css_class is None or css_class in child.attrs.get("class", "").split())):
                    yield child
                yield from child.find_all(tag, css_class)

    def text(self) -> str:
        fragments: list[str] = []

        def walk(node: Node):
            for child in node.children:
                if isinstance(child, str):
                    fragments.append(child)
                elif child.tag not in {"script", "style", "noscript"}:
                    if child.tag in {"br", "p", "div"}:
                        fragments.append(" ")
                    walk(child)
                    if child.tag in {"p", "div"}:
                        fragments.append(" ")

        walk(self)
        return clean_text("".join(fragments))


class Document(HTMLParser):
    """Arbol pequeno para extraer campos sin ejecutar scripts ni leer comentarios."""

    def __init__(self, html: str):
        super().__init__(convert_charrefs=True)
        self.root = Node("document", {})
        self.stack = [self.root]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {key: value or "" for key, value in attrs})
        self.stack[-1].children.append(node)
        if tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                break

    def handle_data(self, data):
        self.stack[-1].children.append(data)


@dataclass(frozen=True)
class Anime:
    titulo: str
    resena: str
    generos: list[str]

    def csv_row(self) -> dict[str, str]:
        return dict(zip(COLUMNS, (self.titulo, self.resena, " | ".join(self.generos))))


def extract_anime(document: Document) -> Anime:
    detail = next(document.root.find_all("article", "anime-single"), None)
    if detail is None:
        raise CrawlError("No se encontro article.anime-single; revisar la estructura del sitio")
    heading = next(detail.find_all("h1", "title"), None)
    synopsis = next(detail.find_all(css_class="sinopsis"), None)
    if synopsis is None:
        synopsis = next(detail.find_all(css_class="synopsis"), None)
    genre_box = next(detail.find_all(css_class="genres"), None)
    title = heading.text() if heading else ""
    summary = synopsis.text() if synopsis else ""
    genres = list(dict.fromkeys(a.text() for a in genre_box.find_all("a") if a.text())) if genre_box else []
    if not title or not summary or not genres:
        raise CrawlError("Ficha incompleta: falta titulo, reseña o generos")
    if "nuestro equipo esta ocupado" in text_key(summary) or "no tenemos un resumen" in text_key(summary):
        raise CrawlError("La ficha publica un aviso de resumen no disponible")
    return Anime(title, summary, genres)


def discover_links(document: Document, base: str) -> list[str]:
    links: dict[str, None] = {}
    for anchor in document.root.find_all("a"):
        if "nofollow" in anchor.attrs.get("rel", "").lower().split():
            continue
        url = normalize_url(anchor.attrs.get("href", ""), base)
        if url and url != base:
            links[url] = None
    return list(links)


class SameSiteRedirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urlsplit(newurl)
        if parts.hostname not in {"tioanime.com", "www.tioanime.com"} or parts.scheme != "https":
            raise Blocked(f"Redireccion fuera del sitio: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class HTTPClient:
    def __init__(self, delay: float, timeout: float, retries: int):
        self.delay = delay
        self.timeout = timeout
        self.retries = retries
        self.opener = build_opener(SameSiteRedirects())
        self.last_request = 0.0
        self.requests = 0
        self.robots: RobotFileParser | None = None

    def get(self, url: str, *, check_robots: bool = True) -> tuple[bytes, str, str]:
        if check_robots and self.robots and not self.robots.can_fetch(USER_AGENT, url):
            raise CrawlError(f"robots.txt no permite recorrer {url}")
        for attempt in range(self.retries + 1):
            time.sleep(max(0.0, self.delay - (time.monotonic() - self.last_request)))
            self.last_request = time.monotonic()
            self.requests += 1
            try:
                request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain;q=0.9"})
                with self.opener.open(request, timeout=self.timeout) as response:
                    content_type = response.headers.get_content_type()
                    if content_type not in {"text/html", "text/plain", "application/xhtml+xml"}:
                        raise CrawlError(f"Tipo de contenido inesperado: {content_type}")
                    body = response.read(5_000_001)
                    if len(body) > 5_000_000:
                        raise CrawlError("Respuesta mayor a 5 MB")
                    return body, response.headers.get_content_charset() or "utf-8", response.geturl()
            except HTTPError as error:
                if error.code in {401, 403}:
                    raise Blocked(f"HTTP {error.code} en {url}; se detuvo el crawler") from error
                if error.code not in {429, 500, 502, 503, 504} or attempt == self.retries:
                    if error.code == 429:
                        raise Blocked("HTTP 429 persistente; reanudar mas tarde") from error
                    raise CrawlError(f"HTTP {error.code}: {url}") from error
                wait = min(60.0, 2.0 ** (attempt + 1))
                retry_after = error.headers.get("Retry-After", "")
                try:
                    wait = max(wait, float(retry_after))
                except ValueError:
                    try:
                        wait = max(wait, (parsedate_to_datetime(retry_after) - datetime.now(timezone.utc)).total_seconds())
                    except (ValueError, TypeError, OverflowError):
                        pass
                if wait > 60:
                    raise Blocked(f"El servidor solicita esperar {wait:.0f} s; reanudar mas tarde") from error
                LOG.warning("HTTP %s; reintento en %.1f s", error.code, wait)
                time.sleep(wait)
            except (URLError, TimeoutError, OSError) as error:
                if attempt == self.retries:
                    raise CrawlError(f"Fallo de red en {url}: {error}") from error
                time.sleep(min(60.0, 2.0 ** (attempt + 1)))
        raise AssertionError("Reintentos agotados")

    def load_robots(self, data_dir: Path):
        url = ORIGIN + "/robots.txt"
        parser = RobotFileParser(url)
        try:
            body, encoding, _ = self.get(url, check_robots=False)
        except CrawlError as error:
            if str(error).startswith("HTTP 404:"):
                body, encoding = b"User-agent: *\nAllow: /\n", "utf-8"
            else:
                raise CrawlError(f"No se pudo verificar robots.txt: {error}") from error
        (data_dir / "robots.txt").write_bytes(body)
        parser.parse(body.decode(encoding, errors="replace").splitlines())
        self.robots = parser
        self.delay = max(self.delay, parser.crawl_delay(USER_AGENT) or 0)
        rate = parser.request_rate(USER_AGENT)
        if rate and rate.requests:
            self.delay = max(self.delay, rate.seconds / rate.requests)


def atomic_json(path: Path, value):
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def write_csv(path: Path, records: dict[str, dict]):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=COLUMNS)
        writer.writeheader()
        for value in records.values():
            writer.writerow(Anime(**value).csv_row())
    temporary.replace(path)


class Crawler:
    def __init__(self, args):
        self.args = args
        self.data_dir = args.datos.resolve()
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.html_dir = self.data_dir / "html"
        self.html_dir.mkdir(exist_ok=True)
        self.checkpoint = self.data_dir / "estado.json"
        self.http = HTTPClient(args.pausa, args.timeout, args.reintentos)
        self.records: dict[str, dict] = {}
        self.visited: set[str] = set()
        self.errors: dict[str, str] = {}
        self.title_queue: deque[str] = deque()
        self.index_queue: deque[str] = deque()
        self.known: set[str] = set()
        self.cache: dict[str, dict[str, str]] = {}
        self.processed = 0
        if self.checkpoint.exists():
            state = json.loads(self.checkpoint.read_text(encoding="utf-8"))
            if state.get("version") != 1:
                raise CrawlError("Version de estado no compatible; usa otra carpeta --datos")
            self.records = state["registros"]
            self.visited = set(state["visitadas"])
            self.errors = state["omisiones"]
            self.cache = state["html"]
            self.title_queue = deque(state["fichas_pendientes"])
            self.index_queue = deque(state["indices_pendientes"])
            self.known = self.visited | set(self.title_queue) | set(self.index_queue)
        if len(self.records) > args.limite:
            raise CrawlError("El estado ya tiene mas registros que --limite; usa otra carpeta --datos")
        self.titles = {text_key(record["titulo"]) for record in self.records.values()}
        self.enqueue(args.url)
        self.enqueue(ORIGIN + "/directorio")

    def enqueue(self, url: str):
        if url not in self.known:
            self.known.add(url)
            (self.title_queue if is_title(url) else self.index_queue).append(url)

    def save(self, status: str):
        atomic_json(self.checkpoint, {
            "version": 1, "registros": self.records, "visitadas": sorted(self.visited),
            "omisiones": self.errors, "html": self.cache,
            "fichas_pendientes": list(self.title_queue), "indices_pendientes": list(self.index_queue),
        })
        write_csv(self.args.salida, self.records)
        atomic_json(self.data_dir / "fuentes.json", [
            {"url": url, "titulo": record["titulo"], "html": self.cache[url]["archivo"]}
            for url, record in self.records.items()
        ])
        atomic_json(self.data_dir / "reporte.json", {
            "estado": status, "fecha_utc": datetime.now(timezone.utc).isoformat(),
            "objetivo": self.args.limite, "registros": len(self.records),
            "objetivo_cumplido": len(self.records) == self.args.limite,
            "paginas_visitadas": len(self.visited), "omisiones": len(self.errors),
            "peticiones_esta_ejecucion": self.http.requests,
            "pendientes": len(self.title_queue) + len(self.index_queue),
            "csv": str(self.args.salida.resolve()),
        })

    def download(self, url: str) -> str:
        cached = self.cache.get(url)
        if cached:
            path = self.data_dir / cached["archivo"]
            if path.exists():
                return path.read_bytes().decode(cached["encoding"], errors="replace")
        body, encoding, final_url = self.http.get(url)
        if normalize_url(final_url) is None:
            raise CrawlError(f"Destino inesperado: {final_url}")
        filename = hashlib.sha256(url.encode()).hexdigest()[:20] + ".html"
        (self.html_dir / filename).write_bytes(body)
        self.cache[url] = {"archivo": "html/" + filename, "encoding": encoding, "url_final": final_url}
        return body.decode(encoding, errors="replace")

    def run(self) -> int:
        current: str | None = None
        queue: deque[str] | None = None
        status = "en_progreso"
        try:
            if len(self.records) < self.args.limite:
                self.http.load_robots(self.data_dir)
            while (self.title_queue or self.index_queue) and len(self.records) < self.args.limite:
                if self.processed >= self.args.max_paginas:
                    break
                queue = self.title_queue if self.title_queue else self.index_queue
                current = queue.popleft()
                if current in self.visited:
                    current = None
                    continue
                try:
                    html = self.download(current)
                    document = Document(html)
                    for link in discover_links(document, current):
                        self.enqueue(link)
                    if is_title(current):
                        anime = extract_anime(document)
                        key = text_key(anime.titulo)
                        if key in self.titles:
                            raise CrawlError("Titulo duplicado; se conserva la primera ficha")
                        self.records[current] = asdict(anime)
                        self.titles.add(key)
                        LOG.info("[%s/%s] %s", len(self.records), self.args.limite, anime.titulo)
                    else:
                        LOG.info("Directorio: %s (%s fichas pendientes)", current, len(self.title_queue))
                except Blocked:
                    raise
                except CrawlError as error:
                    self.errors[current] = str(error)
                    LOG.warning("Omitida %s: %s", current, error)
                    # Ante una caida de red se conserva la URL para reanudar.
                    if str(error).startswith("Fallo de red"):
                        raise
                self.visited.add(current)
                self.processed += 1
                current = None
                self.save("en_progreso")
            status = "completado" if len(self.records) == self.args.limite else "incompleto"
        except KeyboardInterrupt:
            status = "interrumpido"
            LOG.warning("Interrumpido; se puede reanudar con el mismo comando")
        except CrawlError as error:
            status = "detenido"
            LOG.error("%s", error)
        finally:
            if current is not None and queue is not None:
                queue.appendleft(current)
            self.save(status)
        LOG.info("%s: %s/%s registros en %s", status, len(self.records), self.args.limite, self.args.salida)
        return 0 if status == "completado" else 2


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Extrae de 500 a 1000 fichas de TioAnime a CSV mediante HTTP.")
    parser.add_argument("--url", default=ORIGIN + "/", help="Inicio, directorio o ficha de TioAnime")
    parser.add_argument("--limite", type=int, default=500, help="Cantidad final de registros (500 a 1000)")
    parser.add_argument("--salida", type=Path, default=Path("data/animes.csv"))
    parser.add_argument("--datos", type=Path, default=Path("data"), help="Estado, HTML, fuentes y reportes")
    parser.add_argument("--pausa", type=float, default=1.0, help="Segundos minimos entre solicitudes (minimo 1)")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--reintentos", type=int, default=3)
    parser.add_argument("--max-paginas", type=int, default=2500, help="Tope de paginas procesadas por ejecucion")
    args = parser.parse_args(argv)
    args.url = normalize_url(args.url)
    if args.url is None:
        parser.error("--url debe apuntar al inicio, un directorio o una ficha de https://tioanime.com")
    if not 500 <= args.limite <= 1000:
        parser.error("--limite debe estar entre 500 y 1000")
    if args.pausa < 1 or args.timeout <= 0 or args.reintentos < 0 or args.max_paginas <= 0:
        parser.error("Usa pausa >= 1, timeout > 0, reintentos >= 0 y max-paginas > 0")
    return args


def main(argv=None) -> int:
    args = parse_args(argv)
    args.datos.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", handlers=[
        logging.StreamHandler(), logging.FileHandler(args.datos / "crawler.log", encoding="utf-8"),
    ])
    try:
        return Crawler(args).run()
    except (CrawlError, OSError, ValueError, KeyError) as error:
        LOG.error("No se pudo iniciar: %s", error)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
