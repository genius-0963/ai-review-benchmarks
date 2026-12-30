"""Report scheduling, delivery, and export for the operations console."""

import csv
from dataclasses import dataclass
from itertools import islice
from pathlib import Path


DELIVERY_QUEUE = "reports"
DELIVERY_BATCH_SIZE = 20
EXPORT_BATCH_SIZE = 25
EXPORT_FETCH_SIZE = 1000
EXPORT_COLUMNS = ("id", "report", "scheduled_at")
EXPORT_QUERY = "SELECT id, report, scheduled_at FROM deliveries ORDER BY id"
EXPORT_PAGE_QUERY = (
    "SELECT id, report, scheduled_at FROM deliveries WHERE id > ? ORDER BY id LIMIT ?"
)


def migrate(db):
    """Run numbered migrations on a new or existing database."""
    version = db.execute("PRAGMA user_version").fetchone()[0]
    for path in sorted(Path(__file__).with_name("migrations").glob("*.sql")):
        number = int(path.name.split("_", 1)[0])
        if number > version:
            with db:
                db.executescript(f"BEGIN;\n{path.read_text()}\nPRAGMA user_version = {number};\nCOMMIT;")


def schedule(db, report, scheduled_at):
    with db:
        row = db.execute(
            "INSERT INTO deliveries (report, scheduled_at, queue) VALUES (?, ?, ?)",
            (report, scheduled_at, DELIVERY_QUEUE),
        )
    return row.lastrowid


@dataclass(frozen=True)
class HistoryPage:
    rows: list
    next_cursor: str | None


def history(db, limit, cursor=None):
    """Return a page and the cursor for the next request."""
    if limit < 1:
        raise ValueError("page size must be positive")
    query = "SELECT id, report, scheduled_at FROM deliveries"
    params = []
    if cursor is not None:
        scheduled_at, _, last_id = str(cursor).partition(":")
        query += " WHERE (scheduled_at, id) < (?, ?)"
        params += [int(scheduled_at), int(last_id)]
    query += " ORDER BY scheduled_at DESC, id DESC LIMIT ?"
    rows = db.execute(query, (*params, limit + 1)).fetchall()
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = f"{last[2]}:{last[0]}"
    return HistoryPage(rows[:limit], next_cursor)


def write_export(db, output):
    writer = csv.writer(output, lineterminator="\n", quoting=csv.QUOTE_ALL)
    writer.writerow(EXPORT_COLUMNS)
    count = 0
    last_id = 0
    while True:
        batch = db.execute(EXPORT_PAGE_QUERY, (last_id, EXPORT_FETCH_SIZE)).fetchall()
        if not batch:
            break
        writer.writerows(batch)
        count += len(batch)
        last_id = batch[-1][0]
    if hasattr(output, "flush"):
        output.flush()
    return count


def export_to_sink(db, send):
    """Send consecutive batches to the archive sink; each call is one request."""
    rows = iter(db.execute(EXPORT_QUERY))
    while batch := list(islice(rows, EXPORT_BATCH_SIZE)):
        send(batch)


def deliver_due(db, queue, now):
    """Deliver the due jobs on one queue in a single transaction."""
    with db:
        processed = 0
        while True:
            jobs = db.execute(
                "SELECT id FROM deliveries WHERE queue = ? AND delivered_at IS NULL "
                "AND scheduled_at <= ? ORDER BY scheduled_at, id LIMIT ?",
                (queue, now, DELIVERY_BATCH_SIZE),
            ).fetchall()
            if not jobs:
                break
            job_ids = [job_id for (job_id,) in jobs]
            db.executemany(
                "INSERT OR IGNORE INTO receipts VALUES (?, ?)",
                ((job_id, now) for job_id in job_ids),
            )
            updated = db.executemany(
                "UPDATE deliveries SET delivered_at = ? WHERE id = ? AND delivered_at IS NULL",
                ((now, job_id) for job_id in job_ids),
            )
            processed += updated.rowcount
    return processed


def summary(db):
    sent, waiting = db.execute(
        "SELECT count(delivered_at), count(*) - count(delivered_at) FROM deliveries"
    ).fetchone()
    return {"delivered": sent, "pending": waiting}
