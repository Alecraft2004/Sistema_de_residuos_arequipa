from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from app.services.kdd.feature_engineering_service import (
    construir_caracteristicas,
    generar_reporte_caracteristicas,
    validar_caracteristicas,
    TARGET_COLUMN,
)

BASE_DIR = Path(__file__).resolve().parents[1]
INPUT_PATH = BASE_DIR / "data" / "processed" / "minam_kdd.csv"
OUTPUT_DIR = BASE_DIR / "data" / "processed"

NUMERIC_COLUMNS = {
    "anio",
    "poblacion_total_inei",
    "poblacion_urbana_inei",
    "poblacion_rural_inei",
    "generacion_municipal_t_anio",
}


def _read_rows(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8", newline="") as source:
        rows: list[dict[str, Any]] = []
        for raw in csv.DictReader(source):
            row: dict[str, Any] = dict(raw)
            for column in NUMERIC_COLUMNS:
                if column == "anio":
                    row[column] = int(row[column])
                elif row[column] == "":
                    row[column] = None
                else:
                    row[column] = float(row[column])
            rows.append(row)
        return rows


def _write_rows(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)



def main() -> None:
    source_rows = _read_rows(INPUT_PATH)

    feature_rows = construir_caracteristicas(source_rows)
    validation = validar_caracteristicas(feature_rows)

    if not validation["claves_unicas_ubigeo_anio_objetivo"]:
        raise ValueError(
            "Hay registros duplicados para UBIGEO y año objetivo."
        )

    if validation["errores_generacion_lag_1"] > 0:
        raise ValueError(
            "Se detectaron errores en la construcción del rezago de generación."
        )

    report = generar_reporte_caracteristicas(
        source_rows,
        feature_rows,
        validation,
    )

    train_partition = [
        row for row in feature_rows
        if row["particion_temporal"] == "entrenamiento"
    ]

    test_partition = [
        row for row in feature_rows
        if row["particion_temporal"] == "prueba"
    ]

    # Solo se admiten registros con objetivo disponible.
    train_rows = [
        row for row in train_partition
        if row[TARGET_COLUMN] is not None
    ]

    test_rows = [
        row for row in test_partition
        if row[TARGET_COLUMN] is not None
    ]

    # Protección: la evaluación debe contener exclusivamente datos oficiales.
    if any(row.get("es_simulado", False) for row in test_rows):
        raise ValueError(
            "La prueba contiene registros simulados. "
            "La evaluación debe utilizar exclusivamente datos oficiales."
        )

    expected_test_year = report["ultimo_anio_oficial"]

    if expected_test_year is None:
        raise ValueError(
            "No se encontró un año oficial para realizar la evaluación."
        )

    if any(
        int(row["anio_objetivo"]) != expected_test_year
        for row in test_rows
    ):
        raise ValueError(
            f"La prueba debe contener únicamente el último año oficial "
            f"({expected_test_year})."
        )

    if not test_rows:
        raise ValueError(
            f"No existen registros oficiales evaluables para "
            f"{expected_test_year}."
        )
    
    report["filas_entrenamiento_con_objetivo"] = len(train_rows)
    report["filas_prueba_con_objetivo"] = len(test_rows)

    report["filas_entrenamiento_excluidas_sin_objetivo"] = (
        len(train_partition) - len(train_rows)
    )

    report["filas_prueba_excluidas_sin_objetivo"] = (
        len(test_partition) - len(test_rows)
    )

    history_partition = [
        row for row in feature_rows
        if row["particion_temporal"] == "historial"
    ]

    report["filas_historial"] = len(history_partition)

    report["filas_historial_sin_objetivo"] = sum(
        row[TARGET_COLUMN] is None
        for row in history_partition
    )

    report["filas_excluidas_sin_objetivo"] = (
        report["filas_entrenamiento_excluidas_sin_objetivo"]
        + report["filas_prueba_excluidas_sin_objetivo"]
    )

    report["entrenamiento_por_fuente"] = {
        "oficiales": sum(
            not row.get("es_simulado", False)
            for row in train_rows
        ),
        "simulados": sum(
            row.get("es_simulado", False)
            for row in train_rows
        ),
    }

    report["prueba_por_fuente"] = {
        "oficiales": sum(
            not row.get("es_simulado", False)
            for row in test_rows
        ),
        "simulados": sum(
            row.get("es_simulado", False)
            for row in test_rows
        ),
    }

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    _write_rows(OUTPUT_DIR / "minam_features.csv", feature_rows)
    _write_rows(OUTPUT_DIR / "minam_train.csv", train_rows)
    _write_rows(OUTPUT_DIR / "minam_test.csv", test_rows)

    (OUTPUT_DIR / "minam_features_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    print(
        f"Características generadas: {len(feature_rows)} filas; "
        f"entrenamiento={len(train_rows)} "
        f"(oficiales={report['entrenamiento_por_fuente']['oficiales']}, "
        f"simulados={report['entrenamiento_por_fuente']['simulados']}); "
        f"prueba oficial {expected_test_year}={len(test_rows)}"
    )



if __name__ == "__main__":
    main()
