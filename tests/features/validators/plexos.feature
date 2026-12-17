@slow @fork_unsafe
Feature: the PLEXOS validators name what a model leaves out of a marginal cost
  A PLEXOS thermal generator prices at its fuel price times its heat rate, plus its VO&M
  charge, plus a carbon term. Where one input of the fuel term is absent, the generator
  prices at its VO&M charge alone and dispatches near the bottom of the merit order. The
  audit trail of the translation reads as a correct derivation, so the validation run is
  where a user learns which input the model leaves out.

  Scenario: a generator that burns a fuel and states no heat rate is named
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, VO&M Charge=2"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "plexos_fuel_costs"
    And the file "validation-report.md" contains "the heat rate that the translation reads is not above 0"
    And the log contains "burn a fuel and read no heat rate above 0"

  Scenario: a generator that states a heat rate of zero is named
    A heat rate of zero burns no fuel, so it costs the generator what an absent heat rate
    costs it: the fuel term and the carbon term both read 0.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=0"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "the heat rate that the translation reads is not above 0"
    And the log contains "read no heat rate above 0"

  Scenario: a Heat Rate Incr of zero beside a Heat Rate above zero is named
    The translation reads the first heat rate the generator states, so a Heat Rate Incr of
    zero prices the fuel at zero and the Heat Rate beside it reaches nothing.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=8, Heat Rate Incr=0"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "the heat rate that the translation reads is not above 0"
    And the log contains "burn a fuel and read no heat rate above 0"

  Scenario: a generator that states a heat rate below zero takes a reading of its own
    A negative heat rate removes no term of the marginal cost, so the generator prices below
    its VO&M charge rather than at it.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=-1"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "the heat rate that the translation reads is below 0"
    And the log contains "read a heat rate below 0"
    And the file "validation-report.md" does not contain "is not above 0"

  Scenario: a fuel that a generator states but does not burn is named nowhere
    The translation burns the first fuel a generator names, and only where it states a heat
    rate, so a generator that states no heat rate takes the heat rate finding alone.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" that states no price
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, VO&M Charge=2"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "the heat rate that the translation reads is not above 0"
    And the file "validation-report.md" does not contain "states no Price, as a value and as a series"

  Scenario: a fuel that a generator burns at a heat rate below zero is named too
    The translation burns the first fuel at every heat rate the generator states, so a heat
    rate below zero still prices the fuel and the fuel readings apply to it.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" that states no price
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=-1"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "states no Price, as a value and as a series"
    And the file "validation-report.md" contains "the heat rate that the translation reads is below 0"

  Scenario: a fuel that a generator burns and that carries no price is named
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" that states no price
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "states no Price, as a value and as a series"
    And the log contains "state no price"

  Scenario: a priced fuel that names an emission and states no production rate is named
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" that states no production rate
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" contains "states no Production Rate"
    And the log contains "name an Emission and state no Production Rate"

  Scenario: a generator that states a Heat Rate Base and a capacity raises no finding
    The translation spreads one hour of the base over the rated capacity, so the generator
    reads a rate and prices its fuel on it.
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "BasePlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=200, Heat Rate Base=800"
    And the model is saved as "inputs/base.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/base.xml"
    Then the file "validation-report.md" does not contain "plexos_fuel_costs"

  Scenario: a generator that states a Heat Rate Base and no capacity is named
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains generator "BasePlant" with "node=North_Node, fuel=Natural Gas, Rating=150, Heat Rate Base=800"
    And the model is saved as "inputs/nocapacity.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/nocapacity.xml"
    Then the file "validation-report.md" contains "the heat rate that the translation reads is not above 0"
    And the log contains "burn a fuel and read no heat rate above 0"

  Scenario: a priced fuel with a heat rate and a production rate raises no finding
    Given a Plexos model
    And the model contains region "North"
    And the model contains node "North_Node" in region "North"
    And the model contains fuel "Natural Gas" with price 3
    And the model contains emission "CO2" with price 50 on fuel "Natural Gas" production rate 0.2
    And the model contains generator "GasPlant" with "node=North_Node, fuel=Natural Gas, Max Capacity=500, Heat Rate=9"
    And the model is saved as "inputs/model.xml"
    And a PLEXOS mappings file:
      | plexos_concept | plexos_name | sienna_component_type | sienna_fuel_type | sienna_prime_mover_type |
      | fuel           | Natural Gas | ThermalStandard       | NATURAL_GAS      | CC                      |
    When I run validate against the Plexos model "inputs/model.xml"
    Then the file "validation-report.md" does not contain "plexos_fuel_costs"
