"""知识库加载：把 docs/manuals/ 下的巡检手册切成适合检索的小块。"""

from __future__ import annotations

from pathlib import Path


def load_chunks(manuals_dir: str | Path) -> list[str]:
    chunks: list[str] = []

    for md_path in sorted(Path(manuals_dir).glob("*.md")):
        lines= md_path.read_text(encoding="utf-8").split("\n")
        title = lines[0].removeprefix("#").strip()

        section_name=''
        section_lines:list[str]=[]

        def flush() -> None:
            body = "\n".join(section_lines).strip()
            if section_name and body:
                chunks.append(f"{title}`·`{section_name}\n{body}")

        for line in lines[1:]:
            if line.startswith("##"):
                flush()
                section_name = line.removeprefix("##").strip()
                section_lines = []
            else:
                section_lines.append(line)

        flush()

        if not section_name and section_lines:
            body = "\n".join(section_lines).strip()
            if body:
                chunks.append(f"{title}\n{body}")
    return chunks
