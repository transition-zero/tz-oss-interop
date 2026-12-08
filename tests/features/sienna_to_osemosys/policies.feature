@slow @fork_unsafe
Feature: sienna-to-osemosys-csv turns each Sienna policy record into an OSeMOSYS limit
  An operations system has no emission limit, no renewable target and no reserve margin, so
  the forward leg wrote each one as a `constraint` record of the `extensions.json` sidecar.
  The `type` of the record names the policy, its `limits` hold one right-hand side for each
  span, and its `members` name what the weighted sum counts.

  The leg reads each record back into the OSeMOSYS parameter that holds it: an emission limit
  into `AnnualEmissionLimit` or `ModelPeriodEmissionLimit`, a renewable target into
  `REMinProductionTarget` and its tags, and a reserve margin into `ReserveMargin` and its
  tags. A record that names regions is a region group policy, which OSeMOSYS keys by
  `REGIONGROUP`.

  Background:
    Given a Sienna system
    And the system contains an area "R1"
    And the system contains a bus "R1/electricity" in area "R1"
    And the system contains a PowerLoad "electricity" on bus "R1/electricity" with max_active_power 100
    And the PowerLoad "electricity" has a max_active_power series 10 20 30 40

  Scenario: an emission limit record gives one AnnualEmissionLimit row for each year it states
    The `carrier_attribute` of the record names the pollutant, and each limit of one year
    states the tonnes that the region may emit in that year. The pollutant then joins the
    `EMISSION` set, because a set gains each member that a parameter table names.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "sense" set to "<="
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}, {"period": "year", "value": 800, "unit": "t", "investment_period": 2021}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" states the values:
      | REGION | EMISSION | YEAR | VALUE |
      | R1     | CO2      | 2020 | 1000  |
      | R1     | CO2      | 2021 | 800   |
    And the otoole CSV file "outputs/model/csv/EMISSION.csv" has 1 rows
    And the file "decisions.md" contains "AnnualEmissionLimit"

  Scenario: a limit of a year that no Int64 column holds does not stop the translation
    A sidecar states the year of a limit as a whole number of any size, and the written model
    keys a year by an `Int64` column. A model's data never stops a translation, so the leg
    keeps the year of the limit out of its own table and reports the limit instead.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}, {"period": "year", "value": 800, "unit": "t", "investment_period": 9223372036854775808}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" states the values:
      | REGION | EMISSION | YEAR | VALUE |
      | R1     | CO2      | 2020 | 1000  |
    And the log contains "hold in a year that the written model holds no row of"

  Scenario: the exogenous emission that the forward leg merged into the limit reaches no row
    The forward leg wrote the limit less the exogenous emission as one number, so no Sienna
    field states the exogenous emission on its own. The written model states none of it, and
    OSeMOSYS reads the default of 0.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualExogenousEmission.csv" holds no row
    And the file "decisions.md" contains "AnnualExogenousEmission"

  Scenario: a limit of the model period becomes a ModelPeriodEmissionLimit row
    OSeMOSYS holds one limit over the whole model period, which takes no year, and the record
    states that span as `horizon`.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "horizon", "value": 5000, "unit": "t"}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ModelPeriodEmissionLimit.csv" states the values:
      | REGION | EMISSION | VALUE |
      | R1     | CO2      | 5000  |

  Scenario: the technology members of an emission limit place its region
    The forward leg named each emitting technology of one region as the members of the record,
    so the region of those members is the region that the limit holds in.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system contains a ThermalStandard "COAL" on bus "R2/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 20 prime_mover "ST" fuel "COAL"
    And the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "members" set to [{"name": "COAL", "member_class": "technology"}]
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" states the values:
      | REGION | EMISSION | YEAR | VALUE |
      | R2     | CO2      | 2020 | 1000  |

  Scenario: the name of an emission limit places its region where the record names no member
    The forward leg named the record after its region and its pollutant where two regions hold
    a limit on that pollutant, so the part of the name before the pollutant is the region.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system has a constraint extension record "R2/CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "R2/CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "R2/CO2" with "limits" set to [{"period": "year", "value": 900, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" states the values:
      | REGION | EMISSION | YEAR | VALUE |
      | R2     | CO2      | 2020 | 900   |

  Scenario: a renewable target record gives a target row and one tag row for each member
    The record states the least share of the tagged production, and each member carries its
    tag as the coefficient. A technology member takes the name of its technology, and a fuel
    member takes the name of its bus.
    Given the system contains a ThermalStandard "WIND" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 0 prime_mover "WT" fuel "OTHER"
    And the system has a constraint extension record "R1/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "R1/renewable_share" with "sense" set to ">="
    And the system has a constraint extension record "R1/renewable_share" with "members" set to [{"name": "WIND", "member_class": "technology", "coefficient": 1.0}, {"name": "R1/electricity", "member_class": "fuel", "coefficient": 1.0}]
    And the system has a constraint extension record "R1/renewable_share" with "limits" set to [{"period": "year", "value": 0.3, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REMinProductionTarget.csv" states the values:
      | REGION | YEAR | VALUE |
      | R1     | 2020 | 0.3   |
    And the otoole CSV file "outputs/model/csv/RETagTechnology.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | WIND       | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/RETagFuel.csv" states the values:
      | REGION | FUEL        | YEAR | VALUE |
      | R1     | electricity | 2020 | 1     |

  Scenario: a reserve margin share above 1 reaches no row and is reported
    The OSeMOSYS model file declares ReserveMarginTagTechnology a share of 0 to 1, so a record
    that weights a member above 1 writes a number that GNU MathProg refuses, and the model
    does not load at all.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 30 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a constraint extension record "R1/reserve_margin" with "type" set to "reserve_margin"
    And the system has a constraint extension record "R1/reserve_margin" with "sense" set to ">="
    And the system has a constraint extension record "R1/reserve_margin" with "members" set to [{"name": "GAS", "member_class": "technology", "coefficient": 1.5}]
    And the system has a constraint extension record "R1/reserve_margin" with "limits" set to [{"period": "year", "value": 1.15, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ReserveMarginTagTechnology.csv" holds no row
    And the log contains "state a weight that a share of the written model cannot hold"
    And the file "decisions.md" contains "the record weights the member at 1.5"
    And the file "decisions.md" contains "declares this tag a share of 0 to 1"

  Scenario: a reserve margin record gives a margin row and one tag row for each member
    The record states the ratio of the tagged capacity to the tagged peak demand, and each
    member carries the share of its capacity that counts toward the margin.
    Given the system contains a ThermalStandard "GAS" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 30 prime_mover "CT" fuel "NATURAL_GAS"
    And the system has a constraint extension record "R1/reserve_margin" with "type" set to "reserve_margin"
    And the system has a constraint extension record "R1/reserve_margin" with "sense" set to ">="
    And the system has a constraint extension record "R1/reserve_margin" with "members" set to [{"name": "GAS", "member_class": "technology", "coefficient": 0.9}, {"name": "R1/electricity", "member_class": "fuel", "coefficient": 1.0}]
    And the system has a constraint extension record "R1/reserve_margin" with "limits" set to [{"period": "year", "value": 1.15, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/ReserveMargin.csv" states the values:
      | REGION | YEAR | VALUE |
      | R1     | 2020 | 1.15  |
    And the otoole CSV file "outputs/model/csv/ReserveMarginTagTechnology.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | GAS        | 2020 | 0.9   |
    And the otoole CSV file "outputs/model/csv/ReserveMarginTagFuel.csv" states the values:
      | REGION | FUEL        | YEAR | VALUE |
      | R1     | electricity | 2020 | 1     |

  Scenario: a member that the record does not weight counts whole
    A record names a member without weighting it where the source model tagged it rather than
    scaling it, so the tag takes the whole share of 1.
    Given the system has a constraint extension record "R1/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "R1/renewable_share" with "members" set to [{"name": "R1/electricity", "member_class": "fuel"}]
    And the system has a constraint extension record "R1/renewable_share" with "limits" set to [{"period": "year", "value": 0.25, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/RETagFuel.csv" states the values:
      | REGION | FUEL        | YEAR | VALUE |
      | R1     | electricity | 2020 | 1     |

  Scenario: a region group emission limit gives a REGIONGROUP member and its memberships
    A record whose members name regions is a policy of a region group, and OSeMOSYS keys the
    limit of a group by `REGIONGROUP`. The leg writes the membership of each region in every
    year of the model.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system has a constraint extension record "EU/CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "EU/CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "EU/CO2" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "R2", "member_class": "region"}]
    And the system has a constraint extension record "EU/CO2" with "limits" set to [{"period": "year", "value": 2000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REGIONGROUP.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimitRegionGroup.csv" states the values:
      | REGIONGROUP | EMISSION | YEAR | VALUE |
      | EU          | CO2      | 2020 | 2000  |
    And the otoole CSV file "outputs/model/csv/RegionGroupTagRegion.csv" states the values:
      | REGIONGROUP | REGION | YEAR | VALUE |
      | EU          | R1     | 2020 | 1     |
      | EU          | R2     | 2020 | 1     |

  Scenario: a region group renewable target tags each member in its own region
    A tag of OSeMOSYS is keyed by the region of the member and not by the group, so the leg
    reads the region of a technology member from the tables that the other groups wrote and
    the region of a fuel member from the name of its bus.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system contains a ThermalStandard "WIND" on bus "R2/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 0 prime_mover "WT" fuel "OTHER"
    And the system has a constraint extension record "EU/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "EU/renewable_share" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "R2", "member_class": "region"}, {"name": "WIND", "member_class": "technology", "coefficient": 1.0}, {"name": "R1/electricity", "member_class": "fuel", "coefficient": 1.0}]
    And the system has a constraint extension record "EU/renewable_share" with "limits" set to [{"period": "year", "value": 0.4, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/RegionGroupREMinProductionTarget.csv" states the values:
      | REGIONGROUP | YEAR | VALUE |
      | EU          | 2020 | 0.4   |
    And the otoole CSV file "outputs/model/csv/RETagTechnology.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R2     | WIND       | 2020 | 1     |
    And the otoole CSV file "outputs/model/csv/RETagFuel.csv" states the values:
      | REGION | FUEL        | YEAR | VALUE |
      | R1     | electricity | 2020 | 1     |

  Scenario: a record whose type names no OSeMOSYS policy is left out
    A model's data never stops a translation, so the record goes alone and every other record
    still gives its limit.
    Given the system has a constraint extension record "HYDRO BUDGET" with "type" set to "energy_budget"
    And the system has a constraint extension record "HYDRO BUDGET" with "limits" set to [{"period": "year", "value": 500, "unit": "MWh", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "decisions.md" contains "HYDRO BUDGET"
    And the log contains "state no policy that OSeMOSYS holds"

  Scenario: an emission limit that names no pollutant is left out
    OSeMOSYS keys an emission limit by its pollutant, so a record that names none has no
    `EMISSION` member to key the limit by.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" holds no row
    And the log contains "name no pollutant"

  Scenario: a record whose sense disagrees with its policy is left out
    OSeMOSYS holds an emission limit as a ceiling alone, so a record that holds its sum above
    a right-hand side states a constraint that no parameter can hold.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "sense" set to ">="
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" holds no row
    And the log contains "hold their sum the other way"

  Scenario: a record that the leg cannot place in a region is left out
    The forward leg named each renewable target after its region and the kind of the policy,
    so a record whose name states neither has no region to key the target by.
    Given the system has a constraint extension record "TARGET" with "type" set to "renewable_share"
    And the system has a constraint extension record "TARGET" with "limits" set to [{"period": "year", "value": 0.3, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REMinProductionTarget.csv" holds no row
    And the log contains "name no region of the model"

  Scenario: a limit of a span that no OSeMOSYS parameter holds is reported
    OSeMOSYS holds a limit of one year and a limit of the model period, and it holds no limit
    of a month. The record keeps its other limits.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "month", "value": 90, "unit": "t", "investment_period": 2020}, {"period": "year", "value": 1000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" states the values:
      | REGION | EMISSION | YEAR | VALUE |
      | R1     | CO2      | 2020 | 1000  |
    And the log contains "state a span that no OSeMOSYS parameter holds"

  Scenario: a member whose region the written model does not state is reported
    A tag of a region group is keyed by the region of its member, so a technology that no
    parameter table of the written model names has no region to tag it in.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system has a constraint extension record "EU/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "EU/renewable_share" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "GHOST", "member_class": "technology", "coefficient": 1.0}]
    And the system has a constraint extension record "EU/renewable_share" with "limits" set to [{"period": "year", "value": 0.4, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/RETagTechnology.csv" holds no row
    And the log contains "name no region of the written model"

  Scenario: a region group that names a region no bus places reports it and leaves it out
    The derived set tables read every region that a parameter table names and add each one to
    the `REGION` set, so a membership row of a region that no bus places would put a region
    into the written model that nothing else of it defines.
    Given the system has a constraint extension record "EU/CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "EU/CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "EU/CO2" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "GHOST", "member_class": "region"}]
    And the system has a constraint extension record "EU/CO2" with "limits" set to [{"period": "year", "value": 2000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/REGION.csv" has 1 rows
    And the otoole CSV file "outputs/model/csv/RegionGroupTagRegion.csv" states the values:
      | REGIONGROUP | REGION | YEAR | VALUE |
      | EU          | R1     | 2020 | 1     |
    And the log contains "name no region of the written model"
    And the file "decisions.md" contains "no bus of the system places a region of this name"

  Scenario: two policies of one region group write one membership row for each region
    `RegionGroupTagRegion` is keyed by the group, the region and the year, and no column of it
    names the policy. So two records of one group state one membership between them, and the
    leg writes one row of each key. Both records state the same membership of 1, so the
    written model loses nothing and the leg reports nothing.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system has a constraint extension record "EU/CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "EU/CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "EU/CO2" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "R2", "member_class": "region"}]
    And the system has a constraint extension record "EU/CO2" with "limits" set to [{"period": "year", "value": 2000, "unit": "t", "investment_period": 2020}]
    And the system has a constraint extension record "EU/NOx" with "type" set to "primary_energy"
    And the system has a constraint extension record "EU/NOx" with "carrier_attribute" set to "NOx"
    And the system has a constraint extension record "EU/NOx" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "R2", "member_class": "region"}]
    And the system has a constraint extension record "EU/NOx" with "limits" set to [{"period": "year", "value": 500, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/RegionGroupTagRegion.csv" states the values:
      | REGIONGROUP | REGION | YEAR | VALUE |
      | EU          | R1     | 2020 | 1     |
      | EU          | R2     | 2020 | 1     |
    And the log does not contain "state another number for a key of a parameter"
    And the file "decisions.md" contains "`sienna.constraint.EU/CO2.extensions.members.R1`"
    And the file "decisions.md" contains "`sienna.constraint.EU/NOx.extensions.members.R1`"

  Scenario: a limit of a year that names no year of its own is reported
    A value that states no year of its own holds in every year of the model, so a limit of one
    year with no year would bind every year at once. The leg reports the limit instead.
    Given the system has a constraint extension record "CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "CO2" with "sense" set to "<="
    And the system has a constraint extension record "CO2" with "limits" set to [{"period": "year", "value": 1000, "unit": "t"}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/AnnualEmissionLimit.csv" holds no row
    And the log contains "state a span that no OSeMOSYS parameter holds"

  Scenario: the default run writes no REGIONGROUP file, because it declares no parameter of one
    OSeMOSYS v1.0.1 declares no `REGIONGROUP` set, and every parameter that keys by a region
    group comes from outside the core parameter set. A run that asks for the core set alone
    therefore leaves the set out with its parameters, because GNU MathProg refuses a datafile
    that names a symbol its model file does not declare.
    Given the system contains an area "R2"
    And the system contains a bus "R2/electricity" in area "R2"
    And the system has a constraint extension record "EU/CO2" with "type" set to "primary_energy"
    And the system has a constraint extension record "EU/CO2" with "carrier_attribute" set to "CO2"
    And the system has a constraint extension record "EU/CO2" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "R2", "member_class": "region"}]
    And the system has a constraint extension record "EU/CO2" with "limits" set to [{"period": "year", "value": 2000, "unit": "t", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the file "outputs/model/csv/REGIONGROUP.csv" does not exist
    And the file "outputs/model/csv/AnnualEmissionLimitRegionGroup.csv" does not exist
    And the log contains "come from outside the core OSeMOSYS parameter set"
    And the file "decisions.md" contains "and not from the core OSeMOSYS parameter set"

  Scenario: a member of a class that no key column holds is reported
    OSeMOSYS keys a tag of a policy by a region, a fuel or a technology, so a member of
    another class names no column of the written model.
    Given the system has a constraint extension record "R1/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "R1/renewable_share" with "members" set to [{"name": "SOMETHING", "member_class": "generator", "coefficient": 1.0}]
    And the system has a constraint extension record "R1/renewable_share" with "limits" set to [{"period": "year", "value": 0.4, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model"
    Then the pipeline exit code is 0
    And the log contains "name a member that no tag of the policy holds"
    And the file "decisions.md" contains "OSeMOSYS holds no tag of this policy for a member of this class"

  Scenario: two policies that weight one member differently both count the whole member
    `RETagTechnology` is keyed by the region of the member and by the member, and no column of
    it names the policy. A target of one region and a target of a region group can both name
    one technology of that region. The OSeMOSYS model file declares the tag binary, so each
    policy counts the whole of the member and the two agree on 1.
    Given the system contains a ThermalStandard "WIND" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 0 prime_mover "WT" fuel "OTHER"
    And the system has a constraint extension record "R1/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "R1/renewable_share" with "members" set to [{"name": "WIND", "member_class": "technology", "coefficient": 1.0}]
    And the system has a constraint extension record "R1/renewable_share" with "limits" set to [{"period": "year", "value": 0.4, "unit": "fraction", "investment_period": 2020}]
    And the system has a constraint extension record "EU/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "EU/renewable_share" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "WIND", "member_class": "technology", "coefficient": 0.5}]
    And the system has a constraint extension record "EU/renewable_share" with "limits" set to [{"period": "year", "value": 0.6, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/RETagTechnology.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | WIND       | 2020 | 1     |
    And the log contains "state a coefficient that a tag of the written model cannot hold"
    And the file "decisions.md" contains "declares this tag binary and refuses another number"
    And the log does not contain "state another number for a key of a parameter"

  Scenario: a weight of 0 on one policy does not hide the weight of another
    A value that equals the default of its parameter needs no row, so it writes none. The rule
    that keeps one value for each key reads the values that write a row, so a weight of 0 on
    the first policy leaves the weight of the second to reach the written model.
    Given the system contains a ThermalStandard "WIND" on bus "R1/electricity" with base_power 100 rating 100 active_power_min 0 active_power_max 100 marginal_cost 0 prime_mover "WT" fuel "OTHER"
    And the system has a constraint extension record "R1/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "R1/renewable_share" with "members" set to [{"name": "WIND", "member_class": "technology", "coefficient": 0.0}]
    And the system has a constraint extension record "R1/renewable_share" with "limits" set to [{"period": "year", "value": 0.4, "unit": "fraction", "investment_period": 2020}]
    And the system has a constraint extension record "EU/renewable_share" with "type" set to "renewable_share"
    And the system has a constraint extension record "EU/renewable_share" with "members" set to [{"name": "R1", "member_class": "region"}, {"name": "WIND", "member_class": "technology", "coefficient": 0.5}]
    And the system has a constraint extension record "EU/renewable_share" with "limits" set to [{"period": "year", "value": 0.6, "unit": "fraction", "investment_period": 2020}]
    When I write the Sienna system out as an otoole model in "outputs/model" with every parameter
    Then the pipeline exit code is 0
    And the otoole CSV file "outputs/model/csv/RETagTechnology.csv" states the values:
      | REGION | TECHNOLOGY | YEAR | VALUE |
      | R1     | WIND       | 2020 | 1     |
    And the log does not contain "state another number for a key of a parameter"
    And the log contains "state a coefficient that a tag of the written model cannot hold"
