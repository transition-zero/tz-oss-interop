@slow @fork_unsafe
Feature: The objects part of a user mappings file and the inferences annotate each set member
  The engine writes one annotation table for each of technology, fuel, storage and region, with
  one row for each region and member. A row of `objects:` gives annotations to the members that
  its pattern matches. The engine infers each annotation that no row gives from the structure
  of the model, and it records the rule of each inference.

  Background:
    Given an otoole model
    And the otoole set "YEAR" holds "2030"
    And the otoole set "MODE_OF_OPERATION" holds "1"
    And a file "user_mappings.yaml" containing "osemosys: {}"

  Scenario: A region is its own location
    Given the otoole set "REGION" holds "R1"
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/region.parquet" has the rows:
      | region | location |
      | R1     | R1       |
    And the file "decisions.md" contains "a region is its own location"

  Scenario: A regions row gives a region a location from a named group
    Given the otoole set "REGION" holds "R1"
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                   |
      | osemosys: {objects: {regions: [{match: "^R(?P<number>[0-9])$", location: "zone-{number}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/region.parquet" has the rows:
      | region | location |
      | R1     | zone-1   |
    And the file "decisions.md" contains "row 0 of `objects: regions` gives location"

  Scenario: A fuel row gives carrier and location
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATE1 DEE1"
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                   |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/fuel.parquet" has the rows:
      | region | fuel | carrier     | location | name |
      | R1     | ATE1 | electricity | AT       | ATE1 |
      | R1     | DEE1 | electricity | DE       | DEE1 |
    And the file "decisions.md" contains "row 0 of `objects: fuels` gives carrier, location"

  Scenario: A link is inferred
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATE1 DEE1"
    And the otoole set "TECHNOLOGY" holds "ATDELINK"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | ATE1 | 1                 | 2030 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | DEE1 | 1                 | 2030 | 0.95  |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                   |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind                         | category | location | name     |
      | R1     | ATDELINK   | AggregateTransportTechnology |          | AT~DE    | ATDELINK |
    And the section "Values derived" of "decisions.md" contains "kind AggregateTransportTechnology: it takes in electricity at one location and puts it out at another" 2 times
    And the file "decisions.md" contains "location AT~DE: the locations of the fuels that it takes in and puts out"

  Scenario: A link that runs both ways takes the order of its lowest mode
    Given the otoole set "REGION" holds "R1"
    And the otoole set "MODE_OF_OPERATION" holds "1 2"
    And the otoole set "FUEL" holds "ATE1 DEE1"
    And the otoole set "TECHNOLOGY" holds "ATDELINK"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | ATE1 | 2                 | 2030 | 1     |
      | R1     | ATDELINK   | DEE1 | 1                 | 2030 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | DEE1 | 2                 | 2030 | 0.95  |
      | R1     | ATDELINK   | ATE1 | 1                 | 2030 | 0.95  |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                   |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind                         | category | location | name     |
      | R1     | ATDELINK   | AggregateTransportTechnology |          | DE~AT    | ATDELINK |

  Scenario: A generator is inferred
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATNG ATE1"
    And the otoole set "TECHNOLOGY" holds "ATGAS"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGAS      | ATNG | 1                 | 2030 | 1.8   |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATGAS      | ATE1 | 1                 | 2030 | 1     |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                                                                                                   |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}, {match: "^(?P<country>[A-Z]{2})NG$", carrier: natural-gas, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind             | category | location | name  |
      | R1     | ATGAS      | SupplyTechnology |          | AT       | ATGAS |
    And the file "decisions.md" contains "kind SupplyTechnology: it puts out electricity, and takes in no electricity"

  Scenario: Storage is inferred first
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATE1"
    And the otoole set "TECHNOLOGY" holds "ATBAT"
    And the otoole set "STORAGE" holds "ATBATS"
    And the otoole parameter "TechnologyToStorage" keyed by "REGION TECHNOLOGY STORAGE MODE_OF_OPERATION" with default 0 has the rows:
      | REGION | TECHNOLOGY | STORAGE | MODE_OF_OPERATION | VALUE |
      | R1     | ATBAT      | ATBATS  | 1                 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATBAT      | ATE1 | 1                 | 2030 | 1     |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                   |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind              | category | location | name  |
      | R1     | ATBAT      | StorageTechnology |          | AT       | ATBAT |
    And the canonical table "canonical/annotations/storage.parquet" has the rows:
      | region | storage | location | name   |
      | R1     | ATBATS  | R1       | ATBATS |

  Scenario: Supply, export and conversion are inferred
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATNG ATE1 ATE2"
    And the otoole set "TECHNOLOGY" holds "ATNGX ATEXP ATTD"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATEXP      | ATE1 | 1                 | 2030 | 1     |
      | R1     | ATTD       | ATE1 | 1                 | 2030 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATNGX      | ATNG | 1                 | 2030 | 1     |
      | R1     | ATTD       | ATE2 | 1                 | 2030 | 0.98  |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                                                                                                      |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E[12]$", carrier: electricity, location: "{country}"}, {match: "^(?P<country>[A-Z]{2})NG$", carrier: natural-gas, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind        | category | location | name  |
      | R1     | ATNGX      | fuel_supply |          | AT       | ATNGX |
      | R1     | ATEXP      | export      |          | AT       | ATEXP |
      | R1     | ATTD       | conversion  |          | AT       | ATTD  |

  Scenario: A row overrides an inference
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATE1 DEE1"
    And the otoole set "TECHNOLOGY" holds "ATDELINK"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | ATE1 | 1                 | 2030 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | DEE1 | 1                 | 2030 | 0.95  |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                                                                                                                 |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}], technologies: [{match: "^ATDELINK$", kind: conversion, category: interconnector}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind       | category       | location | name     |
      | R1     | ATDELINK   | conversion | interconnector | AT~DE    | ATDELINK |
    And the section "User config defaults applied" of "decisions.md" contains "row 0 of `objects: technologies` gives kind, category" 2 times
    And the file "decisions.md" does not contain "kind AggregateTransportTechnology"

  Scenario: Location defaults to the region, once for each region
    Given the otoole set "REGION" holds "R1 R2"
    And the otoole set "FUEL" holds "ATE1"
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/fuel.parquet" has the rows:
      | region | fuel | carrier | location | name    |
      | R1     | ATE1 |         | R1       | R1/ATE1 |
      | R2     | ATE1 |         | R2       | R2/ATE1 |
    And the file "decisions.md" contains "location R1: a fuel takes the location of its region"

  Scenario: A member that a parameter names in one region is reported in that region alone
    The annotation table holds one row for each region and each member, and a model of many
    regions states nothing at all about nearly every pair of them. A report of each such pair
    buries the rest, so only the pairs that a parameter names reach `decisions.md`.
    Given the otoole set "REGION" holds "R1 R2"
    And the otoole set "TECHNOLOGY" holds "WIND"
    And the otoole parameter "TotalAnnualMaxCapacity" keyed by "REGION TECHNOLOGY YEAR" with default -1 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | WIND       | 2030 | 50    |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind | category | location | name    |
      | R1     | WIND       |      |          | R1       | R1/WIND |
      | R2     | WIND       |      |          | R2       | R2/WIND |
    And the log contains "no kind fits 1 technology(ies) in their region, so each keeps an empty kind: R1/WIND"
    And the file "decisions.md" contains "R1/WIND"
    And the file "decisions.md" does not contain "R2/WIND"

  Scenario: A row that cannot fill its location is reported for each member it matches
    A row whose location template names a group that its own match does not capture gives no
    location. The pair reaches no parameter of the model, and the user wrote the row, so the
    report names it anyway and the user reads what their own row did.
    Given the otoole set "REGION" holds "R1 R2"
    And the otoole set "FUEL" holds "E1"
    And the otoole parameter "SpecifiedAnnualDemand" keyed by "REGION FUEL YEAR" with default 0 has the rows:
      | REGION | FUEL | YEAR | VALUE |
      | R1     | E1   | 2030 | 100   |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                 |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})?E1$", location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "captures no country for E1"
    And the file "decisions.md" contains "R2/E1"

  Scenario: A technology that no kind fits keeps an empty kind
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "IDLE"
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind | category | location | name |
      | R1     | IDLE       |      |          | R1       | IDLE |
    And the log contains "no kind fits"
    And the log contains "IDLE"
    And the section "Fields not mapped" of "decisions.md" contains "no kind fits its rows in input_activity_ratio" 1 times

  Scenario Outline: An `objects:` row that <fault> stops the run
    Given the otoole set "REGION" holds "R1"
    And a file "user_mappings.yaml" containing the lines:
      | line       |
      | <mappings> |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 1
    And the log contains "<field>"
    And the log contains "<message>"

    Examples:
      | fault                                                         | mappings                                                                              | field                       | message                                                                    |
      | gives a location that names a group the pattern does not hold | osemosys: {objects: {fuels: [{match: "^ATE1$", location: "{country}"}]}}              | objects.fuels.0             | the location {country} names country, which match does not capture         |
      | gives a location with an empty field                          | osemosys: {objects: {fuels: [{match: "^ATE1$", location: "{}"}]}}                     | objects.fuels.0             | the location '{}' holds an empty {}; name a group of match or region in it |
      | has a match that is not a regular expression                  | osemosys: {objects: {fuels: [{match: "^(AT$", carrier: electricity}]}}                | objects.fuels.0             | is not a regular expression                                                |
      | gives an annotation that its part does not hold               | osemosys: {objects: {fuels: [{match: "^ATE1$", kind: AggregateTransportTechnology}]}} | osemosys.objects            | row 0 of `objects: fuels` gives kind, which a fuels row does not hold      |
      | gives a technology an OSeMOSYS-style kind                     | osemosys: {objects: {technologies: [{match: "^ATGAS$", kind: generator}]}}            | objects.technologies.0.kind | generator                                                                  |

  Scenario: A location whose group captures nothing for a member stays empty and is reported
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "E1 ATE1"
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                     |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})?E1$", location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/fuel.parquet" has the rows:
      | region | fuel | carrier | location | name |
      | R1     | E1   |         |          | E1   |
      | R1     | ATE1 |         | AT       | ATE1 |
    And the log contains "1 member(s) match an `objects:` row whose location captures nothing for them, so each keeps an empty location: R1/E1"
    And the section "Fields not mapped" of "decisions.md" contains "row 0 of `objects: fuels` gives the location {country}, but its match captures no country for E1, so location stays empty" 1 times

  Scenario: A fuel location that no row gives does not count for the kind
    Given the otoole set "REGION" holds "R1"
    And the otoole set "FUEL" holds "ATNG ATE1 HYD ELC"
    And the otoole set "TECHNOLOGY" holds "ATELY ATCONV"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATELY      | ATNG | 1                 | 2030 | 1     |
      | R1     | ATCONV     | ATE1 | 1                 | 2030 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATELY      | HYD  | 1                 | 2030 | 0.7   |
      | R1     | ATCONV     | ELC  | 1                 | 2030 | 0.9   |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                                                                                                                                         |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})NG$", carrier: natural-gas, location: "{country}"}, {match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}, {match: "^ELC$", carrier: electricity}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind       | category | location | name   |
      | R1     | ATELY      | conversion |          | AT       | ATELY  |
      | R1     | ATCONV     | conversion |          | AT       | ATCONV |

  Scenario: A mode name that is a digit but not a decimal number does not stop the run
    Given the otoole set "REGION" holds "R1"
    And the otoole set "MODE_OF_OPERATION" holds "²"
    And the otoole set "FUEL" holds "ATE1 DEE1"
    And the otoole set "TECHNOLOGY" holds "ATDELINK"
    And the otoole parameter "InputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | ATE1 | ²                 | 2030 | 1     |
    And the otoole parameter "OutputActivityRatio" keyed by "REGION TECHNOLOGY FUEL MODE_OF_OPERATION YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | FUEL | MODE_OF_OPERATION | YEAR | VALUE |
      | R1     | ATDELINK   | DEE1 | ²                 | 2030 | 0.95  |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                                                   |
      | osemosys: {objects: {fuels: [{match: "^(?P<country>[A-Z]{2})E1$", carrier: electricity, location: "{country}"}]}} |
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind                         | category | location | name     |
      | R1     | ATDELINK   | AggregateTransportTechnology |          | AT~DE    | ATDELINK |

  Scenario: A member that two regions hold is named after its region in every table
    The canonical stage names each member once, over every region of the model, before a scope
    filters any row. So each step that reads the annotations gives a member the same name.
    Given the otoole set "REGION" holds "R1 R2"
    And the otoole set "TECHNOLOGY" holds "GAS"
    When I stage the otoole model into "canonical"
    Then the pipeline exit code is 0
    And the canonical table "canonical/annotations/technology.parquet" has the rows:
      | region | technology | kind | category | location | name |
      | R1     | GAS        |      |          | R1       | R1/GAS |
      | R2     | GAS        |      |          | R2       | R2/GAS |
