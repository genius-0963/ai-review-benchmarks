import csv
import io
import sqlite3

import reports


def make_db():
    db = sqlite3.connect(":memory:")
    reports.migrate(db)
    return db


def test_export_writes_header_and_rows():
    db = make_db()
    reports.schedule(db, "alpha", 100)
    reports.schedule(db, "bravo", 200)
    out = io.StringIO()
    count = reports.write_export(db, out)
    rows = list(csv.reader(io.StringIO(out.getvalue())))
    assert rows[0] == ["id", "report", "scheduled_at"]
    assert rows[1:] == [["1", "alpha", "100"], ["2", "bravo", "200"]]
    assert count == 2


def test_export_escapes_commas_quotes_and_newlines():
    db = make_db()
    reports.schedule(db, 'a,"b"\nc', 100)
    out = io.StringIO()
    reports.write_export(db, out)
    rows = list(csv.reader(io.StringIO(out.getvalue())))
    assert rows[1] == ["1", 'a,"b"\nc', "100"]


def test_export_uses_lf_line_endings():
    db = make_db()
    reports.schedule(db, "alpha", 100)
    out = io.StringIO()
    reports.write_export(db, out)
    assert "\r" not in out.getvalue()


def test_export_empty_table_writes_header_only():
    db = make_db()
    out = io.StringIO()
    count = reports.write_export(db, out)
    rows = list(csv.reader(io.StringIO(out.getvalue())))
    assert rows == [["id", "report", "scheduled_at"]]
    assert count == 0


def test_export_crosses_fetchmany_batch_boundary():
    db = make_db()
    db.executemany(
        "INSERT INTO deliveries (report, scheduled_at, queue) VALUES (?, ?, ?)",
        ((f"r{i}", i, "reports") for i in range(reports.EXPORT_FETCH_SIZE + 1)),
    )
    db.commit()
    out = io.StringIO()
    count = reports.write_export(db, out)
    rows = list(csv.reader(io.StringIO(out.getvalue())))
    assert count == reports.EXPORT_FETCH_SIZE + 1
    assert len(rows) == reports.EXPORT_FETCH_SIZE + 2
    assert rows[-1][0] == str(reports.EXPORT_FETCH_SIZE + 1)


def test_export_orders_by_id():
    db = make_db()
    reports.schedule(db, "first", 300)
    reports.schedule(db, "second", 100)
    reports.schedule(db, "third", 200)
    out = io.StringIO()
    reports.write_export(db, out)
    names = [row[1] for row in csv.reader(io.StringIO(out.getvalue()))][1:]
    assert names == ["first", "second", "third"]
