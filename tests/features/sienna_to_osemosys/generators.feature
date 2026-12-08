@slow @fork_unsafe
Feature: sienna-to-osemosys-csv turns each Sienna generator into an OSeMOSYS technology
  A Sienna generator rates in megawatts of electricity, and OSeMOSYS rates a technology by
  its activity and states how much of each fuel one unit of that activity takes in and puts
  out. The forward leg divided every value of a generator by the electricity output ratio of
  its technology, so the reverse leg writes that ratio as 1 and every value as the quotient
  that the forward leg left.

  A generator runs one operating mode, which the leg names 1. Each other mode of the
  technology travels as an `operating_modes` entry of the `extensions.json` sidecar, and that
  entry states the ratios of its own mode.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: a generator gives one technology, one mode and the capacity of its fleet
    The base power of a Sienna generator is the capacity that already runs, and the written
    model states that capacity as `ResidualCapacity` in megawatts.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 1 rows
    And the file "decisions.md" contains "ResidualCapacity"

  Scenario: the electricity output ratio is written as 1
    No Sienna field states the output_activity_ratio of the electricity that one unit of the
    activity of a technology puts out. So the leg writes the ratio as 1 and reports every
    value that a ratio of another number would scale.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | electricity | 1                 | 2020 | 1     |
    And the file "decisions.md" contains "writes that ratio as 1"
    And the log contains "no Sienna field states the output_activity_ratio"

  Scenario: a generator whose record states fuel buses takes in each of those fuels
    A plant that draws a fuel from a bus states the megawatt hours of that fuel that one
    megawatt hour of its electricity takes, so each entry gives one `InputActivityRatio` row.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1/gas": 2.0, "R1/coal": 0.5}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | coal | 1                 | 2020 | 0.5   |
      | R1     | GAS        | gas  | 1                 | 2020 | 2     |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | electricity | 1                 | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/FUEL.csv" has 3 rows

  Scenario: a generator whose record states output buses puts out each of those fuels
    A plant that puts out a fuel that is not electricity states the megawatt hours of that
    fuel that one megawatt hour of its electricity gives, so each entry gives one
    `OutputActivityRatio` row beside the electricity row.
    Given the system contains a ThermalStandard "CHP" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "CHP" has ext "output_buses" set to {"R1/heat": 0.8}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | CHP        | electricity | 1                 | 2020 | 1     |
      | R1     | CHP        | heat        | 1                 | 2020 | 0.8   |

  Scenario: a generator with two operating mode records gives three modes
    A Sienna generator runs one mode, and the sidecar holds each other mode of its
    technology, so the ratios of each other mode come from its own entry.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "operating_modes" set to [{"mode": "2", "input_ratios": {"gas": 3.0}, "output_ratios": {"electricity": 1.0}}, {"mode": "3", "input_ratios": {"oil": 4.0}, "output_ratios": {"electricity": 1.0}}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/MODE_OF_OPERATION.csv" has 3 rows
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | gas  | 2                 | 2020 | 3     |
      | R1     | GAS        | oil  | 3                 | 2020 | 4     |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | electricity | 1                 | 2020 | 1     |
      | R1     | GAS        | electricity | 2                 | 2020 | 1     |
      | R1     | GAS        | electricity | 3                 | 2020 | 1     |

  Scenario: the held mode takes the first name that no operating mode record claims
    A sidecar entry names the mode that it states, and the mode that the generator runs is the
    one that no entry names. So a record that names mode 1 leaves mode 2 to the generator.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "operating_modes" set to [{"mode": "1", "input_ratios": {"gas": 3.0}, "output_ratios": {"electricity": 1.0}}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | electricity | 1                 | 2020 | 1     |
      | R1     | GAS        | electricity | 2                 | 2020 | 1     |

  Scenario: a RenewableDispatch with an hourly series gives a capacity factor for each timeslice
    The series of a `RenewableDispatch` is a share of its rating, so one value of the series
    stands for that many megawatts. The share of the whole fleet that the generator can use in
    one hour is those megawatts over its base power, which is the `CapacityFactor` of the
    timeslice of that hour.
    Given the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 100 rating 50 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" has a max_active_power series 0.2 0.4 0.6 0.8
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | WIND       | 1         | 2020 | 0.1   |
      | R1     | WIND       | 2         | 2020 | 0.2   |
      | R1     | WIND       | 3         | 2020 | 0.3   |
      | R1     | WIND       | 4         | 2020 | 0.4   |
    And the file "decisions.md" contains "CapacityFactor"

  Scenario: a generator whose series reaches its whole fleet in one hour states every hour
    GNU MathProg refuses a parameter that states some keys of a group and not others, so a
    generator that writes one share writes one for each timeslice, and the hour that reaches
    its whole fleet states 1.
    Given the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 100 rating 100 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" has a max_active_power series 1 1 0.5 1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | WIND       | 1         | 2020 | 1     |
      | R1     | WIND       | 2         | 2020 | 1     |
      | R1     | WIND       | 3         | 2020 | 0.5   |
      | R1     | WIND       | 4         | 2020 | 1     |

  Scenario: a share of the fleet that the written model cannot hold leaves its whole fleet
    `CAa4_Constraint_Capacity` multiplies the share of a timeslice by the 8760 of
    `CapacityToActivityUnit`, so a share outside the range of a written number stops GNU
    MathProg. A timeslice with no row takes the default share of the whole fleet, so the leg
    drops every share of that one technology and keeps the shares of every other one.

    The share is the megawatts of the hour over the fleet, and both of those numbers sit
    inside the range, so only their quotient falls outside it.
    Given the system contains a RenewableDispatch "TINY" on bus "R1/electricity" with base_power 1e-20 rating 1e45 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "TINY" has a max_active_power series 1 1 1 1
    And the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 100 rating 50 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" has a max_active_power series 0.2 0.4 0.6 0.8
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | WIND       | 1         | 2020 | 0.1   |
      | R1     | WIND       | 2         | 2020 | 0.2   |
      | R1     | WIND       | 3         | 2020 | 0.3   |
      | R1     | WIND       | 4         | 2020 | 0.4   |
    And the log contains "1 technology(ies) state a share of the fleet that the written model cannot hold"
    And the file "decisions.md" contains "so it holds no share of this technology"
    And the file "decisions.md" contains "`sienna.RenewableDispatch.TINY.base_power` = 1e-20 MW"

  Scenario: a share of the fleet near 0 reaches the written model as it stands
    The model file multiplies the share of a timeslice, and GLPK holds a product that
    underflows as 0. A timeslice with no row takes the default share of the whole fleet, so a
    share near 0 that reached no row would state the opposite of what the source states.
    Given the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 1 rating 1 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" has a max_active_power series 1e-70 1.0 1.0 1.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | WIND       | 1         | 2020 | 1e-70 |
      | R1     | WIND       | 2         | 2020 | 1.0   |
      | R1     | WIND       | 3         | 2020 | 1.0   |
      | R1     | WIND       | 4         | 2020 | 1.0   |
    And the log does not contain "state a share of the fleet that the written model cannot hold"

  Scenario: a generator that can use its whole fleet in every hour gets no capacity factor
    `CapacityFactor` defaults to 1, so a generator whose output limit is its whole base power
    and which states no series needs no row at all.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" holds no row

  Scenario: a thermal generator whose output limit is below its fleet uses that share in every hour
    A `ThermalStandard` that states no series can use the same share of its base power in
    every hour, and its `active_power_limits.max` holds that share.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 80 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | GAS        | 1         | 2020 | 0.8   |
      | R1     | GAS        | 2         | 2020 | 0.8   |
      | R1     | GAS        | 3         | 2020 | 0.8   |
      | R1     | GAS        | 4         | 2020 | 0.8   |

  Scenario: a generator whose power is not in natural units is left out
    The megawatts of a generator that states another power basis are a share of a base power,
    so reading them as megawatts would write a number nobody meant.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a ThermalStandard "BASED" on bus "R1/electricity" with base_power 50 rating 50 active_power_min 0 active_power_max 50 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "BASED" states power_units COMPONENT_BASE
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 100   |
    And the file "decisions.md" contains "BASED"
    And the log contains "state a power basis this reader does not read"

  Scenario: a generator with no base power is left out
    OSeMOSYS states the share of a fleet that a technology can use, so a generator of no base
    power has no fleet to take a share of.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a ThermalStandard "EMPTY" on bus "R1/electricity" with base_power 0 rating 0 active_power_min 0 active_power_max 0 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 100   |
    And the file "decisions.md" contains "EMPTY"
    And the log contains "state no base power"

  Scenario: two fuel buses that reach one fuel of one region sum into one row
    An OSeMOSYS file holds one row for one key of its parameter, and a bus named `R1` reaches
    the electricity of `R1`, as `R1/electricity` does. So two ports of one technology that
    reach one fuel of one region sum, and each port keeps the event of its own value.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1": 0.25, "R1/electricity": 0.5}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" has the rows:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | electricity | 1                 | 2020 | 0.75  |
    And the file "decisions.md" contains "extensions.fuel_buses.R1`"
    And the file "decisions.md" contains "extensions.fuel_buses.R1/electricity`"

  Scenario: two fuel buses whose sum the written model cannot hold reach no row
    A datafile states no row for a ratio that is no finite number, and GNU MathProg refuses
    such a row as no numeric data. Two ports that each fit a double can sum to one that does
    not, so the leg reads the sum and not the port.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1": 1e308, "R1/electricity": 1e308}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" holds no row
    And the log contains "come to a number that the written model cannot hold"
    And the file "decisions.md" contains "`sienna.ThermalStandard.GAS.extensions.fuel_buses.R1` = 1e+308 pu"
    And the file "decisions.md" contains "`sienna.ThermalStandard.GAS.extensions.fuel_buses.R1/electricity` = 1e+308 pu"

  Scenario: a fuel bus of another region reaches no activity ratio and is reported
    OSeMOSYS keys each activity ratio of a technology by the region of that technology, so a
    port whose bus balances in another region would state that the plant takes its fuel in at
    home. The conversion group leaves such a port out, and the generator group agrees with it.
    Given the system contains an area "R2"
    And the system contains a bus "R2/gas" in area "R2"
    And the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1/coal": 0.5, "R2/gas": 2.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | coal | 1                 | 2020 | 0.5   |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" has 1 rows
    And the log contains "state a port whose bus balances in another region"
    And the file "decisions.md" contains "the bus of this port balances in another region"

  Scenario: a fuel bus that a record places keeps the whole fuel of its name
    A `bus` record states the region of its bus as its `location`, so the rest of the name is
    the fuel, separator and all. The flow of that bus must name the same fuel as the bus
    group, or the plant takes in a fuel that nothing produces.
    Given the system has a bus extension record "R1/gas/lng" with "location" set to "R1"
    And the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1/gas/lng": 2.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL    | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | gas_lng | 1                 | 2020 | 2     |

  Scenario: a generator whose series covers fewer hours than the calendar runs nowhere else
    `CapacityFactor` takes its default of 1 where the written model states no row, so a
    timeslice that a short series does not state would let the technology run at its whole
    fleet. The leg keeps the timeslices that the series states and writes a share of 0 in
    every other timeslice.
    Given the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 100 rating 50 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" has a max_active_power series 0.2 0.4
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | WIND       | 1         | 2020 | 0.1   |
      | R1     | WIND       | 2         | 2020 | 0.2   |
      | R1     | WIND       | 3         | 2020 | 0     |
      | R1     | WIND       | 4         | 2020 | 0     |
    And the log contains "generator(s) state a series that covers fewer than the 4 timeslices of the calendar"
    And the file "decisions.md" contains "the written model holds a capacity factor of 0 in each of them"

  Scenario: a generator whose series states no hour of the calendar runs nowhere
    A series that shares no hour with the calendar covers no timeslice at all, so every
    timeslice takes the share of 0 and the technology runs nowhere in the written model.
    Given the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 100 rating 50 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" states a max_active_power series from "2021-01-01T00:00:00" of 0.2 0.4 0.6 0.8
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" states the values:
      | REGION | TECHNOLOGY | TIMESLICE | YEAR | VALUE |
      | R1     | WIND       | 1         | 2020 | 0     |
      | R1     | WIND       | 2         | 2020 | 0     |
      | R1     | WIND       | 3         | 2020 | 0     |
      | R1     | WIND       | 4         | 2020 | 0     |
    And the log contains "generator(s) state a series that covers fewer than the 4 timeslices of the calendar"
    And the file "decisions.md" contains "states an hour for 0 of the 4 timeslices"

  Scenario: a cost curve that bends keeps its proportional term and is reported
    OSeMOSYS prices one unit of the activity of a mode with one number, so a curve that bends
    has no home.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" prices its activity on a curve that bends by 0.01
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 25    |
    And the log contains "the cost curve of 1 generator(s) bends"
    And the file "decisions.md" contains "a cost curve that bends has no home"

  Scenario: a generator builds nothing above the base power that it states
    The default of `TotalAnnualMaxCapacityInvestment` is no limit, and `CapitalCost` takes its
    default of 0 where no record states a cost, so a model could build a generator at no cost.
    The leg writes a dispatch model, so it writes a limit of 0 and the fleet never grows.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxCapacityInvestment.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 0     |
    And the file "decisions.md" contains "the written model prices no new capacity of a generator"

  Scenario: a relayed producer that a model may build takes no limit on what it builds
    The forward leg relays a producer that its own model cannot run, with `p_nom` 0 and
    `p_nom_extendable` true, so the written model must build it to meet the demand for its
    fuel. That one technology therefore reaches no limit on its new capacity.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a generator extension record "R1/gas supply" with "bus" set to "R1/electricity"
    And the system has a generator extension record "R1/gas supply" with "p_nom" set to 0.0
    And the system has a generator extension record "R1/gas supply" with "p_nom_extendable" set to true
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxCapacityInvestment.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 0     |

  Scenario: a generator whose base power is no number of megawatts is left out
    A datafile states no row for a capacity that is no finite number, and GNU MathProg reads
    no such number. SiennaSchemas refuses such a number on a component, so a `generator`
    record of the sidecar is the one input that states one. The record states `p_nom` where a
    Sienna component states `base_power`, so the report names the field that the leg read. The
    leg leaves that one generator out and keeps every other one.
    Given the system contains a bus "R1/gas" in area "R1"
    And the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a generator extension record "HUGE" with "bus" set to "R1/gas"
    And the system has a generator extension record "HUGE" with "p_nom" set to 1e309
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE |
      | GAS   |
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 25    |
    And the log contains "generators state a base power"
    And the file "decisions.md" contains "`sienna.Generator.HUGE.extensions.p_nom` = inf MW"

  Scenario: a cost that the model file cannot hold writes no row and keeps the generator
    A `generator` record of the sidecar can state a cost whose number no datafile holds. The
    leg leaves that one value out, and the generator keeps its capacity and every other value.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a generator extension record "GAS" with "own_marginal_cost" set to 1e309
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" holds no row
    And the log contains "value(s) of the group come to a number that the written model cannot hold"
    And the file "decisions.md" contains "the value of variable_operation_cost comes to inf"

  Scenario: a cost curve of fuel states no cost, so the technology reaches none
    A `FUEL` curve states how much fuel one MWh of the activity burns, such as 10 MMBtu for
    each MWh, and `VariableCost` holds what one MWh costs. So the leg writes no cost of that
    technology rather than writing a heat rate as a price.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 10 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" prices its activity on a curve of fuel
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" holds no row
    And the log contains "states something other than dollars for each MWh"
    And the file "decisions.md" contains "how much fuel one MWh of its activity burns"

  Scenario: a cost curve of fuel keeps the vom_cost that the curve states
    A `FUEL` curve states how much fuel one MWh burns, and the `vom_cost` of that curve still
    states dollars for each MWh, which is what `VariableCost` holds. So the leg writes the
    vom_cost alone and says that the fuel cost is absent.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 10 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" prices its activity on a curve of fuel
    And the ThermalStandard "GAS" states a vom_cost of 3
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 3     |
    And the file "decisions.md" contains "the written model holds the vom_cost of the curve alone and no fuel cost"

  Scenario: a cost curve on the base power of the component states no cost for each MWh
    A curve on `COMPONENT_BASE` states dollars for each per unit hour of the base power of the
    generator, so its proportional term is not dollars for each MWh.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" prices its activity on its own base power
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" holds no row
    And the log contains "states something other than dollars for each MWh"
    And the file "decisions.md" contains "dollars for each per unit hour of its base power"

  Scenario: the vom_cost of a curve joins the cost of one MWh
    `vom_cost` is the variable operation and maintenance cost of the generator, in dollars for
    each MWh, which is what `VariableCost` holds. So it joins the proportional term.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" states a vom_cost of 3
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 28    |
