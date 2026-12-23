from __future__ import annotations

import os
from datetime import date
from pathlib import Path

from agent.env_utils import get_env

# 项目根目录固定为当前课程项目目录。Windows 开发环境通常是
# E:\my_project\LX_AICoding，Linux/Docker 部署时通常是 /opt/lx-aicoding/app。
# 后续所有本项目自己的数据文件、日志文件都默认放在这个目录下面，
# 避免 LangGraph dev 或第三方工具把文件散落到隐藏目录中。
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# SQLite 数据目录：默认使用项目内 data/。
# 用户仍然可以通过 .env 覆盖，但课程版推荐显式落在项目目录中，
# 方便讲课时直接打开 SQLite 文件观察 checkpoint 和业务 Store 的区别。
DATA_DIR = Path(get_env("LX_AICODING_DATA_DIR", str(PROJECT_ROOT / "data"))).resolve()
CHECKPOINT_DB_PATH = Path(
    get_env("CHECKPOINT_DB_PATH", str(DATA_DIR / "checkpoints.sqlite"))
).resolve()
STORE_DB_PATH = Path(get_env("STORE_DB_PATH", str(DATA_DIR / "store.sqlite"))).resolve()
LANGGRAPH_STORE_DB_PATH = Path(
    get_env("LANGGRAPH_STORE_DB_PATH", str(DATA_DIR / "langgraph_store.sqlite"))
).resolve()

# 日志目录：所有后端日志和 Agent 运行日志都写入项目内 logs/。
# 这样既能在控制台实时看，也能在课后通过日志文件复盘 Agent 做了什么。
LOG_DIR = Path(get_env("LX_AICODING_LOG_DIR", str(PROJECT_ROOT / "logs"))).resolve()
LOG_LEVEL = get_env("LX_AICODING_LOG_LEVEL", "INFO").upper()
LOG_ROTATION_WHEN = get_env("LX_AICODING_LOG_WHEN", "midnight")
LOG_ROTATION_INTERVAL = int(get_env("LX_AICODING_LOG_INTERVAL", "1"))
LOG_RETENTION_DAYS = int(get_env("LX_AICODING_LOG_RETENTION_DAYS", "14"))


def log_date_text(target_date: date | None = None) -> str:
    """返回历史日志文件使用的日期文本。

    TimedRotatingFileHandler 当前写入固定文件名，例如 backend.log；
    历史文件默认追加 YYYY-MM-DD 后缀，例如 backend.log.2026-07-10。
    这个函数保留给日志 API 读取历史日期时使用。
    """

    return (target_date or date.today()).isoformat()


def backend_log_path(target_date: date | None = None) -> Path:
    """返回后端日志路径。

    不传日期时返回当前正在写入的固定文件名；传日期时返回标准轮转后的
    历史文件名。
    """

    if target_date is None:
        return LOG_DIR / "backend.log"
    return LOG_DIR / f"backend.log.{log_date_text(target_date)}"


def agent_log_path(target_date: date | None = None) -> Path:
    """返回 Agent 运行日志路径。"""

    if target_date is None:
        return LOG_DIR / "agent-runs.log"
    return LOG_DIR / f"agent-runs.log.{log_date_text(target_date)}"


BACKEND_LOG_PATH = backend_log_path()
AGENT_LOG_PATH = agent_log_path()

def _default_workspace_root() -> str:
    """返回跨平台默认 Agent 工作区。

    生产部署应优先通过 AI_WORKSPACE_ROOT 显式配置，例如：
    - Linux/Docker: /opt/lx-aicoding/workspace
    - Windows: E:\ai_workspace

    默认值只用于本地开发兜底，避免代码里写死某一个操作系统路径。
    """

    if os.name == "nt":
        return r"E:\ai_workspace"
    return str(PROJECT_ROOT.parent / "ai_workspace")


# Agent 操作真实代码仓库时使用的工作区。它和项目源码目录分离，
# 避免 Agent 在执行用户任务时误改 LX-AICODING 项目本身。
WORKSPACE_ROOT = Path(get_env("AI_WORKSPACE_ROOT", _default_workspace_root())).expanduser().resolve()
PROJECTS_DIR = WORKSPACE_ROOT / "projects"

# DeepAgents skills 目录。课程版统一放在 WORKSPACE_ROOT/skills，
# 这样可以通过 DeepAgents 原生 backend route 暴露为 `/skills/`。
SKILLS_DIR = WORKSPACE_ROOT / "skills"


def _parse_intent_confidence_threshold(raw: str | None, *, default: float = 0.70) -> float:
    """解析意图分类置信度阈值；非法或空值时回退默认 0.70。"""

    if raw is None or not str(raw).strip():
        return default
    try:
        value = float(str(raw).strip())
    except ValueError:
        return default
    if value < 0 or value > 1:
        return default
    return value


# 意图分类：模型 confidence 低于该阈值时不采信模型类型，改走规则兜底（spec B2）。
INTENT_CONFIDENCE_THRESHOLD = _parse_intent_confidence_threshold(
    get_env("INTENT_CONFIDENCE_THRESHOLD", "0.70")
)


def _parse_positive_int(raw: str | None, *, default: int) -> int:
    """解析正整数配置；非法或空值时回退默认。"""

    if raw is None or not str(raw).strip():
        return default
    try:
        value = int(str(raw).strip())
    except ValueError:
        return default
    if value <= 0:
        return default
    return value


# 上下文预算（字符近似体量，plan D1–D5）。
CONTEXT_BUDGET_CHARS = _parse_positive_int(get_env("CONTEXT_BUDGET_CHARS", "32000"), default=32000)
CONTEXT_KEEP_TURNS = _parse_positive_int(get_env("CONTEXT_KEEP_TURNS", "6"), default=6)
TOOL_OUTPUT_MAX_CHARS = _parse_positive_int(get_env("TOOL_OUTPUT_MAX_CHARS", "8000"), default=8000)
ERROR_STACK_MAX_CHARS = _parse_positive_int(get_env("ERROR_STACK_MAX_CHARS", "2000"), default=2000)
REPO_MEMORY_INJECT_CHARS = _parse_positive_int(get_env("REPO_MEMORY_INJECT_CHARS", "6000"), default=6000)


def _parse_bool(raw: str | None, *, default: bool = False) -> bool:
    """解析布尔环境变量；仅 1/true/yes/on（大小写不敏感）为真。"""

    if raw is None or not str(raw).strip():
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


# Langfuse 最小观测（plan D2/D3/D9）：默认关闭；需 ENABLED + 双 Key 才就绪。
LANGFUSE_ENABLED = _parse_bool(get_env("LANGFUSE_ENABLED", ""), default=False)
LANGFUSE_PUBLIC_KEY = get_env("LANGFUSE_PUBLIC_KEY", "").strip()
LANGFUSE_SECRET_KEY = get_env("LANGFUSE_SECRET_KEY", "").strip()
LANGFUSE_HOST = get_env("LANGFUSE_HOST", "").strip()
LANGFUSE_SUMMARY_MAX_CHARS = _parse_positive_int(
    get_env("LANGFUSE_SUMMARY_MAX_CHARS", "500"), default=500
)


def observability_ready() -> bool:
    """外部观测是否可导出：开关开且公私钥均非空。"""

    return bool(LANGFUSE_ENABLED and LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY)


# 模型调用限额（P2 middleware assembly；原 server.MODEL_CALL_RECURSION_LIMIT）。
MODEL_CALL_RECURSION_LIMIT = _parse_positive_int(
    get_env("MODEL_CALL_RECURSION_LIMIT", "5000"), default=5000
)


def _parse_runtime_mode(raw: str | None, *, default: str = "local") -> str:
    """解析 RUNTIME_MODE；仅 local/external，非法回退 local。"""

    if raw is None or not str(raw).strip():
        return default
    value = str(raw).strip().lower()
    if value in {"local", "external"}:
        return value
    return default


# P2 Worker / 外置状态（plan D1/D18）：默认 local 可教学退化。
RUNTIME_MODE = _parse_runtime_mode(get_env("RUNTIME_MODE", "local"))
REDIS_URL = get_env("REDIS_URL", "").strip()
STORE_DATABASE_URL = get_env("STORE_DATABASE_URL", "").strip()
CHECKPOINT_DATABASE_URL = get_env("CHECKPOINT_DATABASE_URL", "").strip()
WORKER_CLAIM_TTL_SEC = _parse_positive_int(get_env("WORKER_CLAIM_TTL_SEC", "90"), default=90)
WORKER_HEARTBEAT_SEC = _parse_positive_int(get_env("WORKER_HEARTBEAT_SEC", "30"), default=30)
JOB_UNCLAIMED_TIMEOUT_SEC = _parse_positive_int(
    get_env("JOB_UNCLAIMED_TIMEOUT_SEC", "120"), default=120
)


def _parse_sandbox_mode(raw: str | None, *, default: str = "local") -> str:
    """解析 SANDBOX_MODE；仅 local/isolated，非法回退 local。"""

    if raw is None or not str(raw).strip():
        return default
    value = str(raw).strip().lower()
    if value in {"local", "isolated"}:
        return value
    return default


# P3 沙箱 / egress（plan D1/D20）：默认 local 教学退化。
SANDBOX_MODE = _parse_sandbox_mode(get_env("SANDBOX_MODE", "local"))
SANDBOX_IMAGE = get_env("SANDBOX_IMAGE", "lx-aicoding-sandbox:local").strip() or "lx-aicoding-sandbox:local"
EGRESS_PROXY_HOST = get_env("EGRESS_PROXY_HOST", "127.0.0.1").strip() or "127.0.0.1"
EGRESS_PROXY_PORT = _parse_positive_int(get_env("EGRESS_PROXY_PORT", "18080"), default=18080)
EGRESS_FORCE = _parse_bool(get_env("EGRESS_FORCE", ""), default=False)
EGRESS_ALLOWLIST = get_env("EGRESS_ALLOWLIST", "").strip()
EGRESS_ALLOWLIST_REPLACE = _parse_bool(get_env("EGRESS_ALLOWLIST_REPLACE", ""), default=False)
SANDBOX_CIRCUIT_THRESHOLD = _parse_positive_int(
    get_env("SANDBOX_CIRCUIT_THRESHOLD", "3"), default=3
)
SANDBOX_CIRCUIT_COOLDOWN_SEC = _parse_positive_int(
    get_env("SANDBOX_CIRCUIT_COOLDOWN_SEC", "300"), default=300
)
SANDBOX_MEM_LIMIT = get_env("SANDBOX_MEM_LIMIT", "2g").strip() or "2g"
SANDBOX_CPU_LIMIT = get_env("SANDBOX_CPU_LIMIT", "2").strip() or "2"
SANDBOX_EXEC_TIMEOUT_SEC = _parse_positive_int(
    get_env("SANDBOX_EXEC_TIMEOUT_SEC", "300"), default=300
)
