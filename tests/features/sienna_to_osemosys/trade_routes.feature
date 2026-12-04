@slow @fork_unsafe
Feature: sienna-to-osemosys-csv turns each Sienna conversion record of two regions into a trade route
  OSeMOSYS moves a fuel from one region to another with a trade route, and no Sienna component
  holds a route. So the forward leg wrote each route as a `conversion` record of the
  `extensions.json` sidecar, whose two buses name the region and the fuel of each end.

  A `conversion` record whose two buses balance in two regions is therefore a trade route, and
  the leg writes the trade parameters that the record states. `TradeRoute` is the parameter
  that opens the route in one year.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40
    And the system has a conversion extension record "R1/R2/electricity" with "bus0" set to "R1/electricity"
    And the system has a conversion extension record "R1/R2/electricity" with "bus1" set to "R2/electricity"
    And the system has a conversion extension record "R1/R2/electricity" with "active" set to {"2020": true}

  Scenario: a conversion record of two regions opens a trade route in each year that it names
    `TradeRoute` is 1 in a year that the route is open in, and the `active` field of the record
    names the years that the forward leg read it from.
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeRoute.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/REGION.csv" has 2 rows
    And the otoole config "outputs/model/config.yaml" declares the set "_REGION"
    And the otoole CSV file "outputs/model/csv/_REGION.csv" has 2 rows
    And the file "decisions.md" contains "TradeRoute"

  Scenario: the default run writes no row of a parameter that keys by two regions
    otoole reads one index name as one set, and a stock OSeMOSYS model file declares no set of
    a second region. So a run that asks for the core parameter set alone declares `TradeRoute`
    by one region, writes no row of it and says so. A reader of that model then takes the
    default of the parameter at every key.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeRoute.csv" holds no row
    And the otoole config "outputs/model/config.yaml" declares the parameter "TradeRoute" indexed by "REGION FUEL YEAR" with default 0
    And the otoole config "outputs/model/config.yaml" declares nothing called "_REGION"
    And the log contains "key by two regions"
    And the file "decisions.md" contains "the parameter keys by two regions"

  Scenario: a year that the record closes the route in gets no TradeRoute row
    The default of the parameter closes a route, so OSeMOSYS reads a year with no row as a
    year that the route is closed in.
    Given the system has a conversion extension record "R1/R2/electricity" with "active" set to {"2020": true, "2021": false}
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has 2 rows
    And the otoole CSV file "outputs/model/csv/TradeRoute.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 1     |

  Scenario: the efficiency of the record becomes the loss of the route
    OSeMOSYS states the share of a flow that a route loses, and PyPSA states the share that
    reaches the other end, so one is 1 less the other.
    Given the system has a conversion extension record "R1/R2/electricity" with "efficiency" set to 0.93
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeLossBetweenRegions.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 0.07  |

  Scenario: the p_nom of the record becomes the capacity of the route
    The route carries the megawatts that the record states, which OSeMOSYS holds as the
    capacity of the route that already runs.
    Given the system has a conversion extension record "R1/R2/electricity" with "p_nom" set to 500
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ResidualTradeCapacity.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 500   |

  Scenario: a value that the record keys by its year reaches that year alone
    The energy that a route may move is a value of one year, so it gets no row in another year
    of the model.
    Given the system has a conversion extension record "R1/R2/electricity" with "active" set to {"2020": true, "2021": true}
    And the system has a conversion extension record "R1/R2/electricity" with "e_sum_max" set to {"2021": 7000}
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalTradeAnnualActivityUpperLimit.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2021 | 7000  |

  Scenario: the route states how much energy one megawatt of its capacity moves in a year
    Every value of a Sienna system is in MW and MWh, so one MW of the capacity of a route
    moves the 8760 MWh of a whole year.
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeCapacityToActivityUnit.csv" states the values:
      | REGION | _REGION | FUEL        | VALUE |
      | R1     | R2      | electricity | 8760  |
    And the file "decisions.md" contains "TradeCapacityToActivityUnit"

  Scenario: what the route costs to build, how long it runs and what rate it discounts at
    A route holds the build values of a candidate, and OSeMOSYS states each one in a trade
    parameter of its own.
    Given the system has a conversion extension record "R1/R2/electricity" with "overnight_cost_per_mw" set to 1200
    And the system has a conversion extension record "R1/R2/electricity" with "lifetime_years" set to 40
    And the system has a conversion extension record "R1/R2/electricity" with "discount_rate" set to 0.07
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/CapitalCostTrade.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 1200  |
    And the otoole CSV file "outputs/model/csv/OperationalLifeTrade.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 40    |
    And the otoole CSV file "outputs/model/csv/DiscountRateTrade.csv" states the values:
      | REGION | _REGION | FUEL        | VALUE |
      | R1     | R2      | electricity | 0.07  |

  Scenario: the share of its capacity that the route may use, and the share that it must move
    OSeMOSYS bounds the flow of a route with a share of its capacity each way, and the record
    holds both shares.
    Given the system has a conversion extension record "R1/R2/electricity" with "p_max_pu" set to 0.85
    And the system has a conversion extension record "R1/R2/electricity" with "capacity_factor_min" set to 0.2
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AvailabilityFactorTrade.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 0.85  |
    And the otoole CSV file "outputs/model/csv/TotalAnnualMinCapacityFactorTrade.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 0.2   |

  Scenario: the most new capacity that one year may add to the route
    The growth of a route is a value of one year, and OSeMOSYS bounds the capacity that the
    year may build.
    Given the system has a conversion extension record "R1/R2/electricity" with "max_growth" set to {"2020": 300}
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TotalAnnualMaxTradeInvestment.csv" states the values:
      | REGION | _REGION | FUEL        | YEAR | VALUE |
      | R1     | R2      | electricity | 2020 | 300   |

  Scenario: a record whose two ends name two fuels reaches no trade route
    OSeMOSYS keys a trade route by one fuel, so a record that moves one fuel out of a region
    and another fuel into the next has no fuel to key a route by.
    Given the system has a conversion extension record "R1/R3/gas" with "bus0" set to "R1/gas"
    And the system has a conversion extension record "R1/R3/gas" with "bus1" set to "R3/oil"
    And the system has a conversion extension record "R1/R3/gas" with "active" set to {"2020": true}
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeRoute.csv" has 1 rows
    And the file "decisions.md" contains "keys a trade route by one fuel"
    And the log contains "join two fuels"

  Scenario: a record that states no second bus reaches no trade route
    A route needs two ends, and a record with no second bus takes energy out of the model
    instead of moving it to another region.
    Given the system has a conversion extension record "R1/export" with "bus0" set to "R1/electricity"
    And the system has a conversion extension record "R1/export" with "active" set to {"2020": true}
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeRoute.csv" has 1 rows

  Scenario: a route that states its own capacity to activity unit gets one row for it
    `TradeCapacityToActivityUnit` is keyed by the two regions and the fuel, so one route holds
    one value. The record states that value, and the leg writes that one and no second row of
    the 8760 that a route takes where the record states none.
    Given the system has a conversion extension record "R1/R2/electricity" with "capacity_to_activity_unit" set to 4380
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeCapacityToActivityUnit.csv" states the values:
      | REGION | _REGION | FUEL        | VALUE |
      | R1     | R2      | electricity | 4380  |
    And the log does not contain "name a key of a parameter that another value of the group already names"

  Scenario: a route that states a capacity to activity unit of 0 keeps that 0
    A record that states 0 states that one MW of the capacity of the route moves nothing, and
    0 is a value of the model and not the absence of one.
    Given the system has a conversion extension record "R1/R2/electricity" with "capacity_to_activity_unit" set to 0
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TradeCapacityToActivityUnit.csv" states the values:
      | REGION | _REGION | FUEL        | VALUE |
      | R1     | R2      | electricity | 0     |
