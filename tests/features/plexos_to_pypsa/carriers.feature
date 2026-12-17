@slow @fork_unsafe
Feature: Write the carriers of a PyPSA network from the fuels of a PLEXOS model

  PyPSA reads the emission rate of a carrier off the Carrier component, so a network that
  states no carrier takes no limit on its CO2 and groups no result by carrier. Both PLEXOS
  routes write one Carrier for each carrier that a bus, a generator or a storage unit names.
  A carrier that a Fuel names takes the Production Rate of that Fuel, in tonnes of CO2 for
  each MWh of the fuel. A carrier that a generator category names takes no emissions, because
  no Fuel of the model sits behind it.

  Scenario: the composite route writes the rate of a fuel and no rate for a category
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" production rate 100
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "SolarFarm" with "node=Grid_Node, category=ISORPS WindSolar, Max Capacity=100"
    And the model is saved as "inputs/carriers.xml"
    When I run translate against "inputs/carriers.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" carrier "Natural Gas" attribute "co2_emissions" is 0.36
    And the PyPSA network "outputs/network.nc" carrier "ISORPS WindSolar" attribute "co2_emissions" is 0
    And the file "decisions.md" contains "`plexos.Emission.CO2.Production Rate` = 100.0 kg/GJ"
    And the file "decisions.md" contains "production rate x 3.6 GJ/MWh / 1000 kg per tonne"

  Scenario: the direct route writes the same two carriers with no Sienna hop in between
    Given a Plexos model
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" production rate 100
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=250, Heat Rate=8"
    And the model contains generator "SolarFarm" with "node=Grid_Node, category=ISORPS WindSolar, Max Capacity=100"
    And the model is saved as "inputs/carriers.xml"
    And a project-local pipeline "plexos-to-pypsa-direct" that maps PLEXOS straight to PyPSA
    When I run translate against "inputs/carriers.xml" pipeline "plexos-to-pypsa-direct" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" carrier "Natural Gas" attribute "co2_emissions" is 0.36
    And the PyPSA network "outputs/network.nc" carrier "ISORPS WindSolar" attribute "co2_emissions" is 0
    And the file "decisions.md" contains "`pypsa.Carrier.Natural Gas.co2_emissions` = 0.36 t/MWh"
