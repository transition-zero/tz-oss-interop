@slow @fork_unsafe
Feature: PyPSA out and back through Sienna
  A PyPSA attribute with no SiennaSchemas field travels in the extensions sidecar, and the
  hop back reads it. Each hop is covered on its own, but the two are only ever tested
  against a fixture the test writes. Nothing feeds one hop's real output into the next, so
  a writer and a reader that name the same value differently both pass.

  This chain closes that gap. It runs pypsa-to-sienna, then sienna-to-pypsa over the system
  the first hop wrote, and asserts on the network that comes back. Every attribute below
  survives only through the sidecar: SiennaSchemas has no field for any of them.

  The chain is written by the scenario rather than shipped, because going out and back
  checks the translator against itself rather than translating anything a user wants.

  Scenario: the attributes with no Sienna home come back on the PyPSA network
    Given a project-local pipeline "pypsa-round-trip" chaining pypsa-to-sienna then back
    And a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0 x -70.691174 y -33.714834
    And the network contains bus "bus_2" carrier "AC" v_nom 380.0
    And the network contains load "load_1" on "bus_1" with static p_set 100.0 carrier "electricity" type "residential"
    And the network contains generator "coal_1" on "bus_1" carrier "coal" p_nom 500.0 committable True
    And generator "coal_1" has p_max_pu 0.9
    And the network contains generator "built_ccgt" on "bus_1" carrier "CCGT" p_nom 100.0 p_nom_extendable True
    And generator "built_ccgt" has p_nom_opt 400
    And the network contains line "line_1" from "bus_1" to "bus_2" with resistance 2.0 ohms reactance 8.0 ohms rating 500.0 MVA length 120.0 km 2.0 parallel circuits
    And the network contains link "link_1" from "bus_1" to "bus_2" with capacity 1000.0 MW efficiency 1.0 min dispatch fraction 0.2 max dispatch fraction 0.5 carrier "DC"
    And the network contains storage unit "battery_1" on "bus_2" carrier "li-ion" p_nom 50.0 p_min_pu -1.0 max_hours 4.0
    And the network is saved as "inputs/round_trip.nc"
    And a user mappings file with all standard carriers
    When I run translate against "inputs/round_trip.nc" pipeline "pypsa-round-trip" writing the network back to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "bus_1" has carrier "AC"
    And the PyPSA network "outputs/network.nc" bus "bus_1" attribute "x" is -70.691174
    And the PyPSA network "outputs/network.nc" bus "bus_1" attribute "y" is -33.714834
    And the PyPSA network "outputs/network.nc" load "load_1" has carrier "electricity"
    And the PyPSA network "outputs/network.nc" load "load_1" has type "residential"
    And the PyPSA network "outputs/network.nc" generator "coal_1" has carrier "coal"
    And the PyPSA network "outputs/network.nc" generator "coal_1" is committable
    And the PyPSA network "outputs/network.nc" generator "coal_1" attribute "p_nom" is 500.0
    And the PyPSA network "outputs/network.nc" generator "coal_1" attribute "p_max_pu" is 0.9
    And the PyPSA network "outputs/network.nc" generator "built_ccgt" is extendable
    And the PyPSA network "outputs/network.nc" generator "built_ccgt" attribute "p_nom_min" is 400.0
    And the PyPSA network "outputs/network.nc" line "line_1" attribute "length" is 120.0
    And the PyPSA network "outputs/network.nc" line "line_1" attribute "num_parallel" is 2.0
    And the PyPSA network "outputs/network.nc" line "line_1" attribute "s_nom" is 500.0
    And the PyPSA network "outputs/network.nc" line "line_1" attribute "r" is 2.0
    And the PyPSA network "outputs/network.nc" line "line_1" attribute "x" is 8.0
    And the PyPSA network "outputs/network.nc" link "link_1" has carrier "DC"
    And the PyPSA network "outputs/network.nc" link "link_1" attribute "p_max_pu" is 0.5
    And the PyPSA network "outputs/network.nc" link "link_1" attribute "p_min_pu" is 0.2
    And the PyPSA network "outputs/network.nc" storage unit "battery_1" has carrier "li-ion"

  Scenario: a thermal plant with an availability series comes back with that series, and a static limit no higher than its peak
    The forward hop writes rating = p_nom × the static p_max_pu, and active_power_limits.max =
    p_nom × the series peak. The hop back writes the static p_max_pu as the smaller of the two
    per unit of base_power, and
    scales the series by the limit alone, as Sienna applies a max_active_power series to
    active_power_limits.max and not to rating. PyPSA reads the series in place of the static
    p_max_pu, so "gas_1" keeps its whole series, also above its static p_max_pu of 0.5.
    Given a project-local pipeline "pypsa-round-trip" chaining pypsa-to-sienna then back
    And a PyPSA network
    And the network has 2 snapshots at 60 minute intervals
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network contains load "load_1" on "bus_1" with static p_set 100.0 carrier "electricity" type "residential"
    And the network contains generator "coal_1" on "bus_1" carrier "coal" p_nom 500.0 p_max_pu_series 0.4 0.8
    And the network contains generator "gas_1" on "bus_1" carrier "CCGT" p_nom 200.0 p_max_pu 0.5 p_max_pu_series 0.6 0.9
    And the network is saved as "inputs/round_trip_series.nc"
    And a user mappings file with all standard carriers
    When I run translate against "inputs/round_trip_series.nc" pipeline "pypsa-round-trip" writing the network back to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "coal_1" attribute "p_max_pu" is 0.8
    And the PyPSA network "outputs/network.nc" generator "coal_1" has a p_max_pu time series 0.4 0.8
    And the PyPSA network "outputs/network.nc" generator "gas_1" attribute "p_max_pu" is 0.5
    And the PyPSA network "outputs/network.nc" generator "gas_1" has a p_max_pu time series 0.6 0.9

  Scenario: the p_max_pu profiles of a thermal and a renewable generator come back unchanged
    Given a project-local pipeline "pypsa-round-trip" chaining pypsa-to-sienna then back
    And a PyPSA network
    And the network has 3 snapshots at 60 minute intervals
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network contains generator "coal_1" on "bus_1" carrier "coal" p_nom 500.0 p_max_pu_series 0.9 0.8 0.95
    And the network contains generator "solar_1" on "bus_1" carrier "solar" p_nom 100.0 p_max_pu_series 0.9 0.85 0.92
    And the network is saved as "inputs/round_trip.nc"
    And a user mappings file with all standard carriers
    When I run translate against "inputs/round_trip.nc" pipeline "pypsa-round-trip" writing the network back to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "coal_1" has a p_max_pu time series 0.9 0.8 0.95
    And the PyPSA network "outputs/network.nc" generator "solar_1" has a p_max_pu time series 0.9 0.85 0.92

  Scenario: a link whose reverse bound is larger than its capacity comes back with the same p_min_pu
    Given a project-local pipeline "pypsa-round-trip" chaining pypsa-to-sienna then back
    And a PyPSA network
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network contains bus "bus_2" carrier "AC" v_nom 380.0
    And the network contains link "link_1" from "bus_1" to "bus_2" with capacity 1000.0 MW efficiency 1.0 min dispatch fraction -1.5
    And the network is saved as "inputs/round_trip.nc"
    And a user mappings file with all standard carriers
    When I run translate against "inputs/round_trip.nc" pipeline "pypsa-round-trip" writing the network back to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "link_1" attribute "p_nom" is 1000.0
    And the PyPSA network "outputs/network.nc" link "link_1" attribute "p_min_pu" is -1.5

  Scenario: a renewable p_max_pu profile comes back unchanged when the static p_max_pu is below 1.0
    Given a project-local pipeline "pypsa-round-trip" chaining pypsa-to-sienna then back
    And a PyPSA network
    And the network has 3 snapshots at 60 minute intervals
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network contains generator "solar_1" on "bus_1" carrier "solar" p_nom 100.0 p_max_pu 0.5 p_max_pu_series 0.4 0.8 0.6
    And the network is saved as "inputs/round_trip.nc"
    And a user mappings file with all standard carriers
    When I run translate against "inputs/round_trip.nc" pipeline "pypsa-round-trip" writing the network back to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "solar_1" has a p_max_pu time series 0.4 0.8 0.6

  Scenario: a must-take renewable with a p_max_pu profile comes back with the p_min_pu it stated
    Given a project-local pipeline "pypsa-round-trip" chaining pypsa-to-sienna then back
    And a PyPSA network
    And the network has 3 snapshots at 60 minute intervals
    And the network contains bus "bus_1" carrier "AC" v_nom 380.0
    And the network contains generator "rooftop_1" on "bus_1" carrier "solar-rooftop" p_nom 50.0 p_min_pu 0.1 p_max_pu_series 0.8 0.4 0.6
    And the network is saved as "inputs/round_trip.nc"
    And a user mappings file with all standard carriers
    When I run translate against "inputs/round_trip.nc" pipeline "pypsa-round-trip" writing the network back to "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "rooftop_1" attribute "p_min_pu" is 0.1
    And the PyPSA network "outputs/network.nc" generator "rooftop_1" has a p_max_pu time series 0.8 0.4 0.6
