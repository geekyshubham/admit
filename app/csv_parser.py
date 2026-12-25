import csv
import io
import re
import unicodedata
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from _csv import Reader

REQUIRED_COLUMNS = ("name", "address")
COLUMNS = (*REQUIRED_COLUMNS, "phone")
MAX_LENGTHS = {"name": 200, "address": 300, "phone": 40}
MAX_PREVIEW_ROWS = 100
PHONE_PATTERN = re.compile(
    r"\+?[\d\s().\-/]+(?:\s*(?:x|ext\.?)\s*\d{1,6})?", re.IGNORECASE | re.ASCII
)
HIDDEN_CATEGORIES = {"Cc", "Cf", "Co", "Cs"}
WORD_JOINERS = {"\u200c", "\u200d"}
FORMULA_STARTS = ("=", "+", "-", "@")


@dataclass(frozen=True)
class CsvRow:
    row: int
    line: int
    name: str
    address: str
    phone: str | None


@dataclass(frozen=True)
class Issue:
    code: str
    message: str
    row: int | None = None
    line: int | None = None
    column: str | None = None


@dataclass
class ParsedCsv:
    total_rows: int = 0
    rows: list[CsvRow] = field(default_factory=list)
    errors: list[Issue] = field(default_factory=list)
    warnings: list[Issue] = field(default_factory=list)

    @property
    def valid(self) -> bool:
        return not self.errors


def parse_csv(content: bytes, max_rows: int) -> ParsedCsv:
    result = ParsedCsv()
    text = _decode(content, result)
    if text is None:
        return result

    reader = csv.reader(io.StringIO(text, newline=""), strict=True)
    try:
        header_line, header = _next_filled(reader)
        if header is None:
            result.errors.append(
                Issue("empty_file", "The file is empty. Add a header and one hospital per line.")
            )
            return result
        positions = _read_header(header, header_line, result)
        if positions is None:
            return result
        _read_rows(reader, len(header), positions, result)
    except csv.Error:
        result.errors.append(
            Issue(
                "malformed_csv",
                f"Line {reader.line_num} can't be read. Check for an unclosed quote.",
                line=reader.line_num,
            )
        )
        return result

    if result.total_rows == 0:
        result.errors.append(Issue("no_rows", "The file has a header but no hospitals."))
    elif result.total_rows > max_rows:
        result.errors.append(
            Issue(
                "too_many_rows",
                f"The file has {result.total_rows} hospitals. The limit is {max_rows} per import.",
            )
        )
    _flag_duplicates(result)
    return result


def _decode(content: bytes, result: ParsedCsv) -> str | None:
    if content.startswith(b"PK\x03\x04"):
        result.errors.append(
            Issue("not_csv", "This looks like an Excel workbook. Export it as CSV, then upload it.")
        )
        return None
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        result.errors.append(
            Issue("not_utf8", "The file isn't UTF-8 text. Save it as “CSV UTF-8” and try again.")
        )
        return None
    if "\x00" in text:
        result.errors.append(Issue("not_csv", "This file isn't a text CSV."))
        return None
    return text


def _next_filled(reader: "Reader") -> tuple[int, list[str] | None]:
    line = 1
    for cells in reader:
        if any(cell.strip() for cell in cells):
            return line, cells
        line = reader.line_num + 1
    return line, None


def _read_header(header: list[str], line: int, result: ParsedCsv) -> dict[str, int] | None:
    names = [cell.strip().lower() for cell in header]
    if len(names) == 1 and ";" in names[0]:
        result.errors.append(
            Issue("wrong_delimiter", "Columns are split by semicolons. Use commas.", line=line)
        )
        return None
    missing = [column for column in REQUIRED_COLUMNS if column not in names]
    if missing:
        result.errors.append(
            Issue(
                "missing_columns",
                f"The header is missing {' and '.join(missing)}. "
                "The first line must be: name,address,phone",
                line=line,
            )
        )
        return None
    repeated = [column for column in COLUMNS if names.count(column) > 1]
    if repeated:
        result.errors.append(
            Issue("repeated_columns", f"The header repeats {', '.join(repeated)}.", line=line)
        )
        return None
    ignored = [name or "(blank)" for name in names if name not in COLUMNS]
    if ignored:
        result.warnings.append(
            Issue("ignored_columns", f"Ignoring extra columns: {', '.join(ignored)}.", line=line)
        )
    return {column: names.index(column) for column in COLUMNS if column in names}


def _read_rows(
    reader: "Reader",
    width: int,
    positions: dict[str, int],
    result: ParsedCsv,
) -> None:
    line = reader.line_num + 1
    for cells in reader:
        start, line = line, reader.line_num + 1
        if not any(cell.strip() for cell in cells):
            continue
        result.total_rows += 1
        if result.total_rows > MAX_PREVIEW_ROWS:
            continue
        number = result.total_rows
        values = {
            column: _tidy(cells[index]) if index < len(cells) else ""
            for column, index in positions.items()
        }
        result.rows.append(
            CsvRow(number, start, values["name"], values["address"], values.get("phone") or None)
        )
        if any(cell.strip() for cell in cells[width:]):
            result.errors.append(
                Issue(
                    "too_many_cells",
                    f"This line has {len(cells)} values but the header has {width}. "
                    "Put quotes around values that contain commas.",
                    row=number,
                    line=start,
                )
            )
        for column, value in values.items():
            problem = _check_value(column, value)
            if problem:
                result.errors.append(Issue(*problem, row=number, line=start, column=column))


def _tidy(value: str) -> str:
    return " ".join(unicodedata.normalize("NFC", value).split())


def _check_value(column: str, value: str) -> tuple[str, str] | None:
    if not value:
        if column in REQUIRED_COLUMNS:
            return "required", f"Add {'a name' if column == 'name' else 'an address'}."
        return None
    if len(value) > MAX_LENGTHS[column]:
        return "too_long", f"Shorten this to {MAX_LENGTHS[column]} characters."
    if any(
        unicodedata.category(character) in HIDDEN_CATEGORIES and character not in WORD_JOINERS
        for character in value
    ):
        return "invalid_characters", "Remove the hidden characters."
    if column == "phone":
        digits = sum(character.isdigit() for character in value)
        if not PHONE_PATTERN.fullmatch(value) or not 3 <= digits <= 20:
            return "invalid_phone", "Use a phone number such as 555-1234, or leave it blank."
        return None
    if unicodedata.normalize("NFKC", value[0]).startswith(FORMULA_STARTS):
        return "unsafe_start", "Remove the first symbol. Spreadsheets can run it as a formula."
    if not any(character.isalnum() for character in value):
        return "required", "Use at least one letter or number."
    return None


def _flag_duplicates(result: ParsedCsv) -> None:
    seen: dict[tuple[str, str], int] = {}
    for row in result.rows:
        key = (row.name.casefold(), row.address.casefold())
        if not all(key):
            continue
        if key in seen:
            result.warnings.append(
                Issue(
                    "duplicate_row",
                    f"Same name and address as row {seen[key]}.",
                    row=row.row,
                    line=row.line,
                )
            )
        else:
            seen[key] = row.row
