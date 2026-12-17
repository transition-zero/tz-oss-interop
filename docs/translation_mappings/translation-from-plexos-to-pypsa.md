# Translation from PLEXOS to PyPSA

This document tells you what each part of your PLEXOS model becomes in the PyPSA network.
It gives the source of each field.

> **Scope:** the translator accepts electricity-only models. It does not translate custom
> constraints or hydro cascades. It carries the reserves to a sidecar file, but it does not
> apply them. Refer to [Reserves](#reserve--extensions-sidecar) and
> [Not translated](#not-translated). It reads what your model allows to be built and writes
> an extendable component for it; refer to [What a candidate is](#what-a-candidate-is).
>
> **`plexos-to-pypsa` translates through Sienna**, so it reads a carrier mappings file.
> Refer to
> [The carrier mappings file](translation-from-plexos-to-sienna.md#the-carrier-mappings-file).
> A generator whose `Fuel` or category has no row in that file does not reach the network,
> and `decisions.md` names it. The archived `plexos-to-pypsa-direct` pipeline writes the
> network with no Sienna hop in between. It reads no carrier mappings, and every field of
> a line in this document reaches it by the same field of PyPSA. The two routes read an
> outage differently: the direct route writes the derate of a partial outage as an
> `s_max_pu` series, and the route through Sienna keeps the line available and names the
> lost outage, because no Sienna field carries that shape. A dated flow limit reads the
> same way on a branch that no power flow solves: the direct route writes the shape as the
> bounds of a link, and the route through Sienna keeps one number for the window and names
> the lost shape. An electrical line keeps the shape of its rating on both routes, because
> the route through Sienna carries the share of each snapshot in the companion beside the
> sidecar and the back leg reads it as `s_max_pu`. A transformer keeps one number on both
> routes. Each statement below about an outage series is the behaviour of the direct route.

---

## What becomes what

| PLEXOS | PyPSA |
| --- | --- |
| [`Node`](#node--bus) | `Bus` |
| [`Region`](#region) | No component. It gives the bus `location` and a `Load`. |
| [Region `Load` property](#region-load--load) | `Load` |
| [`Line`](#line--link-or-line) | `Link` if it has no impedance, or `Line` if it has impedance |
| [`Generator`](#generator--generator), thermal or renewable | `Generator` |
| [`Generator`](#hydro--storageunit-or-generator), reservoir hydro | `StorageUnit` with the carrier `hydro` |
| [`Generator`](#hydro--storageunit-or-generator), run-of-river | `Generator` with the carrier its `Fuel` or category names |
| [`Generator` and two `Storage`](#pumped-storage--storageunit), pumped storage | One `StorageUnit` with the carrier `PHS` |
| [`Battery`](#battery--storageunit) | `StorageUnit` with the carrier `battery` |
| [`Fuel`](#fuel) | A `Carrier`. It also sets the generator `carrier` and part of the `marginal_cost`. |
| [`Emission`](#emission) | No component. Its `Production Rate` becomes `Carrier.co2_emissions`, and it adds a carbon term to the `marginal_cost`. |
| [`Market`](#market--generator) | An import `Generator` |
| [`Reserve`](#reserve--extensions-sidecar) | No component. The translator carries it to the reserves sidecar, but nothing applies it. |
| Region `VoLL` | No component. `decisions.md` names it as dropped. |
| [`Constraint`](#constraint--extensions-sidecar) | No component. The translator carries it to the sidecar, but nothing applies it. |
| `Zone`, `Interface`, `Transformer`, `Waterway`, `Decision Variable` | [Not translated](#not-translated) |
| `Transmission`, `ST`/`MT Schedule`, `PASA`, `Production`, `Performance`, `Stochastic`, `Report`, `Diagnostic`, `System`, `List` | Not translated. These are solver settings, not model data. |

## Reading the tables

| Mapping | Meaning |
| --- | --- |
| `direct` | The translator uses your PLEXOS value without a change. |
| `derived` | The translator calculates the value from your values, with the formula that the table gives. |
| `default` | PLEXOS has no such data. The translator supplies this value. |
| `dropped` | PyPSA has no equivalent. The value does not go into the network. |

## Across all components

- **One scenario only.** The values come from the PLEXOS Model that you select. The
  translator applies the scenario overrides of that Model, one entry at a time. Refer to
  [How scenario overrides resolve](#how-scenario-overrides-resolve). The translator does
  not carry the other scenarios. To get them, do the translation again with a different
  Model.
- **Profiles go into the network.** A property that reads from a Data File CSV becomes a
  PyPSA time series. This applies to the demand, the generator availability and the hydro
  inflow. The translator extracts the modelled horizon only. A `Filename` that states an
  absolute path can never sit beside the XML, so the source reads such a file by its last
  element in the directory of the XML. A Data File the source read no row from reaches the
  validation report, with the path the source looked in, what it found there, and the
  properties that lose their values. The report names a file that is absent, a file that
  states no row, and a file that a `Timeslice` `Include` alone reads. A Data File that
  states no `Filename` names its own object name as the file, so each value that reads it
  is left out rather than reaching the network as the placeholder the XML states beside the
  reference. A cell of a Data File that states no number is left out on its own, and one
  warning counts the cells of each file.
- **One replication becomes the network.** A Data File CSV can have numbered columns. Each
  column is one replication of a Monte Carlo study. The `plexos-to-pypsa` pipeline reads
  the lowest column and no other.
- **PyPSA keeps one value where PLEXOS keeps several.** For a piecewise heat rate curve,
  the translator uses the lowest band. For a start cost that has hot, warm and cold values,
  it uses the cold start value. PLEXOS writes no band number on the first band of a
  property. Thus a value that has no band is that lowest band. It is not certain that the
  lowest band is the correct single value for a linear marginal cost. The lowest band is
  the incremental rate at the bottom of the range. It is not the average across the range.
- **The translator applies a capacity schedule. It does not optimise the capacity.** The
  translator applies the builds, the retirements and the derates that your model gives with
  dates. But it does not ask PyPSA to select a capacity.
- **The translator interprets some values.** It does not copy them. This applies to
  properties that hold several values, to dated entries, to timeslice entries, to ratings,
  to outages and to storage volumes. Refer to
  [Special business rules](#special-business-rules).

---

## `Node` → `Bus`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `Node.name` | `direct` |
| `v_nom` | kV | `Node.Voltage` | `direct` |
| `carrier` | | `AC` | `default` |
| `control` | | `Slack` if `Is Slack Bus` is true. If not, `PQ`. | `derived` |
| `location` | | The name of the Region that contains the node | `derived` |

Each `Node` becomes a bus. You select the name of a node. Thus the translator does not read
a meaning from any name. A node with the name `External` or `Import` becomes a bus, the
same as all the other nodes.

PLEXOS has no AC or DC input on a node. Thus each bus is `AC`. The translator does not set
the bus coordinates, because PLEXOS has no coordinate property.

A node where a `Market` trades is a bus, the same as all the other nodes. The model puts
real generators on such a node, and it gives ratings to the lines that touch it. If the
translator did not write that bus, it would lose both. The generators would have the name
of a bus that does not exist. Also, the translator would remove each line that touches the
node, because one end of the line would not be a bus.

## `Region`

A Region does not become a PyPSA component. It gives its name to the `location` of each of
its buses. Its `Load` property becomes a [`Load`](#region-load--load).

`Price of Dump Energy` is `dropped`. So is `VoLL`, because the network holds no load
shedding resource to price.

## Region `Load` → `Load`

The translator writes one `Load` for each node of a region that has a demand. A region of
one node gives one `Load` named `<Region>_load`. A region of more nodes gives one `Load`
for each node, named `<Region>_load_<Node>`, and each one carries an equal share of the
demand of the region.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `<Region>_load`, or `<Region>_load_<Node>` for a region of more nodes | `derived` |
| `bus` | | One node of the region | `derived` |
| `p_set` | MW | `Region.Load`, divided by the count of nodes | `derived` |

### The share of the demand that each node carries

PLEXOS states no share of a regional demand for each node, so the equal share is the
choice of the translator. A region of 7 nodes gives 7 loads, and each load has one seventh
of the demand. A file-backed region profile goes to each of those loads at the same share.

Each load that the translator writes this way carries one `TRANSLATOR_DEFAULT_APPLIED`
event. The event names the region, the count of nodes and the share, so a reader of
`decisions.md` sees that tz-oss-interop placed the demand and the model did not. The event
is per load, not per region.

The share is exact for the total demand of the region and it is not exact for one node. A
node with a large demand and a node with a small demand get the same megawatts.

`Region.Load` has two possible meanings. If it is a demand in MW, the translator uses it
directly. If it is a participation fraction, the demand of the region is the system profile
multiplied by the fraction. A participation fraction is a share of one demand profile for
the full system, and the fractions of the regions have the total 1.0.

**Deferred.** Version 1 reads the MW form only. A model is a participation fraction model
if two conditions are true. First, each of its region `Load` values is more than 0 and not
more than 1. Second, the total of those values is 1.0. For such a model the translation
stops. If it did not stop, it would read the shares as megawatts. The network would then
have a demand of one megawatt.

A region can contain no node, or no node of the region can be a node that the translator
wrote as a bus. In both of these conditions, the translator does not write the load. It
records this result. A region whose nodes are in part buses gives one load for each node
that is a bus, and the shares divide over those nodes.

A demand that names a Data File which staged no series writes no `Load`. The XML
holds a placeholder beside the file reference, often `0`, and a load of 0 MW is not the
demand the model states. `decisions.md` names the file, and the run writes one warning.

The reactive demand is `dropped`.

## `Line` → `Link` or `Line`

The properties of the line control which component it becomes:

| Your line | Becomes |
| --- | --- |
| It has flow limits and no impedance | `Link` |
| It states zero for every impedance it names | `Link` |
| It states a `Resistance` and a `Reactance` of zero, or no `Reactance` at all | `Link` |
| It has a `Reactance` value that is not zero | `Line` |
| It has an HVDC mark | `Link`. Also, the buses at its two ends become `DC`. |

This rule is the rule of PLEXOS. The PLEXOS documentation says: "Modelling DC lines in
PLEXOS simply involves omitting their reactance", and "lines that do not have reactance
defined are controllable DC lines"
([Line class](https://portal.energyexemplar.com/unified-help/plexos-desktop/Main.Line.html)).
A line that has no impedance has no power flow to calculate. The optimiser selects the flow
of such a line, between its limits. A PyPSA `Link` operates in the same way. The translator
uses the properties of each line only. It does not read a line name or a node name as a
mark of an HVDC line or of a trade path.

The translator does **not** read the `Line.Type` property. That property sets the
technology that LT Plan uses when it expands a line: `0` for AC and `1` for DC. It does not
set the operation of a line that exists. The translator writes no expandable line either:
only a `Generator`, a `Battery` and a pumped-storage turbine become extendable components.

A line must have a `Node From` membership and a `Node To` membership. If a line does not
have both, it connects nothing. The translator does not write it, and it records this.

### Lines without impedance → `Link`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `Line.name` | `direct` |
| `bus0` / `bus1` | | `Node From` / `Node To` | `direct` |
| `p_nom` | MW | `Max Flow`, else the `Max Rating`, at its peak of the window | `derived` |
| `p_min_pu` | | `Min Flow / Max Flow`, or `-1.0` where the bound holds either way. `-1e6` where `Enforce Limits` is Never. | `derived` |
| `p_max_pu` | | `1e6` where `Enforce Limits` is Never, else `1.0` | `derived` |
| `efficiency` | | `1.0`. The link has no losses. | `default` |
| `marginal_cost` | $/MWh | `Wheeling Charge`. If there is none, `0.0`. | `direct` |
| `active` | | `Units` less `Units Out`. If the line states neither, `True`. | `derived` |
| `carrier` | | `AC` | `default` |

A line that states a `Min Flow` takes it as a fraction of its `p_nom`, so a `Min Flow` of
-200 MW on a `p_nom` of 400 MW gives `p_min_pu` -0.5. A line that states no `Min Flow` moves
power one way, unless the limit that bounds it holds either way.

A line that names no `Max Flow` takes the `Max Rating` it does name as its `p_nom`. A
`Max Rating` is a thermal limit, and a line that states zero impedance was an electrical line
whose rating holds either way, so a line that either one bounds gets `p_min_pu = -1`. A
stated zero is a limit the model states, so a line of `Max Flow` 0 moves no power whatever
its `Max Rating` says. A line that names neither moves no power either.

### A line that states zero impedance

A busbar tie states a `Resistance` of 0 and a `Reactance` of 0. A PyPSA `Line` of zero
reactance is a short, and PyPSA builds its admittance from one over that reactance, so a
power flow over it has no solution. Such a line becomes a `Link` and moves power on its
rating alone. `decisions.md` records each stated zero as `NOT_MAPPED` against the link, and
one warning counts the lines that moved.

An impedance that the model dates keeps the value of the window that sits furthest from
zero, because PyPSA holds no impedance series on a line, and `decisions.md` names the line.
The shunt `Susceptance` reads the same way on the direct route, and the route through
Sienna writes 0.0 for it. The branch the line becomes reads that same number, so a line
that the window makes electrical never writes the zero reactance that would send it down
the transport path.

A line that names a `Reactance` that is not zero stays a `Line`, whatever its `Resistance`
says, because PyPSA builds the admittance of a line from one over the reactance. So a line
of `Resistance` 0 and `Reactance` 0.02 is a `Line` with an `r` of 0, and a line of
`Resistance` 0.02 and `Reactance` 0 takes the transport path. A reactance of a millionth of
an ohm is not zero, so a near-zero coupler stays a `Line` too, and a model that states a
negative reactance for a line that compensates its own impedance keeps a `Line` as well. A
line whose impedance the model dates reads the value furthest from zero, so a tie that
steps from 0 to 0.02 is a `Line` for the whole window.

`Wheeling Charge` becomes the `marginal_cost` of the link. Thus one MWh of flow across the
link costs the value that PLEXOS gives. A line that has impedance becomes a PyPSA `Line`. A
PyPSA `Line` has no cost for its flow. Thus for such a line the charge is `not mapped`.

### Lines with impedance → `Line`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `Line.name` | `direct` |
| `bus0` / `bus1` | | `Node From` / `Node To` | `direct` |
| `r` | Ω | `Resistance` x the from-bus voltage squared, over the stated base | `derived` |
| `x` | Ω | `Reactance` x the from-bus voltage squared, over the stated base | `derived` |
| `b` | S | `Susceptance` x the stated base, over the from-bus voltage squared, on the direct route alone. The route through Sienna writes 0.0, because a Sienna `Line` takes no `Susceptance` of the model. | `derived` or `default` |
| `g` | S | `0.0` | `default` |
| `s_nom` | MVA | `Max Rating`, else `Max Flow`, at its peak of the window | `derived` |
| `s_max_pu` | | `1e6` where `Enforce Limits` is Never, else `1.0` | `derived` |
| `num_parallel` | | `Circuits` | `direct` |
| `length` | km | `Length` | `direct` |
| `active` | | `Units` less `Units Out`. If the line states neither, `True`. | `derived` |
| `carrier` | | `AC` | `default` |
| `s_nom_extendable` | | `False`. The translator writes no expandable line. | `default` |
| `v_ang_min` / `v_ang_max` | | PLEXOS states no voltage-angle limit. | `not mapped` |

`s_nom` is one rating for the two directions. Thus if the forward limit and the reverse
limit of a line are different, the translator keeps the forward limit only. A
[`Rating`](#availability-and-outages) on a line decreases its capacity across time.

### The impedance unit, the service and the dated limit of a line

PLEXOS states `Resistance`, `Reactance` and `Susceptance` in per unit by its own
convention, on the `MVA Base` of the `Transmission` class, which defaults to 100. A PyPSA
line states an impedance in ohms, so each value converts against the voltage of the bus
the line runs from. A model that holds ohms instead says so in the `network` section of
the mappings file, and its values then pass through. Refer to
[The network section](translation-from-plexos-to-sienna.md#the-network-section-of-the-mappings-file).

A line whose `Units` less `Units Out` leaves no circuit at any snapshot of the window
arrives inactive, because an active line with no rating still joins the voltage law loops
and adds a limit the PLEXOS model does not have. A line that loses every circuit for part
of the window stays active, and the share of its rating that each snapshot leaves rides in
its `s_max_pu` series.

A snapshot that leaves no circuit in service empties both bounds of a link, so a `Min Flow`
above the flow limit of such a snapshot contradicts nothing. `decisions.md` names a conflict
of the two bounds only where a circuit of the line stays in service.

A derate rides on a staged series, so a `Units Out` that the model states for the whole run
reaches no column. Such a line carries the flow of all its circuits, and `decisions.md`
names the count that is out.

PyPSA builds the admittance of a line from one over its reactance, so a line of no
reactance is a short that no power flow can solve. A line that states a `Resistance` and a
`Reactance` of zero, or no `Reactance` at all, becomes a `Link` and moves power on its
rating alone. The `Resistance` it states reaches no field, and `decisions.md` names it. A
`Reactance` in a data file that did not stage is unknown, so such a line stays a `Line` and
keeps the translator default, as every unstaged value does.

`Enforce Limits` of 0 is Never, and 2 is Always. PyPSA reads `s_max_pu` as a multiple of
the rating and states no upper bound on it, so a limit the model never enforces takes a
multiple of a million, which no flow of a real network reaches. A `Link` lifts the same
multiple off its reverse flow, because PyPSA reads both bounds of a link as a multiple of
its rating. The rating itself travels
unchanged, so a report still shows the number the model states. Such a line carries no
rating series, because a series would put the limit back. It carries its outage derate,
which the multiple of a million rides in, so the line keeps a lifted limit at every
snapshot that leaves it a circuit and a limit of zero where no circuit of it is in service.
A limit that the model dates reaches no column of such a line, in either direction, so
`decisions.md` names each dated limit and each dated reverse limit that the lifted limit
fills, and one warning counts each.

A flow limit that changes inside the window arrives as the peak of the window, with the
share of that peak each snapshot holds in the `s_max_pu` series of the line. The value in
force at the first snapshot would not serve, because the share of a rating of 0.0 is still
0.0. A limit that falls below zero at a snapshot is no limit a line can hold, so that snapshot
clamps at zero and the line carries no flow there. A link states its reverse bound against
its rating and not against the series, so that snapshot clamps the forward flow of a link
alone and the link still carries the reverse flow that its `Min Flow` states. A link that
states no `Min Flow` carries its own limit against its forward direction, so such a
snapshot leaves it no flow either way, and `decisions.md` says so. A limit that the model dates past the largest number a computer holds bounds nothing, so
the branch keeps the limit that the line states for the whole run, and `decisions.md` names
it. A dated limit of several bands carries
no series, because a staged series names no band and the tightest band governs. `decisions.md` names each line that loses the shape of
its limit this way, and one warning counts them.

PyPSA holds one topology for the whole run, so a line that loses every circuit at one
snapshot stays in the network with a limit of zero there. A line that solves a power flow
keeps its voltage law at that snapshot, and a flow of zero on it then bounds every path
parallel to it too. Only the user can choose what to run in its place, so `decisions.md`
names each line it happens to and one warning counts them.

A derate divides the circuits out of a line by the circuits it runs, and a PyPSA column
holds one circuit count for the whole run. So a line that loses more circuits than it runs
carries no derate at all, and `decisions.md` names each one.

A model that dates its `Units` and takes no circuit of the line out states how many
circuits stand at each snapshot. The derate of such a line is its `Units` over the highest
count of the window, so a snapshot that leaves it no circuit holds a limit of zero. A model
that dates its `Units` and its `Units Out` together states two counts the one column cannot
divide, so that line carries no derate, and `decisions.md` names it.

A `Link` that moves power either way carries its derate on both bounds, so a snapshot that
takes every circuit out stops the flow in both directions. A dated rating narrows the
reverse bound only where the rating is the bound, because PyPSA reads `p_min_pu` as a
multiple of `p_nom` and a `Min Flow` that the model states holds its own megawatts at every
snapshot. A `Min Flow` that changes inside the window keeps the deepest
reverse flow of the window, and a `Min Flow` of several bands keeps the band that governs,
as a banded rating does. `decisions.md` names each line that loses that shape. The route
through Sienna states both bounds of a link in megawatts, so for a link it keeps the peak
of the limit and the deepest reverse flow of the window and writes no series for either.

The `network` section refuses an `impedance_base_mva` that is not a finite number above
zero, because every per unit impedance divides by it. A per unit impedance converts against
the base impedance of the from-bus voltage. A voltage that squares to zero, or past the
largest number a computer holds, states no base impedance, so the value reaches no field.
PyPSA solves no power flow over an AC line of zero reactance, so such a branch becomes a
`Link` and moves power on its rating alone, as a line that states no reactance at all does,
and `decisions.md` names the line.

A dated flow limit that states no number at some snapshot holds no peak either, so the
line carries no share series and keeps the limit that it states for the whole run.

A `Min Flow` above the flow limit that one snapshot of the window leaves holds a lower
bound above an upper bound, so `decisions.md` names the line and both values travel as the
model states them.

A flow limit that the model states below zero for the whole run is no limit a line can
hold, so it clamps at zero and the line carries no flow. A rating of zero that
`Enforce Limits` never applies also carries no flow, because PyPSA states a limit as a
multiple of the rating. `decisions.md` names each line in both cases.

## `Generator` → `Generator`

This mapping applies to each unit in the PLEXOS Generator class. But hydro units and pumped
storage units become storage. Refer to [Hydro](#hydro--storageunit-or-generator) and to
[Pumped storage](#pumped-storage--storageunit).

PLEXOS models some supply objects that are not power plants. A model can show demand
response as a generator that has a high trigger price and a rating in the evening only. A
model can show an ancillary service as a generator that offers into a reserve product. The
translator translates each of these as a usual generator. It keeps the cost, the capacity
and the availability window. The translator does not use the name of a unit or its category
to select a route. Thus if you do not want such a unit in the PyPSA network, remove it from
your PLEXOS model.

### Carrier

PLEXOS does not record the technology of a generator. Thus the carrier is your own name for
the technology, and the translator copies it without a change:

| Your generator | Carrier |
| --- | --- |
| It burns a fuel and has a heat rate | The name of its `Fuel` |
| All other generators | The name of its PLEXOS category |

A carrier holds one of these two names. Thus the translator also writes the PLEXOS category
of each generator to the `extensions.json` file, with the generator name as the key. A
program that reads the output can then group the generators by the fuel or by the category.

The PyPSA `carrier` field accepts any text. Thus the translator loses nothing when it
copies your names, and nothing must interpret them. If your model gives one fuel for each
region, you get one carrier for each region. `NG_Cal_SoCalGas` and `NG_AZ_North` stay
separate. They do not both become `CCGT`. A program that reads the output can group them,
because you know which of your names are the same technology.

The translator uses a different test to find a **thermal** unit. It does not read a name. A
generator is thermal if it has a `Fuel` and a heat rate. A thermal generator has an
`efficiency`, and its `marginal_cost` comes from the fuel price. A generator that is not
thermal takes a flat VO&M charge.

**Being thermal is not what makes a generator `committable`.** PLEXOS holds a unit to its
minimum stable level only while the unit is committed. PyPSA holds a generator that is not
`committable` to `p_min_pu` in every hour. Thus a generator that states a minimum has to be
`committable`, whatever it burns, or the translation forces it to run all year. A generator
is `committable` when it is thermal, or when its `p_min_pu` is more than `0`.

### Fields

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `Generator.name` | `direct` |
| `bus` | | The `Node` of the generator | `direct` |
| `carrier` | | Refer to the section above | `derived` |
| `p_nom` | MW | `Max Capacity × Units`, or the static `Rating` where that is higher, or the peak of the profile that supplies the capacity. Where the generator runs no units yet, `Max Capacity × Max Units Built` | `derived` |
| `p_min_pu` | | [Minimum generation](#minimum-generation) | `derived` |
| `p_max_pu` | | `1.0`, or the [`Rating` and the outage derates](#availability-and-outages) | `derived` |
| `marginal_cost` | $/MWh | `fuel price × heat rate + VO&M`, and the carbon term if there is one. The heat rate comes from [the heat rate the translator reads](#the-heat-rate-the-translator-reads). Where the fuel is [priced by date](#a-fuel-priced-by-date), the fuel price here is the mean of its own series | `derived` |
| `efficiency` | | From the [heat rate](#unit-conversions) | `derived` |
| `committable` | | `True` for a thermal generator, and for one whose `p_min_pu` is more than `0`. If not, `False`. | `derived` |
| `min_up_time` / `min_down_time` | snapshots | `Min Up Time` / `Min Down Time` | `derived` |
| `ramp_limit_up` / `ramp_limit_down` | per unit per hour | `Max Ramp Up` / `Max Ramp Down` × 60 ÷ `p_nom`, held at `1` | `derived` |
| `start_up_cost` | $ | Refer to [What a start costs](#what-a-start-costs) | `derived` |
| `shut_down_cost` | $ | `0.0` | `default` |
| `up_time_before` | snapshots | `0` | `default` |
| `p_nom_extendable` | | `True` where `Max Units Built` is above zero and the model prices the build. If not, `False`. | `derived` / `default` |
| `p_nom_min` | MW | The capacity the generator already has, for a candidate whose build the model prices | `derived` |
| `p_nom_max` | MW | That capacity plus `Max Capacity × Max Units Built`, for a candidate whose build the model prices | `derived` |
| `overnight_cost` | $/MW | `Build Cost`, for a candidate whose build the model prices | `direct` |
| `discount_rate` | | `WACC`, for a candidate whose build the model prices | `derived` |
| `lifetime` | yr | `Economic Life`, for a candidate whose build the model prices | `direct` |
| `extensions.fom_charge_per_mw_year` | $/MW/yr | `FO&M Charge`, for a candidate whose build the model prices | `direct` |
| `build_year` | yr | The first year the dated [`Units`](#which-entry-applies-when) rise above zero. The field is absent where the model dates no `Units`, and PyPSA reads `0`. | `derived` |

**The translator does not translate eight cases.** It records each one as a skipped
component:

| Case | Cause |
| --- | --- |
| The generator has no `Node` | There is no bus to connect the generator to. |
| The generator has no [`Units`](#which-entry-applies-when) at any time in the horizon, and no `Max Units Built` | The unit is retired. |
| `Max Capacity` reads a data file that staged no series | There is no `p_nom`. Thus the translator cannot set the size of the generator, and it cannot calculate the availability per unit. A file the source read rates the generator at the peak of its series. |
| `p_nom` is 0 | The generator can never dispatch. |
| The generator has no units yet and gives no `Build Cost`, or gives one of zero | Nothing prices building it, so an expansion would take it for free. |
| The generator has no units yet and gives no `WACC` | PyPSA annuitises a build cost with a discount rate, and refuses a network that states one without the other. A `WACC` of zero is a rate, so it prices a build. |
| The generator has no units yet and gives no `Economic Life`, or gives one of zero | PyPSA annuitises a build cost across a lifetime. The PyPSA default is infinity, which prices the build as a perpetuity. |
| The generator has no units yet and gives an `Include in LT Plan` of zero | The model leaves the generator out of its long-term plan, so the plan may build none of it, and the build is all the generator has. |

The repair rates, the unit commitment solver options and the energy budgets are `dropped`.

### What a start costs

PLEXOS prices the start of a generator in one of two ways, and a model may use either.

1. `Start Cost`, an amount of money for each start, on the generator itself.
2. **Start fuel**: `Offtake at Start`, the gigajoules the generator burns for each start,
   on the `Start Fuels` membership that joins the generator to a `Fuel`. The `Price` of
   that fuel turns the offtake into money.

The translator reads both. Where a generator states a `Start Cost` above zero, that is the
`start_up_cost`, whatever its start fuel says. Where it states none, or states zero, the
`start_up_cost` is `Offtake at Start × the fuel price`. A zero with no start fuel beside it
is a start the model prices at zero. **The two are never added.** A model that states both
has almost certainly priced the fuel inside its own `Start Cost` already, and adding them
would charge that fuel twice. Where a generator states both, the report records the start
fuel as not mapped.

The fuel that prices a start is the one the `Start Fuels` membership itself names, which
need not be the fuel the generator runs on: a unit that runs on gas and lights off on
distillate pays the distillate price. Where a generator names several start fuels, the one
its heat rate already uses is taken, and where none of them is that fuel, the one whose
start takes the most.

Both `Start Cost` and `Offtake at Start` are banded by how long the unit has been off, and
both take the highest band, which is the cold start: that is the cost a commitment decision
has to clear. `Offtake at Start` is read in GJ, out of whichever energy unit the model
states it in.

A `committable` generator that states neither is recorded as not mapped, so a reader can
tell a start priced at zero from a start nobody priced.

### A fuel priced by date

A `Fuel` may state its `Price` as a single number, or as a series of dated bands. Where it
states dated bands, the `marginal_cost` of every generator burning it varies over the
horizon, and PyPSA reads that series rather than the one number beside it.

The one number still has to mean something to a reader who samples it. So where the fuel is
priced by date, the fuel price in the static `marginal_cost` is the **mean of that fuel's
own series**, not the first band. The rest of the cost is unchanged, so the static value and
the series agree.

**Demand response is a generator.** PLEXOS has no demand response object. A model shows the
resource as a generator that has a very high trigger price and a high heat rate on an
expensive fuel. That generator is available only in the hours when the operator can call
it. Nothing marks the generator as demand response, and the translator needs no such mark.
The price and the availability window go into the network through the mapping above. Thus
the resource keeps its position in the capacity stack, with the cost and the window that
your model gives it.

The carrier of a generator comes from its [fuel](#technology-and-fuel). A generator that
has more than one fuel uses its primary fuel.

## `Battery` → `StorageUnit`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `Battery.name` | `direct` |
| `bus` | | The `Node` of the battery | `direct` |
| `carrier` | | `battery` | `default` |
| `p_nom` | MW | `Max Power × Units`. Where the battery runs no units yet, `Max Power × Max Units Built` | `derived` |
| `max_hours` | h | The energy one unit holds divided by `Max Power`, the power of that same one unit | `derived` |
| `p_max_pu` / `p_min_pu` | | `1.0` / `-1.0` | `default` |
| `efficiency_store` / `efficiency_dispatch` | | `√(Charge Efficiency)` for each | `derived` |
| `state_of_charge_initial` | MWh | `Initial SoC % × Max Power × Units × max_hours` | `derived` |
| `cyclic_state_of_charge` | | `True` if `End Effects Method` is `RECYCLE`, or if the model gives no `Initial SoC` | `derived` |
| `marginal_cost` | $/MWh | `0.0` | `default` |
| `p_nom_extendable`, `p_nom_min`, `p_nom_max`, `overnight_cost`, `discount_rate`, `lifetime` | | Refer to [What a candidate is](#what-a-candidate-is) | `derived` / `default` |
| `build_year` | yr | The first year the dated [`Units`](#which-entry-applies-when) rise above zero. The field is absent where the model dates no `Units`, and PyPSA reads `0`. | `derived` |

The energy one unit of a battery holds is its `Capacity`. If the model gives a duration in
place of a capacity, that energy is `Duration × Max Power`. `max_hours` is that energy
divided by `Max Power`, which is the power of the same one unit. `state_of_charge_initial`
reads `Initial SoC` against `Max Power × Units × max_hours`, the energy of the units the
battery already runs. A battery that runs no units starts at 0 MWh, because it holds no
charge until a solve builds it.

`Charge Efficiency` is a round trip value. The translator divides it equally between the
charge and the discharge. Thus the round trip value does not change. `Min SoC` and `Max
SoC` are `dropped`, and the full energy capacity is available.

A `Battery` or a turbine can have a rated power of zero. For example, `Units 0` puts a unit
into storage. Such a unit cannot dispatch. The translator does not write it, and it makes a
`COMPONENT_SKIPPED` event that gives the name of the unit. An object that states `Units 0`
beside a `Max Units Built` is a candidate rather than a unit in storage: it takes the
capacity it may build as its `p_nom`, and the translator writes it. Refer to
[What a candidate is](#what-a-candidate-is).

## Pumped storage → `StorageUnit`

PLEXOS has no pumped-storage class. A unit is pumped storage when it has a `Head Storage`,
a `Tail Storage` and a `Pump Load` above 0 MW. `Pump Load` is the most MW that one unit
draws in pump mode. The turbine, its head reservoir and its tail reservoir become **one**
`StorageUnit`. The name of the turbine is the name of that `StorageUnit`.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | The `Generator.name` of the turbine | `direct` |
| `bus` | | The `Node` of the turbine | `direct` |
| `carrier` | | `PHS` | `default` |
| `p_nom` | MW | `Max Capacity × Units`. Where the turbine runs no units yet, `Max Capacity × Max Units Built` | `derived` |
| `max_hours` | h | The `Max Volume` of the head reservoir divided by `p_nom`, if the model gives that volume in MWh | `derived` |
| `p_max_pu` | | `1.0` | `default` |
| `p_min_pu` | | `-Pump Load ÷ Max Capacity`. This is `-(Pump Load × Units) ÷ p_nom`. The translator keeps a `Pump Load` above `Max Capacity` as the model states it. | `derived` |
| `efficiency_store` / `efficiency_dispatch` | | `√(Pump Efficiency)` for each | `derived` |
| `state_of_charge_initial` | MWh | The `Initial Volume` of the head reservoir, if the model gives it in MWh. The translator holds the value between 0 and the energy of the units the turbine already runs. | `derived` |
| `cyclic_state_of_charge` | | `True` if `End Effects Method` is `RECYCLE` | `derived` |
| `marginal_cost` | $/MWh | `VO&M Charge`. If there is none, `0.0`. | `derived` |
| `inflow` | MW | The `Natural Inflow` of the head reservoir, if the model gives it in a unit that converts to MW. A `Natural Inflow` that reads a data file becomes a time series. | `derived` |
| `p_nom_extendable`, `p_nom_min`, `p_nom_max`, `overnight_cost`, `discount_rate`, `lifetime` | | Refer to [What a candidate is](#what-a-candidate-is) | `derived` / `default` |

The turbine finds its reservoirs through its `Head Storage` membership and its
`Tail Storage` membership. The translator never compares the names of the reservoirs. The
`StorageUnit` takes its bus from its turbine. Refer to [Storage](#storage) for the
conversion from a volume to an energy. A `LEVEL` model or a `VOLUME` model does not give a
volume that is equal to an energy.

The translator drops the separate head reservoir and tail reservoir, the elevation of the
reservoir, and any efficiency that changes with the level. It does not translate a
reservoir that has no turbine.

The translator reads `End Effects Method` on a battery. A battery that recycles its level
gets `cyclic_state_of_charge = True`. A battery that states no `End Effects Method` and no
`Initial SoC` also cycles, because a battery that starts empty invents a shortfall in the
first hour of every horizon. A battery that states an `Initial SoC` starts at that level and
does not cycle. Pumped storage gets `True`. Reservoir hydro gets `False`, because reservoir
hydro follows its inflow.

The translator drops these properties of a storage class, and reports each one: the volumes
of the tail reservoir, and the `Min SoC`, the `Max SoC` and the `Discharge Efficiency` of a
battery. It splits `Charge Efficiency` evenly across the charge side and the discharge side,
which is why it drops `Discharge Efficiency`. It treats the whole energy capacity as usable,
which is why it drops `Min SoC` and `Max SoC`.

## Hydro → `StorageUnit` or `Generator`

| Your unit | Becomes |
| --- | --- |
| It has a `Head Storage` membership and states no `Pump Load` | A `StorageUnit` with the carrier `hydro` |
| It has a `Head Storage` and a `Tail Storage`, and states a `Pump Load` | [Pumped storage](#pumped-storage--storageunit) |
| It states a `Pump Load` and has a `Head Storage` but no `Tail Storage` | A `StorageUnit` with the carrier `hydro`. It has no tail to pump from, so its `Pump Load` and its `Pump Efficiency` are `dropped`, and the report and the log name the unit. |
| It states a `Pump Efficiency` and no `Pump Load` | A `StorageUnit` with the carrier `hydro`. Its `Pump Efficiency` is `dropped`, and the report and the log name the unit. |
| It has an inflow profile and no reservoir | Version 1 does not translate it |
| It has no storage, and its output follows a profile | A `Generator` with the carrier its `Fuel` or category names |

The translator identifies a turbine by its `Head Storage` membership only. Thus the
translator does not translate a hydro unit if its only storage signal is a `Natural Inflow`
profile. To translate such a unit, give it a reservoir membership.

**An inflow goes to PyPSA only in a unit that converts to MW.** PLEXOS measures an inflow in
the unit that the model selects. A `Natural Inflow` in GW or in kW converts, so the value
reaches `inflow`. A `Natural Inflow` in cumec or in m³/day is a flow of water, and to make it
a power needs the head of the reservoir and the efficiency of the turbine. The translator
reads neither, so it does not write such an inflow. `inflow` then takes the PyPSA default of
0.0, and the report gives the unit that the model used.

Reservoir hydro uses the [pumped storage](#pumped-storage--storageunit) mapping, but it
cannot pump. Thus `p_min_pu = 0`. Its energy comes in as `inflow`. Run-of-river uses the
[generator](#generator--generator) mapping, with its profile on `p_max_pu` and no fuel
cost.

If a hydro unit has a fuel that is a placeholder, the translator drops that fuel.

## `Fuel`

A Fuel does not become a PyPSA component. It sets two values:

- The **carrier** of each generator that burns it.
- The **fuel term** of the `marginal_cost` of that generator, which is `price × heat rate`.

The translator carries the fuel names as your model spells them. Thus if your model has
several fuels that are the same chemistry at different regional prices, you get **several
carriers**, one for each fuel name. A model that has `Gas SoCal` and `Gas PG&E` gives two
gas carriers, not one. Group them when you compare or aggregate the output. Do not group
them here, because you are the only person who knows which of your fuel names are the same
thing.

The translator makes a fuel price that changes with time into one value. It drops a fuel
that has no generator.

## `Emission`

An Emission does not become a PyPSA component. The translator adds a carbon term to the
`marginal_cost` of each thermal generator that burns a fuel with an emission:

```
carbon price ($/tonne) × production rate (kg/GJ) × heat rate (GJ/MWh) ÷ 1000
```

Thus the carbon changes the merit order. The translator drops the emission caps.

The `Production Rate` also becomes the emission rate of the carrier of the fuel:

```
production rate (kg/GJ) × 3.6 (GJ/MWh) ÷ 1000 (kg/tonne)
```

Thus a CO2 limit that you add to the written network counts the output of each component of
that carrier. Refer to [`Carrier`](#carrier).

## `Carrier`

The translator writes one PyPSA `Carrier` for each carrier that a bus, a generator or a
storage unit names. A carrier that a `Fuel` names takes the emission rate above. Every other
carrier, such as one that a generator category names, takes `co2_emissions` of 0, because no
`Fuel` of the model sits behind it. `decisions.md` records each rate and each default.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | The carrier that a component names | `direct` |
| `co2_emissions` | t/MWh | The `Production Rate` of the `Fuel` | `derived` |

The composite route to PyPSA goes through Sienna, which holds no carrier object, so the rate
travels as a `carrier` record of the extensions sidecar and the hop into PyPSA reads it back.

## `Market` → `Generator`

The translator writes one import generator for each trading region, at the bus of that
region. A trading region is a region whose node is a member of a `Market`. That membership
identifies the trade. The name of a node or of a line does not identify the trade.

**Deferred.** Version 1 does not translate `Market`. A node where a `Market` trades is a
usual bus, and the lines that reach it are usual lines. Thus the generators that the model
puts on that node do supply it. They supply it at their own cost and the `Wheeling Charge`
of the line. The market itself is absent. That is, there is no price at which the network
can buy or sell without a generator.

**The lines for this mapping are not yet decided.** PLEXOS has a `Market` class. Thus a
market is a named object that has its own memberships, and the mapping will read those
memberships. Some models also give the name `External` to the far end of a trade path. But
the name of a node is your own text, and it will decide nothing here. Before we write this
mapping, we must examine a real model to find the memberships that connect a `Market` to
its lines and its regions.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `<Region>_import` | `derived` |
| `bus` | | The node of the trading region | `derived` |
| `carrier` | | `import` | `default` |
| `p_nom` | MW | The `Max Flow` of the purchase line | `direct` |
| `marginal_cost` | $/MWh | The market price and the `Wheeling Charge` of that line | `derived` |
| `committable` | | `False` | `default` |

**The translator does not translate the exports.** Thus the network can buy from the
market, but it cannot sell to the market. A region that exports in your PLEXOS results will
curtail in the PyPSA network. The translator makes a market price that changes with time
into one value.

## `Reserve` → extensions sidecar

A PyPSA network file has no reserve component. Thus a reserve cannot go into the network.
The translator writes each reserve to an `extensions.json` file adjacent to the network, as
a `reserve` record in framework-neutral terms. The contract is in
`interop/core/extensions.py`. Nothing applies the requirement, in the network or in the
solve. Thus the generators that contribute to a reserve can supply their full output. The
sidecar carries the requirement for a program that decides to use it, and for a later hop
into a framework that does have reserves.

| Sidecar field | From |
| --- | --- |
| `name` | `Reserve.name` |
| `contributing_generators` | The generators in the `Generators` collection of the reserve |
| `requirement_mw` | `Min Provision`, lowest band, in MW, when it holds at every snapshot |
| `requirement_series` | `reserves.parquet`, when the requirement changes over the horizon |
| `direction` | The direction part of `Type` |
| `kind` | The product part of `Type` |
| `sustained_time_seconds` | `Duration`, which PLEXOS states in seconds |
| `is_available` | `Is Enabled` |
| `shortage_price` | `VoRS`, lowest band. Absent if PLEXOS gives none. |
| `is_mutually_exclusive` | `Mutually Exclusive`. `Auto` leaves the choice to PLEXOS, so the sidecar states nothing. |

### The requirement is always megawatts

A field carries one quantity in one unit, and each hop converts at its own edge. `Min
Provision` is megawatts, so the sidecar states megawatts. Where the requirement holds at
every snapshot, `requirement_mw` is that number. Where it changes over the horizon,
`requirement_series` names a companion parquet beside the sidecar, whose rows are
`snapshot`, `name` and `requirement_mw`.

The meaning of a `Min Provision` value depends on the tag of its `t_data` row.

A `Min Provision` that has no tag is a quantity of reserve in megawatts. The sidecar gives
it as `requirement_mw`.

A `Min Provision` can have a tag to a `Variable`. The Profile of that `Variable` can point
at a load file. The network can also build its `Load` components from that same file. If
both of these conditions are true, the value is the share of that profile for this reserve.
A share of system load is a rule for computing megawatts, not a different quantity, so the
hop that holds the load resolves it: the staged series is the profile multiplied by the
share, and the sidecar points at the companion parquet holding it.

A `Min Provision` can also have a tag to a profile that the `Load` components do not read.
The value is then a share of something that has no megawatt meaning here. The translator
writes the reserve without a requirement. It does not write a value that has no clear
meaning. The report gives the name of the file.

A `Min Provision` can have a tag straight to a Data File that carries its own megawatt
columns. The property then holds no value of its own, or only the placeholder `0` that
PLEXOS writes in its place, and the file is the requirement. The sidecar points at the
companion parquet.

`Min Provision` can also hold the placeholder `0` with no file behind it at all. The
translator writes the reserve without a requirement. It does not give the zero as the
requirement. The report records the reserve and the absent requirement.

A published model routinely ships its traces as separate downloads. Where the file behind a
`Min Provision` is not in the package, there is no series to state the requirement from. The
translator writes the reserve without a requirement, rather than a reference to a companion
parquet that it will not write.

### `Type` names the direction and the product

PLEXOS packs both into one integer. The decode table is the `input_mask` that a PLEXOS
model file carries on the property itself.

| `Type` | PLEXOS name | `direction` | `kind` |
| --- | --- | --- | --- |
| 1 | Raise | `up` | `unknown` |
| 2 | Lower | `down` | `unknown` |
| 3 | Regulation Raise | `up` | `regulating` |
| 4 | Regulation Lower | `down` | `regulating` |
| 5 | Replacement | `unknown` | `replacement` |
| 6 | Operational | `unknown` | `operating` |
| 7 | Regulation | `symmetric` | `regulating` |
| 8 | Inertia | `unknown` | `inertia` |

`Raise` and `Lower` name a direction only, so the product stays `unknown`. A code that is
not in this table gives `unknown` for both. Thus a later hop can tell "we do not know which
kind of reserve this is" from "there is no reserve here".

---

## Special business rules

PLEXOS holds some data in a form that a simple property-by-property reading gets wrong.
These rules control how the translator reads those values. They apply at each location
where those values occur.

### How scenario overrides resolve

When you activate a Scenario, PLEXOS does not replace one set of values with another set.
PLEXOS reads the union of two groups: each entry that has a tag for an active scenario, and
each entry that has no tag. An entry that has a tag replaces an entry that has no tag only
if the two entries describe the same entry.

Two entries are the same entry if they have the same object, the same property, the same
band and the same time scope. Thus an override applies to one entry, not to a full
property. If a scenario changes the first band of a heat rate curve, the other bands do not
change:

| Band | Base | `HighEfficiency` | Read when `HighEfficiency` is active |
| --- | --- | --- | --- |
| 1 | 10500 | 9500 | 9500, because the entry with the tag wins |
| 2 | 9200 | none | 9200, because nothing replaced it |
| 3 | 8800 | none | 8800, because nothing replaced it |

More than one active scenario can describe the same entry. The entry with the highest
`Read Order` then wins. `Read Order` is zero if you do not set it. If two scenarios have
the same `Read Order`, PLEXOS reads them in alphabetical order.

Source: [Scenario Class](https://portal.energyexemplar.com/unified-help/plexos-desktop/Main.Scenario.html)
("Data from Scenarios overrides untagged data") and
[Scenario Read Order](https://portal.energyexemplar.com/unified-help/plexos-desktop/Scenario.ReadOrder.html).

**Open question.** A scenario can supply a banded property that has fewer bands than the
base. This rule then keeps the extra bands of the base. The result is a curve that is in
neither the base nor the scenario. This result follows from the documented rule, but the
documentation does not give it directly. Energy Exemplar has not confirmed it.

### Properties holding several values

Bands, values per unit, heat rate segments and timeslice values all export as one list.
They do not export as separate properties. The property controls which value the translator
uses:

| Property | Value used |
| --- | --- |
| A capacity across more than one unit | The total |
| Heat rate segments | The average, across equal power segments |
| `Max Flow`, `Max Rating` | The lowest |
| `Min Flow`, `Min Rating` | The highest |
| `Start Cost`, `Offtake at Start` | The highest, which is the cold start |
| `Resistance`, `Reactance` | The first |

### Values that are a share of a shared profile

A property value that has a tag to a `Variable` is not the value itself. It is the
**share** of this object in the profile that the `Variable` names. The translator
multiplies the two. For example, a solar plant can have a `Rating` of `0.00003865` against
a solar trace for the full system. That plant takes that fraction of the trace, not the
full trace. The shares of the plants that use one trace have the total 1.

| Where the value comes from | What it means |
| --- | --- |
| A tag to a `Data File` | The CSV holds the full value. |
| A tag to a `Variable` | The value is a share. The translator multiplies it by the profile of the `Variable`. |
| A share written as a percentage | The translator divides it by 100 first. Thus a share of `100` gives a multiplier of one. |
| A share of `0` | This is a placeholder, not a multiplier. The translator uses the profile without a change. |

A `Variable` names its profile directly, or through a `Data File` object. The second form
lets a model divide one trace into twelve monthly files, and the active scenario selects
the file.

`Max Capacity`, `Min Stable Level`, `Rating`, `Rating Factor`, `Units Out` and a Region
`Load` can all come to the translation in this form.

### What a candidate is

`Max Units Built` is what makes a PLEXOS object a candidate. An object stating a count above
zero may be built; an object stating none may not, and its capacity is fixed. The rule is the
same for a `Generator`, a `Battery` and a pumped-storage turbine.

A candidate becomes an extendable PyPSA component. These are the fields it carries, and the
PLEXOS property each one comes from:

| PyPSA field | Unit | From |
| --- | --- | --- |
| `p_nom_extendable` | | `Max Units Built` above zero |
| `p_nom_min` | MW | The capacity the object already has, which a build cannot take away |
| `p_nom_max` | MW | That capacity plus `Max Units Built` units, each one unit's rated power |
| `overnight_cost` | $/MW | `Build Cost` |
| `discount_rate` | | `WACC`, read as a fraction where the model states a percentage |
| `lifetime` | yr | `Economic Life` |
| `extensions.fom_charge_per_mw_year` | $/MW/yr | `FO&M Charge` |

PyPSA works out what a year of new capacity costs from `overnight_cost`, `discount_rate` and
`lifetime` together, and `overnight_cost` takes precedence over `capital_cost`. So the
translator writes those three and never assembles an annuity of its own. PyPSA's `fom_cost`
is a charge for the whole modelled horizon rather than a yearly one, and it is added without
scaling, so a yearly `FO&M Charge` written there would price a two-day run as if it lasted a
year. The charge travels in the sidecar instead.

`Economic Life` is the period the capital is recovered over, which is the period PyPSA
annuitises across. `Technical Life` is how long the plant runs, and PyPSA has one lifetime
field, which the recovery period already claims. So the technical life travels in the
extensions sidecar as `technical_life_years`. The capacity of one unit travels beside it as
`unit_size_mw`, because PyPSA sizes a candidate by `p_nom_max` alone.

A candidate that has nothing yet takes the capacity it may build as its `p_nom`. PyPSA
optimises `p_nom_opt` between `p_nom_min` and `p_nom_max` and reads `p_nom` only for a
component whose capacity is fixed, so this does not bind the dispatch. It is what every
per-unit field on the component is read against — `p_min_pu`, a ramp limit, an availability
profile stated in MW — and against nothing each of those would come out at zero.

The rated power of one unit is the `Max Capacity` of a `Generator` or a pumped-storage
turbine, and the `Max Power` of a `Battery`. An object that states `Units` above one already
holds that many, so a build adds units to what it has rather than multiplying it.

A candidate prices no build where it states no `Build Cost`, no `WACC` or no `Economic
Life`, and where it states a `Build Cost` or an `Economic Life` of zero. A `WACC` of zero is
the rate of a model that does not discount, so it prices a build. Without a build cost
nothing prices building it, so an expansion would take it for free. Without a discount rate
PyPSA cannot annuitise the build cost, and refuses the network. Without an economic life
PyPSA annuitises across its own default lifetime of infinity, which prices the build as a
perpetuity.

`Include in LT Plan` is how a model excludes one object from its own long-term plan. An
object stating a zero there may build nothing, whatever `Max Units Built` it also states.
PLEXOS marks a true flag with any value other than zero, so an `Include in LT Plan` of `-1`
puts the object in the plan. An object that states the property at all is read; an object
that says nothing about the plan is in it.

What happens next depends on whether the object already runs. An object with units in
service keeps the capacity it runs: the translator writes it with that capacity fixed, and
records a `NOT_MAPPED` event naming that property. An object with no units
yet is the build and nothing else, so nothing is left to write: the translator records a
`COMPONENT_SKIPPED` event naming the object, and warns once naming a few of them.

### Which entry applies when

A property can have a base value and more entries. Each of the other entries has a scope,
which is a `date_from` value and a `date_to` value, or a timeslice. For each snapshot, the
translator applies these rules:

1. **An entry with a time scope wins.** An entry has a time scope if it has a date bound or
   a timeslice tag. A date bound includes the end date.
2. **The base value fills the gaps.** It applies only at the snapshots that no entry with a
   time scope covers.
3. **A default fills the remainder,** where neither of the first two rules applies.

Two properties use dated entries as a schedule. They do not use them as corrections:

| Property | Meaning |
| --- | --- |
| `Units` | A capacity that starts, retires or partly derates. A static value above zero with a later entry of zero is a **retirement**. A static zero, or no value, with a later entry above zero is a **new build**. The translator reads both years off the entries as the model dates them, whatever year it translates: the first year the value rises above zero is the `build_year` of the component it writes, and the last year in which it falls back to zero is the `retirement_year` in the extensions sidecar. An object that already runs before its first dated entry states no `build_year`, and one that runs again after an entry of zero states no `retirement_year`, because that entry is a mothball rather than a retirement. A generator that runs no units in the year being translated and states no `Max Units Built` is left out as retired, so no `build_year` reaches the network for it. |
| `Max Capacity` | A capacity expansion schedule. The translator applies the entry that is in force at the snapshot. Where it needs one value, it uses the entry that is in force at the start of the model. |

### Timeslice patterns

A timeslice can be a pattern, for example `M6-9,H16-22`.

| Symbol | Means |
| --- | --- |
| `H` | Hour |
| `W` | Day of the week |
| `D` | Day of the month |
| `M` | Month |
| `Q` | Quarter |
| `K` | ISO week |
| `P` | Trading period |

The operators are `,` for and, `;` for or, and `!` for not.

- `H1` is the interval from midnight to 01:00. That is, PLEXOS hour *h* is the hour that
  starts at *(h−1)*.
- `W1` is Sunday.
- `P` uses the trading periods for each day that the Horizon sets. The default is 24.
- A comma before a letter starts a new condition. A comma before a digit continues the
  previous range. Thus `M4-9,H1-3,24` means April to September, at the hours 1, 2, 3 and
  24.
- A timeslice with a name from `M1` to `M12`, and with no definition of its own, means that
  month.

### Availability and outages

`Rating` and `Rating Factor` give an availability that changes with time. They **replace**
the static `Max Capacity` on a generator, or the static `Max Flow` on a line.
`Rating Factor` is a percentage. `Rating` is in MW.

A static `Rating` above `Max Capacity × Units` is the capacity of the generator, not an
availability above its own nameplate. The translator gives that generator a `p_nom` equal to
its `Rating`, so `p_max_pu` is 1 and every other per-unit field divides by the capacity the
unit can reach. A generator that runs no units has no nameplate for a `Rating` to stand
above, so its `Rating` derates the capacity it may build, as it does for any other
generator.

The translator takes the capacity during an outage from the first of these properties that
the model has:

| Property | Capacity available |
| --- | --- |
| `Outage Factor` | That percentage of the capacity |
| `Outage Rating` | The capacity less that quantity of MW |
| Neither property, but the model has outage data | None. This is a full outage. |
| The model has no outage data | The full capacity |

A generator that states `Units Out` takes no derate from these properties. `Units Out`
says when its units are out, so the capacity during an outage belongs to those units and
not to the units that run.

`Units Out` gives the quantity of units that are not available at each snapshot. Thus it
becomes a derate of `1 - Units Out / Units`. It applies to generators and to batteries. On
a battery, it limits the discharge. A generator can also have a `Rating` profile or a
`Rating Factor` profile. The translator then **multiplies** the two: `p_max_pu` is the
rating multiplied by the outage derate. It is not the value that the translator read last.

The minimum output of a generator cannot be more than its lowest availability. PLEXOS
applies `Min Stable Level` only while a unit is committed. Thus the translator limits
`p_min_pu` to the lowest availability across the horizon. A generator that has a full
outage at any time has no minimum.

### Technology and fuel

The generator does not record its technology. The technology comes from the fuel that the
generator has. A generator that has more than one fuel exports a list of fuels. The
translator removes the duplicates and uses the first remaining fuel as the primary fuel.

**The translator blends no fuels.** PyPSA holds one marginal cost for each generator, and a
blend needs the share of each fuel in the fuel input. PLEXOS states that share on nothing the
translation reads: `Offtake at Start` is a start fuel offtake in GJ for each start, and a
heat rate for each fuel sits on the membership, which the properties collapse to one value.
Thus the fuel term, the carbon term and the carrier all come from the first fuel.

Each fuel after the first reaches no cost. `decisions.md` records it as not mapped, naming
the generator and the fuel, and the run writes one warning that names a few of them.

### Generators on several nodes

The `Nodes` collection of a generator can name more than one node. The translator then
connects the generator to the first node. This is the same rule that it uses for the fuels.
The translator drops the other nodes. Thus if a model divides a unit between nodes, the
translator puts the full unit on one bus.

This is not bad input. PLEXOS lets a unit be at more than one node, and models use this
function to divide one physical plant between parts of the network. But a PyPSA generator
has one `bus` field. Thus there is no location for the second node.

The staged data has no allocation column. Thus the quantity of the unit at each node does
not come to the translation. Before we can do either option below, we must read the
participation factors from the PLEXOS XML.

The correct option depends on the commitment of the unit.

**Option 1: one generator for each node.** Give each node its own PyPSA generator. Divide
`p_nom` between them with the participation factors. Each generator stays a generator, and
nothing else in the translation changes.

The cost of this option is the unit commitment. Each new generator gets its own on and off
decision, its own start cost, and its own minimum up time and down time. A unit of 500 MW
that the translator divides in two could operate one half and stop the other half. The
PLEXOS model does not permit this. Thus this option is correct for a unit that has no
commitment attributes. It is wrong for a unit that has them.

**Option 2: a fuel bus and a link with more than two ports.** Make a bus for the fuel of
the unit. Put the supply and the cost of the fuel on that bus. Then run one link from that
bus to each node that the unit reaches. A PyPSA link accepts `bus2`, `bus3` and more, and
each of these has an `efficiency2`, an `efficiency3` and so on. The flow at a port is the
efficiency of that port multiplied by the flow at `bus0`. One link has one capacity and one
on and off decision across each port. Thus the commitment stays complete. The efficiencies
fix the division, and the division cannot change with the dispatch.

The cost of option 2 is that the unit is no longer a PyPSA generator. Its marginal cost
moves to the fuel supply. Its availability profile moves from the generators table to the
links table. Also, the reserve sidecar gives it as a contributing generator when it is not
a generator. Thus the same PLEXOS class makes two different PyPSA shapes, and the quantity
of nodes controls which shape.

Option 2 also needs a decision that is not part of this translation. The PyPSA to Sienna
direction does not translate a link that has more than two ports. Thus if the translator
writes such a link, that pipeline drops it.

### Minimum generation

The translator takes the minimum from the first of these properties that the model has. If
the model has none of them, the minimum is `0`.

1. `Min Stable Factor`, which is a percentage
2. `Min Stable Level`, which is in MW
3. `Min Pump Load`, which is in MW

A minimum that is more than the static availability limit gives a generator that PyPSA
cannot dispatch. The translator leaves that generator out and records it as a skipped
component, naming it. A limit that comes from a profile changes across the horizon, and the
translator does not do this test on it.

A minimum that comes to less than `0.001` per unit becomes `0`, whether the model states it
that small or the availability cap above leaves it that small. A minimum that small binds no
dispatch decision a solver makes, and carrying it only widens the range of numbers the solver
works over. The report records the value the model stated and the floor that replaced it.

A generator that ends up with a minimum above `0` is `committable`, so PyPSA holds it to
that minimum only in the hours it runs. Refer to [`Generator`](#generator--generator).

### Unit conversions

A PLEXOS model declares the unit of each property, in the `t_unit` table joined to the
`t_property` table. PLEXOS writes the energy unit of the model as `~`. The `Units` row of
the `t_config` table gives the meaning of `~`: it is GJ for a Metric model, and MMBTU for
an Imperial model.

The translator reads each value below out of the unit that the model gives, and into the
unit that each mapping uses. It does this conversion as it stages the value. If interop has
no conversion for a unit, it stages the value as the model wrote it and it gives a warning.
The translator converts a value that the model states. Where the values come from a CSV,
the translator does not rescale the profile. It gives a warning instead.

| Value | Read in |
| --- | --- |
| `Heat Rate`, `Heat Rate Incr` | GJ/MWh |
| `Heat Rate Base` | GJ/h |
| Fuel `Price` | currency/GJ |
| Fuel `Production Rate` | kg/GJ |
| Emission `Price` | currency/tonne |
| `Max Capacity`, `Rating`, `Min Stable Level`, `Pump Load`, `Max Flow`, `Min Flow` | MW |
| `Max Ramp Up`, `Max Ramp Down` | MW/min |
| `Min Up Time`, `Min Down Time` | h |
| `VO&M Charge`, `Wheeling Charge` | currency/MWh |

A currency symbol has no conversion. Thus a model in euros reads as a model in dollars.
Then the translator converts these PLEXOS values. It does not copy them:

| Value | Becomes |
| --- | --- |
| `Max Ramp Up` / `Max Ramp Down` | From MW/min to a fraction of the capacity for one snapshot: × the snapshot minutes ÷ capacity. A rate that covers the whole capacity within one snapshot becomes 1, because PyPSA holds no larger value. |
| `Min Stable Factor`, `Rating Factor`, `Outage Factor` | The percentage ÷ 100 |
| `Min Stable Level`, `Min Pump Load`, `Rating` | MW ÷ `p_nom`, that is, ÷ (`Max Capacity × Units`), or ÷ (`Max Capacity × Max Units Built`) where the object runs no units |
| Efficiency | `(capacity ÷ fuel) × 3.6`, where `fuel = Heat Rate Base + Heat Rate Incr × capacity` |
| Marginal cost | `fuel price × heat rate + VO&M Charge` |

A generator that has no fuel takes the VO&M charge only. Wind, solar, hydro and storage
units have no fuel.

### The heat rate the translator reads

The translator reads the first of these three that the generator states:

1. `Heat Rate Incr`, in GJ/MWh.
2. `Heat Rate`, in GJ/MWh.
3. `Heat Rate Base` ÷ `Max Capacity`, in GJ/MWh.

The third reading is for a generator that states a base alone. PLEXOS states the base in GJ
for each hour that the unit runs, whatever its output, so the generator burns fuel at a rate
that does not vary with output. PyPSA holds no such term: `marginal_cost` is for each MWh,
and `stand_by_cost` reaches the committable generators alone. Thus the translator spreads one
hour of the base over the rated capacity.

**The third reading is exact at full output and too low below it.** A unit at half output
pays half the base, and PLEXOS charges it the whole base. The fuel term and the carbon term
both read this rate, and `decisions.md` records the rate as an event of its own.

A generator that states a base and no `Max Capacity` reads no rate at all. It prices at its
VO&M charge, and `decisions.md` names the base that nothing spread. The validator
`plexos_fuel_costs` names the generator too.

The efficiency reads the same rate. A heat rate spread from the base already holds the base,
so the efficiency does not add the base again.

### Storage

The `Model` property of the storage sets the measurement of its volume:

| `Model` | Volume is in |
| --- | --- |
| `ENERGY` | GWh |
| `LEVEL` | Height |
| `VOLUME` | CMD or acre-feet |

A `LEVEL` volume and a `VOLUME` volume are not equal to an energy. To convert them to an
energy, you need the head and the efficiency.

`End Effects Method` sets the boundary condition. `RECYCLE` makes the storage cyclic, and
the level at the end is equal to the initial level. `FREE` lets the optimiser select the
level at the end.

A volume goes to PyPSA unless the model names a unit that is not MWh. PLEXOS measures a
reservoir in the unit that the model selects. Thus a `Max Volume` in cubic metres or in
acre-feet is a quantity of water, not a quantity of energy. If the translator wrote that
value as MWh, it would give the plant more hours of storage than the plant has. The
translator does not write such a volume.

A model can name no unit at all for a volume, and a published export does this. The
translator then uses the value as the model wrote it. `max_hours` and `state_of_charge_initial` then take their PyPSA
defaults, and the report gives the unit that the model used.

The initial state of charge is the `Initial Volume` of the head reservoir, in MWh. The
translator holds this value between 0 and `p_nom × max_hours`, because PyPSA cannot start a
unit above the capacity that it applies.

Usually a storage reaches the network through its generator, not through a node of its own.
If a storage has no node, its bus comes from its generator. A turbine finds its reservoirs
through its `Head Storage` membership and its `Tail Storage` membership. The translator
never compares the names of the reservoirs. Thus a head reservoir and a tail reservoir need
no name convention. If no generator names a `Storage`, the translator does not write it and
it makes a `COMPONENT_SKIPPED` event. It does the same for a turbine that has no head
reservoir, but has a tail reservoir or states a `Pump Load`.

---

## Not translated

| PLEXOS | Effect |
| --- | --- |
| `Zone` | The zonal group is lost. The regional group still goes to the bus `location`. |
| `Interface` | Nothing applies the group flow limits. Thus the dispatch can be more than a transfer limit that your PLEXOS model obeys. |
| `Transformer` | The translator does not carry it. |
| `Reserve` requirements | Nothing applies them. The generators that contribute can operate at full output. The translator does carry the reserves. Refer to [`Reserve`](#reserve--extensions-sidecar). |
| `Constraint` | Nothing applies the custom constraints. This includes the energy budgets, the running hour limits, the RPS targets and the emission targets. The translator reports every one, and carries each one it can read to the extensions sidecar. Refer to [`Constraint`](#constraint--extensions-sidecar). |
| `Waterway` | The cascade route between reservoirs is lost. Each reservoir is independent. |
| `Decision Variable` | The translator does not carry it. |
| Emission caps | Nothing applies them. The carbon price goes into the cost, and `Carrier.co2_emissions` states the rate that a CO2 limit of your own counts. |
| Market exports | Refer to [Market](#market--generator). |
| More than one scenario | The translator uses the values of the selected model only. |
| Ancillary service and demand response pseudo-generators | The translator skips nothing. Refer to [`Generator`](#generator--generator). |
| Gas, heat and water networks | The translator accepts electricity only. |
| A per-node share of a regional demand | The translator does not read such a property, so it divides the demand of the region equally over the nodes of the region. Refer to [Region `Load`](#region-load--load). |

## `Constraint` → extensions sidecar

A PLEXOS `Constraint` holds a weighted sum over the objects it names to a right-hand side.
It weights each object by a coefficient on the membership — `Generation Coefficient`,
`Hours of Operation Coefficient` and the rest — and it states the right-hand side over an
hour, a day, a week, a month, a year, or the whole horizon. A daily energy budget on a
group of hydro units and an annual running hour cap on a group of peakers are both written
this way.

A PyPSA `GlobalConstraint` limits one **carrier** over the whole horizon, and it has no way
to name a set of components. Thus no shape of `Constraint` fits it, and the network file
holds none of them.

Each one the translator can read travels in the `extensions.json` file adjacent to the
network instead, as a `constraint` record in framework-neutral terms. The contract is in
`interop/core/extensions.py`. Nothing applies the limit, in the network or in the solve;
the sidecar carries it for a program that decides to use it, and for a later hop into a
framework that can express it.

| Sidecar field | From |
| --- | --- |
| `name` | `Constraint.name` |
| `sense` | `Sense`, as the inequality it holds in: `<=`, `==` or `>=` |
| `limits` | One entry per right-hand side the `Constraint` states, each giving the value, the span it applies over (`horizon`, `hour`, `day`, `week`, `month` or `year`) and the unit the model stated it in |
| `members` | One entry per object the sum names, each giving the name, the PLEXOS class it belongs to, the coefficient and the property that states the coefficient |
| `applies_to_expansion_plan` | `Include in LT Plan` |

A `Constraint` that states no sense, a `Sense` other than `-1`, `0` or `1`, or no
right-hand side at all, states no inequality to carry. The translator leaves that one out
and reports it, naming the `Sense` it could not read where that is the reason.

The report carries all of them either way. Every right-hand side a `Constraint` states
becomes a not mapped entry against the object that states it, giving the value, the sense,
and each term of the weighted sum: the object, the class it belongs to, and the coefficient
weighting it. A `Constraint` stating no right-hand side is reported against the object
itself. One warning names a few of them and counts the rest.

**Read that section of the report before you trust the dispatch.** A model that caps hydro
energy or peaker running hours with a `Constraint` gives a translated network in which
those resources are free to run at nameplate all year.

## What the sink writes

The sink rounds every number it writes, static and time-varying alike, to six decimal
places. A cost divided by an efficiency, or a profile divided by a capacity, runs to the
full precision of a float, and each of those digits reaches the solver as another distinct
coefficient. Six places holds a per-unit factor to a millionth of the rating of the
component itself, which is finer than any dispatch decision a solver makes.

Line impedance is the one exception. `r`, `x`, `b` and `g` are not per unit of anything the
line states, and a near-zero-impedance coupler states a reactance of a millionth of an ohm
or less. Rounding it away would leave PyPSA building an admittance from one over nothing, so
these four are written as they are derived.

## Assumptions worth checking against your model

The translator reads these values in a particular way. If your model uses a different
convention, the translator will give wrong values.

| Value | Assumed as |
| --- | --- |
| `Resistance`, `Reactance`, `Susceptance` | Per unit on a base of 100 MVA, unless the `network` section of the mappings file says otherwise |
| `Node.Voltage` | kV |
| `Region.Load` | MW. But if the values of the regions have the total 1.0, the translator reads them as fractions. |
