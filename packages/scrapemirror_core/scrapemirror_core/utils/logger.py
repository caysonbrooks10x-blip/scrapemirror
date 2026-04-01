"""Logging setup for ScrapeMirror."""
import logging
import sys


def setup_logging(level: str = "INFO", log_file: Optional[str] = None) -> None:
    """Configure logging for ScrapeMirror."""
    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file))

    logging.basicConfig(
        level=getattr(logging, level.upper()),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
    )
