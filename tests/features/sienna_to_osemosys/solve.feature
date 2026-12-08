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

  Each scenario after the first states a value at a limit of GNU MathProg, or outside one.
  The leg leaves a value outside a limit out and reports it, and it writes a value at a
  limit, so the model still loads either way.

  A model whose value the leg left out loads as well as one that keeps it, so a scenario that
  states a limit reads the report of the leg beside the model. The feature that owns the value
  asserts the row of the CSV file, and this one asserts that the leg dropped the value or that
  it did not.

  A model that GNU MathProg reads is not always a model that the default solver of `glpsol`
  solves. A share of the year of 1e-61 beside a share of 0.5 scales the matrix so far that
  the simplex reports no primal feasible solution, where `glpsol --exact` reaches the optimum
  of the same model. So a scenario of a value at a limit states that the model loads.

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
    And the log contains "state a life of 0 or below, which is no life of a component"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a life that a double cannot tell from 0 gives a model that still loads
    A double rounds 1.05 to the power of minus 1e-15 to exactly 1, so the divisor of
    CapitalRecoveryFactor is 0 although the life is above 0.
    Given the ThermalStandard "GAS" has ext "lifetime_years" set to 1e-15
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a life so small that the divisor of the model file reaches the step of a double at 1"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a life that the model file cannot raise the discount rate to still loads
    SV1_SalvageValueAtEndOfPeriod1 raises 1 plus the discount rate to the power of the
    operational life. GNU MathProg reads a power through the logarithm of its base, and it
    refuses one whose exponent times that logarithm is above 0.999 of the logarithm of the
    largest double. A life of 20000 years is such a power at the rate of 0.05.
    Given the ThermalStandard "GAS" has ext "lifetime_years" set to 20000.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a life that the model file cannot raise the discount rate to"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: the longest life that the model file can raise a power to still loads
    The limit is no whole number of years, because a life states a fraction of a year and the
    model file raises the discount rate to the power of the life itself. A life of 14533.1
    years is the longest that GNU MathProg holds at the rate of 0.05, and the leg writes it.
    Given the ThermalStandard "GAS" has ext "lifetime_years" set to 14533.1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "state a life that the model file cannot raise the discount rate to"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a year too far from the first year of the model still gives a model that loads
    SV4_SalvageValueDiscountedToStartYear raises 1 plus the discount rate to the power of 1
    more than the span of the years of the model, and GNU MathProg refuses a power above its
    own limit. The leg keeps the years inside that span and leaves the rest out.
    Given the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 1000.0, "9007199254740992": 2000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "year(s) of the sidecar sit further from the first year of the model"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a period whose share of the year rounds to 0 gives a model that still loads
    EQ_SpecifiedDemand divides the annual demand of a fuel by the YearSplit of each
    timeslice. A weight of 5e-324 is above 0 and gives a share of 0, and the bus of this
    system states a demand, so that share would stop the model.

    The second period covers a whole year on its own. The Time Slice check of the model file
    states that the YearSplit of a year sums to 1, so without that period every share would be
    0 and the model would stop at that check instead of at the division.
    Given the system has a representative period "S1/D1" from "2020-01-01T00:00:00" of 2 hours with weight 5e-324
    And the system has a representative period "S2/D1" from "2020-01-01T02:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state no span of the year that the leg can read"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a period whose share of the year is tiny but held gives a model that loads
    EQ_SpecifiedDemand divides the annual demand of a fuel by the YearSplit of each timeslice,
    so a share near 0 is a divisor that could reach a quotient outside the range of a double.
    The leg writes the energy of a timeslice as its megawatts times the hours that it covers,
    and it writes the share of a timeslice as those same hours over the 8760 of a year. So the
    quotient of the two is the megawatts of the hour times 8760, whatever the share, and the
    division holds for every share that the written model keeps.
    Given the system has a representative period "S1/D1" from "2020-01-01T00:00:00" of 2 hours with weight 8.76e-58
    And the system has a representative period "S2/D1" from "2020-01-01T02:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "no span of the year that the leg can read"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a floor above the ceiling that the written model holds gives a model that loads
    Two components can reach one technology, and the pass that keeps one row of each key keeps
    the first. So the pass that reads a floor beside its ceiling reads the first ceiling of the
    key, which is the ceiling that the written model states.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 500.0}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 100.0}
    And the system has a conversion extension record "GAS" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "GAS" with "bus1" set to "R1/gas"
    And the system has a conversion extension record "GAS" with "e_sum_max" set to {"2020": 2000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of one year sit above the ceiling of that year"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a share of the year far below 1 gives a model that loads
    EQ_SpecifiedDemand divides an annual demand by the YearSplit of a timeslice, and that
    division is the widest that one term of the model file states over a value of a data file.
    So the smallest share that the written model holds is the one that holds that quotient, and
    a share of 1e-150 sits far above it. `frame.feature` holds the row of that share.
    Given the system has a representative period "S1/D1" from "2020-01-01T00:00:00" of 2 hours with weight 8.76e-147
    And the system has a representative period "S2/D1" from "2020-01-01T02:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "no span of the year that the leg can read"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a floor above the ceiling of its year gives a model that still loads
    The annual activity check of the model file refuses a floor of one year above the ceiling
    of that year. The leg writes no row for such a floor, so the written model keeps the
    ceiling alone and the check holds.
    Given the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 100.0}
    And the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of one year sit above the ceiling of that year"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a floor of the horizon below the floors of the years still loads
    The model period activity check of the model file refuses a floor of the whole horizon
    below the sum of the floors of the years. The leg writes no row for such a floor, so the
    written model takes the default of 0 and the check reads no floor of the horizon.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1000.0}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 10.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a share of the fleet that the written model cannot hold still loads
    CAa4_Constraint_Capacity multiplies the share of a timeslice by the 8760 of
    CapacityToActivityUnit. A share is the megawatts of the hour over the fleet, so a fleet of
    1e-20 MW that runs 1e45 MW states a share outside the range of a written number, although
    both of those numbers sit inside it.
    Given the system contains a ThermalStandard "TINY" on bus "R1/electricity" with base_power 1e-20 rating 1e45 active_power_min 0 active_power_max 1e45 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "TINY" has a max_active_power series 1.0 1.0 1.0 1.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a share of the fleet that the written model cannot hold"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a share of the fleet near 0 gives a model that loads and solves
    CAa4_Constraint_Capacity multiplies the share of a timeslice by other values of the data
    file, and GLPK holds a product that underflows as 0. So the leg writes a share near 0 as
    the source states it, and the reader of the model takes no default share for that hour.
    Given the system contains a RenewableDispatch "WIND" on bus "R1/electricity" with base_power 1 rating 1 active_power 0 marginal_cost 0 prime_mover "WT"
    And the RenewableDispatch "WIND" has a max_active_power series 1e-70 1.0 1.0 1.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "state a share of the fleet that the written model cannot hold"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" solves under GNU MathProg

  Scenario: annual floors of years that the text sorts another way still load
    The model period activity check sums the floors of the years, and GNU MathProg sums over
    the YEAR set in the order that the data file states it. The leg sums them in that same
    order, so it reads the number that the check reads and keeps a horizon floor that holds.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"999": 0.2, "1000": 0.3, "1001": 0.1}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 0.6
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a year below 0 gives a model that loads
    GNU MathProg reads -1 as the number of a year, so the written model states the year that
    the sidecar states.
    Given the ThermalStandard "GAS" has ext "e_sum_max" set to {"-1": 1000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "hold in a year that the written model holds no row of"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a floor that rounds onto its own ceiling gives a model that loads
    The annual activity check refuses a floor of one year above the ceiling of that year. Both
    bounds reach GNU MathProg in six digits, so a floor of 1.000004 and a ceiling of 1.000001
    both reach the model as 1 and the check holds.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.000004}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 1.000001}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "sit above the ceiling of that year"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a floor that the six digits of a data file lift onto its ceiling loads
    otoole writes a CSV file at the full precision of a double and reads it back with pandas,
    which parses a long decimal to a near double. So a floor of 1.0000149999999999 beside a
    ceiling of 1.00001 would reach GNU MathProg as 1.00002 above 1.00001, which the annual
    activity check refuses. The pass writes the six digits that it compares, so both bounds
    reach the check as one number.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.0000149999999999}
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 1.00001}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "sit above the ceiling of that year"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: two fuel ports that sum past a double give a model that still loads
    Two ports of one key sum, so two ratios of 1e308 come to a number that no double holds.
    GNU MathProg refuses a datafile row of such a number as no numeric data, so the leg writes
    no row for either port.
    Given the ThermalStandard "GAS" has ext "fuel_buses" set to {"R1": 1e308, "R1/electricity": 1e308}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "come to a number that the written model cannot hold"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a storage life that the model file cannot raise a power to still loads
    SI8_SalvageValueStorageAtEndOfPeriod3 raises 1 plus the storage discount rate to the power
    of the storage life. The written model states DepreciationMethod 1 and a storage rate of
    0.05, so that constraint runs and a life of 20000 years overflows its power.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" has ext "energy_overnight_cost" set to 50000.0
    And the EnergyReservoirStorage "PHS" has ext "lifetime_years" set to 20000.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a life that the model file cannot raise the discount rate to"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a demand whose rate over the year the written model cannot hold still loads
    EQ_SpecifiedDemand divides the annual demand of a fuel by the YearSplit of a timeslice, so
    the rate of that timeslice is the megawatts of its hour times the 8760 of a year. A load of
    6e304 MW states an annual demand that the written model cannot hold, and its own value is
    a number that a double holds, so only the range of a written number leaves it out.
    Given the system contains a PowerLoad "huge" on bus "R1/electricity" with max_active_power 6e304
    And the PowerLoad "huge" has a max_active_power series 0.1 0.2 0.3 0.4
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "row(s) of the written model state a number that GNU MathProg cannot hold"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a capital cost that the written model cannot hold still loads
    CC1_UndiscountedCapitalInvestment multiplies CapitalCost by CapitalRecoveryFactor, which
    the model file states from the discount rate and the life. A cost of 1e308 is a number
    that a double holds and a product that GNU MathProg refuses.
    Given the ThermalStandard "GAS" has ext "overnight_cost_per_mw" set to 1e308
    And the ThermalStandard "GAS" has ext "lifetime_years" set to 0.5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "come to a number that the written model cannot hold"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a floor of the horizon below 0 still loads where no year states a floor
    The model period activity check sums the floors of the years that state one, and a sum of
    no year is 0. So a floor of the whole horizon below 0 fails that check although no year of
    the technology states a floor at all.
    Given the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to -10.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a bound that GNU MathProg reads as 0 gives a model that still loads
    The reader of GNU MathProg reads a magnitude below 2.22507e-308, the smallest double other
    than a subnormal one, as 0. So the model period activity check reads a floor of -2e-308 as
    0 and skips it, and the sum of the years is the 1e-307 of the other year alone. A floor of
    the whole horizon of 8e-308 sits above that sum in the arithmetic of a double and below it
    in the arithmetic of GNU MathProg, so the leg drops it and the check holds.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1e-307, "2021": -2e-308}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 8e-308
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: a bound whose six digits fall under that threshold also loads
    The data file states six significant digits of a bound, and those six digits can fall
    below the threshold where the number itself sits on it. A floor of
    -2.2250738585072014e-308 reaches the data file as -2.22507e-308, which GNU MathProg reads
    as 0, so the leg reads the digits of the data file and not the number of the source.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1e-307, "2021": -2.2250738585072014e-308}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 8e-308
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg

  Scenario: floors that cross their horizon only after otoole rounds them still load
    otoole writes a data file with six significant digits, so two floors of 1.000006 reach GNU
    MathProg as 1.00001 each and sum to 2.00002. A floor of the whole horizon of 2.000013
    reaches it as 2.00001, which sits below that sum, so the check fails on the numbers that
    the data file states and not on the numbers that the sidecar states.
    Given the ThermalStandard "GAS" has ext "e_sum_min" set to {"2020": 1.000006, "2021": 1.000006}
    And the ThermalStandard "GAS" has ext "e_sum_min_horizon" set to 2.000013
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "floor(s) of the whole horizon sit below the sum of the floors of the years"
    And the otoole model of config "outputs/model/config.yaml" and directory "outputs/model/csv" loads under GNU MathProg
