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
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a control character inside "Grid"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "Grid Node"
    And the file "validation-report.md" contains "the control character U+001B is one the rules of the format forbid, so a space stands in its place"
    And the file "validation-report.md" contains "| WARNING | t_ table row | inputs/model.xml | line "
    And the log contains "recorded 1 input problem in validation-report.md"

  Scenario: the report names the place of a fault and never quotes the line that holds it
    Given a Plexos model
    And the model contains generator "Turbine" with "node=SecretNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a control character inside "Secret"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "validation-report.md" contains "U+001B"
    And the file "validation-report.md" contains ", column "
    And the file "validation-report.md" does not contain "SecretNode"

  Scenario: a byte of cp1252 under a UTF-8 declaration reads as the character its author typed
    Given a Plexos model
    And the model contains generator "Turbine" with "node=CafNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a byte of cp1252 inside "Caf"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "CaféNode"
    And the file "validation-report.md" contains "the byte 0xE9 starts no valid UTF-8 sequence, so it is read as cp1252 instead"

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
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "CoalUnit" with "node=GridNode, fuel=Coal, Max Capacity=800, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a mismatched tag inside "CoalUnit"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" generator "Turbine" has bus "GridNode"
    And the PyPSA network "outputs/network.nc" has no generator "CoalUnit"
    And the file "validation-report.md" contains "the XML is not well formed here (mismatched tag)"
    And the file "validation-report.md" contains "is left out"

  Scenario: a document that stops in the middle of a record keeps every record before it
    Given a Plexos model
    And the model contains generator "Turbine" with "node=GridNode, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" stops inside "Natural Gas"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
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
