"""Build selectable-text PDFs from the fictional after-sales business records."""

import argparse
import json
from pathlib import Path
import re

import pymupdf


ROOT = Path(__file__).resolve().parent
TITLES = {"work-order": "设备售后工单", "correspondence": "售后试点业务回函"}
FONT = "china-s"


def make_pdf(path: Path, title: str, record: dict) -> None:
    pine = (0.10, 0.29, 0.21)
    ink = (0.14, 0.17, 0.15)
    muted = (0.32, 0.36, 0.33)
    body = record["body"]
    facts = []
    for key, value in record["fields"].items():
        if not re.fullmatch("[a-z][a-z0-9_]*", key) or any(char in value for char in "\r\n[]"):
            raise ValueError(f"invalid record field: {key}")
        facts.append(f"[FW:{key}={value}]")

    with pymupdf.open() as pdf:
        page = pdf.new_page(width=595, height=842)

        def put(line: str, y: int, size: int, color: tuple[float, float, float]) -> None:
            if pymupdf.get_text_length(line, fontname=FONT, fontsize=size) > 491 or y >= 770:
                raise ValueError(f"text exceeds available space: {line}")
            page.insert_text((52, y), line, fontsize=size, fontname=FONT, color=color)

        put("北辰装备 · 现场服务助手", 52, 12, muted)
        put(title, 94, 27, pine)
        page.draw_line((52, 112), (543, 112), color=pine)
        y = 147
        for line in body:
            put(line, y, 12, ink)
            y += 23
        y += 16
        put("台账字段", y, 11, pine)
        for line in facts:
            y += 15
            put(line, y, 10, muted)
        page.draw_line((52, 784), (543, 784), color=(0.81, 0.83, 0.78))
        page.insert_text((52, 807), "合成业务材料 · 用于本机联调", fontsize=10, fontname=FONT, color=muted)
        pdf.set_metadata({"title": title, "author": "Fieldwork examples"})
        pdf.save(path, deflate=True, no_new_id=True)

    with pymupdf.open(path) as pdf:
        text = pdf[0].get_text().splitlines()
        if len(pdf) != 1 or any(line not in text for line in [*body, *facts]):
            raise ValueError(f"selectable text does not match source rows: {path}")


def build(source: Path, output: Path) -> None:
    cases = json.loads(source.read_text(encoding="utf-8"))
    for case_id, documents in cases.items():
        if not re.fullmatch("[a-z0-9-]+", case_id) or not documents.keys() <= TITLES.keys():
            raise ValueError(f"invalid fixture identifier: {case_id}")
        case_dir = output / case_id
        case_dir.mkdir(parents=True, exist_ok=True)
        for document, record in documents.items():
            make_pdf(case_dir / f"{document}.pdf", TITLES[document], record)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=ROOT / "development.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "development")
    args = parser.parse_args()
    build(args.source, args.output_dir)


if __name__ == "__main__":
    main()
