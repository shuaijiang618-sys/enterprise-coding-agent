"""沙箱健康探测与熔断（plan D17/D18）。"""

from __future__ import annotations

import logging
import threading
import time

from agent.core.settings import (
    SANDBOX_CIRCUIT_COOLDOWN_SEC,
    SANDBOX_CIRCUIT_THRESHOLD,
)

logger = logging.getLogger("agent.sandbox.health")

SANDBOX_UNAVAILABLE = "sandbox_unavailable"
SANDBOX_CIRCUIT_OPEN = "sandbox_circuit_open"


class SandboxHealth:
    def __init__(
        self,
        *,
        threshold: int | None = None,
        cooldown_sec: int | None = None,
    ) -> None:
        self._threshold = int(threshold or SANDBOX_CIRCUIT_THRESHOLD)
        self._cooldown = int(cooldown_sec or SANDBOX_CIRCUIT_COOLDOWN_SEC)
        self._failures = 0
        self._opened_at: float | None = None
        self._lock = threading.Lock()

    def probe(self) -> bool:
        """仅 docker ping（D17）。"""

        try:
            import docker
        except ImportError:
            return False
        try:
            client = docker.from_env()
            client.ping()
            return True
        except Exception:
            logger.exception("sandbox_probe_failed")
            return False

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self._threshold:
                self._opened_at = time.monotonic()
                logger.warning(
                    "sandbox_circuit open failures=%s cooldown=%s",
                    self._failures,
                    self._cooldown,
                )

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._opened_at = None

    def is_circuit_open(self) -> bool:
        with self._lock:
            if self._opened_at is None:
                return False
            elapsed = time.monotonic() - self._opened_at
            if elapsed >= self._cooldown:
                return False
            return True

    def rebuild(self) -> bool:
        """冷却后 prune 残留并 probe；成功则清零。"""

        with self._lock:
            if self._opened_at is not None:
                elapsed = time.monotonic() - self._opened_at
                if elapsed < self._cooldown:
                    return False
        try:
            import docker

            client = docker.from_env()
            for c in client.containers.list(all=True, filters={"label": "lx.aicoding.sandbox=1"}):
                try:
                    c.remove(force=True)
                except Exception:
                    logger.exception("sandbox_prune_failed id=%s", getattr(c, "id", "?"))
        except Exception:
            logger.exception("sandbox_rebuild_docker_failed")
        ok = self.probe()
        if ok:
            self.record_success()
        return ok


_HEALTH: SandboxHealth | None = None
_HEALTH_LOCK = threading.Lock()


def get_sandbox_health() -> SandboxHealth:
    global _HEALTH
    with _HEALTH_LOCK:
        if _HEALTH is None:
            _HEALTH = SandboxHealth()
        return _HEALTH
