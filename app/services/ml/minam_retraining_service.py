
from __future__ import annotations

from datetime import datetime, timezone
from threading import Lock
from typing import Any

from scripts.preprocesar_minam_kdd import main as ejecutar_kdd
from scripts.generar_minam_features import main as generar_caracteristicas
from scripts.entrenar_minam import main as entrenar_modelo
from scripts.evaluar_minam import main as evaluar_modelo

from app.services.ml.minam_prediction_service import clear_artifact_cache, model_state

_retraining_lock = Lock()


class RetrainingInProgressError(Exception):
    """Ya existe un proceso de reentrenamiento en ejecución."""


def ejecutar_reentrenamiento() -> dict[str, Any]:
    """
    Ejecuta el flujo completo de actualización del modelo MINAM.
    """

    if not _retraining_lock.acquire(blocking=False):
        raise RetrainingInProgressError(
            "Ya hay un proceso de actualización del modelo en ejecución."
        )

    inicio = datetime.now(timezone.utc)

    try:
        ejecutar_kdd()
        generar_caracteristicas()
        entrenar_modelo()
        evaluar_modelo()

        # Los artefactos ya fueron regenerados correctamente.
        clear_artifact_cache()

        estado_modelo = model_state()

        return {
            "estado": "completado",
            "fecha_inicio_utc": inicio.isoformat(),
            "fecha_fin_utc": datetime.now(timezone.utc).isoformat(),
            "mensaje": "Procesamiento KDD, entrenamiento y evaluación completados.",
            "modelo": estado_modelo,
        }

    finally:
        _retraining_lock.release()
