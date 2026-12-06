"""Worker entry point. M0: a heartbeat so the container and its health check run.
M2 adds the intake loop (upload, Nextcloud folder, Gmail +tag labels)."""

from __future__ import annotations

import logging
import signal
import time
from pathlib import Path

HEARTBEAT = Path("/tmp/worker-heartbeat")  # noqa: S108 (container-local)
log = logging.getLogger("secretary.worker")


class Worker:
    def __init__(self, interval: float = 10.0) -> None:
        self.interval = interval
        self.running = True

    def stop(self, *_: object) -> None:
        self.running = False

    def tick(self) -> None:
        HEARTBEAT.write_text(str(time.time()))

    def run(self) -> None:
        signal.signal(signal.SIGTERM, self.stop)
        signal.signal(signal.SIGINT, self.stop)
        log.info("worker started")
        while self.running:
            self.tick()
            time.sleep(self.interval)
        log.info("worker stopped")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    Worker().run()
