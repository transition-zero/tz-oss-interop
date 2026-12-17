@slow @fork_unsafe
Feature: Read the fuel cost of a PLEXOS generator that states a base rate or several fuels

  PLEXOS states a fuel input as two kinds of property. A heat rate is GJ for each MWh of
  output, and a Heat Rate Base is GJ for each hour the unit runs, whatever that output. A
  generator that states a base alone burns fuel at a rate that does not vary with output, and
  no destination of ours holds such a term, so the reading spreads one hour of the base over
  the rated capacity. A generator that names several Fuels keeps the first one, because the
  model states no share of the fuel input for each fuel.

  Scenario: the composite route prices a generator that states a Heat Rate Base alone
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" production rate 100
    And the model contains generator "BasePlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=200, Heat Rate Base=800, VO&M Charge=2"
    And the model is saved as "inputs/base.xml"
    When I run translate against "inputs/base.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "BasePlant" in "outputs/network.nc" has carrier "Natural Gas"
    And the PyPSA generator "BasePlant" in "outputs/network.nc" has "marginal_cost" equal to 34
    And the PyPSA generator "BasePlant" in "outputs/network.nc" has "efficiency" equal to 0.9
    And the file "decisions.md" contains "`plexos.Generator.BasePlant.Heat Rate Base` = 800.0 GJ/h"
    And the file "decisions.md" contains "spreads a fuel input that does not vary with output"
    And the PyPSA network "outputs/network.nc" carrier "Natural Gas" attribute "co2_emissions" is 0.36

  Scenario: the direct route prices the same generator the same way
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" production rate 100
    And the model contains generator "BasePlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=200, Heat Rate Base=800, VO&M Charge=2"
    And the model is saved as "inputs/base.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/base.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "BasePlant" attribute "marginal_cost" is 34
    And the PyPSA network "outputs/network.nc" generator "BasePlant" attribute "efficiency" is 0.9
    And the file "decisions.md" contains "spreads a fuel input that does not vary with output"

  Scenario: a base with no capacity to spread it over prices nothing and says so
    A generator that states no Max Capacity reads no rate at all, so it keeps today's
    reading of its VO&M charge alone. The direct route writes it, because the composite one
    reads its carrier off its category and leaves a generator of no category out.
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "NoCapacityPlant" with "node=Grid_Node, fuel=Natural Gas, Rating=150, Heat Rate Base=800, VO&M Charge=2"
    And the model is saved as "inputs/nocapacity.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/nocapacity.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "NoCapacityPlant" attribute "marginal_cost" is 2
    And the file "decisions.md" contains "no Max Capacity to spread it over"

  Scenario: the composite route reports each Fuel after the first
    Given a Plexos model
    And the model contains fuel "Coal" with price 2
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "DualPlant" with "node=Grid_Node, fuel=Coal, fuel=Natural Gas, Max Capacity=300, Heat Rate=9"
    And the model is saved as "inputs/dual.xml"
    When I run translate against "inputs/dual.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA generator "DualPlant" in "outputs/network.nc" has carrier "Coal"
    And the file "decisions.md" contains "`plexos.Generator.DualPlant.Fuels` = Natural Gas"
    And the file "decisions.md" contains "the model states no share of the fuel input for each fuel"
    And the log contains "plexos: 1 Fuel(s) after the first of their generator reach no cost"
    And the log contains "DualPlant (Natural Gas)"

  Scenario: the direct route reports each Fuel after the first too
    Given a Plexos model
    And the model contains fuel "Coal" with price 2
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "DualPlant" with "node=Grid_Node, fuel=Coal, fuel=Natural Gas, Max Capacity=300, Heat Rate=9"
    And the model is saved as "inputs/dual.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/dual.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "DualPlant" has carrier "Coal"
    And the log contains "plexos: 1 Fuel(s) after the first of their generator reach no cost"
    And the log contains "DualPlant (Natural Gas)"
