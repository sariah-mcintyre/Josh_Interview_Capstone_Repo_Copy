"""Logging configuration controlled by Settings.json."""
import logging


def configure_logging(settings):
    enabled = settings.get("logging", "terminal_feedback", default=True)
    level_name = settings.get("logging", "level", default="INFO").upper()
    level = getattr(logging, level_name, logging.INFO)
    logging.basicConfig(
        level=level if enabled else logging.WARNING,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        force=True,
    )
