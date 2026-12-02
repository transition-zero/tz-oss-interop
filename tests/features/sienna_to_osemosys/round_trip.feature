@slow @fork_unsafe
Feature: an otoole model goes out through Sienna and comes back as an otoole model
  Each leg of this pair has its own scenarios, and each one runs against a fixture that the
  test writes. Nothing feeds the real output of one leg into the other, so a writer and a
  reader that name the same value differently both pass. This chain closes that gap. It runs
  osemosys-csv-to-sienna, then sienna-to-osemosys-csv over the system that the first leg
  wrote, and reads the written model again with stage_osemosys_csv.

  The chain is written by the scenario rather than shipped, because going out and back checks
  the translator against itself rather than translating anything that a user asks for. The
  chain asks the sink for every parameter of the canonical schema, so the written model holds
  each value that the leg can rebuild and not the core OSeMOSYS parameter set alone.

  The invented model below states its values in MW, MWh, USD and tonnes, which are the units
  that the leg writes, so a value that survives the round trip survives unchanged. It has one
  region, one year and two timeslices of one day. A gas plant burns the gas that one gas well
  makes, and it meets the electricity demand of AT. A line carries electricity from AT to DE.

  Background:
    Given an otoole model
    And the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATELEC DEELEC ATGAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole set "TIMESLICE" holds "S1B1 S1B2"
    And the otoole set "SEASON" holds "S1"
    And the otoole set "DAYTYPE" holds "1"
    And the otoole set "DAILYTIMEBRACKET" holds "B1 B2"
    And the otoole set "EMISSION" holds "CO2"
    And the otoole set "MODE_OF_OPERATION" holds "1"
    And the otoole set "TECHNOLOGY" holds "ATGASCC ATGASWELL ATDELINE"
    And the otoole parameter "YearSplit" keyed by "TIMESLICE YEAR" with default 0 has the rows:
      | TIMESLICE | YEAR | VALUE |
      | S1B1      | 2030 | 0.5   |
      | S1B2      | 2030 | 0.5   |
    And the otoole parameter "DaySplit" keyed by "DAILYTIMEBRACKET YEAR" with default 0 has the rows:
      | DAILYTIMEBRACKET | YEAR | VALUE    |
      | B1               | 2030 | 0.001370 |
      | B2               | 2030 | 0.001370 |
    And the otoole parameter "Conversionls" keyed by "TIMESLICE SEASON" with default 0 has the rows:
      | TIMESLICE | SEASON | VALUE |
      | S1B1      | S1     | 1     |
      | S1B2      | S1     | 1     |
    And the otoole parameter "Conversionld" keyed by "TIMESLICE DAYTYPE" with default 0 has the rows:
      | TIMESLICE | DAYTYPE | VALUE |
      | S1B1      | 1       | 1     |
      | S1B2      | 1       | 1     |
    And the otoole parameter "Conversionlh" keyed by "TIMESLICE DAILYTIMEBRACKET" with default 0 has the rows:
      | TIMESLICE | DAILYTIMEBRACKET | VALUE |
      | S1B1      | B1               | 1     |
      | S1B2      | B2               | 1     |
    And the otoole parameter "CapacityToActivityUnit" keyed by "REGION TECHNOLOGY" with default 8760 has no file
    And the otoole parameter "SpecifiedAnnualDemand" keyed by "REGION FUEL YEAR" with default 0 has the rows:
      | REGION | FUEL   | YEAR | VALUE |
      | R1     | ATELEC | 2030 | 8760  |
      | R1     | ATGAS  | 2030 | 4380  |
    And the otoole parameter "SpecifiedDemandProfile" keyed by "REGION FUEL TIMESLICE YEAR" with default 0 has the rows:
      | REGION | FUEL   | TIMESLICE | YEAR | VALUE |
      | R1     | ATELEC | S1B1      | 2030 | 0.5   |
      | R1     | ATELEC | S1B2      | 2030 | 0.5   |
      | R1     | ATGAS  | S1B1      | 2030 | 0.5   |
      | R1     | ATGAS  | S1B2      | 2030 | 0.5   |
    And the otoole parameter "ResidualCapacity" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | ATGASCC    | 2030 | 400   |
      | R1     | ATDELINE   | 2030 | 250   |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL   | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASCC    | ATELEC | 1                 | 2030 | 1     |
      | R1     | ATGASWELL  | ATGAS  | 1                 | 2030 | 1     |
      | R1     | ATDELINE   | DEELEC | 1                 | 2030 | 0.95  |
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL   | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASCC    | ATGAS  | 1                 | 2030 | 2     |
      | R1     | ATDELINE   | ATELEC | 1                 | 2030 | 1     |
    And the otoole parameter "VariableCost" keyed by "REGION TECHNOLOGY MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASCC    | 1                 | 2030 | 3     |
      | R1     | ATGASWELL  | 1                 | 2030 | 5     |
    And the otoole parameter "EmissionActivityRatio" keyed by "REGION TECHNOLOGY EMISSION MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | EMISSION | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASWELL  | CO2      | 1                 | 2030 | 0.2   |
    And the otoole parameter "AnnualEmissionLimit" keyed by "REGION EMISSION YEAR" with default -1 has the rows:
      | REGION | EMISSION | YEAR | VALUE  |
      | R1     | CO2      | 2030 | 500000 |
    And the otoole parameter "AnnualExogenousEmission" keyed by "REGION EMISSION YEAR" with default 0 has the rows:
      | REGION | EMISSION | YEAR | VALUE |
      | R1     | CO2      | 2030 | 1000  |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                                                                                                                 |
      | osemosys: {units: {capacity: MW, energy: MWh, currency: USD, emissions: t}, objects: {fuels: [{match: "^(?P<country>[A-Z]{2})ELEC$", carrier: electricity, location: "{country}"}], technologies: [{match: "^ATGASCC$", category: gas-combined-cycle}]}} |
      | carriers:                                                                                                                                                                                            |
      | - {osemosys_category: gas-combined-cycle, sienna_component_type: ThermalStandard, sienna_fuel_type: NATURAL_GAS, sienna_prime_mover_type: CC}                                                          |
    And the otoole model is written to config "model/config.yaml" and directory "model/csv"
    And a project-local pipeline "osemosys-round-trip" chaining osemosys-csv-to-sienna then back

  Scenario: the written model stages again with no error and no dropped table
    stage_osemosys_csv reads the config, the CSV files and the mappings file that the sink
    wrote. A raw table that matches no canonical parameter would stay an extension table and
    the staging would warn, so the absence of that warning says that each written file
    answers a canonical parameter.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    And I run the pipeline "osemosys-csv-to-canonical" with overrides "source.config_path=outputs/model/config.yaml source.csv_dir=outputs/model/csv sink[0].output_dir=staged-out" with user mappings "outputs/osemosys_mappings.yaml"
    Then the pipeline exit code is 0
    And the log does not contain "match no canonical parameter"
    And the canonical table "staged-out/sets/technology.parquet" has the rows:
      | value     |
      | ATDELINE  |
      | ATGASCC   |
      | ATGASWELL |
    And the canonical table "staged-out/parameters/input_activity_ratio.parquet" has the rows:
      | region | technology | fuel   | operating_mode | year | value |
      | R1     | ATDELINE   | ATELEC | 1              | 2030 | 1     |
      | R1     | ATGASCC    | ATGAS  | 1              | 2030 | 2     |

  Scenario: the chain asks the sink for every parameter, and the model declares every one of them
    The sink declares the core OSeMOSYS parameter set by default, and the other 28 parameters
    of the canonical schema behind a sink parameter. The chain states that parameter, so no
    parameter is left out for its origin and the run gives no warning that names one. GNU
    MathProg needs a value for each parameter that its model file declares, so the written
    model declares all 82 parameters of the canonical schema, and a parameter that the leg
    built no table of writes a file of its header alone.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "come from outside the core OSeMOSYS parameter set"
    And the otoole config "outputs/model/config.yaml" declares 82 parameters
    And the otoole config "outputs/model/config.yaml" declares the parameter "ResidualCapacity" indexed by "REGION TECHNOLOGY YEAR" with default 0
    And the otoole config "outputs/model/config.yaml" declares the parameter "TotalAnnualMaxCapacityInvestment" indexed by "REGION TECHNOLOGY YEAR" with default -1
    And the otoole config "outputs/model/config.yaml" declares the parameter "CapacityToActivityUnit" indexed by "REGION TECHNOLOGY" with default 8760

  Scenario: the fleet and the flow of the line come back unchanged
    The model states its values in the units that the leg writes, so each value below is the
    value that went in. The gas well comes back with a capacity of 0, because the forward leg
    relays a producer that cannot run with no capacity and lets the written model build it.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | ATGASCC    | 2030 | 400   |
      | R1     | ATGASWELL  | 2030 | 0     |
      | R1     | ATDELINE   | 2030 | 250   |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL   | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINE   | DEELEC | 1                 | 2030 | 0.95  |
      | R1     | ATGASCC    | ATELEC | 1                 | 2030 | 1     |
      | R1     | ATGASWELL  | ATGAS  | 1                 | 2030 | 1     |
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL   | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASCC    | ATGAS  | 1                 | 2030 | 2     |
      | R1     | ATDELINE   | ATELEC | 1                 | 2030 | 1     |

  Scenario: the demand comes back a little smaller, because the weights of the day round
    The forward leg gave the demand to the hours of one representative day, and the weight of
    each hour is the share of the year that the day stands for divided by its 24 hours. The
    shares of the 24 hours add up to 0.99990 of the year and not to 1, so the demand that the
    leg reads back from the hours is 0.99990 of the demand that went in. The profile of each
    of the two demands adds up to 1, so the two add up to 2 in the year.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" sums the VALUE column to 0.9999000099990002 for each "YEAR"
    And the otoole CSV file "outputs/model/csv/SpecifiedDemandProfile.csv" sums the VALUE column to 2 for each "YEAR"
    And the otoole CSV file "outputs/model/csv/SpecifiedAnnualDemand.csv" states the values:
      | REGION | FUEL   | YEAR | VALUE             |
      | R1     | ATELEC | 2030 | 8759.12408759124  |
      | R1     | ATGAS  | 2030 | 4379.56204379562  |

  Scenario: the emission limit comes back less the exogenous emission, which reaches no row
    The source model states a limit of 500,000 t and an exogenous emission of 1,000 t, so
    499,000 t are left for the technologies of the model. The forward leg wrote that one
    number, the written limit holds both and `AnnualExogenousEmission` takes its default of 0.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" states the values:
      | REGION | EMISSION | YEAR | VALUE  |
      | R1     | CO2      | 2030 | 499000 |
    And the otoole CSV file "outputs/model/csv/AnnualExogenousEmission.csv" holds no row

  Scenario: the validator of the unsupplied fuels reports nothing on a round trip
    Every fuel of the written model has a producer, because the forward leg relays each
    producer of the source model through the sidecar.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the file "validation-report.md" contains "No validation issues found"

  Scenario: the emission of the gas comes back at its producer alone
    The gas well emits 0.2 t of CO2 for each MWh of gas, and the plant that burns the gas
    states no rate of its own. The sidecar record of the plant states that its own rate is
    empty, so the written model holds the rate of the well alone. A rate on the plant as well
    would count the emission of the gas two times.
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/EmissionActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | EMISSION | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASWELL  | CO2      | 1                 | 2030 | 0.2   |

  Scenario: the emission penalty of the source model reaches no row of the written model
    The forward leg folded the penalty of each pollutant into the variable cost of the
    technology that emits it, so the written variable cost carries the penalty and
    EmissionsPenalty takes its default of 0.
    Given the otoole parameter "EmissionsPenalty" keyed by "REGION EMISSION YEAR" with default 0 has the rows:
      | REGION | EMISSION | YEAR | VALUE |
      | R1     | CO2      | 2030 | 50    |
    And the otoole model is written to config "model/config.yaml" and directory "model/csv"
    When I run the round trip "osemosys-round-trip" from "model" into "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/EmissionsPenalty.csv" holds no row
    And the otoole CSV file "outputs/model/csv/VariableCost.csv" states the values:
      | REGION | TECHNOLOGY | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGASCC    | 1                 | 2030 | 3     |
      | R1     | ATGASWELL  | 1                 | 2030 | 15    |
