"""Test configuration.

Environment must be set BEFORE app modules are imported (settings are read at
import time), so this file sets defaults at collection time.
"""

import os

os.environ.setdefault("ORACULIS_DATABASE_URL", "sqlite+aiosqlite:///./test-oraculis.db")
os.environ.setdefault("ORACULIS_START_SCHEDULER", "false")
os.environ.setdefault("ORACULIS_AUTO_CREATE_TABLES", "true")
os.environ.setdefault("ORACULIS_SECRET_KEY", "test-secret")
