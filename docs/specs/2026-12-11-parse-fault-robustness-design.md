# A fault in the bytes of an input never ends a translation

2026-12-11. This spec covers every source of tz-oss-interop. It does not replace an earlier
spec.

## What is wrong today

A user ran `plexos-to-pypsa` over a PLEXOS export that holds one character the XML rules
forbid. The run printed one line and stopped:

```
headless: translate failed: not well-formed (invalid token): line 165432, column 23
```

The whole model was lost for one character. The message has three faults of its own:

- it names no file, so a user with an XML and a set of CSV data files cannot tell which
  file holds the fault;
- it shows no character, so a user cannot see what to correct;
- four different causes give the same words. A control character, a NUL, a byte that is no
  valid UTF-8 and a bare `&` all read as `not well-formed (invalid token)`.

The source reads the XML in one call, `ET.parse(xml_file)`. The call is all or nothing.

The same shape of fault is in three more places:

- A ragged row of a PLEXOS data file gives `ComputeError: found more fields than defined in
  'Schema'`. Polars names neither the file nor the line, and the scan is lazy, so the error
  comes out of a later step or sink.
- `stage_tz_osemosys_json` turns one invalid field of one component into a `UserInputError`
  over the whole model.
- `plexos_scenarios` calls `float(row[VALUE])` on a Scenario Read Order, so a blank value
  ends the staging run.

`CLAUDE.md` already states the rule that all four break: a model's data never stops a
translation.

## What this spec changes

A source raises for three things only: a file that is absent, params that are wrong, and a
bug in our code. The bytes of a model never raise. A reader repairs what the rules of the
format let it repair, skips the smallest unit it cannot, records each fault, and carries on.

### 1. Faults travel as validation findings, and `validate` is the diagnostic command

No new flag and no new command. `validate` loads the source and writes a report of
everything on `State.validation_errors`, so a fault that the reader records appears in two
places at once: in `validate`, whose whole job is to report, and in `translate`, which
carries on.

A fault fills the columns of the report that exists today:

| Severity | Component | Name | Attribute | Value | Message | Validator |
| --- | --- | --- | --- | --- | --- | --- |
| WARNING | t_object | model.xml | line 165432, column 23 | U+001B | the control character U+001B, which XML 1.0 forbids, is replaced with a space | stage_plexos_xml |

Every fault is a WARNING. A fault never becomes CRITICAL, whatever the count, because a
CRITICAL finding stops a translate run and this spec exists to stop that.

The console gets one warning for each file. It names three faults and counts the rest.

A reader never writes the text of the line that holds the fault. That line holds the names
of the objects of a model, which is the data a user may not share. The record kind and its
id locate the fault, and the character itself says what to correct.

### 2. The translate summary states the loss

The summary line names the duration and the files written and nothing else, so a run that
repaired 4,000 characters and lost 300 records reads as a clean success. The summary gains
one phrase that names the count of findings and the report that holds them:

```
translated plexos-to-pypsa in 2 minutes; wrote outputs/network.nc (14.2 MiB);
recorded 4012 input problems in validation-report.md
```

### 3. One recorder, four readers

`ParseFaults` is the recorder, a sibling of `DroppedRecords`. It takes the node name and
the file. It builds the finding, caps the console warning, and counts the faults so the
summary can state them. Every reader below records through it, so a fault reads the same
whatever the format.

**Text repair** is the first tier, and it serves both XML and JSON. It corrects the faults
that are a property of the bytes and not of the structure:

- a character that XML 1.0 forbids becomes a space;
- a byte that is no valid UTF-8 sequence is read as cp1252, which is the encoding a PLEXOS
  export states as UTF-8 and writes as cp1252. A byte that cp1252 does not map becomes
  U+FFFD.

No record is lost in this tier. Measured on a 52 MB XML of 400,000 records, the pass costs
0.29 s against a parse of 3.5 s.

**The XML reader** adds the one repair that is particular to XML, an `&` that starts no
entity reference, which becomes `&amp;`. It then streams the records through expat. A fault
the repairs do not cover, such as a mismatched tag, an unclosed tag or a truncated file, is
structural. There the reader skips to the end of the record it was inside, starts a new
parser at the next record, and carries on. It loses that one record and names it. A
truncated file keeps every record before the cut.

Streaming through expat replaces `ET.parse`, which also halves the memory: 188 MB against
366 MB on the same file. 2,000 corrupt bytes inside markup cost 0.6 s and lose 0.1% of
records.

**The CSV reader** scans with `truncate_ragged_lines`, and counts the fields of each line
during the copy to scratch that the source already makes. So the finding names the file and
the lines that Polars will not.

**The JSON reader** runs the text repair, then parses. It does not read a broken JSON
document in part: a half-read object gives a model that silently misses whole component
types, which is worse than stopping. A JSON document that will not parse after the repair
raises, and the message names the file, the line, the column and the character. That is the
one case this spec leaves as a stop, and `CLAUDE.md` already allows it: a file that will not
parse is not model data.

The per-record half of JSON is already right for the Sienna document, which keeps the rows
the SDK accepts and lists the rest. `stage_tz_osemosys_json` moves to the same pattern.

A netCDF or an HDF5 file holds no record boundary a reader can resynchronise on, so a
corrupt one still raises. The message names the file.

### 4. A lint keeps it true

Robustness everywhere only holds if the next source cannot break it. `interop-lint-plugin-parsing`
fails a module under a plugin `sources/` directory that calls an all-or-nothing reader
directly: anything from `xml.etree`, `json.load`, `json.loads`, `pl.read_csv`, `pl.scan_csv`
or `pl.read_excel`. The shared readers are the only modules that may call them. A downstream
project runs the same lint over its own `plugins/`.

### 5. One new verb

`repair_` joins the verb table: the same bytes, with each fault that the rules of the format
name corrected, and one record for each. There is no absent case. Do not use it for a value,
which is `normalise_`.

`normalise_` is the verb this change rejected. It is the canonical form of one value and it
raises, so it says the opposite of what this tier does.

## How a test proves it

A corrupt input is a fixture, not a mock. `interop-testing` gains the Given steps that
corrupt a built model: a control character in an object name, a byte of cp1252, an `&` that
starts no entity reference, a mismatched tag, a truncated file, and a ragged row of a data
file.

Each scenario asserts the same three things:

1. the translation finishes and writes its output;
2. the output holds the components the fault did not touch;
3. the validation report names the fault, with its line, its column and its character.

The scenarios drive a real compute, so each feature carries `@slow @fork_unsafe`.

## What this spec leaves undone

- A corrupt netCDF or HDF5 file still raises. Only the message improves.
- A JSON document that will not parse after the repair still raises.
- The repair of an `&` is particular to XML. JSON has no such repair, because a `\` that
  escapes nothing is as likely to be a value as a fault.
- A fault inside a value, such as a number written as `1.2.3`, is not a parse fault. The
  readers of the formats already drop such a row, and this spec does not change them.
