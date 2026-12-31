"""Daily backup of the database to this PC.  python scripts/backup.py [folder]

Each run writes charm-YYYY-MM-DD.zip (every table as CSV, schema.sql and row counts), reads it back to check it, and
downloads only the team photos / files that aren't in <folder>/files yet, and the product photos that aren't in
<folder>/product photos: the database's plan counts every byte that is read. schema.sql is the live version's (the folder this
runs in may stand on an older one), and it must know every table and column of the data, or the backup counts as failed. Keeps the last 14 days and the first backup of
each of the last 6 months. It never changes the shop's data; it only notes the time under app_settings "last_backup".
The files hold customer data: keep the folder private and never put it in Git. Restore: scripts/restore.py."""
import asyncio
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parents[1]
SKIP = {"team_files", "product_photo_files", "password_resets"}  # files are kept one by one below; reset links are short-lived
PHOTOS = "product photos"
KEEP_DAYS, KEEP_MONTHS = 14, 6
NAME = re.compile(r"^charm-(\d{4}-\d{2})-\d{2}\.zip$")


def csv_rows(raw) -> int:
    csv.field_size_limit(2**31 - 1)
    return sum(1 for _ in csv.reader(io.TextIOWrapper(raw, encoding="utf-8", newline=""))) - 1


def to_remove(names) -> list:
    """Old backups that may go: not in the newest 14, nor the first of one of the newest 6 months."""
    days = sorted(n for n in names if NAME.match(n))
    first = {}
    for n in days:
        first.setdefault(NAME.match(n).group(1), n)
    keep = set(days[-KEEP_DAYS:]) | {first[m] for m in sorted(first)[-KEEP_MONTHS:]}
    return [n for n in days if n not in keep]


def unknown(layout: str, columns: dict) -> list:
    """The tables and columns of the database that this schema.sql doesn't make: with it, they could not be put back."""
    out = []
    for table, names in columns.items():
        made = re.search(rf"CREATE TABLE IF NOT EXISTS {table}\s*\((.*?)\n\);", layout, re.S)
        if not made:
            out.append(table)
            continue
        text = made.group(1) + " ".join(re.findall(rf"ALTER TABLE {table}\s[^;]*;", layout))
        out += [f"{table}.{n}" for n in names if not re.search(rf"\b{n}\b", text)]
    return out


def live_layout(columns: dict) -> str:
    """schema.sql of the version that is live, else the one in this folder: the one that knows more."""
    found = [(HERE / "schema.sql").read_text(encoding="utf-8")]
    quiet = {"cwd": HERE, "capture_output": True, "timeout": 60, "env": {**os.environ, "GIT_TERMINAL_PROMPT": "0"},
             "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)}
    try:
        subprocess.run(["git", "fetch", "-q", "origin", "main"], **quiet)
        got = subprocess.run(["git", "show", "origin/main:backend/schema.sql"], **quiet)
        if got.returncode == 0:
            found.insert(0, got.stdout.decode("utf-8"))
    except (OSError, subprocess.TimeoutExpired):
        pass  # no git or no internet: the check below says whether this folder's one is enough
    return min(found, key=lambda s: len(unknown(s, columns)))


async def save_photos(conn, folder: Path) -> int:
    """Product photos that aren't here yet, or are different now. What was saved stays, for the older backups."""
    folder.mkdir(parents=True, exist_ok=True)
    want = []
    for r in await conn.fetch("SELECT name, md5(data) AS sum FROM product_photo_files ORDER BY name"):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}\.[a-z]{3,4}", r["name"]):
            raise RuntimeError("A product photo has an unexpected name")
        here = folder / r["name"]
        if not here.is_file() or hashlib.md5(here.read_bytes()).hexdigest() != r["sum"]:
            want.append(r["name"])
    for at in range(0, len(want), 50):
        for r in await conn.fetch("SELECT name, data FROM product_photo_files WHERE name = ANY($1::text[])", want[at:at + 50]):
            part = folder / (r["name"] + ".part")
            part.write_bytes(r["data"])
            part.replace(folder / r["name"])
    return len(want)


async def save_files(conn, folder: Path) -> int:
    """Team photos / files not saved here yet, 20 at a time (each is written under a temporary name first)."""
    folder.mkdir(parents=True, exist_ok=True)
    have = {p.name for p in folder.iterdir()}
    want = [r["id"] for r in await conn.fetch("SELECT id FROM team_files ORDER BY created_at") if r["id"] not in have]
    if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", i) for i in want):
        raise RuntimeError("A team file has an unexpected id")
    new = 0
    for at in range(0, len(want), 20):
        for r in await conn.fetch("SELECT id, data FROM team_files WHERE id = ANY($1::text[])", want[at:at + 20]):
            part = folder / (r["id"] + ".part")
            part.write_bytes(r["data"])
            part.replace(folder / r["id"])
            new += 1
    return new


async def main(folder: Path, schema: str = "public") -> dict:
    load_dotenv(HERE / ".env")
    folder.mkdir(parents=True, exist_ok=True)
    conn = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0, timeout=60, command_timeout=600,
                                 server_settings={"search_path": schema})
    try:
        counts, target = {}, folder / f"charm-{datetime.now():%Y-%m-%d}.zip"
        part = target.with_suffix(".part")
        async with conn.transaction(isolation="repeatable_read", readonly=True):  # every table from the same moment
            tables = [r[0] for r in await conn.fetch(
                "SELECT tablename FROM pg_tables WHERE schemaname=$1 ORDER BY tablename", schema) if r[0] not in SKIP]
            columns = {r["t"]: r["names"] for r in await conn.fetch(
                "SELECT table_name::text AS t, array_agg(column_name::text) AS names FROM information_schema.columns "
                "WHERE table_schema=$1 AND table_name = ANY($2::text[]) GROUP BY 1", schema, tables)}
            layout = live_layout(columns)
            with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
                for t in tables:
                    counts[t] = await conn.fetchval(f'SELECT count(*) FROM "{schema}"."{t}"')
                    with tempfile.TemporaryFile() as tmp:
                        await conn.copy_from_table(t, schema_name=schema, output=tmp, format="csv", header=True)
                        tmp.seek(0)
                        with z.open(f"{t}.csv", "w", force_zip64=True) as out:
                            while chunk := tmp.read(1 << 20):
                                out.write(chunk)
                z.writestr("files.json", json.dumps([dict(r) for r in await conn.fetch(
                    "SELECT id, mime, name, size, created_at::text FROM team_files")]))
                z.writestr("product_photos.json", json.dumps([dict(r) for r in await conn.fetch(
                    "SELECT name, at::text FROM product_photo_files")]))
                z.writestr("schema.sql", layout)
                z.writestr("counts.json", json.dumps(counts, indent=1))
        with zipfile.ZipFile(part) as z:  # read it back: a damaged or short file is not a backup
            if z.testzip():
                raise RuntimeError("The backup file is damaged")
            for t, n in counts.items():
                with z.open(f"{t}.csv") as raw:
                    got = csv_rows(raw)
                if got != n:
                    raise RuntimeError(f"{t}: {got} rows in the backup, {n} in the database")
        part.replace(target)
        new, photos = await save_files(conn, folder / "files"), await save_photos(conn, folder / PHOTOS)
        for old in to_remove(p.name for p in folder.iterdir()):
            (folder / old).unlink()
        if unknown(layout, columns):  # the data is saved, but the owner must not think that it can be put back like this
            raise RuntimeError(f"saved, but its schema.sql doesn't know {', '.join(unknown(layout, columns))[:300]}")
        note = {"at": datetime.now(timezone.utc).isoformat(), "rows": sum(counts.values()),
                "mb": round(target.stat().st_size / 1048576, 1), "new_files": new, "new_photos": photos}
        await conn.execute("INSERT INTO app_settings (key, value) VALUES ('last_backup', $1::text::jsonb) "
                           "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()", json.dumps(note))
        return {**note, "tables": len(counts)}
    finally:
        await conn.close()


if __name__ == "__main__":
    where = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.home() / "Charm Studio Backups"
    where.mkdir(parents=True, exist_ok=True)
    try:
        line = f"OK {json.dumps(asyncio.run(main(where)))}"
    except Exception as e:  # noqa: BLE001  (the type only: a message could hold connection details)
        line = f"FAILED {type(e).__name__}" + (f": {e}" if type(e) is RuntimeError else "")
    with open(where / "backup-log.txt", "a", encoding="utf-8") as f:
        f.write(f"{datetime.now():%Y-%m-%d %H:%M} {line}\n")
    if sys.stdout:
        print(line)
    sys.exit(0 if line.startswith("OK") else 1)
