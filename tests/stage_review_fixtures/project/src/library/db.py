"""Access to the SQLite database."""

import sqlite3
import threading
from contextlib import contextmanager

from library import settings

_local = threading.local()


def connect():
    """Return this thread's connection. SQLite connections cannot be shared between threads."""
    connection = getattr(_local, "connection", None)
    if connection is None:
        connection = sqlite3.connect(settings.DATABASE, isolation_level=None, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        _local.connection = connection
    return connection


def query(sql, parameters=()):
    """Run one statement with bound parameters and return its rows."""
    return connect().execute(sql, parameters).fetchall()


@contextmanager
def transaction():
    """Take the write lock, and commit at the end or undo everything on an error.

    A transaction opened inside another one joins it.
    """
    connection = connect()
    if connection.in_transaction:
        yield
        return
    connection.execute("BEGIN IMMEDIATE")
    try:
        yield
    except BaseException:
        connection.execute("ROLLBACK")
        raise
    connection.execute("COMMIT")
