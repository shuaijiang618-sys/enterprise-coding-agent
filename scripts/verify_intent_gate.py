#!/usr/bin/env python3
"""无真实模型验证意图 confidence 门控（P0-Intent-Confidence-Eval）。

通过注入假模型结果覆盖 AC-1～7、AC-10 的可自动化部分。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.task_intent import IntentClassification, classify_with_decision


def _cls(kind: str, confidence: float, reason: str = "mock") -> IntentClassification:
    return IntentClassification(task_kind=kind, confidence=confidence, reason=reason)  # type: ignore[arg-type]


def _expect(cond: bool, msg: str) -> None:
    if not cond:
        raise AssertionError(msg)


def test_ac1_high_confidence_trusted() -> None:
    decision = classify_with_decision(
        "请解释一下什么是依赖注入",
        model_classify=lambda _p: _cls("qa", 0.91, "高置信问答"),
    )
    _expect(decision.final_kind == "qa", f"AC-1 final={decision.final_kind}")
    _expect(decision.source == "model", f"AC-1 source={decision.source}")
    _expect(decision.gated is False, "AC-1 should not gate")


def test_ac2_low_confidence_not_trusted() -> None:
    decision = classify_with_decision(
        "请解释一下什么是依赖注入",
        model_classify=lambda _p: _cls("coding", 0.40, "低置信误报"),
    )
    _expect(decision.gated is True, "AC-2 gated")
    _expect(decision.source == "low_confidence", f"AC-2 source={decision.source}")
    _expect(decision.model_kind == "coding", "AC-2 keep model_kind for audit")
    _expect(decision.final_kind != "coding", f"AC-2 must not take low-conf coding: {decision.final_kind}")


def test_ac3_low_conf_coding_without_implement() -> None:
    decision = classify_with_decision(
        "帮我看看这个模块大概在做什么",
        model_classify=lambda _p: _cls("coding", 0.55, "低置信"),
    )
    _expect(decision.gated is True, "AC-3 gated")
    _expect(decision.final_kind != "coding", f"AC-3 final={decision.final_kind}")


def test_ac4_high_conf_readonly_guard() -> None:
    decision = classify_with_decision(
        "只 review 这个 PR，不要修改代码",
        model_classify=lambda _p: _cls("coding", 0.99, "高置信误报"),
    )
    _expect(decision.source == "model", "AC-4 model candidate accepted then guarded")
    _expect(decision.gated is False, "AC-4 not gated by confidence")
    _expect(decision.guard_changed is True, "AC-4 guard should rewrite")
    _expect(decision.final_kind != "coding", f"AC-4 final={decision.final_kind}")
    _expect(decision.final_kind == "review", f"AC-4 expect review got {decision.final_kind}")


def test_ac5_model_error_fallback() -> None:
    def boom(_prompt: str) -> IntentClassification:
        raise RuntimeError("mock model down")

    decision = classify_with_decision("这个函数是做什么的？", model_classify=boom)
    _expect(decision.source == "fallback_error", f"AC-5 source={decision.source}")
    _expect(decision.gated is True, "AC-5 gated")
    _expect(decision.final_kind != "coding", f"AC-5 final={decision.final_kind}")


def test_ac6_confirm_implement() -> None:
    def boom(_prompt: str) -> IntentClassification:
        raise RuntimeError("unused")

    decision = classify_with_decision("确认实施", model_classify=boom)
    _expect(decision.final_kind == "coding", f"AC-6 final={decision.final_kind}")


def test_ac7_fast_paths() -> None:
    pull = classify_with_decision("请 git pull 一下同步远程")
    _expect(pull.final_kind == "sync", f"AC-7 sync={pull.final_kind}")
    _expect(pull.source == "fast_path", f"AC-7 sync source={pull.source}")

    listing = classify_with_decision("本地工作区有哪些项目")
    _expect(listing.final_kind == "inspect", f"AC-7 inspect={listing.final_kind}")
    _expect(listing.source == "fast_path", f"AC-7 inspect source={listing.source}")


def test_ac10_decision_fields() -> None:
    decision = classify_with_decision(
        "随便问一句",
        model_classify=lambda _p: _cls("qa", 0.2, "低"),
    )
    for field in ("final_kind", "model_kind", "confidence", "threshold", "gated", "guard_changed", "source"):
        _expect(hasattr(decision, field), f"AC-10 missing {field}")
    _expect(decision.threshold == 0.7 or abs(decision.threshold - 0.7) < 1e-9, f"threshold={decision.threshold}")


def test_equal_threshold_trusted() -> None:
    decision = classify_with_decision(
        "Python 和 Java 有什么区别？",
        model_classify=lambda _p: _cls("qa", 0.70, "边界"),
    )
    _expect(decision.source == "model", f"confidence==T should trust: {decision.source}")
    _expect(decision.gated is False, "confidence==T not gated")


def main() -> int:
    test_ac1_high_confidence_trusted()
    test_ac2_low_confidence_not_trusted()
    test_ac3_low_conf_coding_without_implement()
    test_ac4_high_conf_readonly_guard()
    test_ac5_model_error_fallback()
    test_ac6_confirm_implement()
    test_ac7_fast_paths()
    test_ac10_decision_fields()
    test_equal_threshold_trusted()
    print("verify_intent_gate: ok")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
