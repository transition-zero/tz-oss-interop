@slow @fork_unsafe
Feature: Translate PLEXOS generators into a PyPSA network

  The plexos-to-pypsa pipeline maps each PLEXOS Generator onto a PyPSA Generator,
  taking the carrier from the fuel or category as the model words it, assembling a single
  marginal cost from the fuel price, heat rate, VO&M charge, and emission, and attaching
  an availability profile to a renewable generator.

  Scenario: a thermal gas generator maps with its full cost and unit-commitment fields
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" production rate 100
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=250, Units=2, Min Stable Level=100, Heat Rate=8, VO&M Charge=2, Start Cost=1000, Max Ramp Up=5, Max Ramp Down=5, Min Up Time=6, Min Down Time=4"
    And the model is saved as "inputs/thermal.xml"
    When I run translate against "inputs/thermal.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has bus "Grid_Node"
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has carrier "Natural Gas"
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has "p_nom" equal to 500
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has "p_min_pu" equal to 0.2
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has "marginal_cost" equal to 66
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has "ramp_limit_up" equal to 0.6
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has "min_up_time" equal to 6
    And the PyPSA generator "GasPlant" in "outputs/network.nc" has "start_up_cost" equal to 1000
    And the PyPSA generator "GasPlant" in "outputs/network.nc" is committable
    # The carbon term is derived on its own, then feeds the total as a source of it.
    And the file "decisions.md" contains "`sienna.ThermalStandard.GasPlant.operation_cost carbon term` = 40.0 \$/MWh | carbon price x production rate x heat rate / 1000 |"
    And the file "decisions.md" contains "`sienna.ThermalStandard.GasPlant.operation_cost carbon term` = 40.0 \$/MWh | `sienna.ThermalStandard.GasPlant.operation_cost` = 66.0 \$/MWh | fuel price x heat rate + VO&M charge + the carbon term |"
    And the decisions report contains "| `sienna.ThermalStandard.GasPlant.operation_cost` = 66.0 | `pypsa.Generator.GasPlant.marginal_cost` = 66.0 | variable cost proportional term |  | $destination_leg$ | $destination_generator_step$ |"
    # Each value is attributed to the PLEXOS object holding it, not to the generator reading it.
    And the file "decisions.md" contains "`plexos.Fuel.Natural Gas.Price` = 3.0 \$/GJ"
    And the file "decisions.md" contains "`plexos.Emission.CO2.Price` = 50.0 \$/tonne"
    And the file "decisions.md" contains "`plexos.Emission.CO2.Production Rate` = 100.0 kg/GJ"

  Scenario: a generator's category travels in the sidecar whichever word became its carrier
    # A carrier is the fuel or the category, never both, so a crosswalk downstream can only
    # key on the winner unless the other travels beside it.
    Given a Plexos model
    And the model contains generator "GasPlant" with "node=Grid_Node, category=Thermal, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model contains generator "SolarFarm" with "node=Grid_Node, category=ISORPS WindSolar, Max Capacity=100"
    And the model is saved as "inputs/categories.xml"
    When I run translate against "inputs/categories.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "GasPlant" in "outputs/network.nc" has carrier "Natural Gas"
    And the extensions sidecar "outputs/extensions.json" generator "GasPlant" has category "Thermal"
    And the PyPSA generator "SolarFarm" in "outputs/network.nc" has carrier "ISORPS WindSolar"
    And the extensions sidecar "outputs/extensions.json" generator "SolarFarm" has category "ISORPS WindSolar"

  Scenario: minimum up time does not change the carrier a fuel names
    Given a Plexos model
    And the model contains generator "Peaker" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=100, Units=1, Min Stable Level=0, Heat Rate=10, VO&M Charge=1, Start Cost=50, Max Ramp Up=20, Max Ramp Down=20, Min Up Time=1, Min Down Time=1"
    And the model is saved as "inputs/peaker.xml"
    When I run translate against "inputs/peaker.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Peaker" in "outputs/network.nc" has carrier "Natural Gas"

  Scenario: the fuel names the carrier for coal and nuclear generators
    Given a Plexos model
    And the model contains generators:
      | name      | node      | fuel    | Max Capacity | Heat Rate |
      | CoalPlant | Grid_Node | Coal    | 300          | 9         |
      | NukePlant | Grid_Node | Uranium | 1000         | 10        |
    And the model is saved as "inputs/fuels.xml"
    When I run translate against "inputs/fuels.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "CoalPlant" in "outputs/network.nc" has carrier "Coal"
    And the PyPSA generator "NukePlant" in "outputs/network.nc" has carrier "Uranium"

  Scenario: fuels named per region keep their own names rather than collapsing together
    Given a Plexos model
    And the model contains generators:
      | name   | node      | fuel               | Max Capacity | Heat Rate |
      | Blythe | Grid_Node | NG_AZ/Cal_Blythe   | 100          | 9         |
      | SoCal  | Grid_Node | NG_Cal_SoCalGas    | 100          | 9         |
    And the model is saved as "inputs/regional_fuels.xml"
    When I run translate against "inputs/regional_fuels.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Blythe" in "outputs/network.nc" has carrier "NG_AZ/Cal_Blythe"
    And the PyPSA generator "SoCal" in "outputs/network.nc" has carrier "NG_Cal_SoCalGas"

  Scenario: a renewable generator takes its availability from a file-backed Rating profile
    Given a Plexos model
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "100, 150, 200"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=200, Rating=file:SolarProfile"
    And the model is saved as "inputs/solar.xml"
    When I run translate against "inputs/solar.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Solar1" in "outputs/network.nc" has carrier "Solar"
    And the PyPSA generator "Solar1" in "outputs/network.nc" is not committable
    And the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 1 equal to 0.5
    And the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.75
    And the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 3 equal to 1.0

  Scenario: a retired generator with zero units is skipped
    Given a Plexos model
    And the model contains generator "OldPlant" with "node=Grid_Node, Max Capacity=100, Units=0"
    And the model is saved as "inputs/retired.xml"
    When I run translate against "inputs/retired.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "OldPlant"

  Scenario: a generator on no node is skipped
    Given a Plexos model
    And the model contains generator "Orphan" with "Max Capacity=100"
    And the model is saved as "inputs/orphan.xml"
    When I run translate against "inputs/orphan.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "Orphan"

  Scenario: a generator with no minimum stable level can turn down to zero
    Given a Plexos model
    And the model contains generator "FlexPlant" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=8"
    And the model is saved as "inputs/flex.xml"
    When I run translate against "inputs/flex.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "FlexPlant" in "outputs/network.nc" has "p_min_pu" equal to 0

  Scenario: a fuel PyPSA has no conventional name for carries across as the model words it
    Given a Plexos model
    And the model contains generators:
      | name     | node      | fuel          | Max Capacity | Heat Rate |
      | BioPlant | Grid_Node | Biogas        | 50           | 9         |
      | SeamGas  | Grid_Node | Coal Seam Gas | 80           | 9         |
    And the model is saved as "inputs/fuels.xml"
    When I run translate against "inputs/fuels.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "BioPlant" in "outputs/network.nc" has carrier "Biogas"
    And the PyPSA generator "SeamGas" in "outputs/network.nc" has carrier "Coal Seam Gas"

  Scenario: a category carries across in the case the model writes it in
    Given a Plexos model
    And the model contains generators:
      | name       | node      | category      | Max Capacity |
      | LowerSolar | Grid_Node | solar         | 50           |
      | UpperWind  | Grid_Node | OFFSHORE WIND | 50           |
    And the model is saved as "inputs/categorycase.xml"
    When I run translate against "inputs/categorycase.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "LowerSolar" in "outputs/network.nc" has carrier "solar"
    And the PyPSA generator "UpperWind" in "outputs/network.nc" has carrier "OFFSHORE WIND"

  Scenario: generators whose minimum sits above their ceiling share one warning
    Each generator states its own numbers, so the report carries them and the warning names
    the generators.
    Given a Plexos model
    And the model contains generator "PlantA" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Heat Rate=9, Min Stable Factor=50, Outage Factor=40"
    And the model contains generator "PlantB" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Heat Rate=9, Min Stable Factor=60, Outage Factor=30"
    And the model is saved as "inputs/infeasible.xml"
    When I run translate against "inputs/infeasible.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "2 Generator(s) state a minimum output above the most they can reach, so no dispatch meets it and each is left out. Each one: PlantA, PlantB"
    And the file "decisions.md" contains "p_min_pu 0.6 sits above p_max_pu 0.3"

  Scenario: a minimum stable level above the available capacity leaves the generator out
    Given a Plexos model
    And the model contains generator "InfeasiblePlant" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Heat Rate=9, Min Stable Factor=50, Outage Factor=40"
    And the model is saved as "inputs/infeasible.xml"
    When I run translate against "inputs/infeasible.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "InfeasiblePlant"
    And the log contains "1 Generator(s) state a minimum output above the most they can reach, so no dispatch meets it and each is left out. Each one: InfeasiblePlant"
    And the file "decisions.md" contains "| `plexos.Generator.InfeasiblePlant.Min Stable Factor` = 50.0 |  |  | p_min_pu 0.5 sits above p_max_pu 0.4, which no dispatch can meet, so the generator is dropped |"

  Scenario: a non-fuel dispatchable generator gets a flat cost from its category
    Given a Plexos model
    And the model contains generator "GeoPlant" with "node=Grid_Node, category=Geothermal, Max Capacity=50"
    And the model is saved as "inputs/geo.xml"
    When I run translate against "inputs/geo.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "GeoPlant" in "outputs/network.nc" has carrier "Geothermal"
    And the PyPSA generator "GeoPlant" in "outputs/network.nc" has "marginal_cost" equal to 0

  Scenario: a Rating Factor profile is a percentage availability
    Given a Plexos model
    And the model contains data file "WindProfile" at "profiles/wind.csv" with hourly values "80, 90, 100"
    And the model contains generator "WindFarm" with "node=Grid_Node, category=Wind, Max Capacity=100, Rating Factor=file:WindProfile"
    And the model is saved as "inputs/wind.xml"
    When I run translate against "inputs/wind.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "WindFarm" in "outputs/network.nc" has carrier "Wind"
    And the PyPSA generator "WindFarm" in "outputs/network.nc" is not committable
    And the PyPSA generator "WindFarm" in "outputs/network.nc" has p_max_pu at hour 1 equal to 0.8
    And the PyPSA generator "WindFarm" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.9
    And the PyPSA generator "WindFarm" in "outputs/network.nc" has p_max_pu at hour 3 equal to 1.0

  Scenario: Min Stable Factor takes precedence over Min Stable Level
    Given a Plexos model
    And the model contains generator "FactorPlant" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=8, Min Stable Factor=40, Min Stable Level=100"
    And the model is saved as "inputs/minstable.xml"
    When I run translate against "inputs/minstable.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "FactorPlant" in "outputs/network.nc" has "p_min_pu" equal to 0.4
    # The decision carries the value that produced p_min_pu, not just the property name.
    And the file "decisions.md" contains "| `plexos.Generator.FactorPlant.Min Stable Factor` = 40.0 | `sienna.ThermalStandard.FactorPlant.active_power_limits.min` = 40.0 MW |"
    And the decisions report contains "| `sienna.ThermalStandard.FactorPlant.active_power_limits.min` = 40.0 MW | `pypsa.Generator.FactorPlant.p_min_pu` = 0.4 | active_power_limits.min / base_power |  | $destination_leg$ | $destination_generator_step$ |"

  Scenario: a two-part heat rate gives efficiency and an incremental fuel cost
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "TwoPartPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=100, Heat Rate Base=100, Heat Rate Incr=8"
    And the model is saved as "inputs/twopart.xml"
    When I run translate against "inputs/twopart.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "TwoPartPlant" in "outputs/network.nc" has "efficiency" equal to 0.4
    And the PyPSA generator "TwoPartPlant" in "outputs/network.nc" has "marginal_cost" equal to 24

  Scenario: outage properties derate p_max_pu
    Given a Plexos model
    And the model contains generator "OutageFactorPlant" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Heat Rate=9, Outage Factor=90"
    And the model contains generator "OutageRatingPlant" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Heat Rate=9, Outage Rating=10"
    And the model is saved as "inputs/outage.xml"
    When I run translate against "inputs/outage.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "OutageFactorPlant" in "outputs/network.nc" has "p_max_pu" equal to 0.9
    And the PyPSA generator "OutageRatingPlant" in "outputs/network.nc" has "p_max_pu" equal to 0.9

  Scenario: a multi-fuel generator takes its carrier from its primary fuel
    Given a Plexos model
    And the model contains generator "DualPlant" with "node=Grid_Node, fuel=Coal, fuel=Natural Gas, Max Capacity=300, Heat Rate=9"
    And the model is saved as "inputs/multifuel.xml"
    When I run translate against "inputs/multifuel.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DualPlant" in "outputs/network.nc" has carrier "Coal"

  Scenario: a generator taking a share of a shared profile gets its share, not the whole profile
    Given a Plexos model
    And the model contains variable "SystemSolar" profiling "profiles/system_solar.csv" with hourly values "1000, 2000, 4000"
    And the model contains generator "SolarShare" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=variable:SystemSolar:0.025"
    And the model is saved as "inputs/share.xml"
    When I run translate against "inputs/share.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "SolarShare" in "outputs/network.nc" has p_max_pu at hour 1 equal to 0.25
    And the PyPSA generator "SolarShare" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.5
    And the PyPSA generator "SolarShare" in "outputs/network.nc" has p_max_pu at hour 3 equal to 1.0

  Scenario: a generator sharing a timeslice-banded variable keeps a static availability
    Given a Plexos model
    And the model contains variable "GenericTLAF" with timeslice pattern "M12, H1-7, H23-24"
    And the model contains generator "DeratedPlant" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=variable:GenericTLAF:0.98"
    And the model is saved as "inputs/timeslice.xml"
    When I run translate against "inputs/timeslice.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DeratedPlant" in "outputs/network.nc" has "p_nom" equal to 100
    And the PyPSA network "outputs/network.nc" generator "DeratedPlant" has no p_max_pu time series

  Scenario: a month of a monthly data file that states no number costs that one month
    A monthly file states one row for each object, so a cell of text makes Polars read the
    whole column as text and the scaling of the owner then multiplies that text.
    Given a Plexos model
    And the model contains monthly data file "SolarMonthly" at "profiles/solar_monthly.csv" for "Solar1" with monthly values "50, 60, 70, 80, 90, 100, 100, 90, 80, 70, 60, 50"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=file:SolarMonthly"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And the model is saved as "inputs/monthly.xml"
    And a file "inputs/profiles/solar_monthly.csv" containing the lines:
      | line |
      | Name,M01,M02,M03,M04,M05,M06,M07,M08,M09,M10,M11,M12 |
      | Solar1,50,n/a,70,80,90,100,100,90,80,70,60,50 |
    When I run translate against "inputs/monthly.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA generator "Solar1" in "outputs/network.nc" has "p_nom" equal to 100
    And the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 1 equal to 0.5
    And the log contains "cell(s) that state no number"

  Scenario: a window that reaches the month of no number keeps the months around it
    The cell of the month states no number, so that one month is left out and each month the
    file states a number for still reaches the profile.
    Given a Plexos model
    And the model contains monthly data file "SolarMonthly" at "profiles/solar_monthly.csv" for "Solar1" with monthly values "50, 60, 70, 80, 90, 100, 100, 90, 80, 70, 60, 50"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=file:SolarMonthly"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-31" spanning 32 days at 1 periods per day
    And the model is saved as "inputs/monthly.xml"
    And a file "inputs/profiles/solar_monthly.csv" containing the lines:
      | line |
      | Name,M01,M02,M03,M04,M05,M06,M07,M08,M09,M10,M11,M12 |
      | Solar1,50,n/a,70,80,90,100,100,90,80,70,60,50 |
    When I run translate against "inputs/monthly.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 1 equal to 0.5
    And the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 32 equal to 0.7
    And the log contains "cell(s) that state no number"

  Scenario: a generator whose availability profile could not be read keeps its static availability
    This file names months but no year, and neither a Horizon nor the horizon_year
    parameter says which year they belong to, so the warning names what would let it be
    read rather than leaving the profile unaccountably missing.
    Given a Plexos model
    And the model contains monthly data file "SolarMonthly" at "profiles/solar_monthly.csv" for "Solar1" with monthly values "50, 60, 70, 80, 90, 100, 100, 90, 80, 70, 60, 50"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=file:SolarMonthly"
    And the model is saved as "inputs/undated.xml"
    When I run translate against "inputs/undated.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "its rows carry no year"
    And the log contains "'horizon_year' parameter"
    And the log contains "no staged series for Generator property 'Rating'"
    And the PyPSA generator "Solar1" in "outputs/network.nc" has "p_nom" equal to 100
    And the PyPSA network "outputs/network.nc" generator "Solar1" has no p_max_pu time series
    And the file "decisions.md" contains "| `plexos.Generator.Solar1.Rating` = profile |  |  | the source staged no series for this profile, so the rating keeps the static availability instead |"

  Scenario: a units-out trace derates availability by the units unavailable
    Given a Plexos model
    And the model contains variable "OutageTrace" profiling "profiles/units_out.csv" with hourly values "0, 1, 2"
    And the model contains generator "OutagePlant" with "node=Grid_Node, fuel=Coal, Max Capacity=100, Units=4, Heat Rate=9, Units Out=variable:OutageTrace"
    And the model is saved as "inputs/unitsout.xml"
    When I run translate against "inputs/unitsout.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "OutagePlant" in "outputs/network.nc" has "p_nom" equal to 400
    And the PyPSA generator "OutagePlant" in "outputs/network.nc" has p_max_pu at hour 1 equal to 1.0
    And the PyPSA generator "OutagePlant" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.75
    And the PyPSA generator "OutagePlant" in "outputs/network.nc" has p_max_pu at hour 3 equal to 0.5

  Scenario: an outage factor beside a units-out trace derates only the units that are out
    Units Out says when units are out, so the outage capacity belongs to those units. A
    units-out trace in a data file counts as a stated Units Out.
    Given a Plexos model
    And the model contains data file "FallingRating" at "profiles/falling_rating.csv" with hourly values "200, 150, 100"
    And the model contains data file "OutageTrace" at "profiles/units_out.csv" with hourly values "0, 0, 0"
    And the model contains generator "TracedPlant" with "node=Grid_Node, category=Solar, Max Capacity=100, Units=2, Outage Factor=50, Rating=file:FallingRating, Units Out=file:OutageTrace"
    And the model is saved as "inputs/traced.xml"
    When I run translate against "inputs/traced.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "TracedPlant" in "outputs/network.nc" has p_max_pu at hour 1 equal to 1.0
    And the PyPSA generator "TracedPlant" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.75
    And the PyPSA generator "TracedPlant" in "outputs/network.nc" has p_max_pu at hour 3 equal to 0.5

  Scenario: a minimum stable level cannot exceed the availability the generator ever has
    Given a Plexos model
    And the model contains data file "DipProfile" at "profiles/dip.csv" with hourly values "100, 0, 100"
    And the model contains generator "DipPlant" with "node=Grid_Node, category=Geothermal, Max Capacity=100, Min Stable Level=70, Rating=file:DipProfile"
    And the model is saved as "inputs/dip.xml"
    When I run translate against "inputs/dip.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DipPlant" in "outputs/network.nc" has "p_min_pu" equal to 0

  Scenario: an outage derates a generator that also follows an availability profile
    Given a Plexos model
    And the model contains data file "DeratedProfile" at "profiles/derated.csv" with hourly values "100, 150, 200"
    And the model contains generator "DeratedSolar" with "node=Grid_Node, category=Solar, Max Capacity=200, Outage Factor=50, Rating=file:DeratedProfile"
    And the model is saved as "inputs/derated.xml"
    When I run translate against "inputs/derated.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DeratedSolar" in "outputs/network.nc" has p_max_pu at hour 1 equal to 0.25
    And the PyPSA generator "DeratedSolar" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.375
    And the PyPSA generator "DeratedSolar" in "outputs/network.nc" has p_max_pu at hour 3 equal to 0.5

  Scenario: a generator that ramps up but sets no down rate keeps only the limit it has
    Given a Plexos model
    And the model contains generator "OneWayPlant" with "node=Grid_Node, fuel=Coal, Max Capacity=120, Heat Rate=9, Max Ramp Up=2, Min Up Time=4"
    And the model is saved as "inputs/oneway.xml"
    When I run translate against "inputs/oneway.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "OneWayPlant" in "outputs/network.nc" has "ramp_limit_up" equal to 1
    And the PyPSA generator "OneWayPlant" in "outputs/network.nc" has "min_up_time" equal to 4
    And the PyPSA generator "OneWayPlant" in "outputs/network.nc" has "ramp_limit_down" equal to 1
    And the PyPSA generator "OneWayPlant" in "outputs/network.nc" has "min_down_time" equal to 0
    # The rate PLEXOS states survives into Sienna, and leg two turns it into a fraction.
    And the decisions report contains "| `plexos.Generator.OneWayPlant.Max Ramp Up` = 2.0 MW/min | `sienna.ThermalStandard.OneWayPlant.ramp_limits.up` = 2.0 MW/min | Max Ramp Up, capped at the rate that covers p_nom in one snapshot |  | $source_leg$ | $source_generator_step$ |"
    And the decisions report contains "| `sienna.ThermalStandard.OneWayPlant.ramp_limits.up` = 2.0<br>`sienna.ThermalStandard.OneWayPlant.ramp_limits.down` = 2.0 | `pypsa.Generator.OneWayPlant.ramp_limit_up` = 1.0 | ramp_limits (MW/min) * resolution / base_power -> ramp_limit (pu/snapshot) |  | $destination_leg$ | $destination_generator_step$ |"
    # A direction the model does not state takes the rate that covers p_nom in one snapshot.
    And the file "decisions.md" contains "`pypsa.Generator.OneWayPlant.ramp_limit_down` = 1.0"
    And the decisions report contains "|  | `sienna.ThermalStandard.OneWayPlant.ramp_limits.down` = 2.0 MW/min |"
    # A generator with a flat Heat Rate is attributed to that property, not Heat Rate Incr.
    And the file "decisions.md" contains "`plexos.Generator.OneWayPlant.Heat Rate` = 9.0 GJ/MWh"

  Scenario: a generator whose capacity names a data file that staged no series is skipped
    The file states the capacity, so a generator whose file the package omits has no rating
    at all and PyPSA has no number to size it with.
    Given a Plexos model
    And the model names data file "Capacity" at "profiles/capacity.csv" but the package omits it
    And the model contains generator "Gas1" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=file:Capacity"
    And the model is saved as "inputs/gas.xml"
    When I run translate against "inputs/gas.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "Gas1"
    And the file "decisions.md" contains "Max Capacity names a data file that staged no series"

  Scenario: one warning names a few of the generators a reading leaves out
    A real model leaves hundreds of units out for one reason. The warning names three and
    counts the rest, and the report still holds one row for each generator.
    Given a Plexos model
    And the model names data file "Capacity" at "profiles/capacity.csv" but the package omits it
    And the model contains generator "Gas1" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=file:Capacity"
    And the model contains generator "Gas2" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=file:Capacity"
    And the model contains generator "Gas3" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=file:Capacity"
    And the model contains generator "Gas4" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=file:Capacity"
    And the model is saved as "inputs/gas.xml"
    When I run translate against "inputs/gas.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "4 Generator(s) read Max Capacity from a data file that staged no series, so each is left out. Each one: Gas1, Gas2, Gas3 and 1 more"
    And the log does not contain "Gas4"
    And the file "decisions.md" contains "`plexos.Generator.Gas4.Max Capacity`"

  Scenario: a generator with no capacity is skipped
    Given a Plexos model
    And the model contains generator "Gas1" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=0"
    And the model is saved as "inputs/gas.xml"
    When I run translate against "inputs/gas.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "Gas1"
    And the file "decisions.md" contains "so it can never dispatch"

  Scenario: a profile scales on total capacity, not on one unit's capacity
    Given a Plexos model
    And the model contains data file "Evening" at "profiles/evening.csv" with hourly values "0, 500, 1000"
    And the model contains generator "Peaker" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=500, Units=2, Rating=file:Evening"
    And the model is saved as "inputs/peaker.xml"
    When I run translate against "inputs/peaker.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Peaker" in "outputs/network.nc" has "p_nom" equal to 1000
    And the PyPSA generator "Peaker" in "outputs/network.nc" has p_max_pu at hour 2 equal to 0.5
    And the PyPSA generator "Peaker" in "outputs/network.nc" has p_max_pu at hour 3 equal to 1.0

  Scenario: of two generators whose profiles cover different snapshots, only the fitting one keeps its profile
    Given a Plexos model
    And the model contains data file "Long" at "profiles/long.csv" with hourly values "0, 100, 100, 0"
    And the model contains data file "Short" at "profiles/short.csv" with hourly values "0, 100"
    And the model contains generator "Gas1" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=100, Rating=file:Long"
    And the model contains generator "Gas2" with "node=Grid_Node, fuel=Natural Gas, Heat Rate=9, Max Capacity=100, Rating=file:Short"
    And the model is saved as "inputs/gas.xml"
    When I run translate against "inputs/gas.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the log contains "Rating on Gas2 carries 2"
    And the log contains "the snapshot window holds 4 steps"
    And the PyPSA network "outputs/network.nc" generator "Gas1" has a p_max_pu time series 0 1 1 0
    And the PyPSA network "outputs/network.nc" generator "Gas2" has no p_max_pu time series

  Scenario: a demand-response resource maps as an ordinary high-cost generator
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains fuel "DR_Fuel" with price 1000
    And the model contains data file "DR_Evening" at "CSVFiles\DR.csv" with hourly values "0, 0, 971, 971, 0"
    And the model contains generator "DR1" with "node=Grid_Node, fuel=DR_Fuel, Max Capacity=971, Heat Rate=10, Rating=file:DR_Evening"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" generator "DR1" has carrier "DR_Fuel"
    And the PyPSA network "outputs/network.nc" generator "DR1" attribute "p_nom" is 971
    And the PyPSA network "outputs/network.nc" generator "DR1" attribute "marginal_cost" is 10000
    And the demand-response generator "DR1" in "outputs/network.nc" is available only in "0, 0, 1, 1, 0"

  Scenario: a ramp rate that covers the whole unit within one snapshot becomes no limit at all
    A PLEXOS Max Ramp is a rate in MW per minute. Over one snapshot a fast unit can cover
    more than its own capacity, which is not a limit PyPSA can hold: its ramp_limit_up is a
    fraction of p_nom and stops at 1.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains fuel "Gas" with price 3
    And the model contains generator "FastPeaker" with "node=Grid_Node, fuel=Gas, Max Capacity=60, Heat Rate=9, Max Ramp Up=45, Max Ramp Down=45"
    And the model is saved as "inputs/fast.xml"
    When I run translate against "inputs/fast.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "FastPeaker" in "outputs/network.nc" has "ramp_limit_up" equal to 1
    And the PyPSA generator "FastPeaker" in "outputs/network.nc" has "ramp_limit_down" equal to 1
    And the decisions report contains "| `plexos.Generator.FastPeaker.Max Ramp Up` = 45.0 MW/min | `sienna.ThermalStandard.FastPeaker.ramp_limits.up` = 1.0 MW/min | Max Ramp Up, capped at the rate that covers p_nom in one snapshot |  | $source_leg$ | $source_generator_step$ |"
    And the decisions report contains "| `sienna.ThermalStandard.FastPeaker.ramp_limits.up` = 1.0<br>`sienna.ThermalStandard.FastPeaker.ramp_limits.down` = 1.0 | `pypsa.Generator.FastPeaker.ramp_limit_up` = 1.0 | ramp_limits (MW/min) * resolution / base_power -> ramp_limit (pu/snapshot) |  | $destination_leg$ | $destination_generator_step$ |"

  Scenario: a half-hourly model reads a ramp rate over half an hour, not over an hour
    A PLEXOS Max Ramp is a rate per minute, so the fraction of p_nom it covers depends on
    how long one snapshot is. A half-hourly network covers half of what an hourly one does.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains fuel "Gas" with price 3
    And the model contains generator "SteadyPlant" with "node=Grid_Node, fuel=Gas, Max Capacity=240, Heat Rate=9, Max Ramp Up=2"
    And the model contains data file "LoadProfile" at "profiles/load.csv" with hourly values "100, 200, 300, 400"
    And the model contains region load "Grid" with peak 400 from data file "LoadProfile"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 1 days at 48 periods per day
    And the model is saved as "inputs/halfhourly.xml"
    When I run translate against "inputs/halfhourly.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA generator "SteadyPlant" in "outputs/network.nc" has "ramp_limit_up" equal to 0.25

  Scenario: a static Rating above the nameplate capacity becomes the capacity
    A PLEXOS Rating replaces Max Capacity as the capacity a unit can reach, so a Rating
    above the nameplate is what the unit can produce. p_nom is the reference every per-unit
    field divides by, so it takes the higher of the two and the availability is then full.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains fuel "Water" with price 0
    And the model contains generator "OverRated" with "node=Grid_Node, fuel=Water, Max Capacity=60, Heat Rate=9, Rating=68, Min Stable Level=30"
    And the model is saved as "inputs/overrated.xml"
    When I run translate against "inputs/overrated.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "OverRated" in "outputs/network.nc" has "p_nom" equal to 68
    And the PyPSA generator "OverRated" in "outputs/network.nc" has "p_max_pu" equal to 1
    And the file "decisions.md" contains "Rating above Max Capacity x Units"

  Scenario: a static Rating below the nameplate derates every unit the generator runs
    A Rating states what the whole generator reaches, so it divides by Max Capacity x Units
    rather than by one unit's Max Capacity.
    Given a Plexos model
    And the model contains generator "DeRated" with "node=Grid_Node, category=Coal, Max Capacity=50, Units=2, Rating=80"
    And the model is saved as "inputs/derated.xml"
    When I run translate against "inputs/derated.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DeRated" in "outputs/network.nc" has "p_nom" equal to 100
    And the PyPSA generator "DeRated" in "outputs/network.nc" has "p_max_pu" equal to 0.8

  Scenario: a minimum stable level far below the capacity is written as no minimum at all
    Given a Plexos model
    And the model contains generator "WindFleet" with "node=Grid_Node, category=Wind, Max Capacity=15000, Min Stable Level=0.0067"
    And the model is saved as "inputs/negligible_minimum.xml"
    When I run translate against "inputs/negligible_minimum.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "WindFleet" in "outputs/network.nc" has "p_min_pu" equal to 0
    And the file "decisions.md" contains "the minimum this generator can be held to, after any availability cap, comes to less than 0.001 per unit, which constrains no dispatch, so it is written as zero"

  Scenario: a generator burning no fuel still commits so its minimum binds only while it runs
    Given a Plexos model
    And the model contains generator "RunOfRiver" with "node=Grid_Node, category=Hydro, Max Capacity=21, Min Stable Level=12"
    And the model is saved as "inputs/hydro_minimum.xml"
    When I run translate against "inputs/hydro_minimum.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "RunOfRiver" in "outputs/network.nc" is committable
    And the PyPSA generator "RunOfRiver" in "outputs/network.nc" has "p_min_pu" exactly 0.571429

  Scenario: a start priced only as start fuel still costs the generator something
    Given a Plexos model
    And the model contains fuel "Gas" with price 8
    And the model contains generator "CCGT" with "node=Grid_Node, fuel=Gas, Max Capacity=449, Heat Rate=7"
    And generator "CCGT" burns 1800 of fuel "Gas" to start
    And the model is saved as "inputs/start_fuel.xml"
    When I run translate against "inputs/start_fuel.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "CCGT" in "outputs/network.nc" has "start_up_cost" equal to 14400
    And the file "decisions.md" contains "`plexos.Generator.CCGT.Offtake at Start` = 1800.0 GJ"
    And the file "decisions.md" contains "`sienna.ThermalStandard.CCGT.operation_cost.start_up fuel term` = 14400.0 \$ | Offtake at Start x the fuel's price |"
    And the file "decisions.md" contains "`sienna.ThermalStandard.CCGT.operation_cost.start_up fuel term` = 14400.0 \$ | `sienna.ThermalStandard.CCGT.operation_cost.start_up` = 14400.0 \$ | the start fuel prices the start, since the generator states no Start Cost |"
    And the decisions report contains "| `sienna.ThermalStandard.CCGT.operation_cost.start_up` = 14400.0 | `pypsa.Generator.CCGT.start_up_cost` = 14400.0 | operation_cost.start_up -> start_up_cost |  | $destination_leg$ | $destination_generator_step$ |"

  Scenario: a stated start cost wins over the start fuel rather than being added to it
    Given a Plexos model
    And the model contains fuel "Gas" with price 8
    And the model contains generator "CCGT" with "node=Grid_Node, fuel=Gas, Max Capacity=449, Heat Rate=7, Start Cost=1000"
    And generator "CCGT" burns 1800 of fuel "Gas" to start
    And the model is saved as "inputs/both_start_prices.xml"
    When I run translate against "inputs/both_start_prices.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "CCGT" in "outputs/network.nc" has "start_up_cost" equal to 1000
    And the file "decisions.md" contains "the generator states its own Start Cost, which has already priced whatever fuel a start burns"

  Scenario: a banded start takes its cold-start band, whichever way the model prices it
    PLEXOS orders the bands by how long the unit has been off, so the last band is the cold
    start whether or not it is the dearest band the generator states.
    Given a Plexos model
    And the model contains fuel "Gas" with price 2
    And the model contains generator "Hot" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=7"
    And the model contains "Start Cost" 5000 in band 1 for generator "Hot"
    And the model contains "Start Cost" 1000 in band 2 for generator "Hot"
    And the model contains generator "Cold" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=7"
    And generator "Cold" burns 900 of fuel "Gas" to start in band 1
    And generator "Cold" burns 300 of fuel "Gas" to start in band 2
    And the model is saved as "inputs/start_bands.xml"
    When I run translate against "inputs/start_bands.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Hot" in "outputs/network.nc" has "start_up_cost" equal to 1000
    And the PyPSA generator "Cold" in "outputs/network.nc" has "start_up_cost" equal to 600

  Scenario: a committable generator that prices no start says so rather than starting for free
    Given a Plexos model
    And the model contains generator "FreePlant" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=8"
    And the model is saved as "inputs/no_start_price.xml"
    When I run translate against "inputs/no_start_price.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "decisions.md" contains "the generator states neither a Start Cost nor a start fuel, so nothing prices its starts"

  Scenario: the sink writes each number to a fixed number of decimal places
    Given a Plexos model
    And the model contains data file "SolarProfile" at "profiles/solar.csv" with hourly values "100, 150, 200"
    And the model contains generator "CCGT" with "node=Grid_Node, fuel=Gas, Max Capacity=449, Heat Rate=7"
    And the model contains generator "Solar1" with "node=Grid_Node, category=Solar, Max Capacity=300, Rating=file:SolarProfile"
    And the model is saved as "inputs/long_decimals.xml"
    When I run translate against "inputs/long_decimals.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "CCGT" in "outputs/network.nc" has "efficiency" exactly 0.514286
    And the PyPSA generator "Solar1" in "outputs/network.nc" has p_max_pu at hour 1 exactly 0.333333

  Scenario: a generator that starts on a fuel it does not run on pays that fuel's own price
    Given a Plexos model
    And the model contains fuel "Gas" with price 8
    And the model contains fuel "Distillate" with price 25
    And the model contains generator "DualFuel" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=7"
    And generator "DualFuel" burns 1800 of fuel "Distillate" to start
    And the model is saved as "inputs/dual_fuel_start.xml"
    When I run translate against "inputs/dual_fuel_start.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DualFuel" in "outputs/network.nc" has "start_up_cost" equal to 45000
    And the file "decisions.md" contains "`plexos.Fuel.Distillate.Price` = 25.0 \$/GJ"

  Scenario: a minimum the availability ceiling itself makes negligible is written as zero
    Given a Plexos model
    And the model contains data file "OutageProfile" at "profiles/outage.csv" with hourly values "0.05, 100, 100"
    And the model contains generator "Reservoir" with "node=Grid_Node, category=Hydro, Max Capacity=21, Min Stable Level=12, Rating Factor=file:OutageProfile"
    And the model is saved as "inputs/capped_minimum.xml"
    When I run translate against "inputs/capped_minimum.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Reservoir" in "outputs/network.nc" has "p_min_pu" equal to 0
    And the PyPSA generator "Reservoir" in "outputs/network.nc" is not committable
    And the file "decisions.md" contains "the minimum this generator can be held to, after any availability cap, comes to less than 0.001 per unit, which constrains no dispatch, so it is written as zero"

  Scenario: a start cost of zero leaves the start fuel beside it pricing the start
    Given a Plexos model
    And the model contains fuel "Gas" with price 8
    And the model contains generator "CCGT" with "node=Grid_Node, fuel=Gas, Max Capacity=449, Heat Rate=7, Start Cost=0"
    And generator "CCGT" burns 1800 of fuel "Gas" to start
    And the model is saved as "inputs/zero_start_cost.xml"
    When I run translate against "inputs/zero_start_cost.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "CCGT" in "outputs/network.nc" has "start_up_cost" equal to 14400

  Scenario: a start cost of zero with no start fuel is still a start priced at zero
    Given a Plexos model
    And the model contains generator "FreeStart" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=8, Start Cost=0"
    And the model is saved as "inputs/free_start.xml"
    When I run translate against "inputs/free_start.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "decisions.md" contains "`plexos.Generator.FreeStart.Start Cost` = 0.0 \$ | `sienna.ThermalStandard.FreeStart.operation_cost.start_up` = 0.0 \$"
    And the decisions report contains "| `sienna.ThermalStandard.FreeStart.operation_cost.start_up` = 0.0 | `pypsa.Generator.FreeStart.start_up_cost` = 0.0 | operation_cost.start_up -> start_up_cost |  | $destination_leg$ | $destination_generator_step$ |"

  Scenario: a generator naming several start fuels starts on the one its heat rate uses
    Given a Plexos model
    And the model contains fuel "Gas" with price 8
    And the model contains fuel "Distillate" with price 25
    And the model contains generator "DualStart" with "node=Grid_Node, fuel=Gas, Max Capacity=100, Heat Rate=7"
    And generator "DualStart" burns 100 of fuel "Gas" to start
    And generator "DualStart" burns 1800 of fuel "Distillate" to start
    And the model contains generator "NeitherStart" with "node=Grid_Node, category=Gas, Max Capacity=100, Min Stable Level=50"
    And generator "NeitherStart" burns 100 of fuel "Gas" to start
    And generator "NeitherStart" burns 1800 of fuel "Distillate" to start
    And the model is saved as "inputs/several_start_fuels.xml"
    When I run translate against "inputs/several_start_fuels.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DualStart" in "outputs/network.nc" has "start_up_cost" equal to 800
    # A generator burning no fuel has no heat rate to prefer one by, so the largest start wins.
    And the PyPSA generator "NeitherStart" in "outputs/network.nc" has "start_up_cost" equal to 45000
    And the file "decisions.md" contains "the generator names several start fuels and the start cost holds one price, so the fuel its heat rate burns stands for the start, or the largest offtake where it burns none; this one is left out"

  Scenario: a candidate generator becomes extendable and carries what building it costs
    Given a Plexos model
    And the model states "Build Cost" in "$/kW"
    And the model states "FO&M Charge" in "$/kW/yr"
    And the model states "WACC" in "%"
    And the model contains generator "REZ_Solar" with "node=Grid_Node, category=Solar, Max Capacity=100, Units=0, Max Units Built=5, Build Cost=1200, WACC=7, Economic Life=25, Technical Life=30, FO&M Charge=15"
    And the model is saved as "inputs/candidate.xml"
    When I run translate against "inputs/candidate.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "REZ_Solar" is extendable
    And the PyPSA generator "REZ_Solar" in "outputs/network.nc" has "p_nom_max" equal to 500
    And the PyPSA generator "REZ_Solar" in "outputs/network.nc" has "overnight_cost" equal to 1200000
    And the PyPSA generator "REZ_Solar" in "outputs/network.nc" has "discount_rate" equal to 0.07
    And the PyPSA generator "REZ_Solar" in "outputs/network.nc" has "lifetime" equal to 25
    And the file "outputs/extensions.json" parses as JSON generator extension record for "REZ_Solar" having "fom_charge_per_mw_year" set to 15000.0
    And the PyPSA generator "REZ_Solar" in "outputs/network.nc" has "p_nom" equal to 500
    And the file "outputs/extensions.json" parses as JSON generator extension record for "REZ_Solar" having "unit_size_mw" set to 100.0
    And the file "outputs/extensions.json" parses as JSON generator extension record for "REZ_Solar" having "technical_life_years" set to 30.0
    And the file "decisions.md" contains "`plexos.Generator.REZ_Solar.Max Units Built` = 5.0 | `sienna.RenewableDispatch.REZ_Solar.extensions.p_nom_extendable` = True | Max Units Built above zero is what makes an object a candidate |"
    And the decisions report contains "| `sienna.RenewableDispatch.REZ_Solar.extensions.p_nom_extendable` = True | `pypsa.Generator.REZ_Solar.p_nom_extendable` = True | extensions.p_nom_extendable (PyPSA round-trip) |  | $destination_leg$ | $destination_generator_step$ |"
    And the file "decisions.md" contains "`plexos.Generator.REZ_Solar.Build Cost` = 1200000.0 \$/MW | `sienna.RenewableDispatch.REZ_Solar.extensions.overnight_cost_per_mw` = 1200000.0 \$/MW | direct |"
    And the decisions report contains "| `sienna.RenewableDispatch.REZ_Solar.extensions.overnight_cost_per_mw` = 1200000.0 \$/MW | `pypsa.Generator.REZ_Solar.overnight_cost` = 1200000.0 \$/MW | extensions.overnight_cost_per_mw (PyPSA round-trip) |  | $destination_leg$ | $destination_generator_step$ |"
    And the file "decisions.md" contains "`plexos.Generator.REZ_Solar.WACC` = 7.0 % | `sienna.RenewableDispatch.REZ_Solar.extensions.discount_rate` = 0.07 | WACC, read as a fraction where the model states a percentage |"
    And the decisions report contains "| `sienna.RenewableDispatch.REZ_Solar.extensions.discount_rate` = 0.07 | `pypsa.Generator.REZ_Solar.discount_rate` = 0.07 | extensions.discount_rate (PyPSA round-trip) |  | $destination_leg$ | $destination_generator_step$ |"

  Scenario: a plant that may also expand keeps the capacity it has as its floor
    Given a Plexos model
    And the model contains generator "CoalUnit" with "node=Grid_Node, category=Coal, Max Capacity=100, Units=2, Max Units Built=1, Build Cost=2000000, WACC=0.07, Economic Life=30"
    And the model is saved as "inputs/expanding_plant.xml"
    When I run translate against "inputs/expanding_plant.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "CoalUnit" is extendable
    And the PyPSA generator "CoalUnit" in "outputs/network.nc" has "p_nom" equal to 200
    And the PyPSA generator "CoalUnit" in "outputs/network.nc" has "p_nom_min" equal to 200
    And the PyPSA generator "CoalUnit" in "outputs/network.nc" has "p_nom_max" equal to 300

  Scenario: a candidate that runs nothing derates its Rating against everything it may build
    A candidate has no units, so its p_nom is the capacity it may build. The Rating divides
    by that whole capacity, not by one unit's Max Capacity.
    Given a Plexos model
    And the model contains generator "Curtailed_REZ" with "node=Grid_Node, category=Wind, Max Capacity=100, Units=0, Max Units Built=5, Rating=50, Build Cost=900000, WACC=0.07, Economic Life=25"
    And the model is saved as "inputs/derated_candidate.xml"
    When I run translate against "inputs/derated_candidate.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "Curtailed_REZ" in "outputs/network.nc" has "p_nom" equal to 500
    And the PyPSA generator "Curtailed_REZ" in "outputs/network.nc" has "p_max_pu" equal to 0.1

  Scenario: a Rating that became the capacity still builds new units at Max Capacity
    The Rating says what the units the generator runs reach. A unit it has yet to build has
    only its Max Capacity to state its size, so p_nom_max adds that.
    Given a Plexos model
    And the model contains generator "OverRated_Grower" with "node=Grid_Node, category=Coal, Max Capacity=60, Units=1, Rating=68, Max Units Built=1, Build Cost=900000, WACC=0.07, Economic Life=25"
    And the model is saved as "inputs/overrated_grower.xml"
    When I run translate against "inputs/overrated_grower.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "OverRated_Grower" is extendable
    And the PyPSA generator "OverRated_Grower" in "outputs/network.nc" has "p_nom" equal to 68
    And the PyPSA generator "OverRated_Grower" in "outputs/network.nc" has "p_nom_min" equal to 68
    And the PyPSA generator "OverRated_Grower" in "outputs/network.nc" has "p_nom_max" equal to 128
    And the PyPSA generator "OverRated_Grower" in "outputs/network.nc" has "p_max_pu" equal to 1
    And the file "outputs/extensions.json" parses as JSON generator extension record for "OverRated_Grower" having "unit_size_mw" set to 60.0

  Scenario: a candidate that prices building nothing is left out and named
    Given a Plexos model
    And the model contains generator "Unpriced_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4"
    And the model contains generator "Undiscounted_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000"
    And the model contains generator "Everlasting_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0.07"
    And the model contains generator "Priced_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0.07, Economic Life=25"
    And the model is saved as "inputs/unpriced_candidate.xml"
    When I run translate against "inputs/unpriced_candidate.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "Unpriced_REZ"
    And the PyPSA network "outputs/network.nc" has no generator "Undiscounted_REZ"
    And the PyPSA network "outputs/network.nc" has no generator "Everlasting_REZ"
    And the PyPSA network "outputs/network.nc" generator "Priced_REZ" is extendable
    And the file "decisions.md" contains "a candidate with no Build Cost prices building nothing, so an expansion would take it for free"
    And the file "decisions.md" contains "a candidate with no WACC gives no discount rate to annuitise its Build Cost over"
    And the file "decisions.md" contains "a candidate with no Economic Life gives no period to annuitise its Build Cost over"
    And the log contains "1 candidate Generator(s) state no Build Cost, so each is left out"
    And the log contains "1 candidate Generator(s) state no WACC, so each is left out"
    And the log contains "1 candidate Generator(s) state no Economic Life, so each is left out"

  Scenario: a candidate that states a price of zero is left out, but a zero WACC is a rate
    Given a Plexos model
    And the model contains generator "FreeBuild_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=0, WACC=0.07, Economic Life=25"
    And the model contains generator "Instant_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0.07, Economic Life=0"
    And the model contains generator "Undiscounted_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0, Economic Life=25"
    And the model is saved as "inputs/zero_priced_candidate.xml"
    When I run translate against "inputs/zero_priced_candidate.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "FreeBuild_REZ"
    And the PyPSA network "outputs/network.nc" has no generator "Instant_REZ"
    And the PyPSA network "outputs/network.nc" generator "Undiscounted_REZ" is extendable
    And the PyPSA generator "Undiscounted_REZ" in "outputs/network.nc" has "discount_rate" equal to 0
    And the log contains "1 candidate Generator(s) state no Build Cost, so each is left out"
    And the log contains "1 candidate Generator(s) state no Economic Life, so each is left out"

  Scenario: a generator the model cannot build states nothing about expansion
    Given a Plexos model
    And the model contains generator "FixedPlant" with "node=Grid_Node, category=Coal, Max Capacity=100, Units=1"
    And the model is saved as "inputs/fixed_plant.xml"
    When I run translate against "inputs/fixed_plant.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "FixedPlant" is not extendable
    And the PyPSA generator "FixedPlant" in "outputs/network.nc" has no "overnight_cost"
    And the PyPSA generator "FixedPlant" in "outputs/network.nc" has no "discount_rate"
    And the file "decisions.md" contains "the object states no Max Units Built, so its capacity is fixed"

  Scenario: a plant that already runs keeps its capacity when its build is unpriced
    Given a Plexos model
    And the model contains generator "CoalUnit" with "node=Grid_Node, category=Coal, Max Capacity=100, Units=2, Max Units Built=1"
    And the model is saved as "inputs/unpriced_plant.xml"
    When I run translate against "inputs/unpriced_plant.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "CoalUnit" in "outputs/network.nc" has "p_nom" equal to 200
    And the PyPSA network "outputs/network.nc" generator "CoalUnit" is not extendable
    And the PyPSA generator "CoalUnit" in "outputs/network.nc" has no "overnight_cost"
    And the file "decisions.md" contains "a candidate with no Build Cost prices building nothing, so an expansion would take it for free; the object keeps the capacity it runs and only its build is left out"
    And the file "decisions.md" contains "the model allows no build for this object, so it keeps the capacity it runs and that capacity is fixed"
    And the log contains "1 Generator(s) that already run state no Build Cost, so each keeps the capacity it runs and none of the build it may make"

  Scenario: a candidate the long-term plan leaves out is left out and named
    Given a Plexos model
    And the model contains generator "Excluded_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0.07, Economic Life=25, Include in LT Plan=0"
    And the model is saved as "inputs/excluded_candidate.xml"
    When I run translate against "inputs/excluded_candidate.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no generator "Excluded_REZ"
    And the file "decisions.md" contains "the model leaves this object out of its long-term plan, so the plan may build none of it"
    And the log contains "1 candidate Generator(s) sit outside the long-term plan, so each is left out"

  Scenario: a plant the long-term plan leaves out keeps the capacity it runs
    Given a Plexos model
    And the model contains generator "ExcludedUnit" with "node=Grid_Node, category=Coal, Max Capacity=100, Units=2, Max Units Built=1, Build Cost=900000, WACC=0.07, Economic Life=25, Include in LT Plan=0"
    And the model is saved as "inputs/excluded_plant.xml"
    When I run translate against "inputs/excluded_plant.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "ExcludedUnit" in "outputs/network.nc" has "p_nom" equal to 200
    And the PyPSA network "outputs/network.nc" generator "ExcludedUnit" is not extendable
    And the PyPSA generator "ExcludedUnit" in "outputs/network.nc" has no "overnight_cost"
    And the file "decisions.md" contains "the model leaves this object out of its long-term plan, so the plan may build none of it; the object keeps the capacity it runs and only its build is left out"
    And the log contains "1 Generator(s) that already run sit outside the long-term plan, so each keeps the capacity it runs and none of the build it may make"

  Scenario: a long-term plan flag that says yes leaves the build alone
    PLEXOS marks a true flag with any value other than zero, and a model that says nothing
    about the plan puts the object in it.
    Given a Plexos model
    And the model contains generator "Included_REZ" with "node=Grid_Node, category=Wind, Max Capacity=50, Units=0, Max Units Built=4, Build Cost=900000, WACC=0.07, Economic Life=25, Include in LT Plan=-1"
    And the model is saved as "inputs/included_candidate.xml"
    When I run translate against "inputs/included_candidate.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Included_REZ" is extendable
    And the PyPSA generator "Included_REZ" in "outputs/network.nc" has "p_nom_max" equal to 200

  Scenario: a fuel the mappings file does not name leaves its generator out, and the run completes
    The mappings file is the user's own, so it can be short of a fuel the model states. A row
    that is missing costs that fuel's generators, and nothing else.
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains fuel "Peat" with price 8
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model contains generator "PeatPlant" with "node=Grid_Node, fuel=Peat, Max Capacity=200, Heat Rate=12"
    And the model is saved as "inputs/unmapped_fuel.xml"
    When I run translate against "inputs/unmapped_fuel.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "GasPlant" in "outputs/network.nc" has carrier "Natural Gas"
    And the PyPSA network "outputs/network.nc" has no generator "PeatPlant"
    And the file "decisions.md" contains "fuel='Peat': the user mappings file names no such carrier"
