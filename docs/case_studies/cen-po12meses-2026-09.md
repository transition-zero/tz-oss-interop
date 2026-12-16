# CEN 12-month operation programme, September 2026

## The model

The Coordinador Eléctrico Nacional (CEN) is the system operator of Chile. Each month, CEN
publishes the PLEXOS model of its operation programme. The programme covers the next 12
months of the Sistema Eléctrico Nacional (SEN), the national grid of Chile.

This page uses the programme of September 2026. It covers September 2026 to August 2027.

The model is a large hydro-thermal system:

| PLEXOS class | Objects |
| --- | --- |
| `Generator` | 1,994 |
| `Constraint` | 509 |
| `Load` | 420 |
| `Line` | 340 |
| `Node` | 241 |
| `Waterway` | 206 |
| `Storage` | 161 |
| `Battery` | 144 |
| `Company` | 143 |
| `Timeslice` | 101 |
| `Decision Variable` | 46 |
| `Zone` | 16 |
| `Reserve` | 13 |
| `Region` | 2 |

The XML file holds nine `Model` objects. This page translates `MT_base4s`. Its horizon,
`RP-56w`, starts on 2026-09-01 and runs 56 weeks, which is the period of the programme.

Do not translate `PRGMEN_Base` for this period. Its horizon, `Coordinador_mensual`, starts on
2023-05-01, and the data files start on 2026-09-01.

**What is left out is what Sienna has no home for.** Every class and property below that the
system does not hold is a thing that no SiennaSchemas 0.2 type or field can hold. Refer to
[What Sienna has no home for](#what-sienna-has-no-home-for).

## Get the input

CEN publishes the model on the page
[Programación Mensual 2026](https://www.coordinador.cl/operacion/documentos/estudios-de-la-programacion-de-la-operacion/programacion-mensual/2026-programacion-mensual/).
The page and the archive both answer `curl`. Each month has its own archive, and the page
gives the link of each one.

1. Download `PLEXOS202609_mensual.zip`, the PLEXOS archive of September 2026:
   ```bash
   curl -L -o PLEXOS202609_mensual.zip \
     https://www.coordinador.cl/wp-content/uploads/2026/10/PLEXOS202609_mensual.zip
   ```
2. Extract `Datos_Men202609.zip` from that archive.
3. Extract all of `Datos_Men202609.zip` into `case_study_inputs/cen-po12meses-2026-09/`.
4. You do not need `Res_Men202609.zip`. It holds the PLEXOS solution, and the translator does not read it.

| | |
| --- | --- |
| File | `DBSEN_202609_PO12meses.xml`, and its data files |
| SHA-256 of the XML file | `cd07bc76ce8061c1c22b986b85e8d82c730a6d8119c0c47d3287345a7b8939cc` |
| SHA-256 of `PLEXOS202609_mensual.zip` | `1cb87f921037edfa96bc9555b3f6cacb22a74a7ad8aaf506ac7d2226ce27836e` |
| SHA-256 of `Datos_Men202609.zip` | `ee5f3a4f2b599ad5ee3a0a7e7cdf400ae78c046cb73c0bbed2bb9d48540a4166` |
| Download size | 886 MB for `PLEXOS202609_mensual.zip` |
| Size on disk | 29 MB for the XML file, and 58 MB with the data files |
| Put it in | `case_study_inputs/cen-po12meses-2026-09/` |

The same page also holds `po12meses_sep26.zip`. That archive holds the CEN report and a
spreadsheet, and no PLEXOS model.

The XML file looks for its data files beside it, and for four of them in a `Params/` folder.
Keep the layout of the archive.

To make sure that you have the correct XML file, do this command:

```bash
shasum -a 256 case_study_inputs/cen-po12meses-2026-09/DBSEN_202609_PO12meses.xml
```

## The carrier mappings file

This model states no `Fuel` object. Each thermal unit states its own `Fuel Price` and
`Heat Rate`. So every generator takes its Sienna type from its PLEXOS category.
[The mapping document](../translation_mappings/translation-from-plexos-to-sienna.md#the-carrier-mappings-file)
states the shape of a row.

The model states 17 generator categories. The file below gives one row to each of them.
Copy it into `inputs/plexos_user_mappings.yaml`.

```yaml
carriers:
  - plexos_concept: category
    plexos_name: Solar PV Farms
    sienna_component_type: RenewableDispatch
    sienna_prime_mover_type: PVe
  - plexos_concept: category
    plexos_name: Solar CSP Farms
    sienna_component_type: RenewableDispatch
    sienna_prime_mover_type: CP
  - plexos_concept: category
    plexos_name: Wind Farms
    sienna_component_type: RenewableDispatch
    sienna_prime_mover_type: WT
  - plexos_concept: category
    plexos_name: Hydro Gen Run-of-River
    sienna_component_type: RenewableDispatch
    sienna_prime_mover_type: HY
  - plexos_concept: category
    plexos_name: Hydro Gen Impoundment
    sienna_component_type: RenewableDispatch
    sienna_prime_mover_type: HY
  - plexos_concept: category
    plexos_name: Hydro Gen Others
    sienna_component_type: RenewableDispatch
    sienna_prime_mover_type: HY
  - plexos_concept: category
    plexos_name: Thermal Gen GNL
    sienna_component_type: ThermalStandard
    sienna_fuel_type: NATURAL_GAS
    sienna_prime_mover_type: CC
  - plexos_concept: category
    plexos_name: Thermal Gen Gas
    sienna_component_type: ThermalStandard
    sienna_fuel_type: NATURAL_GAS
    sienna_prime_mover_type: CC
  - plexos_concept: category
    plexos_name: Thermal Gen Diesel
    sienna_component_type: ThermalStandard
    sienna_fuel_type: DISTILLATE_FUEL_OIL
    sienna_prime_mover_type: IC
  - plexos_concept: category
    plexos_name: Thermal Gen Fuel Oil
    sienna_component_type: ThermalStandard
    sienna_fuel_type: RESIDUAL_FUEL_OIL
    sienna_prime_mover_type: ST
  - plexos_concept: category
    plexos_name: Thermal Gen Coal
    sienna_component_type: ThermalStandard
    sienna_fuel_type: COAL
    sienna_prime_mover_type: ST
  - plexos_concept: category
    plexos_name: Thermal Gen Biomass
    sienna_component_type: ThermalStandard
    sienna_fuel_type: OTHER_BIOMASS_SOLIDS
    sienna_prime_mover_type: ST
  - plexos_concept: category
    plexos_name: Thermal Gen Biogas
    sienna_component_type: ThermalStandard
    sienna_fuel_type: OTHER_BIOMASS_GAS
    sienna_prime_mover_type: IC
  - plexos_concept: category
    plexos_name: Thermal Gen GLP
    sienna_component_type: ThermalStandard
    sienna_fuel_type: PROPANE
    sienna_prime_mover_type: IC
  - plexos_concept: category
    plexos_name: Thermal Gen X
    sienna_component_type: ThermalStandard
    sienna_fuel_type: OTHER
    sienna_prime_mover_type: OT
  - plexos_concept: category
    plexos_name: Thermal Gen Others
    sienna_component_type: ThermalStandard
    sienna_fuel_type: OTHER
    sienna_prime_mover_type: OT
  - plexos_concept: category
    plexos_name: Geothermal Gen
    sienna_component_type: ThermalStandard
    sienna_fuel_type: GEOTHERMAL
    sienna_prime_mover_type: BT
```

These rows are a first choice for this page. CEN did not check them.


## Translate

The command of tz-oss-interop is `interop`. Do this command in a project that `interop init`
made. Replace `<repository>` with the path of your tz-oss-interop clone.

The bare command `interop` needs the uv tool install in the README. If you use `uv sync`
only, put `uv run` before `interop`.

```bash
interop headless_cli --pipeline plexos-to-sienna \
  --override 'source.path=<repository>/case_study_inputs/cen-po12meses-2026-09/DBSEN_202609_PO12meses.xml' \
  --override 'source.model=MT_base4s' \
  --override 'sink[0].output_system_json_file_path=outputs/system.json' \
  --user-mappings-path inputs/plexos_user_mappings.yaml
```

Give no `source.horizon_year`. Then the window is the whole horizon, from 2026-09-01, and
each dated value is the one in force on that day.

To see the warnings on the console, set `INTEROP_LOG_LEVEL=INFO`.

The run takes about 5 minutes. It writes `outputs/system.json`, the time series store,
`outputs/extensions.json`, `outputs/storage.parquet` and `decisions.md`, 44 MB in all.

## What the translation writes

| What the model states | What the Sienna system holds |
| --- | --- |
| 241 `Node` objects | 241 `ACBus` |
| 2 `Region` objects | 2 `Area` |
| 16 `Zone` objects | 16 `LoadZone`, which each bus names |
| 340 `Line` objects | 272 `Line`, 1 `TwoTerminalGenericHVDCLine`, and 67 `TwoWindingTransformer` with a `TransformerCircuit` each. 272 lines and all 67 circuits state a reactance, and one line states a reactance of zero, so it takes the transport path. |
| 420 `Load` objects | 420 `PowerLoad`, with a peak of 14,093 MW in all |
| 766 thermal `Generator` objects | 766 `ThermalStandard` |
| 1,170 solar, wind and hydro `Generator` objects with no head `Storage` | 1,169 `RenewableDispatch`. One unit states a capacity of 0 MW. |
| 58 hydro `Generator` objects with a head `Storage` | 58 `HydroTurbine`, 5,636 MW in all |
| 161 `Storage` objects | 67 `HydroReservoir`. The other 94 are below. |
| 206 `Waterway` objects | The routes between the reservoirs, as `upstream_reservoirs` |
| 144 `Battery` objects | 144 `EnergyReservoirStorage` |
| 13 `Reserve` objects | 7 `OnlineReserve`, with 3,633 service associations. All 13 reach `extensions.json`. |
| The data files | 1,844 time series |

The numbers come from tz-oss-interop with pull request #220, and Polars 2.0.0. The `Reserve` row is the count of the system that the run of this branch wrote, which the section below reads too.

### The PLEXOS rules that the translation applies

The translator applies the rules below. Each one is a general rule of PLEXOS, and not a rule
of this model.

| The rule | What it gave this model |
| --- | --- |
| A data file header reads without letter case. | The files headed `NAME`, `YEAR` and `VALUE` stage. |
| A file headed `Name`, `Year`, `Month`, `Day` and `Value` gives dated property values. | Every capacity, rating, cost, heat rate and line impedance |
| A chronology step type of 3 is a week. | The snapshots of the horizon |
| A value by pattern expands onto the snapshots, with the whole PLEXOS timeslice grammar. | The demand and the rating factors |
| A `Load` object becomes a `PowerLoad` on the bus of its node. | The 420 loads |
| A `Variable` that a property row names escalates the row's data file values. | The demand growth factors of `Load_Escalator.csv` |
| A data file row matches its object without letter case, and by the `Variable` it reads through. | The rows of `Var_StoInitialVolume.csv`, and four lines such as `Ohiggins220_Farellon220` |
| A membership property's row is named after both of its objects, in either order. | The reserve response limits and the constraint coefficients |
| A generator that states `Units Out` takes its outage from `Units Out` alone. | 102 thermal units that the old rule gave a ceiling of 0 |
| A thermal unit that draws on a `Storage` stays thermal, and the `Storage` is a fuel store. | 506 gas units that were turbines before |
| A unit pumps only when it states a `Pump Load` above 0 MW. A unit with a head and a tail `Storage` and no `Pump Load` is a turbine. | The model states no `Pump Load`, so its 41 units with a head and a tail are turbines. |
| A data file that states one object twice for the same date gives the first row in the file, with a warning. | `Var_GenRatingRoR.csv` states `SAN_ANDRES` twice for the first four weeks. The unit takes 3.79, 4.15, 3.85 and 3.65 MW, and each run gives the same series. |
| A unit written `m³` is the same unit as `m3`. | The `Efficiency Incr` of the 58 turbines, in `MW/m³/s`, gives their `conversion_factor`. |
| Every `Storage` of a cascade is a reservoir. | 67 reservoirs, joined by their turbines and routes |
| A `Line` that states an impedance, and whose two `Node` objects each state a `Voltage` and state a different one, steps voltage, so it becomes a `TwoWindingTransformer` and its `TransformerCircuit`. A `Line` that states no impedance becomes a `TwoTerminalGenericHVDCLine`, whatever the two voltages are. | 67 of the 340 lines. 21 step 220/110 kV, 12 step 500/220 kV, and the other 34 step one of 14 further pairs. One of the 340 lines states a reactance of zero, so it becomes a `TwoTerminalGenericHVDCLine` and moves power on its rating of 1,200 MW alone. Five nodes state no `Voltage`, so their bus takes the default of 1 kV, and the 12 lines that end on one of those nodes stay `Line`. |

### No forced outage in `MT_base4s`

The model states its `Forced Outage Rate` and `Mean Time to Repair` only in the scenarios
`ForcedOutage` and `ForcedOutageGN`. `MT_base4s` reads neither, so the system holds no
`GeometricDistributionForcedOutage`. The `RP_base4s` models read them.

---

## Write the Sienna system back as an OSeMOSYS model

The `sienna-to-osemosys-csv` pipeline reads a Sienna system and its `extensions.json` sidecar
and writes an otoole CSV model. This section writes the system of [Translate](#translate) back,
reads the written model with `stage_osemosys_csv`, and gives the counts of what the written
model holds.

We did the runs of this section on 2026-12-16, on the branch `feature/plexos-line-fidelity` of
tz-oss-interop. Get the input as [Get the input](#get-the-input) says, and write the mappings
file as [The carrier mappings file](#the-carrier-mappings-file) says.

> [!WARNING]
> The written model does not solve. Each bus of this system is one OSeMOSYS region of its own,
> so the leg leaves every line out, and 28 of the 140 regions that hold a demand hold no
> technology that supplies electricity.
> [What reaches no row](#what-reaches-no-row) states it.

### Write the model

Do these two commands in order. The first one writes the Sienna system, and the second one
writes the OSeMOSYS model from it:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline plexos-to-sienna \
  --override 'source.path=<repository>/case_study_inputs/cen-po12meses-2026-09/DBSEN_202609_PO12meses.xml' \
  --override 'source.model=MT_base4s' \
  --override 'sink[0].output_system_json_file_path=outputs/system.json' \
  --user-mappings-path inputs/plexos_user_mappings.yaml
```

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline sienna-to-osemosys-csv \
  --override 'source.system_json_path=outputs/system.json' \
  --override 'source.time_series_h5_path=outputs/system_time_series_storage.h5' \
  --override 'source.extensions_json_path=outputs/extensions.json' \
  --override 'sink[0].output_config_path=outputs/round_trip/model/config.yaml' \
  --override 'sink[0].output_csv_dir=outputs/round_trip/model/csv' \
  --override 'sink[0].output_mappings_path=outputs/round_trip/osemosys_mappings.yaml' \
  --override 'sink[0].wants_every_parameter=true'
```

`wants_every_parameter` asks the sink for every parameter of the canonical schema, which is 82,
and not for the 54 of OSeMOSYS v1.0.1 alone. The second run writes 95 CSV files, the otoole
configuration and the mappings file. The CSV files are 317 MB, and 31 of the 95 files hold a
row. The sink writes a file for every parameter that the configuration declares, so a parameter
with no row gets a file of its header alone.

The run writes the warnings of the console to `decisions.md` as well, with one event for each
component and each field that reaches no row. [What reaches no row](#what-reaches-no-row)
gives all of them.

The validator `sienna_fuel_supply` runs before the sink and reports 28 fuels that nothing
supplies.
`validation-report.md` holds one row for each of the 28 fuels. Each bus of this model states no
fuel in its name, so each bus is one OSeMOSYS region, and every line of the model joins two
regions. The leg writes no technology for such a line, so 28 of the 140 regions that hold a
demand hold nothing that supplies electricity. An OSeMOSYS solve of the written model is
infeasible, and the 28 names say where to add a producer.
[The validator of the Sienna pipeline](../translation_mappings/translation-from-sienna-to-osemosys.md#the-validator-of-the-sienna-pipeline)
states the rule.

The series covers 9,408 hours from 1 September 2026, which is 392 days and not a year. Each invented timeslice takes an equal share of a whole year, so the
written model states those 392 days as one year.

### How faithful the written model is

Each row of the table is one measurement of the Sienna system, and the same measurement of the
model that the leg wrote from it. The written model states capacity in MW, energy in MWh, cost in
USD and emissions in t, so each pair of values compares directly.

| What we measured | Sienna system | Written model | Difference |
| --- | --- | --- | --- |
| Generators | 1,993 | 1,993 | none |
| Storages | 144 | 144 | none |
| Nameplate capacity of the generators | 153,293.6 MW | 153,293.6 MW | none |
| Energy of the storages | 1,446,772.9 MWh | 1,446,772.9 MWh | none |
| Discharge rating of the storages | 24,766.2 MW | 24,842.7 MW | 0.31% more, by the rule below |
| Demand of each of the 4,704 hours | the series | the demand profile | the largest difference of one hour is 0.000000 MW |
| Demand of the highest hour | 11,349.1 MW | 11,349.1 MW | none |
| Demand of every hour added up | 43,832.6 GWh | 43,832.6 GWh | none |
| Rating of the lines | 272 lines and one HVDC line, 156,208 MW in all | none | each line joins two regions |

Three rules explain each difference:

- **The capacity of a technology is the nameplate of the component, and `CapacityFactor` holds the
  derating.** Every generator of this model states a rating equal to its nameplate.
- **A storage technology states more or less than the rating of its storage.** OSeMOSYS measures
  the activity of a discharging technology on the storage side, so its capacity must cover the
  loss of the discharge, and the capacity of a charging technology is the rating times the charge
  efficiency. The storage `BAT_ALFALFAL_VR1` has a rating of 10 MW and a discharge efficiency of
  0.99295, so `BAT_ALFALFAL_VR1_discharge` states 10.071 MW and `BAT_ALFALFAL_VR1_charge` states
  9.930 MW.
- **A line between two regions reaches no row.** [What reaches no row](#what-reaches-no-row) gives
  that rule and the others.

The demand of one hour of the written model is the demand of the year times the demand profile of
its timeslice, divided by the hours of that timeslice. The leg invented one timeslice for each of
the 4,704 steps of the series, and each timeslice weighs 1.8622 hours, so `SpecifiedAnnualDemand`
states 81,627.1 GWh for the year, which is the demand of the window spread over a whole year.

### What the OSeMOSYS toolchain does with the written model

**otoole reads the written model and writes a GNU MathProg data file from it.**

```
$ otoole convert csv datafile outputs/round_trip/model/csv cen.txt outputs/round_trip/model/config.yaml
```

The configuration declares the 53 core OSeMOSYS parameters that the canonical schema holds, and
the 11 sets that they key by. This model states 4,704 timeslices and 2,281
technologies, so the GNU MathProg model of it needs more memory than the machine of this test
holds. We generated the SEM model and the CAISO model in full instead. [Running the written model
in OSeMOSYS](../translation_mappings/translation-from-sienna-to-osemosys.md#running-the-written-model-in-osemosys)
states every rule of the toolchain that the leg obeys. We did this test on 2026-12-03.

### Solving the written model

This page states no solve of the written model, because the model is too large for one machine.

[Solving the written model](../translation_mappings/translation-from-sienna-to-osemosys.md#solving-the-written-model)
cuts each model to one week of timeslices before it solves it. A cut of this model still holds 241
regions, 2,281 technologies and 168 timeslices. The CAISO model measures the cost of one region,
one technology and one timeslice: it holds 6 regions, 906 technologies and 168 timeslices, and GNU
MathProg generated 3,447,802 rows from it with the fast OSeMOSYS formulation, in 4.0 GB of memory.
At the same cost, a one week cut of this model holds about 348.7 million rows and needs about 402
GB. The machine of this test holds 36 GB.

This model holds 241 regions because each Sienna bus becomes one OSeMOSYS region.
[What reaches no row](#what-reaches-no-row) states that rule. A leg that wrote one region for the
whole system would give a model of the size of the CAISO model. We did this test on 2026-12-03.

### Read the written model again

tz-oss-interop reads the model that it writes. This run proves that, and
[What the OSeMOSYS toolchain does with the written model](#what-the-osemosys-toolchain-does-with-the-written-model)
states what OSeMOSYS does with the same files:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline osemosys-csv-to-canonical \
  --override 'source.config_path=outputs/round_trip/model/config.yaml' \
  --override 'source.csv_dir=outputs/round_trip/model/csv' \
  --override 'sink[0].output_dir=outputs/canonical_out' \
  --user-mappings-path outputs/round_trip/osemosys_mappings.yaml
```

The run gives exit code 0, so every written file answers a canonical parameter, and it shows no
warning.

The annotation table of this read holds one row for each region and each technology of the
model, which is 241 x 2,281 = 549,721 pairs. A parameter of the model names 2,281 of them, one
for each technology in its own region, and each of those takes a kind. The report holds the
2,281 pairs that the model names, and the `decisions.md` of this read is 1.8 MB.

### What the written model holds

| Part of the written model | Count |
| --- | --- |
| Sets with a file | 11 |
| Parameters with a file | 20 |
| Parameter rows | 7,210,695 |
| CSV files | 95 |

These are the members of each set:

| Set | Members | What they are |
| --- | --- | --- |
| `REGION` | 241 | One region for each Sienna bus |
| `FUEL` | 1 | `electricity` |
| `YEAR` | 1 | 2026 |
| `TIMESLICE` | 4,704 | One timeslice for each snapshot of the series, which steps two hours |
| `TECHNOLOGY` | 2,281 | The components below |
| `STORAGE` | 144 | The 144 `EnergyReservoirStorage` components |
| `MODE_OF_OPERATION` | 1 | The one mode that each technology runs |
| `SEASON` | 392 | One season for each day that the invented calendar holds |
| `DAYTYPE` | 1 | The one day type of that calendar |
| `DAILYTIMEBRACKET` | 12 | One bracket for each two-hour step of the day |

A bus name of this model holds no `/`, so the leg reads each of the 241 buses as one region
that balances electricity. The two `Area` components and the 16 `LoadZone` components reach no
set, because OSeMOSYS holds no group of regions that a parameter of this leg names.

The series of this system states a step of two hours and runs 4,704 steps, which is the 56
weeks of the horizon. The invented calendar divides the year equally among the steps and reads
no step length, so each `YearSplit` row states 1 / 4,704 and each timeslice stands for 1.8622
hours of the year.

The 2,281 technologies are the components of the Sienna system, one technology for each:

- 1,993 are the Sienna generators, which are 766 `ThermalStandard`, 1,169 `RenewableDispatch`
  and 58 `HydroTurbine`;
- 288 are the charging technology and the discharging technology of each of the 144 storages.

140 of the 241 regions hold a demand. `CapacityFactor` holds 6,524,448 rows for 1,387
technologies. `VariableCost` holds a cost for 620 technologies.

### What reaches no row

| What the system states | Count | Why it reaches no row |
| --- | --- | --- |
| `Line` | 272, 155,008 MW of rating in all | Each bus is its own region, so each line joins two regions. OSeMOSYS keys a technology by one region, and the trade group reads a route from a `conversion` record alone. The 241 regions therefore trade nothing. |
| `TwoTerminalGenericHVDCLine` | 1, 1,200 MW of rating | The same region rule holds. |
| `TwoWindingTransformer` and `TransformerCircuit` | 67 of each | A transformer joins two buses, so the same region rule holds. The system states no rating for one. |
| A `constraint` record of the sidecar | 441 | The type of the record names no emission limit, no renewable target and no reserve margin |
| `HydroReservoir` | 67 | Each one states `level_data_type` of `USABLE_VOLUME`, and OSeMOSYS states the level of a storage in megawatt hours. The 58 turbines of these reservoirs still reach a technology. |
| `PowerLoad` | 137 of 420 | Each one asks for no energy in any hour of the calendar, so a share of its demand divides by zero |
| An extension record that reaches no mapping | 830 | 420 `load`, 272 `line`, 67 `transformer`, 58 `storage` and 13 `reserve` records. The seven `OnlineReserve` components reach no row for the same reason. |
| A contribution to a reserve | 3,633 | OSeMOSYS holds a reserve as a policy over a region and not as a service that a component contributes to |
| A field of a `generator` record | 6,449 | No mapping maps it and none relays it |
| A field of a `storage` record | 487 | The same cause |
| A field of a `bus` record | 241 | The region and the fuel come from the name of the bus |
| A field of a `controllable_line` record | 2 | The same cause |
| The `base_power` of a generator | 1,993 | No Sienna field states the output_activity_ratio that one unit of the activity of the technology puts out, so the leg writes that ratio as 1 |
| The build cost of a storage | 144 | The `storage` record states no `energy_overnight_cost`, so `CapitalCostStorage` gets no row |
| The life of a storage | 144 | The `storage` record states no `lifetime_years`, so `OperationalLifeStorage` gets no row |
| The emission of a technology | every technology | A `generator` record of a PLEXOS run states no emission rate, so the written model holds no `EMISSION` member and no `EmissionActivityRatio` row |

The sidecar states no `representative_period` record, so the leg writes the day structure of its
own series: 392 seasons, one day type and 12 daily time brackets, with `DaySplit`,
`DaysInDayType`, `Conversionls`, `Conversionld` and `Conversionlh` beside them.

**28 of the 140 regions that hold a demand hold no supply.** A region of this written model
supplies electricity only where a generator or a storage sits on its bus. Every line is out,
so no region draws on another. 44 further regions hold neither a demand nor a supply. An
OSeMOSYS solve of this model is therefore infeasible. The validator `sienna_fuel_supply` names
each of the 28 before the sink writes anything, which [Write the model](#write-the-model)
shows.

`decisions.md` groups every event of the run:

| Group | Events |
| --- | --- |
| Values derived | 8,923 |
| Translator defaults applied | 7,534 |
| Components skipped | 1,008 |
| Fields not mapped | 13,923 |

The 1,008 `COMPONENT_SKIPPED` events are the 441 constraint records, the 273 lines, the 137
loads, the 67 reservoirs, the 67 transformers, the 16 load zones and the 7 reserves. The 13,923
`NOT_MAPPED` events are the 7,179 dropped record fields, the 3,633 reserve contributions, the
1,993 generator ratings, the 288 storage build and life values, and one event for each of the
830 whole records that reach no mapping.

## What Sienna has no home for

Each row below is a thing the model states that no SiennaSchemas 0.2 type or field can hold.
The evidence is the `power-openapi-models` 0.2.0 package. Its `core`, `operations` and
`investments` modules hold 481 distinct field names.

The [gap analysis](../translation_mappings/plexos-to-sienna-gap-analysis.md) gives the
evidence for the rows that it already holds, from three other models.

### The object level

| What the model states | Why Sienna has no home | Seen in this model |
| --- | --- | --- |
| `Constraint` | Refer to [the gap analysis](../translation_mappings/plexos-to-sienna-gap-analysis.md#the-object-level-for-a-dispatch). 441 of them reach `extensions.json`. | 509 objects |
| `Decision Variable` | The same section of the gap analysis | 46 objects |
| `Timeslice` | The same section. The values that a pattern gives against a `Timeslice` do reach the system, as time series. | 101 objects |
| `Company` | The same section | 143 objects |
| The run settings: `Horizon`, `MT Schedule`, `ST Schedule`, `Stochastic` and the others | The same section | 9 `Model` objects |
| A fuel store: a `Storage` that only thermal units draw on, such as a tank of liquefied gas | No type holds a stock of fuel. The fields that name a fuel are `fuel`, `fuel_cost`, `fuel_cost_time_series`, `start_fuel_mmbtu_per_mw` and `startup_fuel_offtake`, and each one is a type or a price. | 83 `Storage` objects |
| A `Storage` that no turbine draws on and no `Waterway` joins to a cascade | A `HydroReservoir` holds water that a turbine or a route uses. This `Storage` takes part in neither. | 11 `Storage` objects |

### The combined-cycle plants

The model states each operating mode and each fuel of a combined-cycle plant as a
`Generator` of its own. Eight of them, `KELAR-TG1+TG2+TV_GN_A` to `KELAR-TG1+TG2+TV_GNL_D`,
state 521.71 MW each. Every `KELAR` mode takes part in 11 to 18 `Constraint` objects, which
join the modes of the plant. Sienna holds no `Constraint`, so nothing stops two modes of one
plant from running at once. The 766 `ThermalStandard` units therefore state 120,042 MW in all,
which counts each mode of a plant as a plant of its own.

The units of 0.01 MW in the category `Thermal Gen X` take part in the same constraints.
Sienna has a `CombinedCycleBlock` type, but PLEXOS states no plant that a block can name. The
plant exists only in the `Constraint` objects.

### On a `Generator`

| What the model states | Why Sienna has no home | Seen in this model |
| --- | --- | --- |
| `Unit Commitment Optimality` | Refer to [On a `Generator`](../translation_mappings/plexos-to-sienna-gap-analysis.md#on-a-generator) | 2,793 rows |
| `Aux Base`. The fixed auxiliary load of a unit while it runs. | No field name holds `aux`. The gap analysis already holds `Aux Incr`. | 707 rows |
| `Max Capacity Factor Day`. A limit on the share of a day that a unit may run at. | No field name holds `day`. The nearest limit, `energy_import_weekly_limit`, applies to an import cost alone. | 128 rows on 117 units |

### On a `Battery` or a `Storage`

| What the model states | Why Sienna has no home | Seen in this model |
| --- | --- | --- |
| `Max Cycles Day` on a `Battery` | Refer to [On a `Storage` or a `Battery`](../translation_mappings/plexos-to-sienna-gap-analysis.md#on-a-storage-or-a-battery) | 130 rows |
| `Capacity Degradation`, `Power Degradation` and `Initial Age` on a `Battery` | No field name holds `degrad`, and `EnergyReservoirStorage` states no age. | 130 rows each |
| `Unit Commitment Optimality` and `End Effects Method` on a `Battery` | These tune a solve, and are not properties of the plant. | 288 and 144 rows |
| `Balance Period` on a `Storage` | Refer to the same section of the gap analysis | 88 rows |
| `Non-physical Inflow Penalty`, `Non-physical Spill Penalty` and `Target Penalty` on a `Storage` | These are penalties that a PLEXOS solve charges. A SiennaSchemas document states a system. | 14, 10 and 4 rows |

### On a `Waterway`

A `Waterway` reaches the system as the link between two reservoirs, in
`upstream_reservoirs`. 128 routes name no `Storage To`, so they leave the cascade. In all,
135 routes link no two reservoirs that the system holds. The properties of a route have no
home.

| What the model states | Why Sienna has no home | Seen in this model |
| --- | --- | --- |
| `Max Flow Penalty` | Refer to [On a `Waterway`](../translation_mappings/plexos-to-sienna-gap-analysis.md#on-a-waterway) | 190 objects |
| `Max Flow`, `Min Flow` | No type states a route between two reservoirs. `spillage_limits` belongs to one reservoir, and `outflow_limits` to one turbine. | 200 and 191 objects |
| `Min Flow Penalty` | The same evidence as `Max Flow Penalty` | 185 objects |

### On a `Reserve`

| What the model states | Why Sienna has no home | Seen in this model |
| --- | --- | --- |
| `Mutually Exclusive` | Refer to [On a `Reserve`](../translation_mappings/plexos-to-sienna-gap-analysis.md#on-a-reserve) | 12 reserves |
| `Max Response` and `Max Charge Response` of one unit for one reserve | A unit joins a service through one `ServiceAssociation` row, which states the service and the unit and nothing more. `max_participation_factor` is one share for the whole service. | 3,631 rows on generators, and 56 and 56 on batteries |
| The requirement of the six reserves `CPF_LW_BESS` to `CTF_RS_BESS` | These reserves state no `Min Provision` above 0. Each one takes part in 15 to 40 `Constraint` objects, and Sienna holds no `Constraint`. So they become no service, and their records reach `extensions.json`. | 6 reserves |

### On a `Region`

| What the model states | Why Sienna has no home | Seen in this model |
| --- | --- | --- |
| `Load Metering Point` | Refer to [On a `Region` or a `Node`](../translation_mappings/plexos-to-sienna-gap-analysis.md#on-a-region-or-a-node) | 2 rows |

---

## What this page does not cover

- **No solve.** The combined-cycle modes can all run at once, so a solve overstates the
  thermal capacity. A solve needs the `Constraint` objects first.
- **One model of nine.** The `RP_base4s` models read the forced outage scenarios, and use
  horizons of 2-hour periods.
- **Four items that need a decision.** tz-oss-interop can hold each of them, but each one
  changes a contract or a solve. Until then, each is left out with a warning.
  - The model names `Res_Timeslice.csv`, and the package holds `Res_TimeSlice.csv`. On Linux
    the source cannot find it, so four reserves (`CSF_LW`, `CSF_RS`, `CTF_LW`, `CTF_RS`) read
    no requirement. A lookup that ignores letter case needs a way to list a folder, which is a
    new method on `FilesystemPort`, a published contract.
  - `VoRS` can become the demand curve of a reserve, `OnlineReserve.variable`. That makes the
    requirement a priced curve, not a hard limit, which changes what PowerSimulations solves.
  - The 2 `Flow Control` objects state the angle range of a phase shifter on a line. Sienna
    holds that in `TransformerCircuit.phase_angle_limits`, so the line would become a
    transformer.
  - The 2 `Region` objects state a `VoLL`. An `InterruptiblePowerLoad` at that price could
    hold it, but that adds a load shedding resource to the solve.
- **No reference data.** CEN publishes a report in `po12meses_sep26.zip`, and this page does
  not compare against it.
