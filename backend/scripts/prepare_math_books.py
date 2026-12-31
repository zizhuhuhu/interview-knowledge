"""Merge advanced-math-note into Upper/Lower volumes and upload figures to MinIO.

Produces:
  - documents/高等数学（上册）.md  (Chapters 1–6, 6 H2 chapter topics)
  - documents/高等数学（下册）.md  (Chapters 7–10, 4 H2 chapter topics)

All relative ``../assets/...`` image links are rewritten to
``/api/v1/document-assets/advanced-math/...`` and uploaded to MinIO bucket
``zhixu-knowledge`` under ``assets/advanced-math/...``.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent
sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings
from app.document_assets import put_asset, sanitize_asset_segment
from app.extractors import extract_text
from app.outline import chapter_contexts

VOLUMES: list[tuple[str, str, list[tuple[int, str]]]] = [
    (
        "高等数学（上册）.md",
        "高等数学（上册）",
        [
            (1, "第一章 函数与极限"),
            (2, "第二章 导数与微分"),
            (3, "第三章 微分中值定理及其应用"),
            (4, "第四章 不定积分"),
            (5, "第五章 定积分及其应用"),
            (6, "第六章 微分方程"),
        ],
    ),
    (
        "高等数学（下册）.md",
        "高等数学（下册）",
        [
            (7, "第七章 无穷级数"),
            (8, "第八章 多元函数微分法及其应用"),
            (9, "第九章 重积分"),
            (10, "第十章 曲线积分与曲面积分"),
        ],
    ),
]

_IMG_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_SECTION_PREFIX_RE = re.compile(
    r"^(?:\$\\S(?:\s*[0-9.]+)?\$|\$\\S\$\s*[0-9.]+|§\s*[0-9.]+)\s*"
)


def _natural_key(path: Path) -> list[int | str]:
    return [int(part) if part.isdigit() else part for part in re.split(r"(\d+)", path.name)]


def _normalize_section_markdown(
    raw: str,
    note_path: Path,
    assets_map: dict[str, Path],
) -> str:
    raw = re.sub(
        r"(\$f\(4e\)=\\dfrac\{\\ln\(4e\)\}\{2\\sqrt\{e\}\}\\gt \\dfrac\{1\}\{\\sqrt\{e\}\}=f)\r?\n\s*(\(e\)\$)",
        r"\1\2",
        raw,
    )
    section_stem = note_path.stem.strip()
    lines = raw.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    out: list[str] = []
    fence = ""
    replaced_first_h1 = False

    for line in lines:
        stripped = line.strip()
        marker = re.match(r"^(`{3,}|~{3,})", stripped)
        if marker:
            token = marker.group(1)
            if not fence:
                fence = token
            elif token[0] == fence[0] and len(token) >= len(fence):
                fence = ""
            out.append(line)
            continue

        if not fence:
            heading = re.match(r"^( {0,3})(#{1,6})\s+(.+?)\s*#*\s*$", line)
            if heading:
                indent, hashes, title = heading.group(1), heading.group(2), heading.group(3)
                depth = len(hashes)
                if depth == 1 and not replaced_first_h1:
                    replaced_first_h1 = True
                    clean_title = _SECTION_PREFIX_RE.sub("", title).strip()
                    # Keep standard section numbering (e.g. "2.1 导数的概念")
                    if not re.match(r"^\d+\.\d+\b", clean_title):
                        num_match = re.match(r"^(\d+\.\d+)\s+", section_stem)
                        if num_match:
                            clean_title = f"{num_match.group(1)} {clean_title}"
                    out.append(f"### {clean_title}")
                    continue
                new_depth = min(depth + 2, 6)
                out.append(f"{indent}{'#' * new_depth} {title}")
                continue

        def _rewrite_img(match: re.Match[str]) -> str:
            alt, target = match.group(1), match.group(2).strip()
            if target.startswith(("http://", "https://", "/api/v1/document-assets/")):
                return match.group(0)
            resolved = (note_path.parent / target).resolve()
            if not resolved.is_file():
                raise FileNotFoundError(f"Missing image {target} referenced in {note_path.name}")
            chapter_dir = resolved.parent.name
            safe_name = sanitize_asset_segment(resolved.name)
            asset_path = f"advanced-math/{chapter_dir}/{safe_name}"
            assets_map[asset_path] = resolved
            return f"![{alt}](/api/v1/document-assets/{asset_path})"

        out.append(_IMG_RE.sub(_rewrite_img, line))

    if not replaced_first_h1:
        out.insert(0, f"### {section_stem}")
    return "\n".join(out).strip()


def merge_volumes(source_repo: Path, output_dir: Path) -> tuple[list[Path], dict[str, Path]]:
    notes_dir = source_repo / "notes"
    if not notes_dir.is_dir():
        raise FileNotFoundError(f"Notes directory not found: {notes_dir}")

    by_chapter: dict[int, list[Path]] = {}
    for note in sorted(notes_dir.glob("*.md"), key=_natural_key):
        match = re.match(r"^(\d+)\.", note.name)
        if not match:
            continue
        by_chapter.setdefault(int(match.group(1)), []).append(note)

    assets_map: dict[str, Path] = {}
    outputs: list[Path] = []

    for filename, book_title, chapter_specs in VOLUMES:
        parts: list[str] = [
            f"# {book_title}",
            "",
            "> 整理自开源高等数学笔记（北京邮电大学《高等数学》第2版体系），包含标准 LaTeX 公式与 GeoGebra 几何插图。",
            "",
        ]
        for chap_no, chap_title in chapter_specs:
            parts.append(f"## {chap_title}")
            parts.append("")
            for note in by_chapter.get(chap_no, []):
                raw = note.read_text(encoding="utf-8")
                parts.append(_normalize_section_markdown(raw, note, assets_map))
                parts.append("")
        dest = output_dir / filename
        dest.write_text("\n".join(parts).strip() + "\n", encoding="utf-8")
        outputs.append(dest)

    # Also include any additional assets inside assets/1..10 so the bucket is complete.
    assets_root = source_repo / "assets"
    if assets_root.is_dir():
        for chap_dir in sorted(assets_root.iterdir()):
            if not chap_dir.is_dir() or not chap_dir.name.isdigit():
                continue
            for img in sorted(chap_dir.iterdir()):
                if img.is_file() and img.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp", ".gif"}:
                    asset_path = f"advanced-math/{chap_dir.name}/{sanitize_asset_segment(img.name)}"
                    assets_map.setdefault(asset_path, img.resolve())

    return outputs, assets_map


def main() -> None:
    parser = argparse.ArgumentParser(description="Merge math notes and upload figures to MinIO.")
    parser.add_argument(
        "--source",
        type=Path,
        default=PROJECT_DIR / "documents" / "advanced-math-note",
        help="Path to cloned advanced-math-note repository.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_DIR / "documents",
        help="Directory to write merged Upper/Lower volume Markdown files.",
    )
    parser.add_argument(
        "--merge-only",
        action="store_true",
        help="Only generate merged Markdown files without uploading assets to MinIO.",
    )
    args = parser.parse_args()

    outputs, assets_map = merge_volumes(args.source, args.output_dir)
    for path in outputs:
        segments = extract_text(path)
        chapters, _ = chapter_contexts(segments, path.name)
        chars = sum(len(s["text"]) for s in segments)
        print(
            f"[MERGED] {path.name}: {path.stat().st_size/1024:.1f} KB, "
            f"{chars} chars, {len(segments)} segments, {len(chapters)} chapters -> {chapters}"
        )

    print(f"[ASSETS] {len(assets_map)} images collected.")
    if args.merge_only:
        return

    settings = get_settings()
    uploaded = 0
    for asset_path, file_path in sorted(assets_map.items()):
        put_asset(settings, asset_path, file_path)
        uploaded += 1
    backend = "MinIO" if settings.minio_endpoint else "local"
    print(f"[UPLOADED] {uploaded} images stored in {backend} (bucket={settings.minio_knowledge_bucket}).")


if __name__ == "__main__":
    main()
