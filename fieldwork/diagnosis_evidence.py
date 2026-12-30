"""Local versioned source views and deterministic calculations for Fieldwork."""

import csv
import json
from decimal import Decimal, Inexact, localcontext
from hashlib import sha256
from io import StringIO
from pathlib import Path
import re
from tempfile import NamedTemporaryFile

from fieldwork.mke import MAX_PDF_BYTES, SHORT_PDF_PAGES, MkeError, MkeEvidence
from fieldwork.service import FieldworkError

MAX_TEXT_BYTES = 96 * 1024
MAX_ROWS = 200
MAX_COLUMNS = 32
OPS = ("count", "sum", "mean", "min", "max")
_CALCULATION = re.compile(r"calc-(count|sum|mean|min|max)-([0-9]{1,2})")
_NUMBER = re.compile(r"[+-]?(?:[0-9]{1,24}(?:\.[0-9]{0,12})?|\.[0-9]{1,12})")


def validated_text(value, name, maximum, *, empty=False):
    if not isinstance(value, str) or len(value) > maximum or (not empty and not value.strip()):
        raise FieldworkError("invalid_input", f"请核对{name}及其长度。", 422)
    try:
        value.encode("utf-8")
    except UnicodeError:
        raise FieldworkError("invalid_input", f"请使用有效的 Unicode {name}。", 422) from None
    if any(ord(char) < 32 and char not in "\t\r\n" for char in value):
        raise FieldworkError("invalid_input", f"{name}含有不支持的控制字符。", 422)
    return value


def parse_material(kind, content):
    text = validated_text(content, "资料正文", MAX_TEXT_BYTES)
    if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
        raise FieldworkError("material_too_large", "文本资料超过 96 KiB。", 413)
    if kind == "text":
        groups = []
        # Split long paragraphs at a bounded character range while retaining their line locators.
        lines = text.splitlines()
        start = 0
        chunks = []
        for number, line in enumerate([*lines, ""], 1):
            if not line.strip():
                if chunks:
                    groups.append((start, number - 1, "\n".join(chunks)))
                    chunks = []
                continue
            if not chunks:
                start = number
            chunks.append(line)
        passages = {}
        for start, end, paragraph in groups:
            for offset in range(0, len(paragraph), 3000):
                anchor = f"p-{len(passages) + 1}"
                first_line = start + paragraph.count("\n", 0, offset)
                last_line = min(end, start + paragraph.count("\n", 0, offset + min(3000, len(paragraph) - offset) - 1))
                passages[anchor] = {"text": paragraph[offset:offset + 3000], "line_start": first_line,
                                     "line_end": last_line}
        if len(passages) > MAX_ROWS:
            raise FieldworkError("material_too_large", "请将超过 200 个段落的文本拆成多份资料。", 413)
        return {"passages": passages, "columns": []}
    if kind != "csv":
        raise FieldworkError("invalid_kind", "请选择文本、Markdown 或 CSV。", 422)
    try:
        reader = csv.reader(StringIO(text.removeprefix("\ufeff"), newline=""), strict=True)
        columns = [cell.strip() for cell in next(reader)]
        if (not 1 <= len(columns) <= MAX_COLUMNS or len(set(columns)) != len(columns)
                or any(not cell or len(cell) > 80 or "\n" in cell or "\r" in cell for cell in columns)):
            raise ValueError
        rows = []
        for row in reader:
            if len(row) != len(columns) or len(rows) >= MAX_ROWS or any(len(cell) > 1000 for cell in row):
                raise ValueError
            rows.append(row)
        if not rows:
            raise ValueError
    except (csv.Error, StopIteration, ValueError):
        raise FieldworkError(
            "invalid_csv", "CSV 需要唯一列名、1 至 200 条等宽数据记录、最多 32 列，每格最多 1000 个字符。", 422,
        ) from None
    return {"columns": columns, "rows": rows}


def pdf_material(directory, executable, content):
    if executable is None:
        raise FieldworkError("mke_unavailable", "当前未配置本地 MKE，仍可导入文本或 CSV。", 503)
    if not content.startswith(b"%PDF-"):
        raise FieldworkError("invalid_pdf", "请选择文本层 PDF。", 422)
    if len(content) > MAX_PDF_BYTES:
        raise FieldworkError("pdf_too_large", "PDF 文件超过 8 MiB。", 413)

    directory = Path(directory)
    originals = directory / "originals"
    originals.mkdir(parents=True, exist_ok=True, mode=0o700)
    digest = sha256(content).hexdigest()
    target = originals / f"{digest}.pdf"
    if not target.exists():
        with NamedTemporaryFile(dir=originals, delete=False) as handle:
            temporary = Path(handle.name)
            try:
                handle.write(content)
                handle.close()
                temporary.replace(target)
            finally:
                temporary.unlink(missing_ok=True)
    try:
        backend = MkeEvidence(executable, directory)
        published = backend.ingest(target, digest)
        if published["total_pages"] > SHORT_PDF_PAGES:
            raise FieldworkError("pdf_page_limit", "请将 PDF 拆成每份最多 8 页，以便核对完整文本层。", 422)
        items = backend.select({**published, "id": "intake", "title": "PDF"}, "fieldwork", "intake")
    except MkeError as error:
        raise FieldworkError(error.code, str(error), 422) from None
    pages = {f"page-{item['page_start']}": {"id": item["id"], "sha256": item["sha256"]} for item in items}
    return {"columns": [], "pages": pages, "publication": published,
            "local_text": [item["text"] for item in items]}


def anchors(kind, data):
    if kind == "text":
        return list(data["passages"])
    if kind == "pdf":
        return list(data["pages"])
    return [f"row-{row}" for row in range(2, len(data["rows"]) + 2)]


def calculation_anchor(data, column, operation):
    if operation not in OPS or column not in data["columns"]:
        raise FieldworkError("invalid_calculation", "请选择 CSV 中的确切列名和受支持的计算。", 422)
    return f"calc-{operation}-{data['columns'].index(column)}"


def _calculation(data, operation, index):
    if index >= len(data["columns"]):
        raise FieldworkError("source_not_found", "找不到该计算引用。", 404)
    rows, empty_rows, numbers = [], [], []
    for number, row in enumerate(data["rows"], 2):
        cell = row[index].strip()
        if not cell:
            empty_rows.append(number)
            continue
        if operation != "count":
            if not _NUMBER.fullmatch(cell):
                raise FieldworkError("invalid_numeric_column", "这一列含有非数值单元格，无法进行数值汇总。", 422)
            numbers.append(Decimal(cell))
        rows.append({"anchor": f"row-{number}", "row": number, "value": row[index]})
    rounded = False
    if operation == "count":
        value = len(rows)
    elif not numbers:
        raise FieldworkError("empty_numeric_column", "该列没有数值。", 422)
    else:
        with localcontext() as context:
            context.prec = 50
            if operation == "sum":
                value = sum(numbers)
            elif operation == "mean":
                value = sum(numbers) / len(numbers)
                rounded = context.flags[Inexact]
            elif operation == "min":
                value = min(numbers)
            else:
                value = max(numbers)
    return {"operation": operation, "column": data["columns"][index], "value": format(value, "f"),
            "sample_size": len(rows), "total_rows": len(data["rows"]), "rounded": rounded, "rows": rows,
            "empty_rows": empty_rows}


def source_detail(directory, executable, material, data, anchor, consumer_run_id):
    kind = material["kind"]
    result = {"material_id": material["id"], "anchor": anchor,
              "title": material["title"], "kind": kind, "version": material["version"]}
    if kind == "text" and anchor in data["passages"]:
        return {**result, **data["passages"][anchor]}
    if kind == "pdf" and anchor in data["pages"]:
        if executable is None:
            raise FieldworkError("mke_unavailable", "原文暂不可重读，当前未配置 MKE。", 503)
        expected = data["pages"][anchor]
        try:
            actual = MkeEvidence(executable, directory).reread(
                {**data["publication"], "id": material["id"], "title": material["title"]},
                expected["id"], consumer_run_id,
            )
        except MkeError as error:
            raise FieldworkError(error.code, str(error), 409) from None
        if (actual["sha256"] != expected["sha256"] or f"page-{actual['page_start']}" != anchor
                or actual["page_end"] != actual["page_start"]):
            raise FieldworkError("mke_changed_evidence", "MKE 返回的内容与该版本的页引用不一致。", 409)
        return {**result, **{key: actual[key] for key in ("text", "page_start", "page_end", "sha256",
                                                         "source_id", "publication_id", "id")}}
    if kind == "csv":
        if match := _CALCULATION.fullmatch(anchor):
            return {**result, **_calculation(data, match[1], int(match[2]))}
        if re.fullmatch(r"row-[0-9]{1,3}", anchor):
            number = int(anchor[4:])
            if 2 <= number <= len(data["rows"]) + 1 and f"row-{number}" == anchor:
                cells = [{"column": column, "value": value}
                         for column, value in zip(data["columns"], data["rows"][number - 2], strict=True)]
                return {**result, "row": number, "cells": cells}
    raise FieldworkError("source_not_found", "找不到该版本对应的引用。", 404)


class RunReader:
    """Share read and byte limits. Incidental peers have a smaller, separate allowance."""

    def __init__(self, sources, fetch, authorize, max_reads, max_bytes):
        self.sources, self.fetch, self.authorize = sources, fetch, authorize
        self.remaining, self.bytes_left = max_reads, max_bytes
        self.peers_left, self.peer_bytes = max_reads // 2, max_bytes // 4
        self.log = []
        self.details = {}

    def __call__(self, material_id, anchor, *, peer_limit=None):
        self.authorize()
        if material_id not in self.sources or not self.remaining:
            return {"error": "source_denied"}
        if peer_limit is not None and (not self.peers_left or self.peer_bytes <= 0):
            return {"error": "source_budget"}
        try:
            detail = self.fetch(material_id, anchor)
        except FieldworkError as error:
            return {"error": error.code}
        size = len(json.dumps(detail, ensure_ascii=False, allow_nan=False).encode())
        if size > self.bytes_left or (peer_limit is not None and size > min(peer_limit, self.peer_bytes)):
            return {"error": "source_budget"}
        self.authorize()
        self.remaining -= 1
        self.bytes_left -= size
        if peer_limit is not None:
            self.peers_left -= 1
            self.peer_bytes -= size
        self.log.append({"material_id": material_id, "anchor": anchor})
        self.details[material_id, anchor] = detail
        return detail
