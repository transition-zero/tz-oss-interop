@slow @fork_unsafe
Feature: sienna-to-osemosys-csv turns each Sienna conversion record of one region into a technology
  Sienna holds electricity only, so a technology that moves or converts another fuel, and a
  technology that takes energy out of the model, have no Sienna component. Each one travels as
  a `conversion` record of the `extensions.json` sidecar, which states the bus of the fuel that
  it takes in, the bus of each fuel that it puts out and the share of the first that reaches
  each of the others.

  A record states each value for one megawatt hour of the fuel that it takes in at `bus0`. So
  the leg writes the input ratio of that fuel as 1, which makes one unit of the activity of the
  technology one megawatt hour of that fuel, and every other value as the record states it.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40
    And the system has a conversion extension record "GASIFIER" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "GASIFIER" with "bus1" set to "R1/gas"

  Scenario: a conversion record gives one technology that takes one fuel in and puts one out
    One unit of the activity of the technology is one megawatt hour of the fuel that it takes
    in, and the efficiency of the record is the megawatt hours that come out for each one.
    Given the system has a conversion extension record "GASIFIER" with "p_nom" set to 100
    And the system has a conversion extension record "GASIFIER" with "efficiency" set to 0.8
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/FUEL.csv" has 3 rows
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GASIFIER   | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | coal | 1                 | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | gas  | 1                 | 2020 | 0.8   |
    And the file "decisions.md" contains "OutputActivityRatio"

  Scenario: a third bus that the record puts a fuel out at gets an activity ratio row
    A record states a third and a fourth fuel with its own share of the fuel that goes in, and
    a share above 0 is a fuel that the technology puts out.
    Given the system has a conversion extension record "GASIFIER" with "efficiency" set to 0.8
    And the system has a conversion extension record "GASIFIER" with "bus2" set to "R1/heat"
    And the system has a conversion extension record "GASIFIER" with "efficiency2" set to 0.15
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | gas  | 1                 | 2020 | 0.8   |
      | R1     | GASIFIER   | heat | 1                 | 2020 | 0.15  |

  Scenario: a fourth bus whose share is below 0 is a fuel that the technology takes in
    PyPSA draws a fuel from its bus with a negative efficiency, so a share below 0 is a fuel
    that goes in and the leg writes it as an input ratio.
    Given the system has a conversion extension record "GASIFIER" with "efficiency" set to 0.8
    And the system has a conversion extension record "GASIFIER" with "bus2" set to "R1/heat"
    And the system has a conversion extension record "GASIFIER" with "efficiency2" set to 0.15
    And the system has a conversion extension record "GASIFIER" with "bus3" set to "R1/electricity"
    And the system has a conversion extension record "GASIFIER" with "efficiency3" set to -0.05
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | coal        | 1                 | 2020 | 1     |
      | R1     | GASIFIER   | electricity | 1                 | 2020 | 0.05  |

  Scenario: a record that states no second bus takes its fuel out of the model
    An export takes a fuel in and puts nothing out, so its technology states one input ratio
    and no output ratio.
    Given the system has a conversion extension record "SALES" with "bus0" set to "R1/electricity"
    And the system has a conversion extension record "SALES" with "p_nom" set to 50
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | SALES      | 2020 | 50    |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | coal        | 1                 | 2020 | 1     |
      | R1     | SALES      | electricity | 1                 | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" holds no row

  Scenario: the marginal cost of the record becomes the VariableCost of its mode
    OSeMOSYS prices the activity of each mode, and the record states what one megawatt hour of
    the fuel that goes in costs.
    Given the system has a conversion extension record "GASIFIER" with "marginal_cost" set to 4.25
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | 1                 | 2020 | 4.25  |

  Scenario: the p_max_pu of the record becomes the AvailabilityFactor of the technology
    OSeMOSYS states the share of the energy of a year that a technology can make, and the
    record holds that share.
    Given the system has a conversion extension record "GASIFIER" with "p_max_pu" set to 0.9
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AvailabilityFactor.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GASIFIER   | 2020 | 0.9   |

  Scenario: each emission rate of the record becomes an EmissionActivityRatio row
    OSeMOSYS charges a pollutant against the activity of one mode, and the record states the
    tonnes of each pollutant for one megawatt hour of the fuel that goes in.
    Given the system has a conversion extension record "GASIFIER" with "emission_rates_t_per_mwh" set to {"CO2": 0.3, "CH4": 0.01}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/EmissionActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | EMISSION | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | CH4      | 1                 | 2020 | 0.01  |
      | R1     | GASIFIER   | CO2      | 1                 | 2020 | 0.3   |
    And the otoole CSV file "outputs/model/csv/EMISSION.csv" has 2 rows

  Scenario: a conversion that the source model builds itself takes no investment limit
    The leg writes a limit of 0 for every technology, so a model builds nothing above the
    fleet that the source model states. A record that states `p_nom_extendable` true is one
    that the source model builds itself, so that one builds and takes no limit.
    Given the system has a conversion extension record "GASIFIER" with "p_nom" set to 100
    And the system has a conversion extension record "GASIFIER" with "p_nom_extendable" set to true
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxCapacityInvestment.csv" holds no row
    And the file "decisions.md" does not contain "GASIFIER.p_nom_extendable"
    And the file "decisions.md" does not contain "GASIFIER.extensions.p_nom_extendable"

  Scenario: a conversion that the source model does not build takes a limit of 0
    The limit names the field of the record that the leg read to decide it.
    Given the system has a conversion extension record "GASIFIER" with "p_nom" set to 100
    And the system has a conversion extension record "GASIFIER" with "p_nom_extendable" set to false
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxCapacityInvestment.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GASIFIER   | 2020 | 0     |
    And the file "decisions.md" contains "`sienna.conversion.GASIFIER.extensions.p_nom_extendable` = False |"

  Scenario: a life of 0 reaches no OperationalLife row and is reported
    The model file states CapitalRecoveryFactor as 1 less the discount rate to the power of
    minus 1, over 1 less that rate to the power of minus the life. GNU MathProg evaluates that
    for every region and every technology, so a life of 0 stops the model.
    Given the system has a conversion extension record "GASIFIER" with "lifetime_years" set to 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" holds no row
    And the log contains "state a life of 0 or below, which is no life of a component"
    And the file "decisions.md" contains "a life of 0 or below is no life of a component"

  Scenario: a life that a double cannot tell from 0 reaches no OperationalLife row
    CapitalRecoveryFactor divides by 1 less 1 plus the discount rate to the power of minus the
    life. That term falls below the step of a double at 1 for a life of 1e-15, so a double
    states it as 0 although the life is above 0.
    Given the system has a conversion extension record "GASIFIER" with "lifetime_years" set to 1e-15
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" holds no row
    And the log contains "state a life so small that the divisor of the model file reaches the step of a double at 1"

  Scenario: what the technology costs to build and to keep, and how long it runs
    A record holds the build values of a candidate, and OSeMOSYS states each one against the
    capacity of the technology.
    Given the system has a conversion extension record "GASIFIER" with "overnight_cost_per_mw" set to 900
    And the system has a conversion extension record "GASIFIER" with "fom_charge_per_mw_year" set to 30
    And the system has a conversion extension record "GASIFIER" with "lifetime_years" set to 25
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapitalCost.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GASIFIER   | 2020 | 900   |
    And the otoole CSV file "outputs/model/csv/FixedCost.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GASIFIER   | 2020 | 30    |
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" states the values:
      | REGION | TECHNOLOGY | VALUE |
      | R1     | GASIFIER   | 25    |

  Scenario: the energy that the technology may make in one year bounds that year alone
    A record keys the energy of a year by that year, so the limit gets a row in that year and
    no row in another year of the model.
    Given the system has a conversion extension record "GASIFIER" with "e_sum_max" set to {"2020": 400000}
    And the system has a conversion extension record "GASIFIER" with "e_sum_min" set to {"2020": 1000}
    And the system has a technology extension record "GASIFIER" with "p_nom" set to {"2020": 100.0, "2025": 120.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has the rows:
      | VALUE |
      | 2020  |
      | 2025  |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GASIFIER   | 2020 | 400000 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GASIFIER   | 2020 | 1000  |

  Scenario: a record of two regions reaches a trade route and no technology
    OSeMOSYS holds a flow between two regions as a trade route, so a record that joins two
    regions gives no technology of its own.
    Given the system has a conversion extension record "R1/R2/electricity" with "bus0" set to "R1/electricity"
    And the system has a conversion extension record "R1/R2/electricity" with "bus1" set to "R2/electricity"
    And the system has a conversion extension record "R1/R2/electricity" with "active" set to {"2020": true}
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/TradeRoute.csv" has 1 rows

  Scenario: a record that states no first bus reaches no technology
    A record states each of its values for one megawatt hour of the fuel that it takes in at
    its first bus, so a record with no first bus states no fuel to rate it on.
    Given the system has a conversion extension record "NOWHERE" with "p_nom" set to 10
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 1 rows
    And the file "decisions.md" contains "states no bus0"
    And the log contains "state no first bus"

  Scenario: the other operating modes of the record reach no table
    A record of a fuel that is not electricity travels once for each mode that has a flow, so
    a record that also states an operating mode of its own states that mode twice.
    Given the system has a conversion extension record "GASIFIER" with "operating_modes" set to [{"mode": "2", "variable_cost": 9.0, "output_ratios": {"gas": 0.7}}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 1 rows
    And the file "decisions.md" contains "operating_modes"
    And the log contains "state an operating mode of their own"

  Scenario: a record that names the bus of its output and no efficiency is reported
    OSeMOSYS states what a technology puts out as a share of what it takes in, and the record
    states no share, so the written model holds no output activity ratio for that bus. Nothing
    of a model is left out in silence, so the leg reports it.
    Given the system has a conversion extension record "GASIFIER" with "p_nom" set to 100
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" holds no row
    And the file "decisions.md" contains "holds no output activity ratio for that bus"
    And the file "decisions.md" contains "`sienna.conversion.GASIFIER.extensions.bus1` = R1/gas"

  Scenario: a further port that names its bus and no share of its own is reported
    A record states the share of each further fuel under its own field, and a port that names
    no share reaches no output activity ratio, exactly as the first port does. Nothing of a
    model is left out in silence, so the leg reports that port too.
    Given the system has a conversion extension record "GASIFIER" with "efficiency" set to 0.8
    And the system has a conversion extension record "GASIFIER" with "bus2" set to "R1/heat"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | gas  | 1                 | 2020 | 0.8   |
    And the file "decisions.md" contains "no efficiency2, so the written model holds no output activity ratio for that bus"
    And the file "decisions.md" contains "`sienna.conversion.GASIFIER.extensions.bus2` = R1/heat"

  Scenario: a further port whose bus balances in another region is reported and left out
    OSeMOSYS keys each activity ratio of a technology by the region of that technology, so a
    port of another region would put the fuel of that region into this one.
    Given the system has a conversion extension record "GASIFIER" with "efficiency" set to 0.8
    And the system has a conversion extension record "GASIFIER" with "bus2" set to "R2/heat"
    And the system has a conversion extension record "GASIFIER" with "efficiency2" set to 0.1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GASIFIER   | gas  | 1                 | 2020 | 0.8   |
    And the file "decisions.md" contains "the bus of this port balances in another region"
    And the file "decisions.md" contains "`sienna.conversion.GASIFIER.extensions.bus2` = R2/heat"
    And the log contains "value(s) reach no row of the written model"
