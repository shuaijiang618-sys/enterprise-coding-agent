"""统一外联出口（allowlist + proxy + client）。"""

from agent.core.egress.allowlist import EGRESS_DENIED, EGRESS_UPSTREAM_ERROR, is_host_allowed

__all__ = ["EGRESS_DENIED", "EGRESS_UPSTREAM_ERROR", "is_host_allowed"]
