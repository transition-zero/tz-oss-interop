@slow @fork_unsafe
Feature: Spread a Region's demand over the Nodes the Region holds

  A PLEXOS market model states its demand on a Region, and that Region holds many Nodes.
  A load sits on one bus, so such a model once reached PyPSA with almost no demand in it.
  Both PLEXOS routes now write one load for each Node the Region holds, and each load
  carries an equal share of the Region's demand and of its profile. PLEXOS states no share
  for each Node, so the equal division is the translator's choice, and each load that it
  writes carries an event that names the Region, the count of Nodes and the share.

  Scenario: the composite route gives a load on each Node of a Region
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "Middle" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains region load "Grid" with peak 30000
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 3 loads
    And the PyPSA network "outputs/network.nc" load "Grid_load_North" has bus "North"
    And the PyPSA network "outputs/network.nc" load "Grid_load_Middle" has bus "Middle"
    And the PyPSA network "outputs/network.nc" load "Grid_load_South" has bus "South"
    And the PyPSA network "outputs/network.nc" load "Grid_load_North" attribute "p_set" is 10000
    And the PyPSA network "outputs/network.nc" load "Grid_load_Middle" attribute "p_set" is 10000
    And the PyPSA network "outputs/network.nc" load "Grid_load_South" attribute "p_set" is 10000
    And the file "decisions.md" contains "the Region Grid holds 3 Nodes and PLEXOS states no share"
    And the file "decisions.md" contains "places 1/3 of it on this load"

  Scenario: the direct route gives a load on each Node of a Region
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "Middle" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains region load "Grid" with peak 30000
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 3 loads
    And the PyPSA network "outputs/network.nc" load "Grid_load_North" attribute "p_set" is 10000
    And the PyPSA network "outputs/network.nc" load "Grid_load_Middle" attribute "p_set" is 10000
    And the PyPSA network "outputs/network.nc" load "Grid_load_South" attribute "p_set" is 10000
    And the file "decisions.md" contains "the Region Grid holds 3 Nodes and PLEXOS states no share"

  Scenario: the composite route scales a file-backed Region profile to each share
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains region load "Grid" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 loads
    And the PyPSA network "outputs/network.nc" load "Grid_load_North" has a p_set time series 50 100 150
    And the PyPSA network "outputs/network.nc" load "Grid_load_South" has a p_set time series 50 100 150

  Scenario: the direct route scales a file-backed Region profile to each share
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "North" in region "Grid" with voltage 230
    And the model contains node "South" in region "Grid" with voltage 230
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains region load "Grid" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 2 loads
    And the PyPSA network "outputs/network.nc" load "Grid_load_North" has a p_set time series 50 100 150
    And the PyPSA network "outputs/network.nc" load "Grid_load_South" has a p_set time series 50 100 150
