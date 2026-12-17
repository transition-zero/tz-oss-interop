# Translation from Sienna to PyPSA

This document tells you what each part of your Sienna system becomes in the PyPSA network.
It gives the source of each field.

> **Scope:** the translator accepts a SiennaSchemas system, and only that. The system holds
> electricity only. The fuels that are not electricity reach the translator as records of the
> optional `extensions.json` sidecar, and the translator builds them as PyPSA buses,
> generators, links and loads. Refer to
> [The fuels that are not electricity](#the-fuels-that-are-not-electricity). It reads the
> system JSON, its time-series sidecar and the `extensions.json` sidecar. Refer to
> [What the translator reads](#what-the-translator-reads). Many Sienna systems come from the
> opposite translation, so this document also tells you which values change when a PyPSA
> network goes out to Sienna and comes back. Refer to
> [Round-trip asymmetries](#round-trip-asymmetries).

The pipeline is `sienna-to-pypsa`. Refer to
[Translation from PyPSA to Sienna](./translation-from-pypsa-to-sienna.md) for the opposite
direction.

---

## What becomes what

| Sienna | PyPSA |
| --- | --- |
| [`ACBus`](#acbus--bus) | `Bus` |
| [`Area`](#acbus--bus) | No component. It gives the bus `location`. |
| [`Arc`](#line-and-monitoredline--line) | No component. It gives `bus0` and `bus1` on each branch. |
| [`PowerLoad`](#powerload--load) | `Load` |
| [`ThermalStandard`](#thermalstandard--generator) | `Generator` |
| [`RenewableDispatch`](#renewabledispatch-and-renewablenondispatch--generator) | `Generator` |
| [`RenewableNonDispatch`](#renewabledispatch-and-renewablenondispatch--generator) | `Generator` |
| [`HydroDispatch`](#hydrodispatch--storageunit) | `StorageUnit` with the carrier `hydro` |
| [`HydroTurbine`](#hydroturbine--storageunit) | `StorageUnit` with the carrier `hydro`, the same as a `HydroDispatch` |
| [`EnergyReservoirStorage`](#energyreservoirstorage--storageunit) | `StorageUnit` with the carrier of its `storage` record, else the carrier of its prime mover |
| [`Line`](#line-and-monitoredline--line) | `Line` |
| [`MonitoredLine`](#line-and-monitoredline--line) | `Line`, the same as a `Line` |
| [`TwoTerminalGenericHVDCLine`](#twoterminalgenerichvdcline--link) | `Link` |
| [`TimeSeriesAssociation`](#time-series) | No component. It gives a PyPSA time series. |
| [`extensions.json`](#the-extensions-sidecar) | No component. It restores the PyPSA fields that Sienna cannot hold, and the PyPSA sidecar keeps each other field. |
| A [`representative_period` record](#snapshot-weightings) of `extensions.json` | The snapshot weightings. |
| A [`conversion` record](#conversion-records--link) of `extensions.json` that joins two buses | `Link` |
| A [`bus`, `generator` or `load` record](#the-fuels-that-are-not-electricity) of a fuel that is not electricity | `Bus`, `Generator` or `Load` |
| A [`ThermalStandard` whose record names the bus of each fuel](#a-plant-that-draws-its-fuel-from-a-bus) | `Link` from the bus of its fuel |
| Every other SiennaSchemas type | [Not translated](#not-translated) |

## Reading the tables

| Mapping | Meaning |
| --- | --- |
| `direct` | The translator uses your Sienna value without a change. |
| `derived` | The translator calculates the value from your values, with the formula that the table gives. |
| `default` | Sienna has no such data. The translator supplies this value. |
| `sidecar` | The translator reads the value from `extensions.json`, not from the Sienna component. |

A field that no table names does not go into the network. Refer to
[Not translated](#not-translated).

## What the translator reads

The translator reads three inputs.

| Input | Required | Holds |
| --- | --- | --- |
| The system JSON | Yes | Each component, in the `components` object that maps a type name to a list, and the `time_series_associations` rows. The document states its `schema_version`. |
| The time-series sidecar | Yes | The values of each time series. The `time_series_storage_file` key of the system JSON names the file, and each row of `time_series_associations` locates its array by `uri`. The translator reads the values through `infrastore`. |
| `extensions.json` | No | The PyPSA fields that SiennaSchemas has no home for. |
| A companion parquet beside `extensions.json` | No | A PyPSA field that changes from snapshot to snapshot. A record in the sidecar names the file that holds it. |

`sienna-to-pypsa` reads one system and writes one network. `sienna-to-pypsa-ensemble` reads a
directory holding one subdirectory of Sienna files per Monte Carlo replication, and writes one
PyPSA network per replication.

A reader cannot list a directory, so an ensemble says what it holds. Every ensemble this
translator writes carries an `ensemble.json` naming each replication and the file it holds,
and the ensemble source reads that rather than guessing a directory name. An ensemble
directory without one does not read back.

Every replication of a Sienna ensemble states the same components and the same time-series
association rows, and differs only in the values its time-series sidecar holds. So the components
come from the first replication the manifest names, and its sidecar comes with them.

The system JSON gives each component an integer `id`, and it points at another component by
that integer. The translator replaces each integer with the name of the component. Thus
every name in the PyPSA network is the name your Sienna system gives.

Only this translator writes an `extensions.json` sidecar. A SiennaSchemas system from a
partner is the system JSON and its time-series sidecar and nothing more. Leave the
`extensions.json` prompt blank for such a system. The run then behaves as a system where no
component had a record. The time-series sidecar is still required.

An `extensions.json` that a version before the kind-keyed format wrote is a list of records.
The translator refuses such a file and tells you to write it again. It does not read part of
it.

The translator checks the system JSON with the `power_openapi_models` SDK. The SDK function
`check_schema_version` gives one outcome for the `schema_version`. The translator reads the
document when the outcome is `current` or `upgradable`, which is an older version on the same
compatibility line. It stops for every other outcome: the key is absent, the value is not a
version, the version is on another compatibility line, or the version is newer than the SDK.
It also stops when the envelope breaks the schema.
It checks each component row and each `time_series_associations` row against its SDK class. It
leaves out a row that fails, and a whole type that SiennaSchemas does not define, and it names
a few of them in one warning.

## Across all components

- **The name is the identifier.** The translator matches a sidecar record to a component by
  name. It does not use the integer `id` for this.
- **Each component states its unit basis.** A `Line`, an `EnergyReservoirStorage`, a
  `PowerLoad` and a generator carry `power_units`. The translator reads a `Line` and an
  `EnergyReservoirStorage` in `COMPONENT_BASE`, and a `PowerLoad` and a generator in
  `NATURAL_UNITS`. It converts a `Line` with the `base_power` of that `Line`, and a generator
  `rating` (MVA) with the `base_power` of that generator. The translator leaves out a
  component in another basis, together with its time series. The report records each one,
  and a warning names it. The output network then has no such component. A `Line` whose
  `parameter_units` is not `COMPONENT_BASE` is different: it stops the run. See
  [`Line` and `MonitoredLine` → `Line`](#line-and-monitoredline--line).
- **The snapshot duration comes from the first series the system holds.** The translator
  needs it to convert a ramp rate and a run-time limit. Every series in one system covers
  the same snapshots, so any of them fixes the duration. With no series at all, it uses 60
  minutes.
- **A missing table is not an error.** A system with no lines translates, and the network
  gets no lines.
- **Some source values stop the run.** An `ACBus` whose `bustype` is `ISOLATED` stops it,
  and so does a generator whose prime mover is not in [the carrier table](#carriers). A
  component that points at a bus your system does not hold stops it too. Every other value
  translates or gets a default. Refer to
  [What the report tells you](#what-the-report-tells-you).
- **Each derivation goes into the report.** `decisions.md` gives one row for each field, with
  the Sienna value, the PyPSA value and the formula between them.

---

## `ACBus` → `Bus`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `ACBus.name` | `direct` |
| `v_nom` | kV | `base_voltage` | `direct` |
| `carrier` | | `extensions.carrier` of the `bus` record. If absent, `AC`. | `sidecar` or `default` |
| `control` | | `bustype`, through the table below | `derived` |
| `location` | | The name of the `Area` that `area` points at | `derived` |

The `bustype` becomes the PyPSA control mode:

| Sienna `bustype` | PyPSA `control` |
| --- | --- |
| `PQ` | `PQ` |
| `PV` | `PV` |
| `REF` | `Slack` |
| `SLACK` | `Slack` |

`ISOLATED` is the one `bustype` that has no PyPSA control mode. A bus with that type stops
the run, because a wrong control mode would change the power flow without telling you.

A bus that points at no `Area` gets an empty `location`. The translator writes the
`location` in a second step, `sienna_to_pypsa_relate_components`, so its report rows carry
that step name rather than the mapping step name.

The translator does not set the bus coordinates, `x` and `y`. It does not set the voltage
magnitude fields either. Refer to [Not translated](#not-translated).

## `PowerLoad` → `Load`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `PowerLoad.name` | `direct` |
| `bus` | | The bus that `bus` points at | `derived` |
| `p_set` | MW | `max_active_power` | `direct` |
| `carrier` | | `extensions.carrier` of the `load` record | `sidecar` |
| `type` | | `extensions.type` of the `load` record | `sidecar` |
| `sign` | | `extensions.sign` of the `load` record | `sidecar` |

A `PowerLoad` can carry a `max_active_power` time series. Sienna holds that series as a
shape whose peak is 1.0. The translator multiplies each value by the static
`max_active_power`, so `p_set` becomes a demand in MW. Refer to
[Time series](#time-series).

## `ThermalStandard` → `Generator`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `ThermalStandard.name` | `direct` |
| `bus` | | The bus that `bus` points at | `derived` |
| `carrier` | | `extensions.carrier` of the `generator` record. If absent, the `prime_mover_type` and `fuel` pair. Refer to [Carriers](#carriers). | `sidecar` or `derived` |
| `p_nom` | MW | `base_power` | `direct` |
| `p_max_pu` | per unit of `p_nom` | The lower of `active_power_limits.max` and `rating`, both in MW, ÷ `base_power`. A plant with a `base_power` of 0 gets 1.0. | `derived` |
| `p_min_pu` | per unit of `p_nom` | `active_power_limits.min` ÷ `base_power` | `derived` |
| `marginal_cost` | cost for each MWh | The proportional term of the value curve of `operation_cost.variable_operation_cost` | `derived` |
| `start_up_cost` | cost | `operation_cost.start_up` | `direct` |
| `shut_down_cost` | cost | `operation_cost.shut_down` | `direct` |
| `ramp_limit_up` | per unit of `p_nom` for each snapshot | `ramp_limits.up` × the snapshot duration in minutes ÷ `base_power` | `derived` |
| `ramp_limit_down` | per unit of `p_nom` for each snapshot | `ramp_limits.down` × the snapshot duration in minutes ÷ `base_power` | `derived` |
| `min_up_time` | snapshots | `time_limits.up` × 60 ÷ the snapshot duration in minutes | `derived` |
| `min_down_time` | snapshots | `time_limits.down` × 60 ÷ the snapshot duration in minutes | `derived` |
| `up_time_before` | snapshots | `time_at_status` × 60 ÷ the snapshot duration in minutes | `derived` |
| `committable` | | `extensions.committable` of the `generator` record. If absent, `False`. | `sidecar` or `default` |
| `p_nom_extendable` | | `extensions.p_nom_extendable` of the `generator` record. If absent, `False`. | `sidecar` or `default` |
| `p_nom_min` | MW | `extensions.p_nom_min` of the `generator` record. If absent, `base_power`, for an extendable generator whose `base_power` is above 0. | `sidecar` or `derived` |
| `efficiency` | | `extensions.efficiency` of the `generator` record. If absent, PyPSA's own default of 1.0. | `sidecar` or `default` |
| `p_nom_max`, `overnight_cost`, `discount_rate`, `lifetime`, `build_year` | | `extensions.p_nom_max`, `.overnight_cost_per_mw`, `.discount_rate`, `.lifetime_years` and `.build_year` of the `generator` record. `overnight_cost` only if the record also states a `discount_rate` and a `lifetime_years`. Refer to [Overnight cost](#overnight-cost). | `sidecar` |
| `e_sum_min`, `e_sum_max` | MWh | The value of the year of the snapshots in `extensions.e_sum_min` and `.e_sum_max`. Refer to [Annual energy bounds](#annual-energy-bounds). | `sidecar` |
| `fom_cost` | $/MW | `extensions.fom_charge_per_mw_year` of the `generator` record, where the snapshots count for one whole year. Refer to [Yearly fixed charges](#yearly-fixed-charges). | `sidecar` |

Sienna states a ramp rate in MW for each minute, and PyPSA states it as a share of `p_nom`
for each snapshot. Sienna states a run-time limit in hours, and PyPSA states it in
snapshots. Both conversions need the snapshot duration. Refer to
[Across all components](#across-all-components) for where that duration comes from.

Three fields have a default when your generator states nothing:

- A generator with no `ramp_limits` keeps PyPSA's unconstrained default. The translator
  leaves `ramp_limit_up` and `ramp_limit_down` unset.
- A generator with no `time_limits` gets `min_up_time = 0` and `min_down_time = 0`.
- A generator whose `time_at_status` is `10000.0` gets `up_time_before = 0`. That number is
  a sentinel. Refer to [Round-trip asymmetries](#round-trip-asymmetries).

A generator whose `base_power` is `0.0` gets `p_min_pu = 0.0`. A zero capacity is a valid
placeholder, so the translator does not divide by it.

## `RenewableDispatch` and `RenewableNonDispatch` → `Generator`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `name` | `direct` |
| `bus` | | The bus that `bus` points at | `derived` |
| `carrier` | | `extensions.carrier` of the `generator` record. If absent, `prime_mover_type`. Refer to [Carriers](#carriers). | `sidecar` or `derived` |
| `p_nom` | MW | `base_power` | `direct` |
| `p_max_pu` | per unit of `p_nom` | `rating` ÷ `base_power` | `derived` |
| `p_min_pu` | per unit of `p_nom` | `active_power` ÷ `base_power` | `derived` |
| `marginal_cost` | cost for each MWh | For a `RenewableDispatch`, the proportional term of the value curve of `operation_cost.variable_operation_cost`. For a `RenewableNonDispatch`, `0.0`. | `derived` or `default` |
| `p_nom_extendable` | | `extensions.p_nom_extendable` of the `generator` record. If absent, `False`. | `sidecar` or `default` |
| `p_nom_min` | MW | `extensions.p_nom_min` of the `generator` record. If absent, `base_power`, for an extendable generator whose `base_power` is above 0. | `sidecar` or `derived` |
| `p_nom_max`, `overnight_cost`, `discount_rate`, `lifetime`, `build_year` | | The same fields of the `generator` record as for a `ThermalStandard` | `sidecar` |
| `e_sum_min`, `e_sum_max` | MWh | The same as for a `ThermalStandard` | `sidecar` |
| `committable` | | `False` | `default` |

The `committable` and the `efficiency` of a `generator` record do not apply to a renewable
type. They travel on to the PyPSA sidecar.

These two types differ from a thermal generator in three ways:

- `p_min_pu` comes from `active_power`, the initial dispatch point. A thermal generator
  takes it from `active_power_limits.min` instead, because a renewable type has no such
  field.
- `RenewableNonDispatch` has no `operation_cost`, so its `marginal_cost` is `0.0`. The
  report gives a row for that default.
- Neither type carries a unit-commitment field. The translator sets no ramp limit, no
  run-time limit, no start cost and no stop cost, so PyPSA applies its own defaults.

A `max_active_power` time series on either type becomes `p_max_pu`. Refer to
[Time series](#time-series).

## `HydroDispatch` → `StorageUnit`

A `HydroDispatch` is a generator in Sienna and a storage unit in PyPSA. This is the one
mapping where several PyPSA fields have no Sienna source.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `HydroDispatch.name` | `direct` |
| `bus` | | The bus that `bus` points at | `derived` |
| `carrier` | | `hydro`, for every `HydroDispatch` | `default` |
| `p_nom` | MW | `base_power` | `direct` |
| `p_max_pu` | per unit of `p_nom` | `rating` ÷ `base_power` | `derived` |
| `p_min_pu` | per unit of `p_nom` | `active_power_limits.min` ÷ `base_power` | `derived` |
| `marginal_cost` | cost for each MWh | The proportional term of the value curve of `operation_cost.variable_operation_cost` | `derived` |
| `inflow` | MW | `hydro_budget` × `base_power` | `derived` |
| `max_hours` | h | `1.0` | `default` |
| `efficiency_store` | | `1.0` | `default` |
| `efficiency_dispatch` | | `1.0` | `default` |
| `state_of_charge_initial` | MWh | `0.0` | `default` |
| `cyclic_state_of_charge` | | `False` | `default` |
| `p_nom_extendable` | | `False` | `default` |

The translator does not read the `prime_mover_type` of a `HydroDispatch`. Every one of them
gets the carrier `hydro`.

The last six rows are the lossy ones. A `HydroDispatch` states no reservoir capacity, no
round-trip efficiency and no reservoir level, so the translator supplies a PyPSA default for
each. The report gives one row for each of the six, so `decisions.md` names every hydro unit
whose storage behaviour is a default rather than your data.

The `storage` record of the same name can give `max_hours`, `state_of_charge_initial` and
`inflow`. The translator maps no other field of a sidecar record for a `HydroDispatch`.
`p_nom_extendable` is always `False`. Each other field of the `storage` record, and each
field of a `generator` record of the same name, travels on to the PyPSA sidecar.

### `HydroTurbine` → `StorageUnit`

A `HydroTurbine` states every field of a `HydroDispatch`, and the translator maps those fields
as the table above gives. The fields below are the ones that only a `HydroTurbine` states.

| `HydroTurbine` field | PyPSA field | Mapping |
| --- | --- | --- |
| `efficiency` | `efficiency_dispatch` | `derived`. If absent, `1.0` (`default`). |
| `hydro_budget` series | `inflow` | `hydro_budget` × `base_power` ÷ `efficiency`, because PyPSA multiplies what leaves the store by `efficiency_dispatch` |
| No field | `efficiency_store` | `1.0` (`default`), because a turbine does not pump |
| `commitment_mode`, `conversion_factor`, `outflow_limits`, `powerhouse_elevation`, `travel_time`, `turbine_type` | No field | `NOT_MAPPED` |

The translator writes one `NOT_MAPPED` row for each of these six fields that a turbine states.
It also writes one warning for each field. The warning names three turbines.

No sidecar record states an efficiency for a hydro unit. A `storage` record has no efficiency
field. The translator does not apply the `efficiency` of a `generator` record to a hydro unit,
and that field travels on to the PyPSA sidecar. Thus the `efficiency` of the turbine is the one
source of `efficiency_dispatch`.

The translator does not read the `HydroReservoir` of a turbine. Refer to
[Parts that the report names](#parts-that-the-report-names).

## `EnergyReservoirStorage` → `StorageUnit`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `EnergyReservoirStorage.name` | `direct` |
| `bus` | | The bus that `bus` points at | `derived` |
| `carrier` | | `extensions.carrier` of the `storage` record. If absent, `battery` for the prime mover `BA`, and `PHS` for every other prime mover. | `sidecar` or `derived` |
| `p_nom` | MW | `base_power` | `direct` |
| `max_hours` | h | `storage_capacity` | `direct` |
| `p_max_pu` | per unit of `p_nom` | `output_active_power_limits.max` | `direct` |
| `p_min_pu` | per unit of `p_nom` | `input_active_power_limits.max`, with the sign changed | `derived` |
| `efficiency_store` | | `efficiency.in` | `direct` |
| `efficiency_dispatch` | | `efficiency.out` | `direct` |
| `marginal_cost` | cost for each MWh | The proportional term of the value curve of `operation_cost.discharge_variable_cost` | `derived` |
| `state_of_charge_initial` | MWh | `initial_storage_capacity_level` × `base_power` × `storage_capacity` | `derived` |
| `cyclic_state_of_charge` | | `True` where `operation_cost.energy_shortage_cost` is above zero. If not, `False`. | `derived` |
| `p_nom_extendable` | | `extensions.p_nom_extendable` of the `storage` record. If absent, `False`. | `sidecar` or `default` |
| `p_nom_min` | MW | `extensions.p_nom_min` of the `storage` record. If absent, `base_power`, for an extendable storage unit whose `base_power` is above 0. | `sidecar` or `derived` |
| `p_nom_max`, `overnight_cost`, `discount_rate`, `lifetime`, `build_year` | | `extensions.p_nom_max`, `.overnight_cost_per_mw`, `.discount_rate`, `.lifetime_years` and `.build_year` of the `storage` record. `overnight_cost` only if the record also states a `discount_rate` and a `lifetime_years`. Refer to [Overnight cost](#overnight-cost). | `sidecar` |
| `cyclic_state_of_charge_per_period` | | `extensions.cyclic_state_of_charge_per_period` of the `storage` record | `sidecar` |
| `fom_cost` | $/MW | `extensions.fom_charge_per_mw_year` of the `storage` record, where the snapshots count for one whole year. Refer to [Yearly fixed charges](#yearly-fixed-charges). | `sidecar` |
| `inflow` | MW | `extensions.inflow_mw` of the `storage` record. If absent, `0.0`. | `sidecar` or `default` |

PyPSA applies `cyclic_state_of_charge_per_period` only to a unit whose
`cyclic_state_of_charge` is `True`.

PyPSA states charge and discharge on one `p_nom`, with a negative `p_min_pu` for the charge
side. Sienna states them as two separate limits. The translator changes the sign of the
input limit to get `p_min_pu`.

An `EnergyReservoirStorage` whose record states no `carrier` gets the carrier of its prime
mover: `battery` for `BA`, and `PHS` for every other prime mover. So a flywheel that reached
Sienna with no record comes back as pumped storage.

A PyPSA storage unit has one `marginal_cost`, and Sienna has a charge cost and a discharge
cost. The translator reads the discharge cost. Refer to [Not translated](#not-translated).

## Carriers

The translator derives a generator carrier from the prime mover, and from the fuel as well
for a thermal generator. A `carrier` in the sidecar always wins over these tables.

`ThermalStandard`:

| `prime_mover_type` | `fuel` | PyPSA `carrier` |
| --- | --- | --- |
| `ST` | `COAL` | `coal` |
| `ST` | `NUCLEAR` | `nuclear` |
| `ST` | `OTHER_BIOMASS_SOLIDS` | `biomass` |
| `CC` | `NATURAL_GAS` | `CCGT` |
| `GT` | `NATURAL_GAS` | `OCGT` |
| `GT` | `DISTILLATE_FUEL_OIL` | `oil` |
| `BT` | `GEOTHERMAL` | `geothermal` |

`RenewableDispatch`:

| `prime_mover_type` | PyPSA `carrier` |
| --- | --- |
| `PVe` | `solar` |
| `WT` | `onwind` |
| `WS` | `offwind-ac` |
| `HY` | `ror` |

`RenewableNonDispatch`:

| `prime_mover_type` | PyPSA `carrier` |
| --- | --- |
| `PVe` | `solar-rooftop` |

A pair that is not in the thermal table stops the run. A prime mover that is not in the
renewable table stops it too. The translator does not guess a carrier, because a wrong
carrier would put the generator in the wrong cost and emission group.

`HydroDispatch` and `EnergyReservoirStorage` do not use these tables. `HydroDispatch` always
gets `hydro`. `EnergyReservoirStorage` gets the carrier of its `storage` record, else `battery`
for the prime mover `BA`, and `PHS` for every other prime mover.

## The carriers table

PyPSA reads `n.carriers.co2_emissions` to build a limit on the CO2 of a whole run, so the
translator writes one `Carrier` for each carrier that a bus, a generator or a storage unit
names. Sienna holds no carrier object, so the emission rate comes from the `carrier` records
of the sidecar, in tonnes of CO2 for each MWh of the fuel. A carrier that no record states a
rate for takes `co2_emissions` of 0, and `decisions.md` says so.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | The carrier that a component names | `direct` |
| `co2_emissions` | t/MWh | The `co2_emissions` of the `carrier` record | `direct` |

## `Line` and `MonitoredLine` → `Line`

Both Sienna types become a PyPSA line. Sienna states the rating and the impedance as
per-unit values on the `base_power` of the line, and PyPSA states them in physical units.
Each formula below uses the `base_power` of the line and the `v_nom` of the `bus0` end. A
line states `parameter_units` as `COMPONENT_BASE` or leaves it out. Any other value stops the
run.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `name` | `direct` |
| `bus0` / `bus1` | | The two buses that the `Arc` points at | `derived` |
| `s_nom` | MVA | `rating` × `base_power` | `derived` |
| `r` | Ω | `r` × `v_nom²` ÷ `base_power` | `derived` |
| `x` | Ω | `x` × `v_nom²` ÷ `base_power` | `derived` |
| `b` | S | (`b.from` + `b.to`) × `base_power` ÷ `v_nom²` | `derived` |
| `g` | S | (`g.from` + `g.to`) × `base_power` ÷ `v_nom²` | `derived` |
| `v_ang_min` | degrees | `angle_limits.min`, in radians, converted to degrees | `derived` |
| `v_ang_max` | degrees | `angle_limits.max`, in radians, converted to degrees | `derived` |
| `active` | | `available` | `direct` |
| `carrier` | | `extensions.carrier` of the `line` record | `sidecar` |
| `length` | km | `extensions.length` of the `line` record. If absent, `0.0`. | `sidecar` or `default` |
| `num_parallel` | | `extensions.num_parallel` of the `line` record. If absent, `1.0`. | `sidecar` or `default` |
| `s_nom_extendable` | | `extensions.s_nom_extendable` of the `line` record | `sidecar` |
| `s_nom_min` | MVA | `rating` × `base_power`, for an extendable line only. | `derived` |
| `s_max_pu` | | `extensions.s_max_pu` of the `line` record, which is the static limit, or the `s_max_pu` column of `lines.parquet`, which states the limit of each snapshot. The reader opens `lines.parquet` and no other file, and `extensions.rating_series` states that the line reads a series of it. If absent, PyPSA's default of 1.0. | `sidecar` or `default` |

Sienna splits the shunt susceptance and the shunt conductance between the two ends of the
line. PyPSA holds one total for each. The translator adds the two ends together.

A line with no `angle_limits` keeps PyPSA's unbounded default.

PyPSA builds the admittance of a line from one over its reactance, so a line of zero ohms is
a short that no power flow solves. A line that states a reactance above zero which the base
impedance of its from-bus leaves at zero ohms is left out of the network, and `decisions.md`
names it with one warning. A line that states no reactance at all keeps the zero the
document states.

The translator takes the `v_nom` of the `bus0` end only. A line whose two ends are at
different voltages therefore gets a wrong impedance. Such a branch is a transformer, which
[the section below](#twowindingtransformer-and-transformercircuit--transformer) covers.

A PyPSA column holds one first snapshot, one step and one length, so a companion series
whose snapshots skip a step reaches no component: each component that the column names keeps
its static value, and one warning names the column. A line that names a companion series
which holds no row of that line keeps its static rating too, and `decisions.md` names it.

Five fields come from the sidecar. A line that reaches the translator without a sidecar
record gets `length = 0.0` and `num_parallel = 1.0`, and the report says nothing about
either. Check the length of each line if you plan to use it.

## `TwoWindingTransformer` and `TransformerCircuit` → `Transformer`

A `TwoWindingTransformer` states its name, and the `TransformerCircuit` that its `circuit`
field names holds the electrical data. The two become one PyPSA transformer.

Both forms state the impedance per unit, over the same voltage base, so the conversion is
the ratio of the two power bases alone. Sienna states it per unit of the `base_power` of the
circuit. PyPSA states it per unit of `s_nom`. The voltage cancels, and no voltage enters the
formula. A circuit states `power_units` as `COMPONENT_BASE` or leaves it out. A circuit that
states another value is left out, and the report names it.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `TwoWindingTransformer.name` | `direct` |
| `bus0` / `bus1` | | The two buses that the `Arc` points at | `derived` |
| `s_nom` | MVA | `rating` × `base_power` | `derived` |
| `r` | per unit of `s_nom` | `r` × `s_nom` ÷ `base_power` | `derived` |
| `x` | per unit of `s_nom` | `x` × `s_nom` ÷ `base_power` | `derived` |
| `tap_ratio` | | `tap` | `direct` |
| `phase_shift` | degrees | `alpha`, which the circuit states in radians | `derived` |
| `active` | | `available` | `direct` |
| `num_parallel` | | `extensions.num_parallel` of the `transformer` record. If absent, `1.0`. | `sidecar` or `default` |
| `s_nom_extendable` | | `extensions.s_nom_extendable` of the `transformer` record | `sidecar` |
| `s_nom_min` | MVA | `rating` × `base_power`, for an extendable transformer only. | `derived` |

SiennaSchemas 0.2 makes `tap`, `alpha`, `r`, `x` and `base_power` optional, and states the
default of each one. A document that leaves the key out therefore states that default, and
the translator reads it from SiennaSchemas rather than from a value of its own.

PyPSA takes the voltage of a transformer from its two buses, so `base_voltage_primary` and
`base_voltage_secondary` have no PyPSA field. The report states each one as not mapped,
whether the circuit states it or not. A base voltage the bus of that winding does not hold
leaves the whole transformer out, which the list below states.

The `magnetizing_shunt` of the transformer has no PyPSA field either, and the report states
it as not mapped. PyPSA holds the shunt of a transformer as `g` and `b` at the midpoint of
its model, and `shunt_location` names one winding, so a one-sided shunt has no PyPSA home.
The console warns about each transformer that states a shunt with a part that is not zero,
because the network then holds no magnetising demand for that transformer.

PyPSA states neither a carrier nor a length on a transformer. A stated one of either travels
on to the PyPSA sidecar, under the `transformer` kind.

Five kinds of transformer are left out, and the report names each one:

- a transformer whose `circuit` names a `TransformerCircuit` that the document does not state.
  A `TransformerCircuit` that no transformer names is left out too, and the report names it by
  its id, because the type states no name;
- a circuit that states `parameter_units` as anything but `COMPONENT_BASE`. That field is the
  basis of `r` and `x` alone, and an ohm read as a per-unit value is wrong by orders of
  magnitude;
- a circuit that states a base power of zero. The rating is a fraction of the base power, so
  a base power of zero gives an `s_nom` of zero, which no per-unit impedance divides by;
- a transformer that states a rating of zero. PyPSA states the impedance per unit of `s_nom`,
  and a rating of zero gives an `s_nom` of zero, which no per-unit value divides by. Such a
  transformer carries no power either way;
- a circuit that states a base voltage the bus of that winding does not hold. PyPSA states the
  impedance of a transformer per unit of `s_nom` over the voltage base of its two buses, and
  the circuit states its own over `base_power` and its own base voltages. The two voltage bases
  cancel only where they agree, so the ratio of the two power bases is the whole conversion for
  a circuit that states the voltage of its buses, and is wrong by the square of the voltage
  ratio for a circuit that states another voltage. The translator leaves such a transformer out
  rather than write a per-unit value on a base the network does not hold.

A circuit whose `arc` names an `Arc` the document does not state, or whose `Arc` names a bus
the document does not state, never reaches this mapping: the document reader leaves out a row
that refers to no row it keeps, which leaves the transformer with no circuit.

## `TwoTerminalGenericHVDCLine` → `Link`

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | `name` | `direct` |
| `bus0` / `bus1` | | The two buses that the `Arc` points at | `derived` |
| `p_nom` | MW | The forward bound (below), divided by `extensions.p_max_pu` where the sidecar states one | `derived` |
| `p_max_pu` | per unit of `p_nom` | `extensions.p_max_pu` of the `controllable_line` record | `sidecar` |
| `p_min_pu` | per unit of `p_nom` | `extensions.p_min_pu` of the `controllable_line` record. If absent, `-`the reverse bound (below) ÷ `p_nom`. | `sidecar` or `derived` |
| `efficiency` | | 1 − the proportional term of `loss.value_curve.function_data` | `derived` |
| `active` | | `available` | `direct` |
| `carrier` | | `extensions.carrier` of the `controllable_line` record | `sidecar` |
| `marginal_cost` | cost for each MWh sent | `extensions.marginal_cost` of the `controllable_line` record | `sidecar` |
| `p_nom_extendable` | | `extensions.p_nom_extendable` of the `controllable_line` record | `sidecar` |
| `p_nom_min` | MW | The derived `p_nom`, for an extendable link only. | `derived` |
| `p_max_pu` in each snapshot | per unit of `p_nom` | The `p_max_pu` column of `controllable_lines.parquet`, that `extensions.p_max_pu_series` names, × the static `p_max_pu` | `sidecar` |

Sienna states the loss of a line as the proportional term of `loss`, and the translator
writes 1 minus that term as `efficiency`.

**A two-way link that loses energy or costs money becomes two one-way links.** PyPSA applies
one `efficiency` and one `marginal_cost` to both directions of a link, and its power balance is
linear in the flow. On one link, a flow back takes `efficiency` × the power at `bus1` and gives
the full power at `bus0`, and it earns the marginal cost instead of paying it. Thus, where
`p_min_pu` is below zero and `efficiency` is below 1 or `marginal_cost` is not 0, the
translator writes:

| Link | `bus0` | `bus1` | `p_nom` | `p_min_pu` | `p_max_pu` | `efficiency`, `marginal_cost` |
| --- | --- | --- | --- | --- | --- | --- |
| `<name>` | `bus0` | `bus1` | `p_nom` | `0` | `p_max_pu` | The values of the line |
| `<name> reverse` | `bus1` | `bus0` | `p_nom` | `0` | −`p_min_pu` of the line | The values of the line |

The reverse link also gets the `p_max_pu` series of the line, multiplied by its own
`p_max_pu`. The report gives one row for the split. The translator does not split an
extendable link, because the two links would not share one `p_nom`. Such a link stays one
two-way link, and the report and the log name it.

The translator reads two bounds from the line:

- **The ceiling** is the smallest of `rating`, `rating_from` and `rating_to`. A converter
  rating that the line leaves out adds no limit.
- **The forward bound** is `operational_flow_limit.from_to_max`, and **the reverse bound** is
  `operational_flow_limit.to_from_max`. The ceiling caps each of them. A line that states no
  `operational_flow_limit` takes the ceiling as both bounds.

Sienna folds the PyPSA capacity and the maximum dispatch share into one number. It writes
`from_to_max` as `p_nom` × `p_max_pu`. The translator undoes this in three cases:

- The sidecar states no `p_max_pu`. Then `p_nom` is the forward bound, and PyPSA's default
  `p_max_pu` of 1.0 holds.
- The sidecar states a `p_max_pu`. Then `p_nom` is the forward bound divided by that share. A
  link stored as 500 MW with a `p_max_pu` of 0.5 comes back as a 1000 MW link.
- The stored maximum is zero. Then `p_nom` is `0.0`. `p_min_pu` is the sidecar `p_min_pu`
  where the sidecar states one, else `0.0`, and the report gives a row for that default.

Sienna states `to_from_max` as `0.0` for a link whose PyPSA `p_min_pu` was not negative. A
positive lower bound therefore survives only in the sidecar.

## Conversion records → `Link`

Sienna has no component that turns energy at one bus into energy at another bus, so the whole
`conversion` record reaches the translator in the sidecar. A record becomes a PyPSA `Link` when
all three conditions hold:

- `bus0`, `bus1`, and `bus2` and `bus3` where the record states them, each name a bus of the
  network. A bus of a fuel that is not electricity is a bus of the network when its `bus`
  record built one.
- `bus0` and `bus1` name two different buses.
- No link of the network has the name of the record.

| PyPSA field | Unit | From | Mapping |
| --- | --- | --- | --- |
| `name` | | The name of the record | `direct` |
| `bus0` / `bus1` | | `bus0` and `bus1` | `sidecar` |
| `bus2`, `efficiency2`, `bus3`, `efficiency3` | | The fields of the same name. A negative efficiency draws from the bus. | `sidecar` |
| `carrier` | | `carrier` | `sidecar` |
| `p_nom` | MW of the energy in | `p_nom`. If absent, `0.0`. | `sidecar` or `default` |
| `p_nom_extendable`, `p_nom_max` | | The fields of the same name | `sidecar` |
| `p_nom_min` | MW of the energy in | `p_nom`, for an extendable record with a capacity above 0, as PyPSA ignores the `p_nom` of an extendable link | `derived` |
| `efficiency` | | `efficiency`. If absent, `1.0`. | `sidecar` or `default` |
| `marginal_cost` | cost for each MWh in | `marginal_cost` | `sidecar` |
| `p_max_pu` | per unit of `p_nom` | `p_max_pu` | `sidecar` |
| `fom_cost` | $/MW of the energy in | `fom_charge_per_mw_year`, where the snapshots count for one whole year. Refer to [Yearly fixed charges](#yearly-fixed-charges). | `sidecar` |
| `p_min_pu` | per unit of `p_nom` | `0.0` | `default` |
| `active` | | `True` | `default` |

Each other field of the record travels on to the PyPSA sidecar. A record that does not
become a link travels on whole. A record that joins two buses under the name of a link of the
network gets a `NOT_MAPPED` row and a warning. These records do not become a link:

- An export, which has no `bus1`.
- A record whose `bus0` and `bus1` are the same bus.
- A trade route of electricity whose end `<region>/<fuel>` the network does not hold. A route
  between two electricity buses of the network becomes a link.

The emission rates of a record, `emission_rates_t_per_mwh`, travel on. `pypsa-to-results`
reads them for each MWh that goes in at `bus0`.

A PyPSA `Link` has no `e_sum_min` or `e_sum_max`. So the annual bounds of a record that becomes
a link travel on and bind nothing. The report gives a `NOT_MAPPED` row for each bound, and one
warning names three.

## The fuels that are not electricity

A Sienna system holds electricity only. An OSeMOSYS model also holds fuels such as gas and
coal, and the technologies that supply, move and convert them. The OSeMOSYS hop writes them as
records of `extensions.json`, in PyPSA terms. Refer to
[translation-from-osemosys-to-sienna.md](translation-from-osemosys-to-sienna.md#the-fuels-that-are-not-electricity).
The step `sienna_to_pypsa_map_components` builds them:

| Record | Condition | PyPSA component |
| --- | --- | --- |
| `bus` | No `ACBus` has its name, and its `carrier` is not `AC` or `DC` | A `Bus` with the `carrier` and the `location` of the record, `v_nom` 1.0 and `control` `PQ` |
| `generator` | It states a `bus` of the network, and no Sienna generator has its name | A `Generator` on that bus |
| `load` | It states a `bus` of the network, and no Sienna load has its name | A `Load` on that bus |
| `conversion` | As [Conversion records → `Link`](#conversion-records--link) states | A `Link` |

| `Generator` field | From | If absent |
| --- | --- | --- |
| `bus`, `carrier`, `p_nom`, `marginal_cost`, `p_max_pu`, `p_nom_extendable`, `p_nom_max` | The field of the same name | `p_nom` 0, `marginal_cost` 0, `p_max_pu` 1, not extendable |
| `p_min_pu`, `committable` | None | `p_min_pu` 0, `committable` `False` |
| `p_nom_min` | `p_nom`, for an extendable generator with a capacity above 0 | None |
| `e_sum_min`, `e_sum_max` | As [Annual energy bounds](#annual-energy-bounds) gives | None |

| `Load` field | From | If absent |
| --- | --- | --- |
| `bus`, `carrier`, `p_set` | The field of the same name | `p_set` 0 |
| The `p_set` time series | The column `p_set` of `loads.parquet`, where `p_set_series` names it | None |

`decisions.md` records each value that a generator or a load of a fuel takes from the "If
absent" column as `TRANSLATOR_DEFAULT_APPLIED`.

The emission rates and the annual bounds of a generator record travel on, so
`pypsa-to-results` can count the emissions of each fuel. The solve gives each bus, of a fuel
too, the slack generators of unserved and surplus energy.

### A plant that draws its fuel from a bus

A `ThermalStandard` pays the Sienna price of its fuel. Where the network holds the bus of the
fuel, that price counts the fuel twice: once in the plant, and once in the generator that
supplies the bus. So a `ThermalStandard` whose `generator` record states `fuel_buses` becomes a
PyPSA `Link` from that bus. The sub-step `sienna_to_pypsa_map_plant_links` of
`sienna_to_pypsa_map_components` does it. It runs after the sub-step
`sienna_to_pypsa_map_fuels`, which adds the buses of the fuels to the network.

These reasons keep a plant with `fuel_buses` a `Generator` that pays the Sienna price of its
fuel:

- the network does not hold a bus that `fuel_buses` or `output_buses` names;
- a fuel ratio of `fuel_buses` is not above 0;
- `fuel_buses` names more than three buses;
- the further fuels of `fuel_buses` and the fuels of `output_buses` need more ports than
  `bus2` and `bus3`;
- the network may build the plant, because it is extendable;
- its marginal cost changes from hour to hour;
- its record states an annual energy bound.

`decisions.md` records `extensions.fuel_buses` of each such plant as `NOT_MAPPED`, with the
reason. Each reason gets one warning that names three plants.


| `Link` field | From |
| --- | --- |
| `bus0` | The bus of the largest fuel of `fuel_buses` |
| `bus1` | The bus of the generator |
| `p_nom` | `base_power` × the MWh of that fuel for each MWh of electricity |
| `efficiency` | 1 / the MWh of that fuel for each MWh of electricity |
| `marginal_cost` | `own_marginal_cost` / the MWh of that fuel for each MWh of electricity, as a link prices the power at `bus0` |
| `fom_cost` | `fom_charge_per_mw_year` × the efficiency, where the snapshots count for one whole year. Refer to [Yearly fixed charges](#yearly-fixed-charges). |
| `bus2`, `efficiency2`, `bus3`, `efficiency3` | Each further fuel, with −(its MWh / the MWh of the largest fuel). Then each fuel of `output_buses`, with +(its MWh / the MWh of the largest fuel). |
| `p_min_pu`, `p_max_pu`, `carrier`, `committable`, `start_up_cost`, `shut_down_cost`, `min_up_time`, `min_down_time`, `up_time_before`, `ramp_limit_up`, `ramp_limit_down` | The value of the generator, per unit of the link |

`decisions.md` gives a row for each column that moves from the generator to the link, and for
each further bus and its efficiency. A column of the generator that the link does not hold
(`p_nom_min`, `p_nom_max`, `overnight_cost`, `discount_rate`, `lifetime`, `build_year`) gets a
`NOT_MAPPED` row where it states a value.

The `p_max_pu` time series of the generator moves to the link. The record travels on whole,
and `pypsa-to-results` counts the emissions of the plant with `own_emission_rates_t_per_mwh`,
as the generator of the fuel emits for the fuel.

A PyPSA `Link` has no `e_sum_min` or `e_sum_max`. So a plant whose record states an annual
energy bound stays a `Generator`. It keeps the Sienna price and the emission rate of its fuel,
and it does not draw the fuel from its bus. A plant whose record states no `fuel_buses` also
stays a `Generator`.

## Snapshot weightings

A system over representative periods states each hour of a period once. The
`representative_period` records of the sidecar say how many times each period occurs in the
year. The translator writes this as the PyPSA snapshot weightings:

| PyPSA weighting | A snapshot that a period holds | A snapshot that no period holds |
| --- | --- | --- |
| `objective` | `weight` × the snapshot length in h | The snapshot length in h |
| `generators` | `weight` × the snapshot length in h | The snapshot length in h |
| `stores` | The snapshot length in h | The snapshot length in h |

A store counts each snapshot once, because its level changes from one snapshot to the next.

The rules of [sienna-to-results](../results-format.md#annual-variables) choose the periods.
A record that states no `first_timestamp`, `hours` or `weight`, or a value that is not
correct, is left out. A period that holds a snapshot of an earlier period is left out. The
report gives a row for each period that the translator leaves out, and the log names them.
The report and the log also name each run of snapshots that no period holds.

A system with no `representative_period` record keeps PyPSA's own weighting of 1 for each
snapshot. The records travel on whole to the PyPSA sidecar.

## Annual energy bounds

A `generator` record can state `e_sum_min` and `e_sum_max` in MWh for each year in scope, keyed
by the year. PyPSA states one bound over all the snapshots, which it weights by the
`generators` snapshot weighting. The translator writes the value of the year of the
snapshots when both conditions hold:

- Every snapshot falls in one calendar year.
- The `generators` weightings add up to that whole year: from 8,751 h to 8,793 h. The range
  holds a year of 365 days or of 366 days, and a rounding of 0.1%.

Where the snapshots count for less than a year, the translator writes no bound, because a
bound for a year would ask a part of the year for the energy of all of it. The report gives
a `NOT_MAPPED` row for each bound, and the log names them. A record that states no value for
the year of the snapshots gets the same report.

Where the system holds no series, the network has no snapshots, and the translator writes no
bound. The report gives a `NOT_MAPPED` row for each bound, and the log names them. The step
`sienna_to_pypsa_map_energy_limits` writes the bounds. `sienna-to-results` reuses
`sienna_to_pypsa_map_components` and not this step, as it writes no network.

For a generator of the network, both fields travel on, with every year, to the PyPSA sidecar.

## Yearly fixed charges

A `generator`, a `storage` or a `conversion` record can state `fom_charge_per_mw_year`, the
fixed charge of a year in $/MW. PyPSA 1.4 adds `fom_cost` once to the build cost of the whole
horizon: `overnight_cost` × the annuity × the years that the snapshots count for, + `fom_cost`.
The two agree only for one year, so the translator writes the charge to `fom_cost` only where
the snapshots count for one whole year, as [Annual energy bounds](#annual-energy-bounds) states
it.

A plant that becomes a `Link` rates its capacity in MW of its fuel. So the `fom_cost` of a plant
`Link` is the yearly charge of its `generator` record × the efficiency of the `Link`.

Elsewhere the translator writes no `fom_cost`. The report gives a `NOT_MAPPED` row for each
charge, and the log names them. The step `sienna_to_pypsa_map_fixed_charges` writes the
charges. A `controllable_line` record keeps its charge in the sidecar only, because a two-way
line that splits gives one record two links. The charge also travels on to the PyPSA sidecar.

## Time series

Sienna holds a time series as a row of `time_series_associations` in the system JSON and
its values in the time-series sidecar. The translator reads five series and leaves every other one.

| Sienna owner and series | PyPSA target | Each value is multiplied by |
| --- | --- | --- |
| `PowerLoad` `max_active_power` | `loads.p_set` | The static `max_active_power` of the load, in MW |
| `RenewableDispatch` `max_active_power` | `generators.p_max_pu` | `rating` ÷ `base_power` |
| `RenewableNonDispatch` `max_active_power` | `generators.p_max_pu` | `rating` ÷ `base_power` |
| `ThermalStandard` `max_active_power` | `generators.p_max_pu` | `active_power_limits.max` ÷ `base_power` |
| `HydroDispatch` `hydro_budget` | `storage_units.inflow` | `base_power` |
| `HydroTurbine` `hydro_budget` | `storage_units.inflow` | `base_power` ÷ `efficiency` |

A companion parquet beside `extensions.json` can hold a series too:

| Companion and column | PyPSA target | Each value is multiplied by |
| --- | --- | --- |
| `generators.parquet` `marginal_cost` | `generators.marginal_cost` | 1 |
| `storage.parquet` `inflow_mw` | `storage_units.inflow` | 1 |
| `storage.parquet` `rating_pu` | `storage_units.p_max_pu` | 1 |
| `controllable_lines.parquet` `p_max_pu` | `links.p_max_pu` | The static `p_max_pu` of the link |

The snapshots of the network come from the first profile that reaches it: the start time,
the resolution and the length of that profile.

**Every profile must cover the same snapshots.** The translator counts the values of each
profile. A profile whose count differs from the snapshot window does not go into the
network, and the component keeps its static value instead. The report records each such
profile, and the log warning names at most three profiles for each length that it found.

This direction writes at most one profile for each field of each component, because a
component has one Sienna type and each type gives one series.

## The extensions sidecar

`extensions.json` carries the fields that SiennaSchemas has no home for. The document is keyed
by kind, and each record names the component it belongs to.

**Each field of a record becomes a PyPSA attribute, travels on, or both.** A field that a
table of this document names becomes that PyPSA attribute. Each other field that a record
states goes, unchanged, to the `extensions.json` that the pipeline writes beside the
network. The report gives one row for each field that travels on, with the rule
`relayed unchanged to extensions.json, as PyPSA has no attribute for it`. The row of
`fuel_buses`, of `output_buses` and of `own_marginal_cost` says that the plant becomes a PyPSA
`Link` that also maps the field, where the network holds the bus of each fuel of the plant.

These rules apply to a record that a step reads. A step of the fuels reads a `generator` or a
`load` record only when the network holds its bus, and no other component holds its name. A
record that no step reads does not travel on. The report gives it a `NOT_MAPPED` row, with the
note that no mapping reads it.

These fields become PyPSA attributes. `overnight_cost_per_mw` becomes one only if the record
also states a `discount_rate` and a `lifetime_years`:

| Kind | Fields |
| --- | --- |
| `bus` | `carrier`; `location` too, for a bus of a fuel |
| `generator`, for a thermal type | `carrier`, `committable`, `efficiency`, `p_nom_extendable`, `p_nom_min`, `p_nom_max`, `overnight_cost_per_mw`, `discount_rate`, `lifetime_years`, `build_year`, `marginal_cost_series` |
| `generator`, for a renewable type | The same fields, other than `committable` and `efficiency` |
| `generator`, for both | `e_sum_min` and `e_sum_max` apply as [Annual energy bounds](#annual-energy-bounds) gives, and also travel on |
| `load` | `carrier`, `type`, `sign`; `bus`, `p_set` and `p_set_series` too, for a load of a fuel |
| `generator`, for a generator of a fuel | `bus`, `carrier`, `p_nom`, `p_nom_extendable`, `p_nom_max`, `marginal_cost`, `p_max_pu` |
| `line` | `carrier`, `length`, `num_parallel`, `s_nom_extendable`, `s_max_pu`, `rating_series` |
| `controllable_line` | `carrier`, `marginal_cost`, `p_nom_extendable`, `p_max_pu`, `p_min_pu`, `p_max_pu_series` |
| `storage`, for an `EnergyReservoirStorage` | `carrier`, `p_nom_extendable`, `p_nom_min`, `p_nom_max`, `overnight_cost_per_mw`, `discount_rate`, `lifetime_years`, `build_year`, `inflow_mw`, `inflow_series`, `rating_series`, `cyclic_state_of_charge_per_period` |
| `storage`, for a `HydroDispatch` | `max_hours`, `state_of_charge_initial`, `inflow_mw`, `inflow_series`, `rating_series` |
| `conversion` | `bus0`, `bus1`, `bus2`, `efficiency2`, `bus3`, `efficiency3`, `carrier`, `p_nom`, `p_nom_extendable`, `p_nom_max`, `efficiency`, `marginal_cost`, `p_max_pu`, for a record that becomes a link. Refer to [Conversion records → `Link`](#conversion-records--link). |
| `representative_period` | `weight`, `first_timestamp` and `hours` give the [snapshot weightings](#snapshot-weightings), and the whole record also travels on |
| `carrier` | `co2_emissions`. Refer to [The carriers table](#the-carriers-table). |

### Overnight cost

PyPSA refuses a network in which a component states `overnight_cost` and no
`discount_rate`, because it cannot annualise the cost. PyPSA annualises the cost over the
`lifetime`, and the translator does not supply a lifetime that the record does not state. So
if a `generator` or a `storage` record states `overnight_cost_per_mw` and no `discount_rate`
or no `lifetime_years`, these things occur:

1. The network leaves out `overnight_cost` of the component.
2. The field travels on to `extensions.json`.
3. The report gives a `NOT_MAPPED` row for the field. The note names the field that is absent.
4. The log gives one warning, which names three components and counts the rest.

Examples of fields that travel on: the emission rates, the operating modes, the growth
limits, the fixed cost and the unit size of a technology, and the price of lost load of a
bus.

These kinds travel on whole: `reserve`, `constraint`, `network`, `representative_period` and
`technology`. PyPSA has no reserve component, and a PyPSA `GlobalConstraint` cannot hold a
constraint record. A `primary_energy` constraint of PyPSA weights the `co2_emissions` of a
carrier for each MWh of fuel, and a record states the emission rate of each generator for
each MWh of electricity.

A record that names a companion parquet travels on with the parquet.

**A record that no mapping reads is dropped, and the report says so.** The run lists each
unread record as `NOT_MAPPED` at the end of the last step.

**A field that a mapping reads a record for, but neither maps nor relays, is dropped, and the
report says so.** The run lists each such field as `NOT_MAPPED`, and the log names at most
three. The steps of this pipeline relay every field that they do not map, so this report
finds a fault in a step, for example in a project plugin.

## Round-trip asymmetries

Many Sienna systems come from the opposite translation. Each item below is a value that does
not come back the same. Each one is a known limit of the two formats, not a fault in your
model.

**The line voltage angle limits.** SiennaSchemas has no infinite bound, so a PyPSA line
whose `v_ang_min` and `v_ang_max` were unset goes out as ±π/2 radians. It comes back as an
explicit ±90°. A line with a finite angle limit comes back exactly. The translator cannot
tell the ±90° stand-in for "unbounded" apart from a real ±90° limit, and treating one value
as a sentinel would corrupt a line that really is limited to 90°.

**The prior on-time of a thermal generator.** The opposite direction writes
`time_at_status = 10000.0` where `up_time_before` was unset. The translator reads that
number back as `up_time_before = 0`. A real prior on-time of exactly 10000 hours, which is
417 days, is not distinguishable from the sentinel. Any other value comes back exactly.

**The storage behaviour of a `HydroDispatch`.** `max_hours`, `efficiency_store`,
`efficiency_dispatch`, `state_of_charge_initial`, `cyclic_state_of_charge` and
`p_nom_extendable` have no `HydroDispatch` field. A PyPSA storage unit with six hours of
storage and 90% efficiency comes back as a one-hour unit with 100% efficiency. The report
gives a row for each of the six. A `HydroTurbine` keeps its `efficiency` as
`efficiency_dispatch`, but its `efficiency_store` is always `1.0`.

**The carriers that share a prime mover.** Several PyPSA carriers map to one Sienna pair.
`coal` and `lignite` are both `ST` and `COAL`. `offwind-ac` and `offwind-dc` are both `WS`.
Where the sidecar holds the original carrier, it comes back exactly. Without the sidecar,
each of them comes back as the one carrier that [the table](#carriers) gives.

**The rating share of a line.** The opposite direction folds `s_max_pu` into the Sienna
`rating`. A line with an `s_max_pu` of 0.7 comes back with an `s_nom` that is 30% lower, and
with `s_max_pu` at PyPSA's default of 1.0.

**The build limits of an extendable component.** The opposite direction writes the capacity
of a solved network into `base_power`. The sidecar restores `p_nom_extendable`, and that
capacity comes back as both `p_nom` and `p_nom_min`, because PyPSA ignores the `p_nom` of an
extendable component. The `p_nom_max` is gone, so the component may build without limit.

**The hydro inflow.** The opposite direction divides the inflow by the dispatch efficiency.
This translator multiplies by `base_power` and assumes an efficiency of 1.0. Thus the inflow
comes back multiplied by the original `efficiency_dispatch`. A hydro unit with an efficiency
of 0.9 comes back with 90% of its inflow.

**The `max_active_power` series of a `HydroDispatch`.** The opposite direction always writes
one. This translator reads `hydro_budget` instead, and it does not read this series. The
values stay in the time-series sidecar, and the report says nothing about them.

**The charge cost of a storage unit.** PyPSA has one `marginal_cost`, and Sienna has a
charge cost and a discharge cost. The translator reads the discharge cost, and the charge
cost does not reach the network. No report row records it.

**A line that loses energy or costs money and flows both ways.** The translator writes it as
two one-way links. Refer to [`TwoTerminalGenericHVDCLine` → `Link`](#twoterminalgenerichvdcline--link).
A PyPSA network that goes out to Sienna and comes back therefore comes back with two links in
place of one. The reverse link loses and pays as the forward link does. A Sienna system from
OSeMOSYS states the loss of the flow back in the `operating_modes` of the `controllable_line`
record, and that record travels on to the PyPSA sidecar.

**The cyclic state of charge.** Sienna has no cyclic flag, so the opposite direction states
the state as a large `energy_shortage_cost`. This translator reads any
`energy_shortage_cost` above zero as cyclic. A system that did not come from PyPSA can
therefore get a cyclic storage unit that its author did not intend.

## Not translated

The translator reads each field the tables above name, and it leaves every other field on
the component. It writes no report row for a field it leaves, so `decisions.md` does not
name one.

| Sienna | Effect |
| --- | --- |
| `ACBus.number`, `.angle`, `.magnitude`, `.voltage_limits` | The bus keeps PyPSA's own defaults for the voltage state. |
| `ACBus.available` | Every bus goes into the network. A bus stays there even where your system marks it unavailable. |
| `PowerLoad.available`, `.active_power`, `.reactive_power`, `.base_power`, `.max_reactive_power`, `.conformity` | This pipeline holds no reactive demand on a load. |
| `operation_cost.vom_cost` and `operation_cost.fixed` on a generator | Only the proportional term of the variable cost reaches `marginal_cost`. |
| The `constant_term` and the `input_at_zero` of any cost curve | PyPSA holds one linear cost. The other terms of the curve are lost. |
| `EnergyReservoirStorage.rating` and `.storage_target` | Nothing applies the storage target. |
| `EnergyReservoirStorage` `operation_cost.charge_variable_cost` and `.energy_surplus_cost` | The charge cost is lost. Refer to [Round-trip asymmetries](#round-trip-asymmetries). |
| `Line.rating_b` and `.rating_c` | Nothing applies the emergency ratings. The dispatch can use the normal rating only. |
| Everything a `MonitoredLine` adds to a `Line` | A `MonitoredLine` translates as an ordinary line. |
| Both reactive power limits of a `TwoTerminalGenericHVDCLine` | A PyPSA link has no reactive power limit. The ratings and `operational_flow_limit` give the link's bounds. Refer to [`TwoTerminalGenericHVDCLine` → `Link`](#twoterminalgenerichvdcline--link). |
| Every result field, such as `active_power_flow` | These are outputs of a solve, not model data. |

### Parts that the report names

PyPSA cannot hold the parts below. The translator leaves each one out. It writes one
`decisions.md` row for each, and one warning for each type. The warning names three.

| Sienna | Row kind | Effect |
| --- | --- | --- |
| A component of a type that no table above reads, such as `LoadZone`, `OnlineReserve` or `OfflineReserve` | `COMPONENT_SKIPPED` | The component is lost. The `load_zone` of each bus is lost with its `LoadZone`, and the `Area` still goes to the bus `location`. A reserve record in the sidecar travels on to the PyPSA sidecar. |
| `HydroReservoir` | `COMPONENT_SKIPPED`, and `NOT_MAPPED` for `storage_level_limits`, `initial_level`, `inflow`, `outflow` and each series it owns | A hydro `StorageUnit` reads its reservoir from the `storage` record of the sidecar only. With no sidecar, it takes the PyPSA defaults. |
| A row of `service_associations` | `NOT_MAPPED`, against the component that contributes | The contribution to the service is lost. |
| A supplemental attribute, such as a `GeometricDistributionForcedOutage` | `NOT_MAPPED`, against the component it describes | The attribute is lost. |

## What the report tells you

`decisions.md` gives one row for each field the translator writes. Three kinds of row
appear.

| Kind | Meaning |
| --- | --- |
| `VALUE_DERIVED` | The translator wrote the value from your data. The row gives the formula. A field of the sidecar that travels on to the PyPSA sidecar gets this kind too. |
| `TRANSLATOR_DEFAULT_APPLIED` | Sienna held no such value. The row gives the default and says why. |
| `NOT_MAPPED` | The value did not reach the network. This covers a profile that does not fit the snapshot window, an annual energy bound that does not apply, a sidecar record that no mapping read, a sidecar field that no mapping maps or relays, and the parts that [Parts that the report names](#parts-that-the-report-names) lists. |

`COMPONENT_SKIPPED` appears for a representative period that cannot weight its snapshots,
and for each component that [Parts that the report names](#parts-that-the-report-names)
lists. A value that the translator cannot use stops the run instead.
[Across all components](#across-all-components) names each such value.
