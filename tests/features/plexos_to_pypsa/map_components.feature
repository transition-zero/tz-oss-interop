@slow @fork_unsafe
Feature: plexos_to_pypsa maps PLEXOS Nodes, Loads, and Lines onto a PyPSA network
  The plexos_to_pypsa_map_components step turns the staged PLEXOS classes into PyPSA
  destination tables: each Node becomes a Bus, each Region Load property becomes a Load
  on that region's node, and each Line becomes a Link (no impedance) or a Line
  (electrical). The whole pipeline is exercised end-to-end by translating a model and
  reading back the emitted PyPSA network.

  Scenario: a Node becomes a Bus carrying its voltage, control, and region
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains slack node "Slack_Node" in region "Grid" with voltage 500
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" bus "Grid_Node" attribute "v_nom" is 230
    And the PyPSA network "outputs/network.nc" bus "Grid_Node" has control "PQ"
    And the PyPSA network "outputs/network.nc" bus "Grid_Node" has carrier "AC"
    And the PyPSA network "outputs/network.nc" bus "Grid_Node" has location "Grid"
    And the PyPSA network "outputs/network.nc" bus "Slack_Node" has control "Slack"

  Scenario: a Node with no Voltage falls back to the PyPSA bus default
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Plain_Node" in region "Grid"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "Plain_Node" attribute "v_nom" is 1

  Scenario: a Region Load property becomes a static Load on that region's node
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains region load "Grid" with peak 30000
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" load "Grid_load" has bus "Grid_Node"
    And the PyPSA network "outputs/network.nc" load "Grid_load" attribute "p_set" is 30000

  Scenario: a Load object becomes a static Load on the node it joins
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains a Load object "Grid_Homes" on node "Grid_Node" with peak 400
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" load "Grid_Homes" has bus "Grid_Node"
    And the PyPSA network "outputs/network.nc" load "Grid_Homes" attribute "p_set" is 400

  Scenario: a Node named External is translated like any other Node
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains region "Imports"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains node "External" in region "Imports" with voltage 500
    And the model contains region load "Imports" with peak 5000
    And the model contains transport line "Import" from "Grid_Node" to "External" with max flow 500 min flow 0
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "External" attribute "v_nom" is 500
    And the PyPSA network "outputs/network.nc" bus "External" has location "Imports"
    And the PyPSA network "outputs/network.nc" load "Imports_load" has bus "External"
    And the PyPSA network "outputs/network.nc" load "Imports_load" attribute "p_set" is 5000
    And the PyPSA network "outputs/network.nc" link "Import" has bus1 "External"

  Scenario: a Region carrying Load but containing no Node contributes no Load
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains region "Orphan"
    And the model contains region load "Orphan" with peak 4000
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no loads
    And the PyPSA network "outputs/network.nc" has 1 bus

  Scenario: a Region carrying Load across several Nodes leaves that demand out
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains region load "Grid" with peak 30000
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "Regions carrying Load contain more than one Node"
    And the PyPSA network "outputs/network.nc" has no loads
    And the PyPSA network "outputs/network.nc" has 2 buses
    And the file "decisions.md" contains "a Sienna load sits on one bus, so demand over several Nodes has no home"

  Scenario: Region Loads given as participation shares are left out rather than read as MW
    Given a Plexos model
    And the model contains region "North"
    And the model contains region "South"
    And the model contains node "North_Node" in region "North" with voltage 230
    And the model contains node "South_Node" in region "South" with voltage 230
    And the model contains region load "North" with peak 0.6
    And the model contains region load "South" with peak 0.4
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "participation shares of a system-wide demand profile"
    And the PyPSA network "outputs/network.nc" has no loads
    And the file "decisions.md" contains "| `plexos.Region.North.Load` = 0.6 |  |  | the Region Loads are participation shares of a system-wide profile, not MW, and translating shares is not supported |"

  Scenario: a lone region asking for one megawatt is one megawatt, not a whole-system share
    A single region's Load of 1.0 satisfies the same arithmetic as a set of shares summing
    to one, so a share is only read into a split the model actually made across regions.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains region load "Grid" with peak 1.0
    And the model is saved as "inputs/lone_region.xml"
    When I run translate against "inputs/lone_region.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 load
    And the PyPSA network "outputs/network.nc" load "Grid_load" attribute "p_set" is 1.0

  Scenario: a file-backed Region Load profile becomes a time-varying p_set
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains region load "Grid" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" load "Grid_load" has a p_set time series 100 200 300

  Scenario: a transport Line becomes a Link bounded by its flow limits
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 1000 min flow -1000
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" has bus0 "North"
    And the PyPSA network "outputs/network.nc" link "North_South" has bus1 "South"
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 1000
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1
    And the PyPSA network "outputs/network.nc" has no lines

  Scenario: a banded Line rating collapses to its governing value (lowest / highest)
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow bands "1200, 800" min flow bands "-800, -600"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 800
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -0.75

  Scenario: an electrical Line carrying impedance becomes a Line
    PLEXOS states Resistance and Reactance in per unit on a base of 100 MVA, and PyPSA states
    a line impedance in Ohms. So each value multiplies by the base impedance of the from-Node
    voltage, which is 230 squared over 100, or 529 Ohms.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "r" is 264.5
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "x" is 2116
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 900
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "num_parallel" is 1
    And the PyPSA network "outputs/network.nc" has no links

  Scenario: an electrical Line of no reactance becomes a Link rather than a short
    PyPSA builds the admittance of a line from one over its reactance, so a line that states
    a resistance and no reactance makes the solve matrix singular. Such a line moves power on
    its rating alone, and the resistance it states reaches no field.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 0 max rating 900
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no lines
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the log contains "state no reactance that a power flow can solve"

  Scenario: a Line that the model takes out of service arrives inactive
    PLEXOS states how many circuits of a line run as Units, and how many are out as Units
    Out. A line with no circuit left in service is not available.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units Out" of 1 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active

  Scenario: a limit the model never enforces does not bind the Line
    PLEXOS states Enforce Limits 0 for a line whose flow limit never applies. PyPSA states a
    limit as a multiple of the rating, so the line keeps its rating and takes a multiple that
    no flow reaches.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 900
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000

  Scenario: a rating of zero keeps the Line at zero although the model enforces no limit
    PyPSA states a limit as a multiple of the rating, and every multiple of 0.0 is 0.0, so
    the one line the multiple cannot free is named.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0
    And the log contains "state a rating of 0.0 and an Enforce Limits of Never"

  Scenario: a limit the model never enforces still binds a line that steps voltage
    A line between two nodes of different voltage becomes a transformer, and a Sienna
    TransformerCircuit states a rating that no sidecar field turns off.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "High" in region "Grid" with voltage 230
    And the model contains node "Low" in region "Grid" with voltage 110
    And the model contains electrical line "High_Low" from "High" to "Low" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Enforce Limits" of 0 on line "High_Low"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "state an Enforce Limits of Never and reach no Sienna Line"

  Scenario: a limit the model never enforces lifts off a branch that is no Sienna Line
    A Sienna TwoTerminalGenericHVDCLine states no multiple of its rating, so the sidecar
    states the multiple and the link keeps the rating as its capacity alone.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 900 min flow -900
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1000000

  Scenario: a limit the model never enforces lifts off a branch that states no reverse flow
    The ratings of the branch carry no reverse flow to lift, so the sidecar states the
    reverse bound as well, and the link moves power both ways without a limit.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 900 min flow 0
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1000000

  Scenario: a limit the model never enforces lifts off a branch that states no Min Flow
    An Enforce Limits of Never lifts the limit off the branch, so the reverse flow of the
    link reads the same multiple whether the line states a Min Flow or not.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Max Flow" of 400 on line "North_South"
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1000000

  Scenario: a limit the model always enforces leaves the Line at its rating
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Enforce Limits" of 2 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1

  Scenario: a Line's expansion type does not change how it is dispatched
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 500
    And the model contains node "South" in region "Grid" with voltage 500
    And the model contains transport line "North_South" from "North" to "South" with max flow 2000 and expansion type DC
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 2000
    And the PyPSA network "outputs/network.nc" link "North_South" has carrier "AC"
    And the PyPSA network "outputs/network.nc" bus "North" has carrier "AC"
    And the PyPSA network "outputs/network.nc" bus "South" has carrier "AC"

  Scenario: a node a market trades at is a bus, so the line reaching it carries its imports
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid" with voltage 230
    And the model contains node "Palo_Verde_Hub" in region "Grid"
    And the model contains market "Ext Purchase" trading at node "Palo_Verde_Hub"
    And the model contains transport line "Import" from "Palo_Verde_Hub" to "Grid_Node" with max flow 500 min flow 0
    And the model is saved as "inputs/market_node.xml"
    When I run translate against "inputs/market_node.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "Palo_Verde_Hub" has carrier "AC"
    And the PyPSA network "outputs/network.nc" link "Import" attribute "p_nom" is 500

  Scenario: a Line missing an endpoint membership is skipped
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains line "Dangling" from "North" with no Node To
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no links
    And the PyPSA network "outputs/network.nc" has no lines

  Scenario: a wheeling charge prices each MWh moved over a transport line
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 500 min flow 0
    And the model states line "North_South" property "Wheeling Charge" as 7.5
    And the model is saved as "inputs/wheeling.xml"
    When I run translate against "inputs/wheeling.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "marginal_cost" is 7.5

  Scenario: a profile that does not fit the window is left off, naming the Model that would settle it
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "profiles/load.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "10, 20, 30, 40, 50"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=file:SolarProfile"
    And the model contains model "NoHorizon"
    And the model contains model "Peak Season"
    And the model contains horizon "H1" on model "Peak Season" starting "2026-09-01" spanning 1 days at 24 periods per day
    And the model is saved as "inputs/mixed.xml"
    When I run translate against "inputs/mixed.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "the snapshot window holds"
    And the log contains "Set the source's 'model' parameter"
    And the log contains "'Peak Season'"
    And the PyPSA network "outputs/network.nc" load "Grid_Node" has a p_set time series 100 200 300
    And the PyPSA network "outputs/network.nc" generator "Solar1" has no p_max_pu time series
    And the file "decisions.md" contains "| `plexos.Generator.Solar1.Rating` = profile |  |  | the profile carries 5 values but the snapshot window holds 3, so the component keeps its static value instead |"

  Scenario: a profile off the window on a line leaves a namesake generator's profile in place
    A Line and a Generator of one name hold their own Units Out profile under one series
    name, so a drop on the line leaves the generator's profile on the network.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains node "South" in region "Grid"
    And the model contains data file "LoadProfile" at "profiles/load.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model contains data file "GenOutage" at "profiles/gen_outage.csv" with hourly values "0, 1, 0"
    And the model contains generator "North_South" with "node=Grid_Node, category=Solar, Max Capacity=100, Units=2"
    And generator "North_South" has property "Units Out" from data file "GenOutage"
    And the model contains data file "LineOutage" at "profiles/line_outage.csv" with hourly values "0, 1, 0, 1, 0"
    And the model contains transport line "North_South" from "Grid_Node" to "South" with max flow 500 min flow 0
    And line "North_South" has property "Units Out" of 0 from data file "LineOutage"
    And the model is saved as "inputs/namesake.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/namesake.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the log contains "the snapshot window holds"
    And the PyPSA generator "North_South" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.5

  Scenario: of two profiles under one property, the one that does not fit the window is left off
    # Both Ratings stage under one (Generator, Rating) series, so the within-series check
    # names this first; the cross-series window guard covers profiles staged apart.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Hourly" at "profiles/hourly.csv" with hourly values "10, 20, 30, 40"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=file:Hourly"
    And the model contains data file "Shorter" at "profiles/shorter.csv" with hourly values "10, 20"
    And the model contains generator "Solar2" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=file:Shorter"
    And the model contains model "Peak Season"
    And the model contains horizon "H1" on model "Peak Season" starting "2026-09-01" spanning 1 days at 24 periods per day
    And the model is saved as "inputs/shared_key.xml"
    When I run translate against "inputs/shared_key.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "the snapshot window holds 4 steps"
    And the log contains "Rating on Solar2 carries 2"
    And the PyPSA network "outputs/network.nc" generator "Solar1" has a p_max_pu time series 0.1 0.2 0.3 0.4
    And the PyPSA network "outputs/network.nc" generator "Solar2" has no p_max_pu time series
    And the decisions report contains "| `plexos.Generator.Solar2.Rating` = profile |  |  | the profile carries 2 values but the snapshot window holds 4, so the component keeps its static value instead | $source_leg$ | $source_window_step$ |"

  Scenario: a transport Line carrying no rating becomes a Link that can move nothing
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 0
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is 0

  Scenario: a Node explicitly marked not slack takes PQ control
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains non-slack node "Plain_Node" in region "Grid" with voltage 230
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" bus "Plain_Node" has control "PQ"

  Scenario: a Line carrying a reverse limit but no rating moves power one way
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with min flow -500 and no max flow
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is 0
    And the file "decisions.md" contains "no Max Flow to scale it against"

  Scenario: values PyPSA has nowhere to put are recorded as dropped
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains property "VoLL" of 10000 on region "Grid"
    And the model contains property "Price of Dump Energy" of 5 on region "Grid"
    And the model contains transport line "North_South" from "North" to "South" with max flow 1000 min flow 0
    And the model contains property "Wheeling Charge Back" of 3 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "decisions.md" contains "Sienna has no home for a region VoLL"
    And the file "decisions.md" contains "Sienna has no home for a region Price of Dump Energy"
    And the file "decisions.md" contains "the wheeling charge is dropped"

  Scenario: a model that states its impedance in Ohms says so in the mappings file
    PLEXOS declares its impedance unit as per unit, and a model that holds Ohms instead says
    so in the `network` section of the mappings file. The value then divides by the base
    impedance of the from-Node voltage to reach Sienna, and the back leg multiplies by it
    again, so PyPSA holds the Ohm value the model states.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/ohms.xml"
    And the PLEXOS mappings file states impedance in "ohm" on a base of 100 MVA
    When I run translate against "inputs/ohms.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "r" is 0.5
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "x" is 4

  Scenario: an impedance base of infinity is no base, and the run says so
    Every per unit impedance divides by the base, so a base of infinity turns each one into
    zero and leaves a line that no power flow can solve.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/model.xml"
    And the PLEXOS mappings file states impedance in "per_unit" on a base written as ".inf"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the printed output contains "impedance_base_mva"

  Scenario: a per unit impedance on a base other than 100 MVA rebases to the Sienna base
    Sienna states an impedance in per unit on a 100 MVA system base. A model whose own base is
    200 MVA states that base, and each value halves to reach the Sienna base. PyPSA then holds
    the value in Ohms, which is 2 x 529 / 2.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 1 reactance 2 max rating 900
    And the model is saved as "inputs/rebased.xml"
    And the PLEXOS mappings file states impedance in "per_unit" on a base of 200 MVA
    When I run translate against "inputs/rebased.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "x" is 529
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "r" is 264.5

  Scenario: a near-zero reactance survives the rounding the sink applies
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "Coupler" from "North" to "South" resistance 0.0000002 reactance 0.0000003 max rating 900
    And the model is saved as "inputs/coupler.xml"
    When I run translate against "inputs/coupler.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "Coupler" attribute "x" is 0.0001587
    And the PyPSA network "outputs/network.nc" line "Coupler" attribute "r" is 0.0001058

  Scenario: a trace row whose date states no period is left out and named, not a crash
    A trace file edited by hand can keep a row that states a day but no period. That row is
    at no point in time, so the run leaves it out and says which file held it, where it
    used to stop with a datetime subtracted from nothing.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "Load" at "profiles/load.csv" with hourly values "100, 200, 300"
    And the model contains load "North_Node" with peak 300 from data file "Load"
    And the model is saved as "inputs/undated.xml"
    And the trace file "inputs/profiles/load.csv" also holds the row "2026,1,1,,999"
    When I run translate against "inputs/undated.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the log contains "profiles/load.csv holds 1 row(s) whose date cannot be read as a point in time, so each is left out"

  Scenario: a trace that states one period twice gives the first row, and says so
    A trace file can state the same period twice with two values. The first row in the file
    wins, so the run gives the same series each time.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains data file "Load" at "profiles/load.csv" with hourly values "100, 200, 300"
    And the model contains load "North_Node" with peak 300 from data file "Load"
    And the model is saved as "inputs/repeated.xml"
    And the trace file "inputs/profiles/load.csv" also holds the row "2026,1,1,2,999"
    When I run translate against "inputs/repeated.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" load "North_Node" has a p_set time series 100 200 300
    And the log contains "profiles/load.csv states 1 date(s) more than once, with different values, so the first row in the file is used"

  Scenario: a Region VoLL is reported as dropped, because Sienna has no home for one
    Given a Plexos model
    And the model contains region "Grid" with VoLL 2000
    And the model contains node "North" in region "Grid" with voltage 500
    And the model contains load "North" with peak 1000
    And the model is saved as "inputs/unpriced_voll.xml"
    When I run translate against "inputs/unpriced_voll.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "decisions.md" contains "Sienna has no home for a region VoLL"

  Scenario: a Line that states zero impedance becomes a Link, not a short circuit
    # A PyPSA Line of zero reactance is a short, and a power flow over it has no solution.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 220
    And the model contains node "South" in region "Grid" with voltage 220
    And the model contains electrical line "Coupler" from "North" to "South" resistance 0 reactance 0 max rating 500
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "Coupler" has bus0 "North"
    And the PyPSA network "outputs/network.nc" link "Coupler" has bus1 "South"
    And the PyPSA network "outputs/network.nc" link "Coupler" attribute "p_nom" is 500
    And the PyPSA network "outputs/network.nc" link "Coupler" attribute "p_min_pu" is -1
    And the PyPSA network "outputs/network.nc" has no lines
    And the log contains "state zero for every impedance they name"
    And the file "decisions.md" contains "so it moves power on its rating alone"

  Scenario: a zero-impedance tie bounded by Max Flow still moves power both ways
    # As an electrical Line it carried a symmetric rating, and it states no Min Flow to
    # bound its reverse direction, so the transport branch keeps that symmetry.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 220
    And the model contains node "South" in region "Grid" with voltage 220
    And the model contains electrical line "Coupler" from "North" to "South" resistance 0 reactance 0 max rating 0
    And the model contains property "Max Flow" of 400 on line "Coupler"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "Coupler" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" link "Coupler" attribute "p_min_pu" is -1

  Scenario: a transport line that states a Max Flow of zero moves nothing
    # A stated zero is a limit the model states, and never a limit it left out.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 0 min flow 0
    And the model contains property "Max Rating" of 550 on line "North_South"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 0

  Scenario: a Line that states one impedance above zero stays an electrical Line
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 220
    And the model contains node "South" in region "Grid" with voltage 220
    And the model contains electrical line "Tie" from "North" to "South" resistance 0 reactance 0.02 max rating 500
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "Tie" attribute "s_nom" is 500
    And the PyPSA network "outputs/network.nc" has no links

  Scenario: a transport line bounded by its thermal rating moves power both ways
    A Max Rating is a thermal limit, so it holds against the forward direction too, and a
    line that states no impedance and no Max Flow carries it either way.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model states line "North_South" property "Max Rating" as 700
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 1 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 700
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1

  @slow @fork_unsafe
  Scenario: a dated reactance that falls below zero keeps the line electrical
    A model states a negative reactance for a line that compensates its own impedance, and
    a power flow solves it, so the window reads the value furthest from zero.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0.01 on line "North_South"
    And the model contains property "Reactance" of 0 on line "North_South"
    And the model contains property "Max Rating" of 900 on line "North_South"
    And line "North_South" states "Reactance" of -0.02 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 1 line
    And the PyPSA network "outputs/network.nc" has 0 links
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "x" is -10.58

  @slow @fork_unsafe
  Scenario: a voltage that no base impedance follows never stops the hub route
    The back leg multiplies a per unit impedance by the voltage squared, and a voltage of
    1e200 squares past the largest number a computer holds, so the reactance of the line
    reaches no ohm value. PyPSA solves no power flow over a line of zero reactance, so the
    run leaves that line out and names it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 1e200
    And the model contains node "South" in region "Grid" with voltage 1e200
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no lines
    And the log contains "state a reactance above zero that reaches no ohm value a power flow can solve"
    And the file "decisions.md" contains "the base impedance of the from-bus leaves this reactance at zero ohms"

  @slow @fork_unsafe
  Scenario: a demand whose data file staged no series writes no load
    The number the XML states beside a file reference is a placeholder, so writing it would
    give a load of 0 MW that the model never meant.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model names data file "Demand" at "Demand\DE00.csv" but the package omits it
    And the model contains load "Grid_Node" with peak 0 from data file "Demand"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 0 loads
    And the log contains "name a Data File for their Load that staged no series"
    And the file "decisions.md" contains "names the Data File Demand\DE00.csv for its Load, which staged no series for it"

  Scenario: a positive Min Flow reaches the link as the lower bound of its flow
    A Sienna branch holds no forward minimum, so the share of the capacity that the line
    must carry travels in the sidecar and the link reads it back as a lower bound.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 100 min flow 20
    And the model contains property "Enforce Limits" of 2 on line "North_South"
    And line "North_South" states "Min Flow" of 30 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 100
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is 0.2
