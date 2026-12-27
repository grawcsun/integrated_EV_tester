import logging
from pathlib import Path

LOG_PATH = Path(__file__).parent.parent / "results" / "electrical_test.log"

def setup_logging() -> None:
    logger = logging.getLogger("electrical_tester")
    if logger.handlers: # already set up
        return

    logger.setLevel(logging.INFO)
    handler = logging.FileHandler(LOG_PATH, encoding="utf-8")
    handler.setFormatter(
        logging.Formatter("%(asctime)s | %(levelname)s | %(message)s")
    )
    logger.addHandler(handler)