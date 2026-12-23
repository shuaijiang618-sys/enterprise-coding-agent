#!/usr/bin/env python3
"""意图分类评测集：准确率 + 误入 coding 率门禁。

默认只跑 subset=stable（注入失败模型 → 快速路径/规则兜底+安全修正），不依赖 API key。
可选 --with-model 跑全量（含 model 子集），并尽量记录意图模型标识。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.core.task_intent import classify_with_decision

EVAL_PATH = ROOT / "tests" / "fixtures" / "intent_eval_set.json"
MIN_ACCURACY = 0.85
MAX_FALSE_CODING_RATE = 0.05


def _fail_model(_prompt: str):
    raise RuntimeError("stable_subset_no_model")


def _predict(prompt: str, *, with_model: bool):
    if with_model:
        return classify_with_decision(prompt)
    return classify_with_decision(prompt, model_classify=_fail_model)


def _intent_model_label() -> str:
    try:
        from agent.core.model import make_intent_model

        model = make_intent_model()
        return str(getattr(model, "model_name", None) or getattr(model, "model", None) or type(model).__name__)
    except Exception as exc:  # noqa: BLE001
        return f"unavailable:{exc}"


def evaluate(*, with_model: bool) -> int:
    payload = json.loads(EVAL_PATH.read_text(encoding="utf-8"))
    cases = payload.get("cases") or []
    if with_model:
        selected = cases
        mode = "full"
        model_label = _intent_model_label()
        if model_label.startswith("unavailable:"):
            print(
                f"intent_model={model_label}\n"
                "verify_intent_eval: FAIL --with-model requires a usable intent model "
                "(missing env/key); refusing to treat fallback-only run as model eval",
                file=sys.stderr,
            )
            return 2
    else:
        selected = [c for c in cases if c.get("subset") == "stable"]
        mode = "stable"
        model_label = None

    if len(selected) < 1:
        print("no cases selected", file=sys.stderr)
        return 2

    correct = 0
    failures: list[str] = []
    non_coding_gold = 0
    false_coding = 0
    model_sources = 0

    for case in selected:
        cid = case["id"]
        prompt = case["prompt"]
        gold = case["gold"]
        decision = _predict(prompt, with_model=with_model)
        pred = decision.final_kind
        if decision.source == "model":
            model_sources += 1
        if pred == gold:
            correct += 1
        else:
            failures.append(f"{cid}: gold={gold} pred={pred} source={decision.source}")
        if gold != "coding":
            non_coding_gold += 1
            if pred == "coding":
                false_coding += 1

    n = len(selected)
    accuracy = correct / n
    if non_coding_gold == 0:
        false_coding_rate = 0.0
        print("warning: no non-coding gold cases; false_coding_rate treated as 0")
    else:
        false_coding_rate = false_coding / non_coding_gold

    print(f"mode={mode} n={n} accuracy={accuracy:.4f} false_coding_rate={false_coding_rate:.4f}")
    print(f"gates: accuracy>={MIN_ACCURACY} false_coding_rate<={MAX_FALSE_CODING_RATE}")
    if with_model:
        print(f"intent_model={model_label}")
        print(f"model_source_hits={model_sources}/{n}")
        # 全量评测中，非 fast_path 样本应至少有一部分真正采信模型；否则说明模型链路异常。
        non_fast = [
            c
            for c in selected
            if not any(t in (c.get("tags") or []) for t in ("fast",))
        ]
        if non_fast and model_sources == 0:
            print(
                "verify_intent_eval: FAIL --with-model produced zero source=model decisions",
                file=sys.stderr,
            )
            return 2
    if failures:
        print("mismatches:")
        for line in failures[:30]:
            print(" ", line)
        if len(failures) > 30:
            print(f"  ... and {len(failures) - 30} more")

    ok = accuracy >= MIN_ACCURACY and false_coding_rate <= MAX_FALSE_CODING_RATE
    if not ok:
        print("verify_intent_eval: FAIL gates")
        return 1
    print("verify_intent_eval: ok")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Intent classification eval gates")
    parser.add_argument(
        "--with-model",
        action="store_true",
        help="Run all cases with the real intent model (records model id)",
    )
    args = parser.parse_args()
    return evaluate(with_model=args.with_model)


if __name__ == "__main__":
    raise SystemExit(main())
