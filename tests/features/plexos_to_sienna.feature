@slow @fork_unsafe
Feature: PLEXOS to Sienna, in one hop
  plexos-to-sienna is a simple pipeline. One step, plexos_to_sienna_map_components,
  reads the PLEXOS tables the source stages and writes the Sienna tables the sink
  needs. No PyPSA file and no PyPSA table sits in the middle, so the decisions
  report names no PyPSA pipeline and no PyPSA step.

  The user answers one mappings file, written in PLEXOS words. The step reads that
  file itself, so nothing derives a PyPSA carrier on the way.

  What the scenarios pin down is the translation: every Sienna component comes from
  one hop, and the report says so. A PLEXOS value Sienna has no field for reaches
  the extensions sidecar beside the system file, rather than being lost.

  Scenario: the pipeline runs from a PLEXOS XML through to a Sienna system JSON
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Min Up Time=6"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as valid JSON
    And the file "outputs/system.json" parses as JSON with 1 component of type "ACBus"
    And the file "outputs/system.json" parses as JSON with 1 component of type "ThermalStandard"
    And the file "outputs/system.json" parses as JSON with component "ThermalStandard" named "GasPlant" having "active_power_limits.max" set to 500.0
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "North_Node" having "base_voltage" set to 1.0
    And every "ThermalStandard" component in the written Sienna system is valid SiennaSchemas 0.2
    And the written Sienna system is a valid SiennaSchemas 0.2 document
    And the written Sienna system has a valid SiennaSchemas 0.2 envelope
    And the file "outputs/network.nc" does not exist
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "North_Node" having "id" set to 1
    And the file "outputs/system.json" parses as JSON with component "ThermalStandard" named "GasPlant" having "id" set to 2
    And the component ids in the written Sienna system are unique
    And the run wrote "outputs/extensions.json" into the project exactly once
    And the file "decisions.md" contains "| plexos-to-sienna | plexos_to_sienna_map_generators |"
    And the file "decisions.md" does not contain "plexos-to-pypsa"
    And the file "decisions.md" does not contain "pypsa-to-sienna"

  Scenario: a reserve Sienna has no component for reaches the extensions sidecar
    PLEXOS has reserves and sienna_constants.py names no Sienna reserve component, so the step
    writes the record into the extensions sidecar beside the system file rather than building
    a component. The reserve reaches a file the user keeps.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Min Up Time=6"
    And the model contains reserve "SpinningReserve" of type 1 requiring 60 from generators "GasPlant"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/extensions.json" parses as JSON reserve extension record for "SpinningReserve" having "requirement_mw" set to 60.0
    And the file "outputs/extensions.json" parses as JSON reserve extension record for "SpinningReserve" having "contributing_generators" set to ["GasPlant"]
    And the file "outputs/extensions.json" parses as JSON reserve extension record for "SpinningReserve" having "direction" set to "up"

  Scenario: a line value in a data file that did not stage is left out, not guessed
    The XML file holds a placeholder beside a value that reads a data file. Here the package
    omits the file, so the placeholder is all the run has. The line keeps the translator
    default for each such field, and the report says why, rather than a reactance of zero
    and a rating of 1e30 that the model never stated.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North" with voltage 220
    And the model contains node "South_Node" in region "North" with voltage 220
    And the model contains line "NS" from "North_Node" to "South_Node" with no flow limits
    And the model states line "NS" property "Resistance" as 0.01
    And the model names data file "LineValues" at "profiles/line_values.csv" but the package omits it
    And line "NS" has property "Reactance" of 0 from data file "LineValues"
    And line "NS" has property "Max Rating" of 1e30 from data file "LineValues"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "Line"
    And the file "outputs/system.json" parses as JSON with component "Line" named "NS" having "rating" set to 0.0
    And the file "outputs/system.json" parses as JSON with component "Line" named "NS" having "r" set to 0.01
    And the file "decisions.md" contains "Reactance is in a data file that did not stage"
    And the file "decisions.md" contains "Max Rating is in a data file that did not stage"
    And the log contains "1 Line(s) read Reactance from a data file that did not stage"

  Scenario: a line between two Nodes of different voltage becomes a transformer
    PowerSystems.jl refuses a Line whose two endpoint buses hold different base voltages, and
    says the data looks like transformer data. So a PLEXOS Line that states impedance between
    two Nodes of different voltage becomes a TwoWindingTransformer and the TransformerCircuit
    that holds its electrical data. PLEXOS states an impedance in per unit, so the value passes
    through, and base_voltage_primary states the from-Node voltage.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "High_Node" in region "North" with voltage 220
    And the model contains node "Low_Node" in region "North" with voltage 110
    And the model contains line "Step" from "High_Node" to "Low_Node" with no flow limits
    And the model states line "Step" property "Resistance" as 0.01
    And the model states line "Step" property "Reactance" as 0.1
    And the model states line "Step" property "Max Rating" as 200
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "TwoWindingTransformer"
    And the file "outputs/system.json" parses as JSON with 1 component of type "TransformerCircuit"
    And the file "outputs/system.json" parses as JSON with 0 components of type "Line"
    And the written Sienna transformer "Step" names a circuit with "base_voltage_primary" set to 220.0
    And the written Sienna transformer "Step" names a circuit with "base_voltage_secondary" set to 110.0
    And the written Sienna transformer "Step" names a circuit with "r" set to 0.01
    And the written Sienna transformer "Step" names a circuit with "x" set to 0.1
    And the written Sienna transformer "Step" names a circuit with "rating" set to 2.0
    And the written Sienna transformer "Step" names a circuit with "tap" set to 1.0
    And the written Sienna transformer "Step" names a circuit with "power_units" set to "COMPONENT_BASE"
    And the written Sienna system is a valid SiennaSchemas 0.2 document
    And the component ids in the written Sienna system are unique
    And the file "decisions.md" contains "the stated Voltage of each endpoint Node"

  Scenario: each field of a line sidecar record names the PLEXOS value behind it
    SiennaSchemas holds no length, no circuit count and no flag that lifts a limit off a
    line, so each one travels in the sidecar. The report names the PLEXOS value behind each
    of them, so a reader can trace an s_max_pu of a million back to the Enforce Limits of
    Never that asked for it.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North" with voltage 220
    And the model contains node "South_Node" in region "North" with voltage 220
    And the model contains line "NS" from "North_Node" to "South_Node" with no flow limits
    And the model states line "NS" property "Resistance" as 4.84
    And the model states line "NS" property "Reactance" as 9.68
    And the model states line "NS" property "Max Rating" as 200
    And the model states line "NS" property "Length" as 120
    And the model states line "NS" property "Circuits" as 2
    And the model states line "NS" property "Enforce Limits" as 0
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "decisions.md" contains "| `plexos.Line.NS.Enforce Limits` = 0.0 | `sienna.Line.NS.extensions.s_max_pu` = 1000000.0 | an Enforce Limits of Never, which lifts the rating off the line as a multiple of it |"
    And the file "decisions.md" contains "| `plexos.Line.NS.Length` = 120.0 km | `sienna.Line.NS.extensions.length` = 120.0 km | the line Length |"
    And the file "decisions.md" contains "| `plexos.Line.NS.Circuits` = 2.0 | `sienna.Line.NS.extensions.num_parallel` = 2.0 | the line Circuits |"

  Scenario: a line between two Nodes of one voltage stays a Line
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North" with voltage 220
    And the model contains node "South_Node" in region "North" with voltage 220
    And the model contains line "NS" from "North_Node" to "South_Node" with no flow limits
    And the model states line "NS" property "Resistance" as 4.84
    And the model states line "NS" property "Reactance" as 9.68
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "Line"
    And the file "outputs/system.json" parses as JSON with 0 components of type "TwoWindingTransformer"
    And the written Sienna system is a valid SiennaSchemas 0.2 document

  Scenario: a line whose endpoint Node states no voltage stays a Line
    A Node that states no Voltage takes the Sienna default of 1.0 kV. A 220 kV Node joined to
    such a Node would read as a 220 to 1 transformer, which the model never stated, so the
    line stays a Line.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North" with voltage 220
    And the model contains node "Quiet_Node" in region "North"
    And the model contains line "NQ" from "North_Node" to "Quiet_Node" with no flow limits
    And the model states line "NQ" property "Resistance" as 4.84
    And the model states line "NQ" property "Reactance" as 9.68
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "Line"
    And the file "outputs/system.json" parses as JSON with 0 components of type "TwoWindingTransformer"
    And the written Sienna system is a valid SiennaSchemas 0.2 document

  Scenario: a node voltage in a data file that did not stage is left out, not guessed
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model names data file "Voltages" at "profiles/voltages.csv" but the package omits it
    And node "North_Node" has property "Voltage" of 0 from data file "Voltages"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "North_Node" having "base_voltage" set to 1.0
    And the file "decisions.md" contains "Voltage is in a data file that did not stage"
    And the log contains "1 Node(s) read Voltage from a data file that did not stage"

  Scenario: a reserve whose requirement varies writes its companion beside the sidecar
    A requirement that changes each snapshot is too big for the record, so it travels in a
    parquet beside the sidecar. The record points at that file by name, so the run has to
    write the file as well or the record would name a companion that is not there.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "SystemLoad" at "profiles/load.csv" with hourly values "1000, 2000, 3000"
    And the model contains region load "North" with peak 3000 from data file "SystemLoad"
    And the model contains variable "SystemLoadShare" profiling data file "SystemLoad"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model contains reserve "SpinningReserve" of type 1 taking share 0.05 of variable "SystemLoadShare" from generators "GasPlant"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/extensions.json" parses as JSON reserve extension record for "SpinningReserve" having "requirement_series" set to "reserves.parquet"
    And the file "outputs/reserves.parquet" exists

  Scenario: a generator whose capacity a data file dates by object reaches Sienna
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=0, Heat Rate=9"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME     | YEAR | MONTH | DAY | VALUE |
      | GasPlant | 2026 | 1     | 1   | 450   |
    And generator "GasPlant" has property "Max Capacity" from data file "Capacities"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ThermalStandard" named "GasPlant" having "active_power_limits.max" set to 450.0

  Scenario: a generator whose Max Capacity reads an hourly data file reaches Sienna
    The file states the capacity in megawatts at each hour, so the peak of the file rates
    the generator and each hour rides as a share of that peak.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains data file "Capacities" at "profiles/capacity.csv" with hourly values "60, 100, 80"
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=0, Heat Rate=9"
    And generator "GasPlant" has property "Max Capacity" from data file "Capacities"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ThermalStandard" named "GasPlant" having "active_power_limits.max" set to 100.0
    And the h5 file "outputs/system_time_series_storage.h5" has a time series for component "ThermalStandard" named "GasPlant" attribute "max_active_power" with values 60 100 80
    And the log does not contain "read Max Capacity from a data file"

  Scenario: the report names the fuel behind a generator's Sienna type
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "decisions.md" contains "| plexos-to-sienna | plexos_to_sienna_map_generators |"
    And the file "decisions.md" contains "Natural Gas"
    And the file "decisions.md" does not contain "derive-plexos-sienna-mappings"

  Scenario: a Battery gets its Sienna type from the translator's default, which the user's file never names
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains battery "HouseBattery" on node "North_Node" with max_power 100 capacity 200 charge_efficiency 81 initial_soc 50
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "EnergyReservoirStorage"
    And the file "outputs/system.json" parses as JSON with component "EnergyReservoirStorage" named "HouseBattery" having "prime_mover_type" set to "BA"

  Scenario: a fuel the mappings file does not name leaves its generator out, and the run completes
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains fuel "Peat" with price 8
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model contains generator "PeatPlant" with "node=North_Node, fuel=Peat, Max Capacity=200, Heat Rate=12"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "ThermalStandard"
    And the file "decisions.md" contains "`plexos.Generator.PeatPlant`"
    And the file "decisions.md" contains "fuel='Peat': the user mappings file names no such carrier"

  Scenario: a Fuel and a generator category of one name give one carrier
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "HVO" with price 40
    And the model contains generator "Engine" with "node=North_Node, fuel=HVO, Max Capacity=20, Heat Rate=10"
    And the model contains generator "Peaker" with "node=North_Node, category=HVO, Max Capacity=30"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type      | sienna_prime_mover_type |
      | fuel           | HVO         | ThermalStandard       | OTHER_BIOMASS_LIQUIDS | IC                      |
      | category       | HVO         | ThermalStandard       | OTHER_BIOMASS_LIQUIDS | IC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 2 components of type "ThermalStandard"

  Scenario: a Fuel and a category of one name disagreeing is refused, naming the carrier
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "HVO" with price 40
    And the model contains generator "Engine" with "node=North_Node, fuel=HVO, Max Capacity=20, Heat Rate=10"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type      | sienna_prime_mover_type |
      | fuel           | HVO         | ThermalStandard       | OTHER_BIOMASS_LIQUIDS | IC                      |
      | category       | HVO         | ThermalStandard       | DISTILLATE_FUEL_OIL   | GT                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the printed output contains "gives the carrier 'HVO' two different Sienna targets"
    And the file "outputs/system.json" does not exist

  Scenario: the validation run reads the three files the pipeline wrote
    The product of the pipeline is the Sienna system. A person proves that system dispatches by
    running sienna-to-power-simulations over it and solving the result, which is a separate
    run rather than a third leg of the chain.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains data file "OutageProfile" at "profiles/outage.csv" with hourly values "500, 400, 500"
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Min Up Time=6, Start Cost=1000, Rating=file:OutageProfile"
    And the model contains data file "LoadProfile" at "profiles/load.csv" with hourly values "100, 200, 300"
    And the model contains region load "North" with peak 300 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    And I run the validation chain over "outputs/system.json" writing "outputs/power_simulations_system.json"
    Then the file "outputs/power_simulations_system.json" parses as valid JSON
    And the PS.jl system "outputs/power_simulations_system.json" contains 1 component of type "ThermalStandard"
    And the PS.jl system "outputs/power_simulations_system.json" component "ThermalStandard" named "GasPlant" has field "time_limits" equal to {"up": 6.0, "down": 0.0}
    And the H5 sidecar "outputs/power_simulations_system_time_series.h5" with system "outputs/power_simulations_system.json" has a time series association for "ThermalStandard" component "GasPlant"
    And every time series association in the written Sienna system is valid SiennaSchemas 0.2

  Scenario: a generator availability series is stored in megawatts and labelled as natural units
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains data file "OutageProfile" at "profiles/outage.csv" with hourly values "500, 400, 500"
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Rating=file:OutageProfile"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON where TimeSeriesAssociation for component "ThermalStandard" owner id 2 has unit_system "NATURAL_UNITS"
    And the h5 file "outputs/system_time_series_storage.h5" has a time series for component "ThermalStandard" named "GasPlant" attribute "max_active_power" with values 500 400 500

  Scenario: a load profile that peaks at zero and falls below it is left out, and the warning names it
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "LoadProfile" at "profiles/load.csv" with hourly values "-100, -50, 0"
    And the model contains region load "North" with peak 0 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON where array "time_series_associations" has length 0
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_load" having "max_active_power" set to 0.0
    And the file "decisions.md" contains "the profile peaks at 0 MW and falls below it, so its max_active_power of 0 scales nothing and the profile is left out"
    And the file "decisions.md" does not contain "file-backed Load profile -> a max_active_power time series"
    And the log contains "1 load profile(s) peak at 0 MW and fall below it, so no max_active_power scales them and each is left out: North_load"

  Scenario: a positive Min Flow states the forward minimum of the branch
    PLEXOS states a flow the line must carry as a positive Min Flow, and a Sienna branch holds
    that number as the from-to minimum of its operational flow limit.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North_Node" in region "Grid" with voltage 230
    And the model contains node "South_Node" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North_Node" to "South_Node" with max flow 500 min flow 100
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "operational_flow_limit.from_to_min" set to 100.0
    And the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "operational_flow_limit.from_to_max" set to 500.0

  Scenario: a Max Flow of zero holds the line at no rating against its Min Flow
    A stated zero is a limit the model states, so the line moves no power at all, and the
    reverse flow that a negative Min Flow opens closes with it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North_Node" in region "Grid" with voltage 230
    And the model contains node "South_Node" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North_Node" to "South_Node" with max flow 0 min flow -40
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "rating" set to 0.0

  Scenario: a reactance that the base impedance divides to zero becomes an HVDC line
    An ohm reactance divides by the base impedance of the from-Node voltage, and a voltage
    of 1e150 gives a base that drives a reactance of 1e-30 below the smallest number a
    computer holds. Sienna solves no power flow over a Line of zero reactance, so the
    branch becomes a TwoTerminalGenericHVDCLine.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North_Node" in region "Grid" with voltage 1e150
    And the model contains node "South_Node" in region "Grid" with voltage 1e150
    And the model contains electrical line "North_South" from "North_Node" to "South_Node" resistance 0.5 reactance 1e-30 max rating 900
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    And the PLEXOS mappings file states impedance in "ohm" on a base of 100 MVA
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "rating" set to 900.0
    And the file "decisions.md" contains "reaches no value a power flow can solve"
    And the log contains "reaches no per unit value a power flow can solve"

  Scenario: a per unit reactance on a base near the largest float stays an electrical Line
    A per unit value moves from the base of the model to the Sienna system base. The value
    times the system base passes the largest float, while the answer itself is 10.0 per
    unit, so the conversion divides by the base of the model first.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North_Node" in region "Grid" with voltage 220
    And the model contains node "South_Node" in region "Grid" with voltage 220
    And the model contains electrical line "North_South" from "North_Node" to "South_Node" resistance 0.5 reactance 1e307 max rating 900
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    And the PLEXOS mappings file states impedance in "per_unit" on a base of 1e308 MVA
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "Line" named "North_South" having "x" set to 10.0

  Scenario: the units basis of each Sienna type is stated
    Given a Plexos model
    And the model contains region "North"
    And the model contains region "South"
    And the model contains node "North_Node" in region "North"
    And the model contains node "South_Node" in region "South"
    And the model contains region load "North" with peak 300
    And the model contains line "North_South" from "North_Node" to "South_Node" with no flow limits
    And the model contains battery "HouseBattery" on node "North_Node" with max_power 100 capacity 200 charge_efficiency 81 initial_soc 50
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_load" having "power_units" set to "NATURAL_UNITS"
    And the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "power_units" set to "NATURAL_UNITS"
    And the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "base_power" set to 100.0
    And the file "outputs/system.json" parses as JSON with component "EnergyReservoirStorage" named "HouseBattery" having "power_units" set to "COMPONENT_BASE"
    And every "PowerLoad" component in the written Sienna system is valid SiennaSchemas 0.2
    And every "EnergyReservoirStorage" component in the written Sienna system is valid SiennaSchemas 0.2
    And every "Area" component in the written Sienna system is valid SiennaSchemas 0.2

  Scenario: a Load object becomes a PowerLoad on the bus of the Node it joins
    A model can state its demand on objects of the PLEXOS Load class, each joined to one
    Node. Each such object becomes one PowerLoad of its own name, on the bus of that Node.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains a Load object "North_Homes" on node "North_Node" with peak 120
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "PowerLoad"
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Homes" having "max_active_power" set to 120.0
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Homes" having "active_power" set to 120.0
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Homes" having "bus" set to 1
    And every "PowerLoad" component in the written Sienna system is valid SiennaSchemas 0.2
    And the file "decisions.md" contains "the Node the Load object joins -> bus"

  Scenario: a Load object whose Load reads a data file becomes a PowerLoad with a profile
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "HomesProfile" at "profiles/homes.csv" with hourly values "100, 200, 300"
    And the model contains a Load object "North_Homes" on node "North_Node" with peak 300 from data file "HomesProfile"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Homes" having "max_active_power" set to 300.0
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Homes" having "active_power" set to 100.0
    And the h5 file "outputs/system_time_series_storage.h5" has a time series for component "PowerLoad" named "North_Homes" attribute "max_active_power" with length 3
    And every time series association in the written Sienna system is valid SiennaSchemas 0.2
    And the file "decisions.md" contains "file-backed Load profile -> a max_active_power time series"

  Scenario: a demand whose data file states no number at any row writes no PowerLoad
    A file of blank cells states no demand, so the demand is left out rather than read as
    0 MW or as the placeholder the XML states beside the reference.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Demand" at "Demand/DE00.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2024 | 1     | 1   | 1      |       |
      | 2024 | 1     | 1   | 2      |       |
    And the model contains load "Grid_Node" with peak 30000 from data file "Demand"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 0 components of type "PowerLoad"
    And the log contains "name a Data File for their Load that staged no series"

  Scenario: a Load object whose data file staged no series writes no PowerLoad
    The number the XML states beside a file reference is a placeholder, so writing it would
    give a demand of 0 MW that the model never meant.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North" in region "North"
    And the model names data file "Demand" at "Demand/DE00.csv" but the package omits it
    And the model contains a Load object "North_Homes" on node "North" with peak 0 from data file "Demand"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 0 components of type "PowerLoad"
    And the log contains "name a Data File for their Load that staged no series"
    And the file "decisions.md" contains "names the Data File Demand/DE00.csv for its Load, which staged no series for it"

  Scenario: a Load object profile keeps its own start when a Node load profile starts on another day
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "NodeProfile" at "profiles/node.csv" with hourly values "10, 20, 30"
    And the model contains load "North_Node" with peak 30 from data file "NodeProfile"
    And the model contains data file "HomesProfile" at "profiles/homes.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2026 | 1     | 2   | 1      | 100   |
      | 2026 | 1     | 2   | 2      | 200   |
      | 2026 | 1     | 2   | 3      | 300   |
    And the model contains a Load object "North_Homes" on node "North_Node" with peak 300 from data file "HomesProfile"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON where TimeSeriesAssociation for component "PowerLoad" owner id 2 starts at "2026-01-01T00:00:00Z"
    And the file "outputs/system.json" parses as JSON where TimeSeriesAssociation for component "PowerLoad" owner id 3 starts at "2026-01-02T00:00:00Z"
    And every time series association in the written Sienna system is valid SiennaSchemas 0.2

  Scenario: two Load object profiles that start on different days each keep their own start
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "HomesProfile" at "profiles/homes.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2026 | 1     | 1   | 1      | 10    |
      | 2026 | 1     | 1   | 2      | 20    |
      | 2026 | 1     | 1   | 3      | 30    |
    And the model contains a Load object "North_Homes" on node "North_Node" with peak 30 from data file "HomesProfile"
    And the model contains data file "ShopsProfile" at "profiles/shops.csv" with rows:
      | Year | Month | Day | Period | Value |
      | 2026 | 1     | 2   | 1      | 100   |
      | 2026 | 1     | 2   | 2      | 200   |
      | 2026 | 1     | 2   | 3      | 300   |
    And the model contains a Load object "North_Shops" on node "North_Node" with peak 300 from data file "ShopsProfile"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON where TimeSeriesAssociation for component "PowerLoad" owner id 2 starts at "2026-01-01T00:00:00Z"
    And the file "outputs/system.json" parses as JSON where TimeSeriesAssociation for component "PowerLoad" owner id 3 starts at "2026-01-02T00:00:00Z"
    And the h5 file "outputs/system_time_series_storage.h5" has a time series for component "PowerLoad" named "North_Shops" attribute "max_active_power" with values 100 200 300
    And every time series association in the written Sienna system is valid SiennaSchemas 0.2

  Scenario: a Load object that joins no Node is left out, and the warning names a few
    A Sienna load sits on a bus. A Load object that joins no Node gives its demand no bus, so
    each one is left out and the report says why. The warning names three and counts the rest.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains a Load object "Stray_A" on no node with peak 10
    And the model contains a Load object "Stray_B" on no node with peak 20
    And the model contains a Load object "Stray_C" on no node with peak 30
    And the model contains a Load object "Stray_D" on no node with peak 40
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 0 components of type "PowerLoad"
    And the file "decisions.md" contains "the Load object joins no Node that became a bus, so its demand has no home"
    And the log contains "4 Load object(s) join no Node that became a bus, so each is left out. Each one: Stray_A, Stray_B, Stray_C and 1 more"

  Scenario: a Load object and a region load each become a PowerLoad
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains region load "North" with peak 300
    And the model contains a Load object "North_Homes" on node "North_Node" with peak 120
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 2 components of type "PowerLoad"
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_load" having "max_active_power" set to 300.0
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Homes" having "max_active_power" set to 120.0
    And the component ids in the written Sienna system are unique

  Scenario: a Load object that shares its name with another load is left out
    Sienna names each PowerLoad once. A Node that states its own Load already gives a load of
    the Node's name, so a Load object of that same name is left out and the report says why.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains load "North_Node" with peak 50
    And the model contains a Load object "North_Node" on node "North_Node" with peak 120
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "PowerLoad"
    And the file "outputs/system.json" parses as JSON with component "PowerLoad" named "North_Node" having "max_active_power" set to 50.0
    And the file "decisions.md" contains "another load already takes the name of this Load object, and Sienna names each PowerLoad once"
    And the log contains "1 Load object(s) share a name with another load, so each is left out. Each one: North_Node"

  Scenario: a Zone becomes a LoadZone that each of its buses names
    A Node names the Zone it sits in. The Zone becomes a Sienna LoadZone, and each bus of a
    Node in it names that LoadZone. A Node in no Zone keeps a null load_zone.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains node "South_Node" in region "North"
    And the model contains zone "Coast" holding nodes "North_Node"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "LoadZone"
    And the written Sienna system puts bus "North_Node" in load zone "Coast"
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "South_Node" without field "load_zone"
    And every "LoadZone" component in the written Sienna system is valid SiennaSchemas 0.2
    And the written Sienna system is a valid SiennaSchemas 0.2 document
    And the component ids in the written Sienna system are unique
    And the file "decisions.md" contains "containing Zone name -> load_zone"

  Scenario: a forced outage rate and a repair time become a forced outage of the generator
    PLEXOS states the share of the time a unit is out in Forced Outage Rate, and the hours a
    repair takes in Mean Time to Repair. Sienna states the minutes a recovery takes, and the
    chance in each minute that the unit fails. The two agree in the long run when the
    chance is the rate over one minus the rate, over the minutes of a repair.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Forced Outage Rate=5, Mean Time to Repair=10"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the written Sienna system states a "GeometricDistributionForcedOutage" attribute for "ThermalStandard" "GasPlant" with "mean_time_to_recovery" set to 600.0
    And the written Sienna system states a "GeometricDistributionForcedOutage" attribute for "ThermalStandard" "GasPlant" with "outage_transition_probability" close to 8.771929824561403e-05
    And the written Sienna system is a valid SiennaSchemas 0.2 document
    And the component ids in the written Sienna system are unique
    And the file "decisions.md" contains "Mean Time to Repair in hours x 60"
    And the file "decisions.md" contains "Forced Outage Rate / 100 / (1 - Forced Outage Rate / 100) / mean_time_to_recovery"

  Scenario: a battery's forced outage becomes a forced outage of its EnergyReservoirStorage
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains battery "HouseBattery" on node "North_Node" with max_power 100 capacity 200 charge_efficiency 81 initial_soc 50
    And battery "HouseBattery" has property "Forced Outage Rate" 2
    And battery "HouseBattery" has property "Mean Time to Repair" 24
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the written Sienna system states a "GeometricDistributionForcedOutage" attribute for "EnergyReservoirStorage" "HouseBattery" with "mean_time_to_recovery" set to 1440.0
    And the written Sienna system is a valid SiennaSchemas 0.2 document

  Scenario: a forced outage rate of 100 percent states no forced outage, and the report says why
    A unit that is out all of the time has no time in service to fail from, so no chance of
    failure states it. The generator still translates.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Forced Outage Rate=100, Mean Time to Repair=10"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 component of type "ThermalStandard"
    And the written Sienna system states no "GeometricDistributionForcedOutage" attribute for "ThermalStandard" "GasPlant"
    And the file "decisions.md" contains "a Forced Outage Rate of 100 % or more leaves the unit no time in service to fail from"
    And the log contains "1 Generator(s) state a Forced Outage Rate of 100 % or more, so no forced outage is written. Each one: GasPlant"

  Scenario: a forced outage rate with no repair time states no forced outage
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Forced Outage Rate=5"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the written Sienna system states no "GeometricDistributionForcedOutage" attribute for "ThermalStandard" "GasPlant"
    And the file "decisions.md" contains "states no Mean Time to Repair above 0"
    And the log contains "1 Generator(s) state a Forced Outage Rate but no Mean Time to Repair above 0, so no forced outage is written. Each one: GasPlant"

  Scenario: each reason a unit takes no forced outage gets a warning of its own
    The operator reads why each unit has no forced outage. One warning for each reason names
    the units it leaves without one.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "AlwaysOut" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Forced Outage Rate=100, Mean Time to Repair=10"
    And the model contains generator "NoRepair" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Forced Outage Rate=5"
    And the model contains generator "NeverFails" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Mean Time to Repair=10"
    And the model contains generator "TracedRate" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Mean Time to Repair=10"
    And the model names data file "Rates" at "profiles/rates.csv" but the package omits it
    And generator "TracedRate" has property "Forced Outage Rate" from data file "Rates"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 4 components of type "ThermalStandard"
    And the log contains "1 Generator(s) state a Forced Outage Rate of 100 % or more, so no forced outage is written. Each one: AlwaysOut"
    And the log contains "1 Generator(s) state a Forced Outage Rate but no Mean Time to Repair above 0, so no forced outage is written. Each one: NoRepair"
    And the log contains "1 Generator(s) state a Mean Time to Repair but no Forced Outage Rate above 0, so the repair time has no forced outage to belong to. Each one: NeverFails"
    And the log contains "1 Generator(s) read Forced Outage Rate from a data file, and a forced outage states one rate, so none is written. Each one: TracedRate"
    And the file "decisions.md" contains "Forced Outage Rate comes from a data file, and a forced outage states one rate"

  Scenario: a repair time in a data file that did not stage states no forced outage, and the report says why
    The XML file holds a placeholder of 0 beside a Mean Time to Repair that reads a data file.
    The run does not read the placeholder as the repair time.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9, Forced Outage Rate=5"
    And the model names data file "Repairs" at "profiles/repairs.csv" but the package omits it
    And generator "GasPlant" has property "Mean Time to Repair" from data file "Repairs"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the written Sienna system states no "GeometricDistributionForcedOutage" attribute for "ThermalStandard" "GasPlant"
    And the file "decisions.md" contains "Mean Time to Repair comes from a data file, and a forced outage states one recovery time"
    And the file "decisions.md" does not contain "states no Mean Time to Repair above 0"
    And the log contains "1 Generator(s) read Mean Time to Repair from a data file, and a forced outage states one recovery time, so none is written. Each one: GasPlant"

  Scenario: a forced outage rate and a repair time that data files date become a forced outage
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model contains data file "Rates" at "Gen_ForcedOutageRate.csv" with rows:
      | NAME     | YEAR | MONTH | DAY | VALUE |
      | GasPlant | 2026 | 1     | 1   | 5     |
    And the model contains data file "Repairs" at "Gen_MeanRepairTime.csv" with rows:
      | NAME     | YEAR | MONTH | DAY | VALUE |
      | GasPlant | 2026 | 1     | 1   | 10    |
    And generator "GasPlant" has property "Forced Outage Rate" from data file "Rates"
    And generator "GasPlant" has property "Mean Time to Repair" from data file "Repairs"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the written Sienna system states a "GeometricDistributionForcedOutage" attribute for "ThermalStandard" "GasPlant" with "mean_time_to_recovery" set to 600

  Scenario: a transport line of a zero flow limit the model never enforces says so
    A limit of zero that PLEXOS never enforces still closes the branch, because PyPSA states a
    limit as a multiple of the rating, so the loss reaches the report of the line.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North_Node" in region "Grid" with voltage 230
    And the model contains node "South_Node" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North_Node" to "South_Node" with no flow limits
    And the model contains property "Max Flow" of 0 on line "North_South"
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "decisions.md" contains "Enforce Limits is Never and the rating is 0.0, so the PyPSA flow limit stays at 0.0"

  Scenario: a limit the model never enforces lifts off both directions of the Sienna row
    An Enforce Limits of Never binds the line in neither direction, so the reverse flow of
    the Sienna row stands at the lifted capacity as the forward flow does. The sidecar
    states the same reverse bound, so both readers of the system agree.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North_Node" in region "Grid" with voltage 230
    And the model contains node "South_Node" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North_Node" to "South_Node" with no flow limits
    And the model contains property "Max Flow" of 400 on line "North_South"
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run the plexos-to-sienna chain against "inputs/model.xml" writing "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "operational_flow_limit.from_to_max" set to 400000000.0
    And the file "outputs/system.json" parses as JSON with component "TwoTerminalGenericHVDCLine" named "North_South" having "operational_flow_limit.to_from_max" set to 400000000.0

  Scenario: the run that derives the carriers keeps the network section of the file
    The derived file stands where the user's own mappings file stands, so every section of
    that file other than the carriers travels into the new one. The network section states
    the impedance convention of the model, and losing it would change every line.
    Given a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    And the PLEXOS mappings file states impedance in "ohm" on a base of 100 MVA
    When I derive the carrier mappings into "user_mappings.yaml"
    Then the file "user_mappings.yaml" contains "impedance_unit: ohm"
    And the file "user_mappings.yaml" contains "impedance_base_mva: 100"
    And the file "user_mappings.yaml" contains "Natural Gas"
