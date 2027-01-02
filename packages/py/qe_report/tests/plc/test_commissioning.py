"""The commissioning trace and the comparison with an expected sequence (WP-5.10). Every table is written by hand."""
import random

import pytest
from qe_report.plc.commissioning import TableError, compare, read_expected, trace_table


def signal(name, *changes, role="output", kept=None):
    return {"name": name, "role": role, "type": "BOOL", "changes": [list(c) for c in changes], "kept_to_ms": kept}


TRACE = {"signals": [signal("Start", (0, False), (150, True), (250, False), role="input"), signal("Run", (0, False), (200, True)),
                     signal("Level", (0, 1.5), (200, 2.0000001)), signal("Count", (0, 0), (200, 0), (200, 7)), signal("Mode", (0, "Off"), (250, "Auto, slow"))]}


def test_one_row_for_each_moment_and_one_column_for_each_signal():
    assert trace_table(TRACE) == ('time_ms,Start,Run,Level,Count,Mode\n0,FALSE,FALSE,1.5,0,Off\n150,TRUE,FALSE,1.5,0,Off\n'
                                  '200,TRUE,TRUE,2.0000001,7,Off\n250,FALSE,TRUE,2.0000001,7,"Auto, slow"\n')


def test_what_the_run_did_not_keep_is_empty_and_equal_names_are_told_apart():
    trace = {"signals": [signal("X", (0, 1), (5.5, 2), role="input"), signal("X", (0, 1), (3, 2), kept=4), signal("Y", (0, "a"), (9, "b"))]}
    assert trace_table(trace) == "time_ms,X (input),X (output),Y\n0,1,1,a\n3,1,2,a\n5.5,2,,a\n9,2,,b\n"


def test_a_table_that_agrees():
    assert compare(TRACE, trace_table(TRACE), 400) == []
    # Empty: as above. "-": not checked. Columns in any order, a remark line, a note, small letters, spaces, a mark at the start of the file.
    assert compare(TRACE, "\ufeff# by hand\n\ntime_ms, Run ,Level,note,Count\n0,false,1.5,still,\n100,,,,-\n200,TRUE,2.0,now,\n400,,,,7\n", 400) == []
    assert compare(TRACE, "time_ms;Run;Mode\n0;FALSE;Off\n200;TRUE;\n250;;Auto, slow\n", 400) == []


@pytest.mark.parametrize("text,expected", [
    ("time_ms,Run\n0,FALSE\n", "Run at 200 ms: expected FALSE, found TRUE"),  # a change that the table does not have
    ("time_ms,Run\n0,FALSE\n150,TRUE\n", "Run at 150 ms: expected TRUE, found FALSE"),
    ("time_ms,Run\n0,FALSE\n200,TRUE\n300,FALSE\n", "Run at 300 ms: expected FALSE, found TRUE"),
    ("time_ms,Level\n0,1.5\n200,2.001\n", "Level at 200 ms: expected 2.001, found 2.0000001"),
    ("time_ms,Count\n0,0\n200,7.0\n", "Count at 200 ms: expected 7.0, found 7"),
    ("time_ms,Count\n0,zero\n200,7\n", "Count at 0 ms: expected zero, found 0"),
    ("time_ms,Mode\n0,off\n250,\"Auto, slow\"\n", "Mode at 0 ms: expected off, found Off"),
    ("time_ms,Pump\n0,FALSE\n", "The run has no signal Pump"),
    ("time_ms,Run\n0,\n", "Run: the table gives no value"),
    ("time_ms,Run\n0,FALSE\n200,TRUE\n500,\n", "The table goes to 500 ms, the run ended at 400 ms"),
])
def test_the_first_difference_of_a_signal_is_named(text, expected):
    assert compare(TRACE, text, 400) == [expected]


def test_each_signal_has_its_own_first_difference():
    assert compare(TRACE, "time_ms,Run,Start\n0,TRUE,FALSE\n200,FALSE,FALSE\n", 400) == ["Run at 0 ms: expected TRUE, found FALSE", "Start at 150 ms: expected FALSE, found TRUE"]


def test_times_that_the_run_did_not_keep_are_never_said_to_agree():
    # Codex finding on PR 137: a value that still holds after the last kept change was passed without being checked.
    trace = {"signals": [signal("X", (0, 1), (3, 2), kept=4)]}
    assert compare(trace, "time_ms,X\n0,1\n3,2\n", 9) == ["X: the run keeps its changes only until 4 ms"]
    assert compare(trace, "time_ms,X\n0,1\n3,2\n8,3\n", 9) == ["X: the run keeps its changes only until 4 ms"]
    assert compare({"signals": [signal("X", (0, False), kept=100)]}, "time_ms,X\n0,FALSE\n", 1000) == ["X: the run keeps its changes only until 100 ms"]
    # "-" before the end of what was kept leaves the rest out, and a run kept to its end is checked to its end.
    assert compare(trace, "time_ms,X\n0,1\n3,2\n4,-\n", 9) == []
    assert compare(trace, "time_ms,X\n0,1\n3,-\n", 9) == []
    assert compare(trace, "time_ms,X\n0,1\n3,2\n", 4) == []


def test_a_text_with_a_line_break_goes_through_the_trace_and_back():
    # Codex finding on PR 137: a STRING with a line break is one quoted cell over two lines, and the trace must read as a table again.
    trace = {"signals": [signal("Text", (0, "one\ntwo"), (5, "# three")), signal("Run", (0, False), (5, True))]}
    table = trace_table(trace)
    assert table == 'time_ms,Text,Run\n0,"one\ntwo",FALSE\n5,# three,TRUE\n'
    assert compare(trace, table, 5) == []
    assert compare(trace, "# remark\n" + table.replace("one\ntwo", "one\n# two"), 5) == ["Text at 0 ms: expected one\n# two, found one\ntwo"]
    assert read_expected('time_ms,Text\n0,"a\n\nb"\n\n# end\n')[1] == [(0.0, {"Text": "a\n\nb"})]


@pytest.mark.parametrize("text,words", [
    ("", "empty"), ("# only a remark\n", "empty"), ("time_ms\n0\n", "first column"), ("ms,Run\n0,TRUE\n", "first column"), ("time_ms,Run\n", "no row"),
    ("time_ms,Run,Run\n0,1,1\n", "Run stands twice"), ("time_ms,Run,\n0,1,1\n", "no name"), ("time_ms,Run\n0,TRUE,FALSE\n", "Line 2 has 3 cells"), ("time_ms,Run\n0\n", "Line 2 has 1 cells"),
    ("time_ms,Run\nzero,TRUE\n", "zero is no time"), ("time_ms,Run\n-5,TRUE\n", "no time"), ("time_ms,Run\nnan,TRUE\n", "no time"), ("time_ms,Run\n,TRUE\n", "an empty cell is no time"),
    ("time_ms,Run\n100,TRUE\n100,FALSE\n", "Line 3: the times must rise"), ('time_ms,Run\n0,"TRUE\n', "Line 2 cannot be read"), ("\x00\x01PNG", "first column"),
])
def test_a_text_that_is_no_table_is_refused_with_its_line(text, words):
    with pytest.raises(TableError, match=words):
        read_expected(text)


def test_damaged_tables_never_raise_anything_else():
    rng, good = random.Random(10), trace_table(TRACE)
    for _ in range(2000):
        text = list(good)
        for _ in range(rng.randint(1, 4)):
            text[rng.randrange(len(text))] = rng.choice([",", ";", "\n", '"', "-", "#", "é", "9", "", "\x00", "e"])
        try:
            assert isinstance(compare(TRACE, "".join(text), 400), list)
        except TableError as error:
            assert str(error)
