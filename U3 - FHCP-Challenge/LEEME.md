# Práctica de metaheurísticas en el FHCP Challenge

## Contenido de la entrega

- `Informe_FHCP_final.docx` contiene el informe técnico, los resultados, las gráficas, el contraste con el FHCP y las referencias.
- `codigo/` contiene los seis métodos, el lector, el evaluador, el verificador, el ejecutor integrado y sus pruebas. `ejemplo.hcp` es el grafo de demostración del proyecto.
- `datos_fhcp/` contiene las siete copias de instancias usadas para el piloto y el lote principal, junto con sus huellas SHA-256.
- `evidencias/` contiene los ZIP de resultados del piloto y del lote principal. Cada ZIP incluye el manifiesto `lote.json`, el CSV de corridas, los detalles por intento y las notas de procedencia.
- `analisis/` contiene las tablas CSV, las figuras originales del informe y el script que las obtiene de las evidencias del lote principal.

## Ejecutar en la computadora

1. Extrae **todo** el ZIP. Abre una terminal en la carpeta extraída que contiene este archivo y entra en `codigo`.
2. Se requiere Python 3.10 o posterior. El ejecutor y las pruebas usan la biblioteca estándar. En Windows sustituye `python3` por `py -3` si ese es el comando disponible.
3. Ejecuta las pruebas y la demostración.

```text
cd codigo
python3 -m unittest -v
python3 experimento.py demo --salida resultados_demo
```

La demostración ejecuta seis corridas sobre `ejemplo.hcp`. Con la copia verificada, las seis devolvieron un ciclo válido con `costo=0` y `exito=true`. Los resultados de este grafo de prueba tienen su propia fase `demo`.

4. Desde esa misma carpeta `codigo`, ejecuta uno de estos comandos según la fase. `../datos_fhcp` apunta a la carpeta incluida con los siete `.hcp`.

```text
python3 experimento.py piloto --datos ../datos_fhcp --salida resultados_piloto
python3 experimento.py principal --datos ../datos_fhcp --salida resultados_principal
```

El piloto usa 24 corridas en los grafos 2 y 72. El lote principal ejecuta 600 en los grafos 1, 6, 20, 58 y 59. Cada corrida puede consumir hasta 10 000 evaluaciones o 10 s de búsqueda. El lote principal puede requerir hasta aproximadamente 100 minutos de búsqueda más la carga y escritura de archivos. Corre los lotes secuencialmente. El informe usa las evidencias ya incluidas. Correr el lote principal en otra computadora es opcional y puede cambiar los tiempos, cuántas evaluaciones se completan y, cuando interviene el tope temporal, las rutas obtenidas.

El ejecutor requiere una carpeta nueva para iniciar un lote. Para reanudar uno interrumpido, usa su misma carpeta de salida y añade `--reanudar` al comando original con la misma entrada y entorno.

## Leer una corrida

En `corridas.csv`, `exito` indica si se verificó un ciclo dentro del presupuesto. `motivo_parada` distingue ciclo verificado, tope de evaluaciones y tope de tiempo. `costo` cuenta las conexiones ausentes con el cierre incluido y `costo_normalizado` guarda `costo / n`. Los tiempos se guardan en nanosegundos. `detalle_json` apunta al registro individual, cuyo campo `ruta` contiene el arreglo de etiquetas originales en orden de visita. Una ruta con costo positivo es la mejor candidata incompleta observada en esa corrida.

## Regenerar tablas y gráficas

Desde la carpeta raíz extraída, con Matplotlib instalado, ejecuta:

```text
python3 analisis/analizar_resultados.py evidencias/resultados_principal_hcup.zip --salida analisis_regenerado
```

Para instalar la dependencia en el entorno de Python que usarás para el análisis, ejecuta `python3 -m pip install -r analisis/requirements.txt`. Se comprobó con Matplotlib 3.10.8. El script reconstruye dos tablas CSV y cuatro gráficas a partir de los registros incluidos.

## Procedencia de los grafos

Las instancias de Flinders se tomaron del directorio `problems/hcp` del repositorio Hcup. Los siete archivos incluidos coinciden por SHA-256 con los registrados en los manifiestos de las corridas. Los números de vértices y aristas se cotejaron con la Tabla 4 de Seeja. El cotejo byte a byte con el paquete oficial de Flinders sigue pendiente. Para utilizar una copia extraída de ese paquete, indica su carpeta con `--datos` y compara las huellas que escriba la corrida con `datos_fhcp/SHA256SUMS.txt`.

[Conjunto FHCP de Flinders](https://sites.flinders.edu.au/flinders-hamiltonian-cycle-project/fhcp-challenge-set/) · [Haythorpe (2018)](https://bica.the-ica.org/Volumes/83/Reprints/BICA2017-32-Main-Reprint.pdf) · [Repositorio Hcup](https://github.com/FabianTUW/Hcup) · [Funder (2026)](https://doi.org/10.34726/hss.2026.139586) · [Seeja (2018)](https://doi.org/10.1155/2018/9328103)
