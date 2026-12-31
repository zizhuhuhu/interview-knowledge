from pathlib import Path
from types import SimpleNamespace

import pytest

from app.document_assets import (
    put_asset,
    read_asset_bytes,
    sanitize_asset_segment,
    validate_asset_path,
)
from app.domain_mode import is_math_domain, repair_latex_control_chars
from app.errors import AppError
from app.expansion import MATH_SYSTEM_PROMPT as EXPAND_MATH_PROMPT, SYSTEM_PROMPT as EXPAND_CS_PROMPT, expand
from app.extraction import (
    MATH_SYSTEM_PROMPT as EXTRACT_MATH_PROMPT,
    SYSTEM_PROMPT as EXTRACT_CS_PROMPT,
    _locate,
    extract_all,
)
from app.llm import parse_json_object


def test_is_math_domain_distinguishes_math_from_cs():
    assert is_math_domain(name="高等数学（上册）.md", scope="高等数学")
    assert is_math_domain(name="2.1 导数的概念.md", scope="数学")
    assert is_math_domain(semantic_key="math:lagrange-mean-value-theorem")
    assert is_math_domain(
        name="notes.md",
        text=r"函数在 $x_0$ 处可导，满足 $\lim_{\Delta x\to 0}\dfrac{\Delta y}{\Delta x}$，则连续；积分与级数收敛。",
    )
    assert not is_math_domain(name="mysql.md", scope="数据库", text="InnoDB 使用 B+ 树索引与 MVCC 事务隔离。")
    assert not is_math_domain(name="javase.md", scope="Java基础", semantic_key="java:java.lang.math")
    assert not is_math_domain(name="docker.pdf", scope="容器", text="Docker 容器通过 Namespace 和 Cgroups 实现隔离。")


def test_parse_json_object_repairs_unescaped_latex_without_breaking_valid_escapes():
    raw = (
        '{"concepts":[{"name":"导数","quote":"满足 $\\lim_{x\\to 0}\\dfrac{\\sin x}{x}=1$",'
        '"extra":"\\alpha + \\underline{x} + \\\\beta"}]}'
    )
    # Also test single-backslash unescaped \lim, \dfrac, \sin, \alpha, \underline
    single_escaped = (
        '{"concepts":[{"name":"导数","quote":"满足 $\\lim_{x\\to 0}\\dfrac{\\sin x}{x}=1$",'
        '"bad":"\\lim \\dfrac \\sin \\alpha \\underline{x}"}]}'
    ).replace("\\\\", "\\")
    parsed = parse_json_object(single_escaped)
    assert parsed["concepts"][0]["name"] == "导数"
    assert "\\lim" in parsed["concepts"][0]["bad"]
    assert "\\dfrac" in parsed["concepts"][0]["bad"]
    assert "\\underline" in parsed["concepts"][0]["bad"]

    parsed_valid = parse_json_object(raw)
    assert parsed_valid["concepts"][0]["name"] == "导数"
    assert "\\beta" in parsed_valid["concepts"][0]["extra"]


def test_repair_latex_control_chars_and_locate_math_quote():
    mangled = "若满足 $\\lim_{\\Delta x\to 0}\x0crac{\\Delta y}{\\Delta x}$ 且 \x08egin{align*}x\x0dight)"
    fixed = repair_latex_control_chars(mangled)
    assert r"\to" in fixed
    assert r"\frac" in fixed
    assert r"\begin{align*}" in fixed
    assert r"\right)" in fixed

    segments = [
        {
            "index": 1,
            "locator": "第 10 行",
            "text": r"若满足 $\displaystyle \lim_{\Delta x\to 0}\dfrac{\Delta y}{\Delta x}$ 存在，则称函数在该点可导。",
        }
    ]
    # Model omits \displaystyle and forgets double-escaping \to and \frac
    located = _locate(
        segments,
        1,
        "若满足 $\\lim_{\\Delta x\to 0}\\dfrac{\\Delta y}{\\Delta x}$ 存在，则称函数在该点可导。",
    )
    assert located is not None
    assert located["segmentIndex"] == 1
    assert "可导" in located["quote"]


class _RecordingClient:
    def __init__(self, response: dict):
        self.response = response
        self.systems: list[str] = []

    def complete_json(self, system: str, user: str) -> dict:
        self.systems.append(system)
        return self.response


def test_extract_all_and_expand_switch_prompts_by_domain():
    math_segments = [
        {
            "index": 1,
            "locator": "第 1 行",
            "text": "# 高等数学（上册）\n## 第一章 函数与极限\n## 第二章 导数与微分\n导数是函数变化率的极限，可导必连续。",
        }
    ]
    math_client = _RecordingClient(
        {
            "concepts": [
                {
                    "name": "导数",
                    "aliases": "",
                    "semanticKey": "math:derivative",
                    "summary": "函数变化率的极限",
                    "topic": "第二章 导数与微分",
                    "importance": 0.9,
                    "quote": "导数是函数变化率的极限，可导必连续。",
                    "segment": 1,
                }
            ],
            "relations": [],
        }
    )
    result = extract_all(
        math_client,
        "高等数学（上册）.md",
        "高等数学",
        math_segments,
        max_segments=50,
        max_concepts=20,
        max_prompt_chars=10_000,
        max_chunks=5,
    )
    assert len(result.concepts) == 1
    assert math_client.systems[0] == EXTRACT_MATH_PROMPT.replace("{limit}", "20")

    expand_client = _RecordingClient({"relations": []})
    expand(
        expand_client,
        result.concepts,
        depth=1,
        seed_count=5,
        seed_importance=0.5,
        max_relations=10,
        existing=[],
        bridge=False,
        name="高等数学（上册）.md",
        scope="高等数学",
    )
    assert expand_client.systems[0] == EXPAND_MATH_PROMPT.replace("{limit}", "10")

    cs_segments = [
        {
            "index": 1,
            "locator": "第 1 行",
            "text": "# Redis\n## 持久化\n## 缓存\nRDB 是 Redis 的内存快照持久化方式。",
        }
    ]
    cs_client = _RecordingClient({"concepts": [], "relations": []})
    extract_all(
        cs_client,
        "redis.md",
        "Redis",
        cs_segments,
        max_segments=50,
        max_concepts=20,
        max_prompt_chars=10_000,
        max_chunks=5,
    )
    assert cs_client.systems[0] == EXTRACT_CS_PROMPT.replace("{limit}", "20")

    cs_expand_client = _RecordingClient({"relations": []})
    expand(
        cs_expand_client,
        [{"name": "RDB", "semanticKey": "redis:rdb", "summary": "快照", "importance": 0.9, "evidence": []}],
        depth=1,
        seed_count=5,
        seed_importance=0.5,
        max_relations=10,
        existing=[],
        bridge=False,
        name="redis.md",
        scope="Redis",
    )
    assert cs_expand_client.systems[0] == EXPAND_CS_PROMPT.replace("{limit}", "10")


def test_document_assets_validation_and_local_roundtrip(tmp_path: Path):
    assert sanitize_asset_segment("y=sgnx.png") == "y_eq_sgnx.png"
    assert sanitize_asset_segment("sqrt1-x^2_0_1.png") == "sqrt1-x_pow_2_0_1.png"
    assert validate_asset_path("advanced-math/1/y_eq_sgnx.png") == "advanced-math/1/y_eq_sgnx.png"

    for bad in ("../secret.png", "a/b.svg", "/abs/a.png", "a/b c.png", ""):
        with pytest.raises(AppError):
            validate_asset_path(bad)

    sample = tmp_path / "fig.png"
    sample.write_bytes(b"\x89PNG\r\n\x1a\nfake")
    settings = SimpleNamespace(minio_endpoint="", upload_dir=tmp_path / "uploads")
    put_asset(settings, "advanced-math/2/yinli21.png", sample, storage="local")
    data, media = read_asset_bytes(settings, "advanced-math/2/yinli21.png")
    assert data == b"\x89PNG\r\n\x1a\nfake"
    assert media == "image/png"
