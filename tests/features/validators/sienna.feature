@slow @fork_unsafe
Feature: the sienna-to-osemosys-csv pipeline reports each fuel that nothing supplies
  OSeMOSYS states no unserved energy variable, so a region that cannot meet its demand for a
  fuel makes the whole written model infeasible. A Sienna bus is one OSeMOSYS region and one
  OSeMOSYS fuel, so a bus that a demand sits on and that nothing supplies is a fuel with no
  producer.

  The validator reads the system and names each such fuel. The finding is a WARNING, because a
  model's data never stops a translation: the written model holds what the system holds, and
  the user chooses what to add.

  A Sienna system that a tz-oss-interop OSeMOSYS run wrote carries a `generator` record for
  each producer of a fuel that is not electricity, including a producer that its own model
  cannot run, so the validator finds no fault in it. A system from another source carries no
  such record, and that is the case below.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: a bus whose load has a generator passes with a clean report
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" exists
    And the file "validation-report.md" contains "No validation issues found."

  Scenario: a bus whose load has no generator is a warning that names the fuel
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R1/electricity |  |  | has a demand and no component or record that supplies it, so an OSeMOSYS model of this system cannot meet that demand and does not solve | sienna_fuel_supply |"
    And the log contains "1 fuel(s) have a demand and nothing that supplies them, so a written OSeMOSYS model does not solve. Fuels: R1/electricity"

  Scenario: a line that joins two regions supplies neither of its buses
    OSeMOSYS keys a technology by one region, so the leg writes no technology for a line whose
    two buses balance in two regions. That line moves nothing in the written model, and the bus
    that it reaches still has no producer.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system contains a ThermalStandard "GAS" on bus "R2/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a Line "R2-R1" from "R2/electricity" to "R1/electricity" with rating 50
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R1/electricity |"
    And the log contains "Fuels: R1/electricity"

  Scenario: a transformer supplies neither of its buses
    The leg writes no technology for a transformer, so a transformer moves nothing in the
    written model and the bus that it reaches still has no producer.
    Given the system contains a bus "R1/transmission" in area "R1"
    And the system contains a ThermalStandard "GAS" on bus "R1/transmission" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a transformer "T1" from "R1/transmission" to "R1/electricity" with rating 50 r 0.01 x 0.1
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R1/electricity |"
    And the log contains "Fuels: R1/electricity"

  Scenario: a storage supplies no bus of its own
    A storage puts out no more energy over a year than it took in, so a bus that holds a
    demand and a storage alone still has no producer.
    Given the system contains an EnergyReservoirStorage "BATT" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R1/electricity |"
    And the log contains "Fuels: R1/electricity"

  Scenario: a line inside one region supplies the bus that it reaches
    A line between two fuels of one region is one OSeMOSYS technology, and it supplies the fuel
    at each of its two ends.
    Given the system contains a bus "R1/transmission" in area "R1"
    And the system contains a ThermalStandard "GAS" on bus "R1/transmission" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system contains a Line "R1-transmission" from "R1/transmission" to "R1/electricity" with rating 50
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "No validation issues found."

  Scenario: a demand for a fuel that only the sidecar holds needs a producer that only the sidecar holds
    A fuel that is not electricity travels as a `load` record on its own bus, and its producer
    as a `generator` record on the same bus. A relayed producer of 0 MW that a model may build
    is a producer too.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a bus extension record "R1/gas" with "location" set to "R1"
    And the system has a load extension record "gas" with "bus" set to "R1/gas"
    And the system has a load extension record "gas" with "p_set" set to 10.0
    And the system has a generator extension record "R1/gas supply" with "bus" set to "R1/gas"
    And the system has a generator extension record "R1/gas supply" with "p_nom" set to 0.0
    And the system has a generator extension record "R1/gas supply" with "p_nom_extendable" set to true
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "No validation issues found."

  Scenario: a demand for a fuel that only the sidecar holds and that nothing supplies is a warning
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a bus extension record "R1/gas" with "location" set to "R1"
    And the system has a load extension record "gas" with "bus" set to "R1/gas"
    And the system has a load extension record "gas" with "p_set" set to 10.0
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R1/gas |  |  | has a demand and no component"
    And the log contains "Fuels: R1/gas"

  Scenario: a conversion record that puts a fuel out supplies the bus of that fuel
    A conversion takes one fuel in at bus0 and puts another out at bus1, so it supplies bus1
    and not bus0. The share of the fuel that reaches bus1 is the `efficiency` of the record.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a bus extension record "R1/gas" with "location" set to "R1"
    And the system has a load extension record "gas" with "bus" set to "R1/gas"
    And the system has a load extension record "gas" with "p_set" set to 10.0
    And the system has a conversion extension record "R1/gasifier" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "R1/gasifier" with "bus1" set to "R1/gas"
    And the system has a conversion extension record "R1/gasifier" with "efficiency" set to 0.8
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "No validation issues found."

  Scenario: a demand on a bus that states no fuel reads the balance of the bus that states one
    The written model balances a fuel over a region, and a bus named `R1` reaches the
    electricity of `R1`, as `R1/electricity` does. So the generator on `R1/electricity`
    supplies the demand of the record on `R1`, and the validator compares the balance of each
    bus and not its name.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a load extension record "spare" with "bus" set to "R1"
    And the system has a load extension record "spare" with "p_set" set to 10.0
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "No validation issues found."

  Scenario: an output bus of another region supplies nothing
    OSeMOSYS keys each activity ratio of a technology by the region of that technology, so the
    leg writes no output for a port of another region. The validator reads the ports the same
    way, or a fuel that nothing supplies passes it.
    Given the system contains an area "R2"
    And the system contains a bus "R2/gas" in area "R2"
    And the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "output_buses" set to {"R2/gas": 0.5}
    And the system has a load extension record "gas" with "bus" set to "R2/gas"
    And the system has a load extension record "gas" with "p_set" set to 10.0
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "R2/gas"
    And the log contains "have a demand and nothing that supplies them"

  Scenario: a conversion record that states no efficiency supplies nothing
    The leg writes the output of `bus1` only where the record states the share that reaches
    it, so a record of no `efficiency` puts no fuel out and the demand of that bus is unmet.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a bus extension record "R1/gas" with "location" set to "R1"
    And the system has a load extension record "gas" with "bus" set to "R1/gas"
    And the system has a load extension record "gas" with "p_set" set to 10.0
    And the system has a conversion extension record "R1/gasifier" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "R1/gasifier" with "bus1" set to "R1/gas"
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R1/gas |  |  | has a demand and no component"

  Scenario: a generator record that puts a further fuel out supplies the bus of that fuel
    A plant can put a fuel out at a bus that is not its own, which its `output_buses` states.
    A share above 0 is a fuel that the plant supplies, so the demand of that bus is met.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a bus extension record "R1/heat" with "location" set to "R1"
    And the ThermalStandard "GAS" has ext "output_buses" set to {"R1/heat": 0.4}
    And the system has a load extension record "heat" with "bus" set to "R1/heat"
    And the system has a load extension record "heat" with "p_set" set to 10.0
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "No validation issues found."

  Scenario: a conversion port of another region supplies nothing of the region of its technology
    The leg writes a technology in the region of `bus0` and an output activity ratio only for
    a port whose bus balances in that region, so a port of another region supplies nothing and
    a demand on its bus is unmet.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a bus extension record "R2/heat" with "location" set to "R2"
    And the system has a load extension record "heat" with "bus" set to "R2/heat"
    And the system has a load extension record "heat" with "p_set" set to 10.0
    And the system has a conversion extension record "R1/gasifier" with "bus0" set to "R1/coal"
    And the system has a conversion extension record "R1/gasifier" with "bus1" set to "R1/gas"
    And the system has a conversion extension record "R1/gasifier" with "efficiency" set to 0.8
    And the system has a conversion extension record "R1/gasifier" with "bus2" set to "R2/heat"
    And the system has a conversion extension record "R1/gasifier" with "efficiency2" set to 0.1
    When I validate the Sienna system against the pipeline "sienna-to-osemosys-csv"
    Then the file "validation-report.md" contains "| WARNING | fuel | R2/heat |  |  | has a demand and no component"
