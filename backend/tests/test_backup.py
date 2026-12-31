"""The daily backup and putting it back: made-up data goes into one throwaway schema, is saved, and restored into another.

    python tests/test_backup.py
"""
import asyncio
import json
import os
import secrets
import sys
import tempfile
import zipfile
from pathlib import Path

import asyncpg
from dotenv import load_dotenv

BACKEND = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(BACKEND), str(BACKEND / "scripts")]
load_dotenv(BACKEND / ".env")
import backup  # noqa: E402
import restore  # noqa: E402

FROM, TO, OLD = (f"charm_test_backup_{x}_{secrets.token_hex(4)}" for x in "abc")
SQL = (BACKEND / "schema.sql").read_text(encoding="utf-8")
passed = 0


def check(cond, label, extra=""):
    global passed
    assert cond, f"FAILED: {label} {extra}"
    passed += 1
    print("  ok ", label)


def layouts():
    known = {"packet_scans": ["code", "way"], "wa_contacts": ["customer_phone", "unanswered"]}
    check(backup.unknown(SQL, known) == [], "today's layout knows its tables, and the columns added later")
    check(backup.unknown(SQL, {"packet_scans": ["code", "weight"], "new_table": ["x"]}) == ["packet_scans.weight", "new_table"], "a new column and a new table are noticed")
    old = SQL[:SQL.index("CREATE TABLE IF NOT EXISTS packet_scans")]
    check(backup.unknown(old, known) == ["packet_scans"], "an older layout is noticed (some backups of December 2026 had one)")
    check(backup.unknown(backup.live_layout(known), known) == [], "the backup picks a layout that knows them")


async def rows(c, schema):
    names = [r[0] for r in await c.fetch("SELECT tablename FROM pg_tables WHERE schemaname=$1", schema)]
    return {t: sorted(r[0] for r in await c.fetch(f'SELECT md5(x::text) FROM "{schema}"."{t}" x')) for t in names}


async def main():
    c = await asyncpg.connect(os.environ["DATABASE_URL"], statement_cache_size=0)

    async def do(sql, *args):
        await c.execute(f'SET search_path TO "{FROM}"')
        return await c.execute(sql, *args)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        try:
            await c.execute(f'CREATE SCHEMA "{FROM}"')
            await do(SQL)
            for i in range(5):
                await do("INSERT INTO orders (id, order_id, product_name) VALUES ($1, $2, $3)", f"o{i}", f"MADE-UP-{i}", "Asha")
                await do("INSERT INTO wa_contacts (number_label, customer_phone, name) VALUES ('shop', $1, $2)", f"91900000000{i}", f'Asha "{i}",\nनाम')
                await do("INSERT INTO team_files (id, data, mime, name, size) VALUES ($1, $2, 'image/png', 'a.png', 9)", f"file{i}", b"\x00\xffphoto-%d" % i)
                await do("INSERT INTO product_photo_files (name, data) VALUES ($1, $2)", f"{i:024x}.jpg", b"\xff\xd8pic,\n\"%d" % i)
            first = await backup.main(folder, FROM)
            check(first["new_files"] == first["new_photos"] == 5 and first["rows"] >= 5, "the first backup takes every file and photo", first)
            with zipfile.ZipFile(next(folder.glob("charm-*.zip"))) as z:
                check("product_photo_files.csv" not in z.namelist() and len(json.loads(z.read("product_photos.json"))) == 5, "the daily file names the photos and doesn't hold them again")
            check((folder / "product photos" / f"{3:024x}.jpg").read_bytes() == b"\xff\xd8pic,\n\"3", "a photo is saved as it is")
            second = await backup.main(folder, FROM)
            check(second["new_files"] == second["new_photos"] == 0, "nothing new: no photo is read again", second)
            await do("UPDATE product_photo_files SET data = $2 WHERE name = $1", f"{2:024x}.jpg", b"\xff\xd8better")
            await do("INSERT INTO product_photo_files (name, data) VALUES ($1, $2)", f"{9:024x}.jpg", b"\xff\xd8new")
            check((await backup.main(folder, FROM))["new_photos"] == 2, "a new photo and a changed one are read")
            old = folder / "old layout.zip"
            with zipfile.ZipFile(next(folder.glob("charm-*.zip"))) as z, zipfile.ZipFile(old, "w") as new:
                for n in z.namelist():
                    new.writestr(n, SQL[:SQL.index("CREATE TABLE IF NOT EXISTS packet_scans")] if n == "schema.sql" else z.read(n))
            await restore.main(old, OLD, True)
            await restore.main(next(folder.glob("charm-*.zip")), TO, True)
            was, got = await rows(c, FROM), await rows(c, TO)
            was["app_settings"] = got["app_settings"] = []  # the time of the last backup is noted after it
            check(set(was) == set(got) and [t for t in was if was[t] != got[t]] == [], "put back: every table, row, file and photo is the same", [t for t in was if was[t] != got.get(t)])
            before = await rows(c, OLD)
            before["app_settings"] = []
            check(before == got, "a backup whose own layout is too old is put back the same way")
            try:
                await restore.main(next(folder.glob("charm-*.zip")), FROM, True)
                refused = False
            except SystemExit:
                refused = True
            check(refused, "a schema with data is never written over")
            await do("ALTER TABLE packet_scans ADD COLUMN made_up_column text")
            try:
                await backup.main(folder, FROM)
                said = ""
            except RuntimeError as e:
                said = str(e)
            check("packet_scans.made_up_column" in said and next(folder.glob("charm-*.zip")).stat().st_size > 0, "a layout that is too old: the data is saved, and the backup says that it failed", said)
        finally:
            for s in (FROM, TO, OLD):
                await c.execute(f'DROP SCHEMA IF EXISTS "{s}" CASCADE')
            await c.close()


layouts()
asyncio.run(main())
print(f"\n{passed} checks OK")
