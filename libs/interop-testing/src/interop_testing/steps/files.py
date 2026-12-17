"""pytest-bdd vocabulary for the files a pipeline run produced.

Framework-agnostic: what any project says about a file's existence, its text,
or a value inside a JSON document. Assertions about a *framework's* artefacts
live in that framework's step module.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from pytest_bdd import given, parsers, then

from interop_testing.builders.faulty_files import (
    FileFault,
    WideFault,
    write_blank_first_line,
    write_byte_order_mark,
    write_bytes_of_no_container,
    write_carriage_return_line_ends,
    write_declared_encoding,
    write_empty_file,
    write_fault_into_file,
    write_short_wide_look_alike,
    write_truncation_into_file,
    write_wide_encoding,
    write_wide_fault_into_file,
    write_wide_look_alike_start,
)
from interop_testing.files import build_place_of_byte, navigate_json, read_json


@given(parsers.parse('the file "{path}" declares the encoding "{name}"'))
def given_declared_encoding(path: str, name: str) -> None:
    write_declared_encoding(Path(path), name)


@given(parsers.parse('a file "{path}" exists'))
def given_file_exists(path: str) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text("{}", encoding="utf-8")


@given(parsers.parse('a file "{path}" containing "{content}"'))
def given_file_containing(path: str, content: str) -> None:
    _write_file(path, content)


@given(parsers.parse('a file "{path}" containing the lines:'))
def given_file_containing_lines(path: str, datatable: list[list[str]]) -> None:
    """A single-column `| line |` table, written one row per line."""
    _header, *rows = datatable
    _write_file(path, "".join(f"{line}\n" for (line,) in rows))


@given(parsers.parse('the file "{path}" holds {fault} inside "{inside}"'))
def given_file_holds_fault(path: str, fault: str, inside: str) -> None:
    """One fault in a file a builder already wrote, at the first occurrence of ``inside``."""
    write_fault_into_file(Path(path), FileFault(fault), inside)


@given(parsers.parse('the file "{path}" is written as UTF-16'))
def given_file_written_as_utf_16(path: str) -> None:
    write_wide_encoding(Path(path))


@given(parsers.parse('the file "{path}" starts with the NUL bytes of a wide encoding'))
def given_file_starts_with_wide_nul_bytes(path: str) -> None:
    write_wide_look_alike_start(Path(path))


@given(
    parsers.parse(
        'the file "{path}" holds a few single characters with the NUL places of a wide encoding'
    )
)
def given_file_holds_short_wide_look_alike(path: str) -> None:
    write_short_wide_look_alike(Path(path))


@given(parsers.parse('the file "{path}" holds {fault} inside "{inside}", as UTF-16'))
def given_wide_file_holds_fault(path: str, fault: str, inside: str) -> None:
    """One fault of a unit in a file that a builder already wrote as UTF-16."""
    write_wide_fault_into_file(Path(path), WideFault(fault), inside)


@given(parsers.parse('the file "{path}" stops inside "{inside}"'))
def given_file_stops_inside(path: str, inside: str) -> None:
    write_truncation_into_file(Path(path), inside)


@given(parsers.parse('the file "{path}" ends its lines with a carriage return alone'))
def given_file_ends_lines_with_a_carriage_return(path: str) -> None:
    write_carriage_return_line_ends(Path(path))


@given(parsers.parse('the file "{path}" holds the bytes of no container'))
def given_file_holds_the_bytes_of_no_container(path: str) -> None:
    write_bytes_of_no_container(Path(path))


@given(parsers.parse('the file "{path}" holds no row'))
def given_file_holds_no_row(path: str) -> None:
    write_empty_file(Path(path))


@given(parsers.parse('the file "{path}" starts with a byte order mark'))
def given_file_starts_with_a_byte_order_mark(path: str) -> None:
    write_byte_order_mark(Path(path))


@given(parsers.parse('the file "{path}" starts with a blank line'))
def given_file_starts_with_a_blank_line(path: str) -> None:
    write_blank_first_line(Path(path))


def _write_file(path: str, content: str) -> None:
    file_path = Path(path)
    file_path.parent.mkdir(parents=True, exist_ok=True)
    file_path.write_text(content, encoding="utf-8")


@then(parsers.parse('the file "{path}" exists'))
def assert_file_exists(path: str) -> None:
    assert Path(path).is_file(), f"expected file {path!r} to exist, but it does not"


@then(parsers.parse('the file "{path}" does not exist'))
def assert_file_does_not_exist(path: str) -> None:
    assert not Path(path).exists(), f"expected file {path!r} not to exist, but it does"


@then(parsers.parse('the file "{path}" reads back as "{expected}"'))
def assert_file_reads_back_as(path: str, expected: str) -> None:
    actual = Path(path).read_text(encoding="utf-8")
    assert actual == expected, f"expected {expected!r} at {path}, got {actual!r}"


@then(parsers.parse('the file "{path}" contains "{expected}"'))
def assert_file_contains(path: str, expected: str) -> None:
    actual = Path(path).read_text(encoding="utf-8")
    assert expected in actual, f"expected {path} to contain {expected!r}, got {actual!r}"


@then(parsers.parse('the file "{path}" contains "{expected}" {count:d} times'))
def assert_file_contains_count(path: str, expected: str, count: int) -> None:
    """How many times the text sits in the file, which one fault for each fault needs."""
    actual = Path(path).read_text(encoding="utf-8")
    found = actual.count(expected)
    assert found == count, (
        f"expected {path} to contain {expected!r} {count} time(s), got {found}: {actual!r}"
    )


@then(parsers.parse('the file "{report}" names the place of the byte 0x{code} in "{path}"'))
def assert_report_names_place_of_byte(report: str, code: str, path: str) -> None:
    """The report states the line and the column that the file itself holds the byte at."""
    place = build_place_of_byte(path, int(code, 16))
    actual = Path(report).read_text(encoding="utf-8")
    assert re.search(rf"{re.escape(place)}(?!\d)", actual), (
        f"expected {report} to name {place!r}, got {actual!r}"
    )


@then(parsers.parse('the file "{path}" does not contain "{unexpected}"'))
def assert_file_does_not_contain(path: str, unexpected: str) -> None:
    actual = Path(path).read_text(encoding="utf-8")
    assert unexpected not in actual, (
        f"expected {path} not to contain {unexpected!r}, got {actual!r}"
    )


@then(parsers.parse('the file "{path}" is JSON indented with {width:d} spaces'))
def assert_json_indent(path: str, width: int) -> None:
    """Compare against the document re-serialised at that width, so content can change."""
    actual = Path(path).read_text(encoding="utf-8").rstrip("\n")
    expected = json.dumps(json.loads(actual), indent=width)
    assert actual == expected, f"{path} is not indented with {width} spaces:\n{actual}"


@then(parsers.parse('the file "{path}" parses as valid JSON'))
def assert_valid_json(path: str) -> None:
    read_json(path)


@then(parsers.parse('the file "{path}" parses as JSON with "{key_path}" set to {value}'))
def assert_json_key_value(path: str, key_path: str, value: str) -> None:
    expected = json.loads(value)
    actual = navigate_json(read_json(path), key_path, path)
    assert actual == expected, f"expected {key_path!r} = {expected!r} in {path}, got {actual!r}"


@then(parsers.parse('the file "{path}" parses as JSON where array "{key}" has length {length:d}'))
def assert_json_array_length(key: str, path: str, length: int) -> None:
    data = read_json(path)
    assert key in data, f"expected key {key!r} in {path}, got keys {list(data)!r}"
    actual = data[key]
    assert isinstance(actual, list), (
        f"expected {key!r} to be an array in {path}, got {type(actual).__name__}: {actual!r}"
    )
    assert len(actual) == length, (
        f"expected {key!r} to have length {length}, got {len(actual)}: {actual!r}"
    )
