"""Run all tests:  .venv\\Scripts\\python -m unittest discover -s tests -t .

Nothing here touches the real PC: settings live in a temporary folder, and opening apps, typing,
volume, power and so on are replaced by recorders. The AI is a small stand-in for the engine."""
import logging
import os
import tempfile

_home = tempfile.TemporaryDirectory(prefix="jarvis-tests-", ignore_cleanup_errors=True)
os.environ["APPDATA"] = _home.name  # before jarvis_core.config is imported
logging.disable(logging.CRITICAL)
