import logging
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def update_graph(store_path: Path) -> None:
    """Run graphify update on the store. Logs warnings on failure, never raises."""
    try:
        result = subprocess.run(
            ["graphify", "update", str(store_path)],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode != 0:
            logger.warning("graphify update failed (exit %d): %s", result.returncode, result.stderr)
    except Exception as exc:
        logger.warning("graphify update error: %s", exc)
