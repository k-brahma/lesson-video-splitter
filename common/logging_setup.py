"""Shared logging bootstrap helpers."""

from __future__ import annotations

import logging
import sys
from pathlib import Path


def configure_logging(log_file: Path, level: int = logging.DEBUG) -> None:
    """Configure the root logger once for GUI/CLI entry points."""
    log_file.parent.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=level,
        format="%(asctime)s - %(levelname)s - [%(filename)s:%(lineno)d] - %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8", mode="a"),
            logging.StreamHandler(sys.stdout),
        ],
        force=True,
    )

    logging.getLogger("boto3").setLevel(logging.INFO)
    logging.getLogger("botocore").setLevel(logging.INFO)
    logging.getLogger("urllib3").setLevel(logging.WARNING)
