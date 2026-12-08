# Translation from Sienna to OSeMOSYS

This document tells you what each part of a Sienna system becomes in the OSeMOSYS model that
tz-oss-interop writes. It gives the source of each field. It is the authoritative mapping for
the Sienna to OSeMOSYS leg, so read it before you decide a field, a default or a scope
question.

> **Scope:** the leg writes a dispatch model as an otoole CSV model. The `YEAR` set holds one
> member for each year that a `ByYear` field of the sidecar names, and one year where none does.
> The leg reads no Sienna Investments `portfolio.json`, so it reconstructs no investment model:
> it bounds and prices no new capacity, and the one technology that a run can build is a record
> of `p_nom_extendable` true, which
> [OSeMOSYS holds capacity as a decision variable](#osemosys-holds-capacity-as-a-decision-variable)
> states the rule for. It writes no TZ-format `model.json`. The leg reads a SiennaSchemas 0.2
> system, its time-series sidecar and an optional `extensions.json` sidecar.

## The pipelines

The command of tz-oss-interop is `interop`. Three pipelines write an otoole CSV model:

| Pipeline | Reads | Writes |
| --- | --- | --- |
| `osemosys-csv-to-osemosys-csv` | an otoole model: a configuration YAML file and a directory of CSV files | the same three files below |
| `tz-osemosys-to-osemosys-csv` | a TZ-format `model.json` file | the same three files below |
| `sienna-to-osemosys-csv` | `system.json`, its time-series sidecar and an optional `extensions.json` | the same three files below |

Each one writes three things:

- `config.yaml`, the otoole configuration that declares each set and each parameter of the
  model.
- a directory of CSV files, one for each set, one for each parameter and one for each extension
  table.
- a mappings file, which states the units of the written values, so a run back over the model
  reads the same numbers.

Every pipeline goes through the canonical OSeMOSYS stage. The canonical stage is one fixed form
of an OSeMOSYS model, which
[The canonical OSeMOSYS stage](../developer_documentation/osemosys-canonical-format.md)
describes. The two format conversion pipelines take a staged model straight across. The Sienna
pipeline builds the canonical tables from the components of the system.

The format conversion pipelines run these nodes, in this order:

| Node | What it does |
| --- | --- |
| `stage_osemosys_csv` or `stage_tz_osemosys_json` | Writes the canonical stage. |
| `osemosys_canonical_build_destination_stage` | Builds the canonical tables that the sink writes, and turns each `default_from` into a number. |
| `emit_osemosys_csv` | Writes the configuration, the CSV files and the mappings file. |

### The validator of the Sienna pipeline

`sienna-to-osemosys-csv` declares one validator, `sienna_fuel_supply`. It runs apart from the
translation, under the `validate` command and before a `translate` run, and it writes its
findings to `validation-report.md`.

OSeMOSYS states no unserved energy variable, so a region that cannot meet its demand for a fuel
makes the whole written model infeasible. A Sienna bus is one OSeMOSYS region and one OSeMOSYS
fuel, so the validator names each bus that a demand sits on and that nothing supplies. A bus is
supplied when a Sienna generator sits on it, when a line or an HVDC line whose two buses balance
in one region reaches it, when a `generator` record of the sidecar puts its fuel out at it, or
when a `conversion` record puts a fuel out at it. A demand is a Sienna load on the bus, or a
`load` record that names it.

A storage is no supply, because it puts out no more energy over a year than it took in, and a
transformer is no supply either, because the leg writes no technology for one.

Each finding is a WARNING and not a CRITICAL one, so a translate run carries on: the written
model holds what the system holds, and the user chooses what to add. One warning on the console
names three fuels.

A Sienna system that a tz-oss-interop OSeMOSYS run wrote carries a `generator` record for each
producer of a fuel that is not electricity, including a producer that its own model cannot run,
so the validator finds no fault in it.
[translation-from-osemosys-to-sienna.md](translation-from-osemosys-to-sienna.md#the-technologies)
states that relay. A system from another source carries no such record, and that is the case
this validator reports.

**A branch supplies its two buses only where both of them balance in one region.** OSeMOSYS
keys a technology by one region, so the line group writes no technology for a branch whose two
buses balance in two regions, and that branch moves nothing in the written model. The validator
reads the region of each bus under the same rule as the bus group, which is the name of the bus
before its last `/`, or the `location` of its `bus` record. A system whose bus names state no
fuel gives one region for each bus, so no branch of such a system is a supply.
[The CEN round trip](../case_studies/cen-po12meses-2026-09.md#what-reaches-no-row) is the run
that showed this: 28 of its 140 regions with a demand hold no supply, and the validator reported
nothing before the rule.

A branch that the line group leaves out for another reason still counts as a supply here. The
group also drops a branch that carries no power either way, and a `Line` whose `power_units` is
not `COMPONENT_BASE`. The validator reads neither the rating nor the power basis, so it passes a
bus whose only supply is such a branch.

## What the written model states

### The file of each table

A set takes the `osemosys_name` of the canonical schema, so the canonical set `technology`
becomes `TECHNOLOGY.csv`. A parameter takes its own `osemosys_name` and its own column order, so
the canonical parameter `capital_cost` becomes `CapitalCost.csv` with the columns `REGION`,
`TECHNOLOGY`, `YEAR` and `VALUE`. An extension table keeps the raw name and the raw columns that
it came in under, because no canonical parameter claims it. The written model does not reproduce
a publisher's own `short_name` values, its column order or its per country tables.

One raw column name does not come back. The canonical stage renames each column of an extension
table to the canonical name of the set that it matched, and it keeps no record of the raw
spelling. So a raw column that is already spelled as a canonical name, such as a column named
`region` rather than `REGION`, comes back under the OSeMOSYS name of that set.

### The configuration

The configuration states `type`, `dtype` and, for a parameter, `indices` and `default`. `dtype`
is `float` for a parameter and `str` for a set. The default of a parameter is the number of the
`metadata/defaults` table of the canonical stage, which is the default that the model declared,
or the default of the canonical schema where the model declared none. A parameter whose schema
default comes from another parameter takes the number that the named parameter defaults to,
because a configuration states one number for a default.

### The parameter set

The canonical schema holds 82 parameters, and each one states its origin. The written model
holds the 54 whose origin is OSeMOSYS v1.0.1, and it writes a file for each one of those that
holds a row. GNU MathProg refuses a datafile that sets a parameter that its model file does not
declare, so a stock OSeMOSYS v1.0.1 model file accepts every parameter that the written model
states. That model file still needs a value for each parameter that the written model leaves
out, and
[A configuration that names only the parameters that hold a row](#a-configuration-that-names-only-the-parameters-that-hold-a-row)
states what happens then. Set the sink parameter `wants_every_parameter` to write the other 28
parameters, which a tz-osemosys model file or an OSeMOSYS MUIO model file declares. The run
warns and names each parameter that it leaves out, with its origin.

The sink leaves a table out under four rules: a parameter from outside the asked set, a
parameter that keys by two regions, a parameter that takes its default from another parameter,
and an extension table that a canonical table already writes a file of. It records a
`NOT_MAPPED` against the canonical table of each one, beside the warning, so `decisions.md`
names every table that reached no file. The sink writes no value of its own, and it is the one
place that knows which table reached no file, so these four events come from the sink and every
other event comes from a step.

### The units

The written model states the units of the `metadata/units` table of the canonical stage, and the
mappings file beside the model states the same units. A format conversion run therefore writes
the units of the model that it read.

## Running the written model in OSeMOSYS

The leg writes an otoole model. otoole converts an otoole model to a GNU MathProg data file, and
`glpsol` reads that data file together with an OSeMOSYS model file.

We did that test on 2026-12-02 and 2026-12-03. We used otoole 1.1.5, the OSeMOSYS GNU MathProg
implementation v1.0.1 and GLPK 5.0. We tested the written model of five case studies: SEM, CAISO,
CEN, AEMO and the AETOS round trip.

**The written model of each of the five case studies converts through otoole.** GNU MathProg then
generates the SEM model, which holds 21,207,506 rows and 24,221,748 columns, and the CAISO model,
which holds 20,601,257 rows and 24,174,852 columns. Each run ends with "Model has been
successfully generated".

The first test found nine rules that stopped the written model. Each section below states one
rule, and what the leg writes now. Four of the nine appeared only after the first five were
fixed, because each one hid behind an earlier one.

### The gate that runs on every push

The five case studies above run by hand. `tests/features/sienna_to_osemosys/solve.feature` runs
the same two commands over a small written model on every push, so a rule of this kind reaches
the author as a failing test and not as a reading of this document.

Each scenario of that feature writes a Sienna system out, converts the output with otoole and
reads it with `glpsol`. The first scenario solves the model as well. Each of the others states
one value at a limit of GNU MathProg, or outside one, and the kinds of value are a life, a share
of the year, a share of the fleet, a bound of the activity of a technology, a year, a cost, a
rate of megawatts over the year and a ratio of a fuel port. A life of 0, a period whose share of
the year rounds to 0 and two fuel ports whose ratios sum past a double are three of them. Each
scenario states one claim, that GNU MathProg reads the model, and it reads the report of the leg
beside the model, so the scenario also states whether the leg left the value out.

A model that GNU MathProg reads is not always a model that the default solver of `glpsol`
solves. A share of the year of 1e-61 beside a share of 0.5 scales the matrix so far that the
simplex of `glpsol` reports no primal feasible solution, where `glpsol --exact` reaches the
optimum of the same model. So a scenario of a value at a limit states that the model loads, and
the leg reports no value for the conditioning of the matrix that a solver reads.

A scenario that asserts on a CSV file cannot find a rule of this kind. It proves the rule that
its author wrote into it, and the arithmetic sits in the model file. So a value that the leg must
leave out to keep the model readable belongs in this feature, and the CSV assertion that names
the report of it stays in the feature of that component group.

The gate needs otoole, the `glpsol` binary of GLPK and a copy of the stock model file, and this
repository ships none of the three. `make osemosys-model-file` caches the model file, and the
harness pins the bytes that it downloads by their SHA-256. A clone that holds one of the three
and not another leaves the scenarios out, and CI sets `INTEROP_REQUIRE_OSEMOSYS_SOLVER`, so
there an absent tool fails the job instead.

### A name holds letters, digits and underscores alone

GNU MathProg ends a symbolic name at any other character, so a name that holds a `/` reads as the
part before it and the data group that follows it is incomplete.

The leg invents two kinds of name, and both hold an underscore. It names the charging technology
of a storage `<storage>_charge` and its discharging technology `<storage>_discharge`, and it
names an invented timeslice `<season>_<daytype>_<bracket>`.

A name of a source component can hold any character, so one step of the leg renames every member
that GNU MathProg cannot read, over the sets, the parameter tables and the extension tables. It
records one event for each rename and writes one warning. A member that GNU MathProg can already
read keeps its name, and a renamed member that takes a name another member holds gets a number
at its end.

GNU MathProg reads a name of digits alone as a double, so `001` and `1` are two Sienna names and
one member of the written model. The rename step compares each name as GNU MathProg reads it, so
one of those two takes a number at its end although both names are legal as they stand.

A round trip meets that rule often: the `osemosys-csv-to-sienna` leg names a Sienna component for
a mode that travels as a record of its own, `<name>/mode<mode>`, and the rename step writes it
to the model as `<name>_mode<mode>`.

`glpsol` states two further limits on a name, and the rename step holds both.

- It reads a name of 100 characters and refuses a longer one with "symbol too long", so a longer
  name loses its tail.
- It reads a name of digits alone as a double and refuses a number above the largest double, so
  a name such as `1e309` takes an underscore before it and reads as a name.
- It reads a blank field of a datafile as no member at all, and then stops on a missing item of
  the data group, so a Sienna name that holds no character becomes a single underscore.

### Two spellings of one season number reach one member

GNU MathProg reads a member of the `SEASON` and the `DAYTYPE` sets as a number, because the
OSeMOSYS model file subtracts 1 from a season and takes the lowest day type. So every member of
those two sets must stay a number, and a numbered name such as `01_2` would stop the model.

Two records that state one number therefore reach one member. The written model holds the plainer
of the two names, which is the name of digits alone and then the shorter: `1` and not `01`, and
`1000` and not `1e3`. The rows of the second record then repeat a key of the first, which the
repeated key pass drops and reports. Every other set keeps two members apart under two names, as
the rule above states.

The rule reads the name that the written model holds, and not the name that Sienna states. The
rename writes an underscore in place of each character that a symbolic name cannot hold, so a
season of `1.5` reaches the model as `1_5` and one of `1e+0` as `1e_0`. Neither is a number
there, so neither merges with another member, each keeps the rule of every other set, and the
calendar reports it as a member that a model with a storage cannot generate against.

The name that a `conversion` record and the name that a `generator` record of the sidecar state
are technologies of the written model too, so an invented name that such a record already holds
is a name that the system takes. A storage whose `<storage>_charge` meets one of those names is
left out, and a `conversion` record that shares a name with a component of the system reaches
the shared name report. A record whose two buses balance in two regions is a trade route and
names no technology, so its name is free, and a `generator` record that states no `bus` holds
the fields of a Sienna generator and names no technology of its own.
The rule reads the technology that the generator group wrote, and not the staged table of
generators, so a generator or a `generator` record that a rule of that group leaves out holds no
name. A record of no capacity that a model cannot build, and a generator of a base power that
the written model cannot hold, each reach no technology, so a storage keeps its
`<storage>_charge` under that name. The report of the shared member names reads the same list,
so it names a clash only where the written model holds one. The rule reads the staged table of
the lines and the links, which the leg writes after the storages, so a line that a later rule
leaves out still holds its name.

### The configuration names every parameter of the asked set

OSeMOSYS v1.0.1 declares 55 parameters and gives a default to 2 of them. GNU MathProg needs a
value for each of the other 53, so a parameter with no file and no default stops the run.

The configuration declares every parameter of the asked set, and the model holds a file for each
one. A parameter that this model states no row of writes a header and no row, and its
declaration states its default, so a reader takes that default at every key. A set that a
declared parameter keys by writes a file the same way.

### A short name holds no digit and no more than 31 characters

otoole refuses a configuration that names a table in more than 31 characters and states no
`short_name`, and it refuses a `short_name` that holds a digit.

The configuration states a short name built of whole words of the long name, with every digit
taken out: the last word, after as many of the first words as fit. Two names of one family differ
in their last words, such as `LowerLimit` against `UpperLimit`, so a name that another name takes
keeps one more word of its end. `TotalTechnologyAnnualActivityLowerLimit` becomes
`TotalTechnologyAnnualLowerLimit`.

An extension table carries a publisher's own name, which can hold a digit and can hold no word
boundary at all, so three further rules hold. A name of one long word keeps its first 31
characters, because it leaves no words to drop. A name of digits alone becomes `Table`, because
every word of it goes. A name that another short name still takes grows a tail of the letters of the
alphabet, `A`, then `B`, because the walk over the words cannot separate two names of one word.

### A capacity factor states one value for each timeslice

GNU MathProg needs a complete data group, so a technology that states a capacity factor must
state one for every timeslice of the model.

A technology that states any value other than the default writes one row for each timeslice.

A series that states an hour for fewer timeslices than the calendar holds would leave the rest at
the default of 1, which lets the technology run at its whole fleet in them. So the leg keeps the
timeslices that the series states and writes a share of 0 in every other one, and it records the
count that the series covered. A series that shares no hour with the calendar therefore reaches a
share of 0 in every timeslice, and the technology runs nowhere.

### A parameter that the OSeMOSYS model file defaults is left out

OSeMOSYS v1.0.1 declares `DiscountRateIdv{r,t} default DiscountRate[r]`. otoole writes one
default into the datafile for every parameter that it writes, and GNU MathProg refuses a datafile
that states a second default for such a parameter.

The default run declares `DiscountRateIdv` in neither the configuration nor the CSV directory,
and it says how many rows it leaves with it. The model file states the same default anyway. A run
that asks for every parameter writes the parameter with the number that the step resolved.

### A parameter of two regions is declared by one region

otoole 1.1.5 reads one set for one index name, and it carries its own note at `input.py:559`,
"The double definition of REGION throws an error". A stock OSeMOSYS model file declares no set
of a second region either.

The default run declares `TradeRoute` by one region, states its default, writes no row of it and
says how many rows it leaves out. `TradeRoute` is a core parameter that EBa11 and EBb4 read, so
it keeps a value at every key. A run that asks for every parameter writes the `_REGION` set and
the rows of the parameter.

### A round trip loses a parameter table the canonical schema does not name

`ReserveMarginTagFuel` states which fuel a reserve margin covers, and `ReserveMarginTagTechnology`
states which technology holds that reserve. The AETOS model keys the second table by country, in
78 files named `<country>ReserveMarginTagTechnology.csv`, and `config_otoole_AETOS.yaml` declares
all 78. The canonical schema names no such table, so the `osemosys-csv-to-sienna` leg stages each
one as a canonical extension table. `extensions.json` holds component records alone, so nothing
carries those tables to the `sienna-to-osemosys-csv` leg:
`outputs/canonical_in/extensions/` of the round trip holds all 78 and
`outputs/canonical_out/extensions/` holds none.

The written model therefore tags no technology, every technology keeps the OSeMOSYS default tag
of 0, and the constraint asks for reserve capacity that no technology can give.
`ReserveMarginTagFuel` is faithful: the written model holds the same 2,730 rows as the source.

We repaired the round trip by hand and cut it to its operations year, 2021. GLPK then built the
model, which holds 268,570 rows and 184,522 columns. HiGHS 1.14.0 reported it infeasible. The
model becomes optimal when `ReserveMarginTagFuel` holds no row. It stays infeasible when only
`AnnualEmissionLimit` holds no row, and when only `TotalTechnologyAnnualActivityUpperLimit` and
`TotalTechnologyAnnualActivityLowerLimit` hold no row.

This is the one rule that is open. The fix gives the sidecar a record that carries a parameter
table of any energy model format, which both OSeMOSYS legs then read and write. That record is a
convention, so the owner chooses it.

## Solving the written model

The section above proves that the OSeMOSYS toolchain reads the written model. This section solves
the written model, and puts the result beside a PyPSA dispatch of the same Sienna system.

We did this test on 2026-12-03, on the SEM, CAISO and AEMO case studies. We used otoole 1.1.5, the
OSeMOSYS GNU MathProg implementation v1.0.1, GLPK 5.0 and HiGHS 1.14.0. The AETOS round trip has
its own solve, which [the AETOS page](../case_studies/aetos.md#solving-the-written-model) states.
The CEN model is too large for one machine, and
[the CEN page](../case_studies/cen-po12meses-2026-09.md#what-the-osemosys-toolchain-does-with-the-written-model)
states its size.

### How the test cuts the model

A written model holds one timeslice for each step of its series, and GNU MathProg needs more memory
for that model than one machine holds. Each test therefore keeps the first steps of the series, and
it makes those steps the whole year. The SEM test and the CAISO test keep 168 timeslices, which is
one week. The AEMO test keeps 192 steps of half an hour, which is 96 hours. The cut changes five
tables:

- `YearSplit` of each kept timeslice becomes 1 divided by the number of kept timeslices.
- `SpecifiedDemandProfile` of each kept timeslice becomes its share of the kept steps.
- `SpecifiedAnnualDemand` becomes the demand of the kept steps, times the steps of the whole series
  divided by the kept steps, so each kept step keeps the power of the source model.
- `DaysInDayType` becomes 365 divided by the number of kept dates, because each kept date now
  stands for the dates that the cut dropped.
- `DaySplit` becomes 24 hours divided by the brackets of one kept date, divided by 8,760, because
  a kept date holds 24 real hours.

The last two rules keep the storage of the cut model honest. `DaySplit` is the rule that acts
here: `SC1` to `SC4` bound the level of a storage inside a date through it, so a `DaySplit` of the
cut hour would let a storage cycle one time for each kept date and not one time for each real
date. `DaysInDayType` enters no constraint of these models, because each one holds one day type
and `S11_and_S12_StorageLevelDayTypeStart` reads it only above the lowest day type. The rule keeps
the two weights of OSeMOSYS in step for a model that holds more than one day type.

The PyPSA side solves the same steps of the same Sienna system, and it multiplies each result by
the same number. The demand of the written model and the demand of the PyPSA network agree to the
first decimal place in each of the three models, so the two sides state the same demand. They do
not state the same problem: the written model holds one region for each bus and no flow between
two regions, so a PyPSA network whose buses trade solves against a fleet that the written model
does not hold.

Four rules below stop a solve, or make it answer a different question. This section says what each
one is and what the test does about it.

### OSeMOSYS holds capacity as a decision variable

An OSeMOSYS model builds capacity in every year of its horizon. A model that states no
`TotalAnnualMaxCapacity` row therefore builds as much capacity as the objective wants, and its
answer is not the dispatch of the fleet that the source model states.

The leg writes `ResidualCapacity` from the rating of each component, and it writes
`TotalAnnualMaxCapacityInvestment` of 0 for each technology and year, so a model builds nothing
above the fleet that the source model states. The one exception is the record that states
`p_nom_extendable` true, which is a record that the source model builds itself. It is the producer
that the forward leg relayed because its own model cannot run it, and the written model must build
that one to meet the demand for its fuel. It is also a technology that the source OSeMOSYS model
builds at no cost. A `generator` record and a `conversion` record both take this exception.

The energy of a storage has no such limit. OSeMOSYS bounds new capacity with
`TotalAnnualMaxCapacityInvestment`, which is keyed by a technology, and the canonical schema
holds no parameter that bounds the energy of a `STORAGE` member. The leg writes
`ResidualStorageCapacity` for each storage and each reservoir, and `CapitalCostStorage` takes
its default of 0 where no record states a cost for the energy, so a run can build the energy of
a storage at no cost and above the energy that the source model states. The charge technology
and the discharge technology of the same storage do carry a
`TotalAnnualMaxCapacityInvestment` of 0, so the power of a storage is bounded and its energy is
not.

The leg writes no `TotalAnnualMaxCapacity` row, because the investment limit of 0 already holds
the fleet.

### A model with no season carries no storage level

`S9_and_S10_StorageLevelSeasonStart` and every constraint above it, and all six of `SC1` to `SC6`,
take `SEASON` as an index, and most take `DAYTYPE` and `DAILYTIMEBRACKET` too. A model whose three
sets hold no member generates no instance of any of them. Two constraints do survive,
`S5_and_S6_StorageLevelYearStart` and `S7_and_S8_StorageLevelYearFinish`, because they are keyed by
the region, the storage and the year alone. Each one sums the charge and the discharge over the
three empty sets, so the sum is 0 and the level of the storage never moves. The storage then
supplies energy that it never took in.

The leg wrote the three sets with a header and no member for a system that states no
representative period, which is every system that reaches OSeMOSYS from PLEXOS or from PyPSA. It
now writes the day structure of the series where such a system holds a storage, so these tests
need no repair of their own. "An invented calendar" below states the rule.

### OSeMOSYS states no unserved energy

An OSeMOSYS model holds no variable for the load that it does not serve. One hour that the fleet
cannot cover therefore makes the whole solve infeasible.

Each test adds one technology for each fuel that holds a demand, at a variable cost of 100,000 for
each MWh. The solve then reports the energy that the fleet cannot supply. That technology stands
where the load shedding generator of a PyPSA network stands.

### A line between two regions reaches no row

Each Sienna bus becomes one OSeMOSYS region, and the line group writes no technology for a branch
whose two buses balance in two regions. "The lines" below states that rule. The written model
therefore moves nothing between two regions, and each region must meet its own demand from its own
fleet.

The project keeps that rule, and this is a decision and not a limit of the code. OSeMOSYS states a
route between two regions as `TradeRoute`, a flag that opens the route, and the trade group already
writes it from a `conversion` record. What OSeMOSYS v1.0.1 states no parameter for is the rating of
a route and its loss. `Trade` is a free variable that no parameter bounds, and no term of `EBa10` or
`EBa11` takes a share off the flow. The canonical schema does hold the two values, as
`residual_transport_capacity` and `line_loss`, but both carry the origin `tz-osemosys v0.4.1`, so a
model that states them runs on a tz-osemosys model file and not on a stock one. To write the route
alone, on the parameter set that the sink writes by default, would give every line an unlimited and
lossless wire. A model that moves a line of a stated rating as an unlimited wire reads as a working
answer and is not one. Leaving the line out is the smaller fault, because the documentation names
it and a reader can see it.

The three solves measure what the rule costs. The table says what the regions of each written
model do, over the year that the cut makes.

| Model | Regions | What the regions do | Unserved energy |
| --- | --- | --- | --- |
| SEM | 3 | Each region meets its own demand, and the `SEM` region spills 0.3 TWh. | 0.0 GWh |
| CAISO | 6 | `External` makes 14.3 TWh against no demand and spills 12.5 TWh of it, while `CIPB` falls 2.2 TWh short and `CISC` 2.3 TWh. | 4,484.0 GWh |
| AEMO | 12 | Each region meets its own demand, and `SNW` falls 0.3 TWh short. | 292.3 GWh |

The PyPSA dispatch of the same system, over the same hours, moves 344.4 GWh over the 8 links of
SEM, 2,280.6 GWh over the 9 links of CAISO and 2,121.0 GWh over the 16 links of AEMO. Spilling
costs nothing, because `EBa11_EnergyBalanceEachTS5` is an inequality, so a region can make more
electricity than it uses and nothing charges it for the surplus.

So the whole of the unserved energy of CAISO comes from this rule, and so does most of its extra
production. Neither SEM nor AEMO holds a region with a large surplus that it cannot move, which is
why the production of both comes within 0.4% of the PyPSA dispatch. The shortfall of AEMO sits in
one region, `SNW`, which the AEMO page states.

### What the solve gives

Each row is one dispatch of a written model, beside a PyPSA dispatch of the same Sienna system over
the same hours. Each percentage is the difference against the PyPSA dispatch.

| Model | Installed capacity | Generators | Storages out | Storages in | Unserved energy |
| --- | --- | --- | --- | --- | --- |
| SEM | +0.4% | +0.4% | +8.3% | -1.8% | 0.0 GWh |
| CAISO | +1.4% | +3.7% | +64.2% | +70.8% | 4,484.0 GWh |
| AEMO | +0.5% | -0.1% | +24.9% | +21.6% | 292.3 GWh |

These runs read a `DaySplit` of the whole `YearSplit` of a timeslice and a `DaysInDayType` of 1.
The leg now writes the step of the series and carries the weight on the day count, which changes
what `S4_NetChargeWithinDay` bounds, so a new run of the same models gives other storage numbers.

Five facts explain the table:

- **The installed capacity is a little above the PyPSA capacity in each model.** A discharging
  technology must cover the loss of its discharge, so its capacity is above the rating of its
  storage. "How faithful the written model is" of each case study page states that rule.
- **The generators agree with PyPSA.** The production of the generators comes within 0.4% for SEM
  and AEMO. CAISO is 3.7% high because its regions cannot trade, which the section above measures.
- **The storages charge and discharge.** The energy that reaches each model's storages, times the
  efficiency of their discharge, gives the energy that they put out. That balance is the
  measurement that says the level equations run. The two numbers sit on opposite sides of the
  charge loss: the charge is the activity of the charging technology, which is the energy that
  arrives in the storage, and the production is what the discharging technology puts on the bus.
  So the electricity that the storages draw off the bus is above the charge by the loss of the
  charge.
- **The storages run more than they run in PyPSA.** CAISO runs its storages 64.2% more and AEMO
  24.9% more. For CAISO the cause is the region rule above: a region that cannot import leans on
  its own storage instead. For SEM and AEMO the most likely cause is the cut, which "What this
  test does not cover" below states. We did not isolate that cause with a run of its own.
- **The test measures no emission.** Neither side states an emission rate for these three models, so
  both report 0 t.

What the same test gave before the leg wrote the day structure and the two rates, on the same cut
and the same PyPSA dispatch:

| Model | Generators | Storages out |
| --- | --- | --- |
| SEM | -14.6% | +1,176.5% |
| CAISO | -33.7% | +1,087.2% |
| AEMO | -20.2% | +1,753.8% |

### What this test does not cover

- **A year.** Each test covers one week or less, which it treats as the whole year. The SEM test
  and the CAISO test keep 168 hours and the AEMO test keeps 96. Each kept date stands for 52.1
  real dates in SEM and CAISO, and for 91.2 in AEMO, and a storage of the cut model cycles one
  time for each real date. So a storage of the written model must almost balance inside each kept
  date, while the PyPSA dispatch holds the same hours in a row and can carry energy from one date
  to the next. The daily discharge of the PyPSA fleet of SEM runs from 1.3 GWh to 4.2
  GWh over the week, so PyPSA does not cycle every date alike. This is the most likely cause of the
  8.3% of SEM and the 24.9% of AEMO, which is 0.07 TWh and 0.5 TWh.
- **A reserve.** Neither side holds back capacity for a reserve.
- **A storage that ends where it starts.** OSeMOSYS asks no storage to hold the level at the end of
  the year that it held at the start, so a written model empties a storage over its horizon. The
  three solves drain almost the whole opening level: SEM holds 29.0 MWh of its 4,000.0 MWh at the
  end of the year, CAISO 97.7 MWh of its 1,000.0 MWh, and AEMO 1.4 MWh of its 334.0 MWh. The PyPSA
  dispatch runs all 29 storages of SEM, 223 of the 245 of CAISO and 52 of the 189 of AEMO as
  cyclic. The energy is small beside the throughput of either
  fleet.
- **The same storage fleet on both sides.** The two legs do not always give one system the same
  storages. The AEMO system holds 134 `EnergyReservoirStorage` and 55 `HydroTurbine`. The written
  model holds the 134, and the PyPSA network holds all 189, so the PyPSA fleet states 11,526.4 MWh
  of energy against 7,483.1 MWh. The 55 turbines put out 0.0 GWh in the solved PyPSA network, so
  the production of the two fleets is still a fair comparison and the energy is not.

## From a Sienna system

This section holds the field-level mapping of the Sienna leg. The sub-issues of the Sienna to
OSeMOSYS epic fill it in, one component group at a time.

### The frame, the calendar and the buses

These three groups run in `sienna_to_osemosys_map_components`, and
`sienna_to_osemosys_relate_components` then derives the sets. The Sienna pipeline runs these
nodes, in this order:

| Node | What it does |
| --- | --- |
| `stage_sienna_system_json` | Stages the system, its time-series sidecar and its optional `extensions.json`. |
| `sienna_to_osemosys_map_components` | Builds the frame, the buses, the calendar, the demands, the generators, the storages and the reservoirs. |
| `sienna_to_osemosys_relate_components` | Derives each set that only a parameter key names, and the default of each parameter. |
| `osemosys_canonical_build_destination_stage` | Turns each `default_from` into a number. |
| `emit_osemosys_csv` | Writes the configuration, the CSV files and the mappings file. |

#### Who writes a set

A set whose members a Sienna component states directly is written by the step that reads that
component. A set whose members exist only as the key of a parameter is derived from the
parameter tables, so no such set holds a member that no parameter table names.

A parameter table can also name a member of a set that a component step wrote. A fuel that a
plant burns and that no bus balances is a member of `FUEL` that no bus states. So a set that a
component step wrote keeps its own members and gains each member that a parameter table names,
and `decisions.md` records the count that it gained.

| Set | Written by | From |
| --- | --- | --- |
| `REGION` (`region`) | the bus group | The part of the name of each bus before the fuel |
| `FUEL` (`fuel`) | the bus group | The part of the name of each bus after the region |
| `YEAR` (`year`) | `sienna_to_osemosys_relate_components` | The `year` column of each parameter table |
| `TIMESLICE` (`timeslice`) | `sienna_to_osemosys_relate_components` | The `timeslice` column of each parameter table |
| `SEASON` (`season`) | `sienna_to_osemosys_relate_components` | The `season` column of each parameter table |
| `DAYTYPE` (`day_type`) | `sienna_to_osemosys_relate_components` | The `day_type` column of each parameter table |
| `DAILYTIMEBRACKET` (`daily_time_bracket`) | `sienna_to_osemosys_relate_components` | The `daily_time_bracket` column of each parameter table |
| `TECHNOLOGY` (`technology`) | `sienna_to_osemosys_relate_components` | The `technology` column of each parameter table |
| `MODE_OF_OPERATION` (`operating_mode`) | `sienna_to_osemosys_relate_components` | The `operating_mode` column of each parameter table |
| `STORAGE` (`storage`) | `sienna_to_osemosys_relate_components` | The `storage` column of each parameter table |
| `EMISSION` (`pollutant`) | `sienna_to_osemosys_relate_components` | The `pollutant` column of each parameter table |
| `REGIONGROUP` (`region_group`) | `sienna_to_osemosys_relate_components` | The `region_group` column of each parameter table |

#### One key of a parameter holds one value

A set of the written model is flat, so two Sienna components of one name reach one member of
it: a generator and a line of one name both reach the `TECHNOLOGY` set. Each component group
writes its own rows, and no group sees the row that another group wrote for the same key, so
the two would write two rows of one key. GNU MathProg refuses a datafile that gives one key two
values, so the model would not load at all.

One step, `sienna_to_osemosys_drop_repeated_keys`, runs over the finished parameter tables after
every group, and after the rename of the member names. The rename gives two spellings of one
season number one name, which makes two keys one. So a pass that ran before the rename would
leave those two rows in the model. The step keeps the first row of each key. It records one
`NOT_MAPPED` event for each row that it drops, and one warning for the whole pass.
`report_unheld` names the shared member of the set beside it, so `decisions.md` holds both the
clash and each value that it cost.

#### A bus → one region and one fuel

A bus is named `<region>/<fuel>`, because each fuel balances in its region. So one bus states
one member of the `REGION` set and one member of the `FUEL` set.

| The bus | Region | Fuel |
| --- | --- | --- |
| A `bus` record that states a `location`, whose name starts with that location | The `location` of the record | The rest of the name |
| A name that holds a `/` | The part before the last `/` | The part after the last `/` |
| A name that holds no `/` | The whole name | `electricity` |

The third row is what lets a system from PLEXOS or from PyPSA reach OSeMOSYS. Such a system
names a bus for the node alone, so each bus becomes one region that balances electricity and no
two buses merge into one balance. The `Area` of the bus reaches no OSeMOSYS set.

`decisions.md` records the region and the fuel of each bus, with the rule that gave them.

#### The years of the model

The model holds the years that the `ByYear` fields of `extensions.json` name, which is every
year that a record keys a value by. A record that holds a list of further records, such as the
operating modes of a technology, keys years of its own, so the walk goes into it.

A nested record can also name one year as a field of its own: a `limits` entry of a
`constraint` record states the year that the limit holds in, so that year is a year of the
model too.

Where no field names a year, the model holds one year:

1. the year of the `first_timestamp` of the earliest `representative_period` record;
2. the year of the first snapshot of the series;
3. the year `1`, where the system states neither. `decisions.md` records it.

#### The calendar

One timeslice covers one hour of one representative period. The record states the first hour,
the length, the weight, the season, the day type and `DaysInDayType`, and the timeslice is
named `<record name>/<hour of the record>`, counting the hours from 1.

| Parameter | Value | Source |
| --- | --- | --- |
| `YearSplit` (`year_split`) | The `weight` of the record / the 8760 hours of a year, for each timeslice and each year | `representative_period.weight` |
| `DaySplit` (`day_split`) | 1 hour / the 8760 hours of a year, for each daily time bracket and each year | One timeslice covers one hour |
| `DaysInDayType` (`days_in_day_type`) | The `days_in_day_type` of the record, as it stands, for each season, day type and year | `representative_period.days_in_day_type` |
| `Conversionls` (`timeslice_in_season`) | 1 for each timeslice and the season of its record | `representative_period.season` |
| `Conversionld` (`timeslice_in_day_type`) | 1 for each timeslice and the day type of its record | `representative_period.day_type` |
| `Conversionlh` (`timeslice_in_daily_time_bracket`) | 1 for each timeslice and the hour of its record | The hour of the record |

A record that states fewer than one hour, or a weight of zero or less, is left out as
`NOT_MAPPED`, and one warning names three records. A weight above 0 whose share of the year is 0
in a double goes out under the same rule: `EQ_SpecifiedDemand` divides an annual demand by
`YearSplit`, so a share of 0 stops the model wherever a fuel states a demand. Two records of one
season and one day type that disagree on `days_in_day_type` keep the value of the first, and
`decisions.md` records the other as `NOT_MAPPED`.

The leg reads the season and the day type of a record under the name that the written model
holds, and not under the name that the record states. So the two records that merge under the
rule above share one `DaysInDayType` row and one slot of the storage equations. The second of
them reaches the report of the disagreeing counts, and a record that states no count of its own
reaches no report where the record that it merges with states one.

A season, a day type or a daily time bracket that no record states gives no row, so the written
model declares no file and no set for it.

#### An invented calendar

`extensions.json` is an optional input. A system that states no `representative_period` record
gets one timeslice for each step of the series, named for the step and counting from 1. Each
one covers an equal share of the year, so `YearSplit` is 1 / the steps of the series and the
shares still sum to 1. `decisions.md` records the whole calendar as a translator default, and
one warning names the snapshots.

A reservoir is a member of the `STORAGE` set too, so a system that holds a reservoir and no
battery takes the same day structure, and "The reservoirs" below states the two rates that it
writes for one.

**An invented calendar states a day structure where the system holds a storage.** OSeMOSYS
tracks the level of a storage by the season, the day type and the daily time bracket, so a
calendar that states none of the three generates no level equation at all and lets a storage
discharge energy that nothing charged. The timestamp of each snapshot states all three:

| Parameter | Value |
| --- | --- |
| `Conversionls` (`timeslice_in_season`) | 1 for each timeslice and the position of the date of its snapshot among the dates of the series, counting from 1 |
| `Conversionld` (`timeslice_in_day_type`) | 1 for each timeslice and the day type `1`, because a series states one kind of day and no other |
| `Conversionlh` (`timeslice_in_daily_time_bracket`) | 1 for each timeslice and the position of its snapshot in its own date, counting from 1 |
| `DaysInDayType` (`days_in_day_type`) | For each season, the weight of one timeslice over the hours that one daily time bracket covers |
| `DaySplit` (`day_split`) | For each daily time bracket and each year, the hours that one bracket covers over the 8760 hours of a year |

A series of 8,760 hourly snapshots gives 365 seasons, 1 day type and 24 daily time brackets. A
series of 17,520 half hourly snapshots gives 365 seasons, 1 day type and 48 brackets.

This is the one reading of a series that keeps the order of the hours.
`S9_and_S10_StorageLevelSeasonStart` carries the level of a storage from season `ls-1` to
season `ls`, so a season that is one date carries it from one date to the next. `SC1` bounds the
level at the start of each bracket of a day, so a bracket that is one step bounds it at each
step. A member of `SEASON` and of `DAYTYPE` must hold digits alone, because the model file writes
`ls-1` and `ls+1` and takes the lowest day type, and each member above is a number. The length of
a member stops nothing, because GNU MathProg reads a number of any length. GNU MathProg reads
`01` and `1` as one member, so a set that holds both states one season twice. "A name holds
letters, digits and underscores alone" above states the rename that the leg runs over every
member of the written model, so a season of `1.0` reaches GNU MathProg as `1_0` and a decimal
point is no number there either. A record of the sidecar can state such a member, and the leg
writes it as the record states it and reports it: one event against the member that it writes,
and one warning that names a few of them. The event is a `VALUE_DERIVED` and not a `NOT_MAPPED`,
because the member does reach the written model.

`DaySplit` states what one occurrence of a daily time bracket covers, and
`S4_NetChargeWithinDay` reads it as the length of one step of the day. OSeMOSYS reads `YearSplit`
for the level at the start of a season and `DaySplit` times `DaysInDayType` for the level at the
start of a day type, so the product of the two must be the `YearSplit` of the timeslice. A day
structure over dated hours gives one bracket to one step inside one date, so `DaySplit` is that
step over the 8760 hours of a year and `DaysInDayType` holds the steps that the weight of the
timeslice states. An hourly series of four snapshots that the leg stretches over a year
therefore states a `DaySplit` of 1 over 8760 and a `DaysInDayType` of 2190.

**The leg writes this day structure only where no record states one.** A representative period
states its own season and its own day type, so a set of records that states either keeps what it
states and the leg replaces none of it. A model that reaches Sienna from OSeMOSYS with no season
gives records that state neither, and such a calendar takes the day structure of its own hours.
`decisions.md` then records each member as a translator default, because no record states it. The
leg also keeps the calendar as it stands in two more cases. A calendar whose timeslices cover two
shares of the year is the first, because `DaySplit` states one share for each daily time bracket
and this structure makes one bracket of each timeslice. A calendar whose timeslices cover one
hour twice is the second, because this structure gives one bracket to each hour of a date and the
two would then share one storage rate.

**The leg reads the hour of each timeslice, and not the snapshots of the series.** A
representative period states the first hour of its span, so the hour of each of its timeslices
follows from the record. A record of January and a record of July give two dates and two seasons,
whatever window the series covers. An invented timeslice states no hour of its own, and takes the
hour of the snapshot that sits at its own place in the series.

**A day structure that the leg writes gives one daily time bracket to each hour of a date.**
`DaySplit` is then one step of the series over the 8760 hours of a year, and `DaysInDayType`
carries the weight of the timeslice. A record of one hour and a weight of one hour states one
hour in both, which is the record that the OSeMOSYS to Sienna leg writes, so a round trip reads
back what it wrote. A record of four hours and a weight of 2190 states one hour for its bracket
and 2190 days for its day type, so one daily time bracket of that model repeats 2190 times. A
storage of such a model cannot cycle inside the four hours that the record repeats. OSeMOSYS
holds the repeats of a day in `DaysInDayType` and in the weeks of a season, and no Sienna field
states either, so the leg writes no such cycle.

**The leg reports each timeslice that reaches the written model in no slot.** `TIMESLICEofSDB` is
the intersection of the three memberships, so a timeslice that states fewer than three sits in no
slot of a storage equation and the dispatch of a storage over those hours moves no level. The leg
records a `NOT_MAPPED` against the empty field of each record that holds such a timeslice, and
writes one warning that counts the timeslices and names a few. A calendar where one record
states a season and another states none reaches this report. A calendar that states no member at
all reaches it only where the leg writes no day structure of its own, which is where the records
state shares that differ or two of them cover one hour.

**The leg reports a YEAR set that leaves a gap.** `S5_and_S6_StorageLevelYearStart` reads year
`y-1` for every year above the lowest, and `S7_and_S8_StorageLevelYearFinish` reads `y+1` for
every year below the highest, so a set of 2030 and 2035 puts the level of a storage outside its
own domain. The leg writes the years that the sidecar names and changes none of them, so it
records a `NOT_MAPPED` against each year that the set holds no year below, names the missing
year in the note, and writes one warning that names a few. This check reads the years and not
the calendar, so it runs for every system that holds a storage.

**The leg reports a day count that it cannot write.** `S11_and_S12_StorageLevelDayTypeStart`
reads `DaysInDayType`, and the written model takes the default of that parameter, 7, where it
holds no row. So a record that states a season, a day type and a count that is not a finite
number above 0 would change the level of a storage with no word in the audit trail. The leg
records a `NOT_MAPPED` against the `days_in_day_type` of each such record, names the default in
the note, and writes one warning that names a few. A record whose season and day type another
record states a count for reaches that count, so the leg reports no fault there. A record that
states a count and no season, or a count and no day type, reaches no `DaysInDayType` row at all,
because the parameter keys both, and the leg reports that record under a rule of its own. The leg reports
a record that states no count at all under the same rule, and only where the records state more
than one day type between them, because `S11_and_S12_StorageLevelDayTypeStart` reads the count
of each day type below the one that it holds.

**The leg reports four more faults of the calendar that it writes.** Each check reads that
calendar and not the records, because the day structure of the series replaces what a record
states, and a structure that the leg writes holds none of the four. A member of `SEASON` or of
`DAYTYPE` that is no whole number is the first. Two records that state one number between them,
such as `01` and `1`, are the second, because GNU MathProg reads a member of these sets as a
double and the set then holds one member for the two. The check reads each member as a double
too, so it names a pair such as `9007199254740992` and `9007199254740993`, which hold different
digits and one double. A season or a day type that the set holds
no member one below is the third, because `S9_and_S10_StorageLevelSeasonStart` reads season
`ls-1`. Two records that state one season, one day type and one daily time bracket between them
are the fourth, because `SC5_MaxChargeConstraint` bounds the sum over every timeslice of one such
slot and the two then share one rate. Each of the four is a `VALUE_DERIVED` against the member
that the leg writes, because every such member does reach the written model, and each one states
its fault in the note of the event. Every report of this group
runs where the system holds a storage, because every equation that they name is a storage
equation.

**A value that the written model cannot hold reaches no row of it.** A datafile states no row
for a value that is no finite number, and GNU MathProg refuses such a row as no numeric data.
An inflow of 1e308 megawatts gives such a value, because the rate that it gives over a year is
infinity. So the writer of the values drops each value that is no finite number, records a
`NOT_MAPPED` against every Sienna field behind it, and writes one warning that names a few.
Every other value of the same component still reaches the written model.

**A year further from the first year than the model file can raise reaches no row.**
`SV4_SalvageValueDiscountedToStartYear` and `SI9_SalvageValueStorageDiscountedToStartYear`
raise 1 plus the discount rate to the power of 1 more than the span of the years of the model,
and `DiscountFactor` raises it to the span itself. So the reader of the years keeps each year
inside the widest span that GNU MathProg holds, which is 14532 years at the rate of 0.05, and
it leaves the rest out. A value that such a year keys reaches no row either, because the
written model holds no row of that year. The report names the record of the sidecar that states
the year.

**Every written number sits under one limit, and a number that the model file divides by sits
above a second one.** GLPK guards each floating-point operation at `0.999` of the limit of a
double: it refuses a product above `0.999` of the largest double, and it refuses a power whose
exponent times the logarithm of its base is above `0.999` of the logarithm of the largest
double. The longest run of data file values that one term of the model file multiplies is five,
which the 'Minimum Annual activity' check states. So the written model holds a magnitude up to
the fifth root of that product limit, which is 4.47565e61, and five numbers of that size
multiply to a number.

The widest division that one term states over a value of a data file is `EQ_SpecifiedDemand`,
which divides `SpecifiedAnnualDemand` times `SpecifiedDemandProfile` by `YearSplit`. Two values
at the cap over one value hold their quotient at 1.11541e-185 or above, so that is the smallest
magnitude of a value that the model file divides by. Every other such division divides a span
of years, or a variable, by `OperationalLife`, by `OperationalLifeStorage` or by `DiscountRate`.

A smaller magnitude that the model file only multiplies is a number of the written model,
because GLPK holds a product that underflows as 0. A floor over every parameter would state the
opposite of a source value near 0, because a row that reaches no file takes the default of its
parameter, and that default is the whole fleet for `CapacityFactor` and no limit at all for an
annual ceiling.

The floor also keeps such a value above the smallest double, which the reader of GNU MathProg
reads as 0. A `YearSplit` that reaches the model as 0 stops `EQ_SpecifiedDemand` wherever a
fuel states a demand, so that one rule covers the reader as well as the arithmetic.

The two limits bound the products and the quotients of the model file that this leg measured.
GLPK guards a sum as well, and the 'Minimum Annual activity' check sums a product over every
timeslice, so the limits alone prove nothing about a sum. That check reads
`TotalAnnualMaxCapacity`, which no step of this leg writes, and the default of -1 keeps the
check out of the model.

otoole writes a data file with the format `%g`, which states six significant digits, so a
written value reaches GNU MathProg rounded. Each limit is itself a number of six digits, so
rounding moves no value across one and the model holds every value that the leg keeps. The
reverse holds in the last digit of a limit alone: a value of 4.475651e61 states the 4.47565e61
that the model holds, and the leg drops it and reports the drop.

The writer of the values of each component group reports a value outside the range against the
Sienna field behind it. A group that writes a table of its own reaches no such writer, so a
pass over the finished tables, `drop_unheld_numbers`, drops what is left and names the key of
the row. The demand of a load is the one value that a group derives over a whole series, so a
load of 6e304 MW reaches the written model through that pass and not through a writer.

**A floor above its own ceiling reaches no row of the written model.** The model file states
eight `check` statements over the data of a model, and GNU MathProg stops before it generates
the model where one of them fails. Two of the eight read a pair of bounds that this leg writes:
the annual activity check refuses a floor of one year above the ceiling of that year, and the
model period activity check refuses a floor of the whole horizon below the sum of the floors of
the years. Each component group writes its own rows, so no group sees the bound that another
group wrote. A pass over the finished tables, `drop_crossed_bounds`, drops the floor of each
pair that crosses and keeps the ceiling, because a ceiling bounds the model where a floor
forces it and the default of a floor is 0.

The pass reads the horizon check the way GNU MathProg reads it. It sums the floors of the years
one at a time, in the order of the `YEAR` set, over the values that the data file states, so
the sum of 1.000006 and 1.000006 is the 2.00002 that the model reads and not the 2.000012 that
a compensated sum gives. The sum of no year is 0, so a floor of the whole horizon below 0 goes
out although no year of that technology states a floor at all.

GNU MathProg sums over a set in the order that the data file states it, so the written model
states the `YEAR` set in the order of the years. The members of every other set are names, which
the leg writes in the order of the text, and the years of a model are numbers: a set of 999,
1000 and 1001 in the order of the text would sum the floor of 999 last and give the check
another number.

The leg writes each bound that these two checks compare as GNU MathProg reads it, and it
reports each value that it restates, so the numbers that it compares are the numbers that GNU
MathProg compares. Two steps move such a value, and the leg takes both. otoole writes a CSV
file at the full precision of a double and reads it back with pandas, which parses a long
decimal to a near double, so a floor of 1.0000149999999999 beside a ceiling of 1.00001 reaches
GNU MathProg as 1.00002 above 1.00001. The reader of GNU MathProg then reads a magnitude below
2.2250738585072014e-308, the smallest double other than a subnormal one, as 0: a floor of
-2e-308 reaches the horizon check as 0 and a floor of 1e-307 reaches it unchanged. The leg tests
the six digits against that threshold, and not the number of the source, because the six digits
of a number on the threshold fall under it. A report of such a bound states the text that the
data file writes, because a subnormal double holds fewer digits than that text. So the three
parameters that the checks read hold six digits and that magnitude in the written model, and not
every digit of a double. A floor of 1.000004 and a ceiling of 1.000001 both reach the written
model as 1, the annual activity check holds and the floor stays. GNU MathProg reads a bound that way whatever
the CSV file holds, and a bound is a limit that the user stated and not a quantity that sums.

Each pass reads one row of each key of each bound, because the pass that keeps one row of each
key runs after it and the written model holds that row alone. Two components that reach one
technology would otherwise give the pass a ceiling that reaches no file of the model. A rule
that drops a bound drops every row of that key for the same reason, so the second row of a pair
cannot take the place of the dropped row. The leg reports a restated bound only where the two
rules leave the row in the written model, so no report names a value that reaches no file.

Four of the other six checks read `TotalAnnualMinCapacityInvestment` and
`TotalAnnualMaxCapacity`, which no step of this leg writes. The last two check that the
`YearSplit` of a year sums to between 0.9999 and 1.0001. GNU MathProg adds that share over the
`TIMESLICE` set in the order that the data file states it, and it adds the six digits that
otoole writes, so the leg sums the stated share of each row of the finished table in that same
order. The pass runs after the pass that renames a member and after the pass that drops a
repeated key, because both change that set: three shares of 0.280255, 0.118062 and 0.601583
sum to 0.9999 in the order of their hours and to one step of a double less in the order of
their names.

**The written model states each share at the full precision of a double**, unlike the three
bounds above, so a reader of the CSV files reads shares of one year that sum to 1. The round
trip of this leg is such a reader, and a share is a quantity that sums and not a limit that the
user stated. otoole states six digits of a share in the data file whatever the CSV file holds,
so the step above still moves a share: the reader of otoole can move one share one step of its
sixth digit. The leg adds one such step for each share of the year. A sum outside the band
reaches a report that states the refusal of the model file, and a sum inside the band by less
than that total step reaches a report of its own, because GNU MathProg can read such a sum on
either side of the edge. Two shares of 0.10000150000000001 and 0.899898 state six digits that
sum to exactly the lowest edge, and the leg reports that year under the second rule. Each
report names the hours that the timeslices of the year cover, so the user reads the gap before
a solver does, and a year that covers more than 8,760 hours reaches the same two rules as one
that covers less.

**A share of the fleet that the written model cannot hold leaves its technology no share at
all.** The share of a timeslice is the megawatts of its hour over the fleet of the technology,
so a fleet far below the megawatts states a share outside the range although both numbers sit
inside it. A timeslice with no row takes the default share of the whole fleet, so the writer of the
shares drops every share of that one technology rather than the one share. The fleet of the technology
then bounds what it can make, and the report names the base power behind the share.

**A life that no component holds reaches no row of the written model.** The model file states
`CapitalRecoveryFactor` as 1 less the discount rate to the power of minus 1, over 1 less that
rate to the power of minus the life. The statement is a `param :=` of every region and every
technology, so glpsol evaluates it for each pair and one fault stops the model before it
generates. Three rules of the writer of the values drop a row of `OperationalLife` or
`OperationalLifeStorage`.

- A life of 0 or below is no life of a component, so the row goes out and the report names the
  life. The divisor is 0 at a life of 0, and it is a number other than 0 at a life below 0, so
  the report of a life below 0 names no division.
- A life above 0 that a double cannot tell from 0 gives a divisor of 0 too, because the power
  of the model file rounds to 1. The leg writes no row of a discount rate, so the written model
  states the one default of the canonical schema and the leg reads that rate to find the limit.
  At the default of 0.05 the limit is 4.55102e-15 years. The limit holds one step of a double
  above the largest life whose divisor a double states as 0, so the leg drops a life between
  the two although GNU MathProg holds it: at 2e-15 the divisor is 1.11e-16 and the model
  solves. That margin makes the rule read the same verdict whatever a platform rounds a power
  to. A life of 1e-15 reaches this rule.
- A life that the model file cannot raise 1 plus the discount rate to overflows a power.
  `SV1_SalvageValueAtEndOfPeriod1` states that power over a technology life, and
  `SI8_SalvageValueStorageAtEndOfPeriod3` states it over a storage life, so this one rule covers
  `OperationalLife` and `OperationalLifeStorage`. The model file raises `DiscountRate` to a
  technology life and `DiscountRateStorage` to a storage life, so each life reads the limit of
  its own rate. The canonical schema states 0.05 for both rates today. A life states a fraction of a year and the
  model file raises the rate to the life itself, so the limit is no whole number: at the rate of
  0.05 it is 14533.1 years, and the leg writes that life and drops 14533.2.

Each drop records a `NOT_MAPPED` against the Sienna field behind the value, and each rule
writes one warning that names a few. The technology keeps every other value that it states, and
the written model reads the default of 1 year that the canonical schema states.

Both lives take all three rules, because a life is a property of a component and not only a
number that the model file divides by. The arithmetic alone would leave `OperationalLifeStorage`
out of the first two rules: the model file declares no `CapitalRecoveryFactorStorage`, it
divides by a storage life in `SI7_SalvageValueStorageAtEndOfPeriod2` alone, which runs where the
storage discount rate is 0 and the written rate is above 0, and `SI8` needs a storage life above
1 year before it runs. So a storage life at or below 0, or below 4.55102e-15 years, reaches no
row although the model file would hold it, and the written model reads the default of 1 year
instead. The model file declares no trade life at all, so `OperationalLifeTrade` takes none of
the three rules.

**The ratio of one key reaches no row where the written model cannot hold its sum.** An
activity ratio states how much of one fuel one unit of the activity of a mode moves, and two
ports of one technology can name one fuel of one region, so the values of the two ports sum.
Each port can state a ratio that a double holds while the sum states one that the written model
cannot multiply. So the writer reads the sum of the key and not the value of the port. Where the
sum reaches no row, each port of the key takes a `NOT_MAPPED` that names the sum, because no
port of that key reaches the written model. A port whose ratio the leg fixed itself states no
Sienna field, so its event names the row of the written model alone.

**A year that the written model holds no row of reaches no row of it.** A canonical table keys
its years in an `Int64` column, and GNU MathProg reads the name of a year as a double. So a year
above 9007199254740992 takes the name of its neighbour, and a year above the `Int64` range stops
the table itself. A `ByYear` field of a sidecar states its own year, and nothing bounds that
number, so the leg drops the `YEAR` member of each year above 9007199254740992 and drops each
value that holds in it. Each drop records a `NOT_MAPPED` against the Sienna field
behind it and writes one warning that names a few. Every other year of the sidecar, and every
other value of the same component, still reaches the written model.

A reader of the components keeps such a year out of its own table too, because the table would
stop the translation before any rule could report the year. The reader of the constraint records
carries the place of a limit in the table and reads the year from the record itself, so a limit
of the year 9223372036854775808 reports like any other year that no row keys.

**The `DaySplit` of a day structure that the leg writes is a translator default.** One bracket of
such a structure covers one step inside one day, which the hours of one date of the calendar
state, so no Sienna field states the share. Two hours of two dates state no step, so a calendar
of one hour of each date gives a bracket of one hour. The event is a translator default whichever calendar the leg
holds: a calendar that the leg invents states no record, a calendar that the leg writes over
records reads the hours of those records and not their weights, and a calendar that keeps the
structure of its records covers one hour for each timeslice, so its `DaySplit` is 1 over 8760.

**A system that holds no storage takes no day structure of its own.** The three sets index
every storage equation that carries a level through the year, and each one multiplies the rows
of the written model, so a model that holds no storage gains nothing from a structure that the
leg writes. An invented calendar of such a system then states none of the three, so `DaySplit`,
`DaysInDayType`, `Conversionls`, `Conversionld` and `Conversionlh` each get no row and the
`SEASON`, `DAYTYPE` and `DAILYTIMEBRACKET` sets each get no member. A calendar that records give
keeps every member that the records state, because the leg drops no value that a model states.

**An invented calendar states the window of the series as a whole year.** A series of 8,760
hourly snapshots covers the year, so each timeslice is one hour, which is exact. A series that
covers more or less than the year gives a timeslice whose weight does not match the clock: a
month of 720 hourly snapshots gives 720 timeslices of 12.1667 hours each, so the written model
states that month as the whole year. The leg cannot hold a part of a year, because the shares
of `YearSplit` must sum to 1, so it reports the window instead. It reads the first snapshot,
the last snapshot and their count, and it divides the covered hours by the 8760 hours of a
year. The model file checks that sum against a band of 0.9999 to 1.0001, so the leg reports the
window where the quotient sits outside that band. A window of 8,759.5 hours sits inside it and
gets no report. Each report is a translator default, and it writes one warning that states the
covered hours and the first snapshot.
[The CAISO round trip](../case_studies/caiso-sa26.md#write-the-model) reports a window of 720
hours from 1 September 2026, and
[the CEN round trip](../case_studies/cen-po12meses-2026-09.md#write-the-model) reports 9,408
hours, because its step is two hours.

**A system that states no series at all gets one timeslice**, and, where it holds a storage,
one season of one day whose one daily time bracket is that timeslice. `DaySplit` is then 1 and
`DaysInDayType` is 1, which agree with a `YearSplit` of 1. The level equations then balance the
storage over the whole year, which is the one span that such a calendar holds. The leg takes the
same structure for a system whose snapshots it cannot pair with its timeslices one for one.

#### The units, and the two parameters that the units fix

Every value of a Sienna system is in MW, MWh, dollars or tonnes. So the `metadata/units` table
states `capacity: MW`, `energy: MWh`, `currency: USD` and `emissions: t`, and the mappings file
beside the written model states the same four. A second run over the written model therefore
reads the same numbers.

| Parameter | Value | Source |
| --- | --- | --- |
| `CapacityToActivityUnit` (`capacity_to_activity_unit`) | 8760, as the default of the parameter | The units above: one MW of capacity runs 8760 MWh in a whole year |
| `DiscountRate` (`discount_rate`) | 0.05, as the default of the parameter | The default of the canonical schema, because no Sienna field states a rate for one region |

Each of the two gets a CSV file with no rows, and the configuration states the number as the
default. Every region and every technology then takes that number, which is how an OSeMOSYS
model states a value that holds for the whole model.

### The demands

`sienna_to_osemosys_map_demands` runs in `sienna_to_osemosys_map_components`, after the bus
group and the calendar group, because a demand is keyed by a region, a fuel, a timeslice and a
year.

OSeMOSYS keys a demand by its region and its fuel, so the bus of a load states both. The
Sienna load gives the demand for an electricity fuel. A fuel that is not electricity has no
Sienna component, so its demand comes from a `load` record of the sidecar.

#### The megawatts of each hour

| The load | The megawatts of one hour | The megawatts where it states no series |
| --- | --- | --- |
| A `PowerLoad` or an `InterruptiblePowerLoad` | The `max_active_power` series of the load x its `max_active_power`, because the series is a share of that rating | Its `max_active_power` |
| A `load` record that states a `bus` | The `p_set` column of the companion parquet, which states megawatts as they stand | Its `p_set` |

A `load` record that states no `bus` describes a load that Sienna itself holds, so it is no
demand of its own and the demand group reads nothing from it.

#### A demand → the energy of the year and the share of each timeslice

A timeslice covers one hour, so the energy of one timeslice is the megawatts of its hour times
the hours of the year that the timeslice covers. Those hours are the `weight` of the
representative period of the timeslice, or 8760 / the hours of the series for an invented
calendar. Two loads on one bus state one demand between them, so their megawatts add up in
each timeslice.

| Parameter | Value | Source |
| --- | --- | --- |
| `SpecifiedAnnualDemand` (`specified_annual_demand`) | The sum over the timeslices of the megawatts of each hour x the hours of the year that its timeslice covers, in MWh, for each year of the model | The series of each load of the fuel |
| `SpecifiedDemandProfile` (`specified_demand_profile`) | The energy of one timeslice / the energy of the whole year, for each timeslice and each year | The same series |
| `AccumulatedAnnualDemand` (`accumulated_annual_demand`) | The same sum, for a load named `<fuel>/accumulated` | The series of that load |

The shares of one fuel sum to 1, because each one is that fuel's own energy divided by the sum
of the same numbers. A load named `<fuel>/accumulated` states the demand that the model can
meet at any time of the year, which is how the forward leg names it, so it gives the annual
total and no profile.

The hour of the series that a timeslice covers is the forward leg's reshape read the other
way. The hours of one representative period follow each other from the `first_timestamp` of
that period, so a timeslice of a period states the one hour that it covers. A timeslice of an
invented calendar states none, so it takes the hour at its own position in the series.

A demand holds in each year of the model, because a Sienna load states one series and no value
for one year.

#### What stops a load from reaching a demand

A model's data never stops a translation, so each load below is left out and every other load
still gives its demand. `decisions.md` carries a `COMPONENT_SKIPPED` event for each one, and
one warning names three of them.

| The load | Why it is left out |
| --- | --- |
| A load whose bus is no bus of the system | OSeMOSYS keys a demand by the region and the fuel of its bus, which the system does not state |
| A load that asks for no energy over the timeslices of the year | A demand of no energy spreads over no profile, so a share of it is a division by zero |
| A load whose `power_units` is not `NATURAL_UNITS` | Its megawatts are a share of a base power, so reading them as megawatts would write a number nobody meant |

### The generators and their operating modes

`sienna_to_osemosys_map_generators` runs in `sienna_to_osemosys_map_components`, after the bus
group and the calendar group, because a technology is keyed by a region and its hourly share by
a timeslice.

Each Sienna generator becomes one OSeMOSYS technology in the region of its bus. The
`ThermalStandard`, the `RenewableDispatch`, the `RenewableNonDispatch`, the `HydroDispatch` and
the `HydroTurbine` of the system all become technologies, because each one puts out
electricity.

#### The electricity output ratio is written as 1

The forward leg rated a generator on the electricity that it puts out. It took the
`ResidualCapacity` of the technology, multiplied it by `CapacityToActivityUnit` / 8760 h and by
the electricity `OutputActivityRatio` of the mode that the generator runs, and it divided every
cost, every emission rate, every fuel ratio and every activity limit of the technology by that
same ratio. No Sienna field states the ratio, so this leg cannot recover it.

So the leg writes the electricity `OutputActivityRatio` of the held mode as 1, and every other
value as the quotient that the forward leg left. One megawatt hour of the activity of the
written technology is then one megawatt hour of electricity, and the written model is the input
model with every value of that technology divided by one number. `decisions.md` carries a
`NOT_MAPPED` event for each value that the ratio scaled, and one warning names three
technologies. A technology that no Sienna component holds follows the same rule, with the
output ratio of the fuel that it puts out; "A technology that no Sienna component holds" below
states it.

`CapacityToActivityUnit` is 8760 for the same reason: the units of the written model are MW and
MWh, so one MW of capacity runs the 8760 MWh of a whole year. The frame group writes that
parameter with no rows and the configuration states 8760 as its default, so `ResidualCapacity`
is the base power of the generator in megawatts. The `capacity_to_activity_unit` of a
`generator` record therefore reaches no table.

#### A generator → a technology, a mode and a fleet

| Parameter | Value | Source |
| --- | --- | --- |
| `ResidualCapacity` (`residual_capacity`) | The base power of the generator, in MW, for each year of the model | `base_power` |
| `OutputActivityRatio` (`output_activity_ratio`) | 1, for the electricity fuel of its bus at the held mode | The rule above |
| `InputActivityRatio` (`input_activity_ratio`) | The ratio of each `fuel_buses` entry, at the held mode | `generator.fuel_buses` |
| `OutputActivityRatio` | The ratio of each `output_buses` entry, at the held mode | `generator.output_buses` |
| `InputActivityRatio`, `OutputActivityRatio` | The `input_ratios` and the `output_ratios` of each other mode, for that mode | `generator.operating_modes` |
| `CapacityFactor` (`capacity_factor`) | The share of its fleet that the generator can use in the hour of the timeslice | The series of the generator, or the capacity below |

A `fuel_buses` entry and an `output_buses` entry are each keyed by the bus of the fuel,
`<region>/<fuel>`, and the leg reads the fuel of that bus under the same rule as the bus group.
The row takes the region of the technology, because OSeMOSYS keys an activity ratio by the
region of the technology that states it. An `operating_modes` entry names the fuel itself.

#### The held mode and the other modes

A Sienna generator runs one operating mode and holds the cost, the flows and the emissions of
that mode itself, so the forward leg kept those out of the sidecar. Each other mode of the
technology travels as an `operating_modes` entry in full, and the bounds of every mode travel
there, the held mode included.

So the leg reads the held mode back this way:

1. An entry that states neither `input_ratios` nor `output_ratios` is the held mode, because
   the forward leg removed the flows of the held mode and of no other mode.
2. Where no entry is like that, the held mode takes the first mode name, counting from 1, that
   no entry claims.

The mode names of a model whose operations mode was not `1` therefore change. OSeMOSYS reads a
mode name as a label, so a renamed mode gives the same model.

#### The share of each hour

OSeMOSYS states the share of its capacity that a technology can use in one timeslice as
`CapacityFactor`, and the share of the energy of a year that it can make as
`AvailabilityFactor`. The forward leg multiplied the two into one hourly derate, so this leg
cannot tell them apart. It writes the whole derate as `CapacityFactor` and leaves
`AvailabilityFactor` at its default of 1, because a Sienna availability limits the power of
each hour and not the energy of the year.

A staged series of a generator is a share of one capacity of its own, and which capacity that
is differs by Sienna type:

| Sienna type | The capacity that one value of its series is a share of |
| --- | --- |
| `ThermalStandard` | `active_power_limits.max` |
| `RenewableDispatch`, `RenewableNonDispatch` | `rating` |
| `HydroDispatch`, `HydroTurbine` | `base_power` |

So the share of its fleet that the generator can use in one hour is the value of that hour times
that capacity, over its base power. A generator that states no series can use the same share in
every hour, which is that capacity over its base power.

A share of 1 is the default of `CapacityFactor`, so a generator that can use its whole fleet in
a timeslice gets no row for that timeslice.

#### What a technology costs, what it emits and what bounds its activity

A Sienna generator states what one megawatt hour of its electricity costs, and its record
states what one megawatt of its capacity costs to build and to keep. Every one of these values
already divides by the electricity output ratio, so the leg writes each one as it stands.

| Parameter | Value | Source |
| --- | --- | --- |
| `VariableCost` (`variable_operation_cost`) | The cost of one MWh at the held mode, in $/MWh, in each year of the model | `own_marginal_cost` of the record, else the proportional term of `operation_cost.variable_operation_cost` plus the proportional term of its `vom_cost` |
| `VariableCost` | The cost of one MWh at each other mode, in each year | `generator.operating_modes[].variable_cost` |
| `FixedCost` (`fixed_cost`) | The yearly charge on one MW of capacity, in each year | `generator.fom_charge_per_mw_year` |
| `CapitalCost` (`capital_cost`) | What one MW of new capacity costs, in each year | `generator.overnight_cost_per_mw` |
| `OperationalLife` (`lifetime`) | How many years the plant runs | `generator.lifetime_years` |
| `EmissionActivityRatio` (`emission_rate`) | The tonnes of each pollutant for one MWh at the held mode, in each year | `own_emission_rates_t_per_mwh` of the record, else `emission_rates_t_per_mwh` |
| `EmissionActivityRatio` | The same, at each other mode | `generator.operating_modes[].emission_rates` |
| `TotalTechnologyAnnualActivityLowerLimit`, `UpperLimit` | The MWh that the technology must and may make, in each year that the record names | `generator.e_sum_min`, `generator.e_sum_max` |
| `TotalTechnologyModelPeriodActivityLowerLimit`, `UpperLimit` | The same over the whole model period | `generator.e_sum_min_horizon`, `generator.e_sum_max_horizon` |
| `TechnologyActivityByModeUpperLimit`, `LowerLimit` | The MWh that one mode must and may make, in each year that the entry names | `generator.operating_modes[].activity_max`, `activity_min` |
| `TechnologyActivityDecreaseByModeLimit` | The most that the activity of one mode can fall from the year before | `generator.operating_modes[].activity_decrease_max` |

**A plant that draws its fuel from a bus prices neither the fuel nor its emissions.** A Sienna
cost curve holds the price of the fuel and a Sienna emission rate holds what the producer of
that fuel emits, because Sienna prices no fuel of its own. A written model prices the fuel at
the technology that supplies it, so the cost and the rates of such a plant are the `own_` fields
of its record, which hold neither. A generator that burns no fuel from a bus has no `own_` field,
and its cost curve and its rates are its own.

**A value that holds in every year.** A Sienna generator states one cost and no cost for one
year, so a value with no year of its own gives one row for each year of the model.
`decisions.md` carries one event for each value and not one for each year.

**A value that equals the default of its parameter gets no row.** OSeMOSYS reads the default
where a model states no row, so a generator that costs 0 to run writes no `VariableCost` row and
an emission rate of 0 writes no `EmissionActivityRatio` row. A limit of 0 is still written,
because `TotalTechnologyAnnualActivityUpperLimit` defaults to -1 and a limit of 0 states that the
technology may not run.

**A curve that states no dollars for each MWh reaches no cost.** `VariableCost` holds what one
MWh of the activity costs, and two kinds of curve state something else. A curve whose
`variable_cost_type` is `FUEL` states how much fuel one MWh burns, such as 10 MMBtu for each MWh,
and the fuel price that turns it into money is not on the curve. A curve whose `power_units` is
`COMPONENT_BASE` states dollars for each per unit hour of the base power of the generator. The
leg writes no cost of such a generator and names it, rather than writing a number that nobody
meant. The `vom_cost` of a curve is dollars for each MWh, which is what `VariableCost` holds, so
it joins the proportional term.

**Three of these parameters are not core OSeMOSYS v1.0.1.**
`TechnologyActivityByModeUpperLimit`, `TechnologyActivityByModeLowerLimit` and
`TechnologyActivityDecreaseByModeLimit` come from the OSeMOSYS MUIO model v5.7. The leg builds
their tables, and the default run leaves their files out and names each one in a warning, as
"The parameter set" above states. Set the sink parameter `wants_every_parameter` to write them.

**`AvailabilityFactor` takes its default for a Sienna generator.** No Sienna generator states a
limit on the energy of a year of its own, because the forward leg folded that limit into the
hourly derate. "The share of each hour" above states the whole rule. A technology that no
Sienna component holds does state one, and the section below gives it.

#### A technology that no Sienna component holds

Sienna holds electricity only, so a technology that supplies a fuel that is not electricity has
no Sienna component. The forward leg wrote such a technology as a `generator` record of the
sidecar, and this leg reads that record back as one OSeMOSYS technology. A demand for a fuel
that is not electricity then has a producer.

A `generator` record gives a technology of its own under two conditions. It must state a `bus`,
and no Sienna generator may carry its name. The record of a Sienna generator holds the fields
that no Sienna field holds, and it states no `bus`, so it gives no second technology.

| Parameter | Value | Source |
| --- | --- | --- |
| `ResidualCapacity` (`residual_capacity`) | The MW of the fuel that already run, in each year of the model | `generator.p_nom` |
| `OutputActivityRatio` (`output_activity_ratio`) | 1, for the fuel of the bus of the record, at the held mode | The rule below |
| `VariableCost` (`variable_operation_cost`) | What one MWh of the fuel costs, in $/MWh, in each year | `generator.marginal_cost` |
| `AvailabilityFactor` (`availability_factor`) | The share of the energy of a year that the technology can make, in each year | `generator.p_max_pu` |

**A record that a model may build keeps its technology although it states no megawatts.** The
forward leg relays a producer that cannot run in its own model: the record states `p_nom` 0 and
`p_nom_extendable` true, and it carries the build cost, the yearly charge and the life of the
source technology. OSeMOSYS holds new capacity as a decision variable in every model, one year
included, so the written technology builds what the demand for its fuel needs, at the price that
the source model stated. A record that states neither `p_nom` nor `p_nom_extendable` is still
left out. A record that a model may build and that states no `p_nom` has a fleet of 0.

`CapacityFactor` is megawatts over the fleet of the technology, so a technology of no fleet has
no share and gets no row. `AvailabilityFactor` alone then bounds what the built capacity makes.

Such a record is the one technology that takes no `TotalAnnualMaxCapacityInvestment` row, so the
written model builds what the demand needs. It still holds no limit from `generator.p_nom_max`,
so the built capacity has no ceiling of its own.

The region and the fuel of such a technology come from the bus of its record, under the same
rule as the bus group. The record names the bus, so a bus that the bus group placed gives its
region and its fuel, and the name of the bus alone answers a bus that the bus group did not
place.

Every other parameter of the two sections above comes from the same field of the record for
both routes. So the emission rates, the capital cost, the fixed cost, the life, the other modes
and the activity limits of such a technology need no rule of their own.

**The output ratio of such a technology is 1 for the same reason.** The forward leg rated it on
the fuel that it puts out. It multiplied the `p_nom` and the activity limits of the record by
the `OutputActivityRatio` of that fuel, and it divided the cost and the emission rates of the
record by the same ratio. No Sienna field and no record field states the ratio, so this leg
writes the ratio as 1 and every other value as the quotient that the forward leg left.
`decisions.md` carries a `NOT_MAPPED` event against the `p_nom` of the record.

**`AvailabilityFactor` comes back for such a technology and not for a Sienna generator.** The
forward leg wrote the `AvailabilityFactor` of a technology that no Sienna component holds as the
`p_max_pu` of its record, and it folded the `AvailabilityFactor` of a Sienna generator into the
hourly derate of its series. So the two routes answer that parameter differently.

#### What stops a generator from reaching a technology

A model's data never stops a translation, so each generator below is left out and every other
generator still gives its technology. `decisions.md` carries a `COMPONENT_SKIPPED` event for
each one, and one warning names three of them under the Sienna type, or the record kind, that
states them.

| The generator | Why it is left out |
| --- | --- |
| A generator whose `power_units` is not `NATURAL_UNITS` | Its megawatts are a share of a base power, so reading them as megawatts would write a number nobody meant |
| A generator of no base power | OSeMOSYS states the share of a fleet that a technology can use, and a generator of no fleet has no share to state |
| A `generator` record of no `p_nom` and no `p_nom_extendable` | The same reason, because the megawatts of the fuel that already run are the fleet of such a technology, and no model may build it one |

### The storages

`sienna_to_osemosys_map_storages` runs in `sienna_to_osemosys_map_components`, after the
generator group, because a storage adds two technologies of its own to the same parameter
tables that a generator fills.

A Sienna `EnergyReservoirStorage` holds its energy, its power and its two efficiencies on one
component. OSeMOSYS holds the energy on a member of the `STORAGE` set, and it gives that member
its power through one technology that charges it and one technology that discharges it. So each
Sienna storage becomes one `STORAGE` member and two technologies, in the region of its bus.

#### The name and the mode of each technology

The forward leg kept neither the name nor the mode of the charging technology and of the
discharging technology, so the leg invents both. The charging technology takes the name of the
storage, an `_` and `charge`; the discharging technology takes `discharge` in the same place.
Each one runs one mode, which the leg names 1.

#### Each efficiency is the activity ratio of its own technology

The forward leg merged two OSeMOSYS values into each Sienna efficiency:

- `efficiency.in` is `TechnologyToStorage` / the electricity `InputActivityRatio` of the
  charging technology.
- `efficiency.out` is the electricity `OutputActivityRatio` of the discharging technology /
  `TechnologyFromStorage`.

Neither factor comes back alone, so the leg writes each storage link as 1 and the whole
efficiency as the activity ratio of its technology. One unit of the activity of each technology
is then one megawatt hour of the energy of the storage: the charging technology draws
1 / `efficiency.in` megawatt hours from its bus to store one, and the discharging technology
sends `efficiency.out` megawatt hours to its bus for each one that it draws. A second forward
run over the written model therefore gives the two efficiencies of the input system.

#### A storage → one STORAGE member and two technologies

| Parameter | Value | Source |
| --- | --- | --- |
| `ResidualStorageCapacity` (`residual_storage_capacity`) | The energy that the storage holds, in MWh, for each year of the model | `storage_capacity` in hours x `base_power` |
| `StorageLevelStart` (`storage_level_start`) | The energy in the storage at the start of the model period, in MWh | `initial_storage_capacity_level` x that energy |
| `MinStorageCharge` (`min_storage_charge`) | The lowest level of the storage, as a share of its energy, for each year | `storage_level_limits.min` |
| `TechnologyToStorage` (`technology_to_storage`) | 1, for the charging technology at mode 1 | The rule above |
| `TechnologyFromStorage` (`technology_from_storage`) | 1, for the discharging technology at mode 1 | The rule above |
| `InputActivityRatio` (`input_activity_ratio`) | 1 / `efficiency.in`, for the electricity fuel of its bus at mode 1 | `efficiency.in` |
| `OutputActivityRatio` (`output_activity_ratio`) | `efficiency.out`, for the electricity fuel of its bus at mode 1 | `efficiency.out` |
| `ResidualCapacity` (`residual_capacity`) | The fleet of the charging technology, in MW of the energy of the storage, for each year | `input_active_power_limits.max` x `base_power` x `efficiency.in` |
| `ResidualCapacity` | The fleet of the discharging technology, in the same unit, for each year | `output_active_power_limits.max` x `base_power` / `efficiency.out` |
| `StorageMaxChargeRate` (`storage_max_charge_rate`) | The fleet of the charging technology x `CapacityToActivityUnit`, in MWh of a year | The fleet above x 8760 |
| `StorageMaxDischargeRate` (`storage_max_discharge_rate`) | The fleet of the discharging technology x `CapacityToActivityUnit`, in MWh of a year | The fleet above x 8760 |
| `CapitalCostStorage` (`energy_capital_cost`) | What one MWh of new energy costs to build, for each year | `storage.energy_overnight_cost` |
| `OperationalLifeStorage` (`storage_lifetime`) | How many years new energy operates | `storage.lifetime_years` |

Each power limit of a Sienna storage is a share of its base power, so the megawatts of a limit
are the share times the base power. The fleet of a technology is in the unit of its activity,
which is a megawatt hour of the energy of the storage, so the megawatts of the charge limit
multiply by `efficiency.in` and those of the discharge limit divide by `efficiency.out`.

**The two rate parameters are in the energy of a year and not in megawatts.**
`SC5_MaxChargeConstraint` bounds a sum of `RateOfActivity`, and
`CAa4_Constraint_Capacity` bounds `RateOfActivity` by the capacity of a technology times its
`CapacityToActivityUnit`. So a rate of P megawatts is P x 8760 there. The default of both
parameters is 0, so a model that states neither holds every storage of a model that holds a
season at zero.

`STORAGE` and `TECHNOLOGY` both take their members from the parameter tables, so the storage
and its two technologies reach their set files with no writer of their own. The `MinStorageCharge`
row of a storage that may empty states 0, which is the default of the parameter, so such a
storage gets no row; "A value that equals the default of its parameter gets no row" holds for
every parameter of this group.

#### A storage with no record

`CapitalCostStorage` and `OperationalLifeStorage` come from the `storage` record of
`extensions.json`, because no Sienna field states either: Sienna prices no build on an
operations model. A system with no record therefore keeps every rating of its storages, and
`decisions.md` carries one `NOT_MAPPED` event for each of the two fields that the record does
not state.

#### What stops a storage from reaching the written model

A model's data never stops a translation, so each storage below is left out and every other
storage still reaches the model. `decisions.md` carries a `COMPONENT_SKIPPED` event for each
one, and one warning names three of them.

| The storage | Why it is left out |
| --- | --- |
| A storage whose `power_units` is not `COMPONENT_BASE` | Its power limits are then already in megawatts, so reading them as shares of its base power would write a number nobody meant |
| A storage of no base power | Its energy and both of its power limits are a share of that base power, so there is nothing to take a share of |
| A storage of no `storage_capacity` | OSeMOSYS states the level of a storage as a share of its energy, so a storage of no energy gives a share that divides by zero |
| A storage whose `efficiency.in` or `efficiency.out` is 0 | Each efficiency becomes the activity ratio of one technology, and an efficiency of 0 gives a ratio that divides by zero |

### The reservoirs

`sienna_to_osemosys_map_reservoirs` runs in `sienna_to_osemosys_map_components`, after the
generator group and the storage group, because a reservoir reads the technology that the
generator group wrote for each of its turbines.

A Sienna `HydroReservoir` holds the energy behind a `HydroTurbine`, and the turbine spends that
energy. OSeMOSYS holds such energy on a member of the `STORAGE` set, and a technology that
draws on that member states a storage link. So each reservoir becomes one `STORAGE` member, and
each turbine that the reservoir feeds gains the link that spends its energy.

#### The turbine stays one technology

The generator group already wrote each `HydroTurbine` as a technology of its own bus, with the
fleet that its base power states and an electricity output ratio of 1. So this group writes no
second technology for a turbine: it joins the `downstream_turbines` of the reservoir to the
table of the generator group, by the integer id that the reservoir names each turbine under,
and writes one row of `TechnologyFromStorage` for each pair and each mode that the turbine runs
in. The first mode is the one that the generator group read, and each other mode comes from the
`operating_modes` of the record of the turbine. The leg writes a row for every one of them,
because the generator group writes an activity ratio for every one of them, and a mode with no
link would put energy on the bus and take none out of the reservoir. No Sienna field states the
link of a mode that a record states, so the leg writes 1 and records a `NOT_MAPPED` against that
mode.

`TechnologyFromStorage` and the electricity `OutputActivityRatio` of the turbine are both 1, so
one unit of the activity of the turbine draws one megawatt hour from the reservoir and sends
one megawatt hour to its bus. The level of an energy reservoir is already the energy that its
turbines can deliver, so the `efficiency` of the turbine has no part in the link.

#### The inflow gets a charging technology of its own

No Sienna component puts the inflow into a reservoir, so the group writes one technology for
it, named `<reservoir>_inflow`, running mode 1. Its storage link is 1 and its fleet is the
megawatts of the inflow, and it takes in no fuel. One unit of its activity therefore stores one
megawatt hour of the energy of the reservoir, and the inflow bounds the energy that it can
store in each timeslice. The solve can leave that technology idle, which is the spillage of the
reservoir. A reservoir of no inflow gets no such technology, so it invents no name and another
component of the system can hold `<reservoir>_inflow` without costing the reservoir its place.

#### The region of the reservoir

A `HydroReservoir` names no bus, so the bus of a turbine that it feeds is what states the
region of the storage. Every turbine of one reservoir must name the same region, because
OSeMOSYS keys a storage by one region.

#### A reservoir → one STORAGE member and the links that move its energy

| Parameter | Value | Source |
| --- | --- | --- |
| `ResidualStorageCapacity` (`residual_storage_capacity`) | The energy that the reservoir holds, in MWh, for each year of the model | `storage_level_limits.max` |
| `StorageLevelStart` (`storage_level_start`) | The energy in the reservoir at the start of the model period, in MWh | `initial_level` |
| `MinStorageCharge` (`min_storage_charge`) | The lowest level of the reservoir, as a share of its energy, for each year | `storage_level_limits.min` / `storage_level_limits.max` |
| `TechnologyFromStorage` (`technology_from_storage`) | 1, for each turbine of the reservoir at each mode that the turbine runs in | `downstream_turbines` |
| `TechnologyToStorage` (`technology_to_storage`) | 1, for the inflow technology at mode 1 | `inflow` |
| `ResidualCapacity` (`residual_capacity`) | The fleet of the inflow technology, in MW, for each year | `inflow` |
| `StorageMaxDischargeRate` (`storage_max_discharge_rate`) | The fleet of every turbine of the reservoir x `CapacityToActivityUnit`, in MWh of a year | `downstream_turbines`, each turbine's fleet x 8760 |
| `StorageMaxChargeRate` (`storage_max_charge_rate`) | The inflow x `CapacityToActivityUnit`, in MWh of a year, where an inflow refills the reservoir | `inflow` x 8760 |

A reservoir states its levels in megawatt hours and its inflow in megawatts only where its
`level_data_type` is `ENERGY`. `STORAGE` and `TECHNOLOGY` both take their members from the
parameter tables, so the reservoir and its inflow technology reach their set files with no
writer of their own. "A value that equals the default of its parameter gets no row" holds for
every parameter of this group, so a reservoir that may empty writes no `MinStorageCharge` row.

#### What stops a reservoir from reaching the written model

A model's data never stops a translation, so each reservoir below is left out and every other
reservoir still reaches the model. `decisions.md` carries a `COMPONENT_SKIPPED` event for each
one, and one warning names three of them.

| The reservoir | Why it is left out |
| --- | --- |
| A reservoir whose `level_data_type` is not `ENERGY` | A level in cubic metres or in metres of head becomes megawatt hours through the `head_to_volume_factor` of the reservoir and the `conversion_factor` of its turbine, and OSeMOSYS holds neither |
| A reservoir of no `storage_level_limits.max` | OSeMOSYS states the lowest level of a storage as a share of the energy that it holds, so a reservoir of no energy gives a share that divides by zero |
| A reservoir that feeds no `HydroTurbine` that reached a technology | The bus of such a turbine is what states the region of the storage, so the reservoir has no region and nothing that spends its energy |
| A reservoir whose turbines name more than one region | OSeMOSYS keys a storage by one region |

`SC5_MaxChargeConstraint` and `SC6_MaxDischargeConstraint` bound every member of the `STORAGE`
set, and both rate parameters default to 0, so a reservoir that states no rate would stop its own
turbines as soon as the model holds a season. OSeMOSYS bounds an activity of a whole year there,
so each rate is a fleet in MW times the `CapacityToActivityUnit` of the written model, which is
8760.

### The lines

`sienna_to_osemosys_map_lines` runs in `sienna_to_osemosys_map_components`, after the reservoir
group, because a line is keyed by a region and its hourly share by a timeslice.

Each Sienna line becomes one OSeMOSYS technology that takes the fuel of its first bus in and
puts the fuel of its second bus out. The `Line` and the `TwoTerminalGenericHVDCLine` of the
system both become technologies, because each one carries electricity between two buses. The
staged lines table also holds a `MonitoredLine`, which the leg reads as a `Line`; SiennaSchemas
0.2 states no such type, so no input document of this leg holds one.

#### One mode for each direction

OSeMOSYS states the flow of a technology at one operating mode, and a mode takes one fuel in
and puts another fuel out. A line that carries power both ways therefore gets two modes: the
direction forward, from the first bus to the second, and the direction back.

The mode of the direction forward is the held mode, which "The held mode and the other modes"
above states the rule for. The mode of the direction back takes the first mode name, counting
from 1, that neither the held mode nor an `operating_modes` entry of the line record claims. A
line that carries nothing back gets no second mode.

#### The two directions share one capacity

OSeMOSYS gives one capacity to the whole technology and shares it among its modes, and Sienna
states the megawatts of each direction on its own. So `ResidualCapacity` is the megawatts that
the larger direction carries, and the `InputActivityRatio` of each mode is the share of that
capacity that its own direction carries. One unit of the activity of the larger direction is
then one megawatt hour of the fuel that the line takes in.

The megawatts of each direction come from the Sienna type:

| Sienna type | The megawatts of the direction forward and of the direction back |
| --- | --- |
| `Line` | `rating` x `base_power`, each way, because a Line carries its rating both ways |
| `TwoTerminalGenericHVDCLine` | `operational_flow_limit.from_to_max` and `.to_from_max`, each capped by the smallest of `rating`, `rating_from` and `rating_to`. A line that states no `operational_flow_limit` carries that cap each way. |

#### The loss is the quotient of the two activity ratios

The forward leg wrote the loss of the line as 1 less the output ratio over the input ratio of
its mode. So the `OutputActivityRatio` of each mode is the `InputActivityRatio` of that mode
times 1 less the loss, and a second forward run over the written model gives the loss of the
input system. A `Line` states no loss curve, so each of its modes puts out what it takes in.

| Parameter | Value | Source |
| --- | --- | --- |
| `ResidualCapacity` (`residual_capacity`) | The megawatts that the larger direction carries / the share of its capacity that the line may use, in each year | The table above, and `p_max_pu` of the record |
| `InputActivityRatio` (`input_activity_ratio`) | The megawatts of one direction / the megawatts of the larger direction, for the fuel that the direction takes in, at its own mode | The table above |
| `OutputActivityRatio` (`output_activity_ratio`) | That ratio x 1 less the loss of the line, for the fuel that the direction puts out, at its own mode | `loss.value_curve.function_data.proportional_term` |
| `AvailabilityFactor` (`availability_factor`) | The share of its capacity that the line may use, in each year | `p_max_pu` of the record |
| `VariableCost` (`variable_operation_cost`) | What one MWh that the line sends costs x the `InputActivityRatio` of the held mode, in $/MWh, in each year | `marginal_cost` of the record |
| `CapacityFactor` (`capacity_factor`) | The share of its capacity that the line may use in the hour of the timeslice | The `p_max_pu` column of the companion parquet that `p_max_pu_series` of the record names |

**Sienna holds the capacity of the line and its availability in one number.** The forward leg
wrote `operational_flow_limit.from_to_max` as the capacity times the `AvailabilityFactor` of
the year, and it kept that factor in the `p_max_pu` of the line record. So the leg divides the
megawatts of the larger direction by that share and writes the share as `AvailabilityFactor`. A
line whose record states no `p_max_pu` keeps the megawatts that it states, and
`AvailabilityFactor` takes its default of 1.

**A line whose record states `has_stand_in_limit` gets no `ResidualCapacity` row.** The source
model stated no binding limit for such a line, so the forward leg gave it a finite rating that
never binds. With no `ResidualCapacity` row, and with `CapitalCost` and `FixedCost` at their
default of 0 and both capacity limits at their default of -1, OSeMOSYS builds whatever the flow
of the line needs at no cost. That is the capacity that the source model stated.
`decisions.md` carries a `NOT_MAPPED` event against the line, and one warning names three
lines. The activity ratios of such a line are written as they stand, so its loss survives.

**A share of 1 gets no `CapacityFactor` row**, which is the rule that the generator group
states.

#### The other operating modes of the line record reach no table

The record of a line holds each mode of the technology that the Sienna line does not run, with
the flows of that mode in full. The forward leg wrote each such mode that puts out electricity
and takes none in as a `ThermalStandard` of its own, named `<line>/import/<mode>`, and the
generator group already writes that component as a technology. So writing the
`operating_modes` of the record on the line would count that mode twice.

The leg therefore reads the two directions of the line from the line itself, and records one
`NOT_MAPPED` event for each line whose record states a mode of its own, with one warning naming
three lines. The cost and the bounds of such a mode are left out with it.

#### What stops a line from reaching a technology

A model's data never stops a translation, so each line below is left out and every other line
still gives its technology. `decisions.md` carries a `COMPONENT_SKIPPED` event for each one,
and one warning names three of them under the Sienna type that states them.

| The line | Why it is left out |
| --- | --- |
| A `Line` whose `power_units` is not `COMPONENT_BASE` | The rating of a `Line` is a share of its own base power, so reading the rating of a line on another basis as megawatts would write a number nobody meant |
| A line whose two buses balance in two regions | OSeMOSYS keys a technology, and each activity ratio of that technology, by one region, so such a line has no one region to run in |
| A line that carries no power either way | A technology of no capacity moves nothing |

### The trade routes

`sienna_to_osemosys_map_trade` runs in `sienna_to_osemosys_map_components`, after the line
group, because a trade route is keyed by two regions and a fuel.

OSeMOSYS moves a fuel from one region to another with a trade route, and no Sienna component
holds a route. So the forward leg wrote each route as a `conversion` record of the sidecar,
whose `bus0` and `bus1` name the region and the fuel of each end as `<region>/<fuel>`.

**A `conversion` record whose two buses balance in two regions is a trade route.** A record
whose two buses balance in one region is a technology, which the section below states. The leg
reads the region and the fuel of each bus under the same rule as the bus group, so a bus that
the bus group placed gives its region and its fuel and the name of the bus alone answers a bus
that the bus group did not place.

| Parameter | Value | Source |
| --- | --- | --- |
| `TradeRoute` (`transport_route`) | 1, in each year that the record states the route as active in | `active` |
| `TradeLossBetweenRegions` (`line_loss`) | 1 less the share of the flow that reaches the other end, in each year | `efficiency` |
| `ResidualTradeCapacity` (`residual_transport_capacity`) | The MW of the route that already run, in each year | `p_nom` |
| `AvailabilityFactorTrade` (`transport_availability_factor`) | The share of its capacity that the route may use, in each year | `p_max_pu` |
| `CapitalCostTrade` (`transport_capital_cost`) | What one MW of new capacity costs, in $/MW, in each year | `overnight_cost_per_mw` |
| `OperationalLifeTrade` (`transport_lifetime`) | How many years the route runs, in each year | `lifetime_years` |
| `DiscountRateTrade` (`transport_discount_rate`) | The rate that the build cost annuitises at | `discount_rate` |
| `TotalAnnualMinCapacityFactorTrade` (`transport_total_annual_min_capacity_factor`) | The share of its capacity that the route must move, in each year | `capacity_factor_min` |
| `TradeCapacityToActivityUnit` (`transport_capacity_to_activity_unit`) | 8760, because one MW of the capacity of the route moves the energy of a whole year | The units of the model, else `capacity_to_activity_unit` |
| `TotalAnnualMaxTradeInvestment` (`total_annual_max_transport_investment`) | The MW that one year may add, in that year | `max_growth` |
| `TotalTradeAnnualActivityLowerLimit` | The MWh that the route must move in one year, in that year | `e_sum_min` |
| `TotalTradeAnnualActivityUpperLimit` | The MWh that the route may move in one year, in that year | `e_sum_max` |

**A value that the record keys by its own year reaches that year alone.** The last three rows
of the table state a value for each year, so each one gets a row in the year that it names and
no row in another year of the model. Every other row holds in each year of the model, which is
the rule that the generator group states.

**A year that the record closes the route in gets no `TradeRoute` row.** The default of the
parameter is 0, which closes the route, so OSeMOSYS reads a year with no row as a year that the
route is closed in. The `active` field of a second forward run over the written model therefore
names the open years alone, and the two models move the same energy.

**Eleven of these parameters are not core OSeMOSYS v1.0.1.** `TradeRoute` is the only one that
OSeMOSYS v1.0.1 states, and every other row of the table comes from tz-osemosys v0.4.1. The
default run writes `TradeRoute.csv` and names each of the other eleven in a warning, as "The
parameter set" above states. Set the sink parameter `wants_every_parameter` to write them.

#### What stops a record from reaching a trade route

A model's data never stops a translation, so each record below is left out and every other
record still gives its route. `decisions.md` carries a `COMPONENT_SKIPPED` event for each one,
and one warning names three of them.

| The record | Why it is left out |
| --- | --- |
| A record whose two ends name two fuels | OSeMOSYS keys a trade route by one fuel, so a record that takes one fuel out of a region and puts another fuel into the next has no fuel to key a route by |

### The conversions and the exports

`sienna_to_osemosys_map_conversions` runs in `sienna_to_osemosys_map_components`, after the
trade group, because a technology is keyed by a region.

Sienna holds electricity only, so a technology that moves or converts another fuel, and a
technology that takes energy out of the model, have no Sienna component. Each one travels as a
`conversion` record of the sidecar, which states the bus of the fuel that it takes in, the bus
of each fuel that it puts out and the share of the first that reaches each of the others.

**A `conversion` record whose two buses balance in one region is a technology.** A record whose
two buses balance in two regions is a trade route, which the section above states. A record
that states no `bus1` takes its fuel out of the model, so its technology takes one fuel in and
puts nothing out.

#### The input ratio of the fuel that rates the record is 1

A record states each of its values for one megawatt hour of the fuel that it takes in at
`bus0`: its `p_nom` is the megawatts that go in, its `efficiency` is the megawatt hours that
reach `bus1` for each one, and its `marginal_cost` and its emission rates are both for one
megawatt hour that goes in.

So the leg writes the `InputActivityRatio` of that fuel as 1. One unit of the activity of the
written technology is then one megawatt hour of the fuel that goes in, and every other value is
the value that the record states.

| Parameter | Value | Source |
| --- | --- | --- |
| `InputActivityRatio` (`input_activity_ratio`) | 1, for the fuel of `bus0`, at the held mode | The rule above |
| `OutputActivityRatio` (`output_activity_ratio`) | The share of the fuel that goes in that reaches `bus1`, for the fuel of that bus | `efficiency` |
| `OutputActivityRatio`, `InputActivityRatio` | The share of `bus2` and of `bus3`: a share above 0 is a fuel that goes out, and a share below 0 is a fuel that goes in | `efficiency2`, `efficiency3` |
| `ResidualCapacity` (`residual_capacity`) | The MW of the fuel that goes in that already run, in each year | `p_nom` |
| `AvailabilityFactor` (`availability_factor`) | The share of the energy of a year that the technology can make, in each year | `p_max_pu` |
| `VariableCost` (`variable_operation_cost`) | What one MWh of the fuel that goes in costs, in $/MWh, at the held mode, in each year | `marginal_cost` |
| `EmissionActivityRatio` (`emission_rate`) | The tonnes of each pollutant for one MWh of the fuel that goes in, at the held mode, in each year | `emission_rates_t_per_mwh` |
| `CapitalCost` (`capital_cost`) | What one MW of new capacity costs, in $/MW, in each year | `overnight_cost_per_mw` |
| `FixedCost` (`fixed_cost`) | The yearly charge on one MW of capacity, in each year | `fom_charge_per_mw_year` |
| `OperationalLife` (`lifetime`) | How many years the technology runs | `lifetime_years` |
| `TotalTechnologyAnnualActivityLowerLimit`, `UpperLimit` | The MWh that the technology must and may make in one year, in that year | `e_sum_min`, `e_sum_max` |

The region and the fuel of each bus come from the name of the bus, under the same rule as the
bus group. Every row takes the region of `bus0`, because OSeMOSYS keys an activity ratio by the
region of the technology that states it.

**A value that holds in every year, and a value of one year.** The last row of the table states
a value for each year, so each one gets a row in the year that it names. Every other row holds
in each year of the model, which is the rule that the generator group states.

#### The other operating modes of the record reach no table

A record of a fuel that is not electricity travels once for each mode of its technology that
has a flow, and the forward leg names each mode after the first `<name>/mode<mode>`. So the
sidecar already holds each other mode as a record of its own, and the `operating_modes` of a
record state a mode that the written model holds twice. The leg records one `NOT_MAPPED` event
for each record that states one, with one warning naming three records.

#### What stops a record from reaching a technology

A model's data never stops a translation, so each record below is left out and every other
record still gives its technology. `decisions.md` carries a `COMPONENT_SKIPPED` event for each
one, and one warning names three of them.

| The record | Why it is left out |
| --- | --- |
| A record that states no `bus0` | A record states each of its values for one MWh of the fuel that it takes in at `bus0`, so there is no fuel to rate the technology on |

### The emission policies

`sienna_to_osemosys_map_policies` runs in `sienna_to_osemosys_map_components`, after the
conversion group, because a tag of a policy names a technology that another group wrote.

An operations system has no emission limit, no renewable target and no reserve margin, so the
forward leg wrote each one as a `constraint` record of the sidecar. The `type` of the record
names the policy, its `limits` hold one right-hand side for each span, and its `members` name
what the weighted sum counts.

#### Which policy a record states

The `type` of the record names the kind of policy, and the member classes say whether OSeMOSYS
keys it by one region or by a region group. A record that names a member of class `region` is a
policy of a region group, and every other record is a policy of one region. Where a kind has
one form only, which is the reserve margin, the record takes that form whatever it names.

| `type` | Names a region member | The policy |
| --- | --- | --- |
| `primary_energy` | no | An emission limit of one region |
| `primary_energy` | yes | An emission limit of a region group |
| `renewable_share` | no | A renewable target of one region |
| `renewable_share` | yes | A renewable target of a region group |
| `reserve_margin` | either | A reserve margin of one region |

#### The region or the region group that holds the policy

OSeMOSYS keys each policy by one region or by one region group, and a Sienna system states
neither against a record. So the leg reads the key off the record:

- a policy of a region group takes the part of the name of the record before its pollutant, for
  an emission limit, and before the kind of the policy for a renewable target;
- a renewable target and a reserve margin of one region take the part of the name before the
  kind of the policy, and the part must name a region of the written model;
- an emission limit of one region takes the region of its technology members, else the part of
  the name before the pollutant, else the one region of a model that holds one region.

The forward leg named an emission limit after its region only where two regions held a limit on
that pollutant, so the name alone does not always state the region. Its members are the
technologies of one region that emit the pollutant, which is why the members answer first.

#### A policy → one limit, one membership and one tag for each member

| Parameter | Value | Source |
| --- | --- | --- |
| `AnnualEmissionLimit` (`annual_emission_limit`) | The tonnes that the region may emit in one year | A `limits` entry of the span `year` |
| `ModelPeriodEmissionLimit` (`model_period_emission_limit`) | The tonnes that the region may emit over the whole model period | A `limits` entry of the span `horizon` |
| `AnnualEmissionLimitRegionGroup` (`annual_emission_limit_region_group`) | The tonnes that the region group may emit in one year | A `limits` entry of the span `year` |
| `REMinProductionTarget` (`generation_fraction_requirement`) | The least share of the tagged production of the region, in one year | A `limits` entry of the span `year` |
| `RegionGroupREMinProductionTarget` (`region_group_generation_fraction_requirement`) | The least share of the tagged production of the region group, in one year | A `limits` entry of the span `year` |
| `ReserveMargin` (`reserve_margin`) | The ratio of the tagged capacity to the tagged peak demand of the region, in one year | A `limits` entry of the span `year` |
| `RegionGroupTagRegion` (`region_group_tag_region`) | 1, in each year of the model | A `members` entry of class `region` |
| `RETagTechnology` (`renewable_tag_technology`) | 1 where the production of the technology counts as renewable, in each year of the model | A `members` entry of class `technology` of a renewable target |
| `RETagFuel` (`renewable_tag_fuel`) | 1 where the production of the fuel counts toward the target, in each year of the model | A `members` entry of class `fuel` of a renewable target |
| `ReserveMarginTagTechnology` (`reserve_margin_tag_technology`) | The share of the capacity of the technology that counts toward the margin, in each year of the model | A `members` entry of class `technology` of a reserve margin |
| `ReserveMarginTagFuel` (`reserve_margin_tag_fuel`) | 1 where the demand for the fuel needs the margin, in each year of the model | A `members` entry of class `fuel` of a reserve margin |

**A limit of one year holds in the year that it names.** The `investment_period` of the entry
names that year, and the leg writes one row in that year alone. A limit of the span `year` that
names no year states no year to hold in, so it reaches no parameter and the leg reports it. A
limit of the span `horizon` takes no year, because `ModelPeriodEmissionLimit` is keyed by the
region and the pollutant alone.

**The year of a limit is a year of the model.** The years of the model are the years that the
sidecar names, and the `investment_period` of a limit names one, so a sidecar that holds a
policy and nothing else still gives the model the years of its limits.

**A membership and a tag hold in each year of the model.** The forward leg kept the regions of
a region group, and the value of a tag, of the earliest year that stated one, and it reported
each later year that disagreed. So the record states one value for the whole model, and the leg
writes it in every year.

**A tag is keyed by the region of its member, and not by the key of the policy.** A member of a
policy of one region takes the region of that policy. A fuel member of a region group takes the
region of its bus, which the record names as `<region>/<fuel>`, under the rule that the bus
group states. A technology member of a region group takes the region that a parameter table of
the written model already states for that technology.

**A member that the record does not weight counts whole.** The record names such a member
without a coefficient, so the tag takes the whole share of 1. A member of class `region` always
takes 1, because OSeMOSYS states a membership as a flag.

#### Three tags hold 0 or 1 alone

The OSeMOSYS model file declares `RETagTechnology`, `RETagFuel` and `ReserveMarginTagFuel` as
`binary`, and GNU MathProg refuses a datafile that gives such a parameter another number. So the
leg writes 1 for a coefficient above 0 and 0 for a coefficient below it, and the whole of the
member counts toward the policy. A tag of 0 equals the default of the parameter, so it writes no
row.

The coefficient of the record reaches no parameter this way. `decisions.md` carries one
`NOT_MAPPED` event against each member that states a coefficient other than 0 or 1, and the leg
writes one warning that names a few of them. `ReserveMarginTagTechnology` is not binary, so a
member of a reserve margin keeps the share of its capacity.

**A share above 1 reaches no row.** The model file declares `ReserveMarginTagTechnology` a share
of 0 to 1, so a `members` entry that weights a technology above 1, or below 0, states a number
that GNU MathProg refuses and the model does not load. The leg leaves that one member out and
keeps every other member of the record. `decisions.md` carries one `NOT_MAPPED` event that names
the weight of the record, and the leg writes one warning that names a few of them.

**The exogenous emission reaches no row.** The forward leg wrote the limit less the exogenous
emission as one number, so no Sienna field states the exogenous emission on its own. The
written model states no `AnnualExogenousEmission` and no `AnnualExogenousEmissionRegionGroup`,
and OSeMOSYS reads the default of 0 for both. `decisions.md` carries one `NOT_MAPPED` event for
each emission limit that says so.

**Four of these parameters are not core OSeMOSYS v1.0.1.**
`AnnualEmissionLimitRegionGroup`, `AnnualExogenousEmissionRegionGroup`,
`RegionGroupREMinProductionTarget` and `RegionGroupTagRegion` come from tz-osemosys v0.4.1, so
the default run names each of them in a warning, as "The parameter set" above states. Set the
sink parameter `wants_every_parameter` to write them. Every other row of the table is core
OSeMOSYS v1.0.1.

**The `EMISSION` and `REGIONGROUP` members follow from the parameter tables.** The pollutant
column of `AnnualEmissionLimit` names an `EMISSION` member, and the region group column of
`RegionGroupTagRegion` names a `REGIONGROUP` member, so
`sienna_to_osemosys_relate_components` derives both sets. "Who writes a set" above states the
rule.

#### What stops a record from reaching a parameter

A model's data never stops a translation, so each record below is left out and every other
record still gives its policy. `decisions.md` carries a `COMPONENT_SKIPPED` event for each one,
and one warning names three of them.

| The record | Why it is left out |
| --- | --- |
| A record whose `type` names none of the three policies | OSeMOSYS holds an emission limit, a renewable target and a reserve margin, and no parameter holds another weighted sum over named components |
| An emission limit that states no `carrier_attribute` | OSeMOSYS keys an emission limit by its pollutant, so a record that names none has no `EMISSION` member to key the limit by |
| A record whose `sense` is not the sense of its policy | OSeMOSYS holds the sum of each policy one way only: an emission limit is a ceiling, and a renewable target and a reserve margin are floors |
| A record whose region or region group the leg cannot read | OSeMOSYS keys each policy by one region or by one region group, and neither the members of the record nor its name state one |

Two further values of a record that the leg keeps reach no parameter. `decisions.md` carries one
`NOT_MAPPED` event for each one, and one warning names three of them.

| The value | Why it reaches no parameter |
| --- | --- |
| A `limits` entry whose span is neither `year` nor `horizon` | OSeMOSYS holds a limit of one year and a limit of the whole model period, and it holds no limit of an hour, a day, a week or a month |
| A `members` entry whose class the policy holds no tag for | OSeMOSYS holds an emission limit over the whole region, so the technologies that such a record names reach no parameter, and a region member of a policy of one region names no region group to join |
| A `members` entry of a region group whose region the written model does not state | OSeMOSYS keys the tag of a member by the region of that member, and no parameter table of the written model states a region for it |

## Not translated

The frame, the calendar, the buses and the demands leave these out. A later section adds the
ones that a later component group reads.

| What the Sienna system states | Why it reaches no OSeMOSYS table |
| --- | --- |
| The `Area` and the `LoadZone` of a bus | A bus is one OSeMOSYS region of its own, so neither group of buses has a home. `REGIONGROUP` is the nearest OSeMOSYS set, and no parameter of this group names it. |
| The `base_voltage` and the `bustype` of a bus | OSeMOSYS holds no electrical data. |
| The `value_of_lost_load` of a `bus` record | OSeMOSYS states no unserved energy variable. |
| The timestamps of the series | OSeMOSYS keys a value by its timeslice and not by its hour, so the calendar keeps the hour count and the weight and drops the clock. |
| The order of the hours inside a weighted representative period that states no season | The leg gives one daily time bracket to each hour of a date, so a bracket of a record of many hours stands for every hour that the record repeats and a storage cannot cycle inside the record. One season for each record, with a bracket of one hour and `DaysInDayType` from the weight, holds that cycle: about 40 lines in this leg and two scenarios. |
| The `available` of a load | OSeMOSYS states no availability of a demand, so the leg writes the demand of every load. |
| The `active_power`, the `reactive_power`, the `max_reactive_power` and the `base_power` of a load | OSeMOSYS holds no electrical data, and the energy of the year comes from the series and not from one hour of it. |
| The `conformity` of a load | OSeMOSYS has no load conformity concept. |
| The `operation_cost` of an `InterruptiblePowerLoad` | OSeMOSYS states no unserved energy variable, so it prices no demand that the model does not meet. |
| The `carrier`, the `type` and the `sign` of a `load` record | A fuel takes its name from the bus of the load, and OSeMOSYS states no sign of a demand. |
| The `prime_mover_type` and the `fuel` of a generator, and the `carrier` and the `category` of its record | OSeMOSYS states the kind of a technology as an annotation of the canonical stage, and the written otoole model holds no annotation table. |
| The `rating`, the `active_power`, the `reactive_power` and the `power_factor` of a generator | OSeMOSYS holds no electrical data. The rating of a renewable generator is read as the capacity that its series is a share of, and nothing else. |
| The `active_power_limits.min` of a generator | OSeMOSYS states no minimum stable level, which is why the forward leg writes that limit as 0. |
| The `status`, the `time_at_status`, the `ramp_limits` and the `time_limits` of a generator | OSeMOSYS states no unit commitment data. |
| The `available` of a generator | OSeMOSYS states no availability of a technology, so the leg writes the technology of every generator. |
| The `committable` and the `efficiency` of a `generator` record | Each one is a PyPSA field of the round trip, and OSeMOSYS states the efficiency of a technology as its activity ratios. The leg reads `p_nom_extendable` of a record that holds a producer of a fuel that is not electricity, which states that a model may build that producer; it reads no `portfolio.json`, so the bounds and the prices of new capacity below are what the written model has no home for. |
| The `fixed`, the `start_up` and the `shut_down` of a generator's `operation_cost` | OSeMOSYS charges a fixed cost on capacity and not on a plant, which `FixedCost` holds, and it states no unit commitment cost. |
| The `unit_size_mw`, the `p_nom_min`, the `p_nom_max`, the `discount_rate`, the `technical_life_years`, the `build_year`, the `retirement_year`, the `max_growth`, the `min_growth`, the `max_growth_rate`, the `min_growth_rate`, the `max_growth_floor`, the `capacity_factor_min`, the `production_share_min` and the `production_share_max` of a `generator` record | Each one bounds or prices new capacity, and this epic writes a dispatch model over the years that the sidecar names. OSeMOSYS holds each of them, so a later epic that writes a capacity expansion model can add them: about 100 lines in this leg. |
| The `marginal_cost_series` of a `generator` record | OSeMOSYS prices a technology by the year and not by the hour. |
| The `operation_cost` of a storage | OSeMOSYS prices the activity of the charging technology and of the discharging technology as a `VariableCost` of each. A later rung can write both from the charge cost and the discharge cost of the `StorageCost`: about 40 lines in this leg. `decisions.md` records neither cost today. |
| The `prime_mover_type`, the `storage_technology_type`, the `rating`, the `active_power`, the `reactive_power`, the `conversion_factor` and the `cycle_limits` of a storage | OSeMOSYS holds no electrical data and no storage technology, and it states the energy of a storage in megawatt hours, so the conversion factor of 1 that the forward leg wrote has no home. |
| The `self_discharge` and the `standing_loss` of a storage | OSeMOSYS states no loss of a level that a storage holds, so the written model keeps the whole level from one timeslice to the next. A storage that loses 1 percent of its level each hour therefore holds more energy in the written model than the source model gives it. |
| The `available`, the `energy_units`, the `dynamic_injector`, the `ramp_limits` and the `reactive_power_limits` of a storage | OSeMOSYS states no availability of a storage, no unit commitment data and no electrical data, so the leg writes the storage of every row. It reads `storage_capacity` as hours of the base power, as every other leg of this translator does, and it reads no `energy_units`. |
| The `storage_level_limits.max` and the `storage_target` of a storage | OSeMOSYS holds the highest level of a storage at its capacity and states no end of horizon target, which the forward leg read from `StorageBalanceYear`, `StorageBalanceSeason` and `StorageBalanceDay`. |
| The `duration_max_hours`, the `cyclic_state_of_charge_per_period`, the `cyclic_state_of_charge_per_season`, the `cyclic_state_of_charge_per_day` and the `charge_fom_cost` of a `storage` record | `StorageMaxHours` and the three storage balance flags come from tz-osemosys v0.4.1 and not from core OSeMOSYS v1.0.1, and `FixedCost` charges the capacity of the charging technology. A later rung can write all five: about 60 lines in this leg. |
| The `max_hours`, the `state_of_charge_initial`, the `inflow_mw` and the `inflow_series` of the `storage` record of a hydro generator | The reservoir of a hydro generator reaches an OSeMOSYS storage only where the system holds it as a `HydroReservoir` component. A `storage` record of a hydro generator states the same three values, and this leg reads none of them: about 40 lines in this leg would read the record into the same rows that the reservoir group writes. |
| The `outflow` of a reservoir | OSeMOSYS states no outflow that a storage must release, so the written model holds the energy of the reservoir and not the water that leaves it. `decisions.md` carries one `NOT_MAPPED` event for each reservoir that states a non-zero outflow, and one warning names three of them. |
| The `spillage_limits` and the `evaporative_loss` of a reservoir | OSeMOSYS states neither. The solve can leave the inflow technology idle, which spills the whole inflow, and nothing bounds that spillage or takes a standing loss off the level. |
| The `inflow` series of a reservoir | The written model holds the inflow as the fleet of the inflow technology, and it states no `CapacityFactor` for that technology, so `CapacityFactor` takes its default of 1 and a run refills the storage at the inflow of the component in every timeslice. The PLEXOS leg writes the `inflow` field as the peak of the Natural Inflow profile, so a model that came that way refills at the peak. A series whose mean is 10 MW and whose peak is 30 MW therefore gives the model three times the water of a year. `decisions.md` carries one `NOT_MAPPED` event for each such reservoir, and the leg writes one warning. To write one `CapacityFactor` row for each timeslice from the series is about 60 to 80 lines in this leg. |
| One HydroTurbine that two reservoirs name in `downstream_turbines` | The turbine gains a storage link of 1 against each reservoir, so each megawatt hour that it makes draws one megawatt hour from both. The written model then holds less energy for the turbine than the source model gives it. OSeMOSYS states no link that spends either of two storages, so no row of the written model holds that choice. |
| The `level_targets` of a reservoir | OSeMOSYS states no end of horizon target for a storage, as it states none for an `EnergyReservoirStorage`. |
| The `available`, the `intake_elevation`, the `head_to_volume_factor`, the `upstream_reservoirs` and the `upstream_turbines` of a reservoir | OSeMOSYS holds no cascade and no water, so a chain of reservoirs reaches one storage for each reservoir and no flow between them. |
| The `operation_cost` of a reservoir | OSeMOSYS prices the activity of a technology and the capacity of a storage, and it prices neither a level shortage, nor a level surplus, nor spillage. |
| The `efficiency`, the `conversion_factor`, the `outflow_limits`, the `travel_time` and the `powerhouse_elevation` of a `HydroTurbine` | The level of an energy reservoir is already the energy that its turbines can deliver, so the storage link of a turbine is 1 and its efficiency has no part in it. OSeMOSYS holds no water and no travel time. |
| The `r`, the `x`, the `b`, the `g`, the `angle_limits` and the `parameter_units` of a `Line` | OSeMOSYS holds no electrical network, so a written model is a transport model with no impedance. |
| The `rating_b` and the `rating_c` of a `Line` | Nothing applies the emergency ratings of a line, so the written model holds the normal rating only. |
| The `available` of a line | OSeMOSYS states no availability of a technology, so the leg writes the technology of every line. |
| The `active_power_flow` and the `reactive_power_flow` of a line | Each one is a solved flow and not an input of the model. |
| The `reactive_power_limits_from` and the `reactive_power_limits_to` of a `TwoTerminalGenericHVDCLine` | OSeMOSYS holds no reactive power. |
| The `from_to_min` and the `to_from_min` of an `operational_flow_limit` | OSeMOSYS states no lowest flow that a technology must carry in one hour. `TechnologyActivityByModeLowerLimit` bounds the energy of a whole year and not the power of an hour. |
| The `constant_term` of the loss curve of a line | OSeMOSYS states the loss of a technology as the quotient of two activity ratios, which is a share of the flow and not a fixed number of megawatts. `decisions.md` carries one `NOT_MAPPED` event for each line that loses a fixed number of megawatts, and one warning names three of them. |
| The `operating_modes` of a `controllable_line` record | The Sienna system holds each mode of the line that puts out electricity and takes none in as a generator of its own, so writing those modes on the line would count each one twice. "The other operating modes of the line record reach no table" above states it. |
| The `carrier`, the `is_conversion`, the `p_nom_extendable`, the `p_min_pu` and the three `has_time_varying_` fields of a `controllable_line` record | OSeMOSYS states the kind of a technology as an annotation of the canonical stage, which the written otoole model holds no table for; each other field is a PyPSA field of the round trip. The leg reads `p_nom_extendable` of a `generator` record and of a `conversion` record, which states that the source model builds that technology itself, and it bounds and prices no new capacity of a line. |
| The `overnight_cost_per_mw`, the `fom_charge_per_mw_year`, the `technical_life_years`, the `e_sum_min`, the `e_sum_max`, the `capacity_factor_min` and the growth fields of a `controllable_line` record | A line record states every field that a generator record states, and this part reads none of them. The generator group already writes each one of a generator, so a later rung can write them for a line from the same fields: about 60 lines in this leg. |
| A Sienna line whose two buses balance in two regions | OSeMOSYS holds a flow between two regions as a trade route and not as a technology, and the trade group reads a route from a `conversion` record of the sidecar alone. A system that a tz-oss-interop OSeMOSYS run wrote states no such line, because a transport technology of OSeMOSYS runs in one region. A system from PyPSA or from PLEXOS states one for each of its lines, because neither a PyPSA bus name nor a PLEXOS node name holds a region. The project leaves such a line out and does not write it as a trade route, because OSeMOSYS v1.0.1 bounds a trade route by no rating and takes no loss off it. ["A line between two regions reaches no row"](#a-line-between-two-regions-reaches-no-row) states that decision and measures what it costs. |
| The `input_fuel` and the `output_fuel` of a `conversion` record of a trade route | The fuel of the route comes from the name of each bus, under the rule that the bus group states, so the two fields state the same fuel again. |
| The `carrier`, the `marginal_cost`, the `p_nom_extendable`, the `bus2`, the `efficiency2`, the `bus3`, the `efficiency3` and the `emission_rates_t_per_mwh` of a `conversion` record of a trade route | OSeMOSYS prices no trade route, states no third and fourth end of one, and charges no emission against one. A route that states any of them states a value that OSeMOSYS has no trade parameter for. |
| The `unit_size_mw`, the `technical_life_years`, the `fom_charge_per_mw_year`, the `retirement_year`, the `p_nom_max`, the `p_nom_min`, the `build_year`, the growth rate fields, the `e_sum_min_horizon`, the `e_sum_max_horizon`, the `production_share_min`, the `production_share_max` and the `operating_modes` of a `conversion` record of a trade route | OSeMOSYS states no trade parameter for any of them. A route has no mode, no unit and no production share, and the trade parameters hold no fixed cost and no horizon limit. |
| The `input_fuel` and the `output_fuel` of a `conversion` record of a technology | The fuel of each end comes from the name of its bus, under the rule that the bus group states, so the two fields state the same fuels again. |
| The `carrier` of a `conversion` record of a technology | OSeMOSYS states the kind of a technology as an annotation of the canonical stage, which the written otoole model holds no table for. |
| The `unit_size_mw`, the `p_nom_max`, the `p_nom_min`, the `discount_rate`, the `technical_life_years`, the `build_year`, the `retirement_year`, the growth fields, the `e_sum_min_horizon`, the `e_sum_max_horizon`, the `capacity_factor_min`, the `production_share_min` and the `production_share_max` of a `conversion` record of a technology | Each one bounds or prices new capacity, or bounds the model period, and this epic writes a dispatch model over the years that the sidecar names. OSeMOSYS holds each of them, and the generator group states the parameter of each one, so a later rung can write them from the same fields: about 50 lines in this leg. |
| The `capacity_to_activity_unit` of a `conversion` record of a technology | The units of the written model are MW and MWh, so the frame group states 8760 as the default of `CapacityToActivityUnit` and every technology takes that number. |
| The `operating_modes` of a `conversion` record of a technology | The sidecar already holds each other mode of the technology as a record of its own, so writing them on this record would state that mode twice. "The other operating modes of the record reach no table" above states it. |
| The `applies_to_expansion_plan` of a `constraint` record | OSeMOSYS holds every limit against the whole model, the dispatch and the build alike, so it states no flag that applies a limit to one of the two. |
| The `unit` of a `limits` entry of a `constraint` record | Every value of a Sienna system is in tonnes or in a share of 1, and the written model states those units, so the unit of the entry states them again. |
| The `coefficient_property` of a `members` entry of a `constraint` record | The leg reads the tag parameter from the kind of the policy and the class of the member, so the property names the same parameter again. It also lets a record that another framework wrote reach a tag, because such a record names the property of that framework. |
| The emission of a technology of a system that no tz-oss-interop OSeMOSYS run wrote | `EmissionActivityRatio` comes from the `emission_rates_t_per_mwh` of a `generator` record, because no Sienna field states a rate. A `generator` record of a PLEXOS run states no such field, so the written model holds no `EMISSION` member and no `EmissionActivityRatio` row, and an emission limit of that model binds nothing. The four PLEXOS case studies each measure it. |
| `EmissionsPenalty` (`emission_penalty`) | The forward leg added the penalty of each pollutant into the variable cost of every technology that emits it, so no Sienna field states the penalty on its own. A later rung could relay the penalty of each region and pollutant through a field of the sidecar, which is about 20 lines in each leg, and the variable cost of each technology would then hold the cost of its fuel alone. |

## Open questions

**A bus name that holds a `/` and states no fuel.** The leg reads the part of the name after
the last `/` as the fuel. A system whose bus names hold a `/` for another reason, such as a
node named for its area and its node, therefore gives a fuel that the publisher did not mean.
`decisions.md` names the region and the fuel of every bus, so the reading is visible, and a
`bus` record that states a `location` is read from that field instead. A later rung could take
the `Area` of the bus as the region prefix, which is exact for a system that this translator
wrote and no better for any other.

**A `YearSplit` that does not sum to 1.** The forward leg takes the mean weight where the
timeslices of one day disagree, and a day that takes a mean weight makes the sum of
`hours x weight` over the records differ from 8760. The reverse leg writes the weight of the
record as it stands, so the shares of such a model do not sum to 1. The model file checks that
sum against 0.9999 and 1.0001 and refuses a sum outside them, so such a model does not generate
at all. The leg records no event for the mean, because the record alone does not say that a mean
was taken, and it reports the sum where the records of the sidecar cover part of a year.

**The span of the `YEAR` set, against the discount rate that a reader sets.** The model file
states `DiscountFactor` as 1 plus the discount rate, to the power of the year less the first
year of the set. The leg writes one `YEAR` member for each year that a `ByYear` field of the
sidecar names, and nothing bounds the span between the first and the last of them. At the
default rate of 0.05 that power overflows at a span near 14,533 years, and a lower
rate holds a wider span. The leg cannot know the rate that a reader of the written model sets,
so a report written now would name a fault that another rate removes. A later rung could report
the span against the rate of the model, which is about 15 lines in the frame step.

**The hours of a series that is not hourly.** The leg counts the distinct snapshots of the
first staged series as the hours of the series. A series of another resolution therefore gives
one timeslice for each snapshot and not for each hour.

**An hour of a load's series that the calendar covers with no timeslice.** A timeslice of a
representative period covers the hour that the `first_timestamp` of that period names, so an
hour of the series that no period covers reaches no timeslice and its megawatts reach no
demand. A system that this translator wrote has one hour for each timeslice, so nothing is
lost there. A system whose periods cover part of its series loses the rest of it, and the leg
records no event for that hour, because it records one event for each demand and not one for
each hour. A later rung could report the hours that no period covers, as one event for each
load.

**The electricity output ratio of a technology.** The forward leg divided every value of a
generator by that ratio, and no Sienna field states it, so the leg writes the ratio as 1 and
every other value as the quotient. A second forward run over the written model therefore reads
the ratio as 1 again, and the numbers of the written model are the publisher's own only where
the ratio was 1. A later rung could relay the ratio through a field of the `generator` record,
which is about 20 lines in each leg and makes the whole technology exact.

**The split of `CapacityFactor` and `AvailabilityFactor`.** The forward leg multiplied the two
into one hourly derate. This leg writes the whole derate as `CapacityFactor`, so a model that
stated both no longer limits the energy of its year with a factor of its own. The hourly limit
of the written model is the hourly limit of the input model, and the annual limit that
`AvailabilityFactor` held is gone, so a technology can make more energy over the year than the
input model allowed it. A later rung could relay the split through a field of the record.

**A `HydroTurbine` whose reservoir the system does not hold as a component.** The reservoir
group gives a turbine its energy budget through the `HydroReservoir` that feeds it. A system
that holds the turbine and no reservoir, or that holds the reservoir as a `storage` record of
the sidecar, therefore reaches a technology with its own fleet and its own hourly share and no
energy budget.

**A load record whose companion parquet states hours that no Sienna series states.** An
invented calendar has one timeslice for each distinct snapshot of the first staged Sienna
series. A `load` record whose companion parquet states another set of snapshots therefore
reaches the timeslices of the hours that the two have in common, and no others.

**An emission limit of a model of several regions whose members name no technology.** The
forward leg named such a record after its pollutant alone where one region held the limit, and
its members are the technologies of that region that emit the pollutant. A record with no
technology member therefore states no region, and the leg leaves it out and reports it. A model
of one region is not affected, because the one region of the model answers. A later rung could
relay the region of the limit through a field of the `constraint` record, which is about 10
lines in each leg.

**The two activity ratios of a line whose rating never binds.** The forward leg divided the
stand-in rating of such a line by the smallest activity ratio of the line, so the two ratios
that this leg writes are the quotient that the forward leg left and not the publisher's own.
The loss of the line, which is the quotient of the two ratios, still comes back exactly.

### Does the rename of an illegal name still earn its place?

The rule "A name holds letters, digits and underscores alone" states that a name holding
a `/` reads as the part before it. That is true of a
data file written by hand. It is not true of the data file that otoole 1.1.5 writes: otoole puts
quotation marks around a name that GNU MathProg cannot read, and `glpsol` then reads the whole
name. A probe of 2026-12-06 took the rename out, wrote a technology called `GAS 1/A`, and the
model still generated. The data file held `set TECHNOLOGY := GAS "GAS 1/A" ;`.

So the rename may protect the `osemosys-datafile` form alone, which this leg does not write yet.
The length limit, the limit on a name that states a number above the largest double, and the
blank name are each untested against the quoted form. Reading all four against a quoted name
would say which of them the `osemosys-csv` route still needs. That is a reading of `legal_names.py`
and four probes, and no change to the leg until it says one is needed.
