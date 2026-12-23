"""Background expiry worker."""

import logging
import threading

from .engine import InventoryEngine

logger = logging.getLogger(__name__)


def run_expiry_worker(
    engine: InventoryEngine,
    stop_event: threading.Event,
    interval_seconds: int = 30,
) -> None:
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be positive")
    while not stop_event.is_set():
        try:
            released = engine.release_expired()
            if released:
                logger.info("Released %d expired reservation(s)", released)
        except Exception:
            logger.exception("Expiry worker cycle failed")
        stop_event.wait(interval_seconds)
