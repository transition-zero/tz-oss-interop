"""Put one fault into a file a builder already wrote.

A model tool writes a file that no parser has read since, so a real input holds faults a
builder never makes on purpose: a control character in a name, a byte of cp1252 under a
UTF-8 declaration, an ``&`` that starts no entity reference, a tag that closes the wrong
element, a record that states no end tag, a file that stops in the middle of a record, a
blank line before the declaration, a field of a CSV holding a bare quote, a field of a CSV
holding a line end inside its quotes, a CSV whose lines end with a carriage return alone, a
CSV of no row, and a row of a CSV holding more fields than its header.

A test states the fault against a file that is already correct, so the scenario reads as
the model it means with one thing wrong, and the expected output is the rest of that model.
"""

from __future__ import annotations

import codecs
import re
from enum import StrEnum
from pathlib import Path

# The escape character. Any control character other than a tab, a newline or a carriage
# return gives the same fault, and this one is the one a spreadsheet paste leaves behind.
CONTROL_CHARACTER = 0x1B

# "é" in cp1252. A model tool writes this byte while its XML declaration states UTF-8.
INVALID_UTF8_BYTE = 0xE9

# A tab. XML allows one anywhere and JSON forbids one inside a string, so the repair of the
# bytes leaves it alone and only a JSON reader has anything to do about it.
RAW_TAB = 0x09

# The first two bytes of a three-byte UTF-8 sequence, which no decoder reads as a
# character. A model tool writes one where it cut a name to a length in bytes.
_TRUNCATED_SEQUENCE = bytes([0xE2, 0x82])

# A quote inside a field of a CSV, which the rules of the format allow only as a doubled
# pair. Polars refuses the whole file over one.
BARE_QUOTE = 0x22

# How many elements hold the text a fault names: the field, and the record around it.
_FIELD_AND_RECORD = 2

# The wide encoding a Windows model tool writes, and the mark it opens the file with.
WIDE_ENCODING = "utf-16-le"
_WIDE_MARK = codecs.BOM_UTF16_LE

# One half of a surrogate pair, which UTF-16 states only as a pair, so a decoder reads the
# unit as none of the characters the encoding holds.
_LONE_SURROGATE = "\ud800"

# The replacement character, which a file holds where an earlier tool already lost a
# character of its own.
_REPLACEMENT_CHARACTER = "\ufffd"


class WideFault(StrEnum):
    """The faults of one unit of a file that states more than one byte for a character."""

    LONE_SURROGATE = "a unit that UTF-16 forbids"
    REPLACEMENT_CHARACTER = "a replacement character of its own"


class FileFault(StrEnum):
    """The faults a real input holds, named as a scenario says them."""

    CONTROL_CHARACTER = "a control character"
    INVALID_UTF8_BYTE = "a byte of cp1252"
    BARE_AMPERSAND = "an unescaped ampersand"
    MISMATCHED_TAG = "a mismatched tag"
    UNCLOSED_RECORD = "a record that never closes"
    RAW_TAB = "a raw tab"
    BARE_QUOTE = "a field holding a bare quote"
    QUOTED_LINE_END = "a field holding a line end inside its quotes"
    RAGGED_ROW = "a row of too many fields"
    TRUNCATED_SEQUENCE = "a UTF-8 sequence that stops half way"
    MISSPELT_FIELD_END = "an end tag of a field that names no open element"
    BROKEN_SELF_CLOSING_RECORD = "a self-closing record whose tag is malformed"
    ELEMENT_AFTER_THE_ROOT = "an element after the end tag of the root"
    DOCTYPE_IN_A_COMMENT = "a comment of the prologue that states a document type declaration"
    UNDECLARED_ENTITY = "a reference to an entity that no declaration states"
    DECLARED_ENTITY = "an entity that the prologue declares with a name outside ASCII"
    COMMENTED_SUBSET = "an entity declared after a comment of the subset"
    COMMENTED_ENTITY_VALUE = "an entity whose value states the opener of a comment"
    QUOTED_CARRIAGE_RETURN = "a field holding a carriage return inside its quotes"
    UNCLOSED_QUOTE = "a quote that opens a field no line closes"
    DOUBLED_QUOTE = "a field holding two quotes the rules forbid"
    LONG_NUMBERS = "a string of many digits before a number of as many digits"
    LONG_FLOAT_BEFORE_A_LONG_NUMBER = "a float of many digits before a number of as many digits"
    NESTED_FIELD = "an element inside a record whose field end tag names no open element"
    AMPERSAND_BEFORE_A_DOCTYPE = "a comment that states a bare ampersand before a declaration"
    BLANK_VALUE = "a value element that states nothing"
    BROKEN_RECORD_WITHOUT_AN_END_TAG = (
        "an element deeper than a field in a record that never closes"
    )


def write_fault_into_file(path: Path, fault: FileFault, inside: str) -> None:
    """Write the file again with ``fault`` put at the first occurrence of ``inside``.

    ``inside`` is text the file already holds, such as the first part of the name of one
    object, so a scenario names the component the fault lands on rather than a byte offset.
    The fault goes in just after that text, so a name of "Gas" inside a generator called
    "GasOil" gives "Gas & Oil" once the reader repairs it.
    """
    data = path.read_bytes()
    at = _require_occurrence(data, inside, path)
    path.write_bytes(_WRITERS[fault](data, at, len(inside.encode())))


def write_wide_encoding(path: Path) -> None:
    """Write the file again as UTF-16, with the mark that states the encoding.

    A Windows model tool writes an export this way, and every byte-level repair works on
    the file as UTF-8, so the reader reads the units first.
    """
    text = path.read_bytes().decode("utf-8")
    path.write_bytes(_WIDE_MARK + text.encode(WIDE_ENCODING))


def write_wide_look_alike_start(path: Path) -> None:
    """Write the file again with a NUL after each of its first two characters.

    The first four bytes then state the NUL places of a UTF-16 file, which is all a reader
    has to go on where a file states no mark.
    """
    data = path.read_bytes()
    path.write_bytes(data[:1] + b"\x00" + data[1:2] + b"\x00" + data[2:])


def write_short_wide_look_alike(path: Path) -> None:
    """Write a short file of single characters, each followed by a NUL, and one line end.

    Every whole window of four bytes then states the NUL places of a UTF-16 file, and the
    file holds one such window alone, so a reader that read whole windows only would read
    the file as UTF-16 and read its line end as text.
    """
    path.write_bytes(b"1\x002\x003\n")


def write_wide_fault_into_file(path: Path, fault: WideFault, inside: str) -> None:
    """Write a UTF-16 file again with ``fault`` put just after ``inside``.

    The file states each character in two bytes, so the search and the fault both state
    the text in that encoding.
    """
    data = path.read_bytes()
    found = inside.encode(WIDE_ENCODING)
    at = data.find(found)
    if at == -1:
        raise AssertionError(f"{path} holds no {inside!r} as {WIDE_ENCODING}, so no fault fits")
    path.write_bytes(
        _build_inserted(
            data, at + len(found), _WIDE_FAULTS[fault].encode(WIDE_ENCODING, "surrogatepass")
        )
    )


def write_blank_first_line(path: Path) -> None:
    """Write the file again with a blank line before everything it states.

    An XML declaration must start the file, so this one blank line is a fault in the
    prologue: it sits before any record, which is where a reader has the least to go on.
    """
    path.write_bytes(b"\n" + path.read_bytes())


def write_byte_order_mark(path: Path) -> None:
    """Write the file again with a UTF-8 byte order mark before everything it states.

    A spreadsheet of one Windows tool writes that mark, and the mark belongs to the file
    and not to the first field of the first line.
    """
    path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())


def write_carriage_return_line_ends(path: Path) -> None:
    """Write the file again with a carriage return alone at the end of each line.

    A tool of the classic Mac era writes a file this way, and Polars reads no line end in
    such a byte, so the whole file states one row.
    """
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r"))


def write_declared_encoding(path: Path, name: str) -> None:
    """Write the file again with ``name`` as the encoding its declaration states.

    A model that one tool of a region writes declares the narrow encoding of that region,
    and the readers here read every byte as UTF-8.
    """
    data = path.read_bytes()
    start = _require_occurrence(data, "encoding=", path)
    quote = data[start + len(b"encoding=") : start + len(b"encoding=") + 1]
    end = data.index(quote, start + len(b"encoding=") + 1)
    path.write_bytes(data[:start] + b"encoding=" + quote + name.encode() + data[end:])


def write_bytes_of_no_container(path: Path) -> None:
    """Replace the bytes of a binary container with bytes that no container reader reads.

    The bytes state the magic number of nothing, so the reader stops at the index.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"not a container\n" * 64)


def write_empty_file(path: Path) -> None:
    """Write the file with no byte in it, as a download that gave nothing leaves it.

    The file need not exist, because a run that stopped early writes none of the files it
    states.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"")


def write_truncation_into_file(path: Path, inside: str) -> None:
    """Write the file again, stopping in the middle of the first occurrence of ``inside``."""
    data = path.read_bytes()
    at = _require_occurrence(data, inside, path)
    path.write_bytes(data[: at + 1])


def _require_occurrence(data: bytes, inside: str, path: Path) -> int:
    at = data.find(inside.encode())
    if at == -1:
        raise AssertionError(f"{path} holds no {inside!r}, so no fault can be put inside it")
    return at


def _write_control_character(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([CONTROL_CHARACTER]))


def _write_invalid_utf8_byte(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([INVALID_UTF8_BYTE]))


def _write_raw_tab(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([RAW_TAB]))


def _write_truncated_sequence(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, _TRUNCATED_SEQUENCE)


def _write_bare_quote(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, bytes([BARE_QUOTE]))


def _write_quoted_line_end(data: bytes, at: int, width: int) -> bytes:
    """Put the field that holds the named text inside quotes, with a line end inside them.

    The rules of the format allow a field to hold a line end inside its quotes, so the two
    lines are one row and the reader must report no fault at all.
    """
    return _build_quoted_field(data, at, width, b"\n")


def _write_quoted_carriage_return(data: bytes, at: int, width: int) -> bytes:
    """Put the field that holds the named text inside quotes, with a carriage return in them.

    Polars reads no line end in such a byte, so a repair that wrote a newline in its place
    would state two rows where the file states one field.
    """
    return _build_quoted_field(data, at, width, b"\r")


def _build_quoted_field(data: bytes, at: int, width: int, held: bytes) -> bytes:
    """Quote the whole field that holds the named text, and put ``held`` inside that text.

    The named text can be the start of a field, and a quote that opened part way through a
    field would state a fault of the format in place of the field this builds.
    """
    start = _find_field_start(data, at)
    end = _find_field_end(data, at + width)
    text = data[at : at + width]
    field = data[start:at] + text[:1] + held + text[1:] + data[at + width : end]
    return data[:start] + b'"' + field + b'"' + data[end:]


def _find_field_start(data: bytes, at: int) -> int:
    """Where the field that holds ``at`` starts, which a comma or a line end states."""
    return max(data.rfind(byte, 0, at) for byte in (b",", b"\n", b"\r")) + 1


def _find_field_end(data: bytes, at: int) -> int:
    """Where the field that holds ``at`` ends, which a comma, a line end or the file states."""
    found = [place for byte in (b",", b"\n", b"\r") if (place := data.find(byte, at)) != -1]
    return min(found) if found else len(data)


def _write_unclosed_quote(data: bytes, at: int, width: int) -> bytes:
    """Open a field with a quote at the start of the field after the named text."""
    comma = data.index(b",", at + width)
    return _build_inserted(data, comma + 1, bytes([BARE_QUOTE]))


def _write_doubled_quote(data: bytes, at: int, width: int) -> bytes:
    """Put two quotes after the named text, which the rules of the format allow nowhere."""
    return _build_inserted(data, at + width, bytes([BARE_QUOTE]) * 2)


# More digits than the standard library reads as one integer, which is 4300 by default.
_LONG_DIGITS = b"9" * 5000

# One number that a document states after a name, such as the 380.0 of "base_voltage": 380.0.
_STATED_NUMBER = re.compile(rb":\s*(-?[0-9]+(?:\.[0-9]+)?)")


def _write_long_numbers(data: bytes, at: int, width: int) -> bytes:
    """State many digits in the string that holds the named text, and in the number after it.

    The standard library reads the string and refuses the number, so a reader that searched
    the digits of the document would name the string that it had already read.
    """
    with_string = data[:at] + _LONG_DIGITS + data[at + width :]
    match = _STATED_NUMBER.search(with_string, at + len(_LONG_DIGITS))
    if match is None:
        raise AssertionError("the document states no number after the named text")
    return with_string[: match.start(1)] + _LONG_DIGITS + with_string[match.end(1) :]


def _write_long_float_before_a_long_number(data: bytes, at: int, width: int) -> bytes:
    """State a float of many digits in the number after the named text, and in the one after it.

    The standard library reads the float and refuses the integer, so a reader that searched
    the digits of the document would name the float that it had already read.
    """
    first = _STATED_NUMBER.search(data, at + width)
    if first is None:
        raise AssertionError("the document states no number after the named text")
    second = _STATED_NUMBER.search(data, first.end(1))
    if second is None:
        raise AssertionError("the document states no second number after the named text")
    with_integer = data[: second.start(1)] + _LONG_DIGITS + data[second.end(1) :]
    return with_integer[: first.start(1)] + b"0." + _LONG_DIGITS + with_integer[first.end(1) :]


def _write_bare_ampersand(data: bytes, at: int, width: int) -> bytes:
    return _build_inserted(data, at + width, b" & ")


def _build_inserted(data: bytes, at: int, fault: bytes) -> bytes:
    return data[:at] + fault + data[at:]


def _write_mismatched_tag(data: bytes, at: int, width: int) -> bytes:
    """Close an element the document never opened, just after the named text."""
    return _build_inserted(data, at + width, b"</never_opened>")


def _write_unclosed_record(data: bytes, at: int, width: int) -> bytes:
    """Take out the end tag of the record that holds the named text, so it never closes.

    A parser finds such a fault at the end tag of the root, a whole document after the
    record, which is the case a reader has the least to go on.
    """
    name = _build_record_name(data, at)
    start = data.find(b"</" + name + b">", at + width)
    if start == -1:
        raise AssertionError(f"the record <{name.decode()}> states no end tag to take out")
    return data[:start] + data[start + len(name) + 3 :]


def _build_record_name(data: bytes, at: int) -> bytes:
    """The name of the record that holds the field that holds the named text.

    The walk goes back over the markup. An end tag before the field belongs to a field
    before it, so it takes the start tag that comes before it as well. A self-closing tag
    opens and closes at once, so it holds the text of no field and closes no element of the
    walk. What is left is the field that holds the text, and then the record that holds the
    field.
    """
    found: list[bytes] = []
    pending = 0
    cursor = at
    while len(found) < _FIELD_AND_RECORD and (cursor := data.rfind(b"<", 0, cursor)) != -1:
        if data[cursor + 1 : cursor + 2] == b"/":
            pending += 1
        elif _is_self_closing(data, cursor):
            continue
        elif pending > 0:
            pending -= 1
        else:
            found.append(_build_element_name(data, cursor))
    if len(found) < _FIELD_AND_RECORD:
        raise AssertionError("the named text sits in no record of the document")
    return found[-1]


def _is_self_closing(data: bytes, at: int) -> bool:
    """Whether the tag at ``at`` opens and closes at once, so it encloses nothing."""
    end = data.index(b">", at)
    return data[end - 1 : end] == b"/"


def _build_element_name(data: bytes, at: int) -> bytes:
    """The name the start tag at ``at`` states, without its attributes."""
    name = data[at + 1 : data.index(b">", at)]
    return name.split(b" ")[0].rstrip(b"/")


def _write_ragged_row(data: bytes, at: int, width: int) -> bytes:
    """Add two fields to the end of the line that holds the named text.

    The fields go before the first byte of the line end, whether the line ends with a
    carriage return, a newline or both, which otherwise lands in the middle of the line and
    states a fault of its own.
    """
    found = [place for byte in (b"\n", b"\r") if (place := data.find(byte, at)) != -1]
    end = min(found) if found else len(data)
    return data[:end] + b",91.0,92.0" + data[end:]


_WIDE_FAULTS = {
    WideFault.LONE_SURROGATE: _LONE_SURROGATE,
    WideFault.REPLACEMENT_CHARACTER: _REPLACEMENT_CHARACTER,
}


# One entity declaration of a document, whose name states a character outside ASCII, and
# the reference that reads its value.
_ENTITY_DECLARATION = '<!ENTITY caf\u00e9 "Beta">'.encode()
_ENTITY_REFERENCE = "&caf\u00e9;".encode()

# A comment of the internal subset, which states a ] and a > of its own.
_COMMENT_IN_SUBSET = b"<!-- ] a note > -->"

# An entity whose value states the opener of a comment, which closes nowhere in the file.
_COMMENT_OPENER_ENTITY = b'<!ENTITY note "<!--">'


def _build_declared(data: bytes, at: int, subset: bytes, reference: bytes) -> bytes:
    """Put ``reference`` at ``at``, and a declaration holding ``subset`` before the root."""
    with_reference = _build_inserted(data, at, reference)
    root = with_reference.index(b"<", with_reference.index(b"?>") + 2)
    declaration = b"<!DOCTYPE MasterDataSet [" + subset + b"]>\n"
    return _build_inserted(with_reference, root, declaration)


def _write_declared_entity(data: bytes, at: int, width: int) -> bytes:
    """Declare an entity whose name states a character outside ASCII, and read it."""
    return _build_declared(data, at + width, _ENTITY_DECLARATION, _ENTITY_REFERENCE)


def _write_commented_subset(data: bytes, at: int, width: int) -> bytes:
    """Declare that entity after a comment that states the close of the subset."""
    return _build_declared(
        data, at + width, _COMMENT_IN_SUBSET + _ENTITY_DECLARATION, _ENTITY_REFERENCE
    )


def _write_commented_entity_value(data: bytes, at: int, width: int) -> bytes:
    """Declare an entity whose value states the opener of a comment, and put a bare & in a name."""
    return _build_declared(data, at + width, _COMMENT_OPENER_ENTITY, b" & ")


def _write_undeclared_entity(data: bytes, at: int, width: int) -> bytes:
    """Put a reference such as "&nbsp;" after the named text, which no declaration states.

    A parser refuses the whole record over such a reference, so the repair escapes it and
    the name reads as the text that the file holds.
    """
    return _build_inserted(data, at + width, b"&nbsp;")


def _write_misspelt_field_end(data: bytes, at: int, width: int) -> bytes:
    """Take one character out of the name of the end tag that closes the field.

    A real export writes such a tag where a name was cut short, and a parser stops at it.
    The reader must still end the record at the record's own end tag.
    """
    start = data.index(b"</", at + width)
    end = data.index(b">", start)
    return data[: end - 1] + data[end:]


def _write_nested_field(data: bytes, at: int, width: int) -> bytes:
    """Break the end tag of a field, then put an element of its own inside the record.

    The element sits one level deeper than a field, which proves that the record broke. A
    reader that starts again at the field itself reads that field as a record of its own.
    """
    start = data.index(b"</", at + width)
    end = data.index(b">", start)
    broken = data[: end - 1] + data[end:]
    return broken[:end] + b"<nested><deeper/></nested>" + broken[end:]


def _write_blank_value(data: bytes, at: int, width: int) -> bytes:
    """Empty the value element that holds the named text.

    The element states no number and its name still reaches the row of the table, which an
    element that the record leaves out does not.
    """
    start = data.rfind(b"<value>", 0, at)
    if start == -1:
        raise AssertionError("the named text sits in no value element")
    end = data.index(b"</value>", at) + len(b"</value>")
    return data[:start] + b"<value />" + data[end:]


def _write_broken_record_without_an_end_tag(data: bytes, at: int, width: int) -> bytes:
    """Put an element deeper than a field in the record of the named text, and take its end tag out.

    The record states no end of its own, so the walk reads on to the end tag of the root and
    every record after the broken one sits one level inside it.
    """
    name = _build_record_name(data, at)
    start = data.find(b"</" + name + b">", at + width)
    if start == -1:
        raise AssertionError(f"the record <{name.decode()}> states no end tag to take out")
    return data[:start] + b"<nested><deeper/></nested>" + data[start + len(name) + 3 :]


def _write_broken_self_closing_record(data: bytes, at: int, width: int) -> bytes:
    """Put a self-closing record whose tag states no value after the record of the text."""
    name = _build_record_name(data, at)
    end = data.index(b"</" + name + b">", at + width) + len(name) + 3
    return _build_inserted(data, end, b"<t_broken attribute=/>")


def _write_element_after_the_root(data: bytes, at: int, width: int) -> bytes:
    """Put one more element after the end tag of the root, which no document holds."""
    return data.rstrip() + b"\n<t_object><name>Outside</name></t_object>\n"


def _write_ampersand_before_a_doctype(data: bytes, at: int, width: int) -> bytes:
    """Put a comment that holds a bare & before a document type declaration of its own.

    A reader that starts its scan of the literals at the end of the declaration reads no
    span before it, and then repairs the & of the comment that no parser objects to.
    """
    start = data.index(b"<", data.index(b"?>") + 2)
    prologue = b"<!-- Gas & Oil -->\n<!DOCTYPE MasterDataSet>\n"
    return _build_inserted(data, start, prologue)


def _write_doctype_in_a_comment(data: bytes, at: int, width: int) -> bytes:
    """Put a comment that states the text of a document type declaration before the root.

    A reader that reads the bytes rather than the markup takes such a comment for a
    declaration, and then leaves every & of the document as it stands.
    """
    start = data.index(b"<", data.index(b"?>") + 2)
    return _build_inserted(data, start, b"<!-- <!DOCTYPE MasterDataSet> -->\n")


_WRITERS = {
    FileFault.CONTROL_CHARACTER: _write_control_character,
    FileFault.INVALID_UTF8_BYTE: _write_invalid_utf8_byte,
    FileFault.RAW_TAB: _write_raw_tab,
    FileFault.BARE_QUOTE: _write_bare_quote,
    FileFault.QUOTED_LINE_END: _write_quoted_line_end,
    FileFault.BARE_AMPERSAND: _write_bare_ampersand,
    FileFault.MISMATCHED_TAG: _write_mismatched_tag,
    FileFault.UNCLOSED_RECORD: _write_unclosed_record,
    FileFault.RAGGED_ROW: _write_ragged_row,
    FileFault.TRUNCATED_SEQUENCE: _write_truncated_sequence,
    FileFault.MISSPELT_FIELD_END: _write_misspelt_field_end,
    FileFault.NESTED_FIELD: _write_nested_field,
    FileFault.BROKEN_SELF_CLOSING_RECORD: _write_broken_self_closing_record,
    FileFault.ELEMENT_AFTER_THE_ROOT: _write_element_after_the_root,
    FileFault.DOCTYPE_IN_A_COMMENT: _write_doctype_in_a_comment,
    FileFault.AMPERSAND_BEFORE_A_DOCTYPE: _write_ampersand_before_a_doctype,
    FileFault.BLANK_VALUE: _write_blank_value,
    FileFault.BROKEN_RECORD_WITHOUT_AN_END_TAG: _write_broken_record_without_an_end_tag,
    FileFault.UNDECLARED_ENTITY: _write_undeclared_entity,
    FileFault.DECLARED_ENTITY: _write_declared_entity,
    FileFault.COMMENTED_SUBSET: _write_commented_subset,
    FileFault.COMMENTED_ENTITY_VALUE: _write_commented_entity_value,
    FileFault.QUOTED_CARRIAGE_RETURN: _write_quoted_carriage_return,
    FileFault.UNCLOSED_QUOTE: _write_unclosed_quote,
    FileFault.DOUBLED_QUOTE: _write_doubled_quote,
    FileFault.LONG_NUMBERS: _write_long_numbers,
    FileFault.LONG_FLOAT_BEFORE_A_LONG_NUMBER: _write_long_float_before_a_long_number,
}
