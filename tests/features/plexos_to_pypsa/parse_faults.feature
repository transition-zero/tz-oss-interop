@slow @fork_unsafe
Feature: a fault in the bytes of a PLEXOS XML never ends the translation
  A PLEXOS export is written by a model tool and read by no parser until this one, so a
  real input holds characters that the XML rules forbid. A reader that builds a tree loses
  the whole model to one of them.

  So the source repairs every fault that belongs to the bytes, which costs no record: a
  control character, a byte that starts no valid UTF-8 sequence, and an ampersand that
  starts no entity reference. Where a fault is structural instead, such as a tag that
  closes an element the document never opened, the source leaves out that one record and
  carries on with the next one.

  Every fault reaches the validation report, naming the file, the place and the character,
  so a user who cannot share the model can still see what to correct. The report never
  quotes the line itself, because that line holds the names of the objects of the model.

  Each scenario below states the same one-generator model, with one thing wrong. A fault
  goes in just after the text the step names, so a fault inside "Grid" of a node called
  "GridNode" repairs to a bus called "Grid Node".

  Scenario: a control character in a name is repaired, and the translation completes
    The model states a fuel price, so the parse fault is the one finding that the run holds.
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a control character inside "Grid"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "Grid Node"
    And the file "validation-report.md" contains "the control character U+001B is one the rules of the format forbid, so a space stands in its place"
    And the file "validation-report.md" contains "| WARNING | record | inputs/model.xml | line "
    And the log contains "recorded 1 input problem in validation-report.md"

  Scenario: the report names the place of a fault and never quotes the line that holds it
    The fault goes in after the whole name, so the name still reads "SecretNode" in the
    input. A report that quoted the line would hold it.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=SecretNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a control character inside "SecretNode"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "validation-report.md" contains "U+001B"
    And the file "validation-report.md" names the place of the byte 0x1B in "inputs/model.xml"
    And the file "validation-report.md" does not contain "SecretNode"
    And the file "validation-report.md" does not contain "Turbine"

  Scenario: a sequence that stops half way moves every column after it by one
    The repair pass reads each byte of such a sequence on its own and writes the character
    that cp1252 states for it, so the two bytes state two characters and the control
    character after them sits one column further on than a decoder would say.
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a UTF-8 sequence that stops half way inside "Turbine"
    And the file "inputs/model.xml" holds a control character inside "Heat Rate"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the file "validation-report.md" names the place of the byte 0x1B in "inputs/model.xml"

  Scenario: validate alone reports every fault, so a user who cannot share the model can act
    A user asked to send the model sends the report instead, and validate writes it
    without translating anything. The model holds two faults, so the report proves that it
    names each one and not the first alone.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a control character inside "Grid"
    And the file "inputs/model.xml" holds a byte of cp1252 inside "Turbine"
    When I run validate against "inputs/model.xml" pipeline "plexos-to-pypsa"
    Then the file "validation-report.md" contains "| WARNING | record | inputs/model.xml | line " 2 times
    And the file "validation-report.md" contains "the control character U+001B is one the rules of the format forbid"
    And the file "validation-report.md" contains "the byte 0xE9 starts no valid UTF-8 sequence"

  Scenario: a byte of cp1252 under a UTF-8 declaration reads as the character its author typed
    Given a Plexos model
    And the model contains generator "Turbine" with "node=CafNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a byte of cp1252 inside "Caf"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "CaféNode"
    And the file "validation-report.md" contains "the byte 0xE9 starts no valid UTF-8 sequence, so it is read as cp1252 instead"

  Scenario: a model that declares a narrow encoding but UTF-8 translates, and the report says so
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" declares the encoding "ISO-8859-1"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "the declaration states the encoding ISO-8859-1, and this reader reads UTF-8"

  Scenario: a model written as UTF-16 translates, and only the unit that did not read is a fault
    A Windows model tool writes an export as UTF-16, and such a file holds a replacement
    character of its own where an earlier tool already lost a character. That one is no
    fault of this file, so the report names the lone surrogate alone.
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" is written as UTF-16
    And the file "inputs/model.xml" holds a replacement character of its own inside "Turbine", as UTF-16
    And the file "inputs/model.xml" holds a unit that UTF-16 forbids inside "Grid", as UTF-16
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "the unit here is one that utf-16-le forbids"
    And the log contains "recorded 1 input problem in validation-report.md"

  Scenario: a data file whose header holds a NUL keeps its own bytes
    Two NUL bytes at the start of a narrow file state the NUL places of a UTF-16 file, and
    a reader that read this file as UTF-16 would read its commas and its line ends as text
    and report no fault at all. The report names the two bytes that the file really holds.
    Given a Plexos model
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "100, 150, 200"
    And the model contains generator "Solar1" with "node=GridNode, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/profiles/solar.csv" starts with the NUL bytes of a wide encoding
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "the control character U+0000 is one the rules of the format forbid" 2 times
    And the file "validation-report.md" does not contain "utf-16-le"

  Scenario: a short data file of single characters keeps its own bytes
    A narrow file of one character fields states the NUL places of a UTF-16 file, and a file
    this short states one whole window of four bytes alone. The report names the bytes that
    the file really holds.
    Given a Plexos model
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "100, 150, 200"
    And the model contains generator "Solar1" with "node=GridNode, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/profiles/solar.csv" holds a few single characters with the NUL places of a wide encoding
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "the control character U+0000 is one the rules of the format forbid" 2 times
    And the file "validation-report.md" does not contain "utf-16-le"

  Scenario: an ampersand that starts no entity reference reads as an ampersand
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GasOil, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an unescaped ampersand inside "Gas"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "Gas & Oil"
    And the file "validation-report.md" contains "the & starts no entity reference"

  Scenario: a mismatched tag costs one record, and the rest of the model translates
    The broken record is the second of three, so the model proves both halves: the record
    before the fault survives, and so does the record after it.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model contains generator "WindFarm" with "node=GridNode, fuel=Natural Gas, Max Capacity=400, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a mismatched tag inside "CoalUnit"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" has 2 generators
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" generator "WindFarm" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" has no generator "CoalUnit"
    And the file "validation-report.md" contains "the XML is not well formed here (mismatched tag)"
    And the file "validation-report.md" contains "is left out"

  Scenario: a record that states no end tag costs that one record
    A parser finds this fault at the end tag of the root, a whole document after the
    record that holds it, so the reader names the record and not that end tag.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model contains generator "WindFarm" with "node=GridNode, fuel=Natural Gas, Max Capacity=400, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a record that never closes inside "CoalUnit"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 generators
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" generator "WindFarm" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" has no generator "CoalUnit"
    And the file "validation-report.md" contains "states no end tag before the next one starts"

  Scenario: a fault before the root element costs no record at all
    The declaration must start the file, so a blank line before it is a fault with no
    record to name. A reader that started again at the root would read every record one
    level too deep and give back none of them.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" starts with a blank line
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the file "validation-report.md" contains "XML or text declaration not at start of entity"

  Scenario: a document that stops in the middle of a record keeps every record before it
    The file stops inside the Max Capacity of the generator, which a PLEXOS export writes
    after every object and every membership, so the node and the bus it becomes survive.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" stops inside "250"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" has 0 generators
    And the file "validation-report.md" contains "the document stops here"

  Scenario: a row of a data file that states too many fields costs its own fields alone
    Given a Plexos model
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "100, 150, 200"
    And the model contains generator "Solar1" with "node=GridNode, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/profiles/solar.csv" holds a row of too many fields inside "150"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Solar1" has a p_max_pu time series 0.5 0.75 1.0
    And the file "validation-report.md" contains "| WARNING | row | profiles/solar.csv | line 3 |"
    And the file "validation-report.md" contains "the row states more fields than the header of the file names"

  Scenario: a field of a data file holding a quote the rules forbid costs that field alone
    Polars refuses a whole file over one such field, and it refuses it from inside a later
    step, so the rows of the other generators would be lost with it. The quote sits in the
    middle row, so the row before it and the row after it both prove that they survive.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind2" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind3" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
      | Wind2 | 2026 | 1     | 1   | 90    |
      | Wind3 | 2026 | 1     | 1   | 70    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And generator "Wind2" has property "Max Capacity" from data file "Capacities"
    And generator "Wind3" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/Gen_MaxCapacity.csv" holds a field holding a bare quote inside "Wind2"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind1" attribute "p_nom" is 80
    And the PyPSA network "outputs/network.nc" generator "Wind3" attribute "p_nom" is 70
    And the file "validation-report.md" contains "a field holds a quote where the rules of the format allow none"
    And the file "validation-report.md" contains "| WARNING | row | Gen_MaxCapacity.csv | line 3 |"
    And the log contains "Gen_MaxCapacity.csv has no row for 1 object(s) that read it"

  Scenario: a data file whose lines end with a carriage return alone gives every row
    Polars reads no line end in such a byte, so the whole file would state one row and the
    translation would lose every value in it, with nothing in the report to say so.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/Gen_MaxCapacity.csv" ends its lines with a carriage return alone
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind1" attribute "p_nom" is 80
    And the file "validation-report.md" contains "the row ends with a carriage return alone" 1 times
    And the file "validation-report.md" contains "| WARNING | row | Gen_MaxCapacity.csv | line 1 |"

  Scenario: a row that no line closes costs its own rows and not the whole file
    One line opens a field, the next line closes it and opens a field of its own, and no
    line closes that one. A repair of the opening line alone leaves the second quote open,
    and Polars then refuses the whole file from inside the step that collects it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind3" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
      | Wind3 | 2026 | 1     | 1   | 70    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And generator "Wind3" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And a file "inputs/Gen_MaxCapacity.csv" containing the lines:
      | line |
      | NAME,YEAR,MONTH,DAY,VALUE |
      | "Wind1,2026,1,1,80 |
      | Wind2",2026,1,1,90," |
      | Wind3,2026,1,1,70 |
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind3" attribute "p_nom" is 70
    And the file "validation-report.md" contains "a quote opens a field that no line of the file closes"

  Scenario: a byte order mark before a quoted header keeps the names of the columns
    The mark belongs to the file and not to the first field, so a reader that read the
    quote after it as a fault would rename the column that names the objects.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And a file "inputs/Gen_MaxCapacity.csv" containing the lines:
      | line |
      | "NAME","YEAR","MONTH","DAY","VALUE" |
      | Wind1,2026,1,1,80 |
    And the file "inputs/Gen_MaxCapacity.csv" starts with a byte order mark
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind1" attribute "p_nom" is 80
    And the file "validation-report.md" does not contain "allow none"

  Scenario: a field that holds a line end inside its quotes is one row, and no fault
    The rules of the format allow such a field, so a reader that read the quote as a fault
    of its line would report a fault the file does not hold.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind2" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind3" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
      | Wind2 | 2026 | 1     | 1   | 90    |
      | Wind3 | 2026 | 1     | 1   | 70    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And generator "Wind2" has property "Max Capacity" from data file "Capacities"
    And generator "Wind3" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/Gen_MaxCapacity.csv" holds a field holding a line end inside its quotes inside "Wind2"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind1" attribute "p_nom" is 80
    And the PyPSA network "outputs/network.nc" generator "Wind3" attribute "p_nom" is 70
    And the file "validation-report.md" does not contain "a quote opens a field"
    And the file "validation-report.md" does not contain "allow none"

  Scenario: a data file that states no row leaves out that one profile
    A download that gave nothing leaves the file empty, and Polars refuses a file of no row
    from inside the step that collects it.
    Given a Plexos model
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "100, 150, 200"
    And the model contains generator "Solar1" with "node=GridNode, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/profiles/solar.csv" holds no row
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "the file states no row at all"

  Scenario: a cell of a data file that states no number costs that one cell
    A trace file holds a word where a number belongs, and Polars refuses the whole column
    from inside the step that collects it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2024 | 1     | 1   | 1      | 100   |
      | 2024 | 1     | 1   | 2      | bad   |
      | 2024 | 1     | 1   | 3      | 200   |
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the log contains "cell(s) that state no number"
    And the file "validation-report.md" contains "cell(s) of this file state no number"

  Scenario: one data file that two properties read states its unreadable cells once
    Each property reshapes the file again, so a report written inside that loop would name
    the same file twice and a user would read two faults where the file holds one.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2024 | 1     | 1   | 1      | 100   |
      | 2024 | 1     | 1   | 2      | bad   |
      | 2024 | 1     | 1   | 3      | 200   |
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=200, Rating=file:SolarProfile, Min Stable Level=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "cell(s) of this file state no number" 1 times

  Scenario: a data file of a header alone is named even where another file fills the series
    Two generators read one property from two files, and one of the files states a header
    alone. A check after the two files are combined would see the rows of the other file and
    name neither.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2024 | 1     | 1   | 1      | 100   |
      | 2024 | 1     | 1   | 2      | 200   |
    And the model contains data file "WindProfile" at "profiles/wind.csv" with rows:
      | Year | Month | Day | Period | Value |
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model contains generator "Wind1" with "node=Grid_Node, category=Wind, Max Capacity=100, Rating=file:WindProfile"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 generators
    And the file "validation-report.md" contains "profiles/wind.csv"
    And the file "validation-report.md" contains "the file yields no row of a series"
    And the log contains "profiles/wind.csv yields no series for: Wind1"

  Scenario: a cell of a data file that states NaN costs that one cell
    A cast reads NaN as a float, so the cell reaches the series as a number that no sum of
    the series survives unless the source leaves it out.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2024 | 1     | 1   | 1      | 100   |
      | 2024 | 1     | 1   | 2      | NaN   |
      | 2024 | 1     | 1   | 3      | 200   |
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Solar1" has a p_max_pu time series 0.5 1.0
    And the log contains "cell(s) that state no number"
    And the file "validation-report.md" contains "cell(s) of this file state no number"

  Scenario: a byte of cp1252 in a data file reads as the character its author typed
    A trace file comes out of a Windows tool and the XML out of another, so one states
    cp1252 where the other states UTF-8. The CSV holds the name without its last letter,
    and the byte of the fault supplies it, so the repaired name is the generator's own.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Café" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Caf  | 2026 | 1     | 1   | 80    |
    And generator "Café" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/Gen_MaxCapacity.csv" holds a byte of cp1252 inside "Caf"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Café" attribute "p_nom" is 80
    And the file "validation-report.md" contains "the byte 0xE9 starts no valid UTF-8 sequence"
    And the file "validation-report.md" contains "Gen_MaxCapacity.csv"

  Scenario: a Scenario whose Read Order is no number ranks unranked and reaches the report
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains scenario "Blank" with a blank read order
    And the model contains model "Plan" with scenarios "Blank"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" contains "the Read Order is no number, so this scenario ranks unranked"
    And the log contains "scenario(s) state a Read Order that is no number"

  Scenario: a comment of the prologue that states a declaration keeps the repair of an ampersand
    A reader that searched the bytes for a declaration would read such a comment as one,
    leave every & of the document as it stands, and lose each record that holds one.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GasOil, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a comment of the prologue that states a document type declaration inside "Gas"
    And the file "inputs/model.xml" holds a reference to an entity that no declaration states inside "Gas"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "Gas&nbsp;Oil"

  Scenario: an end tag that names no open element costs one record and no field
    The end tag names the field that it meant to close, so a walk that held that field open
    would end the record inside itself and read one of its fields as a record of its own.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model contains generator "WindFarm" with "node=GridNode, fuel=Natural Gas, Max Capacity=400, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an end tag of a field that names no open element inside "CoalUnit"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 generators
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" generator "WindFarm" has bus "GridNode"
    And the file "validation-report.md" contains "the XML is not well formed here (mismatched tag)"
    And the file "validation-report.md" does not contain "the name that starts here"

  Scenario: a record that holds an element deeper than a field costs that one record
    A reader that starts again at the field of a broken record reads that field as a record
    of its own, so the walk reads on to the end tag of the record itself.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model contains generator "WindFarm" with "node=GridNode, fuel=Natural Gas, Max Capacity=400, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an element inside a record whose field end tag names no open element inside "CoalUnit"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 generators
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" generator "WindFarm" has bus "GridNode"
    And the file "validation-report.md" contains "one t_object is left out"
    And the file "validation-report.md" does not contain "the bytes up to the next record are left out"

  Scenario: a self-closing record that states no value is named as the record it is
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a self-closing record whose tag is malformed inside "CoalUnit"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 generators
    And the file "validation-report.md" contains "one t_broken is left out"

  Scenario: an element after the end tag of the root reaches no record of the model
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an element after the end tag of the root inside "CoalUnit"
    And the file "inputs/model.xml" holds a record that never closes inside "10.0"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the file "validation-report.md" contains "the document stops here, and this t_data with everything after it is left out"

  Scenario: a wide model states the count of what a fault cost in the bytes the reader read
    The file states two bytes for each character, and the reader reads it as UTF-8 first,
    so a count of bytes is a count of that text.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model contains generator "WindFarm" with "node=GridNode, fuel=Natural Gas, Max Capacity=400, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a mismatched tag inside "CoalUnit"
    And the file "inputs/model.xml" is written as UTF-16
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 generators
    And the file "validation-report.md" contains "byte(s) of the document read as UTF-8"

  Scenario: an entity whose name states a character outside ASCII reads its value
    The rules of the format allow such a name, so a reader that read an ASCII name alone
    would escape the reference and write the text of it into the name of a component.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an entity that the prologue declares with a name outside ASCII inside "GridNode"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNodeBeta"

  Scenario: an entity declared after a comment of the subset reaches the parser that starts again
    The comment states a ] and a > of its own, so a reader that stopped the declaration at
    the first of them would hand the next parser an entity that no quote closes.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an entity declared after a comment of the subset inside "GridNode"
    And the file "inputs/model.xml" holds a mismatched tag inside "Turbine"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "CoalUnit" has bus "GridNodeBeta"

  Scenario: an entity whose value states the opener of a comment leaves the rest of the document alone
    A reader that read the bytes rather than the markup would take the rest of the file for
    one comment, and then state that the document holds no root element at all.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GasOil, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an entity whose value states the opener of a comment inside "GasOil"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GasOil & "

  Scenario: a line inside a field that no line closes takes the fault of its own quote
    The quote of such a line sits where the rules of the format allow none, because the line
    is a row of its own once no line closes the field that swallowed it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind2" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind3" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
      | Wind2 | 2026 | 1     | 1   | 90    |
      | Wind3 | 2026 | 1     | 1   | 70    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And generator "Wind2" has property "Max Capacity" from data file "Capacities"
    And generator "Wind3" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/Gen_MaxCapacity.csv" holds a quote that opens a field no line closes inside "Wind1"
    And the file "inputs/Gen_MaxCapacity.csv" holds a field holding two quotes the rules forbid inside "Wind2"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind3" attribute "p_nom" is 70
    And the file "validation-report.md" contains "a quote opens a field that no line of the file closes"
    And the file "validation-report.md" contains "| WARNING | row | Gen_MaxCapacity.csv | line 3 |"

  Scenario: a comment that sits before a declaration keeps the ampersand that it states
    The declaration is one span of the literal scan, so a scan that started at its end
    would read no span before it, repair the & of such a comment and record a fault that
    no parser objects to.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a comment that states a bare ampersand before a declaration inside "Turbine"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "validation-report.md" does not contain "the & starts no entity reference"

  Scenario: a record that never closes costs no record of another name after it
    Every record after such a record sits one level inside it, so a reader that took the
    last of them for the start of the broken record's own fields would leave out each
    record between the two. The fault costs the record of the fuel alone, so the generator
    that burns that fuel states no carrier and the other generator keeps its node.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Lignite, Max Capacity=800, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds an element deeper than a field in a record that never closes inside "Lignite"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" generator "Turbine" attribute "p_nom" is 250.0
    And the log contains "1 Generator(s) have a carrier the user mappings file does not name"

  Scenario: a record that never closes costs that record where a self-closing field sits in it
    A self-closing element holds the text of no field, so it names the record of no text that
    follows it.
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a record that never closes inside "0000-000000000005"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the file "validation-report.md" contains "states no end tag before the next one starts"

  Scenario: a field that holds a line end inside its quotes is one row where the text is part of it
    The quote belongs to the field and not to the text that names it, so a quote part way
    through a field would state a fault of the format that the file does not hold.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "GridNode" in region "Grid"
    And the model contains generator "Wind1" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind2" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains generator "Wind3" with "node=GridNode, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Wind1 | 2026 | 1     | 1   | 80    |
      | Wind2 | 2026 | 1     | 1   | 90    |
      | Wind3 | 2026 | 1     | 1   | 70    |
    And generator "Wind1" has property "Max Capacity" from data file "Capacities"
    And generator "Wind2" has property "Max Capacity" from data file "Capacities"
    And generator "Wind3" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/Gen_MaxCapacity.csv" holds a field holding a line end inside its quotes inside "ind2"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Wind1" attribute "p_nom" is 80
    And the PyPSA network "outputs/network.nc" generator "Wind3" attribute "p_nom" is 70
    And the file "validation-report.md" does not contain "a quote opens a field"
    And the file "validation-report.md" does not contain "allow none"
