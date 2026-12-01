"""Genera las tablas y figuras del punto 17 a partir del ZIP principal del FHCP."""

import argparse
import csv
import io
import json
from bisect import bisect_right
from collections import defaultdict
from math import isclose
from pathlib import Path
from statistics import mean, median, quantiles
from zipfile import ZipFile

import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.ticker import MultipleLocator


METHODS = ('GA', 'SA', 'ACO', 'ABC', 'DE', 'PSO')
GRAPHS = (1, 6, 20, 58, 59)
SEEDS = set(range(1001, 1021))
COLORS = dict(zip(METHODS, ('#264B70', '#248477', '#B74D22', '#946020', '#8656A2', '#567181')))
CHECKPOINTS = (1, 2, 5, 10, 20, 50, 100, 200, 500)
STOPS = ('ciclo_verificado', 'evaluaciones', 'tiempo')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load_runs(zip_path):
    runs = defaultdict(list)
    seen = set()
    with ZipFile(zip_path) as archive:
        manifests = [name for name in archive.namelist() if Path(name).name == 'lote.json']
        require(len(manifests) == 1, 'El ZIP debe contener un solo lote.json')
        root = Path(manifests[0]).parent
        manifest = json.loads(archive.read(manifests[0]))
        require(manifest['fase'] == 'principal', 'Se requiere el lote principal')
        jobs = {row['orden_plan']: row for row in manifest['plan']}
        require(len(jobs) == 600, 'El plan debe contener 600 corridas')
        data = archive.read((root / 'corridas.csv').as_posix()).decode('utf-8')
        for row in csv.DictReader(io.StringIO(data)):
            detail = json.loads(archive.read((root / row['detalle_json']).as_posix()))
            require(all(value == ('' if detail.get(field) is None else str(detail[field]))
                        for field, value in row.items()), 'El detalle y el CSV difieren')
            job = jobs[detail['orden_plan']]
            require(all(detail[key] == value for key, value in job.items()), 'El detalle difiere del plan')
            graph, method = detail['id_fhcp'], detail['algoritmo']
            key = (graph, method, detail['semilla_base'])
            require(graph in GRAPHS and method in METHODS and key[2] in SEEDS, f'Corrida inesperada {key}')
            require(key not in seen, f'Corrida duplicada {key}')
            require(detail['max_evaluaciones'] == 10_000 and detail['max_segundos'] == 10, 'Presupuesto distinto')
            stop = detail['motivo_parada']
            require(not detail.get('error') and stop in STOPS, f'Corrida inválida {key}')
            require(detail['exito'] == (stop == 'ciclo_verificado'), f'Estado de éxito inconsistente {key}')
            if detail['exito']:
                require(detail['costo'] == 0 and detail['verificacion_ns'] <= 10_000_000_000,
                        f'Verificación fuera de criterio {key}')
            require(isclose(detail['costo_normalizado'], detail['costo'] / detail['vertices']),
                    f'Costo normalizado inconsistente {key}')
            detail['evaluaciones_registradas'] = len(detail['tiempos_evaluaciones_ns'])
            require(detail['evaluaciones_registradas'] > 0, f'Faltan evaluaciones registradas {key}')
            seen.add(key)
            runs[graph, method].append({k: detail[k] for k in (
                'exito', 'costo', 'costo_normalizado', 'tiempo_ns', 'evaluaciones',
                'motivo_parada', 'verificacion_ns', 'evaluacion_ciclo', 'mejoras', 'vertices',
                'evaluaciones_registradas',
            )})
    require(len(seen) == 600, 'Faltan corridas en el conjunto de 600 combinaciones previstas')
    return runs


def statistics(values, name):
    if not values:
        return {f'{name}_{key}': None for key in ('mediana', 'q1', 'q3', 'ric')}
    q1, _, q3 = quantiles(values, n=4, method='inclusive') if len(values) > 1 else values * 3
    return {f'{name}_mediana': median(values), f'{name}_q1': q1,
            f'{name}_q3': q3, f'{name}_ric': q3 - q1}


def summarize(runs):
    cells = []
    for graph in GRAPHS:
        ga_successes = sum(r['exito'] for r in runs[graph, 'GA'])
        for method in METHODS:
            group = runs[graph, method]
            successes = [r for r in group if r['exito']]
            failures = [r for r in group if not r['exito']]
            costs = [r['costo'] for r in group]
            size = len(group)
            cells.append(dict(
                id_fhcp=graph, algoritmo=method, corridas=size, exitos=len(successes),
                tasa_exito_pct=100 * len(successes) / size,
                diferencia_exito_vs_ga_pp=100 * (len(successes) - ga_successes) / size,
                paradas_evaluaciones=sum(r['motivo_parada'] == 'evaluaciones' for r in group),
                paradas_tiempo=sum(r['motivo_parada'] == 'tiempo' for r in group),
                corridas_sin_exito=len(failures), costo_minimo=min(costs),
                **statistics(costs, 'costo'),
                **statistics([100 * r['costo_normalizado'] for r in group], 'faltantes_pct'),
                **statistics([100 * r['costo_normalizado'] for r in failures], 'faltantes_sin_exito_pct'),
                **statistics([r['tiempo_ns'] / 1e9 for r in group], 'tiempo_consumido_s'),
                **statistics([r['evaluaciones'] for r in group], 'evaluaciones'),
                **statistics([r['verificacion_ns'] / 1e9 for r in successes], 'tiempo_hasta_ciclo_s'),
                **statistics([r['evaluacion_ciclo'] for r in successes], 'evaluaciones_hasta_ciclo'),
            ))
    overall = []
    for method in METHODS:
        group = [r for r in cells if r['algoritmo'] == method]
        overall.append(dict(
            algoritmo=method, corridas=sum(r['corridas'] for r in group),
            exitos=sum(r['exitos'] for r in group),
            tasa_exito_media_pct=mean(r['tasa_exito_pct'] for r in group),
            diferencia_exito_vs_ga_pp=mean(r['diferencia_exito_vs_ga_pp'] for r in group),
            paradas_evaluaciones=sum(r['paradas_evaluaciones'] for r in group),
            paradas_tiempo=sum(r['paradas_tiempo'] for r in group),
            promedio_de_medianas_faltantes_pct=mean(r['faltantes_pct_mediana'] for r in group),
        ))
    return cells, overall


def write_csv(path, rows):
    with path.open('w', encoding='utf-8', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def save_figure(fig, folder, name):
    fig.savefig(folder / name, dpi=210, facecolor='white', bbox_inches='tight', pad_inches=0.18)
    plt.close(fig)


def plot_success_and_stops(cells, folder):
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.35), layout='constrained')
    by_cell = {(r['id_fhcp'], r['algoritmo']): r for r in cells}
    for ax, field, title in zip(axes, ('exitos', 'paradas_tiempo'),
                                ('Ciclos confirmados', 'Paradas al alcanzar 10 s')):
        values = [[by_cell[graph, method][field] for graph in GRAPHS] for method in METHODS]
        ax.imshow(values, norm=Normalize(0, 20), cmap='Blues', aspect='auto')
        ax.set(title=title, xticks=range(len(GRAPHS)), yticks=range(len(METHODS)), xlabel='Instancia FHCP')
        ax.set_xticklabels(GRAPHS)
        ax.set_yticklabels(METHODS)
        ax.set_xticks([i - .5 for i in range(1, len(GRAPHS))], minor=True)
        ax.set_yticks([i - .5 for i in range(1, len(METHODS))], minor=True)
        ax.grid(which='minor', color='white', linewidth=1.4)
        ax.tick_params(which='both', length=0)
        for i, row in enumerate(values):
            for j, value in enumerate(row):
                ax.text(j, i, f'{value}/20', ha='center', va='center', fontweight='semibold',
                        color='white' if value >= 14 else '#25374A')
    fig.suptitle('Éxito y límite temporal por instancia y algoritmo', fontweight='semibold')
    save_figure(fig, folder, '01_exito_y_tope_temporal.png')


def plot_distributions(runs, folder, field, scale, title, ylabel, top, name):
    fig, axes = plt.subplots(1, 5, figsize=(13.6, 4.15), sharey=True, layout='constrained')
    for graph, ax in zip(GRAPHS, axes):
        data = [[r[field] * scale for r in runs[graph, method]] for method in METHODS]
        # Supply the same inclusive quartiles as the tables, with whiskers at min and max.
        summary = []
        for values in data:
            q1, _, q3 = quantiles(values, n=4, method='inclusive')
            summary.append(dict(med=median(values), q1=q1, q3=q3, whislo=min(values), whishi=max(values)))
        box = ax.bxp(summary, widths=.52, patch_artist=True, showfliers=False,
                     medianprops={'color': '#142536', 'linewidth': 1.6},
                     whiskerprops={'color': '#526579'}, capprops={'color': '#526579'})
        for method, patch in zip(METHODS, box['boxes']):
            patch.set(facecolor=COLORS[method], alpha=.55, edgecolor='#33465A')
        ax.set(title=f'Grafo {graph}', ylim=(0, top))
        ax.set_xticks(range(1, 7), METHODS, rotation=42, ha='right')
        ax.yaxis.set_major_locator(MultipleLocator(20 if top > 20 else 2))
        ax.grid(axis='y', color='#DFE6EC')
        ax.set_axisbelow(True)
        if field == 'tiempo_ns':
            ax.axhline(10, ls='--', color='#B74D22', linewidth=.9, alpha=.8)
    axes[0].set_ylabel(ylabel)
    fig.suptitle(title, fontweight='semibold')
    save_figure(fig, folder, name)


def plot_progress(runs, folder):
    shared_limit = min(run['evaluaciones_registradas'] for group in runs.values() for run in group)
    checkpoints = [point for point in CHECKPOINTS if point <= shared_limit]
    ticks = [point for point in (1, 10, 100, 500) if point <= checkpoints[-1]]
    if ticks[-1] != checkpoints[-1]:
        ticks.append(checkpoints[-1])
    fig, axes = plt.subplots(1, 5, figsize=(13.6, 4.1), sharey=True, layout='constrained')
    for graph, ax in zip(GRAPHS, axes):
        handles = []
        for method in METHODS:
            traces = []
            for run in runs[graph, method]:
                events = run['mejoras']
                steps = [event['evaluation'] for event in events]
                require(steps[0] == 1, 'Falta el costo de la primera evaluación')
                traces.append([100 * events[bisect_right(steps, k) - 1]['cost'] / run['vertices']
                               for k in checkpoints])
            medians = [median(values) for values in zip(*traces)]
            line, = ax.plot(checkpoints, medians, marker='o', markersize=2.6,
                            lw=1.5, color=COLORS[method], label=method)
            handles.append(line)
        ax.set(title=f'Grafo {graph}', xscale='log', ylim=(0, 103), xticks=ticks)
        ax.set_xticklabels(ticks)
        ax.grid(axis='y', color='#DFE6EC')
    axes[0].set_ylabel('Mediana de conexiones ausentes (%)')
    axes[2].set_xlabel('Evaluaciones completadas · escala logarítmica')
    fig.legend(handles=handles, loc='outside lower center', ncols=6, frameon=False)
    fig.suptitle(f'Mejor ruta hallada hasta la evaluación {checkpoints[-1]}', fontweight='semibold')
    save_figure(fig, folder, f'04_progreso_{checkpoints[-1]}_evaluaciones.png')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip_principal', type=Path)
    parser.add_argument('--salida', type=Path, default=Path('comparacion_fhcp'))
    args = parser.parse_args()
    runs = load_runs(args.zip_principal)
    cells, overall = summarize(runs)
    args.salida.mkdir(parents=True, exist_ok=True)
    write_csv(args.salida / 'por_instancia.csv', cells)
    write_csv(args.salida / 'resumen_por_algoritmo.csv', overall)
    plt.rcParams.update({'font.family': 'DejaVu Sans', 'font.size': 10, 'axes.spines.top': False,
                         'axes.spines.right': False, 'axes.edgecolor': '#A8B5C2', 'text.color': '#142536',
                         'axes.labelcolor': '#25374A', 'xtick.color': '#25374A', 'ytick.color': '#25374A'})
    plot_success_and_stops(cells, args.salida)
    plot_distributions(runs, args.salida, 'costo_normalizado', 100, 'Calidad final del mejor recorrido',
                       'Conexiones ausentes (%)', 103, '02_calidad_final.png')
    plot_distributions(runs, args.salida, 'tiempo_ns', 1e-9, 'Tiempo de búsqueda consumido por corrida',
                       'Tiempo (s)', 10.5, '03_tiempo_consumido.png')
    plot_progress(runs, args.salida)


if __name__ == '__main__':
    main()
