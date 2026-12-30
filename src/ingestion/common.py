"""Operações compartilhadas de arquivo, HTTP e DuckDB."""

import csv
import json
import re
import time
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, TypeVar

import duckdb
import httpx

T = TypeVar("T")
DB = duckdb.DuckDBPyConnection


def write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".part")
    temp.write_text(content, encoding="utf-8", newline="\n")
    temp.replace(path)


def write_json(path: Path, data: Any) -> None:
    write_text(path, json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n")


def get(client: httpx.Client, url: str, consume: Callable[[httpx.Response], T],
        **kwargs: Any) -> T:
    for attempt in range(5):
        wait = 2 ** attempt
        try:
            with client.stream("GET", url, **kwargs) as response:
                response.raise_for_status()
                return consume(response)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if attempt == 4 or (code != 429 and code < 500):
                raise
            retry = exc.response.headers.get("Retry-After", "")
            if retry.isdecimal():
                wait = max(wait, int(retry))
        except httpx.TransportError:
            if attempt == 4:
                raise
        time.sleep(wait)
    raise RuntimeError(url)


def normalize(value: str) -> str:
    plain = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    return re.sub("[^a-z0-9]", "", plain.lower())


def csv_rows(path: Path, identifiers: set[str]) -> Iterator[list[str]]:
    # Confere o arquivo inteiro para não decidir o encoding por um prefixo ASCII.
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            with path.open(encoding=encoding) as stream:
                while stream.read(1024 * 1024):
                    pass
            break
        except UnicodeDecodeError:
            continue
    with path.open(encoding=encoding, newline="") as stream:
        for index, line in enumerate(stream):
            if index > 20:
                break
            for delim in (";", ","):
                header = next(csv.reader([line], delimiter=delim, skipinitialspace=True))
                if identifiers.intersection(map(normalize, header)):
                    yield list(map(normalize, header))
                    for row in csv.reader(stream, delimiter=delim, skipinitialspace=True):
                        if any(field.strip() for field in row):
                            yield row
                    return
    raise ValueError(f"Cabeçalho não encontrado em {path}")


def literal(value: str | Path) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def parquet(path: Path) -> str:
    return f"read_parquet({literal(path.as_posix())}, hive_partitioning=false)"


def export(db: DB, query: str, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".parquet.part")
    db.execute(f"COPY ({query}) TO {literal(temp)} (FORMAT PARQUET, COMPRESSION ZSTD)")
    temp.replace(path)


def records(db: DB, sql: str) -> list[dict[str, Any]]:
    result = db.execute(sql)
    keys = [desc[0] for desc in result.description]
    return [dict(zip(keys, row)) for row in result.fetchall()]
