# What an OSeMOSYS model loses on the way to Sienna

## What this document is for

tz-oss-interop translates an OSeMOSYS model into Sienna. Two pipelines do it, and this document
covers both:

- `osemosys-csv-to-sienna` writes a **Sienna system**: the fleet of one model year, which
  PowerSimulations.jl dispatches.
- `osemosys-csv-to-sienna-investments` writes the same system, and a **Sienna Investments
  Portfolio** beside it: the technologies that a plan may build over every year in scope, which
  PowerSystemsInvestments.jl expands.

The TZ-format pipelines, `tz-osemosys-to-sienna` and `tz-osemosys-to-sienna-investments`, run
the same steps, so each entry applies to them too.

One more pipeline runs the other way, and the last section of this document covers it:

- `sienna-to-osemosys-csv` reads a Sienna system and writes an **otoole CSV model** again. A
  value that the way out loses never comes back, so each entry above applies to the way back
  too. [The way back to OSeMOSYS](#the-way-back-to-osemosys) gives the losses of the way back
  alone.

An OSeMOSYS model states more than either document holds, and the two solvers state different
mathematics from OSeMOSYS. This document gives one entry for each loss. Each entry gives four
things:

| Column | What it holds |
| --- | --- |
| OSeMOSYS data | The set, the parameter or the rule of your model. The default name comes first, then the canonical name in brackets. |
| What happens to it | What the translation or the solve does with it |
| Cause | One of the causes below, and the reason |
| Effect | What the loss changes in the dispatch or in the expansion |

Read it before you trust a number from a solve of a translated OSeMOSYS model.

## The words this document uses

| Word | What it means |
| --- | --- |
| **The operations year** | The model year whose fleet the Sienna system holds |
| **The operations mode** | The operating mode whose values the system uses: mode `1` when the model holds it |
| **A representative day** | One day of 24 hours that stands for a number of days of the year, its weight |
| **The dispatch** | A PowerSimulations.jl solve of the Sienna system |
| **The expansion** | A PowerSystemsInvestments.jl solve of the portfolio |
| **The PyPSA dispatch** | A PyPSA solve of the network that the `sienna-to-pypsa` pipeline writes from the Sienna system and its `extensions.json` |
| `extensions.json` | A file that tz-oss-interop writes beside `system.json`. It holds values that Sienna has no field for, under the names of the PyPSA attributes with the same meaning. Sienna does not read it. |
| `decisions.md` | A file that tz-oss-interop writes beside the output of each run. It names each component and each value that the run leaves out, with the reason. |

## The causes

Each entry names one cause:

| Cause | Meaning |
| --- | --- |
| **translation** | The translation loses something. The reason is one of three: SiennaSchemas has no field for it, the rule of this translator leaves it out, or the scope of the translation is electricity only. A value that SiennaSchemas has no field for is in `extensions.json` when its component is electricity, so only the solve loses it. |
| **mathematics** | The two models state different mathematics. The data reaches Sienna, and the solve uses it in another way. |
| **optimum** | The solver found a different optimum among equal ones. |

An effect "on a large published model" comes from the benchmark run of a published OSeMOSYS
model of 78 countries over 35 years. The case studies under [`docs/case_studies/`](../case_studies/)
give the measured numbers. [The comparison of that model](../case_studies/aetos-comparison.md)
gives each difference from the published results, and its cause.

## The short version

| Group | Entries | What to know |
| --- | --- | --- |
| [The four structural losses](#the-four-structural-losses) | 4 | No network, no unit commitment data, no time order inside a timeslice, one year of fleet. No version of this translator can carry them. |
| [What the system has no component for](#what-the-system-has-no-component-for) | 8 | The system holds electricity only. `extensions.json` holds the fuels that are not electricity as PyPSA components. |
| [Operating modes](#operating-modes) | 6 | The system uses one mode for each technology. `extensions.json` holds the other modes, and the dispatch does not run them. |
| [Costs and prices](#costs-and-prices) | 6 | The fuel price comes from one producer that can run in the year. A line has no cost, and the Sienna solve applies no loss of a line. A conversion between two electricity fuels is a line, so the Sienna dispatch does not apply the conversion loss, about 400 TWh. A PyPSA dispatch applies it. |
| [Limits on activity and energy](#limits-on-activity-and-energy) | 5 | No annual limit on energy reaches a Sienna dispatch. This is the largest single effect on the dispatch. The `sienna-to-pypsa` leg gives the limits of the year to a PyPSA dispatch. |
| [Storage](#storage) | 7 | A storage is rated on its electricity output, and it cycles in time order. |
| [Time](#time) | 5 | The weights round, and a model with no day structure loses its time order. |
| [Policy](#policy) | 3 | No emission limit, no renewable target and no reserve margin reaches a dispatch. `extensions.json` holds each one. |
| [Units and defaults](#units-and-defaults) | 4 | A cost for each unit of capacity, and a capacity limit of a record, convert without `CapacityToActivityUnit`. A non-zero default of a ratio is not applied. |
| [The portfolio](#the-portfolio) | 11 | One value for each candidate where OSeMOSYS states one for each year. A cap only for one pollutant that each emitting technology of the portfolio emits. |
| [The expansion solve](#the-expansion-solve) | 11 | Some entries are open. |
| [Differences that are not a loss](#differences-that-are-not-a-loss) | 8 | A comparison against published results also differs where nothing is lost. |
| [What a PyPSA dispatch holds](#what-a-pypsa-dispatch-holds) | 21 | A PyPSA network holds the annual bounds of a generator, the cost of a line, the loss of a line and the fuels that are not electricity. The other limits of Sienna stay. |
| [Losses that the report does not name](#losses-that-the-report-does-not-name) | 5 | These losses leave no event in `decisions.md`. |
| [The way back to OSeMOSYS](#the-way-back-to-osemosys) | 14 | The written model states one year of values in every year, one timeslice for each hour, and its own units. A value that the way out folded into another comes back folded. |

---

## The four structural losses

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| The connections between locations. OSeMOSYS states no electrical network, only a technology that moves a fuel from one location to another. | Each connection becomes a `TwoTerminalGenericHVDCLine`. The system has no `Line`, no impedance and no reference bus. | translation: OSeMOSYS has no data for an AC network. | The system is a transport model. It solves with the network model `copperplate`, because `dcp` needs AC branches. No flow follows the physics of a network. |
| Unit commitment data. OSeMOSYS states no start cost, no minimum stable level, no minimum up or down time and no ramp rate. | `ramp_limits` and `time_limits` are empty. `active_power_limits.min` is 0. `decisions.md` records each field as `NOT_MAPPED`. | translation: OSeMOSYS has no source for it. | A solve with exact unit commitment has nothing to apply. A thermal plant can run at any output from 0 to its limit, and change it in one hour. |
| The time order inside a year. OSeMOSYS states energy over a `TIMESLICE`, which is a share of the year and not an hour. | The step builds one representative day for each season and day type, and joins the days from 1 January. | mathematics: OSeMOSYS balances energy over each timeslice. PowerSimulations.jl dispatches over hours in time order. | A chronological constraint has no source in the model. The dispatch applies its own time order: a storage carries its level from one day to the next, and the next day stands for other days of the year. |
| The investment decisions of the model years. The Sienna system holds the `ResidualCapacity` (`residual_capacity`) of the operations year. | The capacity that the plan builds, in that year and in each other year, does not reach the system. | translation: the canonical stage reads no OSeMOSYS results, so an optimised capacity has no source. | The fleet can be short of the peak at one location. On a large published model, the published solve builds 3.1 GW of power plants in the first year, of which 2.5 GW is one wind plant. The dispatch has no such plant. |

## What the system has no component for

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| A fuel that is not electricity, and its `fuel_supply`, `conversion` and pipeline technologies | No Sienna component. The `bus`, `generator` and `conversion` records of `extensions.json` hold them as PyPSA buses, generators and links, one for each mode. The fuel cost rule still prices the fuel of a Sienna plant. | translation: Sienna holds electricity only. | In the Sienna dispatch, a limit on a fuel, for example the gas that a region can import, does not limit the plants that burn it. A PyPSA network of the same translation holds the annual limit of a mode that takes in no fuel, because it becomes a `Generator`. The annual limit of a mode that takes in a fuel, for example a pipeline or a terminal, binds nothing, because that mode becomes a `Link`, and a PyPSA `Link` has no `e_sum_min` or `e_sum_max`. On a large published model, 85 such bounds bind nothing. [The open decisions of the comparison](../case_studies/aetos-comparison.md#open-decisions) give the option to apply them in the solve. |
| Two modes of one fuel technology, for example the two directions of a pipeline | Each mode is a component of its own, and each can run at the whole capacity of the technology. | translation: a PyPSA component runs one set of ratios. | The two modes together can move twice the capacity. A flow in both directions at one time only loses energy, so a solve does not choose it. |
| The capital cost, the fixed cost and the life of a technology of a fuel that is not electricity | No record holds them. The report of the parameters that no step applies names them. | translation: a dispatch builds no capacity of a fuel at a cost. | A fuel technology with residual capacity and a capital cost keeps its residual capacity. One with no capital cost is extendable at no cost. |
| A technology of kind `export` | No component. An export of electricity has a `conversion` record with no `bus1`. | translation: the system has no component that takes energy out of the model. | An export of electricity is a demand that the system does not hold. |
| A trade route of an electricity fuel: `TradeRoute` (`transport_route`) and the other trade parameters | No Sienna component. A `conversion` record of `extensions.json` holds it, with the ends `<region>/<fuel>`, which are the buses of the fuel. The `sienna-to-pypsa` leg builds a link where the network holds both buses. | translation: the step reads a route as a record only. | The Sienna dispatch moves no energy on the route. |
| `AccumulatedAnnualDemand` (`accumulated_annual_demand`) and `SpecifiedAnnualDemand` of a fuel that is not electricity | A `load` record of `extensions.json` on the bus of the fuel. An accumulated demand is flat over the year. | translation: Sienna holds electricity only. | None on the Sienna dispatch. A PyPSA network meets the demand in each hour, where OSeMOSYS meets an accumulated demand over the year. |
| A technology with no kind | Its records of `extensions.json`, where a fuel of its flows is not electricity. | translation: no kind fits it, often because it moves a fuel between two locations. | Its energy is not in the Sienna system. |
| A storage of a fuel that is not electricity, and a trade route of a fuel that is not electricity | Not translated. The storage step and the report of the parameters that no step applies name them. | translation: no record kind of this translation holds them. | The fuel cannot shift in time or move between regions. |
| The position of a region | OSeMOSYS states none. A `REGION` is a name and nothing else, and the model file holds no latitude and no longitude. | source: the format has no geography. | A PyPSA network of this translation gives every bus PyPSA's own position of `x = 0.0, y = 0.0`, so a tool that draws the network on a map puts every bus at one point. A model that comes from PLEXOS or from PyPSA carries the position of each bus in the `bus` record of `extensions.json`, and an OSeMOSYS model carries none. |

## Operating modes

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| The values of a generator at a mode other than the operations mode | The `operating_modes` of the generator record in `extensions.json` hold the cost, the ratios and the emission rates of each other mode, for each MWh of its activity. | translation: a Sienna generator runs one cost curve and one set of ratios. | A plant that can switch to a cheaper or a cleaner mode cannot switch. |
| A mode of a transport technology that puts out electricity at one end and takes in no electricity, which is an import from outside the model | It becomes a `ThermalStandard` at the bus of that end, with the fuel `OTHER` and the prime mover `OT`. It rates at the residual capacity of the line × `CapacityToActivityUnit` / 8760 h × the output ratio of the mode, and pays the cost and the emission penalty of the mode. The `operating_modes` of the line record still hold the mode. | translation: a line holds one direction and its flow back, so the import cannot be a mode of the line. | The import can happen in the dispatch. On a large published model, 21 lines to neighbours outside the model each get an import generator, about 37.8 GW in total. The import generators make 5.2 TWh in the Sienna dispatch and 5.5 TWh in the PyPSA dispatch. The published solve imports 69.4 TWh through the 21 lines. A test copy of the PyPSA network forces each import generator to its published import of the year, 69.6 TWh in total. Its objective rises by 20.2 million USD, which is 0.32 USD for each extra MWh. The import costs 135 USD/MWh, and the plants that it replaces cost almost as much. So the dispatch has many solutions of almost the same cost, and the solver chooses one with little import: the cause of this difference is the optimum. |
| Two or more import modes of one transport technology | Each becomes a `ThermalStandard` at the whole capacity of the line. `decisions.md` records the capacity of the line as `NOT_MAPPED`, and one warning names three lines. | translation: the system has no component that limits the sum of two generators. | The import generators of one line together can put out more than the line can carry. OSeMOSYS shares the capacity among the modes. |
| A mode of a transport technology that is neither the flow back nor an import | The `operating_modes` of the line record hold it, and one warning names three lines. | translation: a line holds one direction and its flow back. | The line does not run the mode. |
| The loss and the cost of the flow back of a line, when they differ from those of the operations mode | The line applies the loss and the cost of the operations mode in both directions. `decisions.md` records the loss and the cost of the flow back as `NOT_MAPPED`, and one warning names three lines. The ratios of the flow back are in the `operating_modes` of the line record. | translation: a Sienna line states one loss, and its record states one cost. | None in the Sienna dispatch, because the solve applies no loss and no cost of a line (refer to [Costs and prices](#costs-and-prices)). The PyPSA dispatch applies the loss and the cost of the operations mode to the flow back. |
| Two or more modes that flow back on one line | The first mode in number order applies. The `operating_modes` of the line record hold the others. | translation: a line holds one flow back. | The line uses the ratios of the first mode only. |

## Costs and prices

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| The price of a fuel. OSeMOSYS prices a fuel by the technologies that make it, with their limits. | A plant pays the `VariableCost` (`variable_operation_cost`) of the cheapest `fuel_supply` technology of the fuel in its region that can run in the operations year, for each unit of the fuel. A producer can run when it has residual capacity or the model builds it at no cost, its `AvailabilityFactor` is above 0, and its annual activity upper limit is not 0. A plant whose fuel has producers, and none of them can run, is left out. `decisions.md` names it, and one warning names three. A pipeline is not a producer. | translation: a Sienna cost curve states one price. The rule of this translator chooses one producer. | When the cheapest producer has a limit, the true price is higher, so the plant runs too cheaply. A backstop or an import technology with no capacity in the year and a capital cost cannot run, so it sets no price. The plant then pays the price of another producer that can run, or it is left out. The effect of this rule on a large published model is not measured. |
| The other costs of a producer: its capital cost, its fixed cost and the fuels that it takes in | Not in the fuel price | translation: the rule chooses the producer by its variable cost and the penalty of its emissions, and the price holds the variable cost only. | The fuel price is lower than the full cost of the fuel. |
| `VariableCost` of an `AggregateTransportTechnology` | It goes to `marginal_cost` of the `controllable_line` record of `extensions.json`. The `sienna-to-pypsa` leg writes it as `Link.marginal_cost`, so a PyPSA dispatch applies it. | translation: `TwoTerminalGenericHVDCLine` has no cost field. | Trade is free. With the loss below, this is most of the difference in trade: on a large published model, about 815 TWh in the dispatch against about 390 TWh published. |
| The loss of a line, `1 − output ratio / input ratio`. A transport technology and a `conversion` between two electricity fuels, for example a transmission or distribution step, are lines. | The system states it in `loss`. The solve uses `HVDCTwoTerminalLossless`, which ignores it, and a `copperplate` solve ignores the lines. The `sienna-to-pypsa` leg writes it as `Link.efficiency`. It writes a two-way line as two one-way links, so a PyPSA dispatch applies the loss in each direction. | mathematics: the solve formulation is lossless. | Trade loses nothing, so a line carries more than in OSeMOSYS. A conversion loses nothing, so the Sienna dispatch does not make the electricity that it loses. On a large published model this is about 400 TWh of a 4,100 TWh year, the largest part of the difference in production. |
| `FixedCost` (`fixed_cost`) of a generator or a storage | It goes to `fom_charge_per_mw_year` in `extensions.json`. `operation_cost.fixed` is 0. | translation: OSeMOSYS charges a fixed cost on capacity. A dispatch cannot change capacity. | None on the dispatch. The objective holds no fixed cost. |
| `VariableCost` of a `RenewableNonDispatch` | `NOT_MAPPED` | translation: the type has no `operation_cost`. | None on the dispatch, because the output is fixed. |

## Limits on activity and energy

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| `TotalTechnologyAnnualActivityLowerLimit` (`total_technology_annual_activity_lower_limit`) and `TotalTechnologyAnnualActivityUpperLimit` (`total_technology_annual_activity_upper_limit`) | They go to `e_sum_min` and `e_sum_max` of the generator record of `extensions.json`, in MWh of output for each year. `decisions.md` records each limit of a technology with no record, and one warning names three. The `sienna-to-pypsa` leg writes the value of the operations year as `Generator.e_sum_min` and `e_sum_max`, weighted by the representative days, so a PyPSA dispatch applies it. | translation: a Sienna system has no field for a limit on the energy of a year. | The largest single effect on the dispatch. On a large published model, 24 gas plants must make about 450 TWh. The dispatch gives them 73.8 TWh. Gas combined cycle makes about 220 TWh against about 550 TWh published, and coal makes more. |
| `TotalTechnologyModelPeriodActivityLowerLimit` / `UpperLimit`, `TechnologyActivityByModeLowerLimit` / `UpperLimit`, `TechnologyActivityDecreaseByModeLimit` | The record of the component holds them: `e_sum_min_horizon`, `e_sum_max_horizon` and the bounds of `operating_modes`. `decisions.md` records each one of a technology with no record, and one warning names three. | translation: SiennaSchemas has no field for them. | The dispatch is free of these limits. |
| `AvailabilityFactor` (`availability_factor`) | The step applies it in each hour, as a derate. | mathematics: OSeMOSYS states it as a limit on the energy of the year. A dispatch has no such limit. | A plant cannot reach its full output in a peak hour. On a large published model, the effect is small: about 1 TWh less nuclear. |
| `CapacityFactor` (`capacity_factor`) of a storage technology or a transport technology | A companion parquet beside `extensions.json` holds the factor of each hour: `storage.parquet` or `controllable_lines.parquet`. | translation: a storage and a line take their `availability_factor` as one derate for every hour, and no factor for each timeslice. | The storage or the line can use its capacity × its `availability_factor` in each hour. |
| The minimum stable level of a thermal plant | `active_power_limits.min` is 0. | translation: OSeMOSYS states none. | A thermal plant can run at any output. |

## Storage

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| The capacity of a storage technology. OSeMOSYS states it on its activity. | `base_power` is the residual capacity × `CapacityToActivityUnit` / 8760 h × the electricity output ratio of the discharging technology. | mathematics: Sienna rates a storage on its electricity output. | The installed capacity of a storage is lower than the published value by the output ratio. On a large published model, pumped storage is about 9 GW lower. |
| The storage balance. OSeMOSYS balances a storage over its timeslices, and `StorageBalanceDay`, `StorageBalanceSeason` and `StorageBalanceYear` can add a balance over a day, a season or a year. | A storage that states a flag of 1 ends the operations horizon at the level where it starts: `storage_target` is its initial level, with a penalty on each side. Inside the horizon, the dispatch carries the level from one representative day to the next, so a balance over a day or a season does not hold. The storage record holds the three flags. The `sienna-to-pypsa` leg writes `StorageBalanceYear` as `StorageUnit.cyclic_state_of_charge_per_period`, which PyPSA applies only to a cyclic unit. | mathematics: the dispatch runs the days in time order. | A storage cycles more. On a large published model, pumped storage puts out about 9 TWh in the dispatch against 48.1 GWh published. |
| A storage that two or more technologies or modes charge, or discharge | Left out | translation: a Sienna storage takes its power from one technology in each direction. | Its capacity is lost. |
| A storage with no `ResidualStorageCapacity` (`residual_storage_capacity`) in the operations year | Left out | translation: it holds no energy. | Its power is lost. On a large published model, one battery of about 0.4 GW states 0 energy. |
| The default 999 of `residual_storage_capacity` | A storage with no row takes 999 units of energy, as OSeMOSYS gives it. | translation: the translator uses the value as it is. | A storage with power and no stated energy has a very large energy capacity. On a large published model, no such storage has power in the first year. |
| An `input_activity_ratio` below 1 at the charge mode | `efficiency.in` is `technology_to_storage` / the ratio, which is above 1. | translation: the rule of this translator divides by the ratio. | The storage takes in more energy than it draws. |
| `StorageLevelStart` (`storage_level_start`) | The step uses it as the level at the start of the operations year. | translation: OSeMOSYS states it for the start of the model period. | The first hours of a later year start from that level. |

## Time

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| A daily time bracket that is not a whole number of hours | It is rounded to a whole hour when it is within 0.05 h. `decisions.md` records each rounding. | translation: the dispatch runs in whole hours. | The weights of the days add up to a little more or less than 365 days. On a large published model, 365.02 days, so the demand of the year is 0.006 % high. |
| A model that states no day structure, or a structure that does not make days of 24 hours | Each timeslice becomes one hour, in set order. One warning names the reason. | translation: no day of 24 hours can stand for the timeslices. | The series lose their time order. A storage then cycles between unrelated hours. |
| Demand in a timeslice whose `YearSplit` (`year_split`) is 0 | Left out, and `decisions.md` names it | translation: the timeslice holds no hour. | That demand is lost. |
| The timeslices of a day that give different weights | The day takes the mean of the weights. The MW of a load in each timeslice multiplies by the weight of the timeslice / the weight of the day. `decisions.md` gives the values. | translation: a representative day has one weight. | Each load keeps its energy in the year. The hours of the year do not add up to 8760, so a plant can make more or less energy in a timeslice than in OSeMOSYS. |
| The representative days of the years after the first year, in the portfolio | Each series of a later year uses the days of the first year, moved to 1 January of its own year. `extensions.json` holds the days of the first year. | translation: a `representative_period` record has no year. | A later year whose `YearSplit` or `DaySplit` differs from the first year uses the lengths of the first year. Each load keeps its energy in the year. |

## Policy

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| `AnnualEmissionLimit` (`annual_emission_limit`) and `ModelPeriodEmissionLimit` (`model_period_emission_limit`) in the dispatch | A `constraint` record of `extensions.json` holds them. No step applies them to the system. | translation: an operations system has no emission cap. | None on a model whose limits do not bind in the operations year. On a large published model, no limit binds in the first year. |
| `REMinProductionTarget` (`generation_fraction_requirement`), `RETagFuel`, `RETagTechnology` | A `constraint` record holds them. | translation: this translator writes no `EnergyShareRequirements`. | No renewable target binds. |
| `ReserveMargin` (`reserve_margin`), `ReserveMarginTagFuel`, `ReserveMarginTagTechnology` | A `constraint` record holds them, when a tag states a value. | translation: this translator writes no reserve requirement. | No reserve margin binds. |

## Units and defaults

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| `CapacityToActivityUnit` (`capacity_to_activity_unit`) | The record of each component holds it, in MWh for each MW. Each component, each record of a fuel that is not electricity and each candidate of the portfolio rates its capacity with it: capacity × `CapacityToActivityUnit` / 8760 h. A capital cost, a fixed cost, the capacity limits and the growth values of a record, and a trade route, convert with `units: capacity`. | translation: the rule of this translator. | A model whose `CapacityToActivityUnit` does not agree with `units:` gives these values a scale that differs from the rating of the component. No check finds it today. |
| A default other than 0 of `InputActivityRatio`, `OutputActivityRatio` or `EmissionActivityRatio` | Not applied. `decisions.md` records it, and one warning names it. | translation: such a default gives every technology the ratio for every fuel and every mode. | A ratio that the model states only by its default is lost. |
| A currency code | The step applies the scale of the currency, for example `million`, and no other conversion. | translation: the translator converts no currency. | A model in euros reads as a model in dollars. |
| A default of `TotalTechnologyAnnualActivityLowerLimit` above 0, or of the upper limit at 0 or above | The bounds in `extensions.json` read the stated rows only. | translation: the rule of this translator. | A bound that the model states by its default is not in the record. |

## The portfolio

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| `CapitalCost` (`capital_cost`) of each year | `capital_costs` holds the cost of the earliest year in which a plan can build the candidate at a cost above 0. `extensions.json` holds each year. | translation: a capital cost curve has no year. | A cost that falls over the years is the cost of one year in the expansion. |
| `FixedCost` (`fixed_cost`) and the variable cost of each year | The portfolio holds the first year. `extensions.json` holds each year. | translation: `operation_costs` has no year. | A fuel price or a penalty that changes by year is the price of the first year. |
| The capacity limits of an `AggregateTransportTechnology` | The portfolio holds the smallest minimum and the largest maximum of the years in scope. A year that states no maximum gives no maximum. `extensions.json` holds each year. | translation: the type holds one bound. | A limit that changes by year does not change. A maximum that falls by year binds at its largest value. |
| The electricity ratios of each year | The portfolio reads the ratios of the priced year of each candidate. | translation: the rule of this translator. | A technology whose efficiency improves by year keeps the efficiency of the first year. |
| `AnnualEmissionLimit` of a pollutant that only some technologies of the portfolio emit, for example a pollutant of one region | It goes to a `constraint` record of `extensions.json`. `decisions.md` records each one. | translation: `CarbonCaps` names no region and no pollutant, so it limits the whole portfolio. | No limit binds. On a large published model, each pollutant belongs to one country, so no limit reaches the portfolio. |
| `AnnualEmissionLimit` of a second pollutant that each emitting technology of the portfolio emits | Only the first such pollutant, in name order, becomes `CarbonCaps`. The `constraint` record holds the limits of each other one. `decisions.md` records each one, and one warning names them. | translation: `CarbonCaps` names no pollutant, so two caps would limit the same emissions. | The limit of the second pollutant does not bind. |
| `ModelPeriodEmissionLimit` of the pollutant that gets a cap | `NOT_MAPPED` in the portfolio, and one warning. The `constraint` record holds it. | translation: `CarbonCaps` holds one year. | That limit does not bind. |
| A limit on the energy capacity of a storage | None | translation: the canonical stage states none. | `capacity_limits_energy` is absent. |
| The variable cost of a storage candidate, and of a transport candidate | Not in the portfolio. The `technology` record of a transport candidate holds it for each year. | translation: `AggregateTransportTechnology` has no operation cost, and the storage candidate states its fixed cost only. | The expansion runs them at no cost. |
| `TotalAnnualMinCapacityInvestment`, `CapacityAdditionalMaxGrowthRate`, `CapacityAdditionalMinGrowthRate`, `CapacityAdditionalMaxFloor` | The `technology` record holds them for each year. `decisions.md` records each one of a technology that is not a candidate. | translation: SiennaSchemas has no field for a limit on the build of one year. | The expansion can build any amount in one period. |
| A plant of the base system that is not a candidate | In no technology. | translation: the rule of this translator gives a plant to the candidate of the same name only. | The expansion leg adds such a plant as a technology of its own. Refer to [The expansion solve](#the-expansion-solve). |

## The expansion solve

These entries come from the leg `sienna-to-power-systems-investments` and from
PowerSystemsInvestments.jl at the pinned commit `8bfed9f`.
[Running a capacity expansion](../developer_documentation/capacity-expansion.md) gives the
detail.
[The existing fleet of an OSeMOSYS plan](../developer_documentation/capacity-expansion.md#the-existing-fleet-of-an-osemosys-plan)
gives the rules for an existing plant.

| OSeMOSYS data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| The capacity limits of each year | The leg writes one limit for a supply technology: the largest maximum of the years, and no minimum. It writes a minimum of 0 for a transport technology. `decisions.md` records each minimum that it leaves out, and one warning names the transport technologies. | mathematics: the package holds one limit, and reads `min` as a floor on the build of each period. It never reads the minimum of a transport technology. | A limit that falls by year does not fall. A minimum does not bind. |
| `CarbonCaps` | It reaches the package with its `target_year`. The package builds no constraint from it. | mathematics: the package builds a constraint from `EnergyShareRequirements` only. | No cap binds. |
| `line_loss` | The leg writes 0. `decisions.md` records the stated loss. | mathematics: the package takes the loss at the end region of a flow that can be negative, so a flow back makes energy. | Trade loses nothing. |
| The direction of a transport technology | The flow goes both ways. | mathematics: the package lets a transport technology flow both ways. | A one-way connection carries energy back. |
| The retirement of the fleet. OSeMOSYS reduces the residual capacity of each year. | The package holds the existing capacity of the first year in every period. | mathematics: the package reads no retirement. | A plant that the model retires stays in the expansion. |
| An existing storage, an existing `RenewableNonDispatch` and an existing line | Left out of the plan. One warning names each one. | mathematics: the package attaches no such device. | The expansion builds again what exists. |
| The availability of a thermal candidate | Not read. One warning names each one. | mathematics: the package reads a profile for `RenewableDispatch` and `HydroDispatch` only. | A thermal plant runs at its whole capacity in every hour. |
| A `SupplyTechnology` of a type that has no model in the adapter, for example `RenewableNonDispatch` | Left out of the plan. The adapter warns. | mathematics: the adapter sets no formulation for the type. | That candidate cannot be built. |
| The years between two investment periods | They carry no operations. The weights do not change. | mathematics: the package counts the operations of the year of each period only. | The operating cost of the plan is lower than in OSeMOSYS, which counts each year. |
| A capacity limit or a unit size that the portfolio does not state | The leg writes the default of the package, for example a maximum of 1e8 MW. | mathematics: the reader refuses a null. | None. The default binds nothing. |
| The emissions of the expansion | The results pipeline `power-systems-investments-to-results` writes no `emissions` rows. | translation: the solve results state no emissions. | A comparison of emissions has one side only. |

## Differences that are not a loss

A comparison of a solve against published results differs for these reasons too:

| Difference | Cause | Effect |
| --- | --- | --- |
| The published emissions count the pollutant of each fuel that enters a region: extraction, imports, and pipelines that move a pollutant between two regions. | translation: Sienna holds electricity only, so the Sienna emissions are those of the power plants, with the fuel that each burns. A PyPSA network of the same translation holds the fuels, and counts the emissions of each component. | On a large published model, about 560 Mt of the published emissions are not from electricity, and two transit countries state negative emissions. With the fuels that are not electricity (step 3 of the comparison), the PyPSA dispatch gives 1,441 Mt against 1,459 Mt published. The whole translation (step 4) gives 1,702 Mt. |
| The published emissions of a pollutant in two or more regions | translation: the Sienna system keys an emission rate by the pollutant alone, so `aetos-to-results` sums `AnnualEmissions` over the regions. | A comparison of emissions gives one row for each pollutant, and no row for each region. |
| The published emissions of a translation with a scope of `locations` | translation: `AnnualEmissions` states one value for each region, and the scope keeps locations, so `aetos-to-results` keeps the emissions of each whole region. The emissions do not follow the scope. | Where a region holds locations outside the scope, the published side counts more emissions than the plants that the translation keeps. |
| The installed capacity of a plant or a line | translation: the published side states the capacity of the activity. The Sienna side states the electricity rating: for a plant the residual capacity × the electricity output ratio, and for a line the residual capacity × `availability_factor` × the electricity input ratio. | When a ratio or an `availability_factor` is not 1, the two `installed_capacity` rows differ by that factor. A storage differs by its output ratio, as [Storage](#storage) says. A line whose limit is a stand-in that never binds has no Sienna row. |
| The objective | mathematics: the published objective is the discounted cost of the whole model period. The dispatch objective is the cost of its hours, with no weight. | The two objectives do not compare. |
| Plants with the same cost | optimum: the solver can give the whole output to one plant of a set of plants with one cost. | On a large published model, the output of 19 gas plants at one cost goes to one of them. The total is the same. |
| The flow on lines with no cost and no loss | optimum: many flows give the same objective. | The trade of one line can differ from one solve to the next. The total of the system is the same. |
| The variable cost of a `RenewableDispatch` | mathematics: PowerSimulations.jl puts it in the objective with a negative sign, as a reward for output. | The objective is lower. On a large published model, by about 150 million USD in a year. |

## What a PyPSA dispatch holds

The `sienna-to-pypsa` pipeline turns the Sienna system into a PyPSA network. It reads the
values of `extensions.json`, and gives each value that PyPSA has an attribute for to that
attribute. Each other value goes on, unchanged, to the `extensions.json` of the network.
[The Sienna to PyPSA mapping](translation-from-sienna-to-pypsa.md) gives each field.

This table gives each entry above whose cause is a limit of Sienna: a field that SiennaSchemas
does not have, or a formulation of PowerSimulations.jl. "Holds it" tells you if the PyPSA
network of the same translation holds the OSeMOSYS data. The measured effects come from the
same large published model, in the first year. The pipeline reads a Sienna system and not a
portfolio, so the entries of [The portfolio](#the-portfolio) and
[The expansion solve](#the-expansion-solve) are not in the table.

| Entry | Holds it | Measured effect |
| --- | --- | --- |
| [The time order inside a year](#the-four-structural-losses) | No. PyPSA also dispatches the hours in time order. | Not measured |
| [A technology of kind `export`](#what-the-system-has-no-component-for) | No. The `conversion` record has no `bus1`, so it goes on to `extensions.json`. | Not measured |
| [The values of a generator at another mode](#operating-modes) | No. The `operating_modes` go on to `extensions.json`. A PyPSA generator has one `marginal_cost`. | Not measured |
| [An import mode of a transport technology](#operating-modes) | Yes. The import generator becomes a PyPSA `Generator`. Its carrier `import` comes from the generator record of `extensions.json`, so the leg needs that sidecar. | 21 generators of about 37.8 GW in total. They make 5.5 TWh, against 5.2 TWh in the Sienna dispatch and 69.4 TWh in the published solve. |
| [The loss and the cost of the flow back of a line](#operating-modes) | Partly. The reverse link of a line that flows both ways takes the `efficiency` and the `marginal_cost` of the operations mode. The ratios of the flow back go on to `extensions.json`. | Not measured |
| [Two or more modes that flow back on one line](#operating-modes) | No. The reverse link uses the values of the line. | Not measured |
| [The price of a fuel](#costs-and-prices) | Yes, for a plant whose fuel has a bus and that states no annual bound. The plant becomes a `Link` that draws its fuel from the bus, and the network prices the fuel. A plant with an annual bound stays a `Generator` at the Sienna price, because a `Link` has no `e_sum_min`. | On the large published model, 539 plants draw their fuel from a bus, and the 24 gas plants with a bound stay generators. |
| [A fuel that is not electricity, and its technologies](#what-the-system-has-no-component-for) | Partly. The network holds a bus for each fuel, a generator for each supply, a link for each mode that moves or converts a fuel, and a load for each demand. The annual bound of a link binds nothing. | With this entry (step 3 of the comparison), the emissions are 1,441 Mt, against about 760 Mt before and 1,459 Mt published. The objective of the 96 hours rises from 1.85 × 10⁹ to 5.11 × 10⁹ USD, because it pays for the gas demand. |
| [The demand for a fuel that is not electricity](#what-the-system-has-no-component-for) | Yes. Each demand becomes a `Load` on the bus of its fuel. | The gas demand is 3,709 TWh in the year. |
| [`VariableCost` of an `AggregateTransportTechnology`](#costs-and-prices) | Yes. It becomes `Link.marginal_cost`. | With the loss of the line: the trade is about 400 TWh, against about 815 TWh in the dispatch and about 390 TWh published. A PyPSA dispatch with no line cost and no line loss gives about 875 TWh. |
| [The loss of a line](#costs-and-prices) | Yes. It becomes `Link.efficiency`, in each direction. | The transport lines lose about 21 TWh in the year. The row above gives the effect on trade. The 156 conversion lines lose 398 TWh, so the production is 4,140 TWh against 4,103 TWh published, where it was 3,744 TWh before each conversion became a line. |
| [`VariableCost` of a `RenewableNonDispatch`](#costs-and-prices) | No. `marginal_cost` is 0. | None, because the output is fixed. |
| [`TotalTechnologyAnnualActivityLowerLimit` and `UpperLimit`](#limits-on-activity-and-energy) | Yes. They become `Generator.e_sum_min` and `e_sum_max` when the snapshots stand for one whole year. Solve them in one window. | The 24 gas plants make 453.0 TWh, against 73.8 TWh in the dispatch and 452.6 TWh published. Without the bounds, a PyPSA dispatch gives gas combined cycle about 296 TWh less, coal about 214 TWh more, and about 98 Mt more emissions. |
| [The limits over the model period and by mode](#limits-on-activity-and-energy) | No. They go on to `extensions.json`. | Not measured |
| [`AvailabilityFactor`](#limits-on-activity-and-energy) | No. The network takes the same derate in each hour. | Not measured |
| [`CapacityFactor` of a storage or a transport technology](#limits-on-activity-and-energy) | Yes. The factor of each hour becomes the `p_max_pu` series of the storage unit or the link. | Not measured. The model states none. |
| [The capacity of a storage technology](#storage) | No. `p_nom` is `base_power`, the electricity output. | Pumped storage is about 42.9 GW in each dispatch, against 51.6 GW published. |
| [The storage balance](#storage) | Partly. `StorageBalanceYear` becomes `cyclic_state_of_charge_per_period`, which PyPSA applies only to a cyclic unit. PyPSA also runs the days in time order. | Pumped storage puts out 0.6 TWh, against 8.9 TWh in the dispatch and 48.1 GWh published. |
| [A storage that two or more technologies charge or discharge](#storage) | No. The system has no such storage, so the network has none. | Not measured |
| [`AnnualEmissionLimit` and `ModelPeriodEmissionLimit` in the dispatch](#policy) | No. The `constraint` record goes on to `extensions.json`. | None. No limit binds in the first year. |
| [The variable cost of a `RenewableDispatch`](#differences-that-are-not-a-loss) | Yes. PyPSA puts the cost in the objective with a positive sign. | Not measured |

The other entries have the same effect on the PyPSA dispatch, because their cause comes before
the Sienna system. [The comparison of the case study](../case_studies/aetos-comparison.md#production-unserved-energy-and-emissions-in-both-dispatches)
measures three of them: the production, the unserved energy and the emissions.

## Losses that the report does not name

These losses happen and leave no event in `decisions.md`. Each one is a defect of tz-oss-interop.

| OSeMOSYS data | What happens to it |
| --- | --- |
| A `fuel_supply` technology that cannot run in the operations year, where another producer of the fuel can | The fuel price leaves it out. The note of the fuel term counts only the producers that can run, and names none of the others. |
| A parameter that states values only in the years after the first year, in the investments pipeline | The report of the parameters that no step applies reads the first year only. |
| A demand of a year after the first year on a fuel that is not an electricity load | Left out of the portfolio, with no event. |
| An annual demand whose value is null | Left out, with no event. |
| A storage in a model with two or more regions | The storage step can report a storage as having no link in a region that does not hold it. |

## The way back to OSeMOSYS

`sienna-to-osemosys-csv` reads a Sienna system and its `extensions.json` sidecar and writes an
otoole CSV model. The entries above apply to it, because a value that the way out loses never
comes back. The entries below are the losses of the way back alone. Each one is measured on the
round trip of the case study, which is
[Write the Sienna system back as an OSeMOSYS model](../case_studies/aetos.md#write-the-sienna-system-back-as-an-osemosys-model).

| Sienna data | What happens to it | Cause | Effect |
| --- | --- | --- | --- |
| The unit of each value. A Sienna system states MW, MWh, dollars and tonnes, and the `units:` block of the mappings file does not reach it. | The written model states MW, MWh, USD and tonnes, and `CapacityToActivityUnit` takes the default 8760, which is the activity of one MW in a year. The sink writes a mappings file beside the model that states those units. | translation: Decision 6 of the design writes one unit system, so the round trip is exact. | Every value of the written model differs from the publisher's by the factor of its unit. A capacity and a cost for each unit of capacity also carry the `CapacityToActivityUnit` of the source model, which is 31.536 for a technology that the publisher rates in GW and 1 for one that the publisher rates in PJ of yearly activity. The model solves on the same numbers. |
| The years of the model. A Sienna system holds the fleet of one year. | The `YEAR` set holds each year that a `ByYear` field of the sidecar names, and the written model states the value of the operations year in each of those years. | translation: the system holds one year of values, so no other year has a source. | A written model of several years holds a fleet that never changes and costs that never change. The round trip of the case study writes 3,184,803 rows against the 1,024,108 of the input, because the input states a value for each year that it names and the output states each value in all 35 years. |
| The timeslice structure. A `representative_period` record states the first hour, 24 hours, a weight, the season and the day type. | The written model holds one timeslice for each hour of each representative day, named `<season>/<day type>/<hour>`. `YearSplit` is the weight of the day divided by its 24 hours, `DaySplit` is one hour of the year, and each `DAILYTIMEBRACKET` member is one hour. | translation: Decision 7 of the design rebuilds the day structure, which is the only option that round trips. | The timeslice names and the count of the timeslices differ from the publisher's. The round trip of the case study writes 96 timeslices and 24 daily time brackets against the 16 and the 4 of the input. The hours of the day keep their shape. |
| The weight of each representative day, which the forward leg rounded. | The leg writes the weight that the record states. | translation: the forward leg took the mean of the weights of the timeslices of one day. | The weights of the written timeslices add up to 1.0000623 of the year in the case study, and the annual demand that the leg reads back from the hourly load is between 0.99975 and 0.99991 of the demand that went in. |
| A value that equals the default of its parameter. | No row. The written configuration states the default. | translation: a row that states the default says nothing that the default does not. | None. OSeMOSYS reads the same model. The case study loses 10 rows of `ReserveMargin` that state 1, 350 rows of `TotalAnnualMinCapacity` that state 0 and 36 gas demands that state 0 this way. |
| The output ratio of the fuel that rates a component. No Sienna field states it. | The leg writes it as 1, and every cost, rate and limit of that component carries the quotient that the forward leg left. | translation: the forward leg divided the rating and each value of the component by that ratio, so no field holds the ratio alone. | A second forward run over the written model gives the Sienna system that went in. The numbers of the written model differ from the publisher's where the ratio is not 1. In the case study 16 gas import pipelines state 0.99, so their `OutputActivityRatio` comes back as 1 and their `ResidualCapacity`, `CapitalCost`, `FixedCost`, `VariableCost`, `EmissionActivityRatio` and annual activity limit each carry 1 / 0.99. Every electricity technology of that model states 1, so the electricity side shows no difference. |
| `EmissionsPenalty` (`emission_penalty`). | No row. The variable cost of each technology that emits holds the penalty, because the forward leg wrote the cost of the activity plus the penalty of each pollutant as one cost. | translation: a Sienna cost curve states one cost, so the forward leg folded the two into it. | The written model prices the emission inside the cost of the activity. An `AnnualEmissionLimit` then binds the same quantity, but a change of the penalty no longer changes the cost. In the case study 204 of the 1,349 written `VariableCost` rows of 2021 carry a penalty, and each one equals the cost of the activity plus the penalty of its pollutants, to the last digit. The relay of the penalty as a parameter of its own is about 20 lines in each leg. |
| `AnnualExogenousEmission` (`annual_exogenous_emission`). | No row. The written `AnnualEmissionLimit` is the limit less the exogenous emission, because the forward leg wrote the two as one number. | translation: a Sienna `constraint` record states one limit. | The written limit allows the same emission from the technologies of the model. In the case study 41 of the 78 limits of 2021 differ from the publisher's limit, and each one equals the limit less the exogenous emission exactly. |
| The name and the mode of the charging technology and of the discharging technology of a storage. | The charging technology takes the name of the storage, an `_` and `charge`, and the discharging technology takes `discharge` in the same place. Each one runs the mode that the leg names 1. `TechnologyToStorage` and `TechnologyFromStorage` are 1, and the activity ratio of each technology carries the whole efficiency. | translation: the forward leg kept neither name, and it divided each storage link by an activity ratio, so neither factor comes back alone. | A second forward run over the written model gives the two efficiencies that went in. The technology names differ from the publisher's. The case study writes 52 such technologies for its 26 storages, against the 99 technologies of the 125 storages of the input, and both sides state a storage link of 1. |
| The shape of the inflow of a reservoir. | No row. The written model holds the inflow as the fleet of the inflow technology and states no `CapacityFactor` for it, so a run refills the storage at that inflow in every timeslice. | translation: the leg reads the `inflow` field of the component and not its series. | A reservoir whose inflow changes by the hour holds more water in the written model than the source model gives it. An OSeMOSYS input states no reservoir, so this row bites for a PLEXOS model or a PyPSA model that reaches OSeMOSYS through Sienna. |
| The raw tables of the publisher that match no canonical parameter. | No table. The forward leg reads none of them. | translation: the forward leg reads the canonical parameters only. | The written model holds no extension table. The case study loses all 159 extension tables of the input, of which 78 are `ReserveMarginTagTechnology` and 78 are `YearlyPeak`, each split by country. Decision 4 of the design states the size of the relay that would return them. |
| `TechnologyActivityByModeUpperLimit` and `TechnologyActivityByModeLowerLimit` (`technology_activity_by_mode_upper_limit`, `..._lower_limit`) of the mode that the component runs. | The limit becomes `TotalTechnologyAnnualActivityUpperLimit` or `...LowerLimit` of the whole technology, because the forward leg wrote it as the `e_sum_max` or the `e_sum_min` of the component. A mode of a technology of a fuel that is not electricity travels as a record of its own, named `<name>/mode<mode>`, so its own limit becomes the limit of a technology of that name. | translation: a Sienna record states one annual energy bound for the component and none for a mode. | The written model bounds a technology where the input bounded a mode, so the parameter and the key change and the value does not. In the case study 98 of the 137 written upper limits of 2021 come from a by-mode limit this way, of which 33 sit on a technology named after a mode. |
| `TechnologyActivityDecreaseByModeLimit` (`technology_activity_decrease_by_mode_limit`). | No row. | translation: the parameter limits the fall of the activity of one mode from one year to the next, and a Sienna system holds one year. | A written model of one year cannot hold the limit, whatever this leg does. The case study loses 7,840 rows. [The comparison of that model](../case_studies/aetos-comparison.md#the-pypsa-dispatch) measures the effect of the same loss on the way out at 135.8 Mt of emissions. |
| `AvailabilityFactor` (`availability_factor`) of a year. | No row. The written model states the share of each hour as `CapacityFactor` instead. | translation: the forward leg folded the factor of the year into the rating of the component and kept no field for it, and the report of the parameters that no step applies names it. | The written model limits each hour and not the energy of the year. In the case study the input states 46,025 `AvailabilityFactor` rows and the output states none, and the output states 2,594,830 `CapacityFactor` rows for 773 technologies against the 269,920 rows for 482 technologies of the input. |
| The values that bound new capacity: `TotalAnnualMinCapacityInvestment`, `TotalAnnualMaxCapacity` and `TotalAnnualMinCapacity`. | No row. The `p_nom_min` of a record reaches no parameter. | translation: this leg writes a dispatch model over the years that the sidecar names. | The case study loses 26,040 rows of `TotalAnnualMinCapacityInvestment`. Reading `p_nom_min` back is about 25 lines in this leg. |
| `TotalTechnologyModelPeriodActivityUpperLimit` and `...LowerLimit`. | The limit of a generator whose record states `e_sum_max_horizon` or `e_sum_min_horizon` comes back under the same parameter. A technology whose record states neither bound reaches no row. | translation: the forward leg relays both bounds, so this leg reads them back. | A generator that states a horizon bound keeps its limit. A technology that states none loses it, and OSeMOSYS then bounds nothing over the horizon. |
| A `coefficient` of a `members` entry that is neither 0 nor 1, where the member reaches `RETagTechnology`, `RETagFuel` or `ReserveMarginTagFuel`. | 1 where the coefficient is above 0, and 0 where it is below. | translation: the OSeMOSYS model file declares those three tags `binary`, and GNU MathProg refuses a datafile that gives one of them another number. | The written model counts the whole of a member that the input counted in part, so a renewable target reads more production as renewable than the source model did. A second forward run reads the coefficient as 1. `ReserveMarginTagTechnology` is not binary, so a member of a reserve margin keeps its share. |
| `TotalAnnualMaxCapacityInvestment` holds 0 and not the limit that the source model stated. | A limit of 0 for each technology of a fleet, so a model builds nothing above the fleet that the Sienna system states. A relayed producer that a model may build reaches no row, so it builds with no limit, because the `p_nom_max` of its record reaches no parameter. | translation: this leg writes a dispatch model, and `CapitalCost` takes its default of 0 where no record states a build cost, so a technology with no limit would build at no cost. | A second forward run reads `p_nom_extendable` as false for each technology of a fleet, because this leg writes its investment limit as 0. The source model's own limit is lost: the case study states 78,400 rows of it. Relaying `p_nom_max` is about 25 lines in this leg. |
