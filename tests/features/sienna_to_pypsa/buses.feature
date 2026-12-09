@slow @fork_unsafe
Feature: Sienna to PyPSA Pipeline translates ACBus rows to PyPSA Bus
  The Sienna source parses a SiennaSchemas system (a JSON object mapping each type name
  to a list of flat objects with integer ids and integer references), the map step inverts
  the per-component field mappings into a PyPSA bus table, and the sink writes a PyPSA
  NetCDF network. base_voltage becomes v_nom, the ACBus carrier becomes "AC", the
  referenced Area name becomes the bus location, and bustype REF becomes control Slack.

  Scenario: single ACBus referencing an Area translates to one PyPSA AC bus
    Given a Sienna system file "inputs/single_bus.json" with ACBus "bus_AL" base_voltage 380.0 bustype "PQ" in area "AL"
    When I run translate against Sienna system "inputs/single_bus.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" bus "bus_AL" attribute "v_nom" is 380.0
    And the PyPSA network "outputs/network.nc" bus "bus_AL" has carrier "AC"
    And the PyPSA network "outputs/network.nc" bus "bus_AL" has control "PQ"
    And the PyPSA network "outputs/network.nc" bus "bus_AL" has location "AL"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_AL.base_voltage` = 380.0 kV | `pypsa.Bus.bus_AL.v_nom` = 380.0 kV | direct |  | sienna-to-pypsa | sienna_to_pypsa_map_components |"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_AL.bustype` = PQ | `pypsa.Bus.bus_AL.control` = PQ | ACBusType -> n.buses.control |  | sienna-to-pypsa | sienna_to_pypsa_map_components |"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_AL.area` = AL | `pypsa.Bus.bus_AL.location` = AL | area name -> location |  | sienna-to-pypsa | sienna_to_pypsa_relate_components |"

  Scenario: a bus record that states a position gives a bus at that position
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system has a bus extension record "node_a" with "longitude" set to -70.691174
    And the system has a bus extension record "node_a" with "latitude" set to -33.714834
    And the system is saved as "inputs/sited.json"
    When I run translate against Sienna system "inputs/sited.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "node_a" attribute "x" is -70.691174
    And the PyPSA network "outputs/network.nc" bus "node_a" attribute "y" is -33.714834

  Scenario: a system with no sidecar gives a bus at PyPSA's own position
    Given a Sienna system file "inputs/no_sidecar.json" with ACBus "bus_1" base_voltage 380.0 bustype "PQ" and no area
    When I run translate against Sienna system "inputs/no_sidecar.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "bus_1" attribute "x" is 0
    And the PyPSA network "outputs/network.nc" bus "bus_1" attribute "y" is 0
    And the file "decisions.md" contains "the bus record states no position, so x and y take PyPSA's own default"

  Scenario: ACBus bustype REF maps back to PyPSA control Slack
    Given a Sienna system file "inputs/ref_bus.json" with ACBus "bus_1" base_voltage 220.0 bustype "REF" in area "Z1"
    When I run translate against Sienna system "inputs/ref_bus.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "bus_1" has control "Slack"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_1.bustype` = REF | `pypsa.Bus.bus_1.control` = Slack | ACBusType -> n.buses.control |  | sienna-to-pypsa | sienna_to_pypsa_map_components |"

  Scenario: ACBus with no area produces an empty bus location
    Given a Sienna system file "inputs/no_area.json" with ACBus "bus_1" base_voltage 380.0 bustype "PQ" and no area
    When I run translate against Sienna system "inputs/no_area.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" bus "bus_1" has empty location

  Scenario: a ThermalStandard missing a required field is left out and the rest translate
    The reader checks every row against SiennaSchemas. A row that fails is left out and
    named in the log, and the other components are still translated.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a ThermalStandard "good_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the system contains a ThermalStandard "bad_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the ThermalStandard "bad_1" has no base_power
    And the system is saved as "inputs/bad_row.json"
    When I run translate against "inputs/bad_row.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "ThermalStandard bad_1 (field base_power)"
    And the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "good_1" has bus "node_a"

  Scenario: a system on another schema line stops and names its version
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system states schema_version "9.0.0"
    And the system is saved as "inputs/other_line.json"
    When I run translate against Sienna system "inputs/other_line.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the printed output contains "schema_version '9.0.0' is incompatible"

  Scenario: a component type that SiennaSchemas does not define is left out and named
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system has a component "x_1" of the unknown type "FluxCapacitor"
    And the system is saved as "inputs/unknown_type.json"
    When I run translate against "inputs/unknown_type.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "FluxCapacitor (type unknown to SiennaSchemas)"
    And the PyPSA network "outputs/network.nc" has 1 bus

  Scenario: a component type that names an SDK enum is left out and named
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system has a component "x_1" of the unknown type "UnitSystem"
    And the system is saved as "inputs/enum_type.json"
    When I run translate against "inputs/enum_type.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "UnitSystem (type unknown to SiennaSchemas)"
    And the PyPSA network "outputs/network.nc" has 1 bus

  Scenario: a Line that writes its arc id as text reaches the Arc that the id names
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a bus "node_b"
    And the system contains a Line "line_1" from "node_a" to "node_b" with rating 5.0
    And the system contains a Line "line_2" from "node_a" to "node_b" with rating 5.0
    And the Line "line_1" states its arc as text
    And the system is saved as "inputs/text_arc.json"
    When I run translate against "inputs/text_arc.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 lines
    And the PyPSA network "outputs/network.nc" line "line_1" has bus0 "node_a"
    And the PyPSA network "outputs/network.nc" line "line_1" has bus1 "node_b"

  Scenario: a Line whose Arc is left out is left out too
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a bus "node_b"
    And the system contains a Line "line_1" from "node_a" to "node_b" with rating 5.0
    And the Arc of the Line "line_1" has no from_id
    And the system is saved as "inputs/bad_arc.json"
    When I run translate against "inputs/bad_arc.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "Line line_1 (refers to no row that is kept: arc)"
    And the PyPSA network "outputs/network.nc" has 2 buses
    And the PyPSA network "outputs/network.nc" has no lines

  Scenario: a generator whose bus is left out is left out too
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a bus "node_b"
    And the bus "node_b" has bustype "NOT_A_BUSTYPE"
    And the system contains a ThermalStandard "good_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the system contains a ThermalStandard "orphan_1" on bus "node_b" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the system is saved as "inputs/bad_bus.json"
    When I run translate against "inputs/bad_bus.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "ThermalStandard orphan_1 (refers to no row that is kept: bus)"
    And the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "good_1" has bus "node_a"

  Scenario: a series whose owner is left out is left out too
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a ThermalStandard "good_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the ThermalStandard "good_1" has a max_active_power series 0.4 0.8
    And the system contains a ThermalStandard "bad_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the ThermalStandard "bad_1" has a max_active_power series 0.5 1.0
    And the ThermalStandard "bad_1" has no base_power
    And the system is saved as "inputs/orphan_series.json"
    When I run translate against "inputs/orphan_series.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "TimeSeriesAssociation max_active_power (refers to no row that is kept: owner_id)"
    And the PyPSA network "outputs/network.nc" has 1 generator
    And the PyPSA network "outputs/network.nc" generator "good_1" has a p_max_pu time series 0.4 0.8

  Scenario: a series that an Arc owns is left out, because an Arc has no name
    SiennaSchemas lets any component own a series. A staged series names its component, so a
    series on a component with no name has nowhere to go.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a bus "node_b"
    And the system contains a Line "line_1" from "node_a" to "node_b" with rating 5.0
    And the Arc of the Line "line_1" has a per-unit max_active_power series 0.5 1.0
    And the system contains a ThermalStandard "good_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the ThermalStandard "good_1" has a max_active_power series 0.4 0.8
    And the system is saved as "inputs/arc_series.json"
    When I run translate against "inputs/arc_series.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the log contains "1 series belong to a component with no name, so each is left out: Arc"
    And the PyPSA network "outputs/network.nc" has 1 line
    And the PyPSA network "outputs/network.nc" generator "good_1" has a p_max_pu time series 0.4 0.8

  Scenario: a load zone and a forced outage are left out, and the report says so
    PyPSA has no load zone and no forced outage, so the hop leaves both out, records each,
    and warns once for each type. The bus and the generator still translate.
    Given a Sienna system
    And the system contains a load zone "Coast"
    And the system contains a bus "node_a" in load zone "Coast"
    And the system contains a ThermalStandard "coal_1" on bus "node_a" with base_power 500.0 rating 500 active_power_min 100.0 active_power_max 500.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the ThermalStandard "coal_1" has a forced outage of 600 minutes at probability 0.0001
    And the system is saved as "inputs/zoned.json"
    When I run translate against Sienna system "inputs/zoned.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" generator "coal_1" has bus "node_a"
    And the file "decisions.md" contains "| `sienna.LoadZone.Coast` |  |  | PyPSA has no component of the type LoadZone, so the network leaves it out | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the file "decisions.md" contains "| `sienna.ThermalStandard.coal_1.GeometricDistributionForcedOutage` |  |  | PyPSA has no attribute of the type GeometricDistributionForcedOutage, so the network leaves it out | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the log contains "sienna-to-pypsa: 1 LoadZone(s) have no PyPSA counterpart, so each is left out: Coast"
    And the log contains "sienna-to-pypsa: 1 component(s) state an attribute of the type GeometricDistributionForcedOutage, which PyPSA does not have, so each is left out: coal_1"

  Scenario: a reserve and the units that contribute to it are left out, and the report says so
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a ThermalStandard "coal_1" on bus "node_a" with base_power 500.0 rating 500 active_power_min 100.0 active_power_max 500.0 marginal_cost 25.0 prime_mover "ST" fuel "COAL"
    And the system contains an OnlineReserve "spin_up" in direction UP
    And the ThermalStandard "coal_1" contributes to the OnlineReserve "spin_up"
    And the system is saved as "inputs/reserve.json"
    When I run translate against Sienna system "inputs/reserve.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 generator
    And the file "decisions.md" contains "| `sienna.OnlineReserve.spin_up` |  |  | PyPSA has no component of the type OnlineReserve, so the network leaves it out | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the file "decisions.md" contains "| `sienna.ThermalStandard.coal_1.OnlineReserve` = spin_up |  |  | PyPSA has no service of the type OnlineReserve, so the contribution to spin_up is left out | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the log contains "sienna-to-pypsa: 1 OnlineReserve(s) have no PyPSA counterpart, so each is left out: spin_up"
    And the log contains "sienna-to-pypsa: 1 component(s) contribute to a service of the type OnlineReserve, which PyPSA does not have, so each contribution is left out: coal_1"

  Scenario: a reservoir with no sidecar is left out with its levels and its inflow, and the report says so
    A system with no extensions.json gives a hydro StorageUnit no reservoir, and PyPSA has no
    HydroReservoir, so the levels and the inflow of the reservoir reach no StorageUnit.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a HydroTurbine "turbine_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 5.0
    And the system contains a HydroReservoir "res_1" with max_level 800 initial_level 400 inflow 5
    And the HydroReservoir "res_1" has a per-unit inflow series 4.0 6.0
    And the system is saved as "inputs/reservoir.json"
    When I run translate against "inputs/reservoir.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 storage unit
    And the file "decisions.md" contains "| `sienna.HydroReservoir.res_1` |  |  | PyPSA holds a reservoir only on a StorageUnit, so the HydroReservoir is left out; a hydro StorageUnit reads its reservoir from the storage record of extensions.json, where one exists | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the file "decisions.md" contains "| `sienna.HydroReservoir.res_1.initial_level` = 400.0 |  |  | the HydroReservoir is left out, so no StorageUnit reads its initial_level | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the file "decisions.md" contains "| `sienna.HydroReservoir.res_1.inflow` = 5.0 |  |  | the HydroReservoir is left out, so no StorageUnit reads its inflow | sienna-to-pypsa | sienna_to_pypsa_report_unheld |"
    And the file "decisions.md" contains "`sienna.HydroReservoir.res_1.storage_level_limits`"
    And the file "decisions.md" contains "| `sienna.HydroReservoir.res_1.inflow` = profile |"
    And the log contains "sienna-to-pypsa: 1 HydroReservoir(s) have no PyPSA counterpart, so each is left out with its levels and its inflow: res_1"

  Scenario: a reservoir inflow stated in cubic metres per second reaches the report
    A HydroReservoir states its inflow in natural units and has no capacity to divide by, so
    the source keeps the series as stated, and the report names it.
    Given a Sienna system
    And the system contains a bus "node_a"
    And the system contains a HydroTurbine "turbine_1" on bus "node_a" with base_power 100.0 rating 100 active_power_min 10.0 active_power_max 100.0 marginal_cost 5.0
    And the system contains a HydroReservoir "res_1" with max_level 800 initial_level 400 inflow 5
    And the HydroReservoir "res_1" has an inflow series 4.0 6.0 in "m3/s"
    And the system is saved as "inputs/reservoir.json"
    When I run translate against "inputs/reservoir.json" pipeline "sienna-to-pypsa" writing PyPSA to "outputs/network.nc"
    Then the file "decisions.md" contains "| `sienna.HydroReservoir.res_1.inflow` = profile |"
    And the log does not contain "no capacity to convert by"

  Scenario: A fuel bus of the sidecar becomes a PyPSA bus when the system holds no ACBus
    Given a Sienna system
    And the system has a bus extension record "R1/ATGAS" with "carrier" set to "gas"
    And the system has a bus extension record "R1/ATGAS" with "location" set to "AT"
    And the system is saved as "inputs/fuel_only.json"
    When I run translate against Sienna system "inputs/fuel_only.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 bus
    And the PyPSA network "outputs/network.nc" bus "R1/ATGAS" has carrier "gas"
    And the file "decisions.md" contains "|  | `pypsa.Bus.R1/ATGAS.v_nom` = 1.0 kV |  | a bus of a fuel has no voltage, so v_nom takes PyPSA's own default |"
    And the file "decisions.md" contains "|  | `pypsa.Bus.R1/ATGAS.control` = PQ |  | a bus of a fuel controls no voltage, so control takes PyPSA's own default |"

  Scenario: A fuel bus whose record states no location takes none, and the report says so
    Given a Sienna system
    And the system has a bus extension record "ATGAS" with "carrier" set to "gas"
    And the system is saved as "inputs/fuel_nowhere.json"
    When I run translate against Sienna system "inputs/fuel_nowhere.json" pipeline "sienna-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "ATGAS" has empty location
    And the file "decisions.md" contains "|  | `pypsa.Bus.ATGAS.location` |  | the bus record states no location, so the bus takes none |"
