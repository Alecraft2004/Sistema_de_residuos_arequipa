from __future__ import annotations

import csv
import math
import platform
from collections.abc import Iterable, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import sklearn
from sklearn.ensemble import (
    HistGradientBoostingRegressor,
    RandomForestRegressor,
)
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

TARGET = "generacion_municipal_t_anio"
FEATURE_COLUMNS = (
    "anio_objetivo",
    "generacion_lag_1",
    "generacion_lag_2",
    "generacion_lag_3",
    "poblacion_lag_1",
    "variacion_anual_generacion",
    "tendencia_generacion_3_anios",
)
FORBIDDEN_COLUMNS = {
    TARGET,
    "log1p_generacion_municipal_t_anio",
    "particion_temporal",
    "poblacion_total_inei",
    "poblacion_urbana_inei",
    "poblacion_rural_inei",
}
RANDOM_STATE = 42
MODEL_NAMES = ("linear_regression", "random_forest", "hist_gradient_boosting")


class PersistenceBaseline:
    """Predictor reproducible que usa exclusivamente la generación del año anterior."""

    def fit(self, x: np.ndarray, y: np.ndarray) -> "PersistenceBaseline":
        return self

    def predict(self, x: np.ndarray) -> np.ndarray:
        predictions = np.asarray(x, dtype=float)[:, 1]
        if np.isnan(predictions).any():
            raise ValueError("El baseline requiere generacion_lag_1 disponible.")
        return predictions



def leer_csv_minam(path: Path) -> list[dict[str, Any]]:
    numeric = {"anio_objetivo", *FEATURE_COLUMNS[1:], TARGET}

    with path.open(encoding="utf-8", newline="") as source:
        rows: list[dict[str, Any]] = []

        for raw in csv.DictReader(source):
            row: dict[str, Any] = dict(raw)

            for column in numeric:
                if row[column] == "":
                    row[column] = None
                elif column == "anio_objetivo":
                    row[column] = int(row[column])
                else:
                    row[column] = float(row[column])

            if "es_simulado" in row:
                row["es_simulado"] = (
                    row["es_simulado"].strip().lower() == "true"
                )

            rows.append(row)

    return rows



def validar_contrato_datos(
    train_rows: list[Mapping[str, Any]],
    test_rows: list[Mapping[str, Any]],
) -> dict[str, Any]:
    missing_columns = [
        column
        for column in (*FEATURE_COLUMNS, TARGET)
        if any(column not in row for row in (*train_rows, *test_rows))
    ]

    train_years = {int(row["anio_objetivo"]) for row in train_rows}
    test_years = {int(row["anio_objetivo"]) for row in test_rows}

    simulated_test = [
        row for row in test_rows
        if row.get("perfil_fuente") == "MINAM_SIMULADO"
        or row.get("es_simulado", False)
    ]

    leakage = sorted(set(FEATURE_COLUMNS) & FORBIDDEN_COLUMNS)

    non_numeric_target = any(
        not isinstance(row[TARGET], (int, float))
        or not math.isfinite(float(row[TARGET]))
        for row in (*train_rows, *test_rows)
        if TARGET in row
    )

    if missing_columns:
        raise ValueError(f"Faltan columnas requeridas: {missing_columns}")

    if not train_rows or not test_rows:
        raise ValueError("El entrenamiento y la prueba deben contener registros.")

    if len(test_years) != 1:
        raise ValueError(
            f"La prueba debe contener un único año oficial: {sorted(test_years)}"
        )

    test_year = next(iter(test_years))
    expected_train_years = set(range(2020, test_year))

    if train_years != expected_train_years:
        raise ValueError(
            f"Años de entrenamiento inesperados. "
            f"Esperados: {sorted(expected_train_years)}; "
            f"recibidos: {sorted(train_years)}"
        )

    if simulated_test:
        raise ValueError(
            "El conjunto de prueba contiene registros simulados. "
            "La evaluación debe ser exclusivamente oficial."
        )

    if leakage:
        raise ValueError(f"Columnas con fuga en predictores: {leakage}")

    if non_numeric_target:
        raise ValueError("La variable objetivo contiene valores no numéricos.")

    return {
        "columnas_predictoras": list(FEATURE_COLUMNS),
        "variable_objetivo": TARGET,
        "anios_entrenamiento": sorted(train_years),
        "anios_prueba": sorted(test_years),
        "ultimo_anio_oficial": test_year,
        "fuga_detectada": False,
    }


def _matriz(rows: Iterable[Mapping[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    data = list(rows)
    x = np.array(
        [[row[column] for column in FEATURE_COLUMNS] for row in data],
        dtype=float,
    )
    y = np.array([row[TARGET] for row in data], dtype=float)
    return x, y


def crear_modelos() -> dict[str, Pipeline]:
    return {
        "linear_regression": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                ("scaler", StandardScaler()),
                ("model", LinearRegression()),
            ]
        ),
        "random_forest": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                (
                    "model",
                    RandomForestRegressor(
                        n_estimators=300,
                        min_samples_leaf=2,
                        random_state=RANDOM_STATE,
                        n_jobs=-1,
                    ),
                ),
            ]
        ),
        "hist_gradient_boosting": Pipeline(
            [
                ("imputer", SimpleImputer(strategy="median", keep_empty_features=True)),
                (
                    "model",
                    HistGradientBoostingRegressor(
                        learning_rate=0.05,
                        max_iter=300,
                        max_leaf_nodes=31,
                        l2_regularization=1.0,
                        random_state=RANDOM_STATE,
                    ),
                ),
            ]
        ),
    }


def calcular_metricas(
    reales: Iterable[float],
    predichos: Iterable[float],
) -> dict[str, float | int | None]:
    y_true = np.asarray(list(reales), dtype=float)
    y_pred = np.asarray(list(predichos), dtype=float)
    if len(y_true) == 0:
        return {"mae": None, "rmse": None, "r2": None, "observaciones": 0}
    r2 = (
        float(r2_score(y_true, y_pred))
        if len(y_true) >= 2 and np.ptp(y_true) > 0
        else None
    )
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(math.sqrt(mean_squared_error(y_true, y_pred))),
        "r2": r2,
        "observaciones": int(len(y_true)),
    }


def _metricas_por_grupo(
    rows: list[Mapping[str, Any]],
    predictions: np.ndarray,
    key: str,
) -> dict[str, dict[str, float | int | None]]:
    groups: dict[str, tuple[list[float], list[float]]] = {}
    for row, prediction in zip(rows, predictions):
        group = str(row[key])
        actuals, predicted = groups.setdefault(group, ([], []))
        actuals.append(float(row[TARGET]))
        predicted.append(float(prediction))
    return {
        group: calcular_metricas(actuals, predicted)
        for group, (actuals, predicted) in sorted(groups.items())
    }


def _resumen_residuos(
    rows: list[Mapping[str, Any]],
    predictions: np.ndarray,
) -> dict[str, float | int]:
    residuals = np.asarray(
        [
            float(prediction) - float(row[TARGET])
            for row, prediction in zip(rows, predictions)
        ],
        dtype=float,
    )
    return {
        "observaciones": int(len(residuals)),
        "media": float(np.mean(residuals)),
        "mediana": float(np.median(residuals)),
        "desviacion_estandar": float(np.std(residuals)),
        "minimo": float(np.min(residuals)),
        "maximo": float(np.max(residuals)),
        "p95_absoluto": float(np.percentile(np.abs(residuals), 95)),
    }


def _evaluar_modelo(
    model: Pipeline,
    rows: list[Mapping[str, Any]],
) -> tuple[dict[str, Any], np.ndarray]:
    x, y = _matriz(rows)
    predictions = model.predict(x)
    return calcular_metricas(y, predictions), predictions


def _evaluar_baseline(rows: list[Mapping[str, Any]]) -> tuple[dict[str, Any], np.ndarray]:
    available = [row for row in rows if row["generacion_lag_1"] is not None]
    actuals = [float(row[TARGET]) for row in available]
    predictions = np.array([float(row["generacion_lag_1"]) for row in available])
    return calcular_metricas(actuals, predictions), predictions



def validacion_temporal(
    train_rows: list[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Valida usando los dos últimos años disponibles del entrenamiento."""

    available_years = sorted({
        int(row["anio_objetivo"])
        for row in train_rows
        if int(row["anio_objetivo"]) >= 2020
    })

    if len(available_years) < 3:
        raise ValueError(
            "Se necesitan al menos tres años de entrenamiento "
            "para realizar validación temporal."
        )

    validation_years = available_years[-2:]

    results: dict[str, list[dict[str, Any]]] = {
        "baseline_persistencia": [],
        **{name: [] for name in MODEL_NAMES},
    }

    for validation_year in validation_years:
        fitting_rows = [
            row for row in train_rows
            if 2020 <= int(row["anio_objetivo"]) < validation_year
        ]

        validation_rows = [
            row for row in train_rows
            if int(row["anio_objetivo"]) == validation_year
        ]

        if not fitting_rows or not validation_rows:
            raise ValueError(
                f"No hay suficientes datos para validar "
                f"el año {validation_year}."
            )

        baseline_metrics, _ = _evaluar_baseline(validation_rows)

        results["baseline_persistencia"].append(
            {"anio_validacion": validation_year, **baseline_metrics}
        )

        x_train, y_train = _matriz(fitting_rows)

        for name, model in crear_modelos().items():
            model.fit(x_train, y_train)
            metrics, _ = _evaluar_modelo(model, validation_rows)

            results[name].append(
                {"anio_validacion": validation_year, **metrics}
            )

    return results



def _promedios_validacion(
    results: Mapping[str, list[Mapping[str, Any]]],
) -> dict[str, dict[str, float | None]]:
    summary: dict[str, dict[str, float | None]] = {}
    for name, folds in results.items():
        maes = [float(fold["mae"]) for fold in folds if fold["mae"] is not None]
        rmses = [float(fold["rmse"]) for fold in folds if fold["rmse"] is not None]
        summary[name] = {
            "mae_promedio": float(np.mean(maes)) if maes else None,
            "rmse_promedio": float(np.mean(rmses)) if rmses else None,
        }
    return summary


def _seleccionar_modelo(summary: Mapping[str, Mapping[str, Any]]) -> str:
    candidates = [
        (name, values)
        for name, values in summary.items()
        if values["mae_promedio"] is not None
    ]
    return min(
        candidates,
        key=lambda item: (
            float(item[1]["mae_promedio"]),
            float(item[1]["rmse_promedio"]),
        ),
    )[0]


def _importancia(model: Any) -> list[dict[str, Any]]:
    if not isinstance(model, Pipeline):
        return []
    estimator = model.named_steps["model"]
    if hasattr(estimator, "feature_importances_"):
        values = estimator.feature_importances_
        method = "feature_importances_"
    elif hasattr(estimator, "coef_"):
        values = np.abs(estimator.coef_)
        method = "absolute_coefficient"
    else:
        return []
    return [
        {
            "variable": feature,
            "importancia": float(value),
            "metodo": method,
        }
        for feature, value in zip(FEATURE_COLUMNS, values)
    ]


def _importancias_arboles(models: Mapping[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for model_name in ("random_forest", "hist_gradient_boosting"):
        for row in _importancia(models[model_name]):
            rows.append({"modelo": model_name, **row})
    return rows

def entrenar_y_evaluar(
    train_rows: list[Mapping[str, Any]],
    test_rows: list[Mapping[str, Any]],
) -> dict[str, Any]:
    contrato = validar_contrato_datos(train_rows, test_rows)
    validation = validacion_temporal(train_rows)
    validation_summary = _promedios_validacion(validation)
    selected_name = _seleccionar_modelo(validation_summary)

    # Todos los modelos deben evaluarse sobre las mismas observaciones.
    evaluation_rows = [
        row for row in test_rows
        if row.get("generacion_lag_1") is not None
    ]

    if not evaluation_rows:
        raise ValueError(
            "No existen registros de prueba con generación histórica "
            "disponible para evaluar los modelos."
        )

    final_models: dict[str, Any] = {
        "baseline_persistencia": PersistenceBaseline(),
        **crear_modelos(),
    }

    final_metrics: dict[str, Any] = {}
    final_predictions: dict[str, np.ndarray] = {}

    x_train, y_train = _matriz(train_rows)

    for name, model in final_models.items():
        if name == "baseline_persistencia":
            metrics, predictions = _evaluar_baseline(evaluation_rows)
        else:
            model.fit(x_train, y_train)
            metrics, predictions = _evaluar_modelo(model, evaluation_rows)

        final_metrics[name] = metrics
        final_predictions[name] = predictions

    selected_model = final_models[selected_name]
    selected_predictions = final_predictions[selected_name]

    prediction_rows = []

    for row, prediction in zip(evaluation_rows, selected_predictions):
        actual = float(row[TARGET])
        error = abs(actual - float(prediction))

        prediction_rows.append(
            {
                "ubigeo": row["ubigeo"],
                "departamento": row["departamento"],
                "provincia": row["provincia"],
                "distrito": row["distrito"],
                "anio_objetivo": row["anio_objetivo"],
                "generacion_real": actual,
                "generacion_predicha": float(prediction),
                "error_absoluto": error,
                "error_porcentual": (
                    error / abs(actual) * 100 if actual != 0 else None
                ),
            }
        )

    return {
        "contrato": contrato,
        "validacion_temporal": validation,
        "validacion_resumen": validation_summary,
        "modelo_seleccionado": selected_name,
        "modelo": selected_model,
        "metricas_prueba": final_metrics,
        "predicciones": prediction_rows,
        "importancia": _importancias_arboles(final_models),
        "metricas_prueba_arequipa": _metricas_por_grupo(
            evaluation_rows,
            selected_predictions,
            "departamento",
        ).get("AREQUIPA", calcular_metricas([], [])),
        "resumen_residuos_prueba": _resumen_residuos(
            evaluation_rows,
            selected_predictions,
        ),
        "metricas_prueba_departamento": _metricas_por_grupo(
            evaluation_rows,
            selected_predictions,
            "departamento",
        ),
        "metricas_prueba_distrito": _metricas_por_grupo(
            evaluation_rows,
            selected_predictions,
            "distrito",
        ),
        "filas_entrenamiento": len(train_rows),
        "filas_entrenamiento_oficiales": sum(
            1 for row in train_rows
            if not row.get("es_simulado", False)
            and row.get("perfil_fuente") != "MINAM_SIMULADO"
        ),
        "filas_entrenamiento_simuladas": sum(
            1 for row in train_rows
            if row.get("es_simulado", False)
            or row.get("perfil_fuente") == "MINAM_SIMULADO"
        ),
        "filas_prueba": len(evaluation_rows),
        "filas_prueba_disponibles": len(test_rows),
        "filas_excluidas_sin_lag1": len(test_rows) - len(evaluation_rows),
    }



def crear_metadata(resultado: Mapping[str, Any]) -> dict[str, Any]:
    train_years = resultado["contrato"]["anios_entrenamiento"]
    test_years = resultado["contrato"]["anios_prueba"]
    validation_years = sorted({
        int(fold["anio_validacion"])
        for folds in resultado["validacion_temporal"].values()
        for fold in folds
    })

    return {
        "modelo_seleccionado": resultado["modelo_seleccionado"],
        "variable_objetivo": TARGET,
        "variables_predictoras": list(FEATURE_COLUMNS),
        "periodo_entrenamiento": [
            min(train_years),
            max(train_years),
        ],
        "periodo_prueba": test_years,
        "ultimo_anio_oficial": max(test_years),
        "filas_entrenamiento": resultado["filas_entrenamiento"],
        "filas_prueba": resultado["filas_prueba"],
        "random_state": RANDOM_STATE,
        "python": platform.python_version(),
        "numpy": np.__version__,
        "scikit_learn": sklearn.__version__,
        "fecha_entrenamiento_utc": datetime.now(timezone.utc).isoformat(),
        "imputacion": "SimpleImputer(strategy='median', keep_empty_features=True) dentro de cada Pipeline",
        "validacion": {
            "tipo": "origen expansivo",
            "anios": validation_years,
        },
        "oeFA_utilizado": False,
        "filas_entrenamiento_oficiales": resultado[
            "filas_entrenamiento_oficiales"
        ],
        "filas_entrenamiento_simuladas": resultado[
            "filas_entrenamiento_simuladas"
        ],
    }
