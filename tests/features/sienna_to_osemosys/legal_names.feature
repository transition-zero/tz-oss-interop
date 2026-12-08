@slow @fork_unsafe
Feature: sienna-to-osemosys-csv writes a name that GNU MathProg can read
  A symbolic name of a GNU MathProg datafile holds letters, digits and underscores, and it
  ends at any other character. A Sienna component keeps whatever name its own model gave it,
  so a technology called `GAS 1/A` would reach `glpsol` as `GAS` and the datafile would stop
  there.

  Each member of the written model takes an underscore in place of each character that a name
  cannot hold. A member that another member already named takes a number after it, so two
  Sienna components never become one technology.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: a name that holds a slash and a space reaches the model with underscores
    Given the system contains a ThermalStandard "GAS 1/A" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE    |
      | GAS_1_A  |
    And the log contains "member name(s) hold a character that GNU MathProg cannot read"
    And the file "decisions.md" contains "the name that GNU MathProg can read"

  Scenario: two names that reach one legal name keep two technologies
    Given the system contains a ThermalStandard "GAS_1" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a ThermalStandard "GAS/1" on bus "R1/electricity" with base_power 50 rating 50 active_power_min 0 active_power_max 50 marginal_cost 30 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE   |
      | GAS_1   |
      | GAS_1_2 |
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS_1      | 2020 | 100   |
      | R1     | GAS_1_2    | 2020 | 50    |

  Scenario: a renamed technology keeps its new name in every table that names it
    The rename runs over the sets and the parameter tables together, so the flows of a
    technology name it as the set names it.
    Given the system contains a ThermalStandard "GAS/1" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS_1      | electricity | 1                 | 2020 | 1     |

  Scenario: two numeric names that one double holds keep two technologies
    GNU MathProg reads a name of digits alone as a double, so `001` and `1` are two Sienna
    names and one member of the written model. One of the two takes a number after it, even
    though GNU MathProg can read both names as they stand.
    Given the system contains a ThermalStandard "1" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a ThermalStandard "001" on bus "R1/electricity" with base_power 50 rating 50 active_power_min 0 active_power_max 50 marginal_cost 30 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE |
      | 001   |
      | 1_2   |
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | 001        | 2020 | 50    |
      | R1     | 1_2        | 2020 | 100   |
    And the log contains "member name(s) state a number that another member of the same set states too"

  Scenario: a name of more than 100 characters loses its tail
    GNU MathProg reads a name of 100 characters and refuses a longer one, so the leg writes the
    first 100 characters of a longer name.
    Given the system contains a ThermalStandard "GENERATORAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE |
      | GENERATORAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA |
    And the log contains "member name(s) hold more than 100 characters"

  Scenario: a name that states a number above the largest double takes an underscore
    GNU MathProg reads a name of digits alone as a double and refuses a number that no double
    holds, so such a name takes an underscore before it and reads as a name.
    Given the system contains a ThermalStandard "1e309" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE  |
      | _1e309 |
    And the log contains "member name(s) state a number above the largest double"
