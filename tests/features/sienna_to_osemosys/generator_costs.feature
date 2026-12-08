@slow @fork_unsafe
Feature: sienna-to-osemosys-csv prices each OSeMOSYS technology and bounds its activity
  A Sienna generator states what one megawatt hour of its electricity costs, and its record
  states what one megawatt of its capacity costs to build and to keep. OSeMOSYS states the
  first as `VariableCost` of the mode that the generator runs and the other two as
  `CapitalCost` and `FixedCost` of the technology.

  A plant that draws its fuel from a bus pays for that fuel at the bus, so its own cost and
  its own emission rates are the ones without the fuel. Each other mode of the technology
  states its own cost, its own emission rates and its own bounds in the `extensions.json`
  sidecar.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: a generator states its variable cost, its fixed cost, its capital cost and its life
    The variable cost of a Sienna generator is the proportional term of its cost curve, in
    dollars for each megawatt hour, and the three other values travel in its record.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fom_charge_per_mw_year" set to 1000.0
    And the ThermalStandard "GAS" has ext "overnight_cost_per_mw" set to 500000.0
    And the ThermalStandard "GAS" has ext "lifetime_years" set to 30.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 25    |
    And the otoole CSV file "outputs/model/csv/FixedCost.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 1000  |
    And the otoole CSV file "outputs/model/csv/CapitalCost.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2020 | 500000 |
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" states the values:
      | REGION | TECHNOLOGY | VALUE |
      | R1     | GAS        | 30    |
    And the file "decisions.md" contains "VariableCost"

  Scenario: a life of 0 reaches no OperationalLife row and is reported
    The model file states CapitalRecoveryFactor as 1 less the discount rate to the power of
    minus 1, over 1 less that rate to the power of minus the life. That is a division by 0
    where the life is 0, so GNU MathProg stops before it generates the model.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "lifetime_years" set to 0.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" holds no row
    And the log contains "state a life of 0 or below, which is no life of a component"
    And the file "decisions.md" contains "a life of 0 or below is no life of a component"

  Scenario: a life below 0 reaches no OperationalLife row and is reported as no life
    A double states the divisor of CapitalRecoveryFactor at a life below 0, so the report
    names the life itself and not a division.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "lifetime_years" set to -5.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" holds no row
    And the file "decisions.md" contains "a life of 0 or below is no life of a component"
    And the file "decisions.md" does not contain "falls below the step of a double"

  Scenario: a life that a double cannot tell from 0 reaches no OperationalLife row
    The model file raises 1 plus the discount rate to the power of minus the life. The
    divisor falls below the step of a double at 1 for a life of 1e-15, so a double states it
    as 0 although the life is above 0.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "lifetime_years" set to 1e-15
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" holds no row
    And the log contains "state a life so small that the divisor of the model file reaches the step of a double at 1"
    And the file "decisions.md" contains "That term falls below the step of a double at 1 for a life near 0"

  Scenario: a life the model file cannot raise a power to reaches no OperationalLife row
    SV1_SalvageValueAtEndOfPeriod1 raises 1 plus the discount rate to the power of the
    operational life. GNU MathProg reads a power through the logarithm of its base, and it
    holds no power whose exponent times that logarithm sits above 0.999 of the logarithm of the
    largest double. At the rate of 0.05 that the written model states, the longest life that it
    holds is 14533.1 years, so the leg writes that life and leaves a life of 20000 out.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "lifetime_years" set to 14533.1
    And the system contains a ThermalStandard "COAL" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 30 prime_mover "ST" fuel "COAL"
    And the ThermalStandard "COAL" has ext "lifetime_years" set to 20000.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLife.csv" states the values:
      | REGION | TECHNOLOGY | VALUE   |
      | R1     | GAS        | 14533.1 |
    And the log contains "state a life that the model file cannot raise the discount rate to"
    And the file "decisions.md" contains "which a life above 14533.1 overflows"

  Scenario: a capital cost that the written model cannot hold reaches no CapitalCost row
    CC1_UndiscountedCapitalInvestment multiplies CapitalCost by CapitalRecoveryFactor, which
    the model file states from the discount rate and the life. A cost of 1e308 is a number that
    a double holds and a product that GNU MathProg cannot hold, so the leg writes no row.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "overnight_cost_per_mw" set to 1e308
    And the ThermalStandard "GAS" has ext "lifetime_years" set to 0.5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapitalCost.csv" holds no row
    And the log contains "a number that the written model cannot hold"

  Scenario: a plant that draws its fuel from a bus states the cost without the fuel
    A Sienna cost curve holds the price of the fuel, because Sienna prices no fuel of its
    own. A written model prices the fuel at the technology that supplies it, so the cost of
    the plant is the `own_marginal_cost` of its record.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 40 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1/gas": 2.0}
    And the ThermalStandard "GAS" has ext "own_marginal_cost" set to 5.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 5     |

  Scenario: a generator states one emission rate for each pollutant
    OSeMOSYS states the tonnes of a pollutant that one megawatt hour of the activity of a
    mode gives, so each pollutant of the record gives one `EmissionActivityRatio` row.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "emission_rates_t_per_mwh" set to {"CO2": 0.4, "NOX": 0.001}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/EmissionActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | EMISSION | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | CO2      | 1                 | 2020 | 0.4   |
      | R1     | GAS        | NOX      | 1                 | 2020 | 0.001 |
    And the otoole CSV file "outputs/model/csv/EMISSION.csv" has 2 rows

  Scenario: a plant that draws its fuel from a bus states the emission rates without the fuel
    The emission rates of a Sienna generator hold what the producer of its fuel emits. A
    written model emits that at the technology that supplies the fuel, so the rates of the
    plant are the `own_emission_rates_t_per_mwh` of its record.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 40 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1/gas": 2.0}
    And the ThermalStandard "GAS" has ext "emission_rates_t_per_mwh" set to {"CO2": 0.6}
    And the ThermalStandard "GAS" has ext "own_emission_rates_t_per_mwh" set to {"CO2": 0.4}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/EmissionActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | EMISSION | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | CO2      | 1                 | 2020 | 0.4   |

  Scenario: each mode takes its cost and its emission rates from its own record
    A Sienna generator runs one mode, so the cost and the rates of each other mode of its
    technology come from the `operating_modes` entry of that mode.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "operating_modes" set to [{"mode": "2", "variable_cost": 10.0, "input_ratios": {"gas": 3.0}, "output_ratios": {"electricity": 1.0}, "emission_rates": {"CO2": 0.2}}, {"mode": "3", "variable_cost": 20.0, "input_ratios": {"oil": 4.0}, "output_ratios": {"electricity": 1.0}, "emission_rates": {"CO2": 0.5}}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 25    |
      | R1     | GAS        | 2                 | 2020 | 10    |
      | R1     | GAS        | 3                 | 2020 | 20    |
    And the otoole CSV file "outputs/model/csv/EmissionActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | EMISSION | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | CO2      | 2                 | 2020 | 0.2   |
      | R1     | GAS        | CO2      | 3                 | 2020 | 0.5   |

  Scenario: the annual activity limits of a generator hold in each year that names one
    A record states a limit on the energy of a year for each year that binds, and OSeMOSYS
    states one row for each of those years.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2030": 500000.0, "2035": 400000.0}
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2030": 1000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2030 | 500000 |
      | R1     | GAS        | 2035 | 400000 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 1000  |

  Scenario: the model period activity limits of a generator hold over the whole model
    A limit over the model period states one number for the whole run, so OSeMOSYS keys it by
    the region and the technology alone.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max_horizon" set to 900000.0
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 2000.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | VALUE  |
      | R1     | GAS        | 900000 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | VALUE |
      | R1     | GAS        | 2000  |

  Scenario: a floor above the ceiling of its own year reaches no row
    The annual activity check of the model file refuses a floor of one year above the ceiling
    of that year, and no component group sees the bound that another group wrote. So a pass
    over the finished tables drops that one floor and keeps the ceiling and every other floor.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2030": 500000.0, "2035": 400000.0}
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2030": 900000.0, "2035": 1000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2030 | 500000 |
      | R1     | GAS        | 2035 | 400000 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2035 | 1000  |
    And the log contains "1 floor(s) of one year sit above the ceiling of that year"
    And the file "decisions.md" contains "total_technology_annual_activity_upper_limit at this key states 500000.0"

  Scenario: a floor that rounds onto its own ceiling stays in the written model
    otoole writes six significant digits, so a floor of 1.000004 and a ceiling of 1.000001
    both reach GNU MathProg as 1 and the annual activity check holds. The pass writes the two
    bounds that it compares in those six digits, so the written model states the number that
    the check reads and the floor stays.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.000004}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 1.000001}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 1     |
    And the log does not contain "sit above the ceiling of that year"
    And the log contains "GNU MathProg reads 2 bound(s) as a number other than the source states"
    And the file "decisions.md" contains "the source states 1.000004 and GNU MathProg reads six significant digits"

  Scenario: a floor that the six digits of a data file lift onto its ceiling stays
    otoole writes a CSV file at the full precision of a double and reads it back with pandas,
    which parses a long decimal to a near double. So a floor of 1.0000149999999999 beside a
    ceiling of 1.00001 would reach GNU MathProg as 1.00002 above 1.00001, which the annual
    activity check refuses, while the pass that compares them reads 1.00001 for both. The pass
    writes the six digits that it compares, so the two bounds reach the check as one number.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.0000149999999999}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 1.00001}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE   |
      | R1     | GAS        | 2020 | 1.00001 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE   |
      | R1     | GAS        | 2020 | 1.00001 |
    And the log does not contain "sit above the ceiling of that year"
    And the log contains "GNU MathProg reads 1 bound(s) as a number other than the source states"
    And the file "decisions.md" contains "the source states 1.0000149999999999 and GNU MathProg reads six significant digits"

  Scenario: the pass reads the ceiling of a key that two components reach
    Two components can reach one technology of the written model, and the pass that keeps one
    row of each key keeps the first. So this pass reads the first ceiling of the key, which is
    the ceiling that the written model states, and not the ceiling of the second component.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 500.0}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 100.0}
    And the system has a conversion extension record "GAS" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "GAS" with "bus1" set to "R1/gas"
    And the system has a conversion extension record "GAS" with "e_sum_max" set to {"2020": 2000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 100   |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" holds no row
    And the log contains "floor(s) of one year sit above the ceiling of that year"

  Scenario: a floor above its ceiling takes the other floor of the same key with it
    Two components can reach one technology, and the pass that keeps one row of each key keeps
    the first. So a key whose first floor sits above its ceiling loses every floor row of that
    key, and the floor of 1 that the second component states reaches no file. The pass reports
    each of the two rows, so a reader finds the floor of 1 and the reason that it left.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 500.0}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 100.0}
    And the system has a conversion extension record "GAS" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "GAS" with "bus1" set to "R1/gas"
    And the system has a conversion extension record "GAS" with "e_sum_min" set to {"2020": 1.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" holds no row
    And the log contains "1 floor(s) of one year sit above the ceiling of that year"
    And the log contains "1 row(s) repeat the key of a bound that this pass drops"
    And the file "decisions.md" contains "an earlier row of this table states this key"

  Scenario: a restated floor that the pass drops reaches no report of its own
    The pass states each bound that it compares as GNU MathProg reads it, and it reports each
    value that it restates. A floor that it then drops reaches no file of the written model, so
    a report of the restated value would name a row that no reader of the model finds. The leg
    reports the drop alone.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1000.0000001}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 100.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" holds no row
    And the log contains "1 floor(s) of one year sit above the ceiling of that year"
    And the log does not contain "GNU MathProg reads"
    And the file "decisions.md" does not contain "GNU MathProg reads six significant digits"

  Scenario: a dropped bound leaves the report of another key that reads the same name
    A report names the key of a row by its columns joined with a slash, and two keys can join
    to one name. The area "R1/A" with the technology "B" and the area "R1" with the technology
    "A/B" are such a pair, so the floor that the pass drops under the first key must leave the
    report of the floor that it restates under the second.
    Given the system contains an area "R1/A"
    And the system contains a bus "R1/A/electricity" in area "R1/A"
    And the system contains a ThermalStandard "B" on bus "R1/A/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "B" has ext "e_sum_min" set to {"2020": 1000.0}
    And the ThermalStandard "B" has ext "e_sum_max" set to {"2020": 100.0}
    And the system contains a ThermalStandard "A/B" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "A/B" has ext "e_sum_min" set to {"2020": 1.000004}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "1 floor(s) of one year sit above the ceiling of that year"
    And the log contains "GNU MathProg reads 1 bound(s) as a number other than the source states"
    And the file "decisions.md" contains "the source states 1.000004 and GNU MathProg reads six significant digits"

  Scenario: a floor that GNU MathProg reads as 0 joins the sum of the years as 0
    The reader of GNU MathProg reads a magnitude below 2.2250738585072014e-308, the smallest
    double other than a subnormal one, as 0. So a floor of 5e-324 reaches the model period
    activity check as 0, the sum of the years is the 1e-307 of the other year alone, and a floor
    of the whole horizon of 8e-308 sits below that sum. The pass states each bound as GNU
    MathProg reads it, so it drops the horizon floor and states the floor of 5e-324 as 0.

    A data file writes six digits of a value, and a subnormal double holds fewer digits than
    that, so the text of this floor holds digits that the floor does not. The report states the
    text, because that text is what a reader of the data file reads.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1e-307, "2021": 5e-324}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 8e-308
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2020 | 1e-307 |
      | R1     | GAS        | 2021 | 0      |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" holds no row
    And the log contains "GNU MathProg reads 1 bound(s) as a number other than the source states"
    And the file "decisions.md" contains "the source states 5e-324 and a data file states six digits of it, which is 4.94066e-324"
    And the file "decisions.md" contains "GNU MathProg reads a magnitude below 2.2250738585072014e-308 as 0"
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"

  Scenario: a floor whose six digits fall under that threshold reaches the file as 0
    The data file states six significant digits of a bound, and those six digits can fall
    below the threshold where the number itself sits on it. A floor of
    -2.2250738585072014e-308 is the smallest double other than a subnormal one, and its six
    digits of -2.22507e-308 sit below it, so the written model states that floor as 0.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1e-307, "2021": -2.2250738585072014e-308}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 8e-308
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2020 | 1e-307 |
      | R1     | GAS        | 2021 | 0      |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" holds no row
    And the file "decisions.md" contains "the source states -2.2250738585072014e-308 and a data file states six digits of it, which is -2.22507e-308"

  Scenario: the floors of the years of a key that two components reach sum one time each
    The model period activity check sums one floor of each key, because the written model holds
    one row of each key. So a floor of the whole horizon of 1.5 sits above the sum of 1 and
    stays, although the two components stated 1 each.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.0}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 1.5
    And the system has a conversion extension record "GAS" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "GAS" with "bus1" set to "R1/gas"
    And the system has a conversion extension record "GAS" with "e_sum_min" set to {"2020": 1.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | VALUE |
      | R1     | GAS        | 1.5   |
    And the log does not contain "floor(s) of the whole horizon sit below the sum of the floors of the years"

  Scenario: a floor of the whole horizon below 0 reaches no row where no year states a floor
    The model period activity check sums the floors of the years that state one, and a sum of
    no year is 0. So a floor of the whole horizon below 0 fails that check although no year of
    the technology states a floor at all.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to -10.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" holds no row
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"

  Scenario: floors that cross their horizon only in six digits reach no row
    The pass states each floor that it compares in the six digits of a data file, so two floors
    of 1.000006 reach it as 1.00001 each and sum to 2.00002. A floor of the whole horizon of
    2.000013 reaches it as 2.00001, which sits below that sum, so the pass drops the horizon
    floor on the numbers that the written model states.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.000006, "2021": 1.000006}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 2.000013
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" holds no row
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE   |
      | R1     | GAS        | 2020 | 1.00001 |
      | R1     | GAS        | 2021 | 1.00001 |
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"

  Scenario: a floor of the whole horizon below the floors of the years reaches no row
    The model period activity check of the model file refuses a floor of the whole horizon
    below the sum of the floors of the years. So the pass drops that one floor, and the
    written model takes the default of 0 for it.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2030": 1000.0, "2035": 2000.0}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 500.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTechnologyModelPeriodActivityLowerLimit.csv" holds no row
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityLowerLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 1000  |
      | R1     | GAS        | 2035 | 2000  |
    And the log contains "1 floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the file "decisions.md" contains "the floors of the years of this technology sum to 3000.0"

  Scenario: a bound on one mode reaches the model only when the run asks for every parameter
    A bound on the activity of one mode is no parameter of core OSeMOSYS v1.0.1, so the
    default run leaves its file out and names the parameter.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "operating_modes" set to [{"mode": "2", "activity_max": {"2020": 100.0}, "input_ratios": {"gas": 3.0}, "output_ratios": {"electricity": 1.0}}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "outputs/model/csv/TechnologyActivityByModeUpperLimit.csv" does not exist
    And the log contains "TechnologyActivityByModeUpperLimit (OSeMOSYS MUIO model v5.7)"

  Scenario: a bound on one mode is written when the run asks for every parameter
    A run that asks for every parameter writes the bound of the mode that the record states.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "operating_modes" set to [{"mode": "2", "activity_max": {"2020": 100.0}, "input_ratios": {"gas": 3.0}, "output_ratios": {"electricity": 1.0}}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TechnologyActivityByModeUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 2                 | 2020 | 100   |

  Scenario: a value that equals the default of its parameter gets no row
    OSeMOSYS reads the default of a parameter where the model states no row, so a generator
    that costs 0 to run needs no `VariableCost` row. A `RenewableNonDispatch` states no cost
    curve at all and needs none either.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a ThermalStandard "FREE" on bus "R1/electricity" with base_power 50 rating 50 active_power_min 0 active_power_max 50 marginal_cost 0 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a RenewableNonDispatch "SOLAR" on bus "R1/electricity" with base_power 20 rating 20 active_power 0 prime_mover "PVe"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS        | 1                 | 2020 | 25    |
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 3 rows
