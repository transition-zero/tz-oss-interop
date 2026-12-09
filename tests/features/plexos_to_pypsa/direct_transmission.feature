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

  Scenario: an outage of a line the model never limits reaches no column, and says so
    A derate and the multiple that lifts a limit off a line fill the same column, so a line
    that carries the multiple takes no derate: the derate would put the limit back.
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
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the log contains "lose circuits inside the window and state an Enforce Limits of Never"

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
