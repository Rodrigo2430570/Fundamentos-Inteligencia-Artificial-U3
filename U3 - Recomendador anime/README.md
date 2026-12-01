# Crawler HTTP de TioAnime

Proyecto de extracción de datos en Python. El nombre de la carpeta es solo el nombre del proyecto: no implementa un sistema de recomendaciones.

## Colección incluida

La ejecución del 6 de noviembre de 2026 produjo `data/animes.csv` con **500 títulos únicos**, sus reseñas y géneros. Se procesaron 580 páginas y se omitieron 41 fichas incompletas. La validación contrastó las 500 filas con sus HTML originales, sin errores; también pasaron las 10 pruebas automatizadas. Los resultados completos están en `data/reporte.json` y `data/validacion.json`.

## Requisitos y ejecución

Python 3.11 o posterior. No requiere instalar paquetes ni utilizar un navegador.

En PowerShell, desde esta carpeta:

```powershell
python crawler.py
```

La ejecución predeterminada busca **500 títulos únicos con los tres campos completos**. Para ampliar la misma colección a 1000:

```powershell
python crawler.py --limite 1000
```

También puedes elegir la página inicial y la ubicación del resultado:

```powershell
python crawler.py --url https://tioanime.com/directorio --limite 750 --salida data/animes.csv
```

El rango permitido es de 500 a 1000, ambos incluidos. `Ctrl+C` guarda el progreso; ejecutar el mismo comando lo reanuda. Al aumentar el límite, se conservan los registros existentes. Para iniciar una colección independiente, utiliza otro `--datos` y otro `--salida`.

## Flujo de extracción

1. **Extraer la página por HTTP.** Consulta `robots.txt`, utiliza un User-Agent identificable y mantiene al menos un segundo entre solicitudes. Respeta un Crawl-delay o Request-rate mayor si está indicado. No descarga imágenes, episodios, videos ni scripts.
2. **Obtener y conservar el HTML.** Descarga cada documento con `urllib.request` y guarda sus bytes en `data/html/`. Analiza el HTML con `html.parser`; no ejecuta JavaScript.
3. **Extraer datos y exportar.** En cada `article.anime-single` obtiene `h1.title`, `.sinopsis` y los enlaces de `.genres`. Limpia espacios, decodifica entidades HTML (incluidas las codificadas dos veces por el sitio) y escribe el CSV después de cada página procesada.
4. **Descubrir otras URL y repetir.** Recoge enlaces a `/anime/...`, directorios por género y su paginación. Prioriza las fichas pendientes antes de abrir otro directorio. El conjunto de URL conocidas evita ciclos; también elimina títulos duplicados.

La ficha inspeccionada contiene una sección de relacionados comentada, sin enlaces activos. El crawler recoge los enlaces directos a otras fichas cuando existen y utiliza los directorios por género como otra vía para encontrar títulos que comparten género. Esto no implica similitud semántica ni calcula recomendaciones. El directorio general permite ampliar el recorrido cuando las fichas no enlazan suficientes títulos. Las fichas pueden corresponder a series, películas, OVA o especiales, según el catálogo del sitio.

## Archivos generados

| Archivo | Contenido |
| --- | --- |
| `data/animes.csv` | Solo `titulo de la serie`, `reseña`, `generos` |
| `data/html/*.html` | HTML original descargado por URL |
| `data/fuentes.json` | URL, título y ruta del HTML de cada fila aceptada, en el mismo orden del CSV |
| `data/estado.json` | Registros, URL visitadas, pendientes, omisiones y mapa de archivos HTML |
| `data/reporte.json` | Estado del recorrido, cantidad conseguida y cumplimiento del objetivo |
| `data/validacion.json` | Resultado de la comprobación del CSV contra los HTML originales |
| `data/robots.txt` | Reglas consultadas al iniciar la ejecución |
| `data/crawler.log` | Progreso, avisos y errores |

El CSV usa comas como separador de columnas, comillas cuando son necesarias y UTF-8 con BOM para conservar acentos al abrirlo en Excel. Los géneros de una fila se separan con ` | `. Las URL se guardan aparte para mantener las **tres columnas solicitadas**.

Las fichas sin título, reseña o géneros, así como los avisos de resumen no disponible, se registran como omisiones. No se inventan ni completan reseñas. Una reseña breve publicada por el sitio se conserva tal como está, sin imponer una longitud mínima.

## Opciones

```text
--url             Página de inicio, directorio o ficha del dominio TioAnime
--limite          Objetivo total: 500 a 1000 (predeterminado: 500)
--salida          CSV de salida (predeterminado: data/animes.csv)
--datos           Carpeta de HTML, progreso e informes (predeterminado: data)
--pausa           Segundos mínimos entre solicitudes (mínimo y predeterminado: 1)
--timeout         Tiempo máximo por solicitud en segundos (predeterminado: 30)
--reintentos      Reintentos ante fallos temporales (predeterminado: 3)
--max-paginas     Tope de páginas procesadas por ejecución (predeterminado: 2500)
```

La descarga de cientos de fichas puede tardar varios minutos. Ante HTTP 401/403 o un 429 persistente, el crawler se detiene y conserva el progreso. También se detiene si pierde conectividad. Los errores 404 y las fichas incompletas se omiten. El código de salida es `0` cuando alcanza el objetivo y `2` si queda incompleto o se interrumpe; `reporte.json` distingue esos estados. No elude bloqueos ni utiliza proxies.

Si cambia la estructura de TioAnime, revisa `extract_anime()` y vuelve a comprobar los selectores con el HTML conservado. Los registros y la calidad del texto dependen de lo publicado por el sitio.

## Pruebas sin conexión

```powershell
python -m unittest discover -s tests -v
```

Las pruebas comprueban extracción de campos, entidades y acentos, ámbito de URL, enlaces comentados, CSV con comillas y saltos de línea, reanudación, deduplicación y conservación del progreso ante bloqueos. Utilizan HTML sintético y no hacen solicitudes de red.

Para verificar una colección terminada sin volver a descargar páginas:

```powershell
python validar_csv.py --esperados 500
```

Esta validación comprueba el rango de filas, las tres columnas exactas, campos completos, títulos y URL únicos, y que cada fila corresponda al HTML original guardado. Escribe `data/validacion.json` con los resultados y la huella SHA-256 del CSV.
