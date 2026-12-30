"""Contratos de domínio e de ingestão."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import ClassVar

from .config import (CUTOFF_HOURS, DELAY_15_MIN, DELAY_60_MIN, MAX_DELAY_MIN,
                     MIN_DELAY_MIN, TOP_N_ORIGINS, TRAIN_YEARS)

DA_SCOPE = "100% da malha doméstica regular de passageiros do Brasil"
OPEN_METEO_HOURLY_VARS = (
    "temperature_2m", "relative_humidity_2m", "precipitation", "surface_pressure",
    "cloud_cover", "wind_speed_10m", "wind_gusts_10m",
)
VRA_ALIASES = {
    "airline_icao": ("ICAO Empresa Aérea", "Empresa Aérea", "Sigla ICAO Empresa Aérea"),
    "flight_number": ("Número Voo", "Número do Voo", "Nº Voo"),
    "di_code": ("Código DI", "DI", "Código Dígito Identificador"),
    "line_type_code": ("Código Tipo Linha", "Código Tipo de Linha", "Tipo Linha"),
    "aircraft_icao": ("ICAO Aeronave", "Equipamento", "Modelo Equipamento"),
    "seats": ("Assentos", "Número de Assentos", "Número Assentos"),
    "origin_icao": ("ICAO Aeródromo Origem", "ICAO Origem", "ICAO Aeródromo de Origem",
                    "Sigla ICAO Aeroporto Origem", "ICAO Aeroporto Origem",
                    "Sigla ICAO Aeródromo Origem"),
    "scheduled_dep": ("Partida Prevista", "Data Partida Prevista"),
    "actual_dep": ("Partida Real", "Data Partida Real"),
    "dest_icao": ("ICAO Aeródromo Destino", "ICAO Destino", "ICAO Aeródromo de Destino",
                  "Sigla ICAO Aeroporto Destino", "ICAO Aeroporto Destino",
                  "Sigla ICAO Aeródromo Destino"),
    "scheduled_arr": ("Chegada Prevista", "Data Chegada Prevista"),
    "actual_arr": ("Chegada Real", "Data Chegada Real"),
    "flight_status": ("Situação Voo", "Situação do Voo"),
    "justification_code": ("Código Justificativa", "Justificativa"),
    "departure_status": ("Situação Partida", "Situação da Partida"),
    "arrival_status": ("Situação Chegada", "Situação da Chegada"),
    "reference": ("Referência",),
    "airline_name": ("Nome Empresa Aérea", "Descrição Empresa Aérea"),
    "origin_name": ("Descrição Aeroporto Origem", "Nome Aeroporto Origem"),
    "dest_name": ("Descrição Aeroporto Destino", "Nome Aeroporto Destino"),
    "authorization_code": ("Código Autorização",),
}
VRA_OPTIONAL = frozenset({
    "aircraft_icao", "seats", "justification_code", "departure_status", "arrival_status",
    "reference", "airline_name", "origin_name", "dest_name", "authorization_code",
})
CANCELLATION_KPI_LAYER = "DA"


@dataclass(frozen=True)
class OriginSelection:
    count: int
    years: tuple[int, ...]
    metric: str = "volume de decolagens"
    order: str = "decrescente"


DS_ORIGINS = WEATHER_ORIGINS = OriginSelection(TOP_N_ORIGINS, TRAIN_YEARS)


@dataclass(frozen=True)
class DelayTarget:
    name: str
    threshold_min: int
    column: ClassVar[str] = "delay_arr_min"
    operated_only: ClassVar[bool] = True

    def exceeds_threshold(self, delay_arr_min: float) -> bool:
        """Predicado aplicável exclusivamente a voos realizados."""
        return delay_arr_min > self.threshold_min


PRIMARY_TARGET = DelayTarget("target_delay_15", DELAY_15_MIN)
SECONDARY_TARGET = DelayTarget("target_delay_60", DELAY_60_MIN)


def delay_in_bounds(minutes: float) -> bool:
    """Limites inclusivos para auditoria, sem descarte automático."""
    return MIN_DELAY_MIN <= minutes <= MAX_DELAY_MIN


FORBIDDEN_FEATURES = frozenset({
    "actual_dep", "actual_arr", "flight_status", "is_cancelled", "justification_code",
    "departure_status", "arrival_status", "delay_arr_min_clean", "delay_dep_min_clean",
    "is_valid_delay_dep", "is_valid_delay_arr",
    "Partida Real", "Chegada Real", "partida_real", "chegada_real",
    "delay_dep_min", "delay_arr_min", "situacao_voo", "Situação Voo",
    PRIMARY_TARGET.name, SECONDARY_TARGET.name,
})


FORBIDDEN_MODEL_FEATURES = FORBIDDEN_FEATURES


def validate_no_forbidden_features(names: Iterable[str]) -> None:
    validate_feature_names(names)


def _normalize(name: str) -> str:
    return "_".join(name.strip().casefold().split())


def validate_feature_names(names: Iterable[str]) -> None:
    """Bloqueia nomes conhecidos. A disponibilidade exige verificação separada."""
    forbidden = {_normalize(name) for name in FORBIDDEN_FEATURES}
    violations = sorted(name for name in names if _normalize(name) in forbidden)
    if violations:
        raise ValueError(f"Features proibidas: {', '.join(violations)}")


def available_before_cutoff(available_at: datetime, scheduled_departure: datetime) -> bool:
    """Compara instantes com fuso explícito. A igualdade em T-2h é proibida."""
    if available_at.utcoffset() is None or scheduled_departure.utcoffset() is None:
        raise ValueError("Informe o fuso horário de ambos os instantes.")
    cutoff = scheduled_departure.astimezone(timezone.utc) - timedelta(hours=CUTOFF_HOURS)
    return available_at.astimezone(timezone.utc) < cutoff
