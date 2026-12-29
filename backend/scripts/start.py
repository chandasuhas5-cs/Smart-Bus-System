"""Production entrypoint for container / PaaS deployments (Render, Railway, Fly.io).

1. Ensures the SQLite schema exists at DATABASE_PATH.
2. On first boot (no routes imported yet), downloads & imports the HDBRTS GTFS feed automatically.
3. Starts uvicorn on 0.0.0.0:$PORT with proxy headers enabled for HTTPS reverse proxies.
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("transitiq.start")


def bootstrap_gtfs_if_empty() -> None:
    from app.core.config import settings
    from app.database.db import get_conn, init_db, one

    init_db()
    with get_conn() as conn:
        if one(conn, "SELECT 1 AS x FROM routes LIMIT 1"):
            log.info("GTFS data already present at %s", settings.db_path)
            return

    from scripts.import_gtfs import GTFSError, download, import_feed

    try:
        if not settings.gtfs_zip.exists():
            log.info("Downloading GTFS feed from %s to %s ...", settings.gtfs_url, settings.gtfs_zip)
            download(settings.gtfs_url, settings.gtfs_zip)
        log.info("Importing GTFS feed from %s ...", settings.gtfs_zip)
        summary = import_feed(settings.gtfs_zip)
        log.info(
            "GTFS imported: %s stops, %s routes, %s trips",
            summary.get("stops"), summary.get("routes"), summary.get("trips"),
        )
    except (GTFSError, OSError) as exc:
        log.error("Automatic GTFS bootstrap failed (%s). You can upload a GTFS ZIP in Admin -> GTFS data.", exc)


if __name__ == "__main__":
    import uvicorn

    bootstrap_gtfs_if_empty()
    port = int(os.environ.get("PORT", "8080"))
    log.info("Starting TRANSITIQ on 0.0.0.0:%d", port)
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=port,
        app_dir=str(ROOT / "backend"),
        proxy_headers=True,
        forwarded_allow_ips="*",
        log_level="info",
    )
