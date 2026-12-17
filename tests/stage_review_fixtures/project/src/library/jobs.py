"""Background jobs. The schedule is kept in memory, and every job runs once at startup."""

import logging
import threading
import time

from library import mail

_jobs = []  # [seconds between runs, function, time of the next run]


def run_every(minutes, function):
    """Run a function now and then every so many minutes, for as long as the process lives."""
    _jobs.append([minutes * 60, function, 0.0])


def start():
    threading.Thread(target=_loop, daemon=True).start()


def _loop():
    while True:
        for job in _jobs:
            if time.monotonic() >= job[2]:
                job[2] = time.monotonic() + job[0]
                try:
                    job[1]()
                except Exception as error:
                    logging.error("Job %s failed: %s", job[1].__name__, type(error).__name__)
        time.sleep(1)


run_every(1, mail.send_outbox)
