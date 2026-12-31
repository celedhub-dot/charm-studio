"""Put a backup into an EMPTY schema.  python scripts/restore.py <charm-YYYY-MM-DD.zip> <schema> [--files]

Uses DATABASE_URL from backend/.env (point it at the new database after a loss, with schema "public"). It refuses a
schema that already has orders or messages, so it can't write over live data. --files also puts the team's and the product photos back."""
import asyncio
import json
import os
import re
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

from backup import live_layout, unknown

HERE = Path(__file__).resolve().parents[1]


async def main(path: Path, schema: str, files: bool) -> dict:
    if not re.fullmatch(r"[a-z_][a-z0-9_]{0,40}", schema):
        raise SystemExit("Give a plain schema name.")
    load_dotenv(HERE / ".env")
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0, timeout=60, command_timeout=900,
                                 server_settings={"search_path": schema})
    missing = []
    try:
        await conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{schema}"')
        for t in ("orders", "wa_messages", "account"):
            if await conn.fetchval("SELECT to_regclass($1)", f'"{schema}".{t}') and await conn.fetchval(
                    f'SELECT EXISTS (SELECT 1 FROM "{schema}".{t})'):
                raise SystemExit(f"{schema}.{t} already has data. Nothing was changed.")
        with zipfile.ZipFile(path) as z:
            counts = json.loads(z.read("counts.json"))
            layout, columns = z.read("schema.sql").decode("utf-8"), {}
            for t in counts:
                with z.open(f"{t}.csv") as raw:
                    columns[t] = raw.readline().decode("utf-8").strip().replace('"', "").split(",")
            if unknown(layout, columns):  # the backups of 26, 30 and 31 Dec 2026 hold newer tables than their schema.sql
                layout = live_layout(columns)
            await conn.execute(layout)
            async with conn.transaction():
                for t in counts:
                    await conn.execute(f'DELETE FROM "{schema}"."{t}"')  # only rows the schema itself just added
                    with z.open(f"{t}.csv") as raw:
                        await conn.copy_to_table(t, schema_name=schema, source=raw, columns=columns[t],
                                                 format="csv", header=True)
                    got = await conn.fetchval(f'SELECT count(*) FROM "{schema}"."{t}"')
                    if got != counts[t]:
                        raise RuntimeError(f"{t}: {got} of {counts[t]} rows")
                if files:
                    for f in json.loads(z.read("files.json")):
                        src = path.parent / "files" / f["id"]
                        if src.exists():
                            await conn.execute(f'INSERT INTO "{schema}".team_files (id, data, mime, name, size, created_at) '
                                               "VALUES ($1,$2,$3,$4,$5,$6)", f["id"], src.read_bytes(), f["mime"], f["name"],
                                               f["size"], datetime.fromisoformat(f["created_at"]))
                        else:
                            missing.append(src.name)
                    # backups up to 31 Dec 2026 hold the product photos as a table
                    for f in json.loads(z.read("product_photos.json")) if "product_photos.json" in z.namelist() else []:
                        src = path.parent / "product photos" / f["name"]
                        if src.exists():
                            await conn.execute(f'INSERT INTO "{schema}".product_photo_files (name, data, at) VALUES ($1,$2,$3)',
                                               f["name"], src.read_bytes(), datetime.fromisoformat(f["at"]))
                        else:
                            missing.append(src.name)
        if missing:
            print(f"{len(missing)} photos or files are not in the backup folder, for example {missing[0]}")
        return counts
    finally:
        await conn.close()


if __name__ == "__main__":
    done = asyncio.run(main(Path(sys.argv[1]), sys.argv[2], "--files" in sys.argv))
    print(f"Restored {sum(done.values())} rows in {len(done)} tables. All counts match.")
