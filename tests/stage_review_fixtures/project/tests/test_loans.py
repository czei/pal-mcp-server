import glob

import pytest
from library import db, loans, mail


@pytest.fixture(autouse=True)
def database(monkeypatch):
    monkeypatch.setattr(db.settings, "DATABASE", ":memory:")
    db._local.connection = None
    for path in sorted(glob.glob("migrations/*[!n].sql")):
        if not path.endswith(".down.sql"):
            db.connect().executescript(open(path).read())
    db.query("INSERT INTO members (name, email) VALUES ('Ada', 'ada@example.org'), ('Ben', 'ben@example.org')")
    db.query("INSERT INTO books (title) VALUES ('Emma')")


def test_a_book_is_lent_once():
    loans.check_out(1, 1)
    with pytest.raises(loans.NotAvailable):
        loans.check_out(1, 2)
    loans.return_book(1)
    loans.check_out(1, 2)


def test_failed_mail_is_tried_again(monkeypatch):
    mail.queue("ada@example.org", "Hello", "Hello")
    monkeypatch.setattr(mail, "send", lambda *a: (_ for _ in ()).throw(OSError()))
    for _ in range(mail.MAX_ATTEMPTS):
        mail.send_outbox()
    assert db.query("SELECT attempts, failed_at FROM outbox")[0]["failed_at"]
