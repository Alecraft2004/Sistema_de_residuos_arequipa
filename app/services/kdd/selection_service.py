
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.official_datasets import GeneracionResiduoDistritoAnual


MINAM_ANALYTIC_COLUMNS = (
    "ubigeo",
    "departamento",
    "provincia",
    "distrito",
    "anio",
    "poblacion_total_inei",
    "poblacion_urbana_inei",
    "poblacion_rural_inei",
    "generacion_municipal_t_anio",
    "perfil_fuente",
    "importacion_id",
)

MINAM_LEAKAGE_COLUMNS = (
    "generacion_municipal_t_dia",
    "generacion_domiciliaria_urbana_t_anio",
    "generacion_domiciliaria_urbana_t_dia",
    "generacion_per_capita_municipal",
    "generacion_per_capita_domiciliaria",
)


def seleccionar_minam(session: Session) -> list[dict[str, Any]]:
    """Selecciona un registro por UBIGEO y año, priorizando la importación más reciente."""

    dataset = GeneracionResiduoDistritoAnual

    consulta = (
        select(
            dataset.ubigeo,
            dataset.departamento,
            dataset.provincia,
            dataset.distrito,
            dataset.anio,
            dataset.poblacion_total_inei,
            dataset.poblacion_urbana_inei,
            dataset.poblacion_rural_inei,
            dataset.generacion_municipal_t_anio,
            dataset.perfil_fuente,
            dataset.importacion_id,
        )
        .order_by(
            dataset.ubigeo,
            dataset.anio,
            dataset.importacion_id.desc(),
        )
    )

    seleccionados = {}
    for fila in session.execute(consulta).mappings():
        registro = dict(fila)
        clave = (registro["ubigeo"], registro["anio"])

        if clave not in seleccionados:
            seleccionados[clave] = registro

    return list(seleccionados.values())
