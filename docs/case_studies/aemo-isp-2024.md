# AEMO 2024 ISP

## The model

The Australian Energy Market Operator makes the Integrated System Plan. This plan covers
twenty-eight years of the National Electricity Market. AEMO publishes the PLEXOS models
for the plan.

The plan has three scenarios: Step Change, Progressive Change and Green Energy Exports.
Each scenario is a different model. The scenarios have different rates of demand growth
and different dates for the shutdown of the coal generators.

The time series make this model a good test. Each model has half-hourly traces for a full
financial year, for twelve sub-regions.

## Get the input

Download the files from the
[AEMO 2024 Integrated System Plan page](https://www.aemo.com.au/energy-systems/major-publications/integrated-system-plan-isp/2024-integrated-system-plan-isp).

One archive contains all three scenarios. Three more archives contain the wind traces, the
solar traces and the timeslice traces. All three scenarios use the same traces.

| Archive | Contents |
| --- | --- |
| [2024 ISP Model](https://www.aemo.com.au/-/media/files/major-publications/isp/2024/supporting-materials/2024-isp-model.zip?la=en) | One folder for each scenario. Each folder has the PLEXOS XML file for that scenario, and its demand traces, hydro traces and load subtractor traces. |
| [2024 ISP Solar traces](https://www.aemo.com.au/-/media/files/major-publications/isp/2024/supporting-materials/2024-isp-solar-traces.zip?la=en) | The solar generation traces. All three scenarios use them. |
| [2024 ISP Wind traces](https://www.aemo.com.au/-/media/files/major-publications/isp/2024/supporting-materials/2024-isp-wind-traces.zip?la=en) | The wind generation traces. All three scenarios use them. |
| [2024 ISP Timeslice traces](https://www.aemo.com.au/-/media/files/major-publications/isp/2024/supporting-materials/2024-isp-timeslice-traces.zip?la=en) | The timeslice specifications. All three scenarios use them. |

Download the four archives with a browser. The AEMO content delivery network sends the
error 403 to a command-line program, even if that program sends the headers of a browser.

Unpack the model archive first. It gives one folder for each scenario. Each of these
folders has a `Traces/` folder that contains the `demand` folder, the `hydro` folder and
the `load_subtractor` folder.

Then unpack the three trace archives. Copy the `solar` folder, the `wind` folder and the
`timeslice` folder into the `Traces/` folder of each scenario. Each scenario must then have
all six folders.

| Scenario | File | SHA-256 of the XML file |
| --- | --- | --- |
| Step Change | `2024 ISP Step Change Model.xml` | `afb6473dace48f378a02e6a82832827bdc400aa9d7c18fe67889067909513c01` |
| Progressive Change | `2024 ISP Progressive Change Model.xml` | `379e20409d66d7e78f0b1511d7c52b6efb0c0e7c1c2f63c171fa3c529257c0b7` |
| Green Energy Exports | `2024 ISP Green Energy Exports Model.xml` | `d99ba7754627def9149aaa566f5df937d7c5b9d513155642824a5154dbc3830f` |

Each XML file is approximately 29 MB. Each scenario increases to approximately 1.8 GB when
it has its own copy of the traces. Put the three scenario folders in
`case_study_inputs/aemo-isp-2024/`.

To make sure that you have the correct XML file, do this command:

```bash
shasum -a 256 "case_study_inputs/aemo-isp-2024/2024 ISP Step Change Model.xml"
```

## Translate and solve

If you did not install interop, install it now. Refer to
[Install](../../README.md#install).

Start interop:

```bash
uv run interop
```

Select `translate`. Then give these answers to the prompts:

| Prompt | Answer |
| --- | --- |
| Source framework | `plexos` |
| Destination framework | `pypsa` |
| Pipeline | `plexos-to-pypsa` |
| the PLEXOS `<MasterDataSet>` input XML | `case_study_inputs/aemo-isp-2024/2024 ISP Step Change Model.xml` |
| which PLEXOS Model to translate | `Step Change` |
| a four-digit year such as 2026 | Leave empty. Then the snapshots are the chronology of the Model. |
| Output | `outputs/isp-step-change.nc` |
| the extensions sidecar | `outputs/extensions.json` |
| User mappings file | `inputs/plexos_user_mappings.yaml` |

`plexos-to-pypsa` translates through Sienna, so it reads the same carrier mappings file
that the Sienna path reads. [The Sienna path](#the-sienna-path) below says what that file
holds and how to write it.

The XML file of each scenario contains one PLEXOS Model. The name of that Model is the name
of the scenario. Thus you must give `Step Change`, `Progressive Change` or
`Green Energy Exports` at the Model prompt. Give the name that agrees with the XML file
that you selected.

Do not leave the Model prompt empty. The Model applies the overlays of the scenario, and
the Horizon of the Model gives the snapshots to the network. If you give no Model, the
network gets no snapshots.

The chronology of each Model is 2024-07-01 to 2025-06-30. This period is the first
financial year of the twenty-eight year horizon.

Then select `solve`. Give the model type `pypsa` and the network
`outputs/isp-step-change.nc`. Select an output directory. Give the start date `2025-01-01`
and the end date `2025-01-31`. Give the unit commitment `linearised`. Keep the default
window and the default look-ahead. For more data about these prompts, refer to
[the solve tutorial](../tutorials/solve.md#pypsa-path).

### The Sienna path

The same model also translates to a Sienna system, which is what a partner running
PowerSimulations.jl needs. That translation is a run of its own, and it reads the same
mappings file. This section covers the Step Change scenario. The other two follow the same
steps.

Write `inputs/plexos_user_mappings.yaml` in PLEXOS words. This model has 63 Fuel objects,
each named for a power station, and 54 generator categories, so the file is long.
[The mapping document](../translation_mappings/translation-from-plexos-to-sienna.md#the-carrier-mappings-file)
states the shape of a row.

Name only the categories that are power plants. The categories `2023 REZ NSW`,
`Group REZ Augmentation`, `REZ Augmentation`, `New Entrants NSW`, `LTESA Projects`,
`Policy Projects` and `VRET Projects` and their siblings are transmission augmentations and
project placeholders, not plants. Leave them out of your file and the run leaves those 170
generators out, naming each one in `decisions.md`.

Select `translate`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| Source framework | `plexos` |
| Destination framework | `sienna` |
| Pipeline | `plexos-to-sienna` |
| the PLEXOS `<MasterDataSet>` input XML | `case_study_inputs/aemo-isp-2024/2024 ISP Step Change Model.xml` |
| which PLEXOS Model to translate | `Step Change` |
| a four-digit year such as 2026 | `2025` |
| the SiennaSchemas system.json | `outputs/system.json` |
| User mappings file | `inputs/plexos_user_mappings.yaml` |

Give the year `2025` here, unlike the PyPSA run above, which leaves the year empty. The
chronology of the Model is 2024-07-01 to 2025-06-30, so the year 2025 narrows it to
2025-01-01 to 2025-06-30, which is 8,688 half-hourly snapshots. The Sienna solve takes no
date range, so it covers every snapshot in the system, and the year prompt is the only way to
give it a shorter window.

That run writes four files, and all four are the product: `outputs/system.json`, its HDF5
companion `outputs/system_time_series_storage.h5`, `outputs/extensions.json`, and
`outputs/generators.parquet`. The parquet file holds each generator value that changes from
snapshot to snapshot, and a record in the sidecar names it. The system holds 12 `ACBus`,
13 `Arc`, 5 `Area`, 12 `PowerLoad`, 252 `ThermalStandard`, 240 `RenewableDispatch`, 55
`HydroTurbine`, 134 `EnergyReservoirStorage` and 16 `TwoTerminalGenericHVDCLine`
components.

To make the PowerSystems.jl system, run `translate` a second time over those files:

| Prompt | Answer |
| --- | --- |
| Source framework | `sienna` |
| Destination framework | `power-simulations` |
| Pipeline | `sienna-to-power-simulations` |
| the SiennaSchemas system.json | `outputs/system.json` |
| the HDF5 time-series sidecar | `outputs/system_time_series_storage.h5` |
| the extensions sidecar | `outputs/extensions.json` |
| the PowerSystems.jl system.json | `outputs/power_simulations_system.json` |
| the HDF5 time-series sidecar | `outputs/power_simulations_system_time_series.h5` |

> [!WARNING]
> The solve of this system does not start. PowerSimulations.jl stops when it builds the
> model, with the error `Model doesn't contain a slack bus`. The network model
> `copperplate` gives the same error. Refer to [The headline number](#the-headline-number).

Then select `solve`. Give the model type `sienna` and the system
`outputs/power_simulations_system.json`. Give the network model `dcp`, the unit commitment
`linearised`, and the HiGHS defaults. Leave the time limit empty. For more data about these
prompts, refer to [the solve tutorial](../tutorials/solve.md#sienna-path).

### The expansion path

The same model also translates to a Sienna investments portfolio: the expansion problem
itself, holding the technologies the plan may build, the demand they meet, and the caps they
run under. This section covers the Step Change scenario. The other two follow the same steps.
[Running an expansion](../developer_documentation/capacity-expansion.md) covers the second
leg, which turns this portfolio into the document PowerSystemsInvestments.jl reads, and the
`solve` run over it.

Write a second mappings file, `inputs/plexos_expansion_mappings.yaml`. It is the dispatch
file plus one row for each carrier a candidate takes. A candidate whose carrier the file does
not name is left out of the portfolio, and `decisions.md` names each one.

The dispatch run above leaves seven named categories, and their siblings, out of its file.
The expansion run names the ones that hold candidate plants. A generator takes the name of its
`Fuel` where it burns one at a heat rate, and its category where it does not, so add one
`category` row for each of these:

- `2023 REZ NSW`, and the sibling category of each other state: a wind or a solar candidate,
  so `RenewableDispatch` with the prime mover `WT` or `PVe`;
- `New Entrants NSW`, and the sibling category of each other state: a wind, a solar or a gas
  candidate, so the prime mover `WT`, `PVe`, `CC` or `CT`;
- `LTESA Projects`, `Policy Projects` and `VRET Projects`.

The translator reads no meaning from a category name, so give each row the
`sienna_component_type` and the `sienna_prime_mover_type` of the plant that category holds in
your copy of the model.
[Across all components](../translation_mappings/translation-from-plexos-to-sienna-investments.md#across-all-components)
states the types a row may name, and what happens to a row that names another kind's type.

Leave `REZ Augmentation` and `Group REZ Augmentation` out of this file as well. They are
transmission augmentations written as generators, and the portfolio holds no transport
technology, so a row for one states a plant your model does not mean.

Select `translate`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| Source framework | `plexos` |
| Destination framework | `sienna` |
| Pipeline | `plexos-to-sienna-investments` |
| the PLEXOS `<MasterDataSet>` input XML | `case_study_inputs/aemo-isp-2024/2024 ISP Step Change Model.xml` |
| which PLEXOS Model to translate | `Step Change` |
| a four-digit year such as 2026 | `2025` |
| the SiennaSchemas system.json | `outputs/system.json` |
| the SiennaSchemas portfolio document to write | `outputs/portfolio.json` |
| User mappings file | `inputs/plexos_expansion_mappings.yaml` |

Keep the default at every other prompt.

That run writes four files: the three the Sienna path writes, and `outputs/portfolio.json`
beside them. The portfolio names `system.json` in its `base_system_file`, so the two are read
together.

Every cost in a portfolio is quoted in a base year, and no PLEXOS field states one. Keeping
the default at the `base_year` prompt takes 2020. To state another one, refer to
[The base year](../translation_mappings/translation-from-plexos-to-sienna-investments.md#the-base-year).

[The gap analysis](../translation_mappings/plexos-to-sienna-gap-analysis.md) names each thing
this model states that the Sienna investments schema holds no type and no field for.

### Expanding the portfolio

Run the portfolio through the second leg, then solve it. Select `translate` again and give
these answers:

| Prompt | Answer |
| --- | --- |
| Source framework | `sienna` |
| Destination framework | `power-systems-investments` |
| Pipeline | `sienna-to-power-systems-investments` |
| the SiennaSchemas portfolio document to read | `outputs/portfolio.json` |
| the SiennaSchemas system.json | `outputs/system.json` |
| the InfraStore companion holding that system's time series | `outputs/system_time_series_storage.h5` |
| the portfolio document, in the envelope Portfolio(path) reads | `psi/portfolio.json` |
| the HDF5 time-series companion the base system references by UUID | `psi/portfolio_base_system_time_series.h5` |

Keep the default at every other prompt. The default portfolio path is
`outputs/portfolio.json`, which is the input of this run.

That run writes `psi/portfolio.json`, the base system beside it, and
`psi/portfolio_series.json` holding the profiles the envelope cannot carry.

Then select `solve`, answer `sienna-investments` at the model type, and give it
`psi/portfolio.json`. Answer `Balance model?` with `single-region`, `multi-region` or `nodal`,
and `Investment treatment?` with `continuous` or `integer`. `integer` builds whole units only,
which is slower. A PLEXOS model states no portfolio-wide discount rate, so give one at
the discount rate prompt; a rate of zero is refused, because the capital recovery factor
divides by it.

## Write the Sienna system back as an OSeMOSYS model

The `sienna-to-osemosys-csv` pipeline reads a Sienna system and its `extensions.json` sidecar
and writes an otoole CSV model. This section writes the system of
[The Sienna path](#the-sienna-path) back, reads the written model with `stage_osemosys_csv`,
and gives the counts of what the written model holds. It covers the Step Change scenario.

We did the runs of this section on 2026-12-16, on the branch `feature/plexos-line-fidelity` of
tz-oss-interop. Get the input as [Get the input](#get-the-input) says.

The mappings file of these runs sits beside this page as
[`aemo-isp-2024-user-mappings.json`](aemo-isp-2024-user-mappings.json). A mappings file is read
as YAML, and YAML reads JSON, so you can give that file to the `--user-mappings-path` flag as
it stands. It holds 103 rows: one for each of the 64 `Fuel` objects, and one for each of the 39
generator categories that hold a plant. It leaves out the 15 categories that hold a
transmission augmentation or a project placeholder, which are `2023 REZ NSW`,
`Group REZ Augmentation`, `REZ Augmentation`, `New Entrants NSW`, `LTESA Projects`,
`Policy Projects` and `VRET Projects` and their siblings. The run then leaves out the same 170
generators that [The Sienna path](#the-sienna-path) names, and it writes the component counts
that that section states.

### Write the model

Do these two commands in order. The first one writes the Sienna system, and the second one
writes the OSeMOSYS model from it:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline plexos-to-sienna \
  --override 'source.path=case_study_inputs/aemo-isp-2024/2024 ISP Step Change Model.xml' \
  --override 'source.model=Step Change' \
  --override 'source.horizon_year=2025' \
  --override 'sink[0].output_system_json_file_path=outputs/system.json' \
  --user-mappings-path docs/case_studies/aemo-isp-2024-user-mappings.json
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
configuration and the mappings file. The CSV files are 137 MB, and 31 of the 95 files hold a
row. The sink writes a file for every parameter that the configuration declares, so a parameter
with no row gets a file of its header alone.

The run writes the warnings of the console to `decisions.md` as well, with one event for each
component and each field that reaches no row. [What reaches no row](#what-reaches-no-row)
gives all of them.

The series covers 4,344 hours from 1 January 2025, because the step of the series is half an
hour. Each invented timeslice takes an equal share of a whole
year, so the written model states those 181 days as one year.

The validator `sienna_fuel_supply` runs before the sink and reports nothing, so
`validation-report.md` holds "No validation issues found". Each of the twelve regions holds a
component that supplies electricity.

### How faithful the written model is

Each row of the table is one measurement of the Sienna system, and the same measurement of the
model that the leg wrote from it. The written model states capacity in MW, energy in MWh, cost in
USD and emissions in t, so each pair of values compares directly.

| What we measured | Sienna system | Written model | Difference |
| --- | --- | --- | --- |
| Generators | 547 | 547 | none |
| Storages | 134 | 134 | none |
| Nameplate capacity of the generators | 76,428.9 MW | 76,428.9 MW | none |
| Energy of the storages | 7,483.1 MWh | 7,483.1 MWh | none |
| Discharge rating of the storages | 4,538.5 MW | 4,911.7 MW | 8.22% more, by the rule below |
| Demand of each of the 8,688 hours | the series | the demand profile | the largest difference of one hour is 0.000000 MW |
| Demand of the highest hour | 34,077.5 MW | 34,077.5 MW | none |
| Demand of every hour added up | 176,658.7 GWh | 176,658.7 GWh | none |
| Rating of the lines | 16 interconnectors, 20,659.0 MW of rating in all | none | each line joins two regions |

Three rules explain each difference:

- **The capacity of a technology is the nameplate of the component, and `CapacityFactor` holds the
  derating.** 220 generators of this model state a rating below their nameplate. The generator
  `AGLHAL01` states a nameplate of 18.9 MW and a rating of 16.5 MW. The written model states 18.9
  MW of capacity and a capacity factor of 0.8730 in every hour, and 18.9 x 0.8730 is 16.5 MW.
- **A storage technology states more or less than the rating of its storage.** OSeMOSYS measures
  the activity of a discharging technology on the storage side, so its capacity must cover the
  loss of the discharge, and the capacity of a charging technology is the rating times the charge
  efficiency. The storage `ADPBA1G` has a rating of 6 MW and a discharge efficiency of 0.95735, so
  `ADPBA1G_discharge` states 6.267 MW and `ADPBA1G_charge` states 5.744 MW.
- **A line between two regions reaches no row.** [What reaches no row](#what-reaches-no-row) gives
  that rule and the others.

The demand of one hour of the written model is the demand of the year times the demand profile of
its timeslice, divided by the hours of that timeslice. The leg invented one timeslice for each of
the 8,688 steps of the series, and each timeslice weighs 1.0083 hours, so `SpecifiedAnnualDemand`
states 178,122.7 GWh for the year, which is the demand of the window spread over a whole year.

### What the OSeMOSYS toolchain does with the written model

**otoole reads the written model and writes a GNU MathProg data file from it.**

```
$ otoole convert csv datafile outputs/round_trip/model/csv aemo.txt outputs/round_trip/model/config.yaml
```

The configuration declares the 53 core OSeMOSYS parameters that the canonical schema holds, and
the 11 sets that they key by. This model states 8,688 timeslices and 815
technologies, so the GNU MathProg model of it needs more memory than the machine of this test
holds. We generated the SEM model and the CAISO model in full instead. [Running the written model
in OSeMOSYS](../translation_mappings/translation-from-sienna-to-osemosys.md#running-the-written-model-in-osemosys)
states every rule of the toolchain that the leg obeys. We did this test on 2026-12-03.

### Solving the written model

The section above reads the written model. This section solves it, and puts the answer beside a
PyPSA dispatch of the same Sienna system.

The whole written model is too large for one machine, so the test cuts it to the first 192 steps
of its series, 2025-01-01 to 2025-01-04, and makes those steps the whole year.
[Solving the written model](../translation_mappings/translation-from-sienna-to-osemosys.md#solving-the-written-model)
states the cut, and the two repairs that a solve needs. GNU MathProg generated the cut model with
the fast OSeMOSYS formulation, which holds 5,071,277 rows and 1,969,224 columns, and HiGHS 1.14.0
solved it.

This system states no representative period and it holds 134 storages, so the leg writes the day
structure of its own series: 181 seasons, 1 day type and 48 daily time brackets, because a step of
this series is half an hour. The cut keeps 4 of those seasons, and each kept date stands for 91.2
real dates.

| What we measured | Unit | The written model | The PyPSA dispatch | Difference |
| --- | --- | --- | --- | --- |
| Installed capacity | GW | 81.3 | 81.0 | +0.5% |
| Demand | TWh | 172.6 | 172.6 | -0.0% |
| Production of the generators | TWh | 172.5 | 172.7 | -0.1% |
| Production of the storages | TWh | 2.6 | 2.1 | +24.9% |
| Energy that the storages take in | TWh | 2.7 | 2.2 | +21.6% |
| Unserved energy | GWh | 292.3 | 0.0 | no reference |

The storages take in 2.7 TWh and put out 2.6 TWh, which is that energy times the efficiency of
their discharge. That balance says the storage level equations run. The charge is the energy that
arrives in the storages and the production is what they put on the bus, so the electricity that
they draw off the bus is above the charge by the loss of the charge.

The two sides do not hold the same storage fleet. This system states 134 `EnergyReservoirStorage`
and 55 `HydroTurbine`. The written model holds the 134, and the PyPSA network holds all 189, so the
PyPSA fleet states 11,526.4 MWh of energy against 7,483.1 MWh. The 55 turbines put out 0.0 GWh in
the solved PyPSA network, so the production of the two fleets is still a fair comparison.

The storages run 24.9% more than they run in PyPSA, which is 0.5 TWh. The most likely cause is the
cut. Each kept date stands for 91.2 real dates, so a storage of the written model must almost
balance inside each date, while the PyPSA dispatch holds the same 96 real hours in a row and
moves energy between dates. We did not isolate that cause with a run of its own. The written model also holds
1.4 MWh of its opening 334.0 MWh at the end of the year, because OSeMOSYS asks no storage to end
where it starts, while PyPSA runs 52 of the 189 storages of this system as cyclic.

Before the leg wrote the day structure and the two rate parameters, the same cut gave a model of
1,964,621 rows and 1,949,928 columns, whose storages supplied 39.1 TWh and took in nothing. The
generators then supplied 20.2% less than the PyPSA dispatch.

All 292.3 GWh of the unserved energy sits in the `SNW` region. It makes 50.6 TWh against a demand
of 50.6 TWh, so it is short in some hours alone, and it cannot import. The written model moves
nothing between two regions, because each of the 16 interconnectors joins two of the 12 buses and
the line group leaves such a line out. [What reaches no row](#what-reaches-no-row) states that
rule, and the PyPSA dispatch moves 2,121.0 GWh over those 16 links in the same 96 hours. The hydro
fleet of this model neither stores nor receives water, which leaves `SNW` less to call on.
[What the number does not cover](#what-the-number-does-not-cover) states that limit. We did not
measure which of the two causes is the larger. The other eleven regions each meet their own demand.

This model states no emission rate, so neither side reports an emission. We did this test on
2026-12-03.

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
model, which is 12 x 815 = 9,780 pairs. A parameter of the model names 815 of them, one for each
technology in its own region, and each of those takes a kind. The report holds those 815 pairs,
and the other 8,965 reach no event.

### What the written model holds

| Part of the written model | Count |
| --- | --- |
| Sets with a file | 11 |
| Parameters with a file | 20 |
| Parameter rows | 3,704,799 |
| CSV files | 95 |

These are the members of each set:

| Set | Members | What they are |
| --- | --- | --- |
| `REGION` | 12 | One region for each Sienna bus, which is one sub-region of the plan |
| `FUEL` | 1 | `electricity` |
| `YEAR` | 1 | 2025 |
| `TIMESLICE` | 8,688 | One timeslice for each half hour of 2025-01-01 to 2025-06-30 |
| `TECHNOLOGY` | 815 | The components below |
| `STORAGE` | 134 | The 134 `EnergyReservoirStorage` components |
| `MODE_OF_OPERATION` | 1 | The one mode that each technology runs |
| `SEASON` | 181 | One season for each day that the invented calendar holds |
| `DAYTYPE` | 1 | The one day type of that calendar |
| `DAILYTIMEBRACKET` | 48 | One bracket for each half hour of the day |

A bus name of this model holds no `/`, so the leg reads each bus as one region that balances
electricity. The twelve regions are `CNSW`, `CQ`, `CSA`, `GG`, `NNSW`, `NQ`, `SESA`, `SNSW`,
`SNW`, `SQ`, `TAS` and `VIC`. The five `Area` components, which are the five states, reach no
set, because OSeMOSYS holds no group of regions that a parameter of this leg names.

The series of this system states a step of half an hour and runs 8,688 steps, which is the
first half of 2025. The invented calendar divides the year equally among the steps and reads no
step length, so each `YearSplit` row states 1 / 8,688 and each timeslice stands for 1.0083
hours of the year.

The 815 technologies are the components of the Sienna system, one technology for each:

- 547 are the Sienna generators, which are 252 `ThermalStandard`, 240 `RenewableDispatch` and
  55 `HydroTurbine`;
- 268 are the charging technology and the discharging technology of each of the 134 storages.

All twelve regions hold a demand. `CapacityFactor` holds 3,562,080 rows for 410 technologies.
`VariableCost` holds a cost for 336 technologies.

### What reaches no row

| What the system states | Count | Why it reaches no row |
| --- | --- | --- |
| `TwoTerminalGenericHVDCLine` | 16, 20,659 MW of rating in all | Each bus is its own region, so each line joins two regions. OSeMOSYS keys a technology by one region, and the trade group reads a route from a `conversion` record alone. The twelve regions therefore trade nothing. |
| A `constraint` record of the sidecar | 163 | The type of the record names no emission limit, no renewable target and no reserve margin |
| An extension record that reaches no mapping | 67 | 55 `storage` and 12 `load` records |
| An attribute of a component | 461 | OSeMOSYS holds no supplemental attribute of a technology, so each `GeometricDistributionForcedOutage` reaches no parameter |
| A field of a `bus` record | 12 | The region and the fuel come from the name of the bus |
| A field of a `generator` record | 2,679 | No mapping maps it and none relays it |
| A field of a `storage` record | 402 | The same cause |
| A field of a `constraint` record | 150 | The same cause |
| A field of a `controllable_line` record | 32 | The same cause |
| The `base_power` of a generator | 547 | No Sienna field states the output_activity_ratio that one unit of the activity of the technology puts out, so the leg writes that ratio as 1 |
| The build cost of a storage | 134 | The `storage` record states no `energy_overnight_cost`, so `CapitalCostStorage` gets no row |
| The life of a storage | 134 | The `storage` record states no `lifetime_years`, so `OperationalLifeStorage` gets no row |
| The emission of a technology | every technology | A `generator` record of a PLEXOS run states no emission rate, so the written model holds no `EMISSION` member and no `EmissionActivityRatio` row. The emissions budget constraints of the plan reach no limit for the same reason. |

The sidecar states no `representative_period` record, so the leg writes the day structure of its
own series: 181 seasons, one day type and 48 daily time brackets, with `DaySplit`,
`DaysInDayType`, `Conversionls`, `Conversionld` and `Conversionlh` beside them.

`decisions.md` groups every event of the run:

| Group | Events |
| --- | --- |
| Values derived | 3,834 |
| Translator defaults applied | 9,722 |
| Components skipped | 179 |
| Fields not mapped | 4,618 |

The 179 `COMPONENT_SKIPPED` events are the 163 constraint records and the 16 lines. The 4,618
`NOT_MAPPED` events are the 3,275 dropped record fields, the 461 outage attributes, the 547
generator ratings, the 268 storage build and life values, and one event for each of the 67 whole
records that reach no mapping.

## The headline number

**What you can check by yourself.** All three scenarios translate. All three solves give
the status `optimal` for January 2025. The translator writes a `decisions.md` file adjacent
to each network. That file gives each source field, the destination field for it, and each
component that the translator did not translate.

The Sienna path does not solve. For the Step Change scenario, PowerSimulations.jl stops when
it builds the model, with the error `Model doesn't contain a slack bus`. The network models
`dcp` and `copperplate` both give this error, so this page gives no Sienna objective. We saw
this on 2026-11-02, at tz-oss-interop version 0.1.0.

The PyPSA numbers below cover January 2025.

| Scenario | Status | Objective | Demand in the month | Generation |
| --- | --- | --- | --- | --- |
| Step Change | optimal | 4.74465 × 10⁸ | 15.763 TWh | 15.764 TWh |
| Progressive Change | optimal | 4.74905 × 10⁸ | 15.724 TWh | 15.724 TWh |
| Green Energy Exports | optimal | 4.96785 × 10⁸ | 16.257 TWh | 16.257 TWh |

In each scenario, the generation agrees with the demand to within 0.01%.

**What we measured.** The translation keeps the demand exactly. There is no error in any of
the 210,240 half-hourly values, in all three scenarios.

We measured this value on 2026-08-18, on branch `caiso-compare-dataset-v2`, at interop
version 0.1.0.
The software that makes this comparison is not in this repository. Thus you cannot do this
comparison again from this repository. But you can do the solves above again.

We can find no AEMO publication that gives the ISP results as values. Thus you cannot
compare the dispatch or the price against a published value. The objectives above are
observations only. They are not a result of a comparison.

## What the number does not cover

The network covers the first year of a twenty-eight year horizon. The solve covers one
month of that year.

**The hydro fleet neither stores nor receives water.** Two limits combine, so do not use any
number from this case study that depends on hydro.

These models state a `Max Volume` in 1000 m³, which is water. The translator has no conversion
from cubic metres into MWh, so it leaves each of those volumes out. Thus 66 of the 184 storage
units take the PyPSA default of one hour, and those 66 hold 5,670 MW of the 7,569 MW. Water
blocks 64 of those 66.
`decisions.md` states the cause for each volume.

Also, the network carries no `inflow` series, so a hydro reservoir receives no water. Across
January the storage fleet discharges 0.127 TWh against its rating of 7,569 MW. That is 2.3% of
what the rating allows over the month. We do not know yet why no inflow reaches the network.

The demand result above does not depend on hydro, so it stands.

**The Sienna path gives its hydro units no water.** Every `Natural Inflow` in this model is
in cumec, which is water, so the mapping cannot read it. `decisions.md` states that cause 52
times, and states 64 times that a head `Storage` names a volume unit that is not
megawatt-hours. So the system holds 55 `HydroTurbine` and no `HydroReservoir`, and nothing
flows into the hydro fleet.
[The gap analysis](../translation_mappings/plexos-to-sienna-gap-analysis.md) names each thing
this model states that SiennaSchemas holds no type and no field for.

The Sienna path writes the reserves into the extensions sidecar beside the system file,
because SiennaSchemas states no reserve component this translation builds. A solve reads
none of them.

A solve keeps no reserve headroom. Thus the dispatch is less constrained than the dispatch
in the source model.

The network has no load shedding resource. Thus you cannot measure the unserved energy. If
the capacity is less than the load, the window does not solve. The important result is that
all three scenarios solve.

## What it costs

The four archives are 655 MB in total: 183 MB for the model archive, 173 MB for the solar
traces, 299 MB for the wind traces and 12 KB for the timeslice traces. You download these
archives one time only. The quantity of scenarios that you use does not change the download
size.

Each scenario is approximately 1.8 GB on disk after you unpack it and copy the traces into
it. Thus the three scenarios together are approximately 5.4 GB on disk.

The Sienna solve stops when it builds the model, so it writes no result tables. Refer to
[The headline number](#the-headline-number).
