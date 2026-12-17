@slow @fork_unsafe
Feature: a fault in the bytes of a Sienna document never stops the translation silently
  The JSON reader repairs the faults that belong to the bytes of a document, such as a
  control character or a byte of cp1252, and records each one as a WARNING finding in
  `validation-report.md`. A JSON document states no record boundary that a reader can start
  again on, so a fault in the structure costs the whole document. The reader then names the
  file, the line, the column and the character that sits there, which is what a user who
  cannot share the document needs.

  Scenario: a control character in a name is repaired and the translation completes
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system is saved as "inputs/system.json"
    And the file "inputs/system.json" holds a control character inside "node"
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" bus "node _a" attribute "v_nom" is 380.0
    And the file "validation-report.md" contains "| WARNING | document | inputs/system.json | line "
    And the file "validation-report.md" names the place of the byte 0x1B in "inputs/system.json"
    And the file "validation-report.md" contains "the control character U+001B is one the rules of the format forbid, so a space stands in its place"

  Scenario: a byte of cp1252 in a name is read as the character its author typed
    Given a Sienna system
    And the system contains a bus "Caf_bus"
    And the system is saved as "inputs/system.json"
    And the file "inputs/system.json" holds a byte of cp1252 inside "Caf"
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" bus "Café_bus" attribute "v_nom" is 380.0
    And the file "validation-report.md" contains "the byte 0xE9 starts no valid UTF-8 sequence"

  Scenario: a raw tab inside a name costs no value, because JSON forbids only the escape
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system is saved as "inputs/system.json"
    And the file "inputs/system.json" holds a raw tab inside "node"
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" has a bus whose name holds the byte 0x09
    And the PyPSA network "outputs/network.nc" has no bus "node_a"
    And the file "validation-report.md" contains "a control character sits inside a string, which the rules of JSON forbid, so it is read as the character itself"
    And the file "validation-report.md" names the place of the byte 0x09 in "inputs/system.json"

  Scenario: a document that stops part way names where the value it cannot read starts
    The standard library names the quote that opens the string, which is the last place in
    the document that still read, and not the end of the file.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system is saved as "inputs/system.json"
    And the file "inputs/system.json" stops inside "node_a"
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the printed output contains "inputs/system.json states no JSON at line 8, column 16"
    And the printed output contains "Unterminated string starting at"
    And the printed output contains "The character there is U+0022"

  Scenario: a number of more digits than the reader reads is named where it sits
    The standard library states no place for such a number, so the reader finds it. A string
    of the document can state as many digits, and the reader read every string of it, so the
    place must be the place of the number itself.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system is saved as "inputs/system.json"
    And the file "inputs/system.json" holds a string of many digits before a number of as many digits inside "node_a"
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the printed output contains "inputs/system.json states no JSON at line 9, column 18"
    And the printed output contains "Exceeds the limit"

  Scenario: a companion that holds the bytes of no store names the file the run read
    An InfraStore companion holds an index that points all over the file, so one fault
    costs the whole file. The reader names the companion of the document and not the
    scratch file that the run copied it to.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a PowerLoad "load_1" on bus "node_a" with max_active_power 200.0
    And the PowerLoad "load_1" has a max_active_power series 0.5 1.0
    And the system is saved as "inputs/system.json"
    And the file "inputs/system_time_series_storage.h5" holds the bytes of no container
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the printed output contains "system_time_series_storage.h5 did not read as a SiennaSchemas InfraStore companion"

  Scenario: a float of as many digits as the number the reader refuses is not the place
    The limit of the standard library holds for an integer alone, so a float states as many
    digits of its fraction as it likes and the place must be the integer that follows it.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system is saved as "inputs/system.json"
    And the file "inputs/system.json" holds a float of many digits before a number of as many digits inside "node_a"
    When I run translate against "inputs/system.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the printed output contains "inputs/system.json states no JSON at line 12, column 24"
    And the printed output contains "Exceeds the limit"
