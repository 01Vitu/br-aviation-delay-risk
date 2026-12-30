"""Download incremental dos CSVs originais da ANAC."""

import hashlib
import json
import re
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

import httpx

from src import config as cfg
from .common import get, write_json


class Listing(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        href = dict(attrs).get("href")
        if tag == "a" and href:
            self.links.append(href)


def alternate_url(directory: str, html: str, year: int, month: int) -> str:
    listing = Listing()
    listing.feed(html)
    pattern = rf"vra[\s_-]*{year}[\s_-]*0?{month}\.csv"
    for href in sorted(listing.links):
        url = urljoin(directory, href)
        name = unquote(urlsplit(url).path.split("/")[-1])
        if url.startswith(directory) and re.fullmatch(pattern, name, re.I):
            return url
    raise FileNotFoundError(f"VRA {year}-{month:02d} ausente em {directory}")


def intact(path: Path, entry: dict) -> bool:
    if not path.is_file() or path.stat().st_size != entry.get("bytes"):
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == entry.get("sha256")


def download_anac(force: bool = False) -> None:
    manifest = cfg.RAW_DIR / "anac_manifest.json"
    entries = json.loads(manifest.read_text("utf-8")) if manifest.exists() else {}
    files: list[tuple[Path, str, tuple[int, int] | None]] = []
    for y, m in cfg.MONTHS:
        csv_path = cfg.vra_csv(y, m)
        files.append((csv_path, cfg.VRA_URL.format(year=y) + csv_path.name, (y, m)))
    files.append((cfg.AIRPORTS_CSV, cfg.AIRPORTS_URL, None))
    with httpx.Client(timeout=120, follow_redirects=True) as client:
        for path, url, period in files:
            key = path.relative_to(cfg.PROJECT_ROOT).as_posix()
            if not force and intact(path, entries.get(key, {})):
                continue
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".csv.part")

            def save(response: httpx.Response) -> str:
                digest = hashlib.sha256()
                with temp.open("wb") as output:
                    for chunk in response.iter_bytes(65536):
                        if not output.tell() and chunk.lstrip().startswith(b"<"):
                            raise ValueError(f"HTML recebido em {response.url}")
                        output.write(chunk)
                        digest.update(chunk)
                    if not output.tell():
                        raise ValueError(f"CSV vazio em {response.url}")
                return digest.hexdigest()

            try:
                checksum = get(client, url, save)
            except httpx.HTTPStatusError as exc:
                if period is None or exc.response.status_code != 404:
                    raise
                directory = cfg.VRA_URL.format(year=period[0])
                listing = get(client, directory, lambda r: r.read().decode("utf-8", "replace"))
                url = alternate_url(directory, listing, *period)
                checksum = get(client, url, save)
            temp.replace(path)
            entries[key] = {
                "url": url, "path": key, "bytes": path.stat().st_size,
                "timestamp_utc": datetime.now(timezone.utc).isoformat(), "sha256": checksum,
            }
            write_json(manifest, entries)
