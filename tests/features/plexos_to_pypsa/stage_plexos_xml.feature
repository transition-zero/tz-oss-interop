@slow @fork_unsafe
Feature: stage_plexos_xml source stages a PLEXOS model into per-class Parquet partitions
  The stage_plexos_xml source reads a PLEXOS input XML from disk and writes each
  PLEXOS class's objects as a Parquet file under the source-owned staging
  directory, at topology/<class>.parquet with the PLEXOS class name kept
  verbatim.

  This smoke scenario wires the PlexosModelBuilder, the stage_plexos_xml source,
  and the plexos_to_pypsa scaffolding together: it builds a tiny model, runs
  translate over a stage pipeline, and checks the staged partitions.

  Scenario: stage_plexos_xml writes one Parquet partition per PLEXOS class
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 30000
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=500, VO&M Charge=45"
    And the model is saved as "inputs/model.xml"
    And a step plugin "record_manifest" that lists the staging directory contents to a file
    And a project-local pipeline "plexos-stage-test" using stage_plexos_xml, record_manifest, and emit_json
    When I run stage translate against "inputs/model.xml" pipeline "plexos-stage-test" step out "outputs/manifest.txt" sink output "outputs/system.json"
    Then the file "outputs/system.json" exists
    And the manifest "outputs/manifest.txt" lists "topology/Region.parquet"
    And the manifest "outputs/manifest.txt" lists "topology/Node.parquet"
    And the manifest "outputs/manifest.txt" lists "topology/Generator.parquet"
    And the manifest "outputs/manifest.txt" lists "topology/Fuel.parquet"

  Scenario: staged memberships resolve object relationships by name
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=500, VO&M Charge=45"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/model.xml" through "plexos-resolve" dumping table "memberships" to "outputs/memberships.json" with system output "outputs/system.json"
    Then the file "outputs/memberships.json" exists
    And the membership dump "outputs/memberships.json" links "Grid_Node" to "Grid" in collection "Region"
    And the membership dump "outputs/memberships.json" links "GasPlant" to "Grid_Node" in collection "Nodes"
    And the membership dump "outputs/memberships.json" links "GasPlant" to "Natural Gas" in collection "Fuels"

  Scenario: staged properties resolve object property values by name
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 30000
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=500, VO&M Charge=45"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/model.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the file "outputs/properties.json" exists
    And the property dump "outputs/properties.json" has "Grid_Node" "Load" = 30000
    And the property dump "outputs/properties.json" has "GasPlant" "Max Capacity" = 500
    And the property dump "outputs/properties.json" has "GasPlant" "VO&M Charge" = 45

  Scenario: a banded property stages one row per band, each naming its band
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "GasPlant" with "node=Grid_Node, fuel=Natural Gas, Max Capacity=500"
    And the model contains "Heat Rate" 10500 in band 1 for generator "GasPlant"
    And the model contains "Heat Rate" 9200 in band 2 for generator "GasPlant"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/model.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "GasPlant" "Heat Rate" = 10500 in band 1
    And the property dump "outputs/properties.json" has "GasPlant" "Heat Rate" = 9200 in band 2

  Scenario: scenario overrides resolve to the highest Read Order for the selected model
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 30000
    And the model contains scenario "Low" with read order 10
    And the model contains scenario "High" with read order 20
    And the model contains load "Grid_Node" with peak 40000 in scenario "Low"
    And the model contains load "Grid_Node" with peak 50000 in scenario "High"
    And the model contains model "Base" with scenarios "Low, High"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "resolve-base" that stages plexos for model "Base" and dumps a table
    When I stage "inputs/model.xml" through "resolve-base" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the file "outputs/properties.json" exists
    And the resolved property "outputs/properties.json" for "Grid_Node" "Load" is 50000

  Scenario: model selection restricts which scenario overrides are active
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 30000
    And the model contains scenario "Low" with read order 10
    And the model contains scenario "High" with read order 20
    And the model contains load "Grid_Node" with peak 40000 in scenario "Low"
    And the model contains load "Grid_Node" with peak 50000 in scenario "High"
    And the model contains model "OnlyLow" with scenarios "Low"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "resolve-onlylow" that stages plexos for model "OnlyLow" and dumps a table
    When I stage "inputs/model.xml" through "resolve-onlylow" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the file "outputs/properties.json" exists
    And the resolved property "outputs/properties.json" for "Grid_Node" "Load" is 40000

  Scenario: an active scenario with no Read Order still overrides the base value
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains scenario "Adjusted"
    And the model contains load "Grid_Node" with peak 40000 in scenario "Adjusted"
    And the model contains load "Grid_Node" with peak 30000
    And the model contains model "Base" with scenarios "Adjusted"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "resolve-base" that stages plexos for model "Base" and dumps a table
    When I stage "inputs/model.xml" through "resolve-base" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the resolved property "outputs/properties.json" for "Grid_Node" "Load" is 40000

  Scenario: a value tagged to several scenarios is read when any one of them is active
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 30000
    And the model contains scenario "High" with read order 20
    And the model contains scenario "Unused" with read order 30
    And the model contains load "Grid_Node" with peak 50000 in scenarios "High, Unused"
    And the model contains model "Base" with scenarios "High"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "resolve-base" that stages plexos for model "Base" and dumps a table
    When I stage "inputs/model.xml" through "resolve-base" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the resolved property "outputs/properties.json" for "Grid_Node" "Load" is 50000

  Scenario: a membership pointing at an undefined object is dropped and reported
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 30000
    And the export omits the Region object "Grid"
    And the model is saved as "inputs/dangling.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/dangling.xml" through "plexos-resolve" dumping table "memberships" to "outputs/memberships.json" with system output "outputs/system.json"
    Then the membership dump "outputs/memberships.json" mentions no object "Grid"
    And the membership dump "outputs/memberships.json" links "System" to "Grid_Node" in collection "Nodes"
    And the file "validation-report.md" contains "| WARNING | t_membership |"
    And the file "validation-report.md" contains "is not defined in t_object; the row is dropped"
    And the file "validation-report.md" contains "stage_plexos_xml"

  Scenario: a record that states a subset of its fields is left out, not the model
    A filtered or hand-edited export can hold a record that nothing can resolve, and the
    rest of the model still stages.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 100
    And the export states a membership of its id alone
    And the model is saved as "inputs/partial.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/partial.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "Grid_Node" "Load" = 100
    And the file "validation-report.md" contains "| WARNING | t_membership |"
    And the file "validation-report.md" contains "the record states no"
    And the log contains "state too few fields for a later step to resolve them"

  Scenario: a unit record that states no unit id is left out, not the model
    The units reader keys each unit on its id, so a record without one would stop the run.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 100
    And the model states "Load" in "MW"
    And the export omits the unit id of each unit record
    And the model is saved as "inputs/no_unit_id.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/no_unit_id.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "Grid_Node" "Load" = 100
    And the file "validation-report.md" contains "| WARNING | t_unit |"
    And the log contains "state too few fields for a later step to resolve them"

  Scenario: a value whose own tag states too few fields is left out, not read as a base value
    A tag names the Scenario its value belongs to. A value that kept such a tag would read
    as a value of the base model and win over the base value the model states.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 100
    And the model contains load "Grid_Node" with peak 900 in scenario "High"
    And the export omits the object of each tag of scenario "High"
    And the model is saved as "inputs/untagged.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/untagged.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "Grid_Node" "Load" = 100
    And the file "validation-report.md" contains "states too few fields to name the Scenario"
    And the log contains "carry a tag that names neither a Scenario nor a Data File"

  Scenario: a value whose tag names a Scenario the export leaves out is left out
    A tag that states every field still names no Scenario when the export holds no object of
    that id, and the value it tags would then win over the base value.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains load "Grid_Node" with peak 100
    And the model contains load "Grid_Node" with peak 900 in scenario "High"
    And the export omits the Scenario object "High"
    And the model is saved as "inputs/dangling-scenario.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/dangling-scenario.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "Grid_Node" "Load" = 100
    And the log contains "name an object that the export does not hold"

  Scenario: a demand whose tag names a Data File the export leaves out is left out
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the export omits the Data File object "LoadProfile"
    And the model is saved as "inputs/dangling-data-file.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/dangling-data-file.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has no "Grid_Node" "Load"
    And the log contains "name an object that the export does not hold"

  Scenario: a demand whose data file states no Filename is left out, not read as its placeholder
    The number the XML states beside a file reference is a placeholder, so a Data File that
    names no file leaves the demand out rather than writing that number.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the export omits the filename text of data file "LoadProfile"
    And the model is saved as "inputs/dangling.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/dangling.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has "Grid_Node" "Load" = 30000
    And the property dump "outputs/properties.json" has data file "<no Filename> LoadProfile" for "Grid_Node" "Load"
    And the file "validation-report.md" contains "is not defined in t_text; the row is dropped"
    And the file "validation-report.md" contains "the Data File states no Filename"

  Scenario: a demand whose data file states no Filename reaches the network as no demand
    The number beside the reference is a placeholder, so the load states no demand at all
    rather than a static 30000 MW that the model never meant.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the export omits the filename text of data file "LoadProfile"
    And the model is saved as "inputs/dangling.xml"
    When I run translate against "inputs/dangling.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no loads
    And the file "validation-report.md" contains "the Data File states no Filename"

  Scenario: a file whose path is the name of another Data File still states its own values
    The name of a Data File that states no Filename stands in for the file it never named,
    and that stand-in is no path, so a real file of that same name keeps its own values.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "demand.csv" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "demand.csv"
    And the export omits the filename text of data file "demand.csv"
    And the model contains data file "WindTrace" at "demand.csv" with hourly values "10, 20, 30"
    And the model contains generator "WindFarm" with "node=Grid_Node, category=Wind, Max Capacity=100, Rating=file:WindTrace"
    And the model is saved as "inputs/collision.xml"
    When I run translate against "inputs/collision.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "WindFarm" has a p_max_pu time series 0.1 0.2 0.3
    And the PyPSA network "outputs/network.nc" has no loads
    And the file "validation-report.md" contains "the Data File states no Filename"

  Scenario: a load share of a variable whose data file states no Filename is left out
    A Variable reads its CSV through a Data File, so a Data File that names no file must
    leave the share out rather than writing the share itself as MW.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains variable "LoadShape" profiling data file "LoadProfile"
    And the model contains load "Grid_Node" with share 0.4 of variable "LoadShape"
    And the export omits the filename text of data file "LoadProfile"
    And the model is saved as "inputs/dangling-variable.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/dangling-variable.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has data file "<no Filename> LoadProfile" for "Grid_Node" "Load"
    And the file "validation-report.md" contains "the Data File states no Filename"

  Scenario: a load share of a variable that names no file reaches the network as no demand
    The share is a share of a profile, so a Variable that reads no file leaves the load with
    no demand at all rather than a static 0.4 MW.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains variable "LoadShape" profiling data file "LoadProfile"
    And the model contains load "Grid_Node" with share 0.4 of variable "LoadShape"
    And the export omits the filename text of data file "LoadProfile"
    And the model is saved as "inputs/dangling-variable.xml"
    When I run translate against "inputs/dangling-variable.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has no loads
    And the file "validation-report.md" contains "the Data File states no Filename"

  Scenario: a data file that states no Filename reads no file of the object's own name
    The name of a Data File object can also name a file beside the XML, and that file states
    the values of another reference, so the source reads no file for such a Data File.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "demand.csv" at "demand.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "demand.csv"
    And the export omits the filename text of data file "demand.csv"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" load "Grid_Node" has no p_set time series
    And the file "validation-report.md" contains "the Data File states no Filename"

  Scenario: a Data File the package omits leaves out one profile, not the translation
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model names data file "WindTrace" at "Traces\wind\WF1.csv" but the package omits it
    And the model contains generator "WindFarm" with "node=Grid_Node, category=Wind, Max Capacity=100, Rating=file:WindTrace"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 100
    And the log contains "Data File(s) named by the model gave the source no row"
    And the log contains "Traces/wind/WF1.csv"
    And the log contains "the source looked in"
    And the file "validation-report.md" contains "read no file there"
    And the file "validation-report.md" contains "Generator WindFarm Rating"

  Scenario: an absolute Filename is read by its last element, beside the XML
    A model exported on one machine states a path that the reader's machine does not hold,
    so the file name alone is the only reading that can find the file.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "LoadProfile.csv" with hourly values "100, 200, 300"
    And the export states data file "LoadProfile" at the absolute path "C:\Model\LoadProfile.csv"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 100
    And the log contains "each one is read by its file name beside the XML"

  Scenario: a timeslice-banded variable profile is neither a file nor a dangling reference
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains variable "GenericTLAF" with timeslice pattern "M12, H1-7, H23-24"
    And the model contains generator "DeratedPlant" with "node=Grid_Node, category=Solar, Max Capacity=100, Rating=variable:GenericTLAF:0.98"
    And the model is saved as "inputs/timeslice.xml"
    And a step plugin "dump_table" that writes a source_topology table to JSON
    And a project-local pipeline "plexos-resolve" that stages plexos and dumps a table
    When I stage "inputs/timeslice.xml" through "plexos-resolve" dumping table "properties" to "outputs/properties.json" with system output "outputs/system.json"
    Then the property dump "outputs/properties.json" has no data file for "DeratedPlant" "Rating"
    And the file "validation-report.md" does not contain "is not defined in t_text"

  Scenario: a data-file-backed property stages as a time series
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "CSVFiles\LoadProfile.csv" with hourly values "100, 200, 300"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the file "outputs/load_ts.json" exists
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 100
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 2 is 200
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 3 is 300

  Scenario: a file with one column per intra-day period stages at that period's resolution
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "Traces\demand\Grid.csv" with 4 period columns per day over 2 days "10, 20, 30, 40, 50, 60, 70, 80"
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 10
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 2 is 20
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 5 is 50
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 8 is 80
    And the load time series "outputs/load_ts.json" for "Grid_Node" has snapshot 1 at "2026-01-01 00:00:00"
    And the load time series "outputs/load_ts.json" for "Grid_Node" has snapshot 2 at "2026-01-01 06:00:00"
    And the load time series "outputs/load_ts.json" for "Grid_Node" has snapshot 5 at "2026-01-02 00:00:00"

  Scenario: forty-eight period columns stage on the half hour
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "Traces\demand\Grid.csv" with 48 period columns per day over 1 days counting from 1
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" has snapshot 2 at "2026-01-01 00:30:00"
    And the load time series "outputs/load_ts.json" for "Grid_Node" has snapshot 48 at "2026-01-01 23:30:00"
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 48 is 48

  Scenario: a column that only turns fractional late in the file still reads as a number
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "Traces\demand\Grid.csv" with 2 period columns, whole numbers for 150 days then 13.5
    And the model contains load "Grid_Node" with peak 30000 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 1
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 301 is 13.5

  Scenario: a file with one value per day in a column it names itself stages daily
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Inflow" at "Traces\hydro\Inflow.csv" with daily column "Inflows" values "5, 6, 7"
    And the model contains load "Grid_Node" with peak 30000 from data file "Inflow"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 5
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 3 is 7
    And the load time series "outputs/load_ts.json" for "Grid_Node" has snapshot 2 at "2026-01-02 00:00:00"

  Scenario: a data file header reads without letter case
    PLEXOS reads the header of a data file without letter case, so a file headed in capitals
    stages as one headed in the usual spelling.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "LoadProfile" at "Traces/load.csv" with rows:
      | YEAR | MONTH | DAY | PERIOD | VALUE |
      | 2026 | 1     | 1   | 1      | 10    |
      | 2026 | 1     | 1   | 2      | 20    |
    And the model contains load "Grid_Node" with peak 20 from data file "LoadProfile"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 10
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 2 is 20

  Scenario: a value read through a Variable matches the rows of the file that name the Variable
    A data file that a Variable profiles names each row after the Variable, and not after the
    object that reads a share of it.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Shared" at "Var_Profiles.csv" with rows:
      | NAME      | YEAR | MONTH | DAY | PERIOD | VALUE |
      | Profile_A | 2026 | 1     | 1   | 1      | 10    |
      | Profile_A | 2026 | 1     | 1   | 2      | 20    |
      | Profile_B | 2026 | 1     | 1   | 1      | 99    |
    And the model contains variable "Profile_A" profiling data file "Shared"
    And the model contains load "Grid_Node" with share 2 of variable "Profile_A"
    And the model is saved as "inputs/model.xml"
    And a step plugin "dump_time_series" that writes a source_time_series frame to JSON
    And a project-local pipeline "resolve-ts" that stages plexos and dumps a time series
    When I stage "inputs/model.xml" through "resolve-ts" dumping series "Node"/"Load" to "outputs/load_ts.json" with system output "outputs/system.json"
    Then the load time series "outputs/load_ts.json" for "Grid_Node" at hour 1 is 20
    And the load time series "outputs/load_ts.json" for "Grid_Node" at hour 2 is 40

  Scenario: a sampled file whose rows name nothing that reads it does not stop the run
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains data file "Shared" at "Var_Profiles.csv" with rows:
      | NAME   | YEAR | MONTH | DAY | PERIOD | 1  | 2  |
      | Nobody | 2026 | 1     | 1   | 1      | 10 | 11 |
    And the model contains load "Grid_Node" with peak 10 from data file "Shared"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 1 days at 24 periods per day
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100
    And the log contains "Var_Profiles.csv yields no series for: Grid_Node"

  Scenario: the plexos-to-pypsa pipeline emits an empty network for a model with no mapped components
    Given a Plexos model
    And the model contains region "Grid"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" sink output "outputs/network.nc"
    Then the file "outputs/network.nc" exists
    And the PyPSA network "outputs/network.nc" is empty

  Scenario: a Horizon stating a periods-per-day nobody can read leaves the snapshots unset
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And horizon "H1" states "Periods per Day" as "hourly"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the log contains "ignoring unreadable horizon attribute 'hourly'"
    And the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100

  Scenario: a Horizon putting no periods in a day leaves the snapshots unset
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And horizon "H1" states "Periods per Day" as "0"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the log contains "horizon states '0' periods per day"
    And the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100

  Scenario: a Horizon stating a step type nobody can read leaves the snapshots unset
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And horizon "H1" states "Chrono Step Type" as "weekly"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the log contains "ignoring unreadable horizon attribute 'weekly'"
    And the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100

  Scenario: a Horizon that steps in weeks spans seven days for each step
    PLEXOS codes a chronology step of one day as 2 and of one week as 3. Two weekly steps at
    24 periods per day are 336 hourly snapshots.
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=50"
    And generator "Farm" states "Max Capacity" of 100 from "2026-01-10"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And horizon "H1" states "Chrono Step Type" as "3"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the PyPSA network "outputs/network.nc" has 336 snapshots

  Scenario: a Horizon stepping in a unit the source does not read leaves the snapshots unset
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And horizon "H1" states "Chrono Step Type" as "4"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the log contains "horizon step type 4 is not a day or a week; snapshots not set"

  Scenario: a Horizon starting on a date nobody can read leaves the snapshots unset
    Given a Plexos model
    And the model contains region "Grid"
    And the model contains node "Grid_Node" in region "Grid"
    And the model contains generator "Farm" with "node=Grid_Node, category=Wind, Max Capacity=100"
    And the model contains model "Plan"
    And the model contains horizon "H1" on model "Plan" starting "2026-01-01" spanning 2 days at 24 periods per day
    And horizon "H1" states "Chrono Date From" as "the first of January"
    And the model is saved as "inputs/model.xml"
    When I run translate against "inputs/model.xml" pipeline "plexos-to-pypsa" for model "Plan" year 2026 sink output "outputs/network.nc"
    Then the log contains "ignoring unreadable horizon attribute 'the first of January'"
    And the PyPSA network "outputs/network.nc" generator "Farm" attribute "p_nom" is 100
