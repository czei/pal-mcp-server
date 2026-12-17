"""Settings, read from the environment."""

import os

DATABASE = os.environ.get("LIBRARY_DATABASE", "library.db")
SMTP_HOST = os.environ.get("LIBRARY_SMTP_HOST", "localhost")
LOAN_DAYS = 21
