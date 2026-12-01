"""Comprueba el CSV y contrasta cada fila con su HTML local, sin acceso a red."""

import argparse
import csv
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from crawler import COLUMNS, CrawlError, Document, atomic_json, extract_anime, text_key


def validate(csv_path: Path, data_dir: Path, expected: int | None = None) -> dict:
    errors: list[str] = []
    with csv_path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
        columns = reader.fieldnames
    sources = json.loads((data_dir / "fuentes.json").read_text(encoding="utf-8"))
    state = json.loads((data_dir / "estado.json").read_text(encoding="utf-8"))
    if columns != list(COLUMNS):
        errors.append(f"Columnas incorrectas: {columns}")
    if not 500 <= len(rows) <= 1000:
        errors.append(f"Se esperaban entre 500 y 1000 registros; hay {len(rows)}")
    if expected is not None and len(rows) != expected:
        errors.append(f"Se esperaban exactamente {expected} registros")
    if len(sources) != len(rows):
        errors.append("La cantidad de fuentes no coincide con las filas del CSV")
    titles: set[str] = set()
    urls: set[str] = set()
    checked = 0
    for index, row in enumerate(rows):
        line = index + 2
        if any(not row.get(column) or not row[column].strip() for column in COLUMNS) or None in row:
            errors.append(f"Fila {line}: faltan campos o hay columnas adicionales")
            continue
        key = text_key(row[COLUMNS[0]])
        if key in titles:
            errors.append(f"Fila {line}: titulo duplicado")
        titles.add(key)
        if index >= len(sources):
            continue
        source = sources[index]
        url = source["url"]
        if url in urls:
            errors.append(f"Fila {line}: URL duplicada")
        urls.add(url)
        if source["titulo"] != row[COLUMNS[0]]:
            errors.append(f"Fila {line}: titulo distinto en fuentes.json")
        path = (data_dir / source["html"]).resolve()
        if not path.is_relative_to(data_dir.resolve()):
            errors.append(f"Fila {line}: HTML fuera de la carpeta de datos")
            continue
        try:
            encoding = state["html"][url]["encoding"]
            html = path.read_bytes().decode(encoding, errors="replace")
            extracted = extract_anime(Document(html))
            if extracted.csv_row() != row:
                errors.append(f"Fila {line}: los datos no corresponden al HTML guardado")
            else:
                checked += 1
        except (OSError, KeyError, CrawlError) as error:
            errors.append(f"Fila {line}: {error}")
    return {
        "valido": not errors,
        "fecha_utc": datetime.now(timezone.utc).isoformat(),
        "csv": str(csv_path.resolve()),
        "sha256_csv": hashlib.sha256(csv_path.read_bytes()).hexdigest(),
        "registros": len(rows), "titulos_unicos": len(titles),
        "urls_unicas": len(urls), "filas_contrastadas_con_html": checked,
        "columnas": columns, "errores": errors,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=Path("data/animes.csv"))
    parser.add_argument("--datos", type=Path, default=Path("data"))
    parser.add_argument("--esperados", type=int)
    args = parser.parse_args()
    try:
        report = validate(args.csv, args.datos, args.esperados)
        atomic_json(args.datos / "validacion.json", report)
    except (OSError, ValueError, KeyError) as error:
        print(f"No se pudo validar: {error}")
        return 2
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if report["valido"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
