@slow @fork_unsafe
Feature: sienna-to-osemosys-csv reports each part of a Sienna system that it cannot hold
  OSeMOSYS balances each fuel over a region and a timeslice. It holds no voltage, so a
  transformer that steps between two voltages of one region moves nothing that the model
  states. It holds no reserve of its own, so a component that contributes to a service states
  nothing that a parameter keys, and a supplemental attribute such as a forced outage states
  nothing either.

  The source stages each of these, so nothing of a model is left out in silence: each one
  reaches `decisions.md` and one warning of the console.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a bus "R1/distribution" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: a transformer between two voltages of one region is reported and left out
    Given the system contains a transformer "T1" from "R1/electricity" to "R1/distribution" with rating 100 r 0.01 x 0.1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "a transformer between two voltages of one region"
    And the log contains "1 transformer(s) step between two voltages"

  Scenario: a reserve and the contribution of a generator to it are reported and left out
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains an OnlineReserve "spin_up" in direction UP
    And the ThermalStandard "GAS" contributes to the OnlineReserve "spin_up"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "the written model holds no technology, no fuel and no storage for a component of this type"
    And the log contains "1 OnlineReserve(s) have no OSeMOSYS counterpart"
    And the log contains "1 component(s) contribute to a service of the type OnlineReserve"

  Scenario: a forced outage of a generator is reported and left out
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has a forced outage of 600 minutes at probability 0.0001
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "OSeMOSYS holds no supplemental attribute of a technology"
    And the log contains "1 component(s) state an attribute of the type GeometricDistributionForcedOutage"

  Scenario: two components that reach one member of the TECHNOLOGY set are reported
    PowerSystems.jl names a component once for each concrete type, and OSeMOSYS holds one flat
    set of technologies. So two components of one name reach one member of that set, and the
    rows of each join the rows of the other.
    Given the system contains a ThermalStandard "UNIT" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a RenewableDispatch "UNIT" on bus "R1/electricity" with base_power 50 rating 50 active_power 0 marginal_cost 0 prime_mover "WT"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "1 member(s) of a set of the written model are reached by more than one Sienna component"
    And the file "decisions.md" contains "reach this technology of the written model"
    And the otoole CSV file "outputs/model/csv/ResidualCapacity.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | UNIT       | 2020 | 100   |
    And the log contains "value(s) repeat a key that an earlier row of the same table already states"
    And the file "decisions.md" contains "the written model gives one key one value"
    And the file "decisions.md" contains "an earlier row of residual_capacity already states 100.0 at this key"
    And the file "decisions.md" contains "osemosys.ResidualCapacity.R1/UNIT/2020` = 50.0"

  Scenario: a load and a generator of one name reach two kinds of member and are no clash
    A demand is keyed by the region and the fuel of its bus, so the name of a load reaches no
    member of the technology set and no member of the storage set.
    Given the system contains a ThermalStandard "UNIT" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a PowerLoad "UNIT" on bus "R1/electricity" with max_active_power 50
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "reached by more than one Sienna component"

  Scenario: two loads of one name are reported, because the demand reads the name alone
    The leg reads the hours of a load by its name, so two loads of one name count the energy
    of each against the demand of both. PowerSystems.jl names a component once for each
    concrete type, so two loads of one name are a system that it holds.
    Given the system contains a PowerLoad "UNIT" on bus "R1/electricity" with max_active_power 50
    And the system contains a PowerLoad "UNIT" on bus "R1/electricity" with max_active_power 20
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "1 member(s) of a set of the written model are reached by more than one Sienna component"
    And the file "decisions.md" contains "reach this demand of the written model"

  Scenario: a name that the leg derives and a component of that name give one report
    The leg names the charging technology of a storage `<storage>_charge`, so a generator of
    that name would reach the same member of the one flat set of technologies. The storage
    group leaves that storage out, so one component reaches the member and this report names
    no clash.
    Given the system contains an EnergyReservoirStorage "B" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the system contains a ThermalStandard "B_charge" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "member(s) of a set of the written model are reached by more than one Sienna component"
    And the log contains "1 storage(s) take a technology name that another component of the system holds"

  Scenario: a generator record and a line of one name are reported
    A `generator` record of the sidecar that states a bus reaches a technology of the written
    model under its own name, and a Sienna line reaches one under its own name too. The one
    flat set of technologies holds one member for the two of them.
    Given the system contains a bus "R1/gas" in area "R1"
    And the system contains a Line "L1" from "R1/electricity" to "R1/gas" with rating 100
    And the system has a generator extension record "L1" with "bus" set to "R1/gas"
    And the system has a generator extension record "L1" with "p_nom" set to 50.0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "1 member(s) of a set of the written model are reached by more than one Sienna component"
    And the file "decisions.md" contains "reach this technology of the written model"

  Scenario: a conversion record and a generator of one name are reported
    A `conversion` record of the sidecar states a technology that no Sienna component holds, so
    a generator of the name of such a record reaches the same member of the one flat set of
    technologies.
    Given the system contains a ThermalStandard "GASIFIER" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a conversion extension record "GASIFIER" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "GASIFIER" with "bus1" set to "R1/gas"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "1 member(s) of a set of the written model are reached by more than one Sienna component"
    And the file "decisions.md" contains "reach this technology of the written model"

  Scenario: a conversion record that holds the derived name of a storage leaves the storage out
    The leg names the charging technology of a storage `<storage>_charge`, and a `conversion`
    record of that name already states a technology of the written model, so the storage group
    leaves that storage out and this report names no clash.
    Given the system contains an EnergyReservoirStorage "B" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    And the system has a conversion extension record "B_charge" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "B_charge" with "bus1" set to "R1/gas"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "1 storage(s) take a technology name that another component of the system holds"
    And the log does not contain "member(s) of a set of the written model are reached by more than one Sienna component"
