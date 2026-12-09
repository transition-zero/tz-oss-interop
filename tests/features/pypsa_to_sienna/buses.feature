@slow @fork_unsafe
Feature: pypsa_to_sienna_map_components and sienna_relate_components translate PyPSA Bus rows to Sienna ACBus
  The convert step filters source buses to AC-only and emits an intermediate
  destination table; the topology step derives bustype and areas from each bus's
  control and location fields. Non-AC buses are skipped and recorded in the
  decisions report.

  Scenario: single AC bus translates to one ACBus with correct voltage and area
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0 location "AL"
    And the network is saved as "inputs/single_bus.nc"
    When I run translate against "inputs/single_bus.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 components of type "ACBus"
    And the file "outputs/system.json" parses as JSON with 1 components of type "Area"
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "base_voltage" set to 380.0
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "id" set to 1
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "number" set to 1
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "available" set to true
    And the file "outputs/system.json" parses as JSON with component "Area" named "AL" having "name" set to "AL"
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "area" set to 2
    And every "Area" component in the written Sienna system is valid SiennaSchemas 0.2
    And the file "outputs/system.json" parses as JSON with component "Area" named "AL" having "power_units" set to "NATURAL_UNITS"
    And the file "outputs/system.json" parses as JSON with component "Area" named "AL" having "base_power" set to 100.0
    And the file "decisions.md" contains "| `pypsa.Bus.bus_AL.v_nom` = 380.0 kV | `sienna.ACBus.bus_AL.base_voltage` = 380.0 kV | direct |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"
    And the file "decisions.md" contains "| `pypsa.Bus.bus_AL.carrier` = AC | `sienna.ACBus.bus_AL.type` = ACBus | AC carrier -> ACBus |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"
    And the file "decisions.md" contains "| `pypsa.Bus.bus_AL.location` = AL | `sienna.ACBus.bus_AL.area` = AL | location -> area name; null if absent |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"
    And the file "decisions.md" contains "|  | `sienna.ACBus.bus_AL.bustype` = PQ |  | n.buses.control absent; defaulted to PQ | pypsa-to-sienna | pypsa_to_sienna_map_components |"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_AL.area` = AL | `sienna.Area.AL` | one Area per distinct location |  | pypsa-to-sienna | sienna_relate_components |"
    And the file "decisions.md" contains "| `sienna.Area.AL` | `sienna.Area.AL.type` = Area | Area |  | pypsa-to-sienna | sienna_relate_components |"
    And every "ACBus" component in the written Sienna system is valid SiennaSchemas 0.2
    And the written Sienna system has a valid SiennaSchemas 0.2 envelope

  Scenario: a bus position travels in the sidecar, which the ACBus has no field for
    PyPSA writes the x and the y columns as soon as one bus states a position, and every
    other bus then holds its own default of 0.0. The sidecar keeps what the network holds,
    so the hop back gives the same network.
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0 x -70.691174 y -33.714834
    And the network contains bus "bus_2" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/sited.nc"
    When I run translate against "inputs/sited.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/extensions.json" parses as JSON bus extension record for "bus_1" having "longitude" close to -70.691174
    And the file "outputs/extensions.json" parses as JSON bus extension record for "bus_1" having "latitude" close to -33.714834
    And the file "outputs/extensions.json" parses as JSON bus extension record for "bus_2" having "longitude" set to 0.0
    And the file "decisions.md" contains "| `pypsa.Bus.bus_1.x` = -70.691174 deg | `sienna.ACBus.bus_1.extensions.longitude` = -70.691174 deg | direct |"

  Scenario: a network where no bus states a position carries none, and the report says so
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/unsited.nc"
    When I run translate against "inputs/unsited.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/extensions.json" parses as JSON bus extension record for "bus_1" without field "longitude"
    And the file "decisions.md" contains "|  | `sienna.ACBus.bus_1.extensions.longitude` |  | the network states no x and no y for the bus, so the bus carries no position |"

  Scenario: a classic NETCDF3 network reads back through the filesystem port
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0 location "AL"
    And the network is saved as classic netCDF "inputs/classic_bus.nc"
    When I run translate against "inputs/classic_bus.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 components of type "ACBus"
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "base_voltage" set to 380.0

  Scenario: DC bus is skipped and decisions.md records the component skip
    Given a PyPSA network
    And the network contains bus "bus_AC" carrier "AC" v_nom 380.0
    And the network contains bus "bus_DC" carrier "DC" v_nom 380.0
    And the network is saved as "inputs/ac_dc.nc"
    When I run translate against "inputs/ac_dc.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as valid JSON
    And the file "outputs/system.json" parses as JSON with 1 components of type "ACBus"
    And the file "decisions.md" contains "| `pypsa.Bus.bus_DC` |  |  | carrier='DC': only AC buses are supported in v1 | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: recognised control value derives bustype
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0 control "PV"
    And the network is saved as "inputs/pv_control.nc"
    When I run translate against "inputs/pv_control.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "bustype" set to "PV"
    And the file "decisions.md" contains "| `pypsa.Bus.bus_1.control` = PV | `sienna.ACBus.bus_1.bustype` = PV | n.buses.control -> ACBusType |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"
    And every "ACBus" component in the written Sienna system is valid SiennaSchemas 0.2

  Scenario: unrecognised control value defaults bustype to PQ
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0 control "unknown"
    And the network is saved as "inputs/unknown_control.nc"
    When I run translate against "inputs/unknown_control.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "bustype" set to "PQ"
    And the file "decisions.md" contains "|  | `sienna.ACBus.bus_1.bustype` = PQ |  | n.buses.control='unknown' unrecognised; defaulted to PQ | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: bus with no location produces no areas and no area field
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/no_location.nc"
    When I run translate against "inputs/no_location.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as valid JSON
    And the file "outputs/system.json" parses as JSON with 1 components of type "ACBus"
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" without field "area"
    And the file "outputs/system.json" parses as JSON with 0 components of type "Area"
    And the file "decisions.md" contains "| `pypsa.Bus.bus_1.location` | `sienna.ACBus.bus_1.area` | location -> area name; null if absent |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: bus produces an extension record with carrier
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/bus_ext.nc"
    When I run translate against "inputs/bus_ext.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/extensions.json" exists
    And the file "outputs/extensions.json" parses as JSON bus extension record for "bus_1" having "carrier" set to "AC"

  Scenario: bus with PyPSA default voltage limits gets fallback voltage_limits of (0.9, 1.1)
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/default_vlimits.nc"
    When I run translate against "inputs/default_vlimits.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "voltage_limits" set to {"min": 0.9, "max": 1.1}
    And the file "decisions.md" contains "| `pypsa.Bus.bus_1.v_mag_pu_min` = 0.0<br>`pypsa.Bus.bus_1.v_mag_pu_max` = inf | `sienna.ACBus.bus_1.voltage_limits` = {'min': 0.9, 'max': 1.1} |  | PyPSA defaults (v_mag_pu_min=0.0, v_mag_pu_max=∞) are invalid for Sienna; applying fallback (0.9, 1.1) | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: bus at PyPSA's default v_nom, which the netCDF omits, keeps that voltage
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 1.0 location "AL"
    And the network is saved as "inputs/default_v_nom.nc"
    When I run translate against "inputs/default_v_nom.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "base_voltage" set to 1.0
    And the file "decisions.md" contains "PyPSA default is 1.0kV when bus voltage level was not specified"

  Scenario: bus with explicit voltage limits uses those values directly
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0 v_mag_pu_min 0.95 v_mag_pu_max 1.05
    And the network is saved as "inputs/explicit_vlimits.nc"
    When I run translate against "inputs/explicit_vlimits.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "voltage_limits" set to {"min": 0.95, "max": 1.05}
    And the file "decisions.md" contains "| `pypsa.Bus.bus_1.v_mag_pu_min` = 0.95<br>`pypsa.Bus.bus_1.v_mag_pu_max` = 1.05 | `sienna.ACBus.bus_1.voltage_limits` = {'min': 0.95, 'max': 1.05} | v_mag_pu_min, v_mag_pu_max -> voltage_limits.{min, max} |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: bus angle is always 0.0 and magnitude comes from v_mag_pu_set
    Given a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0 v_mag_pu_set 0.98
    And the network is saved as "inputs/magnitude.nc"
    When I run translate against "inputs/magnitude.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "angle" set to 0.0
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_1" having "magnitude" set to 0.98
    And the file "decisions.md" contains "| `pypsa.Bus.bus_1.v_mag_pu_set` = 0.98 | `sienna.ACBus.bus_1.magnitude` = 0.98 | direct |  | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: buses in two different locations each reference their own area
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0 location "AL"
    And the network contains bus "bus_AT" carrier "AC" v_nom 420.0 location "AT"
    And the network is saved as "inputs/two_location.nc"
    When I run translate against "inputs/two_location.nc" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as valid JSON
    And the file "outputs/system.json" parses as JSON with 2 components of type "ACBus"
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AL" having "base_voltage" set to 380.0
    And the file "outputs/system.json" parses as JSON with component "ACBus" named "bus_AT" having "base_voltage" set to 420.0
    And the file "outputs/system.json" parses as JSON with 2 components of type "Area"
    And the file "outputs/system.json" parses as JSON with component "Area" named "AL" having "name" set to "AL"
    And the file "outputs/system.json" parses as JSON with component "Area" named "AT" having "name" set to "AT"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_AL.area` = AL | `sienna.Area.AL` | one Area per distinct location |  | pypsa-to-sienna | sienna_relate_components |"
    And the file "decisions.md" contains "| `sienna.ACBus.bus_AT.area` = AT | `sienna.Area.AT` | one Area per distinct location |  | pypsa-to-sienna | sienna_relate_components |"

  Scenario: a field of a bus record this leg reads nothing from is reported as dropped
    The price a shortfall costs is the one thing this leg takes off a bus's sidecar record,
    and asking for the price is what marks the whole record read. Every other field the
    record states is reported here, so a record read for a price it does not carry still
    says what was left behind.
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/bus_sidecar.nc"
    And a file "inputs/extensions.json" containing the lines:
      | line |
      | {"bus": [{"name": "bus_AL", "carrier": "AC"}]} |
    When I run translate against "inputs/bus_sidecar.nc" with sidecar "inputs/extensions.json" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "outputs/system.json" parses as JSON with 1 components of type "ACBus"
    And the file "decisions.md" contains "| `pypsa.bus.bus_AL.carrier` = AC |  |  | this translation reads only the price of a shortfall off a bus record, so the record's other fields are dropped | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: a record no mapping reads is reported against the step that read the sidecar
    A record naming a bus the network does not contain is offered to this leg and read by
    nothing, so the leg reports it as dropped. The report names the step that opened the
    sidecar, because that is the step the record was offered to.
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/unread_record.nc"
    And a file "inputs/extensions.json" containing the lines:
      | line |
      | {"bus": [{"name": "bus_GHOST", "value_of_lost_load": 9000.0}]} |
    When I run translate against "inputs/unread_record.nc" with sidecar "inputs/extensions.json" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the file "decisions.md" contains "| `pypsa.bus.bus_GHOST` |  |  | no mapping in this translation reads this extension record, so it is dropped rather than carried into the next sidecar | pypsa-to-sienna | pypsa_to_sienna_map_components |"

  Scenario: the records no mapping reads are named in one warning
    Each record that no mapping reads is dropped, so the console says so as well as the
    report. The warning names three records and counts the rest. The fifth record is the
    network record that the source stages, which this leg does not read either.
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0
    And the network is saved as "inputs/unread_records.nc"
    And a file "inputs/extensions.json" containing the lines:
      | line |
      | {"bus": [{"name": "bus_G1"}, {"name": "bus_G2"}, {"name": "bus_G3"}, {"name": "bus_G4"}]} |
    When I run translate against "inputs/unread_records.nc" with sidecar "inputs/extensions.json" pipeline "pypsa-to-sienna" sink output "outputs/system.json"
    Then the log contains "5 extension record(s) reach no mapping, so each is dropped: bus bus_G1, bus bus_G2, bus bus_G3 and 2 more"

  Scenario: a written component that states a field SiennaSchemas does not define stops the sink
    The sink checks each component it writes against its SiennaSchemas model, so a column
    constant that drifts from SiennaSchemas stops the run and names the field.
    Given a PyPSA network
    And the network contains bus "bus_AL" carrier "AC" v_nom 380.0 location "AL"
    And the network is saved as "inputs/drifted.nc"
    And a pipeline "pypsa-to-sienna-drifted" whose last step adds the field "peak_load" to each Area
    When I run translate against "inputs/drifted.nc" pipeline "pypsa-to-sienna-drifted" sink output "outputs/system.json"
    Then the printed output contains "1 field(s) of the system document are not in SiennaSchemas: Area AL (peak_load)"
    And the file "outputs/system.json" does not exist
