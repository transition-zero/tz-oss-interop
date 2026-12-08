@slow @fork_unsafe
Feature: sienna-to-osemosys-csv turns each Sienna line into an OSeMOSYS technology
  A Sienna line moves electricity from one bus to another, and OSeMOSYS moves a fuel with a
  technology that takes the fuel of the first bus in and puts the fuel of the second bus out.
  So each line becomes one technology with one operating mode in each direction that it can
  carry power.

  The forward leg stated the loss of the line as the quotient of its two activity ratios, so
  this leg writes the input ratio of the larger direction as 1 and the output ratio of that
  direction as 1 less the loss.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/transmission" in area "R1"
    And the system contains a bus "R1/distribution" in area "R1"
    And the system contains a PowerLoad "distribution" on bus "R1/distribution" with max_active_power 100
    And the PowerLoad "distribution" has a max_active_power series 10 20 30 40

  Scenario: an HVDC line that rates itself on its base power carries megawatts
    SiennaSchemas lets a TwoTerminalGenericHVDCLine state its rating and its flow limits as a
    share of its own base_power. A bound of the written model holds megawatts, so each such
    value is that share times the base power of 100 MW, and not the share itself.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 1 efficiency 0.95
    And the HVDC line "DC" carries 1 MW forward and 1 MW back
    And the HVDC line "DC" states power_units COMPONENT_BASE
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 100   |

  Scenario: an HVDC line gives one technology and one mode in each direction
    The line carries 100 MW each way, so each direction is one mode of the technology and
    `ResidualCapacity` is the megawatts that the larger direction carries.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 0.95
    And the HVDC line "DC" carries 100 MW forward and 100 MW back
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 2 rows
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | transmission | 1                 | 2020 | 1     |
      | R1     | DC         | distribution | 2                 | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | distribution | 1                 | 2020 | 0.95  |
      | R1     | DC         | transmission | 2                 | 2020 | 0.95  |
    And the file "decisions.md" contains "ResidualCapacity"

  Scenario: a line that carries nothing back gives one mode
    A Sienna line states 0 MW back for a line that moves power one way only, so that
    direction is no mode of the technology.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 0.95
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | transmission | 1                 | 2020 | 1     |

  Scenario: the loss of the line is the quotient of its two activity ratios
    The forward leg wrote the loss of the line as 1 less the output ratio over the input
    ratio, so the leg writes the input ratio as 1 and the output ratio as 1 less the loss.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 0.9
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | distribution | 1                 | 2020 | 0.9   |
    And the file "decisions.md" contains "loss"

  Scenario: a line that carries less back than forward scales the mode of the flow back
    OSeMOSYS gives one capacity to the whole technology, so the smaller direction takes the
    share of that capacity that it can carry.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" carries 100 MW forward and 40 MW back
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | transmission | 1                 | 2020 | 1     |
      | R1     | DC         | distribution | 2                 | 2020 | 0.4   |

  Scenario: a line that carries more back than forward scales the mode of the flow forward
    The capacity of the technology is the larger of the two directions, whichever way it
    runs, so the forward direction can take the smaller share.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" carries 40 MW forward and 100 MW back
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | transmission | 1                 | 2020 | 0.4   |
      | R1     | DC         | distribution | 2                 | 2020 | 1     |

  Scenario: the p_max_pu of the record becomes the AvailabilityFactor of the technology
    Sienna holds the capacity of the line and the share of it that the line may use in one
    number, so the leg divides that number by the share of the record.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" has ext p_max_pu 0.5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 200   |
    And the otoole CSV file "outputs/model/csv/AvailabilityFactor.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 0.5   |

  Scenario: a line whose record states a stand-in limit gets no capacity row
    The forward leg gave such a line a rating that never binds, because the source model
    stated none, so the written model states no capacity and OSeMOSYS builds what the flow
    needs at no cost.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the TwoTerminalGenericHVDCLine "DC" has ext "has_stand_in_limit" set to true
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" holds no row
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | transmission | 1                 | 2020 | 1     |
    And the file "decisions.md" contains "never binds"
    And the log contains "state a rating that never binds"

  Scenario: the marginal cost of the record becomes the VariableCost of the mode forward
    OSeMOSYS prices the activity of each mode, and the record states what one megawatt hour
    that the line sends costs.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the TwoTerminalGenericHVDCLine "DC" has ext "marginal_cost" set to 3.5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | 1                 | 2020 | 3.5   |

  Scenario: the p_max_pu series of the record becomes the CapacityFactor of each timeslice
    The companion parquet of the line record states the share of its capacity that the line
    may use in each hour, and OSeMOSYS states that share for each timeslice. GNU MathProg
    refuses a parameter that states some keys of a group and not others, so a line that states
    a share below its whole capacity in one hour states one in every hour.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" has a p_max_pu series 1 1 0.5 1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | DC         | 1         | 2020 | 1     |
      | R1     | DC         | 2         | 2020 | 1     |
      | R1     | DC         | 3         | 2020 | 0.5   |
      | R1     | DC         | 4         | 2020 | 1     |
    And the file "decisions.md" contains "CapacityFactor"

  Scenario: a line whose companion parquet states no hour of the calendar keeps its rating
    A companion parquet that shares no hour with the calendar covers no timeslice at all. The
    leg writes no share from it, so the line carries its whole rating in each timeslice, and
    the report names it as a short series does.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" states a p_max_pu series from "2021-01-01T00:00:00" of 1 1 0.5 1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" holds no row
    And the log contains "line(s) state a share for fewer than the 4 timeslices of the calendar"
    And the file "decisions.md" contains "states an hour of this line for 0 of the 4"

  Scenario: a line whose companion parquet states some hours of the calendar keeps its rating
    A companion parquet that covers two of the four timeslices states no share for the other
    two, and those two would take the default share of 1. The leg writes no share of the line
    at all, so the line carries its whole rating in each timeslice.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" has a p_max_pu series 1 0.5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" holds no row
    And the log contains "line(s) state a share for fewer than the 4 timeslices of the calendar"
    And the file "decisions.md" contains "states an hour of this line for 2 of the 4"

  Scenario: an AC line becomes a technology that carries its rating each way
    A Sienna Line states its rating as a share of its own base power, and it carries that
    rating in each direction.
    Given the system contains a Line "AC" from "R1/transmission" to "R1/distribution" with rating 0.8 r 0.01 x 0.1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 2 rows
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | AC         | 2020 | 80    |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL         | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | AC         | distribution | 1                 | 2020 | 1     |
      | R1     | AC         | transmission | 2                 | 2020 | 1     |

  Scenario: an AC line on another power basis is left out
    The rating of a Line is a share of its base power, so reading the rating of a line on
    another basis as megawatts would write a number nobody meant.
    Given the system contains a Line "AC" from "R1/transmission" to "R1/distribution" with rating 0.8 r 0.01 x 0.1
    And the Line "AC" states power_units NATURAL_UNITS
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" holds no row
    And the file "decisions.md" contains "power_units is NATURAL_UNITS"
    And the log contains "state a power basis this reader does not read"

  Scenario: a line between two regions is left out
    OSeMOSYS keys a technology and each of its activity ratios by one region, so a line whose
    two buses balance in two regions has no one region to run in.
    Given the system contains a bus "R2/transmission" in area "R1"
    And the system contains an HVDC line "DC" from "R1/transmission" to "R2/transmission" with p_nom 100 efficiency 1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" holds no row
    And the file "decisions.md" contains "keys a technology by one region"
    And the log contains "join two regions"

  Scenario: a line that can carry nothing either way is left out
    A technology of no capacity moves nothing, so the written model holds no technology for
    such a line.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 0 efficiency 1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" holds no row
    And the file "decisions.md" contains "carries no power either way"
    And the log contains "carry no power"

  Scenario: the other operating modes of the record reach no table
    The Sienna system holds each mode of the line that puts out electricity and takes none in
    as a generator of its own, so writing those modes on the line would count them twice.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the TwoTerminalGenericHVDCLine "DC" has ext "operating_modes" set to [{"mode": "3", "variable_cost": 7.0, "output_ratios": {"transmission": 1.0}}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 1 rows
    And the file "decisions.md" contains "operating_modes"
    And the log contains "state an operating mode of their own"

  Scenario: the constant term of the loss curve reaches no table
    OSeMOSYS states the loss of a technology as the quotient of two activity ratios, which is
    a share of the flow and not a fixed number of megawatts.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" has a constant loss of 5 MW
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "constant_term"
    And the log contains "lose a fixed number of megawatts"

  Scenario: a line that is available none of the time is left out
    The capacity of the technology is the megawatts that the line carries over the share of
    the time that it is available, so a share of 0 states no capacity at all. A model's data
    never stops a translation, so the line goes out with a report of its own.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 0.95
    And the HVDC line "DC" carries 100 MW forward and 0 MW back
    And the HVDC line "DC" has ext p_max_pu 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" holds no row
    And the log contains "are available none of the time"
    And the file "decisions.md" contains "which a share of 0 states no capacity for"

  Scenario: the cost of the forward mode takes the share of the capacity that it carries
    OSeMOSYS charges `VariableCost` against one unit of the activity of a mode, and one unit
    of the forward mode sends its own input ratio of a MWh. So a line that carries 50 MW
    forward and 100 MW back charges half of what one MWh costs.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 1
    And the HVDC line "DC" carries 50 MW forward and 100 MW back
    And the TwoTerminalGenericHVDCLine "DC" has ext "marginal_cost" set to 8
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | DC         | 1                 | 2020 | 4     |

  Scenario: a line builds nothing above the rating that it states
    The default of `TotalAnnualMaxCapacityInvestment` is no limit and the written model prices
    no new capacity of a line, so a line that a model could build would carry more at no cost.
    Given the system contains an HVDC line "DC" from "R1/transmission" to "R1/distribution" with p_nom 100 efficiency 0.95
    And the HVDC line "DC" carries 100 MW forward and 100 MW back
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxCapacityInvestment.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | DC         | 2020 | 0     |
    And the file "decisions.md" contains "the written model prices no new capacity of a line"
