Feature: a project lints its own plugins
  A project that writes its own plugins installs interop and gets the three
  plugin-contract checks with it, as the console scripts
  `interop-lint-plugin-inheritance`, `interop-lint-plugin-filesystem` and
  `interop-lint-plugin-parsing`. Each one defaults to `./plugins/<category>/`,
  which is where `interop init` puts a project's plugins and where discovery
  looks for them, so a project wires them into pre-commit with no arguments.
  These scenarios run them that way.

  Scenario: a sink that declares a name without inheriting Sink is rejected
    Given a project-local sink "count_buses" that declares a name but inherits nothing
    When I run the plugin-inheritance lint
    Then the lint exit code is 1
    And the lint output contains "does not inherit from Sink"

  Scenario: a sink that inherits Sink passes the inheritance lint
    Given a project-local sink "count_buses" that inherits Sink
    When I run the plugin-inheritance lint
    Then the lint exit code is 0

  Scenario: a step that opens a file directly is rejected
    Given a project-local step "write_report" that opens a file directly
    When I run the plugin-filesystem lint
    Then the lint exit code is 1
    And the lint output contains "steps must not touch the filesystem"

  Scenario: a step that only transforms state passes the filesystem lint
    Given a project-local step "write_report" that only transforms state
    When I run the plugin-filesystem lint
    Then the lint exit code is 0

  Scenario: a source that reads a CSV with polars itself is rejected
    Given a project-local source "stage_rows" that calls polars to read a CSV
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call polars.read_csv"

  Scenario: a source that calls polars under another name is rejected too
    A check that matched the text of the call would pass this source, and the file would
    still fail a translation over one byte.
    Given a project-local source "stage_rows" that calls polars under another name
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call polars.read_csv"

  Scenario: a source that keeps a parser in a name of its own is rejected
    Given a project-local source "stage_rows" that keeps a parser in a name of its own
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call json.loads"

  Scenario: a source that keeps a parser in a name that states a type is rejected
    Given a project-local source "stage_rows" that keeps a parser in a name that states a type
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call json.loads"

  Scenario: a source that keeps a validation method in a name is rejected
    A name that holds the method of a model parses the bytes of an input as the method
    itself does, so a check that read the call alone would pass this source.
    Given a project-local source "stage_rows" that keeps a validation method in a name
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call model_validate_json"

  Scenario: a source whose own name hides an import passes the parsing lint
    One function imports a parser under a short name, and a method of the same file binds
    that name to a mapping of its own. The call on the mapping parses nothing.
    Given a project-local source "stage_rows" whose own name hides an import
    When I run the plugin-parsing lint
    Then the lint exit code is 0

  Scenario: a source that imports everything from a parser module is rejected
    Such an import binds names that no import statement lists, so the check cannot name
    what the call after it stands for.
    Given a project-local source "stage_rows" that imports everything from a parser module
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not import * from json"

  Scenario: a source that imports a parser from inside the library is rejected
    A library re-exports the same function from a module inside it, so a check that read
    the top-level name alone would pass this source.
    Given a project-local source "stage_rows" that imports polars from inside the library
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call polars.io.read_csv"

  Scenario: a source that unpacks a parser into a name is rejected
    An unpacking binds each name to the value beside it, so a check that read the whole
    right side would pass this source.
    Given a project-local source "stage_rows" that unpacks a parser into a name
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not call json.loads"

  Scenario: a source that imports everything from inside the library is rejected
    A library re-exports its readers from a module inside it, and such an import names none
    of what it binds, so the check cannot name what the call after it stands for.
    Given a project-local source "stage_rows" that imports everything from inside polars
    When I run the plugin-parsing lint
    Then the lint exit code is 1
    And the lint output contains "a source must not import * from polars.io"

  Scenario: a source that assigns a name to itself still gets a verdict
    A check that followed such an assignment for ever would never return, and the hook
    that runs it would never finish.
    Given a project-local source "stage_rows" that assigns a name to itself
    When I run the plugin-parsing lint
    Then the lint exit code is 0

  Scenario: a source that reads through the tolerant reader passes the parsing lint
    Given a project-local source "stage_rows" that reads through the tolerant reader
    When I run the plugin-parsing lint
    Then the lint exit code is 0
