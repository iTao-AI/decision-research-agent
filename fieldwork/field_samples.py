"""Offline leads from one validated CSV snapshot. Positions refer to the input rows."""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, localcontext
import re

from fieldwork.diagnosis_evidence import _NUMBER


_PENDING = {"pending", "unchecked", "unverified", "待验", "待验收", "待检", "未检",
            "未验", "未验收", "待审核", "待复核", "待确认", "待处理", "未通过", "不合格", "fail"}
_PASS = {"pass", "passed", "approved", "通过", "已通过", "已检", "合格", "验收通过"}
_SIGNAL = {"green", "available", "ready", "complete", "绿", "绿灯", "亮灯", "可用", "完工"}
_FLAGS = {"yes": True, "是": True, "true": True, "1": True,
          "no": False, "否": False, "false": False, "0": False}
_VERBS = r"(划除|划掉|剔除|拦截|扣留|暂缓)"
_KEY = re.compile(r"row|id|.*[_ -]id|.*编号|.*单号|工单|序号")


def _action(name, cells):
    # Only an affirmative heading can give a bare yes/no meaning.
    name = re.sub(r"[_-]+", " ", name)
    if re.fullmatch(r"(?:removed|excluded)(?: in evening| at close)?", name):
        name = "划除"
    elif name in {"held", "blocked", "intercepted"}:
        name = "拦截"
    match = re.fullmatch(r"(?:是否|收班|班末|日终|晚间|人工|手工|当晚|当天|当日|被|已|由人|后来|事后)*" + _VERBS, name)
    verbs = {m[1] for v in cells if (m := re.fullmatch("[已未]" + _VERBS, v))}
    if match:
        verbs.add(match[1])
    for verb in verbs:
        marks = {"已" + verb: True, "未" + verb: False}
        yield verb, (_FLAGS | marks if match else marks)


def rank_samples(columns: list[str], rows: list[list[str]]) -> list[tuple[int, int | None, str]]:
    """Rank inspection leads, preserving input order on ties and never joining on IDs."""
    if not rows:
        return []
    names = [col.strip().casefold() for col in columns]
    data = [[cell.strip().casefold() for cell in row] for row in rows]
    context = [k for k, name in enumerate(names) if not _KEY.fullmatch(name)]
    fields = list(zip(*data))
    checks = [k for k in context if not _PENDING.isdisjoint(fields[k])]
    actions = [(k, verb, flags) for k in context for verb, flags in _action(names[k], fields[k])]
    if (len(checks) > 1 or len(actions) > 1 or not (checks or actions)
            or (actions and actions[0][0] in checks)):
        return [(i, None, "请核实字段含义和这笔原始记录。") for i in range(len(rows))]

    check = checks[0] if checks else None
    action, verb, flags = actions[0] if actions else (None, "", {})
    context = [k for k in context if k not in (check, action)]
    states = []
    for row in data:
        value = row[check] if check is not None else ""
        pending = True if value in _PENDING else False if value in _PASS else None
        flag = flags.get(row[action]) if action is not None else None
        signals = {k for k in context if row[k] in _SIGNAL}
        states.append((pending, flag, signals))

    def contrast(i):
        pending, flag, signal = states[i]
        choices = {}
        for j, (other, mark, lit) in enumerate(states):
            # Require an explicit difference on a common axis. Blanks are unknown.
            check_diff = pending is not None and other is not None and pending != other
            flag_diff = flag is not None and mark is not None and flag != mark
            if signal == lit and (check_diff or flag_diff):
                same = sum(data[i][k] == data[j][k] for k in context if data[i][k])
                choices[j] = (pending == other, same)
        return max(choices, key=choices.get, default=None)

    def priority(i):
        pending, flag, signal = states[i]
        if pending:
            return 2, bool(signal), flag is False
        return 1 if flag else 0, False, False

    result = []
    for i in sorted(range(len(data)), key=priority, reverse=True):
        pending, flag, _ = states[i]
        if pending:
            mark = "" if flag is None else f"同一行标为「{'已' if flag else '未'}{verb}」，"
            reason = f"有待核项，{mark}请核实当时能看到哪些记录。"
        elif flag:
            reason = f"表中标有{verb}，核实原始依据和时间。"
        else:
            reason = "核实这笔记录的字段含义和填写时间。"
        result.append((i, contrast(i), reason))
    return result


def row_label(columns, row, number):
    keys = [i for i, name in enumerate(columns) if _KEY.fullmatch(name.strip().casefold())]
    value = next((row[i] for i in keys if row[i].strip()), next((s for s in row if s.strip()), ""))
    return f"第 {number} 行" + (f" · {value.strip()[:32]}" if value else "")


def row_prompt(columns, row, label):
    """Use a conditional question even for an apparent exception."""
    statuses = [i for i, v in enumerate(row) if v.strip().casefold() in _PENDING]
    if len(statuses) == 1:
        i = statuses[0]
        if not any(value.strip().casefold() in _SIGNAL for value in row):
            return "记录经办人", f"「{label}」的「{columns[i]}」记为「{row[i].strip()}」。当时能看到这一栏吗？"
        role = "验收经办人" if re.search("验|检|inspection", columns[i], re.I) else "复核经办人"
        return role, f"能回放「{label}」吗？表上「{columns[i]}」记为「{row[i].strip()}」。做决定时，系统实际读到什么？"
    for name, value in zip(columns, row):
        cell = value.strip().casefold()
        for verb, flags in _action(name.strip().casefold(), [cell]):
            if flags.get(cell):
                return "原始记录保管人", f"能调出「{label}」的原始流水吗？当时依据什么{verb}，发生在决定之前还是之后？"
    return "记录经办人", f"能用「{label}」指一下，当时做决定用的是哪一栏吗？"


@dataclass
class ColumnPair:
    left: int
    right: int
    mode: str | None  # None preserves automatic and older, unmarked numeric selections.
    results: list[bool | Decimal | None]

    def scope(self, locators):
        pairs = list(zip(locators, self.results, strict=True))
        return {
            "comparable": [a for a, value in pairs if value is not None],
            "different": [a for a, value in pairs if value],
            "excluded": [a for a, value in pairs if value is None],
        }

    def order(self):
        counts = Counter(self.results)

        def priority(i):
            value = self.results[i]
            if self.mode in ("text", "identity"):
                return value is None, not value
            return value is None, counts[value], value == 0, value.copy_abs().copy_negate() if value is not None else 0

        return sorted(range(len(self.results)), key=priority)

    def contrast(self, rows, i):
        if self.results[i] is None:
            return None
        others = (j for j, value in enumerate(self.results) if value is not None and value != self.results[i])
        counts = Counter(self.results)
        context = [k for k in range(len(rows[i])) if k not in (self.left, self.right) and rows[i][k].strip()]

        def similarity(j):
            matches = sum(rows[i][k].strip() == rows[j][k].strip() for k in context)
            return matches, counts[self.results[j]]

        return max(others, key=similarity, default=None)


def _numbers(values):
    return [Decimal(x) if _NUMBER.fullmatch(x) else None for x in values]


def compare_pair(columns, rows, *, left=None, right=None, mode=None):
    if mode not in (None, "text", "identity", "quantity"):
        raise ValueError
    automatic = left is None and right is None and mode is None
    if automatic:
        eligible = []
        for k, name in enumerate(columns):
            if _KEY.fullmatch(name.casefold()):
                continue
            filled = [row[k].strip() for row in rows if row[k].strip()]
            if len(filled) >= 2 and all(_NUMBER.fullmatch(x) and not re.match(r"[+-]?0[0-9]", x) for x in filled):
                eligible.append(k)
        if len(eligible) != 2:
            return None
        a, b = eligible
    else:
        indexes = {str(i): i for i in range(len(columns))}
        if left not in indexes or right not in indexes or left == right:
            raise ValueError
        a, b = indexes[left], indexes[right]
    x = [r[a].strip() for r in rows]
    y = [r[b].strip() for r in rows]
    if mode in ("text", "identity"):
        return ColumnPair(a, b, mode, [u != v if u and v else None for u, v in zip(x, y, strict=True)])
    with localcontext() as context:
        context.prec = 50
        delta = [v - u if u is not None and v is not None else None
                 for u, v in zip(_numbers(x), _numbers(y), strict=True)]
    if automatic:
        # Never hide a spelling discrepancy by treating two representations as one number.
        if len(set(delta) - {None}) < 2 or any(d == 0 and x[i] != y[i] for i, d in enumerate(delta)):
            return None
    elif mode is None and all(d is None for d in delta):
        raise ValueError
    return ColumnPair(a, b, mode, delta)


def _excerpts(x, y):
    # Keep a first differing character visible within the editable 360 character limit.
    start = next((i for i, (a, b) in enumerate(zip(x, y)) if a != b), min(len(x), len(y)))

    def excerpt(value):
        if len(value) <= 42:
            return value
        offset = max(0, min(start - 20, len(value) - 42))
        return ("…" if offset else "") + value[offset:offset+42] + ("…" if len(value) > offset + 42 else "")

    return excerpt(x), excerpt(y)


def _text_words(label, fields, outcome, *, identity):
    words = dict(role="先确认谁能核对原件", keep="保留两栏原文、行号和原始凭据。")
    if outcome is None:
        return dict(words, opening=f"「{label}」{fields}。哪一栏有原始记录，空白表示未填还是不适用？",
                    alternative="可能尚未填写，也可能本来就不适用。", gap="空白不能说明是否一致。",
                    stop_condition="先核实空白的含义，补齐可比记录后再判断。")
    if not identity:
        finding = "写法不同" if outcome else "去掉首尾空白后写法相同"
        return dict(words, opening=f"「{label}」{fields}，{finding}。能指一下当时做决定用的是哪一处吗？",
                    alternative="两栏可能本来就记录不同的事情。", gap="两栏各记什么、当时用到哪一栏仍待核。",
                    stop_condition="若两栏用途不同，先按实际用到的那一栏核对原件。")
    if not outcome:
        return dict(words, opening=f"「{label}」{fields}，去掉首尾空白后写法相同。能用原件确认两栏指向同一对象吗？",
                    alternative="同一写法也可能指向不同对象，或两栏来自同一次抄录。",
                    gap="还需确认两栏的来源和对应关系。", stop_condition="若两栏来自同一次抄录，另找独立记录核对。")
    return dict(words, opening=f"「{label}」{fields}。能拿原件核一下，是别名、写法不同，还是实际对应了不同对象？",
                alternative="两个值可能指向同一对象，也可能在操作中拿错或记错。",
                gap="谁记录的、两种写法如何对应、当时实际用了哪一个都待核。",
                stop_condition="若原件证实是同一对象，先核对写法或别名规则。若对象不同，追查从哪一步开始不一致。")


def pair_question(columns, rows, pair, i, other, label):
    a, b = pair.left, pair.right
    x, y = _excerpts(rows[i][a].strip(), rows[i][b].strip())
    value = pair.results[i]
    valid = sum(v is not None for v in pair.results)
    different = sum(bool(v) for v in pair.results)
    who = "操作人选定两栏和比法" if pair.mode else "本机试算，未记录人工确认"
    why = f"{who}。{valid} / {len(rows)} 行可比。"
    if pair.mode in ("text", "identity"):
        fields = "，".join(f"「{columns[k]}」" + (f"为「{v}」" if v else "为空白") for k, v in ((a, x), (b, y)))
        words = _text_words(label, fields, value, identity=pair.mode == "identity")
        if pair.mode == "identity":
            why += "操作人要核对是否指向同一对象，关系待核。"
        if valid:
            why += f"其中 {different} 行写法不同。" if different else "写法都相同。"
        why += "只忽略首尾空白，空白格不比。"
        if other is not None:
            context = ""
            for k, name in enumerate(columns):
                shared = rows[i][k].strip()
                if k not in (a, b) and 0 < len(shared) <= 32 and shared == rows[other][k].strip():
                    context = f"「{name}」同为「{shared}」，"
                    break
            why += f"第 {other+2} 行{context}两栏{'不同' if pair.results[other] else '相同'}，可作对照。"
        return words, why

    if value is None:
        opening = f"「{label}」缺少可比数值，能核实「{columns[a]}」与「{columns[b]}」的原始记录吗？"
        why += "跳过空白和非数值。"
    else:
        if value:
            diff = ("多 " if value > 0 else "少 ") + format(value.copy_abs(), "f")
            fields = f"「{columns[b]}」比「{columns[a]}」{diff}"
        else:
            fields = f"「{columns[b]}」与「{columns[a]}」两数相同"
        opening = f"「{label}」{fields}（{y} 对 {x}）。谁能用原件核对单位和时点？"
        why += f"按同一行的对比列减基准列，{pair.results.count(value)} 行与样本差值相同。"
    if other is not None:
        why += f"第 {other+2} 行差值不同，可对照填写口径。"
    return {
        "role": "先确认谁记录这两栏", "opening": opening,
        "alternative": "可能存在数量差异，也可能是填写时点或单位不同。",
        "stop_condition": "若口径不同，先统一再比较。若相同，按原始记录核对数量。",
        "keep": "保留原表和行号，方便回查。",
        "gap": "计量单位、记录人和时点待核。数值之差不能说明原因。",
    }, why
