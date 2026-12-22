import os
import sys

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if APP_DIR not in sys.path:
    sys.path.insert(0, APP_DIR)

os.environ.setdefault("PYTHONIOENCODING", "utf-8")
os.environ.setdefault("LOKY_MAX_CPU_COUNT", "2")
os.environ.setdefault("RAG_LIVE_NEWS", "0")  # no network in tests
