import pytest

from app.csv_parser import parse_csv


def codes(content: str | bytes, max_rows: int = 20) -> list[str]:
    raw = content.encode() if isinstance(content, str) else content
    return [issue.code for issue in parse_csv(raw, max_rows).errors]


def test_reads_rows_and_normalises_whitespace() -> None:
    parsed = parse_csv(b"\xef\xbb\xbf Phone,NAME,address\n555-1234,  St  Mary's ,1 Main St\n", 20)
    assert parsed.valid
    row = parsed.rows[0]
    assert (row.row, row.line, row.name, row.address, row.phone) == (
        1,
        2,
        "St Mary's",
        "1 Main St",
        "555-1234",
    )


def test_phone_is_optional_as_a_column_and_as_a_value() -> None:
    assert parse_csv(b"name,address\nA,B\n", 20).rows[0].phone is None
    assert parse_csv(b"name,address,phone\nA,B,\nC,D\n", 20).valid


def test_blank_lines_are_skipped_but_line_numbers_stay_true() -> None:
    parsed = parse_csv(b'\nname,address\n\nA,"1 Main St,\nFloor 2"\n,,\nB,2 Main St\n', 20)
    assert [(row.row, row.line) for row in parsed.rows] == [(1, 4), (2, 7)]
    assert parsed.rows[0].address == "1 Main St, Floor 2"


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ("", ["empty_file"]),
        ("\n\n", ["empty_file"]),
        ("name,address,phone\n", ["no_rows"]),
        ("name,phone\nA,1\n", ["missing_columns"]),
        ("General Hospital,1 Main St,555-1234\n", ["missing_columns"]),
        ("name,name,address\nA,B,C\n", ["repeated_columns"]),
        ("name;address;phone\nA;B;1\n", ["wrong_delimiter"]),
        ('name,address\n"A,B\n', ["malformed_csv"]),
        (b"name,address\nCaf\xe9,B\n", ["not_utf8"]),
        (b"PK\x03\x04rest", ["not_csv"]),
        (b"name,address\nA\x00,B\n", ["not_csv"]),
        ("name,address\n ,B\n", ["required"]),
        ("name,address\nA\n", ["required"]),
        ("name,address,phone\nA,B,call us\n", ["invalid_phone"]),
        (
            "name,address,phone\nA,12 Main St, Springfield,555-1234\n",
            ["too_many_cells", "invalid_phone"],
        ),
        (f"name,address\n{'A' * 201},B\n", ["too_long"]),
        ("name,address\nA\x07,B\n", ["invalid_characters"]),
    ],
)
def test_reports_problems(content: str | bytes, expected: list[str]) -> None:
    assert codes(content) == expected


@pytest.mark.parametrize(
    "phone", ["555-1234", "+44 (0)20 7946 0958", "911", "555.123.4567 x12", "555-1234 ext. 9"]
)
def test_accepts_common_phone_formats(phone: str) -> None:
    assert codes(f"name,address,phone\nA,B,{phone}\n") == []


def test_row_limit_is_inclusive() -> None:
    rows = "".join(f"H{n},{n} St\n" for n in range(20))
    assert codes(f"name,address\n{rows}") == []
    assert codes(f"name,address\n{rows}Extra,21 St\n") == ["too_many_rows"]


def test_huge_files_are_counted_but_not_kept() -> None:
    parsed = parse_csv(b"name,address\n" + b"A,B\n" * 5000, 20)
    assert parsed.total_rows == 5000
    assert len(parsed.rows) == 100


def test_duplicates_and_extra_columns_only_warn() -> None:
    parsed = parse_csv(b"name,address,beds\nA,B,1\na,b,2\n", 20)
    assert parsed.valid
    assert [(w.code, w.row) for w in parsed.warnings] == [
        ("ignored_columns", None),
        ("duplicate_row", 2),
    ]
