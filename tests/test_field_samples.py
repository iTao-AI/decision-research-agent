"""Synthetic single-table checks for the offline sample picker."""

from itertools import permutations

from fieldwork.field_samples import rank_samples


COLUMNS = ["Row", "Return", "Status", "Inspection", "Removed in evening"]


def returns(*checks):
    return [[f"W{i}", "outdoor", "green", check, "no" if i == 1 else "yes"]
            for i, check in enumerate(checks, 1)]


def test_pending_and_alternates_move_after_one_edit():
    rows = returns("pass", "pending", "pending", "pending")
    ranked = rank_samples(COLUMNS, rows)
    assert [i for i, _, _ in ranked] == [1, 2, 3, 0]
    assert ranked[0][1] == 0
    assert "待" in ranked[0][2]
    rows[1][3] = "pass"
    assert rank_samples(COLUMNS, rows)[0][0] == 2


def test_equal_totals_surface_the_unremoved_pending_row_even_if_last():
    rows = returns("pending", "pass", "pending", "pending")
    for shift in range(4):
        rotated = rows[shift:] + rows[:shift]
        case, other, reason = rank_samples(COLUMNS, rotated)[0]
        assert rotated[case] == rows[0]
        assert other is not None
        assert rotated[other][3:] == ["pending", "yes"]
        assert "未划除" in reason and "待" in reason


def test_all_pass_still_check_removal_basis_and_time():
    case, other, reason = rank_samples(COLUMNS, returns(*(["pass"] * 4)))[0]
    assert (case, other) == (1, 0)
    assert "划除" in reason and "依据" in reason and "时间" in reason


def test_print_jobs_with_repeated_ids_and_permuted_columns():
    columns = ["工单", "校样结果", "取件提示", "人工拦截"]
    rows = [["甲", "通过", "亮灯", "否"], ["甲", "待复核", "亮灯", "是"],
            ["甲", "待复核", "亮灯", "否"], ["甲", "待复核", "亮灯", "否"]]
    for order in permutations(range(len(columns))):
        header = [columns[i] for i in order]
        data = [[row[i] for i in order] for row in rows]
        ranked = rank_samples(header, data)
        assert [i for i, _, _ in ranked] == [2, 3, 1, 0]
        assert ranked[0][1] == 1 and "未拦截" in ranked[0][2]
        assert data == [[row[i] for i in order] for row in rows]
        assert header == [columns[i] for i in order]


def test_prefer_same_signal_and_group_for_comparison():
    rows = [["A", "in", "green", "pass", "no"], ["B", "out", "red", "pending", "no"],
            ["C", "out", "green", " Pending ", "YES"], ["D", "out", "green", "PASS", "no"]]
    assert rank_samples(COLUMNS, rows)[0][:2] == (2, 3)


def test_unfamiliar_codes_and_free_text_do_not_invent_an_action():
    rows = [["X", "passenger", "no"], ["X", "pending?", "yes"], ["", "", ""]]
    ranked = rank_samples(["a", "b", "c"], rows)
    assert [(i, other) for i, other, _ in ranked] == [(0, None), (1, None), (2, None)]
    assert all("核实" in reason for _, _, reason in ranked)


def test_missing_flag_is_not_no_and_identical_rows_are_not_controls():
    rows = [["未检", ""], ["未检", ""], ["未检", "否"]]
    ranked = rank_samples(["验收", "收班划除"], rows)
    assert ranked[0][0] == 2
    assert all(other is None for _, other, _ in ranked)
    assert all("未划除" not in reason for _, _, reason in ranked[1:])
    assert rank_samples(["x"], [[""]])[0][:2] == (0, None)


def test_explicit_marks_also_work_without_a_familiar_heading():
    rows = [["通过", "未划除"], ["通过", "已划除"]]
    assert rank_samples(["验收", "收班划除"], rows)[0][:2] == (1, 0)
    rows = [["待复核", "已拦截"], ["待复核", "未拦截"]]
    assert rank_samples(["复核", "发出前"], rows)[0][:2] == (1, 0)


def test_repeated_key_does_not_outweigh_same_return_type():
    rows = [["甲", "屋内", "通过", "否"], ["乙", "户外", "通过", "否"],
            ["甲", "户外", "待检", "是"]]
    assert rank_samples(["编号", "类型", "质检", "是否划除"], rows)[0][:2] == (2, 1)


def test_negation_and_ambiguous_flags_do_not_imply_removal():
    for headers in (["取消划除", "通知"], ["划除", "拦截"]):
        ranked = rank_samples(headers, [["否", "是"], ["是", "否"]])
        assert all(other is None and "核实" in reason for _, other, reason in ranked)
