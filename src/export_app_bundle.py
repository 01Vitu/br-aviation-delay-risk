"""Empacota exclusivamente tabelas agregadas, exemplos SHAP e contratos."""

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

import pyarrow.parquet as pq

from app.catalog import CATALOG, LIMIT, MANIFEST, VERSION, check_inventory, digest, validate_bundle
from src.config import APP_DIR, PROCESSED_DIR, REPORTS_DIR


def write_manifest(stage: Path, files: dict) -> None:
    payload = sum(item["bytes"] for item in files.values())
    info = dict(version=VERSION, created_utc=datetime.now(timezone.utc).isoformat(), files=files)
    # O manifesto também ocupa espaço. Estabilizar a largura dos dois totais.
    total = payload
    for _ in range(12):
        info.update(total_bytes=total, total_mb=total/1_000_000)
        content = (json.dumps(info, indent=2, ensure_ascii=False) + "\n").encode()
        if total == payload + len(content):
            (stage / MANIFEST).write_bytes(content)
            return
        total = payload + len(content)
    raise ValueError("Não foi possível fechar o tamanho do manifesto")


def export_bundle(processed=PROCESSED_DIR, reports=REPORTS_DIR, output=APP_DIR / "data"):
    output.parent.mkdir(parents=True, exist_ok=True)
    check_inventory(output)
    with TemporaryDirectory(dir=output.parent, prefix=".bundle-") as tmp:
        stage = Path(tmp)
        files, size = {}, 0
        for key in CATALOG.values():
            relative = Path(key)
            is_report = key.startswith("reports/")
            base = reports if is_report else processed
            source = base / (relative.name if is_report else relative)
            if (not source.is_file() or source.is_symlink()
                    or not source.resolve().is_relative_to(base.resolve())):
                raise ValueError(f"Artefato ausente ou inseguro — {key}")
            size += source.stat().st_size
            if size >= LIMIT:
                raise ValueError("O pacote deve ficar abaixo de 25 MB")
            target = stage / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            rows = None
            if target.suffix == ".parquet":
                rows = pq.read_metadata(target).num_rows
            else:
                json.loads(target.read_text("utf-8"))
            files[key] = dict(bytes=target.stat().st_size, rows=rows, sha256=digest(target))
        write_manifest(stage, files)
        validate_bundle(stage)
        # Publicar o manifesto por último evita aceitar versões misturadas.
        for key in (*files, MANIFEST):
            target = output / key
            target.parent.mkdir(parents=True, exist_ok=True)
            (stage / key).replace(target)
    return validate_bundle(output)


if __name__ == "__main__":
    info = export_bundle()
    print(f"Pacote v{VERSION} • {len(info['files'])} artefatos • {info['total_mb']:.3f} MB")
