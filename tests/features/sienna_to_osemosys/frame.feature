@slow @fork_unsafe
Feature: sienna-to-osemosys-csv rebuilds the OSeMOSYS frame, the calendar and the buses
  A Sienna system holds no OSeMOSYS set and no OSeMOSYS calendar. The bus group reads the
  region and the fuel of each bus, because a bus is named `<region>/<fuel>`. The calendar group
  reads each `representative_period` record of the sidecar and gives one timeslice to each hour
  of each record. `sienna_to_osemosys_relate_components` then derives each set that only a
  parameter key names, so no such set holds a member that no parameter table names.

  The `extensions.json` sidecar is an optional input, so a system from PLEXOS or from PyPSA
  reaches OSeMOSYS. With no `representative_period` record the leg gives one timeslice to each
  hour of the series, and records each value that it invents.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "L1" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "L1" has a max_active_power series 10 20 30 40

  Scenario: a bus gives one region member and one fuel member
    A bus is named `<region>/<fuel>`, because each fuel balances in its region. So the name of
    one bus states one member of the `REGION` set and one member of the `FUEL` set.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REGION.csv" has the rows:
      | VALUE |
      | R1    |
    And the otoole CSV file "outputs/model/csv/FUEL.csv" has the rows:
      | VALUE       |
      | electricity |

  Scenario: a bus whose name states no fuel is a region of its own, and the leg says so
    A system from PLEXOS or from PyPSA names a bus for the node alone. Each such bus becomes one
    region that balances electricity.
    Given the system contains a bus "Node2" in area "R1"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REGION.csv" has the rows:
      | VALUE |
      | R1    |
      | Node2 |
    And the file "decisions.md" contains "states no fuel"

  Scenario: a bus that only a record holds gives its region and its fuel
    A fuel that is not electricity has no Sienna component, so its bus travels as a `bus`
    record. The record states the region as its location, which is exact where the name of the
    fuel holds the separator too.
    Given the system has a bus extension record "R1/gas/lng" with "location" set to "R1"
    And the system has a bus extension record "R1/gas/lng" with "carrier" set to "gas"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REGION.csv" has the rows:
      | VALUE |
      | R1    |
    And the otoole CSV file "outputs/model/csv/FUEL.csv" has the rows:
      | VALUE       |
      | electricity |
      | gas_lng     |

  Scenario: a bus of the topology that a record also holds takes the location of that record
    A bus of the system can carry a `bus` record too, and the location of that record is the
    region. The name alone would read the part after the last separator as the fuel, so a
    fuel whose name holds a separator would reach the wrong region and the wrong fuel.
    Given the system contains a bus "R1/gas/lng" in area "R1"
    And the system has a bus extension record "R1/gas/lng" with "location" set to "R1"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REGION.csv" has the rows:
      | VALUE |
      | R1    |
    And the otoole CSV file "outputs/model/csv/FUEL.csv" has the rows:
      | VALUE       |
      | electricity |
      | gas_lng     |

  Scenario: the placement of a bus that only a record holds names the record and its location
    A bus that only a `bus` record holds is no `ACBus` of the system, and the `location` of
    the record states where the name of the fuel starts. So the event names the record and
    that field, and not a component that the system does not hold.
    Given the system has a bus extension record "R1/gas/lng" with "location" set to "R1"
    And the system has a bus extension record "R1/gas/lng" with "carrier" set to "gas"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "`sienna.bus.R1/gas/lng.location` = R1"
    And the file "decisions.md" does not contain "`sienna.ACBus.R1/gas/lng.name`"

  Scenario: two buses that state one region and one fuel between them are reported
    A bus whose name states no fuel is one region that balances electricity, so `Node2` and
    `Node2/electricity` reach one region and one fuel between them. OSeMOSYS keys a demand by
    that region and that fuel, so the written model holds one balance for both buses and sums
    what each of them carries. The leg keeps both buses and says what the pair costs.
    Given the system contains a bus "Node2" in area "R1"
    And the system contains a bus "Node2/electricity" in area "R1"
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "bus(es) state a region and a fuel that another bus of the system states too"
    And the file "decisions.md" contains "so the written model holds one balance for both and sums what each of them carries"
    And the otoole CSV file "outputs/model/csv/REGION.csv" has the rows:
      | VALUE |
      | R1    |
      | Node2 |

  Scenario: the YearSplit of a stated period names the record that states its weight
    A timeslice of the written model is named after the record and its hour, and the record
    is what states the weight, so the event names the record and not the timeslice.
    Given the system has a representative period "day" from "2030-01-01T00:00:00" of 24 hours with weight 365
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "`sienna.representative_period.day.weight` = 365.0"
    And the file "decisions.md" does not contain "`sienna.representative_period.day/1.weight`"

  Scenario: a representative period that states no usable span of hours is left out
    A model's data never stops a translation, so a record of no hours or of no weight is left
    out, the leg reports it and the records that do state a span still give the calendar.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 24 hours with weight 365
    And the system has a representative period "S1/D2" from "2030-01-02T00:00:00" of 0 hours with weight 10
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 24 rows
    And the file "decisions.md" contains "so the leg leaves it out"
    And the log contains "no span of the year that the leg can read"

  Scenario: a representative period that states a time zone is left out
    The snapshots of the series state no time zone, so a timestamp that states one cannot be
    compared with them. A model's data never stops a translation, so the record goes out with
    a report and the leg invents the calendar from the series instead.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00Z" of 24 hours with weight 365
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 4 rows
    And the file "decisions.md" contains "states the time zone of"
    And the log contains "no span of the year that the leg can read"

  Scenario: representative periods that cover part of a year are reported
    OSeMOSYS reads `YearSplit` as the share of the year that a timeslice covers, so the
    shares of one year must sum to 1. A record of 24 hours and a weight of 1 covers 24 hours
    of the year, so the leg writes the weight that the record states and says what it costs.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 24 hours with weight 1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 24 rows
    And the log contains "2030 covers 24 hour(s)"
    And the log contains "do not cover the 8760 hours of a year"
    And the file "decisions.md" contains "cover 24 hour(s), and not the 8760 hours of a year"
    And the file "decisions.md" contains "sums to 0.0027397199999999984"
    And the file "decisions.md" contains "refuses a sum below 0.9999 and a sum above 1.0001"
    And the log contains "the OSeMOSYS model file refuses that sum"

  Scenario: a sum of the shares that six digits can take out of the band is reported
    The written model states each share at the full precision of a double, and otoole writes
    six significant digits of it into the data file. The reader of a CSV file can move a long
    decimal one step of its sixth digit, so a sum that sits nearer an edge of the band than
    one such step for each share can reach GNU MathProg on either side of that edge. The two
    weights below state 0.10000150000000001 and 0.899898, whose six digits sum to exactly the
    0.9999 of the lowest edge, so the leg reports the year under a rule of its own. The model
    file accepts that sum, so the report of a sum outside the band would overstate it.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 1 hours with weight 876.01314
    And the system has a representative period "S2/D1" from "2030-01-01T01:00:00" of 1 hours with weight 7883.10648
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" states the values:
      | TIMESLICE | YEAR | VALUE               |
      | S1_D1_1   | 2030 | 0.10000150000000001 |
      | S2_D1_1   | 2030 | 0.899898            |
    And the log contains "sums inside the band of the OSeMOSYS model file by less than the rounding of a share"
    And the log contains "2030 covers 8759.12 hour(s)"
    And the log does not contain "does not sum to 1"
    And the file "decisions.md" contains "sums to 0.9999. The OSeMOSYS model file accepts a sum of 0.9999 to 1.0001"
    And the file "decisions.md" contains "can read this sum on the other side of the edge and refuse the model"

  Scenario: a sum of the shares on the highest edge of the band is reported
    The band of the model file has two edges, and the rounding of otoole moves a sum at the
    highest edge as far as one at the lowest. A record of 1 hour and a weight of 8760.876
    states one share of 1.0001, which is the highest sum that the model file accepts, so the
    leg reports the year and the model still generates.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 1 hours with weight 8760.876
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" states the values:
      | TIMESLICE | YEAR | VALUE  |
      | S1_D1_1   | 2030 | 1.0001 |
    And the log contains "sums inside the band of the OSeMOSYS model file by less than the rounding of a share"
    And the log contains "2030 covers 8760.88 hour(s)"
    And the log does not contain "does not sum to 1"

  Scenario: a share of the year far below 1 reaches the file as the six digits of the source
    EQ_SpecifiedDemand divides an annual demand by the YearSplit of a timeslice, and the leg
    writes a share near 0 as it stands. A weight of 8.76e-58 hours gives a share of 1e-61,
    which six digits state unchanged.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 2 hours with weight 8.76e-58
    And the system has a representative period "S2/D1" from "2030-01-01T02:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" states the values:
      | TIMESLICE | YEAR | VALUE |
      | S1_D1_1   | 2030 | 1e-61 |
      | S1_D1_2   | 2030 | 1e-61 |
      | S2_D1_1   | 2030 | 0.5   |
      | S2_D1_2   | 2030 | 0.5   |
    And the log does not contain "no span of the year that the leg can read"

  Scenario: a year whose shares sum short in the order of the written set is reported
    GNU MathProg adds YearSplit over the TIMESLICE set in the order that the data file states
    that set, and the leg writes the set in the order of the name of each member. The three
    records below state shares of 0.280255, 0.118062 and 0.601583. In the order of the hours
    those three sum to 0.9999, which the model file holds, and in the order of the written set
    they sum to one step of a double less, which it refuses.
    Given the system has a representative period "S2/D1" from "2030-01-01T00:00:00" of 1 hours with weight 2455.0338
    And the system has a representative period "S3/D1" from "2030-01-01T01:00:00" of 1 hours with weight 1034.22312
    And the system has a representative period "S1/D1" from "2030-01-01T02:00:00" of 1 hours with weight 5269.86708
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has the rows in order:
      | VALUE   |
      | S1_D1_1 |
      | S2_D1_1 |
      | S3_D1_1 |
    And the log contains "2030 covers 8759.12 hour(s)"
    And the log contains "do not cover the 8760 hours of a year"
    And the file "decisions.md" contains "sums to 0.9998999999999999"

  Scenario: representative periods that cover more than a year are reported
    The model file refuses a sum of the shares above 1.0001 as well as one below 0.9999, so a
    calendar of 8761 hours fails the same check as one of 24 hours. The report names the hours
    that the timeslices cover, and the user takes hours out of the records.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 1 hours with weight 8761
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "2030 covers 8761 hour(s)"
    And the log contains "do not cover the 8760 hours of a year"
    And the log does not contain "cover a part of"
    And the file "decisions.md" contains "does not generate until the timeslices of this year cover the 8760 hours of a year"

  Scenario: a calendar that covers the year within the band of the model file gets no report
    The model file checks the sum of the shares of a year against 0.9999 and 1.0001, so a
    calendar that covers 8759.5 of the 8760 hours generates and solves.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 1 hours with weight 8759.5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 1 rows
    And the log does not contain "does not sum to 1"
    And the file "decisions.md" does not contain "does not sum to 1"

  Scenario: a timeslice whose hour the series does not state is reported
    The demand and the capacity factor of a timeslice read the series at the hour that the
    timeslice covers. A record that names an hour outside the series reads nothing there, so
    the leg reports that timeslice rather than writing a demand of no hours.
    Given the system has a representative period "S1/D1" from "2031-06-01T00:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "the series states no snapshot at the hour of 2 timeslice(s)"
    And the file "decisions.md" contains "no snapshot of the series states the hour"

  Scenario: a representative period of a weight that is not a number is left out
    A span of the year needs a finite weight, and a weight that is not a number states none.
    A model's data never stops a translation, so the record goes out with a report.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 24 hours with weight nan
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 4 rows
    And the file "decisions.md" contains "`sienna.representative_period.S1/D1.weight` = nan"
    And the file "decisions.md" contains "which is no share of a year above 0"
    And the log contains "no span of the year that the leg can read"

  Scenario: a representative period whose share of the year rounds to 0 is left out
    EQ_SpecifiedDemand divides the annual demand of a fuel by the YearSplit of each timeslice,
    so a share of 0 stops GNU MathProg wherever a fuel states a demand. A weight of 5e-324 is
    above 0 and gives a share that a data file of the written model states as 0.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 24 hours with weight 5e-324
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 4 rows
    And the file "decisions.md" contains "`sienna.representative_period.S1/D1.weight` = 5e-324"
    And the file "decisions.md" contains "over the 8760 hours of a year is no share that a data file states"
    And the log contains "no span of the year that the leg can read"

  Scenario: a share of the year far below 1 keeps the number that the weight gives
    EQ_SpecifiedDemand divides an annual demand by the YearSplit of a timeslice, and the
    written model holds every share that holds that quotient. A share of 1e-150 holds it, so
    the leg writes the share that the weight gives and leaves the record in the calendar.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 2 hours with weight 8.76e-147
    And the system has a representative period "S2/D1" from "2030-01-01T02:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" states the values:
      | TIMESLICE | YEAR | VALUE  |
      | S1_D1_1   | 2030 | 1e-150 |
      | S1_D1_2   | 2030 | 1e-150 |
      | S2_D1_1   | 2030 | 0.5    |
      | S2_D1_2   | 2030 | 0.5    |
    And the log does not contain "no span of the year that the leg can read"

  Scenario: a representative period whose last hour no calendar can hold is left out
    A span of 2 hours from the last hour of the last year that a timestamp can state has no
    second hour. A model's data never stops a translation, so the record goes out with a
    report and the leg invents the calendar from the series instead.
    Given the system has a representative period "S1/D1" from "9999-12-31T23:00:00" of 2 hours with weight 4380
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 4 rows
    And the file "decisions.md" contains "the last of them is no timestamp that a calendar can hold"
    And the log contains "no span of the year that the leg can read"

  Scenario: a day count that is not a finite number above 0 reaches no DaysInDayType row
    OSeMOSYS counts the days of a day type in one week of a season, so a count of 0 or below
    is no count of days and reaches no row. The record still gives its hours as timeslices.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 2 hours with weight 4380
    And the system has a representative_period extension record "S1/D1" with "season" set to "S1"
    And the system has a representative_period extension record "S1/D1" with "day_type" set to "D1"
    And the system has a representative_period extension record "S1/D1" with "days_in_day_type" set to -1
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 2 rows
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" holds no row

  Scenario: two records of one season and one day type that disagree keep the first value
    `DaysInDayType` is keyed by the season, the day type and the year, so two records of one
    season and one day type state one value between them.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "S1/D1" with "season" set to "S1"
    And the system has a representative_period extension record "S1/D1" with "day_type" set to "D1"
    And the system has a representative_period extension record "S1/D1" with "days_in_day_type" set to 7
    And the system has a representative period "S1/D1 again" from "2030-01-02T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "S1/D1 again" with "season" set to "S1"
    And the system has a representative_period extension record "S1/D1 again" with "day_type" set to "D1"
    And the system has a representative_period extension record "S1/D1 again" with "days_in_day_type" set to 5
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" has the rows:
      | SEASON | DAYTYPE | YEAR | VALUE |
      | S1     | D1      | 2030 | 7     |
    And the file "decisions.md" contains "S1/D1 again.days_in_day_type"
    And the file "decisions.md" contains "states 7.0 days in the day type"

  Scenario: each representative period gives its hours as timeslices, and YearSplit sums to 1
    One timeslice covers one hour of one representative period, and its share of the year is the
    weight of the period divided by the 8760 hours of a year. Two records of 24 hours that
    together stand for a whole year give 48 timeslices whose shares sum to 1 in each year.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 24 hours with weight 182.5
    And the system has a representative period "S1/D2" from "2030-01-02T00:00:00" of 24 hours with weight 182.5
    And the system has a technology extension record "GAS" with "p_nom" set to {"2030": 100.0, "2035": 120.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has 48 rows
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" sums the VALUE column to 1 for each "YEAR"

  Scenario: the season, the day type and the daily time bracket come from the record
    The record states the season, the day type and the days of the day type. The daily time
    bracket is the hour of the period, because one timeslice covers one hour.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 2 hours with weight 4380
    And the system has a representative_period extension record "S1/D1" with "season" set to "S1"
    And the system has a representative_period extension record "S1/D1" with "day_type" set to "D1"
    And the system has a representative_period extension record "S1/D1" with "days_in_day_type" set to 7
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | S1    |
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" has the rows:
      | VALUE |
      | D1    |
    And the otoole CSV file "outputs/model/csv/DAILYTIMEBRACKET.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
    And the otoole CSV file "outputs/model/csv/Conversionls.csv" has the rows:
      | TIMESLICE | SEASON | VALUE |
      | S1_D1_1   | S1     | 1     |
      | S1_D1_2   | S1     | 1     |
    And the otoole CSV file "outputs/model/csv/Conversionld.csv" has the rows:
      | TIMESLICE | DAYTYPE | VALUE |
      | S1_D1_1   | D1      | 1     |
      | S1_D1_2   | D1      | 1     |
    And the otoole CSV file "outputs/model/csv/Conversionlh.csv" has the rows:
      | TIMESLICE | DAILYTIMEBRACKET | VALUE |
      | S1_D1_1   | 1                | 1     |
      | S1_D1_2   | 2                | 1     |
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" has the rows:
      | SEASON | DAYTYPE | YEAR | VALUE |
      | S1     | D1      | 2030 | 7     |
    And the otoole CSV file "outputs/model/csv/DaySplit.csv" has the rows:
      | DAILYTIMEBRACKET | YEAR | VALUE                  |
      | 1                | 2030 | 0.00011415525114155251 |
      | 2                | 2030 | 0.00011415525114155251 |
    And the log does not contain "the set does not hold the one below"

  Scenario: a system with no representative period gets one timeslice for each hour of the series
    The sidecar is an optional input, so the leg invents a calendar of one hour for each hour of
    the series, and records each value that it invents.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/TIMESLICE.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
      | 3     |
      | 4     |
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" sums the VALUE column to 1 for each "YEAR"
    And the file "decisions.md" contains "the leg invented the calendar"
    And the log contains "invented the calendar"

  Scenario: the leg reports a series that covers a window that is not one year
    Each invented timeslice takes an equal share of a whole year, whatever the series covers,
    so a window of four hours becomes a whole year of the written model. A reader of a model
    of one month of hours must know that the model states that month as the whole year.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "the series covers 4 hour(s) from 2020-01-01T00:00:00, and not the 8760 hours of a year, so the written model states that window as a whole year"
    And the file "decisions.md" contains "states that window as a whole year"

  Scenario: a series whose snapshots cover a whole year gets no report of the window
    The four snapshots sit 2190 hours apart, so the series covers the 8760 hours of the year,
    and each invented timeslice takes the share of the year that it covers.
    Given the PowerLoad "L1" states a max_active_power series of 10 20 30 40 every 2190 hours
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "one timeslice for each of the 4 snapshot(s) of the series"
    And the log does not contain "as a whole year"

  Scenario: a system with no storage holds no season, no day type and no daily time bracket
    OSeMOSYS reads the three sets for the level of a storage alone, and each one multiplies
    the rows of the written model, so a system that holds no storage keeps the smaller
    calendar and no parameter table names a member of the three.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" holds no row
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" holds no row
    And the otoole CSV file "outputs/model/csv/DAILYTIMEBRACKET.csv" holds no row

  Scenario: a storage gives an invented calendar the day structure of its own series
    OSeMOSYS tracks the level of a storage by the season, the day type and the daily time
    bracket, so a calendar that states none of the three gives no level equation and lets a
    storage discharge energy that nothing charged. The four snapshots sit on one date and one
    hour apart, so the model holds one season, one day type and four daily time brackets.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/DAILYTIMEBRACKET.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
      | 3     |
      | 4     |
    And the otoole CSV file "outputs/model/csv/Conversionls.csv" has the rows:
      | TIMESLICE | SEASON | VALUE |
      | 1         | 1      | 1     |
      | 2         | 1      | 1     |
      | 3         | 1      | 1     |
      | 4         | 1      | 1     |
    And the otoole CSV file "outputs/model/csv/Conversionlh.csv" has the rows:
      | TIMESLICE | DAILYTIMEBRACKET | VALUE |
      | 1         | 1                | 1     |
      | 2         | 2                | 1     |
      | 3         | 3                | 1     |
      | 4         | 4                | 1     |

  Scenario: the year set states its years in the order of the years
    GNU MathProg sums over a set in the order that the data file states it, and the model
    period activity check sums the floors of the years. The years of a model are numbers, so
    the set states 999 before 1000 and not the order that the text of those names gives.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"999": 1000.0, "1000": 2000.0, "1001": 3000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has the rows in order:
      | VALUE |
      | 999   |
      | 1000  |
      | 1001  |

  Scenario: a year below 0 keeps the number that the sidecar states
    A year is a number of the arithmetic of the model file, which adds a life to it and takes
    the largest year of the set. A minus sign is no character of a symbolic name, so a pass
    that renamed the year -1 to the name _1 would write a year that no column of years holds.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"-1": 1000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has the rows:
      | VALUE |
      | -1    |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE  |
      | R1     | GAS        | -1   | 1000.0 |

  Scenario: a year that the written model holds no row of is reported and left out
    The year column of a canonical table is an Int64, and GNU MathProg reads the name of a year
    as a double. So a year above 9007199254740992 takes the name of its neighbour, and a year
    above the Int64 range stops the table itself. The leg keeps every year up to that one and
    leaves the rest out. Each year here sits beside the next, so the span of the model is small
    and the span rule below leaves none of them out.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"9007199254740991": 1000.0, "9007199254740992": 2000.0, "9007199254740993": 3000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has the rows:
      | VALUE            |
      | 9007199254740991 |
      | 9007199254740992 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR             | VALUE  |
      | R1     | GAS        | 9007199254740991 | 1000.0 |
      | R1     | GAS        | 9007199254740992 | 2000.0 |
    And the log contains "year(s) of the sidecar sit outside the range that a canonical table holds"
    And the log contains "value(s) of the group hold in a year that the written model holds no row of"
    And the file "decisions.md" contains "GNU MathProg reads the name of a year as a double"
    And the file "decisions.md" contains "`sienna.generator.GAS.year` = 9007199254740993"

  Scenario: a year further from the first than the model file can raise is left out
    SV4_SalvageValueDiscountedToStartYear raises 1 plus the discount rate to the power of 1
    more than the span of the years of the model, and GNU MathProg holds no power at or above
    half of the largest double. At the rate of 0.05 that the written model states, that limit
    is a span of 14532 years. The leg keeps the years inside the span of the first year and
    leaves the rest out.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 25 prime_mover "CT" fuel "NATURAL_GAS"
    And the ThermalStandard "GAS" has ext "e_sum_max" set to {"2020": 1000.0, "16552": 2000.0, "16553": 3000.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has the rows:
      | VALUE |
      | 2020  |
      | 16552 |
    And the otoole CSV file "outputs/model/csv/TotalTechnologyAnnualActivityUpperLimit.csv" states the values:
      | REGION | TECHNOLOGY | YEAR  | VALUE  |
      | R1     | GAS        | 2020  | 1000.0 |
      | R1     | GAS        | 16552 | 2000.0 |
    And the log contains "year(s) of the sidecar sit further from the first year of the model"
    And the log contains "value(s) of the group hold in a year that the written model holds no row of"
    And the file "decisions.md" contains "GNU MathProg holds no span above 14532"
    And the file "decisions.md" contains "`sienna.generator.GAS.year` = 16553"

  Scenario: the day structure weighs each daily time bracket as one step of the series
    OSeMOSYS reads `YearSplit` for the level at the start of a season and `DaySplit` times
    `DaysInDayType` for the level at the start of a day type, so the two must agree.
    `S4_NetChargeWithinDay` reads `DaySplit` as the length of one step of the day, so the leg
    writes the real step of the series, which is one of the 8760 hours of a year, and the day
    type holds the steps that the weight of one timeslice states.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" has the rows:
      | SEASON | DAYTYPE | YEAR | VALUE |
      | 1      | 1       | 2020 | 2190  |
    And the otoole CSV file "outputs/model/csv/DaySplit.csv" has the rows:
      | DAILYTIMEBRACKET | YEAR | VALUE                  |
      | 1                | 2020 | 0.00011415525114155251 |
      | 2                | 2020 | 0.00011415525114155251 |
      | 3                | 2020 | 0.00011415525114155251 |
      | 4                | 2020 | 0.00011415525114155251 |
    And the otoole CSV file "outputs/model/csv/YearSplit.csv" sums the VALUE column to 1 for each "YEAR"

  Scenario: each date of the series is a season of its own, in time order
    OSeMOSYS carries the level of a storage from season `ls-1` to season `ls`, so a season
    that is one date of the series carries the level from one date to the next. The four
    snapshots sit 2190 hours apart, so each one is a date of its own.
    Given the PowerLoad "L1" states a max_active_power series of 10 20 30 40 every 2190 hours
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
      | 3     |
      | 4     |
    And the otoole CSV file "outputs/model/csv/DAILYTIMEBRACKET.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/Conversionls.csv" has the rows:
      | TIMESLICE | SEASON | VALUE |
      | 1         | 1      | 1     |
      | 2         | 2      | 1     |
      | 3         | 3      | 1     |
      | 4         | 4      | 1     |

  Scenario: the YEAR set holds the years that the sidecar names
    The leg writes a dispatch model over the years that the `ByYear` fields of the sidecar name.
    Given the system has a technology extension record "GAS" with "p_nom" set to {"2030": 100.0, "2035": 120.0}
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/YEAR.csv" has the rows:
      | VALUE |
      | 2030  |
      | 2035  |

  Scenario: the written model states MW, MWh, USD and tonnes
    Every value of a Sienna system is in MW, MWh, dollars or tonnes, so the written model states
    those units and the mappings file beside it states them too.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "outputs/osemosys_mappings.yaml" contains "capacity: MW"
    And the file "outputs/osemosys_mappings.yaml" contains "energy: MWh"
    And the file "outputs/osemosys_mappings.yaml" contains "currency: USD"
    And the file "outputs/osemosys_mappings.yaml" contains "emissions: t"

  Scenario: the activity of one unit of capacity is the hours of a year
    The units of the written model are MW and MWh, so one MW of capacity runs 8760 MWh in a
    whole year. The configuration states that number as the default of the parameter, because no
    Sienna field states it for one technology.
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole config "outputs/model/config.yaml" declares the parameter "CapacityToActivityUnit" indexed by "REGION TECHNOLOGY" with default 8760
    And the otoole config "outputs/model/config.yaml" declares the parameter "DiscountRate" indexed by "REGION" with default 0.05
    And the file "decisions.md" contains "8760"

  Scenario: a record keeps its own season where the system holds a storage
    A representative period states the season, the day type and the daily time bracket, so
    the leg writes a day structure only where no record states one and a calendar that the
    records give keeps what they state.
    Given the system has a representative period "9/2" from "2030-01-01T00:00:00" of 2 hours with weight 7
    And the system has a representative_period extension record "9/2" with "season" set to "9"
    And the system has a representative_period extension record "9/2" with "day_type" set to "2"
    And the system has a representative_period extension record "9/2" with "days_in_day_type" set to 7
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "the YEAR set of the written model leaves"
    And the log does not contain "state no season or no day type"
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 9     |
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" has the rows:
      | VALUE |
      | 2     |
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" has the rows:
      | SEASON | DAYTYPE | YEAR | VALUE |
      | 9      | 2       | 2030 | 7     |
    And the otoole CSV file "outputs/model/csv/DaySplit.csv" has the rows:
      | DAILYTIMEBRACKET | YEAR | VALUE                  |
      | 1                | 2030 | 0.00011415525114155251 |
      | 2                | 2030 | 0.00011415525114155251 |
    And the log does not contain "the set does not hold the one below"

  Scenario: a record that names a season GNU MathProg cannot read is reported
    The OSeMOSYS model file subtracts 1 from a season and takes the lowest day type, so a
    member that is no number stops a model that holds a storage from generating.
    Given the system has a representative period "S1/D1" from "2030-01-01T00:00:00" of 2 hours with weight 4380
    And the system has a representative_period extension record "S1/D1" with "season" set to "S1"
    And the system has a representative_period extension record "S1/D1" with "day_type" set to "D1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a season or a day type that is no whole number"
    And the file "decisions.md" contains "the written model holds no whole number of it"

  Scenario: a record whose season the set holds no season below is reported
    `S9_and_S10_StorageLevelSeasonStart` reads season ls-1 for every season above the lowest,
    so GNU MathProg refuses a set whose members leave a gap.
    Given the system has a representative period "1" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "1" with "season" set to "1"
    And the system has a representative period "3" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "3" with "season" set to "3"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "the set does not hold the one below"
    And the file "decisions.md" contains "which the OSeMOSYS model file reads to carry the level of a storage"

  Scenario: an invented calendar records its day structure as a translator default
    No representative period states the season, the day type or the daily time bracket of an
    invented calendar, so the audit trail must name no record for them.
    Given the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "the days of this day type are the weight of its timeslice over the step"
    And the file "decisions.md" contains "the leg wrote the season, the day type and the daily time bracket"
    And the file "decisions.md" does not contain "sienna.representative_period"

  Scenario: a set of records that states no season takes a day structure of its own
    A model that reaches Sienna from OSeMOSYS with no season gives records that state none,
    and such a calendar needs a day structure as an invented calendar does. The four hours of
    the record sit on one date, so the model holds one season of four brackets and the audit
    trail names no record for a member that the leg chose.
    Given the system has a representative period "W" from "2030-01-01T00:00:00" of 4 hours with weight 2190
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/DAILYTIMEBRACKET.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
      | 3     |
      | 4     |
    And the log does not contain "shares one storage rate"
    And the log does not contain "state no season or no day type"
    And the file "decisions.md" contains "the leg wrote the season, the day type and the daily time bracket"
    And the file "decisions.md" does not contain "representative_period.W.season"
    And the file "decisions.md" contains "`osemosys.DaySplit.1` = 0.00011415525114155251"
    And the file "decisions.md" contains "one daily time bracket covers one step of the series"
    And the file "decisions.md" contains "`osemosys.DaysInDayType.1/1` = 2190.0"

  Scenario: two records that state one season number reach one member of the SEASON set
    GNU MathProg reads a member of the SEASON set as a number, and the OSeMOSYS model file
    subtracts 1 from a season, so every member of that set must stay a number. The records
    "1" and "01" state one number, so the set holds one member for the two of them and the
    rows of the second repeat a key of the first.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative_period extension record "A" with "days_in_day_type" set to 7
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "01"
    And the system has a representative_period extension record "B" with "day_type" set to "1"
    And the system has a representative_period extension record "B" with "days_in_day_type" set to 3
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/Conversionls.csv" states the values:
      | TIMESLICE | SEASON | VALUE |
      | A_1       | 1      | 1     |
      | B_1       | 1      | 1     |
    And the log contains "that another record already states as the same number, so the set holds one member for the two"
    And the file "decisions.md" contains "the rename pass gives both records the plainer of the two names"
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" has the rows:
      | SEASON | DAYTYPE | YEAR | VALUE |
      | 1      | 1       | 2030 | 7     |
    And the log contains "state a day count that disagrees with the count of another record of their season and day type"
    And the file "decisions.md" contains "`sienna.representative_period.B.days_in_day_type` = 3"
    And the log contains "state a season, a day type and a daily time bracket that another record already states"

  Scenario: a season that states an exponent is the number that GNU MathProg reads
    GNU MathProg reads a name of digits as a number, with an exponent or without one. So the
    season 1e3 is the number 1000, which sits one above the season 999, so the check that
    carries the level of a storage finds no gap and no member that it cannot read.
    Given the system has a representative period "P" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "P" with "season" set to "999"
    And the system has a representative_period extension record "P" with "day_type" set to "1"
    And the system has a representative period "Q" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "Q" with "season" set to "1e3"
    And the system has a representative_period extension record "Q" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" does not contain "the written model holds no whole number of it"
    And the file "decisions.md" does not contain "the set holds no season"

  Scenario: a season whose exponent states a sign is reported and reaches no number
    GNU MathProg reads a name of digits as a number, and the written model holds letters,
    digits and underscores alone. So the season 1e+0 reaches the written model as the name
    1e_0, which is no number at all, and it is no second name of the season 1.
    Given the system has a representative period "P" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "P" with "season" set to "1"
    And the system has a representative_period extension record "P" with "day_type" set to "1"
    And the system has a representative period "Q" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "Q" with "season" set to "1e+0"
    And the system has a representative_period extension record "Q" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
      | 1e_0  |
    And the file "decisions.md" contains "the written model holds no whole number of it"
    And the log contains "state a season or a day type that is no whole number"
    And the file "decisions.md" does not contain "the rename pass gives both records the plainer of the two names"

  Scenario: a season that holds no character takes an underscore
    A blank field of a datafile states no member, so GNU MathProg stops on a missing item of
    the data group. The leg gives such a member an underscore, which is a name that the model
    can read, and the calendar then reports that the member is no number.
    Given the system has a representative period "P" from "2030-01-01T00:00:00" of 1 hours with weight 8760
    And the system has a representative_period extension record "P" with "season" set to ""
    And the system has a representative_period extension record "P" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | _     |
    And the log contains "member name(s) hold no character, and a blank field of a datafile states no member"

  Scenario: a daily time bracket of two dates covers one hour of one date
    A daily time bracket is a step inside one day, so the leg reads the step from two hours of
    one date and never from two hours of two dates. Two records of one hour, on 1 January and
    on 1 July, state one bracket of one hour, and not one bracket of the half year between
    them.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
    And the otoole CSV file "outputs/model/csv/DAILYTIMEBRACKET.csv" has the rows:
      | VALUE |
      | 1     |
    And the file "decisions.md" contains "`osemosys.DaySplit.1` = 0.00011415525114155251"
    And the file "decisions.md" contains "`osemosys.DaysInDayType.1/1` = 4380.0"
    And the file "decisions.md" contains "`osemosys.DaysInDayType.2/1` = 4380.0"

  Scenario: two records of one slot share one storage rate
    `SC5_MaxChargeConstraint` bounds the sum over every timeslice of one season, day type and
    daily time bracket, so two records that state the same three share one rate between them.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "1"
    And the system has a representative_period extension record "B" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "so each pair shares one storage rate"
    And the file "decisions.md" contains "the two share one charge rate and one discharge rate"
    And the file "decisions.md" contains "osemosys.SEASON.1"

  Scenario: a calendar whose timeslices cover two shares of the year keeps no day structure
    `DaySplit` states one share for each daily time bracket, and the day structure of the
    series makes one bracket of each timeslice, so a calendar of two shares would state one of
    them wrongly. The leg keeps such a calendar as it stands and reports every hour that it
    leaves outside the storage equations.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 2 hours with weight 2000
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 2 hours with weight 2380
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" holds no row
    And the log contains "record(s) state no season or no day type for 4 hour(s) of the calendar"

  Scenario: a record that states no season beside a record that states one is reported
    A representative period states its own day structure, so the leg keeps what the records
    state and replaces none of it. The hours of the record that states no season then sit in
    no slot of a storage equation, and the leg names them.
    Given the system has a representative period "1" from "2030-01-01T00:00:00" of 2 hours with weight 2190
    And the system has a representative_period extension record "1" with "season" set to "1"
    And the system has a representative_period extension record "1" with "day_type" set to "1"
    And the system has a representative period "2" from "2030-07-01T00:00:00" of 2 hours with weight 2190
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
    And the log contains "1 representative period record(s) state no season or no day type for 2 hour(s)"
    And the file "decisions.md" contains "carries no storage level over those hours"

  Scenario: a set of records that states no season takes the dates of its own hours
    A representative period states the hour that each of its timeslices covers, so the leg
    reads that hour and not the series. These two records sit six months apart, and the
    snapshots of the series all sit on one date, so a leg that read the series would give the
    four hours one season.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 2 hours with weight 2190
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 2 hours with weight 2190
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
      | 2     |
    And the otoole CSV file "outputs/model/csv/Conversionls.csv" has the rows:
      | TIMESLICE | SEASON | VALUE |
      | A_1       | 1      | 1     |
      | A_2       | 1      | 1     |
      | B_1       | 2      | 1     |
      | B_2       | 2      | 1     |
    And the otoole CSV file "outputs/model/csv/Conversionlh.csv" has the rows:
      | TIMESLICE | DAILYTIMEBRACKET | VALUE |
      | A_1       | 1                | 1     |
      | A_2       | 2                | 1     |
      | B_1       | 1                | 1     |
      | B_2       | 2                | 1     |

  Scenario: a record that states a season and no day type keeps that season
    A representative period states its own day structure, so the leg writes one only where no
    record states a season and no record states a day type. The hours of this record then
    reach the written model in no slot of a storage equation, and the leg names them.
    Given the system has a representative period "1" from "2030-01-01T00:00:00" of 4 hours with weight 2190
    And the system has a representative_period extension record "1" with "season" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" holds no row
    And the log contains "record(s) state no season or no day type for 4 hour(s) of the calendar"

  Scenario: a record whose season holds a decimal point is reported
    The written model holds a member of letters, digits and underscores alone, so a season of
    1.0 reaches GNU MathProg as 1_0 and GNU MathProg refuses the model.
    Given the system has a representative period "P" from "2030-01-01T00:00:00" of 2 hours with weight 4380
    And the system has a representative_period extension record "P" with "season" set to "1.0"
    And the system has a representative_period extension record "P" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a season or a day type that is no whole number"
    And the file "decisions.md" contains "the written model holds no whole number of it"

  Scenario: the audit trail names the record that states each member of the calendar
    `decisions.md` must name the representative period that states a season, a day type and a
    day count, and not the member that the written model holds.
    Given the system has a representative period "WINTER" from "2030-01-01T00:00:00" of 2 hours with weight 4380
    And the system has a representative_period extension record "WINTER" with "season" set to "1"
    And the system has a representative_period extension record "WINTER" with "day_type" set to "1"
    And the system has a representative_period extension record "WINTER" with "days_in_day_type" set to 7
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "sienna.representative_period.WINTER.season"
    And the file "decisions.md" contains "sienna.representative_period.WINTER.day_type"
    And the file "decisions.md" contains "sienna.representative_period.WINTER.days_in_day_type"
    And the file "decisions.md" contains "sienna.representative_period.WINTER.hours` = 2"
    And the file "decisions.md" does not contain "sienna.representative_period.WINTER.hours` = 1"

  Scenario: a record that names a day type GNU MathProg cannot read is reported
    `S11_and_S12_StorageLevelDayTypeStart` takes the lowest day type, so a day type that is no
    whole number stops a model that holds a storage from generating.
    Given the system has a representative period "Q" from "2030-01-01T00:00:00" of 2 hours with weight 4380
    And the system has a representative_period extension record "Q" with "season" set to "1"
    And the system has a representative_period extension record "Q" with "day_type" set to "D1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a season or a day type that is no whole number"
    And the file "decisions.md" contains "the day_type of the representative period is D1"

  Scenario: a record whose day type the set holds no day type below is reported
    `S11_and_S12_StorageLevelDayTypeStart` reads day type ld-1 for every day type above the
    lowest, so GNU MathProg refuses a set whose members leave a gap.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "1"
    And the system has a representative_period extension record "B" with "day_type" set to "3"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "the set does not hold the one below"
    And the file "decisions.md" contains "the day_type of the representative period is 3, and the set holds no day_type 2"

  Scenario: two records whose seasons state one number between them are reported
    GNU MathProg reads 01 and 1 as one member, so a set that holds both states one season
    twice and the model does not generate.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "01"
    And the system has a representative_period extension record "B" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "another record already states as the same number"
    And the file "decisions.md" contains "another record states 1, which is the same number"

  Scenario: a season of many digits reaches the written model as it stands
    GNU MathProg reads a member of SEASON as a number of any length, so the leg reports no
    fault over the length of a member.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1234567890"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "no whole number"
    And the otoole CSV file "outputs/model/csv/SEASON.csv" has the rows:
      | VALUE      |
      | 1234567890 |

  Scenario: a day count that is no count of days is reported
    `S11_and_S12_StorageLevelDayTypeStart` reads DaysInDayType, and the written model takes
    the default of 7 where it holds no row, so a count that the leg cannot write changes the
    level of a storage.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 8760
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative_period extension record "A" with "days_in_day_type" set to 0
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a day count that the written model holds no row of"
    And the file "decisions.md" contains "0 is no count of days that the written model holds"
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" holds no row

  Scenario: a day count that the written model cannot hold names the field that states it
    `S11_and_S12_StorageLevelDayTypeStart` multiplies the count, so a count above the range of
    a written number stops GNU MathProg. The report names the field of the record, and not the
    row of the written model, so a reader of the audit trail reaches the number that went in.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 8760
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative_period extension record "A" with "days_in_day_type" set to 1e90
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a day count that the written model holds no row of"
    And the file "decisions.md" contains "`sienna.representative_period.A.days_in_day_type` = 1e+90"
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" holds no row

  Scenario: a day count that another record of the same day type states earns no warning
    The leg keeps the first count that a record of one season and day type states, so a
    second record of that key changes no row of the written model and the console needs no
    warning of it. The count that the second record states still reaches no row, so the audit
    trail carries it and says which count the written model holds instead.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative_period extension record "A" with "days_in_day_type" set to 3
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "1"
    And the system has a representative_period extension record "B" with "day_type" set to "1"
    And the system has a representative_period extension record "B" with "days_in_day_type" set to 0
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log does not contain "state a day count that the written model holds no row of"
    And the file "decisions.md" contains "another record of this season and day type states the 3 day(s)"
    And the otoole CSV file "outputs/model/csv/DaysInDayType.csv" states the values:
      | SEASON | DAYTYPE | YEAR | VALUE |
      | 1      | 1       | 2030 | 3     |

  Scenario: a record of one of two day types that states no day count is reported
    `S11_and_S12_StorageLevelDayTypeStart` reads DaysInDayType for each day type below the one
    that it holds, so a set of two day types reads a count that no record states.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "1"
    And the system has a representative_period extension record "B" with "day_type" set to "2"
    And the system has a representative_period extension record "B" with "days_in_day_type" set to 7
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state more than one day type between them and no day count"
    And the file "decisions.md" contains "the representative period states no days_in_day_type"

  Scenario: two seasons that one double holds are reported
    GNU MathProg reads a member of SEASON as a double, so two whole numbers that one double
    holds are one member of the set and the model does not generate.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "9007199254740992"
    And the system has a representative_period extension record "A" with "day_type" set to "1"
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "9007199254740993"
    And the system has a representative_period extension record "B" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "another record already states as the same number"

  Scenario: a record that states a day count and no season is reported
    DaysInDayType keys a season and a day type, so a count that states neither reaches no row
    of the written model.
    Given the system has a representative period "W" from "2030-01-01T00:00:00" of 4 hours with weight 2190
    And the system has a representative_period extension record "W" with "days_in_day_type" set to 7
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state a day count and no season or no day type"
    And the file "decisions.md" contains "states 7.0 days in the day type and no season or no day type"

  Scenario: two records of one season and no day type share no storage rate
    A record that states no day type leaves its timeslice in no slot of a storage equation, so
    the slotless report names it and the shared slot report does not.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "A" with "season" set to "1"
    And the system has a representative period "B" from "2030-07-01T00:00:00" of 1 hours with weight 4380
    And the system has a representative_period extension record "B" with "season" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "state no season or no day type"
    And the log does not contain "shares one storage rate"

  Scenario: a YEAR set that leaves a gap is reported where the system holds a storage
    `S5_and_S6_StorageLevelYearStart` reads year y-1 for every year above the lowest, so a
    YEAR set that holds 2030 and 2035 puts the level of a storage outside its own domain.
    Given the system has a technology extension record "GAS" with "p_nom" set to {"2030": 100.0, "2035": 120.0}
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "the YEAR set of the written model leaves 1 gap(s)"
    And the file "decisions.md" contains "osemosys.YEAR.2035"
    And the file "decisions.md" contains "the YEAR set of the written model holds no year 2034"

  Scenario: a record that states a day type and no season keeps that day type
    The leg writes a day structure only where no record states a season and no record states
    a day type, so a record that states one of the two keeps it.
    Given the system has a representative period "1" from "2030-01-01T00:00:00" of 4 hours with weight 2190
    And the system has a representative_period extension record "1" with "day_type" set to "1"
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/DAYTYPE.csv" has the rows:
      | VALUE |
      | 1     |
    And the otoole CSV file "outputs/model/csv/SEASON.csv" holds no row
    And the log contains "record(s) state no season or no day type for 4 hour(s) of the calendar"

  Scenario: two records that cover one hour keep no day structure
    The day structure gives one daily time bracket to each hour of a date, so two timeslices
    of one hour would take one bracket and share one storage rate between them. The leg keeps
    such a calendar as it stands and reports every hour that it leaves outside the storage
    equations.
    Given the system has a representative period "A" from "2030-01-01T00:00:00" of 2 hours with weight 2190
    And the system has a representative period "B" from "2030-01-01T00:00:00" of 2 hours with weight 2190
    And the system contains an EnergyReservoirStorage "PHS" on bus "R1/electricity" with base_power 100 storage_capacity 4 initial_level 0.5 rating 1 input_max 1 output_max 1 efficiency_in 0.9 efficiency_out 0.95 discharge_cost 0
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/SEASON.csv" holds no row
    And the log contains "record(s) state no season or no day type for 4 hour(s) of the calendar"
