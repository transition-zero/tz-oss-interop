@slow @fork_unsafe
Feature: the direct route reads a line's impedance unit, its service and its dated limits
  The direct route writes a PyPSA network from the staged PLEXOS classes with no Sienna hop
  in between. A PLEXOS Line reaches it with the impedance unit the model states, the service
  that Units and Units Out leave it, and the flow limit that the snapshot window dates.

  Scenario: a per unit reactance reaches the network in Ohms
    PLEXOS states an impedance in per unit on a base of 100 MVA by its own convention, and a
    PyPSA line states one in Ohms. So each value multiplies by the base impedance of the
    from-bus voltage, which is 230 squared over 100.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "r" is 264.5
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "x" is 2116
    And the file "decisions.md" contains "the from-bus voltage squared / the stated impedance base"

  Scenario: a model that states Ohms says so in the mappings file and keeps its number
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/model.xml"
    And the PLEXOS mappings file states impedance in "ohm" on a base of 100 MVA
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "r" is 0.5
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "x" is 4

  Scenario: a line that runs no circuit arrives inactive
    An active line with no rating still joins the voltage law loops, so it adds a limit that
    the PLEXOS model does not have.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active
    And the file "decisions.md" contains "Units less Units Out, which is the circuits left in service"

  Scenario: a line out of service for part of the window keeps the share it still carries
    A PyPSA line states a flow limit for each snapshot, so the outage rides as the share of
    the rating that each snapshot leaves and the line stays active.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is active
    And the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 1.0 0.0

  Scenario: a rating that changes inside the window arrives as the peak and a share series
    The value in force at the first snapshot would not serve, because a line that opens the
    window at nothing would carry no flow whatever the series said.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And line "North_South" states "Max Rating" of 550 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 550
    And the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 0.0 1.0

  Scenario: a rating the model never enforces arrives lifted off the line
    PLEXOS states an Enforce Limits of 0 for Never. PyPSA reads s_max_pu as a multiple of the
    rating and states no upper bound on it, so a multiple that no flow of a real network
    reaches lifts the limit and leaves the rating the model states in place.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And line "North_South" states "Max Rating" of 550 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 550
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series

  Scenario: a line the model never limits still empties where every circuit is out
    A derate and the multiple that lifts a limit off a line fill the same column, so the
    derate carries the multiple. A line of no circuit in service moves no power, so the
    column reaches zero at that snapshot and the limit stays lifted at every other one.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 1000000.0 0.0
    And the log contains "lose every circuit at some snapshot and solve a power flow"

  Scenario: a transport line keeps the deepest reverse flow that the window dates
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 400 min flow -100
    And line "North_South" states "Min Flow" of -300 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -0.75
    And the log contains "date their reverse flow limit"

  Scenario: a line that states a resistance and no reactance moves power on its rating alone
    PyPSA builds the admittance of a line from one over its reactance, so a line of no
    reactance makes the solve matrix singular. Such a line becomes a transport link.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 0 max rating 900
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no line "North_South"
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the log contains "state no reactance that a power flow can solve"

  Scenario: a line whose model dates its circuit count takes no derate, and says so
    A PyPSA derate divides the circuits out by one circuit count for the whole run, so a
    model that dates the count states a shape the column cannot hold.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 2 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units" of 1 from "2026-01-02"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the log contains "date how many circuits they run"

  Scenario: a line that loses more circuits than it runs takes no derate, and says so
    The derate would fall below zero, which is no limit a line can hold.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 1 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 2 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the log contains "lose more circuits than they run"

  Scenario: a line that loses every circuit at one snapshot says what its voltage law costs
    PyPSA holds one topology for the whole run, so a line out of service at one snapshot
    keeps its voltage law there and its zero flow bounds the paths beside it too.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 1 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 1.0 0.0
    And the log contains "lose every circuit at some snapshot and solve a power flow"
    And the file "decisions.md" contains "its voltage law bounds the paths beside it"

  Scenario: a rating that falls below zero inside the window clamps that snapshot at zero
    A negative rating is no rating a line can hold, so the line keeps the peak of the window
    and carries no flow at the snapshot the model dates below zero.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating -50
    And line "North_South" states "Max Rating" of 20 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 20
    And the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 0.0 1.0
    And the log contains "state a dated flow limit below zero"

  Scenario: a flow limit below zero at one snapshot clamps the forward flow of a link alone
    A link states its reverse bound against its rating and not against the series, so the
    snapshot that clamps holds the forward flow and the link still carries reverse flow.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0 on line "North_South"
    And the model contains property "Reactance" of 0 on line "North_South"
    And the model contains property "Max Flow" of -400 on line "North_South"
    And the model contains property "Min Flow" of -100 on line "North_South"
    And line "North_South" states "Max Flow" of 200 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 200
    And the PyPSA network "outputs/network.nc" link "North_South" has a p_max_pu time series 0.0 1.0
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -0.5
    And the log contains "so the forward flow of each one clamps at zero there"
    And the file "decisions.md" contains "its reverse bound still holds the flow that the model states"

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
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1000000

  Scenario: a limit the model never enforces lifts off the reverse flow as well
    PyPSA reads both bounds of a link as a multiple of its rating, so a limit the model lifts
    off the forward flow has to lift off the reverse flow by the same multiple.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 400 min flow -100
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1000000

  Scenario: an outage derates both bounds of a link that moves power either way
    A link that carries its outage on the forward bound alone still moves its full flow
    backwards at a snapshot where every circuit is out.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 400 min flow -100
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" has a p_max_pu time series 1.0 0.0
    And the PyPSA network "outputs/network.nc" link "North_South" has a p_min_pu time series -0.25 0.0

  Scenario: a dated rating narrows the reverse flow of a link as well as the forward flow
    PyPSA reads both bounds of a link as a multiple of its rating, so a rating that falls to
    zero has to close the reverse flow too.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0 reactance 0 max rating 100
    And line "North_South" states "Max Rating" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 100
    And the PyPSA network "outputs/network.nc" link "North_South" has a p_max_pu time series 1.0 0.0
    And the PyPSA network "outputs/network.nc" link "North_South" has a p_min_pu time series -1.0 0.0

  Scenario: the derate divides by the circuit count the window states, not the one the XML holds
    A model that dates a property holds a placeholder in its XML file, so the count that
    divides the derate has to come from the window.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 1 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units" of 2 from "2026-01-01"
    And line "North_South" states "Units Out" of 2 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 1.0 0.0

  Scenario: a dated reverse limit of several bands keeps the band that governs
    A staged series names no band, so the band that the static collapse chose stands.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow bands "400, 400" min flow bands "-100, -20"
    And line "North_South" states "Min Flow" of -300 from "2026-01-02" in band 1
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -0.05
    And the log contains "carry a dated reverse flow limit of several bands"

  Scenario: a line that runs with one circuit out for the whole run says so
    A PyPSA derate rides on a staged series, so a static outage reaches no column, and the
    line carries the flow of all its circuits.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 2 on line "North_South"
    And the model contains property "Units Out" of 1 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 900
    And the PyPSA network "outputs/network.nc" line "North_South" is active
    And the log contains "run with some circuits out of service for the whole run"
    And the file "decisions.md" contains "a PyPSA derate rides on a staged series"

  Scenario: a dated forward limit leaves a stated reverse limit where the model put it
    PyPSA reads p_min_pu as a multiple of p_nom, so a Min Flow that the model states holds
    its own megawatts at every snapshot.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0 on line "North_South"
    And the model contains property "Reactance" of 0 on line "North_South"
    And the model contains property "Max Flow" of 400 on line "North_South"
    And the model contains property "Min Flow" of -100 on line "North_South"
    And line "North_South" states "Max Flow" of 200 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" link "North_South" has a p_max_pu time series 1.0 0.5
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -0.25
    And the PyPSA network "outputs/network.nc" link "North_South" has no p_min_pu time series
    And the file "decisions.md" does not contain "the reverse bound of the link times the share"

  Scenario: a rating of zero that PLEXOS never enforces says that the line carries no flow
    PyPSA states a flow limit as a multiple of the rating, so a rating of zero carries no
    flow however high the multiple is.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0
    And the log contains "state a rating of 0.0 and an Enforce Limits of Never"

  Scenario: a line that runs no circuit at any snapshot takes no full flow warning
    A line that leaves service for the whole window arrives inactive, so no report says that
    it carries the flow of all its circuits.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 1 on line "North_South"
    And the model contains property "Units Out" of 1 on line "North_South"
    And line "North_South" states "Units Out" of 2 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active
    And the log does not contain "lose more circuits than they run"

  Scenario: a rating stated below zero clamps at zero and the run says so
    A limit below zero is no limit a line can hold, so the line carries no flow rather than
    an upside-down one.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating -20
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0
    And the log contains "state a flow limit below zero for the whole run"

  Scenario: a per unit impedance from a bus of no voltage moves the branch to a link
    A per unit impedance converts against the base impedance of the from-bus voltage, so a
    voltage of zero gives no base to convert against. PyPSA solves no power flow over an AC
    line of zero reactance, so the branch moves power on its rating alone.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 0
    And the model contains node "South" in region "Grid" with voltage 0
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the PyPSA network "outputs/network.nc" has no lines
    And the log contains "run from a bus whose voltage states no base impedance"

  Scenario: a count of circuits out below zero gives the line no more flow than its rating
    A derate divides the circuits out by the circuits the line runs, so a count below zero
    would lift the limit above the rating.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of -1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the log contains "state a count of circuits out below zero"

  Scenario: a staged outage that holds one count derates the line and takes no report
    A staged series reaches a column however steady it is, so the line carries the share its
    circuits leave and no report says the outage was lost.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 2 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-01"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 0.5 0.5
    And the log does not contain "run with some circuits out of service for the whole run"
    And the file "decisions.md" contains "one less the circuits out of the line over the circuits it runs"

  Scenario: a dated limit that the branch does not read says so
    A line that states a Max Rating is bounded by it, so the Max Flow that the model dates
    reaches no column.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 500
    And the model contains property "Max Flow" of 400 on line "North_South"
    And line "North_South" states "Max Flow" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 500
    And the log contains "date the flow limit that their branch does not read"

  Scenario: a voltage that no base impedance follows moves the branch to a link
    A per unit impedance multiplies by the voltage squared, and a voltage of 1e200 squares
    past the largest number a computer holds, so no base converts the value and the branch
    moves power on its rating alone.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 1e200
    And the model contains node "South" in region "Grid" with voltage 1e200
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Susceptance" of 0.1 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the PyPSA network "outputs/network.nc" has no lines
    And the log contains "run from a bus whose voltage states no base impedance"

  Scenario: a reactance that the base impedance multiplies to zero moves the branch to a link
    A per unit reactance multiplies by the base impedance, and a base of 1e-294 against a
    reactance of 1e-40 gives a product below the smallest number a computer holds. PyPSA
    solves no power flow over an AC line of zero reactance, so the branch moves power on its
    rating alone.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 1e-146
    And the model contains node "South" in region "Grid" with voltage 1e-146
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 1e-40 max rating 900
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 900
    And the PyPSA network "outputs/network.nc" has no lines
    And the log contains "run from a bus whose voltage states no base impedance"

  Scenario: a reverse limit above the forward limit of a snapshot says so
    PyPSA reads both bounds of a link as a multiple of one rating, so a Min Flow above the
    limit that a snapshot leaves holds a lower bound above its upper bound.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0 on line "North_South"
    And the model contains property "Reactance" of 0 on line "North_South"
    And the model contains property "Max Flow" of 100 on line "North_South"
    And the model contains property "Min Flow" of 10 on line "North_South"
    And line "North_South" states "Max Flow" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is 0.1
    And the log contains "state a Min Flow above the flow limit that a snapshot of the window leaves"

  Scenario: a limit that falls to zero where the line is out states no conflict of bounds
    The outage scales both bounds of the link, so a snapshot that leaves no circuit in
    service holds a lower bound of zero against an upper bound of zero. The limit of that
    snapshot bounds nothing, so it contradicts no Min Flow.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0 on line "North_South"
    And the model contains property "Reactance" of 0 on line "North_South"
    And the model contains property "Max Flow" of 100 on line "North_South"
    And the model contains property "Min Flow" of 10 on line "North_South"
    And the model contains property "Units" of 1 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Max Flow" of 0 from "2026-01-02"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" has a p_max_pu time series 1.0 0.0
    And the log does not contain "state a Min Flow above the flow limit"

  Scenario: a susceptance that changes inside the window keeps the value furthest from zero
    No PyPSA column holds an impedance series, so the shunt susceptance reads the value of
    the window that sits furthest from zero, as the series impedances do.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Susceptance" of 0.1 on line "North_South"
    And line "North_South" states "Susceptance" of 0.2 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "b" is 0.000378072
    And the log contains "state an impedance that changes inside the window"

  Scenario: a count of circuits the model never states names no value in the audit trail
    One circuit is the translator default, so a model that states no Units states no count
    and the audit trail must not read as though it did.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units Out" of 1 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active
    And the file "decisions.md" contains "`plexos.Line.North_South.Units`<br>`plexos.Line.North_South.Units Out` = 1.0"

  Scenario: a branch that falls back to a link keeps the symmetry of its line
    An electrical line carries power either way, so the link that stands in for one whose
    reactance no base impedance converts carries power either way too.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 1e200
    And the model contains node "South" in region "Grid" with voltage 1e200
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Max Flow" of 75 on line "North_South"
    And the model contains property "Susceptance" of 0.1 on line "North_South"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 75
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1
    And the file "decisions.md" contains "Susceptance"

  Scenario: circuits that the model dates date the limit of the line too
    A model that dates Units alone states how many circuits stand at each snapshot, so the
    share of its highest count is the share of the limit that each snapshot holds. A line of
    no circuit in service moves no power.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 1 on line "North_South"
    And line "North_South" states "Units" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 900
    And the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 1.0 0.0

  Scenario: a dated limit that the model never enforces says that it reaches no column
    A line whose limit PLEXOS never enforces carries no rating series, so no snapshot of it
    reads the dated value and no snapshot clamps against a value below zero.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating -50
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And line "North_South" states "Max Rating" of 100 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the log contains "date a flow limit and state an Enforce Limits of Never"

  Scenario: a dated reverse limit that the model never enforces says that it reaches no column
    PyPSA reads both bounds of a link as a multiple of its rating, so an Enforce Limits of
    Never lifts the reverse bound too and the deepest Min Flow of the window reaches nothing.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains transport line "North_South" from "North" to "South" with max flow 100 min flow -100
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And line "North_South" states "Min Flow" of -300 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -1000000
    And the log contains "date a reverse flow limit and state an Enforce Limits of Never"

  Scenario: a reactance that the base impedance holds in ohms keeps the line electrical
    The ohm value is the one the line writes, so a line whose ohm value stands stays on the
    lines table. The reciprocal of the same base overflows, and that formula belongs to a
    susceptance.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 1e-153
    And the model contains node "South" in region "Grid" with voltage 1e-153
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 2 max rating 900
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no link "North_South"
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 900

  Scenario: a dated limit past the largest number keeps the limit the line states
    A peak that states no number bounds nothing, so the line keeps the limit it states for
    the whole run instead of an unbounded capacity.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 75
    And line "North_South" states "Max Rating" of 1e309 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 75
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the log contains "date a flow limit past the largest number a computer holds"

  Scenario: a dated limit below zero that bounds both directions says so
    A link that states no Min Flow carries its own limit against its forward direction, so
    a limit below zero leaves the link no flow either way at that snapshot.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 0 max rating 100
    And line "North_South" states "Max Rating" of -10 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 100
    And the log does not contain "so the forward flow of each one clamps at zero there"
    And the log contains "so each such snapshot clamps at zero and the line carries no flow there"
