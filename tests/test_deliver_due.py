import sqlite3

import reports


def make_db():
    db = sqlite3.connect(":memory:")
    reports.migrate(db)
    return db


def test_deliver_due_processes_all_jobs_across_batch_boundaries():
    for n in (0, 1, 19, 20, 21, 39, 40, 41, 85):
        db = make_db()
        for i in range(n):
            reports.schedule(db, f"r{i}", 100)
        assert reports.deliver_due(db, "reports", 200) == n
        receipt_ids = {
            row[0]
            for row in db.execute("SELECT delivery_id FROM receipts").fetchall()
        }
        delivered_ids = {
            row[0]
            for row in db.execute(
                "SELECT id FROM deliveries WHERE delivered_at IS NOT NULL"
            ).fetchall()
        }
        assert receipt_ids == delivered_ids
        assert len(receipt_ids) == n
        assert db.execute(
            "SELECT count(*) FROM deliveries WHERE delivered_at IS NULL"
        ).fetchone()[0] == 0


def test_deliver_due_only_processes_due_jobs_on_matching_queue():
    db = make_db()
    reports.schedule(db, "due", 100)
    reports.schedule(db, "future", 300)
    db.execute(
        "INSERT INTO deliveries (report, scheduled_at, queue) VALUES (?, ?, ?)",
        ("other-queue", 100, "other"),
    )
    db.commit()
    assert reports.deliver_due(db, "reports", 200) == 1
    pending = db.execute(
        "SELECT report FROM deliveries WHERE delivered_at IS NULL ORDER BY id"
    ).fetchall()
    assert [row[0] for row in pending] == ["future", "other-queue"]


def test_deliver_due_tolerates_preexisting_receipt():
    db = make_db()
    for i in range(3):
        reports.schedule(db, f"r{i}", 100)
    first_id = db.execute("SELECT id FROM deliveries ORDER BY id LIMIT 1").fetchone()[0]
    db.execute("INSERT INTO receipts VALUES (?, ?)", (first_id, 150))
    db.commit()
    assert reports.deliver_due(db, "reports", 200) == 3
    assert db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 3
    assert db.execute(
        "SELECT count(*) FROM deliveries WHERE delivered_at IS NULL"
    ).fetchone()[0] == 0


def test_deliver_due_is_idempotent_on_repeat_runs():
    db = make_db()
    for i in range(25):
        reports.schedule(db, f"r{i}", 100)
    assert reports.deliver_due(db, "reports", 200) == 25
    assert reports.deliver_due(db, "reports", 200) == 0
    assert db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 25
