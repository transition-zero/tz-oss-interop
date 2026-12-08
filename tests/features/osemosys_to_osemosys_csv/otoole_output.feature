@slow @fork_unsafe
Feature: emit_osemosys_csv writes an otoole CSV model from the canonical OSeMOSYS stage
  The canonical stage holds the OSeMOSYS name, the column order and the default of each
  parameter, so one sink turns that stage back into an otoole model. It writes one CSV file for
  each set under its OSeMOSYS name, one for each parameter under its OSeMOSYS name, one for each
  extension table under its raw name, the otoole config YAML that declares them, and the
  mappings file that states the units of the values.

  A step builds the destination canonical tables and turns each `default_from` into a number
  first, so the sink makes no decision. Two pipelines need no Sienna side:
  `osemosys-csv-to-osemosys-csv` reads an otoole model and writes it again, and
  `tz-osemosys-to-osemosys-csv` reads a TZ-format model and writes an otoole model.

  Background:
    Given an otoole model
    And a file "user_mappings.yaml" containing "osemosys: {}"

  Scenario: translate offers the otoole CSV format under a name that states the shape
    The destination framework value says which of the three shapes that otoole reads and
    writes a pipeline writes, so a reader of the menu can tell the CSV directory from the TZ
    JSON document.
    When I start translate from the source framework "osemosys-csv"
    Then the select prompt "Destination framework?" offered exactly "osemosys-canonical, osemosys-csv, sienna"

  Scenario: the scaffolded example goes out as an otoole model and stages again unchanged
    The repository holds no otoole dependency, so the written model is proved by reading it
    back. The second staging reads the config, the CSV files and the mappings file that the
    sink wrote, and every canonical table equals the one that the first staging built.
    Given I have scaffolded the osemosys example at "my-model"
    And I cd into "my-model"
    When I run the pipeline "osemosys-csv-to-canonical" with overrides "sink[0].output_dir=staged-in" with user mappings "inputs/osemosys_mappings.yaml"
    And I run the pipeline "osemosys-csv-to-osemosys-csv" with overrides "sink[0].wants_every_parameter=true" with user mappings "inputs/osemosys_mappings.yaml"
    And I run the pipeline "osemosys-csv-to-canonical" with overrides "source.config_path=outputs/model/config.yaml source.csv_dir=outputs/model/csv sink[0].output_dir=staged-out" with user mappings "outputs/osemosys_mappings.yaml"
    Then the pipeline exit code is 0
    And the canonical stage "staged-out" holds the same tables as "staged-in"

  Scenario: the written config states the type, the indices, the dtype and the default
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "CapitalCost" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2030 | 689.84 |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares the parameter "CapitalCost" indexed by "REGION TECHNOLOGY YEAR" with default 0
    And the otoole config "outputs/model/config.yaml" declares the set "TECHNOLOGY"
    And the otoole CSV file "outputs/model/csv/CapitalCost.csv" has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | 2030 | 689.84 |
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE |
      | GAS   |

  Scenario: a parameter that the model states no value of writes its header and its default
    GNU MathProg needs a value for each parameter that its model file declares and gives no
    default of its own, so a model that leaves one out does not run. The written model holds a
    file of every parameter of the set that the run asks for, and the file of a parameter that
    no row fills states its header alone.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapacityFactor.csv" holds no row
    And the otoole config "outputs/model/config.yaml" declares the parameter "CapacityFactor" indexed by "REGION TECHNOLOGY TIMESLICE YEAR" with default 1

  Scenario: a parameter name of more than 31 characters states a short name
    otoole refuses a configuration that names a parameter in more than 31 characters and
    states no short name of its own, and it refuses a name that holds a digit. A short name
    is built of whole words: the last word of the name, after as many of its first words as
    fit. Two parameters of one family keep the words that tell them apart.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" shortens the parameter "TotalTechnologyAnnualActivityLowerLimit" to "TotalTechnologyAnnualLowerLimit"
    And the otoole config "outputs/model/config.yaml" shortens the parameter "TotalTechnologyAnnualActivityUpperLimit" to "TotalTechnologyAnnualUpperLimit"

  Scenario: a set name of more than 31 characters states a short name
    otoole reads its name length rule over a set as well as over a parameter, so a custom set
    of a longer name needs a short name of its own. A model that states none does not load.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "YEAR" holds "2030"
    And the otoole set "AdditionalTechnologyGroupingMembers" holds "GAS"
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" shortens the set "AdditionalTechnologyGroupingMembers" to "AdditionalTechnologyMembers"

  Scenario: the short name of an extension table holds no digit and stands apart from the rest
    An extension table carries a publisher's own name, which can hold a digit and can hold no
    word boundary at all. A short name built of such a name must still hold no digit, must
    hold at least one letter, and must stand apart from every other name of the configuration.
    Three names of one word take one short name between them, so the second and the third each
    grow a tail of the letters of the alphabet.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "averyveryverylongsinglewordtablenameone" keyed by "REGION YEAR" with default 0 has the rows:
      | REGION | YEAR | VALUE |
      | R1     | 2030 | 11    |
    And the otoole parameter "averyveryverylongsinglewordtablenametwo" keyed by "REGION YEAR" with default 0 has the rows:
      | REGION | YEAR | VALUE |
      | R1     | 2030 | 22    |
    And the otoole parameter "averyveryverylongsinglewordtablenamesix" keyed by "REGION YEAR" with default 0 has the rows:
      | REGION | YEAR | VALUE |
      | R1     | 2030 | 66    |
    And the otoole parameter "TotalAnnualMaxCapacity2030InvestmentLimit" keyed by "REGION YEAR" with default 0 has the rows:
      | REGION | YEAR | VALUE |
      | R1     | 2030 | 33    |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" shortens the parameter "TotalAnnualMaxCapacity2030InvestmentLimit" to "TotalAnnualMaxCapacityLimit"
    And the otoole config "outputs/model/config.yaml" shortens the parameter "averyveryverylongsinglewordtablenameone" to "averyveryverylongsinglewordtabl"
    And the otoole config "outputs/model/config.yaml" shortens the parameter "averyveryverylongsinglewordtablenamesix" to "averyveryverylongsinglewordtabA"
    And the otoole config "outputs/model/config.yaml" shortens the parameter "averyveryverylongsinglewordtablenametwo" to "averyveryverylongsinglewordtabB"

  Scenario: an extension table comes out under its raw name with its own columns
    Given the otoole set "REGION" holds "R1"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "YearlyPeakXX" keyed by "REGION YEAR" with default 0 has the rows:
      | REGION | YEAR | VALUE |
      | R1     | 2030 | 10.19 |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares the parameter "YearlyPeakXX" indexed by "REGION YEAR" with default 0
    And the otoole CSV file "outputs/model/csv/YearlyPeakXX.csv" has the rows:
      | REGION | YEAR | VALUE |
      | R1     | 2030 | 10.19 |

  Scenario: an extension table that takes the name of a canonical table is left out
    One otoole model holds one file and one declaration of one name. A `parameters:` row that
    reads the capital cost from another raw table leaves the raw `CapitalCost` table behind as
    an extension of that name, so writing both would state the raw table under the name of the
    canonical one. The canonical table keeps the name and the extension goes out with a report.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "InvestmentCost" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 700   |
    And the otoole parameter "CapitalCost" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 900   |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                        |
      | osemosys: {parameters: [{source: InvestmentCost, canonical: capital_cost}]} |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapitalCost.csv" has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 700   |
    And the log contains "extension table(s) take the name of a canonical table"

  Scenario: an extension table that the name of an empty canonical set takes is left out
    A parameter of the written model keys by its sets, so a set that this model holds no member
    of still writes a file of its own name. An extension table of that name would overwrite the
    set file on a filesystem that reads two names of one spelling as one file.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "emission" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 700   |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/EMISSION.csv" holds no row
    And the log contains "extension table(s) take the name of a canonical table"
    And the file "decisions.md" contains "a set of the written model"

  Scenario: an extension table that the name of the generated second region set takes is left out
    The leg writes the set of the second region beside the canonical tables of the stage, so an
    extension table of that name would overwrite the set file.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "_REGION" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 700   |
    When I write the otoole model back out to "outputs/model" asking for every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/_REGION.csv" has the rows:
      | VALUE |
      | R1    |
    And the log contains "extension table(s) take the name of a canonical table"
    And the file "decisions.md" contains "a set of the written model"

  Scenario: an extension table of two regions declares the second region set in the default run
    otoole refuses a model that names an index its configuration does not declare as a set.
    The default run writes every extension table, so an extension of two regions needs the
    `_REGION` set declared and written, although no core parameter of that run keys by one.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "RouteCapacity" keyed by "REGION _REGION YEAR" with default 0 has the rows:
      | REGION | _REGION | YEAR | VALUE |
      | R1     | R1      | 2030 | 5     |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares the set "_REGION"
    And the otoole CSV file "outputs/model/csv/_REGION.csv" has the rows:
      | VALUE |
      | R1    |

  Scenario: an extension table that a canonical name takes declares no set of its own
    An extension table that the model leaves out states no symbol of the datafile, so the sets
    of its own columns reach no declaration. GNU MathProg refuses a datafile that names a
    symbol the model does not declare, and it refuses a declared set that no table fills just
    as surely.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole set "REGIONGROUP" holds "EU"
    And the otoole parameter "InvestmentCost" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 700   |
    And the otoole parameter "CapitalCost" keyed by "REGIONGROUP YEAR" with default 0 has the rows:
      | REGIONGROUP | YEAR | VALUE |
      | EU          | 2030 | 900   |
    And a file "user_mappings.yaml" containing the lines:
      | line                                                                        |
      | osemosys: {parameters: [{source: InvestmentCost, canonical: capital_cost}]} |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares nothing called "REGIONGROUP"
    And the log contains "extension table(s) take the name of a canonical table"
    And the file "decisions.md" contains "the extension table takes the name of the canonical table"

  Scenario: the default run declares no parameter whose default the model file states itself
    The OSeMOSYS model file declares `DiscountRateIdv` with a default that it reads from
    `DiscountRate` at each key. otoole writes one default for each parameter that it writes,
    and GNU MathProg refuses a datafile that states a second default for such a parameter. So
    the default run leaves the parameter out and says how many rows it leaves with it. A reader
    of the written model then reads the default of the model file.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole parameter "DiscountRate" keyed by "REGION" with default 0.07 has the rows:
      | REGION | VALUE |
      | R1     | 0.07  |
    And the otoole parameter "DiscountRateIdv" keyed by "REGION TECHNOLOGY" with no default has the rows:
      | REGION | TECHNOLOGY | VALUE |
      | R1     | GAS        | 0.09  |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares nothing called "DiscountRateIdv"
    And the file "outputs/model/csv/DiscountRateIdv.csv" does not exist
    And the log contains "take their default from another parameter"
    And the file "decisions.md" contains "the parameter takes its default from another parameter"
    And the file "decisions.md" contains "takes this default from DiscountRate"
    And the file "decisions.md" contains "`osemosys.parameter.DiscountRateIdv.default` = 0.07"

  Scenario: a run that asks for every parameter declares it with the number that the step resolved
    A reader that is not GNU MathProg takes a default of its own for such a parameter, so the
    whole parameter set carries it with the number that `DiscountRate` defaults to.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole parameter "DiscountRate" keyed by "REGION" with default 0.07 has the rows:
      | REGION | VALUE |
      | R1     | 0.07  |
    And the otoole parameter "DiscountRateIdv" keyed by "REGION TECHNOLOGY" with no default has the rows:
      | REGION | TECHNOLOGY | VALUE |
      | R1     | GAS        | 0.09  |
    When I write the otoole model back out to "outputs/model" asking for every parameter
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares the parameter "DiscountRateIdv" indexed by "REGION TECHNOLOGY" with default 0.07
    And the otoole CSV file "outputs/model/csv/DiscountRateIdv.csv" has 1 rows

  Scenario: a default that comes from a parameter which states a value of its own is reported
    The canonical model reads the default of `DiscountRateIdv` at one key as the value of
    `DiscountRate` at that key, and an otoole config states one number for a default. So a
    `DiscountRate` table of its own rows states a default that one number cannot hold, and
    the step says what the written model states instead.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole parameter "DiscountRate" keyed by "REGION" with default 0.05 has the rows:
      | REGION | VALUE |
      | R1     | 0.10  |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "states a value of its own for at least one key"
    And the log contains "take their default from a parameter that states a value of its own"

  Scenario: a parameter that OSeMOSYS v1.0.1 does not declare is left out, and the log names it
    GNU MathProg refuses a datafile that sets a parameter that its model file does not declare,
    so the written model holds the core parameter set unless the run asks for the rest.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "STORAGE" holds "BATTERY"
    And the otoole parameter "StorageBalanceDay" keyed by "REGION STORAGE" with default 0 has the rows:
      | REGION | STORAGE | VALUE |
      | R1     | BATTERY | 1     |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the file "outputs/model/csv/StorageBalanceDay.csv" does not exist
    And the log contains "StorageBalanceDay"
    And the log contains "tz-osemosys v0.4.1"

  Scenario: a run that asks for every parameter writes the one that OSeMOSYS v1.0.1 lacks
    Given the otoole set "REGION" holds "R1"
    And the otoole set "STORAGE" holds "BATTERY"
    And the otoole parameter "StorageBalanceDay" keyed by "REGION STORAGE" with default 0 has the rows:
      | REGION | STORAGE | VALUE |
      | R1     | BATTERY | 1     |
    When I write the otoole model back out to "outputs/model" asking for every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/StorageBalanceDay.csv" has the rows:
      | REGION | STORAGE | VALUE |
      | R1     | BATTERY | 1     |

  Scenario: the sink writes the mappings file that states the units of the values
    A second run over the written model needs the units of its values, so the sink writes them
    beside the model.
    Given a file "user_mappings.yaml" containing "osemosys: {units: {capacity: GW, energy: PJ}}"
    And the otoole set "REGION" holds "R1"
    And the otoole set "TECHNOLOGY" holds "GAS"
    And the otoole set "YEAR" holds "2030"
    And the otoole parameter "CapitalCost" keyed by "REGION TECHNOLOGY YEAR" with default 0 has the rows:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2030 | 1.1   |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the file "outputs/osemosys_mappings.yaml" contains "capacity: GW"
    And the file "outputs/osemosys_mappings.yaml" contains "energy: PJ"

  Scenario: a TZ-format model comes out as an otoole model
    Given a TZ-format model
    And the TZ-format model has the regions "R1"
    And the TZ-format model has the years "2030"
    And the TZ-format technology "gas-combined-cycle" has the field "capex" set to {"is_composed": true, "data": {"R1": {"2030": 1040.0}}}
    When I write the TZ-format model out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares the parameter "CapitalCost" indexed by "REGION TECHNOLOGY YEAR" with default 1e-05
    And the otoole CSV file "outputs/model/csv/CapitalCost.csv" has the rows:
      | REGION | TECHNOLOGY         | YEAR | VALUE |
      | R1     | gas-combined-cycle | 2030 | 1040  |
    And the otoole CSV file "outputs/model/csv/TECHNOLOGY.csv" has the rows:
      | VALUE              |
      | gas-combined-cycle |

  Scenario: a model whose only parameter the run leaves out still declares its core sets
    A set reaches the written model where a parameter that the run asks for could key by it,
    and not where this model happens to fill it. `REGION` and `STORAGE` are both sets of
    OSeMOSYS v1.0.1, so a model whose one parameter comes from tz-osemosys keeps them, and
    `REGIONGROUP`, which no core parameter keys by, still goes out.
    Given the otoole set "REGION" holds "R1"
    And the otoole set "STORAGE" holds "DAM"
    And the otoole parameter "StorageBalanceDay" keyed by "REGION STORAGE" with default 0 has the rows:
      | REGION | STORAGE | VALUE |
      | R1     | DAM     | 1     |
    When I write the otoole model back out to "outputs/model"
    Then the pipeline exit code is 0
    And the file "outputs/model/csv/REGION.csv" exists
    And the file "outputs/model/csv/STORAGE.csv" exists
    And the file "outputs/model/csv/REGIONGROUP.csv" does not exist
    And the file "outputs/model/csv/StorageBalanceDay.csv" does not exist
