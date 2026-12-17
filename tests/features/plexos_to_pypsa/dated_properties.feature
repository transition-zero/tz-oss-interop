@slow @fork_unsafe
Feature: a PLEXOS property dated to a period is read for the year being translated
  PLEXOS stamps a property value with the dates it applies between, so one model
  states a different capacity, fuel price or outage for each period of its horizon.
  A PyPSA network holds one value per component for its whole run, so the year to
  translate is asked for and the model is read as it stood in that year: the
  snapshots narrow to it, each value is the one in force when the year opens, and
  a value that changes during the year becomes a time series over the snapshots.

  Scenario: a capacity dated to a later year is not the capacity of an earlier one
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And generator "Farm" states "Max Capacity" of 400 from "2028-01-01"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100

  Scenario: the same model translated for the later year takes the later capacity
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And generator "Farm" states "Max Capacity" of 400 from "2028-01-01"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 1096 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2028 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 400

  Scenario: the snapshots are the horizon narrowed to the year asked for
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=50"
    And generator "Farm" states "Max Capacity" of 100 from "2027-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-12-30" spanning 4 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2027 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 snapshots
    And the PyPSA network "outputs/network.nc" generator "Farm" has a p_max_pu time series 0.5 1.0

  Scenario: a capacity that rises during the year holds the generator down until it does
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=50"
    And generator "Farm" states "Max Capacity" of 100 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100
    And the PyPSA network "outputs/network.nc" generator "Farm" has a p_max_pu time series 0.5 1.0

  Scenario: a rating that rises during the year holds the line down until it does
    A Sienna Line states one rating, so the rating holds the peak of the horizon and the
    share the line carries at each snapshot rides the companion parquet beside the sidecar.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And line "North_South" states "Max Rating" of 550 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 550
    And the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 0.0 1.0

  Scenario: a rating the model never enforces takes no series to put the limit back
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
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 550
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000

  Scenario: a limit the model never enforces takes no series although another line carries one
    A reader of the companion parquet applies every row it holds, so a line that carries no
    series must put no row in it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains node "East" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And line "North_South" states "Max Rating" of 550 from "2026-01-02"
    And the model contains electrical line "North_East" from "North" to "East" resistance 0.5 reactance 4 max rating 0
    And the model contains property "Enforce Limits" of 0 on line "North_East"
    And line "North_East" states "Max Rating" of 700 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 0.0 1.0
    And the PyPSA network "outputs/network.nc" line "North_East" has no s_max_pu time series
    And the PyPSA network "outputs/network.nc" line "North_East" attribute "s_max_pu" is 1000000

  Scenario: a line limited by Max Flow takes the series of its own property
    Each line states its own limit, so a line that states no Max Rating reads its dated Max
    Flow even where another line of the model dates a Max Rating.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains node "East" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 0
    And line "North_South" states "Max Rating" of 550 from "2026-01-02"
    And the model contains line "North_East" from "North" to "East" with no flow limits
    And the model contains property "Resistance" of 0.5 on line "North_East"
    And the model contains property "Reactance" of 4 on line "North_East"
    And the model contains property "Max Flow" of 0 on line "North_East"
    And line "North_East" states "Max Flow" of 700 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_East" attribute "s_nom" is 700
    And the PyPSA network "outputs/network.nc" line "North_East" has a s_max_pu time series 0.0 1.0
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 550

  Scenario: a line out of service for part of the window stays in the network for all of it
    A Sienna branch holds no availability series, so the line that comes back inside the
    window stays available, and the outage it loses is named.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units Out" of 1 on line "North_South"
    And line "North_South" states "Units Out" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is active
    And the log contains "leave service for part of the snapshot window"

  Scenario: a partial outage names the count of the snapshot that empties the line
    The two counts meet on the snapshot, so the report of a line that loses every circuit
    names what the model states at that one snapshot. Units Out stands at one where the
    line still runs a circuit, so the count that empties the line is a Units of zero.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 2 on line "North_South"
    And the model contains property "Units Out" of 1 on line "North_South"
    And line "North_South" states "Units" of 0 from "2026-01-02"
    And line "North_South" states "Units Out" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the log contains "leave service for part of the snapshot window"
    And the file "decisions.md" contains "`plexos.Line.North_South.Units` = 0.0 |"

  Scenario: two counts that change on dates of their own meet at every snapshot
    A dated property holds its value until the date it next changes on, and the source reads
    it at every snapshot of the window. So the two counts of a line that changes them on dates
    of their own meet at each snapshot, and neither reads the value the line opens with there.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 2 on line "North_South"
    And the model contains property "Units Out" of 2 on line "North_South"
    And line "North_South" states "Units" of 1 from "2026-01-02"
    And line "North_South" states "Units Out" of 1 from "2026-01-03"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 3 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active
    And the log does not contain "leave service for part of the snapshot window"

  Scenario: a line out of service through the whole window arrives inactive
    The outage changes inside the window, so the span decides, and the line is out at every
    snapshot of it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units Out" of 1 on line "North_South"
    And line "North_South" states "Units Out" of 2 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active
    And the log does not contain "leave service for part of the snapshot window"

  Scenario: a rating below zero carries no flow rather than an upside-down limit
    PyPSA reads s_max_pu as a multiple of the rating, so a negative share would give the
    line a lower bound above its upper bound.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0.5 on line "North_South"
    And the model contains property "Reactance" of 4 on line "North_South"
    And the model contains per-object data file "Ratings" at "profiles/ratings.csv" with values "North_South: -50, 100"
    And line "North_South" has property "Max Rating" of 100 from data file "Ratings"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 100
    And the PyPSA network "outputs/network.nc" line "North_South" has a s_max_pu time series 0.0 1.0
    And the log contains "state a dated rating below zero"

  Scenario: a limit the model never enforces clamps no snapshot below zero
    A line whose Enforce Limits states Never carries no share series, so a snapshot that the
    model dates below zero reaches no field and the line keeps its whole rating.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 100
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And line "North_South" states "Max Rating" of -10 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 100
    And the log does not contain "state a dated rating below zero"

  Scenario: a rating that stays below zero gives the line no rating at all
    A rating below zero is no rating a line can hold, so the peak of the window takes zero
    rather than the value closest to it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0.5 on line "North_South"
    And the model contains property "Reactance" of 4 on line "North_South"
    And the model contains per-object data file "Ratings" at "profiles/ratings.csv" with values "North_South: -50, -20"
    And line "North_South" has property "Max Rating" of 100 from data file "Ratings"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series

  Scenario: a limit that the model dates keeps the value the window opens on
    SiennaSchemas holds no series against a rating, so only the first value of Enforce
    Limits lands, and the line is named.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Enforce Limits" of 0 on line "North_South"
    And line "North_South" states "Enforce Limits" of 2 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000
    And the log contains "change Enforce Limits inside the snapshot window"

  Scenario: a line that steps voltage keeps the peak of a dated rating, and says so
    Only a Sienna Line carries a rating series, so a transformer keeps one rating and the
    time shape it loses is recorded.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "High" in region "Grid" with voltage 230
    And the model contains node "Low" in region "Grid" with voltage 110
    And the model contains electrical line "High_Low" from "High" to "Low" resistance 0.5 reactance 4 max rating 0
    And line "High_Low" states "Max Rating" of 550 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" transformer "High_Low" attribute "s_nom" is 550
    And the log contains "state a dated rating and reach no Sienna Line"

  Scenario: a rating file of zeros holds the line at zero and not at its placeholder
    The value in the XML is a placeholder that the data file replaces, so a file of zeros
    leaves the line with no rating at all.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0.5 on line "North_South"
    And the model contains property "Reactance" of 4 on line "North_South"
    And the model contains per-object data file "Ratings" at "profiles/ratings.csv" with values "North_South: 0, 0"
    And line "North_South" has property "Max Rating" of 100 from data file "Ratings"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0

  Scenario: a candidate's dated capacity is a share of the capacity it may build
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0.07, Economic Life=25"
    And generator "REZ" states "Max Capacity" of 100 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "REZ" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" generator "REZ" has a p_max_pu time series 0.5 1.0

  Scenario: an outage dated between two days ends when the second one does
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100, Units=1"
    And generator "Farm" states "Units Out" of 1 from "2026-01-02" to "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 3 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" has a p_max_pu time series 1.0 0.0 1.0

  Scenario: a fuel priced by date costs the generator burning it what it costs that day
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=2, VO&M Charge=5"
    And the model contains fuel "Gas" with price 10
    And fuel "Gas" costs 30 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "GasPlant" has a marginal_cost time series 25.0 65.0

  Scenario: a start fuel priced by date prices the start from the mean of its own series
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=2"
    And the model contains fuel "Gas" with price 10
    And fuel "Gas" costs 30 from "2026-01-02"
    And generator "GasPlant" burns 100 of fuel "Gas" to start
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/dated_start_fuel.xml"
    When I run translate against "inputs/dated_start_fuel.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA generator "GasPlant" in "outputs/network.nc" has "start_up_cost" equal to 2000
    And the file "decisions.md" contains "Offtake at Start x the fuel's price, where the price is the mean of the fuel's own dated price series"

  Scenario: the static marginal cost of a fuel priced by date is the mean of its own series
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=2, VO&M Charge=5"
    And the model contains fuel "Gas" with price 10
    And fuel "Gas" costs 30 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA generator "GasPlant" in "outputs/network.nc" has "marginal_cost" equal to 45
    And the file "decisions.md" contains "the mean of the fuel's own dated price series"

  Scenario: a generator whose units start at zero and rise in a later year is built in it
    The plan commits this candidate for 2032, which the 2026 network still records, so a
    reader knows the year the model brings it into service.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "REZ" with "node=Grid_Node, category=Wind, Max Capacity=100, Units=0, Max Units Built=1, Build Cost=900000, WACC=0.07, Economic Life=25"
    And generator "REZ" states "Units" of 1 from "2032-01-01"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/built_later.xml"
    When I run translate against "inputs/built_later.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "REZ" attribute "build_year" is 2032
    And the file "decisions.md" contains "the first year the dated Units rise above zero"

  Scenario: a generator whose units fall to zero in a later year retires in it
    PyPSA has no retirement year, so the sidecar carries it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "OldCoal" with "node=Grid_Node, category=Coal, Max Capacity=500, Units=2"
    And generator "OldCoal" states "Units" of 0 from "2035-01-01"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/retires_later.xml"
    When I run translate against "inputs/retires_later.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "OldCoal" attribute "p_nom" is 1000
    And the file "outputs/extensions.json" parses as JSON with "generator.0.retirement_year" set to 2035
    And the file "decisions.md" contains "the last year the dated Units fall back to zero"

  Scenario: a generator whose units return after a dated zero is mothballed, not retired
    A zero band that gives way again to the units the generator already runs takes the
    plant out for those years alone, so neither end of a life is stated.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Mothball" with "node=Grid_Node, category=Coal, Max Capacity=500, Units=2"
    And generator "Mothball" states "Units" of 0 from "2035-01-01" to "2040-12-31"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/mothballed.xml"
    When I run translate against "inputs/mothballed.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Mothball" attribute "p_nom" is 1000
    And the PyPSA network "outputs/network.nc" generator "Mothball" attribute "build_year" is 0
    And the file "outputs/extensions.json" does not contain "retirement_year"

  Scenario: a generator that dates no units states neither year
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Steady" with "node=Grid_Node, category=Coal, Max Capacity=500, Units=1"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/undated_units.xml"
    When I run translate against "inputs/undated_units.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Steady" attribute "build_year" is 0
    And the file "outputs/extensions.json" does not contain "retirement_year"

  Scenario: a data file that dates one value for each object gives the value in force
    A data file headed Name, Year, Month, Day and Value states what a dated property row
    states: one value for each object, from a date onward. The XML holds a placeholder.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains generator "Park" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 1     | 1   | 80    |
      | Park | 2026 | 1     | 1   | 30    |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And generator "Park" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 80
    And the PyPSA network "outputs/network.nc" generator "Park" attribute "p_nom" is 30

  Scenario: a data file that dates one object twice on the same date gives the first row
    A file can state one object twice for the same date with two values. The first row in
    the file wins, and the warning names the object.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 1     | 1   | 80    |
      | Farm | 2026 | 1     | 1   | 120   |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 80
    And the log contains "Gen_MaxCapacity.csv states 1 object(s) more than once for the same date, with different values, so the first row in the file is used: Farm"

  Scenario: a value that a data file changes within the year becomes a series of steps
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 12    | 30  | 50    |
      | Farm | 2027 | 1     | 2   | 100   |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-12-30" spanning 4 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2027 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 snapshots
    And the PyPSA network "outputs/network.nc" generator "Farm" has a p_max_pu time series 0.5 1.0

  Scenario: the earliest date in the data file also holds before that date
    A staged series takes its earliest value before its first row, so a dated file does too.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 3     | 1   | 70    |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 70

  Scenario: a row whose date is not a date is left out with a warning
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 1     | 1   | 60    |
      | Farm | 2026 | 2     | 30  | 90    |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 60
    And the log contains "Gen_MaxCapacity.csv holds 1 row(s) whose date or value cannot be read"

  Scenario Outline: a row whose value is "<cell>" is left out with a warning
    A value must be a finite number, so text and a non-finite number each state none.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 1     | 1   | 60    |
      | Farm | 2026 | 6     | 1   | <cell> |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 60
    And the log contains "Gen_MaxCapacity.csv holds 1 row(s) whose date or value cannot be read"

    Examples:
      | cell |
      | -    |
      | nan  |
      | inf  |

  Scenario: a data file names an object without regard to letter case
    PLEXOS reads an object name without letter case, so a row for "farm" is the row of "Farm".
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | farm | 2026 | 1     | 1   | 75    |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 75

  Scenario: an object that a dated data file has no row for is named in one warning
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains generator "Park" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | NAME | YEAR | MONTH | DAY | VALUE |
      | Farm | 2026 | 1     | 1   | 75    |
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And generator "Park" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 75
    And the log contains "Gen_MaxCapacity.csv has no row for 1 object(s) that read it, so their values are left out: Park"
    And the log does not contain "unsupported layout: Gen_MaxCapacity.csv"

  Scenario: an outage rating beside a schedule of units out derates only the units that are out
    Units Out says when a unit is out. The capacity during the outage then belongs to the
    units out, so it does not also derate the unit while it runs.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Plant" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Units=1, Heat Rate=9, Min Stable Level=25"
    And the model contains data file "OutageRatings" at "Gen_OutageRating.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Plant | 2026 | 1     | 1   | 100   |
      | Plant | 2026 | 1     | 2   | 0     |
      | Plant | 2026 | 1     | 3   | 100   |
    And the model contains data file "UnitsOut" at "Gen_UnitsOut.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Plant | 2026 | 1     | 1   | 0     |
      | Plant | 2026 | 1     | 2   | 1     |
      | Plant | 2026 | 1     | 3   | 0     |
    And generator "Plant" has property "Outage Rating" from data file "OutageRatings"
    And generator "Plant" has property "Units Out" from data file "UnitsOut"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 3 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Plant" has a p_max_pu time series 1.0 0.0 1.0

  Scenario: a Variable that escalates a value from a dated data file multiplies its steps
    A value that a data file dates is a series of steps. A Variable that the same property row
    names escalates each step by the Variable's own series.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Node_A" in region "Grid"
    And the model contains data file "Demand" at "Load_Load.csv" with rows:
      | NAME   | YEAR | MONTH | DAY | VALUE |
      | Node_A | 2026 | 1     | 1   | 100   |
    And the model contains data file "Growth" at "Load_Escalator.csv" with rows:
      | YEAR | MONTH | DAY | Growth_A |
      | 2026 | 1     | 1   | 1.5      |
      | 2026 | 1     | 2   | 2.0      |
    And the model contains variable "Growth_A" profiling data file "Growth"
    And the model contains load "Node_A" with peak 100 from data file "Demand" escalated by variable "Growth_A"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos for model "Plan" in 2026 and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Node_A" at hour 1 is 150
    And the load time series "outputs/load_ts.json" for "Node_A" at hour 25 is 200

  Scenario: a dated value keeps its steps beside the data file of another component
    One generator reads its capacity from a data file. The dated capacity of another
    generator still steps in the same series, and the first keeps the file's values.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Gen_A" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains generator "Gen_B" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And generator "Gen_B" states "Max Capacity" of 150 from "2026-01-02"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | YEAR | MONTH | DAY | Gen_A |
      | 2026 | 1     | 1   | 80    |
      | 2026 | 1     | 2   | 40    |
    And generator "Gen_A" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos for model "Plan" in 2026 and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Generator"/"Max Capacity" to "outputs/capacity_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/capacity_ts.json" for "Gen_B" has 2 rows
    And the load time series "outputs/capacity_ts.json" for "Gen_B" at hour 1 is 100
    And the load time series "outputs/capacity_ts.json" for "Gen_B" at hour 2 is 150
    And the load time series "outputs/capacity_ts.json" for "Gen_A" has 2 rows
    And the load time series "outputs/capacity_ts.json" for "Gen_A" at hour 1 is 80
    And the load time series "outputs/capacity_ts.json" for "Gen_A" at hour 2 is 40

  Scenario: an escalated dated value keeps its escalated steps beside the data file of another component
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Gen_A" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains generator "Gen_B" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | YEAR | MONTH | DAY | Gen_A |
      | 2026 | 1     | 1   | 80    |
      | 2026 | 1     | 2   | 40    |
    And the model contains data file "DatedCapacities" at "Gen_DatedMaxCapacity.csv" with rows:
      | NAME  | YEAR | MONTH | DAY | VALUE |
      | Gen_B | 2026 | 1     | 1   | 100   |
      | Gen_B | 2026 | 1     | 2   | 150   |
    And the model contains data file "Growth" at "Gen_Escalator.csv" with rows:
      | YEAR | MONTH | DAY | Growth_B |
      | 2026 | 1     | 1   | 1.5      |
      | 2026 | 1     | 2   | 2.0      |
    And the model contains variable "Growth_B" profiling data file "Growth"
    And generator "Gen_A" has property "Max Capacity" from data file "Capacities"
    And generator "Gen_B" has property "Max Capacity" from data file "DatedCapacities" escalated by variable "Growth_B"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos for model "Plan" in 2026 and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Generator"/"Max Capacity" to "outputs/capacity_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/capacity_ts.json" for "Gen_B" has 2 rows
    And the load time series "outputs/capacity_ts.json" for "Gen_B" at hour 1 is 150
    And the load time series "outputs/capacity_ts.json" for "Gen_B" at hour 2 is 300
    And the load time series "outputs/capacity_ts.json" for "Gen_A" at hour 1 is 80
    And the load time series "outputs/capacity_ts.json" for "Gen_A" at hour 2 is 40

  Scenario: a component that reads a data file and also dates the value keeps the file's values once
    The file values and the dated value sit in two bands of one property of one generator.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Gen_A" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And the model contains data file "Capacities" at "Gen_MaxCapacity.csv" with rows:
      | YEAR | MONTH | DAY | Gen_A |
      | 2026 | 1     | 1   | 80    |
      | 2026 | 1     | 2   | 40    |
    And generator "Gen_A" has property "Max Capacity" from data file "Capacities"
    And generator "Gen_A" states "Max Capacity" of 150 from "2026-01-02" in band 2
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos for model "Plan" in 2026 and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Generator"/"Max Capacity" to "outputs/capacity_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/capacity_ts.json" for "Gen_A" has 2 rows
    And the load time series "outputs/capacity_ts.json" for "Gen_A" at hour 1 is 80
    And the load time series "outputs/capacity_ts.json" for "Gen_A" at hour 2 is 40

  Scenario: a dated data file names a membership's row after both of its objects
    A property of a membership between two objects, such as a Reserve and a Generator, takes
    a row named after both of them, in either order.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=500"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains reserve "Spin" of type 1 requiring 60 from generators "GasPlant, Farm"
    And the model contains data file "Responses" at "Gen_MaxResponse.csv" with rows:
      | NAME         | YEAR | MONTH | DAY | VALUE |
      | SpinGasPlant | 2026 | 1     | 1   | 40    |
      | FarmSpin     | 2026 | 1     | 1   | 15    |
    And reserve "Spin" states "Max Response" for generator "GasPlant" from data file "Responses"
    And reserve "Spin" states "Max Response" for generator "Farm" from data file "Responses"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/model.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "GasPlant" "Max Response" = 40
    And the property dump "outputs/properties.json" has "Farm" "Max Response" = 15

  Scenario: a zero-impedance tie whose rating rises carries the peak, not the opening value
    A tie that states zero impedance moves power on its rating alone, and the rating it
    states when the window opens is not the rating it holds for the window.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 220
    And the model contains node "South" in region "Grid" with voltage 220
    And the model contains electrical line "Coupler" from "North" to "South" resistance 0 reactance 0 max rating 0
    And line "Coupler" states "Max Rating" of 550 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "Coupler" attribute "p_nom" is 550
    And the log contains "state a dated rating and reach no Sienna Line"

  Scenario: a line that keeps no circuit at any snapshot arrives inactive
    The circuits and the circuits out meet on the snapshot, so a line whose last circuit is
    out at every snapshot of the window is unavailable, although each count changes inside it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 1 on line "North_South"
    And the model contains property "Units Out" of 1 on line "North_South"
    And line "North_South" states "Units" of 0 from "2026-01-02"
    And line "North_South" states "Units Out" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active
    And the log does not contain "leave service for part of the snapshot window"

  Scenario: a Min Flow that the model dates opens the deepest reverse flow of the window
    A transport line holds one reverse limit, so the deepest reverse flow of the window
    applies and not the one the window opens on.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Max Flow" of 400 on line "North_South"
    And the model contains property "Min Flow" of -100 on line "North_South"
    And line "North_South" states "Min Flow" of -300 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" attribute "p_nom" is 400
    And the PyPSA network "outputs/network.nc" link "North_South" attribute "p_min_pu" is -0.75
    And the log contains "state a Min Flow that changes inside the window"

  Scenario: a tie that steps impedance above zero stays an electrical line
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 220
    And the model contains node "South" in region "Grid" with voltage 220
    And the model contains electrical line "Tie" from "North" to "South" resistance 0 reactance 0 max rating 500
    And line "Tie" states "Reactance" of 0.02 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "Tie" attribute "s_nom" is 500
    And the PyPSA network "outputs/network.nc" has no links
    And the PyPSA network "outputs/network.nc" line "Tie" attribute "x" is 9.68
    And the log contains "state an impedance that changes inside the window"

  Scenario: a rating that stays below zero is recorded although the line carries no series
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating -50
    And line "North_South" states "Max Rating" of -20 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0
    And the log contains "state a dated rating below zero"

  Scenario: a line that a dated Units retires inside the window is recorded
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 500
    And the model contains property "Units" of 1 on line "North_South"
    And line "North_South" states "Units" of 0 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is active
    And the log contains "leave service for part of the snapshot window"

  Scenario: an Enforce Limits that a data file states beats the placeholder in the XML
    A data file holds the value of the property for each snapshot, and the XML then holds a
    placeholder alone, so the staged series answers whether PLEXOS enforces the limit.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 550
    And the model contains data file "NeverEnforced" at "profiles/enforce.csv" with hourly values "0, 0"
    And line "North_South" has property "Enforce Limits" of 2 from data file "NeverEnforced"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 550
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_max_pu" is 1000000

  Scenario: a dated rating of several bands keeps the tightest band and says so
    The tightest band governs a banded rating, and a staged series names no band, so the
    series cannot say which band it carries.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 100
    And line "North_South" has property "Max Rating" bands "100, 80"
    And line "North_South" states "Max Rating" of 150 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 80
    And the log contains "carry a dated rating of several bands"

  Scenario: a line that loses one circuit of two keeps the rating of both, and says so
    A Sienna branch states one rating that no availability series derates, so the line that
    loses a circuit inside the window keeps the rating of all its circuits.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains property "Units" of 2 on line "North_South"
    And the model contains property "Units Out" of 0 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 900
    And the PyPSA network "outputs/network.nc" line "North_South" is active
    And the log contains "lose some circuits and keep one in service"

  Scenario: a rating stated below zero carries no flow through the hub, and the run says so
    A limit below zero is no limit a line can hold, so the rating clamps at zero rather than
    reaching Sienna upside down.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating -20
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 0
    And the log contains "state a flow limit below zero for the whole window"

  Scenario: a Max Flow below zero leaves the Max Rating that bounds the line
    The limit that no branch reads bounds nothing, so a line of a Max Rating above zero
    carries flow whatever its Max Flow says.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 500
    And the model contains property "Max Flow" of -10 on line "North_South"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 500
    And the log does not contain "state a flow limit below zero for the whole window"

  Scenario: a transformer reads its Max Rating, so its dated Max Rating is no lost limit
    A TransformerCircuit states the thermal rating of the line, so the Max Rating that the
    model dates is the limit that the branch reads.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "High" in region "Grid" with voltage 230
    And the model contains node "Low" in region "Grid" with voltage 110
    And the model contains electrical line "High_Low" from "High" to "Low" resistance 0.5 reactance 4 max rating 200
    And the model contains property "Max Flow" of 100 on line "High_Low"
    And line "High_Low" states "Max Rating" of 300 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" transformer "High_Low" attribute "s_nom" is 300
    And the log does not contain "date the flow limit that their branch does not read"

  Scenario: a generator whose Max Capacity reads an hourly data file reaches PyPSA
    The file states the capacity in megawatts at each hour, so the peak of the file is the
    rated capacity and each hour rides as a share of that peak.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Capacities" at "profiles/capacity.csv" with hourly values "60, 100"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100
    And the PyPSA network "outputs/network.nc" generator "Farm" has a p_max_pu time series 0.6 1.0
    And the log does not contain "read Max Capacity from a data file"

  Scenario: the direct route also rates a generator from its Max Capacity data file
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Capacities" at "profiles/capacity.csv" with hourly values "60, 100"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=0"
    And generator "Farm" has property "Max Capacity" from data file "Capacities"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100
    And the PyPSA network "outputs/network.nc" generator "Farm" has a p_max_pu time series 0.6 1.0

  Scenario: the circuits in service of a line come from one sample of its series
    A model of several samples states a count for each of them, and a line is in service at a
    snapshot only where one sample keeps a circuit of it there. Sample 1 takes every circuit
    out, and sample 2 takes every circuit out too, so the line keeps no circuit anywhere.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains data file "Circuits" at "profiles/units.csv" with rows:
      | NAME        | YEAR | MONTH | DAY | PERIOD | 1 | 2 |
      | North_South | 2026 | 1     | 1   | 1      | 1 | 2 |
    And the model contains data file "Outages" at "profiles/units_out.csv" with rows:
      | NAME        | YEAR | MONTH | DAY | PERIOD | 1 | 2 |
      | North_South | 2026 | 1     | 1   | 1      | 1 | 2 |
    And line "North_South" has property "Units" of 2 from data file "Circuits"
    And line "North_South" has property "Units Out" of 2 from data file "Outages"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 1 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-ensemble-direct" that maps every sample of PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-ensemble-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active

  Scenario: a count the model states for every sample answers each sample of the other count
    One count reads a data file of two samples and the other changes on a date, so the dated
    count names no sample at all. It answers for each sample of the sampled count, and the
    line holds no circuit in service at either snapshot.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 900
    And the model contains data file "Circuits" at "profiles/units.csv" with rows:
      | NAME        | YEAR | MONTH | DAY | PERIOD | 1 | 2 |
      | North_South | 2026 | 1     | 1   | 1      | 1 | 1 |
      | North_South | 2026 | 1     | 2   | 1      | 1 | 1 |
    And line "North_South" has property "Units" of 2 from data file "Circuits"
    And the model contains property "Units Out" of 1 on line "North_South"
    And line "North_South" states "Units Out" of 1 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-ensemble-direct" that maps every sample of PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-ensemble-direct" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" is not active

  Scenario: an outage carries the reverse bound where the dated rating leaves the network
    PyPSA reads both bounds of a link as a multiple of its rating, so one row of the column
    holds the reverse bound. A rating profile that does not fit the snapshot window leaves
    the network, so the outage of the line carries the bound instead and the link still
    moves power backwards.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains data file "LoadProfile" at "profiles/load.csv" with hourly values "100, 200"
    And the model contains load "North" with peak 200 from data file "LoadProfile"
    And the model contains line "North_South" from "North" to "South" with no flow limits
    And the model contains property "Resistance" of 0.5 on line "North_South"
    And the model contains per-object data file "Ratings" at "profiles/ratings.csv" with values "North_South: 400, 200, 300, 400, 200"
    And line "North_South" has property "Max Rating" of 400 from data file "Ratings"
    And the model contains per-object data file "Outages" at "profiles/outages.csv" with values "North_South: 0, 1"
    And line "North_South" has property "Units Out" of 0 from data file "Outages"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" link "North_South" has a p_min_pu time series -1.0 0.0
    And the PyPSA network "outputs/network.nc" link "North_South" has a p_max_pu time series 1.0 0.0

  Scenario: a dated value whose element states nothing leaves the record out
    Such an element states no number, and its name still reaches the row of the table, so a
    reader that kept the row would state a share of nothing at that snapshot.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains electrical line "North_South" from "North" to "South" resistance 0.5 reactance 4 max rating 300
    And line "North_South" states "Max Rating" of 550 from "2026-01-02"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 1 periods per day
    And the model is saved as "inputs/model.xml"
    And the file "inputs/model.xml" holds a value element that states nothing inside "550"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" line "North_South" attribute "s_nom" is 300
    And the PyPSA network "outputs/network.nc" line "North_South" has no s_max_pu time series
    And the file "validation-report.md" contains "| WARNING | t_data |"
    And the log contains "state too few fields for a later step to resolve them"
