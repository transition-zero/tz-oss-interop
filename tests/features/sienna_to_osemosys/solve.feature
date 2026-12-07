@slow @fork_unsafe
Feature: the written model loads and solves under GNU MathProg
  Every other feature of this leg asserts on the CSV files that the leg writes. Such a
  scenario proves the rule that its author wrote into it, and it finds no rule that nobody
  wrote yet, because GNU MathProg states the arithmetic and the scenario states the text.

  So each scenario here hands the written model to the two commands that a user of one runs.
  `otoole` turns the CSV directory into a GNU MathProg data file, and `glpsol` reads that
  data file together with the stock OSeMOSYS v1.0.1 model file. A model that GNU MathProg
  refuses fails the scenario, whatever the CSV files hold.

  A clone holds none of the three. `uv sync --all-groups` installs otoole, GLPK is a system
  package that carries `glpsol`, and `make osemosys-model-file` caches the model file, which
  is the work of the OSeMOSYS project. A scenario below is left out where one of the three is
  absent, and CI sets `INTEROP_REQUIRE_OSEMOSYS_SOLVER` so that there an absent tool fails.

  Each scenario after the first states a value that stopped GNU MathProg before this leg
  read it. The leg leaves that value out and reports it, so the model still loads.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 0.1 0.2 0.3 0.4
    And the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"

  Scenario: a written model generates, solves and writes its results
    One region, one year, four timeslices, a gas plant and the electricity demand that it
    meets. GNU MathProg holds every value of the model, the solve reaches an optimum, and the
    postsolve of the model file writes its result files.

    The leg writes a dispatch model, so it states TotalAnnualMaxCapacityInvestment as 0 and
    the written model builds no capacity. The plant of the background must therefore hold
    enough megawatts for the highest demand of the series on its own.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" solves under GNU MathProg

  Scenario: a life of 0 gives a model that still loads
    CapitalRecoveryFactor divides by 1 less the discount rate to the power of minus the life,
    which is a division by 0 at a life of 0. The leg writes no OperationalLife row for such a
    life, so GNU MathProg reads the default of the model file instead.
    Given the ThermalStandard "GAS" has ext "lifetime_years" set to 0.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a life that a double cannot tell from 0 gives a model that still loads
    A double rounds 1.05 to the power of minus 1e-15 to exactly 1, so the divisor of
    CapitalRecoveryFactor is 0 although the life is above 0.
    Given the ThermalStandard "GAS" has ext "lifetime_years" set to 1e-15
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a period whose share of the year rounds to 0 gives a model that still loads
    EQ_SpecifiedDemand divides the annual demand of a fuel by the YearSplit of each
    timeslice. A weight of 5e-324 is above 0 and gives a share of 0, and the bus of this
    system states a demand, so that share would stop the model.
    Given the system has a representative period "S1/D1" from "2020-01-01T00:00:00" of 24 hours with weight 5e-324
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: two fuel ports that sum past a double give a model that still loads
    CAa4_Constraint_Capacity multiplies an activity ratio by a capacity and by
    CapacityToActivityUnit. Two ports of one key sum, so two ratios of 1e308 come to a number
    that no double holds, and the leg writes no row for either.
    Given the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1": 1e308, "R1/electricity": 1e308}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg
