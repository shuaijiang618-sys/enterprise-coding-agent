#!/usr/bin/env python3
"""意图分类回归：优先验证最终任务类型（门控后），工具列表检查在依赖可用时执行。"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.core.task_intent import IntentClassification, classify_with_decision


def _boom(_prompt: str) -> IntentClassification:
    """稳定回归：不调用真实意图模型，走规则兜底 + 安全修正。"""

    raise RuntimeError("verify_task_intent_no_model")


def _final(prompt: str) -> str:
    return classify_with_decision(prompt, model_classify=_boom).final_kind


def _verify_classification() -> None:
    prompt = "先帮我解析一下整个项目的目录结构?"
    task_kind = _final(prompt)
    if task_kind != "analysis":
        raise AssertionError(f"任务类型识别错误：{task_kind}")

    qa_prompt = "当前项目的记忆文件内容是什么？"
    qa_task_kind = _final(qa_prompt)
    if qa_task_kind != "qa":
        raise AssertionError(f"普通问答不应进入方案或编码流程：{qa_prompt} -> {qa_task_kind}")

    coding_prompts = [
        "我想把这个项目的数据存储改为：sqlite数据库",
        "我想把这个项目的数据存储，改成sqlite",
        "把 JSON 存储迁移到 SQLite",
    ]
    for coding_prompt in coding_prompts:
        detected = _final(coding_prompt)
        if detected != "coding":
            raise AssertionError(f"改造类任务应识别为 coding：{coding_prompt} -> {detected}")

    readonly = _final("只 review，不要修改")
    if readonly == "coding":
        raise AssertionError(f"只读审查不得进入 coding：{readonly}")


def _verify_tools_if_available() -> None:
    try:
        from agent.tools import (
            add_review_finding,
            fetch_url,
            list_review_findings,
            open_gitee_pull_request,
            publish_gitee_pr_comment,
            web_search,
        )
    except Exception as exc:  # noqa: BLE001
        print(f"skip tool list checks: {exc}")
        return

    tools = [
        web_search,
        fetch_url,
        open_gitee_pull_request,
        publish_gitee_pr_comment,
        add_review_finding,
        list_review_findings,
    ]
    names = {getattr(item, "name", type(item).__name__) for item in tools}
    forbidden = {"clone_gitee_repo", "git_status", "commit_and_push"}
    leaked = forbidden.intersection(names)
    if leaked:
        raise AssertionError(f"工具列表暴露了已移除的仓库/Git 操作工具：{sorted(leaked)}")

    required = {"open_gitee_pull_request", "publish_gitee_pr_comment"}
    missing = required.difference(names)
    if missing:
        raise AssertionError(f"编码任务缺少 Gitee 平台 API 工具：{sorted(missing)}")


def main() -> int:
    _verify_classification()
    _verify_tools_if_available()
    print("task intent verification passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
