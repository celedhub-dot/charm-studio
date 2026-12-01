"""One-time historical import. Defaults to a read-only preview."""
import argparse
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import hashlib
import mimetypes
from pathlib import Path
import re
import sqlite3
import zipfile

import asyncpg
from dotenv import dotenv_values


ROOT = Path(r"C:\Users\DELL\Desktop\wtsp")
DOWNLOADS = Path(r"C:\Users\DELL\Downloads")
MEDIA = (ROOT / "WhatsApp Business" / "Media").resolve()
IST = timezone(timedelta(hours=5, minutes=30))
END = datetime(2026, 12, 1, 14, 13, tzinfo=IST)
START = END - timedelta(days=7)
LABEL = "CELED HUB Meesho"
KINDS = {0: "text", 1: "image", 2: "audio", 3: "video", 4: "contacts",
         5: "location", 9: "document", 13: "video", 20: "sticker", 25: "document"}
HEADER = re.compile(r"^\s*\[(\d{1,2}/\d{1,2}/\d{2,4}),\s*(\d{1,2}:\d\d:\d\d\s*[AP]M)\]\s*(.*)$", re.I)
MARKS = str.maketrans("", "", "\u200e\u200f\u202a\u202b\u202c\u2066\u2067\u2069")


def digest(*parts):
    return hashlib.sha256(repr(parts).encode()).hexdigest()


def normalized(body):
    return " ".join(body.translate(MARKS).split())


def backup(stats):
    path = ROOT / "msgstore-decrypted.db"
    query = """
        WITH phones AS (
          SELECT x.lid_row_id, min(p.user) AS phone FROM jid_map x
          JOIN jid p ON p._id=x.jid_row_id AND p.server='s.whatsapp.net'
          GROUP BY x.lid_row_id HAVING count(DISTINCT p.user)=1
        )
        SELECT CASE WHEN j.server='lid' THEN p.phone ELSE j.user END,
               m.from_me,m.key_id,m.timestamp,m.message_type,m.text_data,
               mm.media_caption,mm.file_path,mm.mime_type
        FROM message m JOIN chat c ON c._id=m.chat_row_id
        JOIN jid j ON j._id=c.jid_row_id
        LEFT JOIN phones p ON p.lid_row_id=j._id AND j.server='lid'
        LEFT JOIN message_media mm ON mm.message_row_id=m._id
        WHERE j.server IN ('s.whatsapp.net','lid') AND m.timestamp BETWEEN ? AND ?
        ORDER BY m.timestamp,m._id
    """
    with sqlite3.connect(path.as_uri() + "?mode=ro", uri=True) as db:
        for phone, outgoing, key, ms, code, text, caption, path, mime in db.execute(
            query, (int(START.timestamp() * 1000), int(END.timestamp() * 1000))
        ):
            if not re.fullmatch(r"[1-9]\d{7,14}", phone or "") or phone == "918527376853":
                stats["unresolved_or_self"] += 1
                continue
            kind = KINDS.get(code)
            body = text or caption or ""
            if code == 7 or (not kind and not body) or (kind == "text" and not body):
                stats["system_or_unsupported"] += 1
                continue
            direction = "out" if outgoing else "in"
            at = datetime.fromtimestamp(ms / 1000, timezone.utc)
            mid = "history-6853-" + digest(phone, direction, key or (ms, code, body))
            media_path = (MEDIA.parent / path).resolve() if path else None
            if media_path and (not media_path.is_relative_to(MEDIA) or not media_path.is_file()):
                media_path = None
            filename = Path(path).name if path else ""
            if "\0" in body:
                body = body.replace("\0", "")
            yield mid, phone, direction, kind or "text", body, at, filename, media_path, mime


def archive_messages(stats, start, end):
    for path in sorted(DOWNLOADS.glob("+91*.zip")):
        if datetime.fromtimestamp(path.stat().st_mtime, IST).date() != end.date():
            continue
        phone = re.sub(r"\D", "", path.stem.split(" (")[0])
        if not re.fullmatch(r"91\d{10}", phone):
            continue
        with zipfile.ZipFile(path) as archive:
            for name in archive.namelist():
                if not name.lower().endswith(".txt"):
                    continue
                records = []
                for line in archive.read(name).decode("utf-8-sig").splitlines():
                    match = HEADER.match(line.translate(MARKS))
                    if match:
                        raw_date, raw_time, content = match.groups()
                        year = "%Y" if len(raw_date.rsplit("/", 1)[-1]) == 4 else "%y"
                        at = datetime.strptime(
                            raw_date + " " + normalized(raw_time), f"%m/%d/{year} %I:%M:%S %p"
                        ).replace(tzinfo=IST)
                        records.append((at, [content]))
                    elif records:
                        records[-1][1].append(line)
                for at, lines in records:
                    if not start <= at <= end or ": " not in lines[0]:
                        continue
                    sender, first = lines[0].split(": ", 1)
                    if re.sub(r"\D", "", sender) == phone:
                        direction = "in"
                    elif normalized(sender).casefold() in {"you", "celed hub", LABEL.casefold()}:
                        direction = "out"
                    else:
                        stats["zip_unresolved_sender"] += 1
                        continue
                    body = "\n".join([first, *lines[1:]]).translate(MARKS).strip()
                    if not body or body.casefold() in {"<media omitted>", "image omitted", "video omitted",
                                                       "audio omitted", "sticker omitted", "document omitted"}:
                        stats["zip_media_placeholder"] += 1
                        continue
                    mid = "history-6853-zip-" + digest(phone, direction, at.timestamp(), normalized(body))
                    yield mid, phone, direction, "text", body, at, "", None, None


def fingerprint(phone, direction, body, at):
    return phone, direction, normalized(body), int(at.timestamp())


async def main(apply, exports_only):
    end = datetime.now(IST) if exports_only else END
    start = end - timedelta(days=7)
    stats = Counter()
    rows = {} if exports_only else {row[0]: row for row in backup(stats)}
    matching = {fingerprint(row[1], row[2], row[4], row[5]) for row in rows.values() if row[4]}
    for row in archive_messages(stats, start, end):
        phone, direction, body, at = row[1], row[2], row[4], row[5]
        key = fingerprint(phone, direction, body, at)
        if any(key[:3] + (key[3] + offset,) in matching for offset in (-1, 0, 1)):
            stats["zip_overlap"] += 1
            continue
        matching.add(key)
        rows[row[0]] = row
        stats["zip_only"] += 1

    env = dotenv_values(r"C:\Users\DELL\Desktop\Charm Studio\backend\.env")
    conn = await asyncpg.connect(env["DATABASE_URL"], statement_cache_size=0, timeout=12, command_timeout=45)
    try:
        async with conn.transaction(readonly=not apply):
            label = await conn.fetchval(
                "select label from public.wa_numbers where phone_id=$1 and active",
                "1428412433696404",
            )
            if label != LABEL:
                raise RuntimeError("Expected active inbox was not found")
            if apply:
                await conn.execute("select pg_advisory_xact_lock(1428412433696404)")
            existing = await conn.fetch(
                """select id,customer_phone,direction,body,created_at
                   from public.wa_messages where number_label=$1 and created_at between $2 and $3""",
                LABEL, start - timedelta(seconds=3), end + timedelta(seconds=3),
            )
            ids = {row["id"] for row in existing}
            fingerprints = {fingerprint(row["customer_phone"], row["direction"], row["body"], row["created_at"])
                            for row in existing if row["body"]}
            pending = []
            for row in rows.values():
                key = fingerprint(row[1], row[2], row[4], row[5])
                if row[0] in ids or (row[4] and any(
                    key[:3] + (key[3] + offset,) in fingerprints for offset in range(-3, 4)
                )):
                    stats["live_overlap"] += 1
                else:
                    pending.append(row)
            stats["new_messages"] = len(pending)
            stats["customer_threads"] = len({row[1] for row in pending})
            stats["available_attachments"] = sum(
                bool(row[7] and row[7].stat().st_size <= 10 * 1024 * 1024) for row in pending
            )
            stats["attachment_bytes"] = sum(
                row[7].stat().st_size for row in pending if row[7] and row[7].stat().st_size <= 10 * 1024 * 1024
            )
            print("Preview", dict(stats), flush=True)
            if pending:
                print("New message timestamps (IST):",
                      min(row[5] for row in pending).astimezone(IST).isoformat(),
                      max(row[5] for row in pending).astimezone(IST).isoformat())
            if apply:
                await write_history(conn, pending)
        if apply:
            count = await conn.fetchval(
                "select count(*) from public.wa_messages where number_label=$1 and id=any($2::text[])",
                LABEL, list(rows),
            )
            linked = await conn.fetchrow(
                """select count(distinct c.customer_phone) as customer_data_chats,
                          count(distinct c.customer_phone) filter (where o.id is not null) as with_saved_orders,
                          count(distinct m.id) filter (where f.id is not null) as attachments
                   from public.wa_messages m join public.wa_contacts c using (number_label,customer_phone)
                   left join public.orders o on (o.channel,o.customer_phone)=(c.number_label,c.customer_phone)
                   left join public.team_files f on 'team:'||f.id=m.media_id
                   where m.number_label=$1 and m.id=any($2::text[])""",
                LABEL, list(rows),
            )
            print("Verified historical messages in inbox:", count, dict(linked))
    finally:
        await conn.close()


async def write_history(conn, pending):
    latest = {}
    messages = []
    files = []
    file_sql = """insert into public.team_files (id,data,mime,name,size)
                  values ($1,$2,$3,$4,$5) on conflict (id) do nothing"""
    for mid, phone, direction, kind, body, at, filename, path, mime in sorted(pending, key=lambda row: row[5]):
        media_id = ""
        if path and path.stat().st_size <= 10 * 1024 * 1024:
            data = path.read_bytes()
            mime = mime or mimetypes.guess_type(filename)[0] or "application/octet-stream"
            if mime.split(";")[0].strip().lower() in {"text/html", "image/svg+xml", "application/xhtml+xml"}:
                mime = "application/octet-stream"
            file_id = digest(mid, filename)
            files.append((file_id, data, mime, filename, len(data)))
            if len(files) == 12:
                await conn.executemany(file_sql, files)
                files.clear()
            media_id = "team:" + file_id
        messages.append((mid, LABEL, phone, direction, kind, body, "sent" if direction == "out" else "received",
                         at, media_id, mime or "", filename))
        latest[phone] = (at, (body or filename or f"[{kind}]")[:120])
    if files:
        await conn.executemany(file_sql, files)
    await conn.executemany(
            """insert into public.wa_messages
               (id,number_label,customer_phone,direction,kind,body,status,source,created_at,media_id,media_mime,media_name)
               values ($1,$2,$3,$4,$5,$6,$7,'history_import',$8,$9,$10,$11)
               on conflict (id) do nothing""",
        messages,
    )
    await conn.executemany(
        """insert into public.wa_contacts (number_label,customer_phone,last_message_at,last_preview)
           values ($1,$2,$3,$4) on conflict (number_label,customer_phone) do update
           set last_message_at=excluded.last_message_at,last_preview=excluded.last_preview
           where excluded.last_message_at>wa_contacts.last_message_at""",
        [(LABEL, phone, at, preview) for phone, (at, preview) in latest.items()],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--exports-only", action="store_true")
    args = parser.parse_args()
    asyncio.run(main(args.apply, args.exports_only))
