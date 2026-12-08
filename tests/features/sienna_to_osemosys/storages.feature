@slow @fork_unsafe
Feature: sienna-to-osemosys-csv turns each Sienna storage into an OSeMOSYS storage
  A Sienna `EnergyReservoirStorage` holds its energy, its power and its two efficiencies on
  one component. OSeMOSYS holds the energy on a member of the `STORAGE` set, and it gives that
  member its power through one technology that charges it and one technology that discharges
  it. So the leg writes one storage and the two technologies that it needs.

  The forward leg merged the activity ratio of each technology with the storage link of that
  technology into one efficiency, so this leg writes each link as 1 and the whole efficiency
  as the activity ratio.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: a storage gives one STORAGE member and the two technologies that move its energy
    The energy of the storage is its `storage_capacity` in hours times its base power, and the
    two technologies take the name of the storage with `_charge` and `_discharge` after it.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 2 rows
    And the otoole CSV file "outputs/model/csv/TechnologyToStorage.csv" states the values:
      | REGION | TECHNOLOGY | STORAGE | MODE_OF_OPERATION | VALUE |
      | R1     | PHS_charge | PHS     | 1                 | 1     |
    And the otoole CSV file "outputs/model/csv/TechnologyFromStorage.csv" states the values:
      | REGION | TECHNOLOGY    | STORAGE | MODE_OF_OPERATION | VALUE |
      | R1     | PHS_discharge | PHS     | 1                 | 1     |
    And the otoole CSV file "outputs/model/csv/ResidualStorageCapacity.csv" states the values:
      | REGION | STORAGE | YEAR | VALUE |
      | R1     | PHS     | 2020 | 400   |
    And the file "decisions.md" contains "ResidualStorageCapacity"

  Scenario: each efficiency is written as the activity ratio of its own technology
    `efficiency.in` is the megawatt hours stored for each megawatt hour drawn from the bus, so
    the charging technology takes in its reciprocal. `efficiency.out` is the megawatt hours
    sent to the bus for each megawatt hour drawn from the storage.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.8 efficiency_out 0.5 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/InputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | PHS_charge | electricity | 1                 | 2020 | 1.25  |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY    | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | PHS_discharge | electricity | 1                 | 2020 | 0.5   |

  Scenario: each power limit gives the fleet of its own technology
    A Sienna power limit is a share of the base power of the storage, and OSeMOSYS states the
    fleet of a technology in the unit of its activity, which is a megawatt hour of the energy
    of the storage.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 0.6 output_max 0.8 efficiency_in 0.8 efficiency_out 0.5 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY    | YEAR | VALUE |
      | R1     | PHS_charge    | 2020 | 48    |
      | R1     | PHS_discharge | 2020 | 160   |

  Scenario: the level that the storage starts at becomes StorageLevelStart
    Sienna states the level as a share of the energy of the storage, and OSeMOSYS states it as
    the megawatt hours in the storage at the start of the model period.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.25 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/StorageLevelStart.csv" states the values:
      | REGION | STORAGE | VALUE |
      | R1     | PHS     | 100   |

  Scenario: the lowest level of the storage becomes MinStorageCharge
    Sienna holds the lowest level as a share of the energy of the storage, which is the share
    that OSeMOSYS states.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" states "storage_level_limits" set to {"min": 0.2, "max": 1.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/MinStorageCharge.csv" states the values:
      | REGION | STORAGE | YEAR | VALUE |
      | R1     | PHS     | 2020 | 0.2   |

  Scenario: a lowest level of 0 is the default of the parameter, so it gets no row
    OSeMOSYS reads the default where a model states no row, so a storage that may empty writes
    no `MinStorageCharge` row.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/MinStorageCharge.csv" holds no row

  Scenario: the build cost and the life of the storage come from its record
    OSeMOSYS prices the energy of a storage and not its power, and no Sienna field holds that
    price, so the `storage` record of the sidecar carries both values.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" has ext "energy_overnight_cost" set to 50000.0
    And the EnergyReservoirStorage "PHS" has ext "lifetime_years" set to 30.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapitalCostStorage.csv" states the values:
      | REGION | STORAGE | YEAR | VALUE |
      | R1     | PHS     | 2020 | 50000 |
    And the otoole CSV file "outputs/model/csv/OperationalLifeStorage.csv" states the values:
      | REGION | STORAGE | VALUE |
      | R1     | PHS     | 30    |

  Scenario: a record field that this leg does not read is reported
    The record of a storage holds the fixed cost of its discharging technology and the share of
    its rating in each hour, and this leg reads neither. Nothing of a model goes out in
    silence, so the general report of the sidecar names each one.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" has ext "fom_charge_per_mw_year" set to 1200.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "field(s) of extension records reach no mapping and no relay"
    And the file "decisions.md" contains "fom_charge_per_mw_year"

  Scenario: a storage life the model file cannot raise a power to reaches no row
    SI8_SalvageValueStorageAtEndOfPeriod3 raises 1 plus the storage discount rate to the power
    of the storage life. The written model states DepreciationMethod 1 and a storage rate of
    0.05, so that constraint runs and the longest life that GNU MathProg holds is 14533.1
    years. So the leg writes that life and leaves a life of 20000 out.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" has ext "energy_overnight_cost" set to 50000.0
    And the EnergyReservoirStorage "PHS" has ext "lifetime_years" set to 14533.1
    And the system contains an EnergyReservoirStorage "CAES" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "CAES" has ext "energy_overnight_cost" set to 50000.0
    And the EnergyReservoirStorage "CAES" has ext "lifetime_years" set to 20000.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/OperationalLifeStorage.csv" states the values:
      | REGION | STORAGE | VALUE   |
      | R1     | PHS     | 14533.1 |
    And the log contains "state a life that the model file cannot raise the discount rate to"
    And the file "decisions.md" contains "which a life above 14533.1 overflows"

  Scenario: a storage with no record keeps its ratings, and each absent field is reported
    The record holds the two values that no Sienna field states, so a system with no record
    still gives the storage and reports what the written model takes the default for.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualStorageCapacity.csv" states the values:
      | REGION | STORAGE | YEAR | VALUE |
      | R1     | PHS     | 2020 | 400   |
    And the otoole CSV file "outputs/model/csv/CapitalCostStorage.csv" holds no row
    And the otoole CSV file "outputs/model/csv/OperationalLifeStorage.csv" holds no row
    And the file "decisions.md" contains "extensions.energy_overnight_cost"
    And the file "decisions.md" contains "extensions.lifetime_years"

  Scenario: a storage whose power basis this reader does not read is left out
    The power limits of a storage are a share of its base power, so a storage on another power
    basis states its limits in megawatts and reading them as shares would write a number
    nobody meant.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" states "power_units" set to "NATURAL_UNITS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the file "decisions.md" contains "PHS"
    And the log contains "1 storage(s) state a power basis this reader does not read"

  Scenario: a storage whose technology name another component holds is left out
    The leg names the technology that charges a storage `<storage>_charge`, and no Sienna field
    states that name, so a generator can already hold it. One technology of both components
    would take the charging rows of the storage and the output rows of the generator, and no
    row of the written model shows that.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the system contains a ThermalStandard "PHS_charge" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE      |
      | PHS_charge |
    And the file "decisions.md" contains "another component of the system already holds one of those two names"
    And the log contains "1 storage(s) take a technology name that another component of the system holds"
    And the log does not contain "reached by more than one Sienna component"

  Scenario: a storage whose charging name a sidecar generator record holds is left out
    A `generator` record of the sidecar reaches a technology of the written model under its own
    name, because Sienna holds no component for a technology that supplies another fuel. So the
    rule reads the name of each such record beside the name of each Sienna component.
    Given the system contains a bus "R1/gas" in area "R1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the system has a generator extension record "PHS_charge" with "bus" set to "R1/gas"
    And the system has a generator extension record "PHS_charge" with "p_nom" set to 500.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE      |
      | PHS_charge |
    And the log contains "1 storage(s) take a technology name that another component of the system holds"

  Scenario: a storage keeps a name that a dropped generator record holds
    A `generator` record of no capacity that a model cannot build reaches no technology of the
    written model, so the name of that record is a name that nothing holds.
    Given the system contains a bus "R1/gas" in area "R1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the system has a generator extension record "PHS_charge" with "bus" set to "R1/gas"
    And the system has a generator extension record "PHS_charge" with "p_nom" set to 0.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" has the rows:
      | VALUE |
      | PHS   |
    And the log does not contain "1 storage(s) take a technology name that another component of the system holds"

  Scenario: a storage whose discharging name a line holds is left out
    A line reaches a technology of the written model under its own name too, so the rule reads
    the name of each line and the discharging name of each storage.
    Given the system contains a bus "R1/gas" in area "R1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the system contains a Line "PHS_discharge" from "R1/electricity" to "R1/gas" with rating 100
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE         |
      | PHS_discharge |
    And the log contains "1 storage(s) take a technology name that another component of the system holds"
    And the log does not contain "reached by more than one Sienna component"

  Scenario: a storage that holds no energy is left out
    OSeMOSYS states the level of a storage as a share of its energy, so a storage of no energy
    gives a share that is a division by zero.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 0 initial_level 0 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the log contains "1 storage(s) hold no energy"

  Scenario: a storage whose efficiency is 0 is left out
    Each efficiency becomes the activity ratio of one technology, and an efficiency of 0 gives
    a ratio that is a division by zero.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the log contains "1 storage(s) state an efficiency of 0"

  Scenario: a storage whose charging efficiency is 0 is left out
    The charging efficiency becomes the activity ratio of the charging technology as 1 divided
    by that efficiency, so an efficiency of 0 is a division by zero.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the log contains "1 storage(s) state an efficiency of 0"

  Scenario: a storage of no base power is left out
    The power limits of a storage are a share of its base power, so a base power of 0 gives a
    charging capacity and a discharging capacity of 0 and the storage moves nothing.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 0 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" holds no row
    And the log contains "1 storage(s) state no base power"

  Scenario: a storage that may fill its whole energy earns no report of its highest level
    OSeMOSYS holds the energy of a storage as one number, so a highest level below the whole
    energy reaches no parameter and the leg reports it. A storage that may fill the whole of
    its energy loses nothing, so it earns no such report.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/STORAGE.csv" has 1 rows
    And the file "decisions.md" does not contain "holds no highest level of it"

  Scenario: a storage and a generator both reach the written model
    A storage adds two technologies of its own, so the technology set holds the generator of
    the system and both of them.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has 3 rows
    And the otoole CSV file "outputs/model/csv/FUEL.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY    | YEAR | VALUE             |
      | R1     | GAS           | 2020 | 100               |
      | R1     | PHS_charge    | 2020 | 90                |
      | R1     | PHS_discharge | 2020 | 105.2631578947368 |
    And the otoole CSV file "outputs/model/csv/OutputActivityRatio.csv" states the values:
      | REGION | TECHNOLOGY    | FUEL        | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | GAS           | electricity | 1                 | 2020 | 1     |
      | R1     | PHS_discharge | electricity | 1                 | 2020 | 0.95  |

  Scenario: neither technology of a storage builds above the power limits of the storage
    The power limits of the Sienna storage bound the fleet of the charging technology and of
    the discharging one, and the default of `TotalAnnualMaxCapacityInvestment` is no limit, so
    a model could move more than those limits allow.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxCapacityInvestment.csv" states the values:
      | REGION | TECHNOLOGY     | YEAR | VALUE |
      | R1     | PHS_charge     | 2020 | 0     |
      | R1     | PHS_discharge  | 2020 | 0     |
    And the file "decisions.md" contains "new capacity of the technology would move more than those limits allow"

  Scenario: a storage that may fill only part of its energy is reported
    OSeMOSYS states the energy of a storage as one number and holds no highest level of it, so
    `ResidualStorageCapacity` is the whole energy and a run can fill more than the share that
    the component allows.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the EnergyReservoirStorage "PHS" states "storage_level_limits" set to {"min": 0.1, "max": 0.8}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualStorageCapacity.csv" states the values:
      | REGION | STORAGE | YEAR | VALUE |
      | R1     | PHS     | 2020 | 400   |
    And the file "decisions.md" contains "holds no highest level of it"
    And the file "decisions.md" contains "the 400 MWh that the storage holds, and not the 320 MWh that this share allows"

  Scenario: each storage states the rate at which it can charge and discharge
    `SC5_MaxChargeConstraint` bounds the charge of a storage by `StorageMaxChargeRate`, and
    the default of that parameter is 0, so a model that states no rate stops every storage.
    OSeMOSYS bounds an activity of a whole year there, so the rate is the fleet of the
    technology times the `CapacityToActivityUnit` of the written model, which is 8760.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 0.6 output_max 0.8 efficiency_in 0.8 efficiency_out 0.5 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/StorageMaxChargeRate.csv" states the values:
      | REGION | STORAGE | VALUE  |
      | R1     | PHS     | 420480 |
    And the otoole CSV file "outputs/model/csv/StorageMaxDischargeRate.csv" states the values:
      | REGION | STORAGE | VALUE   |
      | R1     | PHS     | 1401600 |
    And the file "decisions.md" contains "OSeMOSYS bounds the charge of a storage by an activity of a whole year"
