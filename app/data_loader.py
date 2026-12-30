"""Leitura limitada ao catálogo leve, com cache invalidado a cada exportação."""

import json
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from app.catalog import CATALOG, LIMIT, MANIFEST, validate_bundle

ROOT = Path(__file__).resolve().parent / "data"


def location(name: str, root: Path) -> Path:
    if name not in CATALOG:
        raise ValueError("Artefato fora do catálogo do painel")
    relative = CATALOG[name]
    base = root
    if not (root / MANIFEST).exists():
        if os.environ.get("AVIATION_LOCAL_AGGREGATES") != "1":
            raise FileNotFoundError("Pacote ausente. Execute python -m src.export_app_bundle")
        # Desenvolvimento local explícito, com a mesma lista fechada do pacote.
        base = root.parents[1] / "data" / "processed"
        if relative.startswith("reports/"):
            base = root.parents[1] / "reports"
            relative = Path(relative).name
    path = base / relative
    if (path.is_symlink() or not path.resolve().is_relative_to(base.resolve())
            or not 0 < path.stat().st_size < LIMIT):
        raise ValueError(f"Arquivo inválido — {name}")
    return path


@st.cache_data(show_spinner=False)
def _read(path: Path, version: str):
    if path.suffix == ".json":
        return json.loads(path.read_text("utf-8"))
    return pd.read_parquet(path)


def load(name: str):
    path = location(name, ROOT)
    manifest = ROOT / MANIFEST
    if manifest.exists():
        info = json.loads(manifest.read_text("utf-8"))
        version = info["files"][CATALOG[name]]["sha256"]
    else:
        version = str(path.stat().st_mtime_ns)
    return _read(path, version)


def verify():
    if (ROOT / MANIFEST).exists():
        return validate_bundle(ROOT)
    for name in CATALOG:
        location(name, ROOT)
    return None
