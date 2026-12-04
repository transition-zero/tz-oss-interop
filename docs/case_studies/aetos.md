# AETOS

## The model

AETOS (Africa–Europe Energy Transition OSeMOSYS) is an open-source OSeMOSYS model of 78
countries: 48 in Africa and 30 in Europe. It models electricity and natural gas, and the trade
of both between the countries. Its years are 2021 to 2055.

AETOS has one OSeMOSYS region, `REGION1`. Each technology name and each fuel name starts with
the two-letter code of its country, for example `DZNGCCPH1` and `DZE1`.

The size makes this model a good test of the canonical stage. The model has 224 CSV files, 3158
technologies and 804 fuels.

[How close the translation comes to the published results](aetos-comparison.md) gives the
numbers of the runs on this page, and the cause of each difference. This page gives the
commands.

## Get the input

The authors publish AETOS version `v2.0.0` in two places: the
[GitHub tag `v2.0.0`](https://github.com/ekousoulos/AETOS-model/tree/v2.0.0) and the
[Zenodo record 18479411](https://doi.org/10.5281/zenodo.18479411). The model is licensed under
the MIT licence. Cite it as the AETOS `README.md` says.

The repository holds the model inputs, so you can clone the tag:

```sh
git clone --depth 1 --branch v2.0.0 https://github.com/ekousoulos/AETOS-model.git case_study_inputs/aetos
rm -rf case_study_inputs/aetos/.git
```

You can also download the archive from Zenodo:

```sh
curl -L -o /tmp/aetos-v2.0.0.zip "https://zenodo.org/records/18479411/files/ekousoulos/AETOS-model-v2.0.0.zip?download=1"
md5sum /tmp/aetos-v2.0.0.zip
```

The checksum must be `76bcfbe64fe92f36d7dffc2993f50a9f`. Extract the archive. Then move the
top-level directory of the archive to `case_study_inputs/aetos/`.

| | |
| --- | --- |
| Download size | 98.4 MB for the Zenodo archive |
| Size on disk | 444 MB, of which the CSV files are 40 MB |
| Put it in | `case_study_inputs/aetos/` |

Do not change the directory layout of the publisher. The run reads two paths in
`case_study_inputs/aetos/AETOS_Runner/`:

- `config_otoole_AETOS.yaml` is the otoole configuration.
- `CSVFiles/` holds one CSV file for each OSeMOSYS set and parameter.

## The mappings file

Make a project in the repository root. The command of tz-oss-interop is `interop`:

```bash
uv run interop
```

Select `init`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Target directory?` | `aetos` |
| `Scaffold an example?` | `none` |

Then copy this text into `aetos/inputs/aetos_mappings.yaml`:

```yaml
osemosys:
  units: {capacity: GW, energy: PJ, currency: million USD, currency_year: 2021, emissions: Mt}
  objects:
    fuels:
      - match: "^(?P<country>[A-Z]{2})E[123]$"
        carrier: electricity
        location: "{country}"
      - match: "^(?P<country>[A-Z]{2})NG$"
        carrier: natural-gas
        location: "{country}"
      - match: "^(?P<country>[A-Z]{2})"
        location: "{country}"
    storages:
      - match: "^STHYDSS"
        location: PT
      - match: "^(?P<country>[A-Z]{2})"
        location: "{country}"
    technologies:
      - {match: "^[A-Z]{2}NGCC", category: gas-combined-cycle}
      - {match: "^[A-Z]{2}NG(GC|HPF)", category: gas-turbine}
      - {match: "^[A-Z]{2}NG(CHP|STP)", category: gas-steam}
      - {match: "^[A-Z]{2}(CO|LI)", category: coal}
      - {match: "^[A-Z]{2}NU", category: nuclear}
      - {match: "^[A-Z]{2}(BM|BF)", category: biomass}
      - {match: "^[A-Z]{2}WS", category: waste}
      - {match: "^[A-Z]{2}(DS|LF)", category: oil-engine}
      - {match: "^[A-Z]{2}HF", category: oil-steam}
      - {match: "^[A-Z]{2}(DG|RG)", category: other-gas}
      - {match: "^[A-Z]{2}GO", category: geothermal}
      - {match: "^[A-Z]{2}HYD[MR]", category: hydro}
      - {match: "^[A-Z]{2}SOST", category: solar-thermal}
      - {match: "^[A-Z]{2}SO", category: solar}
      - {match: "^[A-Z]{2}WI(ON|ND)", category: wind-onshore}
      - {match: "^[A-Z]{2}WIOF", category: wind-offshore}
      - {match: "^[A-Z]{2}(TID|OCWV)", category: marine}
      - {match: "^[A-Z]{2}BACKSTOP$", category: backstop}
      - {match: "^[A-Z]{2}HYDS", category: pumped-storage}
      - {match: "^[A-Z]{2}BATT", category: battery}
carriers:
  - {osemosys_category: gas-combined-cycle, sienna_component_type: ThermalStandard, sienna_fuel_type: NATURAL_GAS, sienna_prime_mover_type: CC}
  - {osemosys_category: gas-turbine, sienna_component_type: ThermalStandard, sienna_fuel_type: NATURAL_GAS, sienna_prime_mover_type: GT}
  - {osemosys_category: gas-steam, sienna_component_type: ThermalStandard, sienna_fuel_type: NATURAL_GAS, sienna_prime_mover_type: ST}
  - {osemosys_category: coal, sienna_component_type: ThermalStandard, sienna_fuel_type: COAL, sienna_prime_mover_type: ST}
  - {osemosys_category: nuclear, sienna_component_type: ThermalStandard, sienna_fuel_type: NUCLEAR, sienna_prime_mover_type: ST}
  - {osemosys_category: biomass, sienna_component_type: ThermalStandard, sienna_fuel_type: OTHER_BIOMASS_SOLIDS, sienna_prime_mover_type: ST}
  - {osemosys_category: waste, sienna_component_type: ThermalStandard, sienna_fuel_type: MUNICIPAL_WASTE, sienna_prime_mover_type: ST}
  - {osemosys_category: oil-engine, sienna_component_type: ThermalStandard, sienna_fuel_type: DISTILLATE_FUEL_OIL, sienna_prime_mover_type: IC}
  - {osemosys_category: oil-steam, sienna_component_type: ThermalStandard, sienna_fuel_type: RESIDUAL_FUEL_OIL, sienna_prime_mover_type: ST}
  - {osemosys_category: other-gas, sienna_component_type: ThermalStandard, sienna_fuel_type: OTHER_GAS, sienna_prime_mover_type: GT}
  - {osemosys_category: geothermal, sienna_component_type: ThermalStandard, sienna_fuel_type: GEOTHERMAL, sienna_prime_mover_type: BT}
  - {osemosys_category: backstop, sienna_component_type: ThermalStandard, sienna_fuel_type: OTHER, sienna_prime_mover_type: OT}
  - {osemosys_category: hydro, sienna_component_type: HydroDispatch, sienna_prime_mover_type: HY}
  - {osemosys_category: solar, sienna_component_type: RenewableDispatch, sienna_prime_mover_type: PVe}
  - {osemosys_category: solar-thermal, sienna_component_type: RenewableDispatch, sienna_prime_mover_type: CP}
  - {osemosys_category: wind-onshore, sienna_component_type: RenewableDispatch, sienna_prime_mover_type: WT}
  - {osemosys_category: wind-offshore, sienna_component_type: RenewableDispatch, sienna_prime_mover_type: WS}
  - {osemosys_category: marine, sienna_component_type: RenewableDispatch, sienna_prime_mover_type: OT}
  - {osemosys_category: pumped-storage, sienna_component_type: EnergyReservoirStorage, sienna_prime_mover_type: PS}
  - {osemosys_category: battery, sienna_component_type: EnergyReservoirStorage, sienna_prime_mover_type: BA}
```

The file has three parts:

- `units:` gives the units of the values.
- `objects:` gives each fuel and each storage a location, each electricity and gas fuel a
  carrier, and each technology a category.
- `carriers:` gives each category its Sienna type.

The [OSeMOSYS mappings tutorial](../tutorials/osemosys-mappings.md) teaches `units:` and
`objects:`.
[The carrier mappings file](../translation_mappings/translation-from-osemosys-to-sienna.md#the-carrier-mappings-file)
gives each field of a `carriers:` row.

### The units

The AETOS `README.md` gives GW for capacity, PJ for flows, MtCO₂ for emissions and 2021 USD for
costs. The cost values are in million USD, and not in USD. For example, the 2021 `CapitalCost`
of `DENGCCPH1` is 707.86. That value is 707.86 million USD for each GW, which is 707.86 USD for
each kW, a plausible cost for a combined-cycle gas plant.

With `currency: USD`, the translation reads 707.86 USD for each GW. Then each cost is one
million times too small, and every plant is almost free. With `currency: million USD`, the
2021 `EmissionsPenalty` of 66.19 for `ATCO2` becomes 66.19 USD for each tonne of CO2.

`currency_year: 2021` gives the cost year of the portfolio.

### The objects

The first two `fuels:` rows give each electricity fuel and each natural gas fuel its carrier.
They give the country code as its location. The third row gives each other fuel the country code
at the start of its name as its location, and no carrier.

Each `technologies:` row gives a category to the technologies whose names agree with its
pattern. The pattern reads the technology code after the country code, for example `NGCC` in
`DENGCCPH1`. The first row that matches a technology wins. Thus the row for `SOST`, which is
solar thermal, must come before the row for `SO`, which is solar.

The `storages:` rows give each storage the country code at the start of its name. AETOS names
the storages of the two pumped-storage plants of Portugal, `PTHYDSPH1` and `PTHYDSPN1`,
`STHYDSSH1` and `STHYDSSN1`. So the first row gives them `PT`.

A fuel or a storage with no row takes the location of its region, `REGION1`. A scope then
still keeps each fuel and each storage that a technology in the scope uses, for example the coal
`DECO` of the plant `DECOSTPH1`. The rows give the same result directly, and the report of a
scope names fewer components.

### The carriers

Each `carriers:` row gives one category a Sienna component type and a prime mover. A
`ThermalStandard` row also gives a fuel. Every thermal fuel of the model, and the backstop, is
a `ThermalStandard`.

The last two rows are for storage. `pumped-storage` and `battery` are categories of the
technology that discharges a storage. Their `EnergyReservoirStorage` rows give the storage its
type. A technology whose category has no row is left out, and `decisions.md` names it.

## Stage the model

Do this command in the `aetos` directory:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline osemosys-csv-to-canonical \
  --override 'source.config_path=../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml' \
  --override 'source.csv_dir=../case_study_inputs/aetos/AETOS_Runner/CSVFiles' \
  --user-mappings-path inputs/aetos_mappings.yaml
```

The run writes the canonical stage to `outputs/canonical/`, and the console shows two warnings:

```
WARNING ... 159 raw table(s) match no canonical parameter by name and key, so each stays an extension table: ATReserveMarginTagTechnology, BEReserveMarginTagTechnology, BGReserveMarginTagTechnology and 156 more
WARNING ... no kind fits 213 technology(ies) in their region, so each keeps an empty kind: REGION1/DZSO00I00, REGION1/EGSO00I00, REGION1/EGWI00I00 and 210 more
```

## What the run gives

We did this run on 2026-10-13. A second run on 2026-10-16, with the mappings file above, gave
the same counts and the same two warnings. A third run on 2026-11-03 gave them again. So did a
fourth run on 2026-11-05, with the location rows of the other fuels and the storages.

| Part of the canonical stage | Count |
| --- | --- |
| Sets | 11 |
| Parameters | 54, with 1,024,108 rows in total |
| Extension tables | 159 |
| Technologies with a kind | 2945 of 3158 |
| Fuels with a carrier | 333 of 804: 248 electricity and 85 natural gas |

The canonical schema has no parameter with the name of an extension table, so each of these
tables stays as the model states it:

- 78 tables are `ReserveMarginTagTechnology`, split by country, for example
  `ATReserveMarginTagTechnology`.
- 78 tables are `YearlyPeak`, split by country, for example `YearlyPeakAT`.
- 3 tables are `StorageChargeDuration`, `StorageTag` and `TradeRoute`.

Of the 213 technologies with no kind, 132 are solar, wind and hydro plants. Their names end in
`SO00I00`, `WI00I00` and `HY00I00`. The other 81 are gas pipelines between two countries, for
example `ATNGDEPI0`. A technology with no kind has no Sienna component, even when a row in
`objects:` gives it a category. Each mode of a pipeline that passes the checks of the fuel
modes, for example a capacity in the year, becomes a `conversion` record of `extensions.json`,
which the PyPSA network builds as a link.

## Translate the model into a Sienna system

We did each run from this section to the end on 2026-11-05, on the branch
`osemosys-stack/17-aetos-case-study` of tz-oss-interop. Two parts are older:
[The full model](#the-full-model) and the diagnostic runs of
[What PyPSA removes, and what remains](#what-pypsa-removes-and-what-remains).

Start tz-oss-interop in the `aetos` directory:

```bash
cd aetos
uv run interop
```

Select `translate`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Source framework?` | `osemosys-csv` |
| `Destination framework?` | `sienna` |
| `Pipeline?` | `osemosys-csv-to-sienna` |
| `source.config_path` | `../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml` |
| `source.csv_dir` | `../case_study_inputs/aetos/AETOS_Runner/CSVFiles` |
| `step[0].locations` | Leave it empty. |
| `step[0].years` | Leave it empty. |
| `step[1].year` | `2021` |
| `step[3].documents` | Keep the default, `operations`. |
| `sink[0].output_system_json_file_path` | `outputs/operations/system.json` |
| `sink[0].output_h5_file_path` | Leave it empty. |
| `sink[0].output_extensions_file_path` | Leave it empty. |
| `sink[0].indent` | Keep the default, `2`. |
| `User mappings file?` | `inputs/aetos_mappings.yaml` |

Each prompt of a parameter also gives a description of the parameter. An empty answer at a
companion prompt writes that file beside `system.json`.

The system holds the fleet of 2021, which is the first model year. The run writes three files
to `outputs/operations/`: `system.json`, `system_time_series_storage.h5` and
`extensions.json`. It writes `decisions.md` and `validation-report.md` to the `aetos`
directory. Move the two reports to `outputs/operations/` before the next run, because the next
run writes them again.

| Sienna type | Count |
| --- | --- |
| `ACBus` | 248 |
| `Area` | 92 |
| `PowerLoad` | 78 |
| `ThermalStandard` | 573 |
| `RenewableDispatch` | 132 |
| `HydroDispatch` | 89 |
| `EnergyReservoirStorage` | 26 |
| `TwoTerminalGenericHVDCLine` | 269 |
| `Arc` | 269 |

Each electricity fuel with a location is a bus named `REGION1/<fuel>`. Each of the 78 countries
has three: `E1`, where the plants, the storages and the transport lines connect, `E2`, and `E3`,
where the load is. The other 14 buses are the `E1` of countries outside the model, for example
`UA` and `TR`. A line reaches each of them. Each country is one `Area`, which holds its buses.
The 269 lines are the 113 transport lines and the 156 conversions from `E1` to `E2` and from
`E2` to `E3`. The 21 import modes are 21 of the 573 `ThermalStandard`.

The console shows 30 warnings. Two of them are the warnings of the canonical stage. Each
warning names three components at most. `decisions.md` names each component and gives the
reason. These warnings tell you the most:

- 1165 supply technologies have no residual capacity in 2021. Most of them are plants that the
  plan can build in a later year.
- 15 gas plants burn a fuel whose supply technologies cannot run in 2021, so each is left out.
  `BJNGGCPH1` and `CHNGCCPH1` are two of them.
- The biomass plant `ZWBMCHPH1` burns a fuel that no supply technology puts out, so it pays no
  cost for its fuel. The bus of that fuel, `REGION1/ZWBM`, has a demand and no supply.
- 46 storages have no residual storage capacity in 2021, so each is left out.
- 53 storages have a discharging technology with no residual capacity in 2021, so each is left
  out.
- 91 line technologies have no residual capacity in 2021, and the model builds none at no cost.
  The 156 conversions state no capacity and no cost, so the model builds what they need at no
  cost. Each becomes a line that never binds in this system: its rating is what the whole
  fleet can put out, about 1,548 GW, divided by its smallest ratio. `decisions.md` records each
  one as `TRANSLATOR_DEFAULT_APPLIED`.
- 119 modes of technologies of a fuel that is not electricity have no residual capacity, and
  the model builds none at no cost, for example `ATNGBACKSTOP`. The other technologies of those
  fuels become records of `extensions.json`. Refer to
  [The fuels that are not electricity](#the-fuels-that-are-not-electricity).
- 20 warnings each name one parameter that no step applies, for example `capital_cost` and
  `variable_operation_cost`. Three of them name the rows of the 99 storages that the run
  leaves out: the `residual_storage_capacity` of 48 of them, and the `technology_to_storage` and
  the `technology_from_storage` of their 99 technologies.

21 transport technologies have a mode that imports from outside the model. Each import mode
becomes a `ThermalStandard` named `<line>/import/<mode>`, about 37.8 GW in total. The console
gives no warning for them.

### The fuels that are not electricity

The system holds electricity only. The run writes the other fuels of AETOS to
`extensions.json`, as PyPSA components for the [PyPSA dispatch](#solve-the-dispatch-with-pypsa):

| Record of `extensions.json` | Count | What it is |
| --- | --- | --- |
| `bus` named `REGION1/<fuel>` | 420 | One bus for each fuel that a supply, a pipeline or a demand uses: gas, coal, lignite, oil, biomass, uranium and the others |
| `generator` with a `bus` | 423 | Gas production, LNG imports, coal, oil and uranium supply, and the 16 pipelines that import gas from outside the model in mode 1 |
| `conversion` on the buses of fuels | 127 | One record for each mode of a pipeline or an LNG export terminal that passes the checks of the fuel modes, for example a capacity in 2021 |
| `load` with a `bus` | 42 | The gas demand of each country that states one, 3,709 TWh in the year |

A supply with no residual capacity and no capital cost, for example coal supply, is
extendable, because the model builds its capacity at no cost. The model states no
`CapacityToActivityUnit` for a fuel technology, so that parameter takes its default of 1. Thus
one unit of its capacity is 1 PJ of activity in a year. The run rates each capacity as
capacity × `CapacityToActivityUnit`, converted from PJ to MWh, / 8760 h, in MW. One PJ is
277,777.8 MWh, so one unit of capacity of a fuel technology is 277,777.8 MWh / 8760 h = 31.7 MW.
The record of each of the 557 gas, coal, oil and biomass plants with a fleet also names the bus
of its fuel, its own cost and its own emission rate.

## Translate the model into a Sienna Investments Portfolio

Select `translate` again. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Source framework?` | `osemosys-csv` |
| `Destination framework?` | `sienna` |
| `Pipeline?` | `osemosys-csv-to-sienna-investments` |
| `source.config_path` | `../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml` |
| `source.csv_dir` | `../case_study_inputs/aetos/AETOS_Runner/CSVFiles` |
| `step[0].locations` | Leave it empty. |
| `step[0].years` | Leave it empty. |
| `step[1].year` | Keep the default, `earliest`. |
| `step[4].documents` | Keep the default, `investments`. |
| `sink[0].output_system_json_file_path` | `outputs/investments/system.json` |
| `sink[1].output_path` | `outputs/investments/portfolio.json` |
| `User mappings file?` | `inputs/aetos_mappings.yaml` |

Keep the default at every other prompt. Move `decisions.md` and `validation-report.md` to
`outputs/investments/`.

The run writes the three files of a Sienna system, `portfolio.json` and
`portfolio_time_series_storage.h5` to `outputs/investments/`. The portfolio covers every model
year, 2021 to 2055. Its discount rate is 0.075, which is the default of `DiscountRate` in the
otoole configuration. Its base year is 2021.

| Portfolio type | Count |
| --- | --- |
| `SupplyTechnology` | 1166 |
| `StorageTechnology` | 93 |
| `AggregateTransportTechnology` | 86 |
| `DemandRequirement` | 78 |
| Time series associations | 38,080 |

The console shows 22 warnings. One of them names 78 pollutants. Each country has its own CO2
pollutant, for example `ATCO2`, and an emission limit on it. A `CarbonCaps` limits the whole
portfolio, so it cannot hold a limit for one country. `extensions.json` holds each limit.

## Solve the dispatch

### Make the PowerSimulations.jl system

Select `translate`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Source framework?` | `sienna` |
| `Destination framework?` | `power-simulations` |
| `Pipeline?` | `sienna-to-power-simulations` |
| `source.system_json_path` | `outputs/operations/system.json` |
| `source.time_series_h5_path` | `outputs/operations/system_time_series_storage.h5` |
| `source.extensions_json_path` | `outputs/operations/extensions.json` |
| `sink[0].system_json_filepath` | `outputs/power_simulations/system.json` |
| `sink[0].h5_output_path` | `outputs/power_simulations/system_time_series_storage.h5` |

Keep the default at the three prompts after them: `system_name`, `base_power` and `frequency`.
Move `decisions.md` and `validation-report.md` to `outputs/power_simulations/`.

### Solve the system

Select `solve`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Model type?` | `sienna` |
| `Path to PowerSimulations.jl system JSON?` | `outputs/power_simulations/system.json` |
| `Network model?` | `copperplate` |
| `Unserved energy?` | `penalised` |
| `Unit commitment treatment?` | `linearised` |
| `HiGHS solver algorithm?` | `simplex` |
| `Presolve?` | `choose` |
| `Run crossover after IPM?` | `choose` |
| `Time limit in seconds?` | Leave it empty. |
| `Output directory?` | `outputs/solved` |

If Julia and the PowerSimulations.jl packages are not installed, the prompt
`Download and continue?` comes before the path prompt. Answer yes. The first solve then
downloads and compiles the packages.

The system has no AC line, so use the network model `copperplate`. The network model `dcp`
needs AC branches. In two countries, `MR` and `GW`, the only producer of gas is a backstop. It
prices the gas of their plants above the penalty of unserved energy, so the solve does not run
them. The answer `penalised` at the `Unserved energy?` prompt lets the solve leave that load
unserved. The translation now leaves these plants out, and reports each one.

The solve covers 96 hours: four representative days of 24 hours, one for each season of 2021.
The run gives this result:

| Item | Value |
| --- | --- |
| Run status | `SUCCESSFULLY_FINALIZED` |
| HiGHS model status | `Optimal` |
| Objective | 1,541,142,182 USD, which is 1.54114 × 10⁹ |
| Unserved energy | 1,139.7 MWh: 1,120.8 MWh in `MR` and 18.9 MWh in `GW` |

The solve gives the unserved energy of the 96 modelled hours, and it gives no weight to the
days.

The objective is the cost of the 96 hours, and it gives no weight to the days. It does not
compare with the objective of the published results, which is the discounted cost of 35 years.

## Compare the dispatch with the published results

The AETOS authors publish the results of their scenarios in `AETOS_Runner/results/`. This case
study compares the dispatch with the file `20260123_UNNZv2.csv`.

Select `compare`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `First result's framework?` | `aetos` |
| `Second result's framework?` | `sienna` |
| `aetos.config_path` | `../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml` |
| `aetos.csv_dir` | `../case_study_inputs/aetos/AETOS_Runner/CSVFiles` |
| `aetos.results_csv_path` | `../case_study_inputs/aetos/AETOS_Runner/results/20260123_UNNZv2.csv` |
| `aetos.first_year` | `2021` |
| `User mappings file for aetos?` | `inputs/aetos_mappings.yaml` |
| `sienna.system_json_path` | `outputs/operations/system.json` |
| `sienna.extensions_json_path` | `outputs/operations/extensions.json` |
| `sienna.results_dir` | `outputs/solved` |
| `Output path for summary report?` | `outputs/comparison/comparison_summary.md` |

The console shows `compared results: diffs=1,901`. The report is
`outputs/comparison/comparison_summary.md`.

The compare runs the two results pipelines internally. To keep the two results tables, run the
pipelines by themselves:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline sienna-to-results \
  --override 'source.system_json_path=outputs/operations/system.json' \
  --override 'source.extensions_json_path=outputs/operations/extensions.json' \
  --override 'source.results_dir=outputs/solved' \
  --override 'sink[0].output_dir=outputs/results_sienna'

INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline aetos-to-results \
  --override 'source.config_path=../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml' \
  --override 'source.csv_dir=../case_study_inputs/aetos/AETOS_Runner/CSVFiles' \
  --override 'source.results_csv_path=../case_study_inputs/aetos/AETOS_Runner/results/20260123_UNNZv2.csv' \
  --override 'source.first_year=2021' \
  --override 'sink[0].output_dir=outputs/results_aetos' \
  --user-mappings-path inputs/aetos_mappings.yaml
```

Each pipeline writes `results.parquet` to its output directory. `sienna-to-results` writes four
warnings. Three come from the PyPSA mapping that it runs inside. They name the 24 bounded gas
plants, the plant `ZWBMCHPH1` and the 85 bounds of the fuel links. The fourth names the 156
conversion lines, which have no `production` or `installed_capacity` row. This Python code gives the 2021
totals. A row with no category is a line, or a pollutant for `emissions`:

```python
import polars as pl

for side in ("results_aetos", "results_sienna"):
    table = pl.read_parquet(f"outputs/{side}/results.parquet")
    print(
        side,
        table.filter(pl.col("timestamp").dt.year() == 2021)
        .group_by("variable", pl.col("category").is_null().alias("has_no_category"))
        .agg(pl.col("value").sum())
        .sort("variable", "has_no_category"),
    )
```

The values are in MW, MWh and t. These are the 2021 totals:

| Item | Published | Sienna dispatch |
| --- | --- | --- |
| Installed capacity of the generators and the storages | 1,397.2 GW | 1,418.2 GW |
| Installed capacity of the lines | 171.0 GW | 171.0 GW |
| Production of the generators and the storages | 4,102.8 TWh | 3,732.4 TWh |
| Trade, which is the production of the lines | 389.5 TWh | 796.9 TWh |
| Emissions | 1,459.1 Mt | 849.7 Mt |

The Sienna dispatch covers 96 hours. The results pipeline multiplies each hour by the weight of
its day, so each Sienna value is a value for the year.

These are the production totals of the categories with the largest differences:

| Category | Published | Sienna dispatch |
| --- | --- | --- |
| `gas-combined-cycle` | 547.9 TWh | 209.1 TWh |
| `coal` | 568.2 TWh | 737.6 TWh |
| `gas-steam` | 118.2 TWh | 54.6 TWh |
| `oil-steam` | 102.4 TWh | 51.2 TWh |
| `nuclear` | 943.8 TWh | 942.3 TWh |
| `hydro` | 748.8 TWh | 742.3 TWh |
| `wind-onshore` | 452.7 TWh | 446.0 TWh |
| `solar` | 209.7 TWh | 209.3 TWh |
| `pumped-storage` | 48.1 GWh | 9.4 TWh |

[What the numbers do not cover](#what-the-numbers-do-not-cover) gives the cause of each large
difference.

## Solve the dispatch with PyPSA

The `sienna-to-pypsa` pipeline turns the Sienna system into a PyPSA network. A PyPSA network
has attributes for some values that a Sienna system has no field for, for example an annual
energy bound, the cost of a line, and the fuels that are not electricity. This section solves
that network and compares three results: the published results, the Sienna dispatch and the
PyPSA dispatch.

We did the runs of this section on 2026-11-05, on the branch
`osemosys-stack/17-aetos-case-study`. They read the files of [Translate the model into a Sienna system](#translate-the-model-into-a-sienna-system)
and the Sienna solve of [Solve the dispatch](#solve-the-dispatch).

### Make the PyPSA network

Select `translate`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Source framework?` | `sienna` |
| `Destination framework?` | `pypsa` |
| `Pipeline?` | `sienna-to-pypsa` |
| `source.system_json_path` | `outputs/operations/system.json` |
| `source.time_series_h5_path` | `outputs/operations/system_time_series_storage.h5` |
| `source.extensions_json_path` | `outputs/operations/extensions.json` |
| `sink[0].output_path` | `outputs/pypsa/network.nc` |
| `sink[1].output_path` | `outputs/pypsa/extensions.json` |
| `sink[1].indent` | Keep the default, `2`. |

Move `decisions.md` and `validation-report.md` to `outputs/pypsa/`.

tz-oss-interop writes three warnings:

- One names the 24 gas plants below.
- One names the plant `ZWBMCHPH1`. Its fuel bus is not in the network, so it stays a
  generator.
- One names the 85 annual bounds of the pipelines and the LNG terminals, which a link does not
  hold.

PyPSA writes one `FutureWarning` about the string type of pandas. The network holds 668 buses,
601 generators, 115 storage units, 120 loads and 1,015 links, over the 96 hours of the Sienna
system. 248 buses hold electricity. The links are 205 for the 113 transport lines, 156 for the
conversions, 127 for the fuels and 527 for the plants. It also holds these values of `extensions.json`:

- 420 buses hold a fuel that is not electricity, for example `REGION1/DENG`, the gas of `DE`.
  423 generators supply those fuels, 42 loads take the gas demand, and 127 links are the
  pipelines and the LNG export terminals.
- 527 gas, coal, oil and biomass plants become links that draw their fuel from its bus. Each
  link pays the cost of the plant without its fuel, and the network prices the fuel.
- The yearly fixed charge of 157 generators, 26 storage units and the 527 plant links is their
  `fom_cost`, because the snapshots count for 8,760.5 h, one whole year. No component with a
  fixed charge is extendable, and PyPSA adds the fixed charge of a component that it cannot
  build to no variable. So the fixed charges do not change the objective.

- 24 gas plants state an `e_sum_min` for 2021, 450.6 TWh in total. This is the
  `TotalTechnologyAnnualActivityLowerLimit` of the model. A PyPSA link has no `e_sum_min`, so
  these plants stay generators, and they pay the Sienna price of their gas. The warning names
  three of them.
- Each link of a transport line has a `marginal_cost` of 10.00 USD for each MWh and an
  `efficiency` of 0.95.
- 92 of the 113 lines flow both ways. Each of them becomes two one-way links, for example
  `ATELCHPH1` and `ATELCHPH1 reverse`, so a flow loses energy in each direction.
- The snapshot weightings give each hour the weight of its day. The `objective` and the
  `generators` weightings add up to 8,760.55 hours.

### Solve the network

Select `solve`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Model type?` | `pypsa` |
| `Path to PyPSA network?` | `outputs/pypsa/network.nc` |
| `Output directory?` | `outputs/solved_pypsa` |
| `Start date?` | Leave it empty. |
| `End date?` | Leave it empty. |
| `Unit commitment treatment?` | `linearised` |
| `How much of the range does one solve cover?` | `year` |
| `Unserved energy?` | `penalised` |
| `Days to solve past the end of each window and then discard?` | `0` |

The answer `year` puts the 96 hours in one window, so PyPSA applies each annual bound one time.
A shorter window applies the bound to each window. The answer `penalised` lets the solve leave
load unserved in `MR` and `GW`, as in the Sienna solve.

The run gives this result:

| Item | Value |
| --- | --- |
| Status | `optimal` |
| Objective | 5,545,908,545 USD, which is 5.54591 × 10⁹ |
| Unserved energy | 217,034 MWh: 211,581 MWh at `REGION1/MRE3` and 5,452.96 MWh at `REGION1/GWE3` |
| Time | 48.5 s |
| Peak memory | 1.6 GB |

The summary line is `[OK]  status=optimal  objective=5.54591e+09  unserved_energy=217034 MWh`.
The PyPSA solve counts each hour of unserved energy for the hours that its weighting gives, so
this value is for the year. The Sienna solve counts the 96 modelled hours only.
The conversion lines lose about 398 TWh in the year, so the plants make that much more, and
`MR` and `GW` leave more load unserved than in the Sienna solve.
Every bus of a fuel balances, so no gas, coal or oil goes unserved. The objective is higher than
the objective of the network with no fuels, 1.84617 × 10⁹ USD, because it pays for the gas that
the 42 gas loads take.

The two dispatch objectives do not compare directly. Each is the operating cost of the 96
hours with no weight for the days, plus 10,000 USD for each MWh of unserved energy. The PyPSA
objective also pays for the fuels, and the gas demand, that the Sienna system does not hold.
With no fuels, the PyPSA objective was 1.84617 × 10⁹ USD, 20 % higher than the Sienna
objective, because PyPSA pays the cost of the lines and meets the annual bounds. The PyPSA
solve is about 4.6 times faster than the Sienna solve.

### Turn the solve into the results format

Do this command:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline pypsa-to-results \
  --override 'source.path=outputs/solved_pypsa/network.nc' \
  --override 'source.extensions_json_path=outputs/pypsa/extensions.json' \
  --override 'sink[0].output_dir=outputs/results_pypsa'
```

The run writes one warning: the records of the 156 conversion lines mark them with
`is_conversion`, so they have no `production` or `installed_capacity` row, and `decisions.md`
names each one. A sidecar with no mark, or a run with no sidecar, counts them as production
and trade instead, and the run then warns that the lines inside one location state no mark.
As `sienna-to-results` does, it multiplies each hour by the weight of
its day. It adds the flow of a reverse link to the trade of its line. It gives the
installed capacity of a generator as `p_nom`, which is the `base_power` of the Sienna plant,
and of a plant link as `p_nom` × `efficiency`, the same value. A generator, a link and a load
of a fuel that is not electricity have no `production`, `dispatch`, `flow` or `load` row,
because the results format counts electricity, as the published `production` does. The
`emissions` count each component with a rate: a fuel supply for each MWh of fuel, a plant link
for its own rate, and a pipeline for each MWh that goes in.

### Compare the three results

Select `compare`. Give the answers of
[Compare the dispatch with the published results](#compare-the-dispatch-with-the-published-results),
with these changes:

| Prompt | Answer |
| --- | --- |
| `Second result's framework?` | `pypsa` |
| `pypsa.path` | `outputs/solved_pypsa/network.nc` |
| `pypsa.extensions_json_path` | `outputs/pypsa/extensions.json` |
| `Output path for summary report?` | `outputs/comparison_pypsa/comparison_summary.md` |

The three `sienna.` prompts do not come. The console shows `compared results: diffs=1,901`.

Select `compare` again. Give `sienna` as the first framework and `pypsa` as the second. Give
the `sienna.` and the `pypsa.` answers above, and the output path
`outputs/comparison_sienna_pypsa/comparison_summary.md`. The console shows
`compared results: diffs=113,970`.

The hourly `flow` rows of the two dispatches join for each of the 269 lines: the 113 transport
lines and the 156 conversion lines.

To get the totals, add `"results_pypsa"` to the sides of the Python code in
[Compare the dispatch with the published results](#compare-the-dispatch-with-the-published-results).
These are the 2021 totals:

| Item | Published | Sienna dispatch | PyPSA dispatch |
| --- | --- | --- | --- |
| Installed capacity of the generators and the storages | 1,397.2 GW | 1,418.2 GW | 1,418.2 GW |
| Installed capacity of the lines | 171.0 GW | 171.0 GW | 171.0 GW |
| Production of the generators and the storages | 4,102.8 TWh | 3,732.4 TWh | 4,139.3 TWh |
| Trade, which is the production of the lines | 389.5 TWh | 796.9 TWh | 376.9 TWh |
| Emissions | 1,459.1 Mt | 849.7 Mt | 1,702.5 Mt |
| Unserved energy | none | 1,139.7 MWh in the 96 modelled hours | 217,034 MWh for the year |

The installed capacity of each of the 820 components and the 113 transport lines differs by
less than 0.0002 % between the two dispatches. It includes the 21 import generators, 37.8 GW. The record of a
conversion line marks it with `is_conversion`, so the results give it no production and no
installed capacity, as the published results do, and each results run warns once about the
156 lines. The Sienna solve is `copperplate` with a lossless HVDC formulation,
so the conversion lines change nothing in it: its production is the same as before each
conversion became a line.

These are the production totals of the categories with the largest differences:

| Category | Published | Sienna dispatch | PyPSA dispatch |
| --- | --- | --- | --- |
| `gas-combined-cycle` | 547.9 TWh | 209.1 TWh | 543.4 TWh |
| `coal` | 568.2 TWh | 737.6 TWh | 756.5 TWh |
| `gas-steam` | 118.2 TWh | 54.6 TWh | 103.3 TWh |
| `gas-turbine` | 56.5 TWh | 9.3 TWh | 62.2 TWh |
| `oil-steam` | 102.4 TWh | 51.2 TWh | 56.9 TWh |
| `other-gas` | 54.7 TWh | 7.4 TWh | 3.2 TWh |
| `nuclear` | 943.8 TWh | 942.3 TWh | 928.7 TWh |
| `biomass` | 134.5 TWh | 139.9 TWh | 115.7 TWh |
| `hydro` | 748.8 TWh | 742.3 TWh | 749.8 TWh |
| `pumped-storage` | 48.1 GWh | 9.4 TWh | 0.6 TWh |
| `import` | none | 5.1 TWh | 5.5 TWh |

### What PyPSA removes, and what remains

To measure each cause alone, we solved diagnostic copies of the network. A script outside
tz-oss-interop changed one set of attributes in each copy. We did these runs on 2026-10-19,
with the code of that date. The table and the four causes below give the values of those runs. The copies come from an earlier
run of the same branch, with no fuels that are not electricity and with no conversion lines,
whose network gave the objective 1.84617 × 10⁹ USD and 1,141.1 MWh of unserved energy.

| Run | Objective | Trade | Emissions | `gas-combined-cycle` | `coal` |
| --- | --- | --- | --- | --- | --- |
| Sienna dispatch | 1.53338 × 10⁹ USD | 814.7 TWh | 845.5 Mt | 217.3 TWh | 735.1 TWh |
| PyPSA, with no annual bounds, and lines with no cost and no loss | 1.52715 × 10⁹ USD | 872.8 TWh | 838.4 Mt | 216.6 TWh | 730.6 TWh |
| PyPSA, with no annual bounds | 1.61018 × 10⁹ USD | 405.2 TWh | 857.8 Mt | 214.6 TWh | 740.3 TWh |
| PyPSA, with lines with no cost and no loss | 1.77078 × 10⁹ USD | 875.4 TWh | 737.0 Mt | 512.4 TWh | 505.7 TWh |
| PyPSA dispatch, with no fuels | 1.84617 × 10⁹ USD | 400.1 TWh | 759.9 Mt | 510.3 TWh | 526.5 TWh |
| PyPSA dispatch, with the fuels and no conversion lines | 5.11255 × 10⁹ USD | 399.8 TWh | 1,441.5 Mt | 490.7 TWh | 527.7 TWh |
| PyPSA dispatch, as translated | 5.54311 × 10⁹ USD | 376.9 TWh | 1,702.1 Mt | 546.0 TWh | 756.3 TWh |
| Published | none | 389.5 TWh | 1,459.1 Mt | 547.9 TWh | 568.2 TWh |

The second row applies what the Sienna dispatch applies. It agrees with the Sienna dispatch to
0.4 % in the objective, 0.1 % in production and 1 % in emissions. Thus the PyPSA network
carries the Sienna system correctly. The trade differs by 58 TWh, because many flows have
the same cost when a line has no cost and no loss.

PyPSA removes four causes:

- **The annual activity bounds.** The 24 gas plants make 451.73 TWh in PyPSA, 78.30 TWh in
  Sienna and 452.6 TWh in the published results. With the bounds, `gas-combined-cycle` makes
  about 296 TWh more, `coal` makes about 214 TWh less, and the emissions are about 98 Mt
  lower.
- **The cost and the loss of the lines.** The trade is 400.1 TWh in PyPSA, 815.2 TWh in Sienna
  and 389.5 TWh in the published results. With the cost and the loss, the trade is about
  475 TWh lower. The lines lose 21.1 TWh in the year.
- **The emission scope.** The network holds the fuels, so each fuel supply emits as it does
  in OSeMOSYS. The emissions are 1,441.5 Mt, against 759.9 Mt with no fuels and 1,459.1 Mt
  published. Of the 699.2 Mt gap with no fuels, 681.5 Mt closes. The electricity production
  and the trade change by less than 0.1 %.

- **The conversion losses.** Each conversion between two electricity fuels of one country is
  a line with its loss. The 156 conversion lines lose 398.1 TWh in the year. The production is
  4,140.2 TWh, 37.3 TWh above the published production, where it was 358.3 TWh below with no
  conversion lines. The Sienna dispatch still applies no loss, so its production stays
  370.3 TWh below.

These causes remain:

- **The unserved energy.** `MR` and `GW` have unserved energy: 1,139.7 MWh in the 96 modelled
  hours in Sienna, and 217,034 MWh for the year in PyPSA. PyPSA must also cover the conversion
  losses. The only
  producer of the gas of the two countries is a backstop with no capacity in 2021.
  [The comparison report](aetos-comparison.md#the-sienna-dispatch) gives the cause.
- **The emissions.** The emissions are 243.3 Mt higher than published. `coal` makes 756.5 TWh
  against 568.2 TWh published, and `oil-steam` and `other-gas` make less. The negative
  emissions of `UACO2` and `ALCO2`, which the gas pipelines from outside the model state, are
  109.6 Mt smaller than published, for example `UACO2` is −48.71 Mt against −128.72 Mt.
  [The comparison report](aetos-comparison.md#the-pypsa-dispatch) gives the two causes of the
  extra coal and the extra emissions.
- **The imports from outside the model.** The 21 import generators make 5.5 TWh in PyPSA and
  5.1 TWh in Sienna. The 21 lines that import from outside the model carry 69.4 TWh in the
  published results. `HUELUAPH1` alone carries 16.0 TWh. A test copy of the PyPSA network
  forces each import generator to its published import, 69.6 TWh in total. Its objective rises
  by 20.2 million USD, which is 0.32 USD for each extra MWh. The import costs 135 USD/MWh, and
  the plants that it replaces cost almost as much. So the dispatch has many solutions of almost
  the same cost, and the solver chooses one with little import.
- **The storage cycle.** Pumped storage makes 0.6 TWh in PyPSA, 9.4 TWh in Sienna and
  48.1 GWh in the published results. Its capacity is 42.9 GW in each dispatch against
  51.6 GW published. AETOS states no `StorageLevelStart`, so each storage starts empty, and
  each MWh of its output comes from energy that it takes in during the 96 hours.

We did not measure the cause of the storage output, or of the low output of `oil-steam` and
`other-gas`.

## Write the Sienna system back as an OSeMOSYS model

The `sienna-to-osemosys-csv` pipeline reads a Sienna system and its `extensions.json` sidecar
and writes an otoole CSV model again. This section writes the system of
[Translate the model into a Sienna system](#translate-the-model-into-a-sienna-system) back, reads
the written model with `stage_osemosys_csv`, and gives the difference of each parameter against
the AETOS input.

We did the runs of this section again on 2026-11-30, on the branch
`issue-188-emit-osemosys-csv` of tz-oss-interop, after the leg stopped writing the emission of
a fuel at the plant that burns it. They read the three files of `outputs/operations/`. Get the AETOS input as
[Get the input](#get-the-input) says, and make the project and the mappings file as
[The mappings file](#the-mappings-file) says.

### Write the model

Do this command in the `aetos` directory:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline sienna-to-osemosys-csv \
  --override 'source.system_json_path=outputs/operations/system.json' \
  --override 'source.time_series_h5_path=outputs/operations/system_time_series_storage.h5' \
  --override 'source.extensions_json_path=outputs/operations/extensions.json' \
  --override 'sink[0].output_config_path=outputs/round_trip/model/config.yaml' \
  --override 'sink[0].output_csv_dir=outputs/round_trip/model/csv' \
  --override 'sink[0].output_mappings_path=outputs/round_trip/osemosys_mappings.yaml' \
  --override 'sink[0].wants_every_parameter=true'
```

`wants_every_parameter` asks the sink for every parameter of the canonical schema, which is 82,
and not for the 54 of OSeMOSYS v1.0.1 alone. The run writes 41 CSV files, the otoole
configuration and the mappings file to `outputs/round_trip/`. The CSV files are 118 MB.

The run writes six warnings to the console, and `decisions.md` holds one event for each record
and each field that reaches no row.

The validator `sienna_fuel_supply` runs before the sink and reports nothing, so
`validation-report.md` holds "No validation issues found". Each fuel of the system has a
producer, because the forward leg relays each producer of the source model through
`extensions.json`.

### Read the written model again

tz-oss-interop reads the model that it writes. This run proves that, and
[Solving the written model](#solving-the-written-model) states what the OSeMOSYS toolchain does
with the same files:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline osemosys-csv-to-canonical \
  --override 'source.config_path=outputs/round_trip/model/config.yaml' \
  --override 'source.csv_dir=outputs/round_trip/model/csv' \
  --override 'sink[0].output_dir=outputs/canonical_out' \
  --user-mappings-path outputs/round_trip/osemosys_mappings.yaml
```

The run gives exit code 0 and no warning. The two warnings of the AETOS staging do not come, so
every written file answers a canonical parameter and every technology of the written model gets
a kind.

The mappings file that the sink writes states the units of the written values and nothing else.
To translate the written model into a Sienna system again, add the `objects:` and the `carriers:`
rows of [The mappings file](#the-mappings-file) to it.

To get the counts below, stage the AETOS input beside the written model:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline osemosys-csv-to-canonical \
  --override 'source.config_path=../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml' \
  --override 'source.csv_dir=../case_study_inputs/aetos/AETOS_Runner/CSVFiles' \
  --override 'sink[0].output_dir=outputs/canonical_in' \
  --user-mappings-path inputs/aetos_mappings.yaml
```

### What the round trip gives

| Part of the canonical stage | AETOS input | Round trip output |
| --- | --- | --- |
| Sets | 11 | 11 |
| Parameters with a file | 54 | 30 |
| Parameter rows | 1,024,108 | 3,170,453 |
| Extension tables | 159 | 0 |

The written model holds three times the rows of the input and fewer parameters. Two rules give
most of that difference. The input states 16 timeslices and the output states 96, which is one
timeslice for each hour of the four representative days. And the output states the value of the
operations year in each of the 35 years, where the input states a value for each year that it
names.

These are the members of each set:

| Set | AETOS input | Round trip output |
| --- | --- | --- |
| `REGION` | 1 | 1 |
| `YEAR` | 35 | 35 |
| `SEASON` | 4 | 4 |
| `DAYTYPE` | 1 | 1 |
| `TIMESLICE` | 16 | 96 |
| `DAILYTIMEBRACKET` | 4 | 24 |
| `FUEL` | 804 | 697 |
| `TECHNOLOGY` | 3158 | 1753 |
| `STORAGE` | 125 | 26 |
| `EMISSION` | 163 | 85 |
| `MODE_OF_OPERATION` | 2 | 2 |

Each set holds the members that the written parameters name, so a fuel, a technology, a storage
or a pollutant that no component of the Sienna system and of its sidecar holds is absent.

The 1753 technologies of the written model are the components of the Sienna system and of its
sidecar, one technology for each:

- 794 are the Sienna generators, of which 21 are the import generators of a transport line;
- 511 are `generator` records of the sidecar that no Sienna generator holds, which are the
  producers of the fuels that are not electricity;
- 269 are the Sienna lines, which are the 113 transport lines and the 156 conversions;
- 127 are the `conversion` records of the sidecar;
- 52 are the charging technology and the discharging technology of each of the 26 storages.

### How each value compares

The comparison below reads the two canonical stages, `outputs/canonical_in` and
`outputs/canonical_out`, and compares the operations year, 2021. The AETOS value converts to the
unit of the written model two ways:

- with the `units:` block of `inputs/aetos_mappings.yaml`, which is GW, PJ, million USD and Mt;
- and, for a capacity and for a cost of one unit of capacity, with the `CapacityToActivityUnit`
  of the technology, which AETOS states as 31.536 for an electricity technology and leaves at
  its default of 1 for a technology of another fuel. One unit of capacity of such a technology
  is 1 PJ of activity in a year, which is 31.71 MW.

The comparison covers each row whose key both models hold. A key that only one of the two holds
is in [The difference of each parameter](#the-difference-of-each-parameter) below.

**Every row that both models hold agrees exactly after that conversion, except the rows of four
causes.** These are the four:

| Cause | Rows of 2021 that it moves |
| --- | --- |
| The output ratio of the fuel that rates a record comes back as 1, and each value of that record carries the quotient. 16 gas import pipelines state 0.99. | 16 of `OutputActivityRatio`, 13 of `ResidualCapacity`, 16 of `CapitalCost`, 16 of `FixedCost`, 16 of `VariableCost`, 32 of `EmissionActivityRatio` |
| The variable cost carries the emission penalty of each pollutant, because the forward leg wrote the two as one cost. Each such row equals the cost of the activity plus the penalty, to the last digit. | 204 of 1,349 `VariableCost` |
| The emission limit is the limit less the exogenous emission. Each such row equals that difference exactly. | 41 of 78 `AnnualEmissionLimit` |
| The weight of each hour of a representative day rounds, so the annual demand that the leg reads back from the hourly load is between 0.99975 and 0.99991 of the demand that went in. | 78 `SpecifiedAnnualDemand`, 42 `AccumulatedAnnualDemand` |

Every electricity technology of AETOS states an output ratio of 1, so the first cause moves no
row of the electricity side. The storage link is 1 in both models, so it moves no row either.

### The difference of each parameter

The table counts the rows of each parameter over every year of the stage. The difference
column names the cause, and
[The way back to OSeMOSYS](../translation_mappings/osemosys-to-sienna-gap-analysis.md#the-way-back-to-osemosys)
holds one entry for each cause.

| Parameter | AETOS input | Round trip output | The difference and its cause |
| --- | --- | --- | --- |
| `AccumulatedAnnualDemand` | 2,730 | 1,470 | 42 of the 78 gas demands come back, each as 0.99990 of its value. The other 36 state 0, which is the default of the parameter. |
| `AnnualEmissionLimit` | 2,730 | 2,730 | Each limit is the limit of the input less its exogenous emission. |
| `AnnualExogenousEmission` | 2,730 | 0 | No row. `AnnualEmissionLimit` holds it. |
| `AvailabilityFactor` | 46,025 | 0 | No row. The forward leg folded the factor of the year into the rating of the component, and the written model states the share of each hour as `CapacityFactor`. |
| `CapacityFactor` | 269,920 | 2,594,830 | 773 technologies over 96 timeslices, against 482 technologies over 16. The output states the hourly share where the input states the share of a timeslice. |
| `CapacityToActivityUnit` | 2,204 | 0 | No row. The written configuration states the default 8760, which is the activity of one MW in a year. |
| `CapitalCost` | 85,050 | 35,560 | 1,016 technologies in all 35 years. 950 rows of 2021 share a key with the input, of which 934 match it exactly and 16 carry the quotient of the rating ratio. The other 66 rows name a mode that travels as a record of its own, `<name>_mode<mode>`, and each one repeats the cost of its base technology. |
| `CapitalCostStorage` | 4,340 | 910 | The 26 storages that reach the system, in all 35 years. |
| `Conversionld` | 16 | 96 | One row for each of the 96 timeslices. |
| `Conversionlh` | 16 | 96 | One row for each of the 96 timeslices, each at its own hour bracket. |
| `Conversionls` | 16 | 96 | One row for each of the 96 timeslices. |
| `DaySplit` | 140 | 840 | 24 brackets of one hour each, in all 35 years. Each value is 1 / 8760 and the input states the share of the bracket that it holds. |
| `DaysInDayType` | 0 | 140 | The input states no row and takes the default. The leg writes the days of each season and day type that the `representative_period` record states. |
| `EmissionActivityRatio` | 31,080 | 20,475 | 585 components in all 35 years. 453 rows of 2021 share a key with the input, of which 421 match it exactly and 32 carry the quotient of the rating ratio. The other 132 rows name a mode that travels as a record of its own. No row names a plant that draws its fuel from a bus, which [The emission of a fuel comes back at its producer](#the-emission-of-a-fuel-comes-back-at-its-producer) states. |
| `EmissionsPenalty` | 1,050 | 0 | No row. `VariableCost` holds it. |
| `FixedCost` | 71,295 | 32,830 | 938 technologies in all 35 years. 872 rows of 2021 share a key with the input, of which 856 match it exactly and 16 carry the quotient of the rating ratio. The other 66 rows name a mode, as `CapitalCost` does. |
| `InputActivityRatio` | 74,760 | 37,485 | 1,071 flows in all 35 years. 184 rows of 2021 name a flow that the input does not name under that key: the 26 charging technologies, 66 modes and the flow back of 92 lines. The flow back takes the first mode name that the held mode and the record do not claim, and the share of the capacity that its direction carries, so its mode name and its two ratios differ from the input. |
| `OperationalLife` | 2,280 | 977 | 977 technologies, of which 911 match the input exactly. The other 66 name a mode, as `CapitalCost` does. The input states a life for 2,280 technologies, and 1,369 of them reach no component of the system. |
| `OperationalLifeStorage` | 125 | 26 | The 26 storages that reach the system. |
| `OutputActivityRatio` | 120,295 | 63,665 | 1,819 flows in all 35 years. 16 rows of 2021 come back as 1, because they rate their record. 205 rows name a flow that the input does not name under that key: 21 import generators, the 26 discharging technologies, 66 modes and the flow back of 92 lines. |
| `ReserveMargin` | 35 | 25 | The 25 years whose margin is not 1. A margin of 1 is the default of the parameter. |
| `ReserveMarginTagFuel` | 2,730 | 2,730 | No difference. |
| `ResidualCapacity` | 36,749 | 55,895 | 1,597 technologies in all 35 years. 977 rows of 2021 share a key with the input, of which 964 match it exactly and 13 carry the quotient of the rating ratio. The other 620 rows name a component that the input does not name: 21 import generators, 52 storage technologies, 66 modes, and 481 relayed producers that cannot run, each with a capacity of 0. |
| `ResidualStorageCapacity` | 2,590 | 910 | The 26 storages that reach the system, in all 35 years. |
| `SpecifiedAnnualDemand` | 2,730 | 2,730 | Each demand is between 0.99975 and 0.99991 of the demand of the input. |
| `SpecifiedDemandProfile` | 43,680 | 262,080 | 78 fuels over 96 timeslices, against 78 over 16. |
| `TechnologyActivityByModeUpperLimit` | 4,130 | 0 | No row. 98 of the 137 `TotalTechnologyAnnualActivityUpperLimit` rows of 2021 hold the same limit against the whole technology, because the forward leg wrote the limit of the mode as the annual energy bound of the component. |
| `TechnologyActivityDecreaseByModeLimit` | 7,840 | 0 | No row. The parameter limits the fall of the activity of a mode from one year to the next, and a model of one year of values cannot hold it. |
| `TechnologyFromStorage` | 125 | 26 | One row for each of the 26 storages, with the value 1 as the input states it. |
| `TechnologyToStorage` | 125 | 26 | As `TechnologyFromStorage`. |
| `TotalAnnualMaxCapacityInvestment` | 78,400 | 0 | No row in the run that this page measures. The leg now writes a limit of 0 for each technology of a fleet, and no row for the 481 relayed producers, which build. The counts on this page come from a run that predates that change. |
| `TotalAnnualMinCapacity` | 350 | 0 | No row. Each of the 350 rows states 0, which is the default of the parameter. |
| `TotalAnnualMinCapacityInvestment` | 26,040 | 0 | No row. The leg reads no `p_nom_min`. |
| `TotalTechnologyAnnualActivityLowerLimit` | 840 | 48 | The 24 technologies whose record states an annual lower bound, in 2021 and 2022, which are the years that the record names. Each row matches the input. The input states the limit in all 35 years. |
| `TotalTechnologyAnnualActivityUpperLimit` | 1,365 | 137 | Every row is in 2021. 39 of them match the upper limit of the input. The other 98 hold a by-mode limit of the input, of which 33 sit on a technology named `<name>_mode<mode>`, which is a mode that travels as a record of its own. 16 rows carry the quotient of the rating ratio. |
| `TotalTechnologyModelPeriodActivityUpperLimit` | 12 | 0 | No row. The leg reads no horizon bound of a record. |
| `VariableCost` | 99,005 | 50,260 | 1,436 technology modes in all 35 years. 1,349 rows of 2021 share a key with the input: 204 of them carry the emission penalty of their pollutants and 16 carry the quotient of the rating ratio. The other 87 rows are 21 import generators and 66 modes. |
| `YearSplit` | 560 | 3,360 | 96 timeslices in all 35 years. The weights add up to 1.0000623 of the year, against 0.999999999 in the input. |

The other 44 parameters of the canonical schema hold no row on either side.

### The emission of a fuel comes back at its producer

A plant that burns a fuel pays no price for the fuel in the written model. Its `VariableCost` is
the `own_marginal_cost` of its record, which is its own cost without the fuel, and the producer
of the fuel states the price. For example `ATCOCHPH1` writes 2.97 USD/MWh and the coal producer
`ATCO00I00` writes 39.04 USD/MWh.

The emission rate follows the same rule. The forward leg writes the rate of the plant alone in
`own_emission_rates_t_per_mwh` of the record, and that field is empty where the plant states no
rate of its own, which is the case for 411 of the 557 records of a plant that draws a fuel from
a bus. The reverse leg reads `own_emission_rates_t_per_mwh` first, so no plant of this model
gets the rate of its fuel. The producer of the fuel states that rate against the fuel, so an
`AnnualEmissionLimit` of the written model counts the CO2 of each MWh of coal, gas and oil one
time.

`ATCOCHPH1` is one of the 411. The written model gives it no `EmissionActivityRatio` row, and
gives `ATCO00I00` its 0.34056 t/MWh of coal, which is the 0.0946 Mt/PJ that AETOS states. A run
before this rule gave the plant 0.828657 t/MWh of electricity as well, which is 2.43322 MWh of
coal for each MWh of electricity times the rate of the coal producer, and the limit counted the
coal two times.

### Solving the written model

The sections above compare the written model with the AETOS input, value by value. This section
runs the written model in the OSeMOSYS toolchain. We used otoole 1.1.5, the OSeMOSYS GNU
MathProg implementation v1.0.1 and GLPK 5.0, on 2026-12-02 and 2026-12-03.

**otoole reads the written model and writes a GNU MathProg data file from it.** The
configuration declares the 53 core OSeMOSYS parameters that the canonical schema holds and the
11 sets that they key by, with a short name for each of the 6 names that hold more than 31
characters. No technology name and no timeslice name holds a character that GNU MathProg cannot
read. `CapacityFactor` holds 2,597,280 rows, which is one for each of the 96 timeslices of each
of its 27,055 region, technology and year groups, so no data group is short.

This model states 35 years, 1,753 technologies and 96 timeslices, so the GNU MathProg model of
it needs more memory than the machine of this test holds. We cut it to its operations year,
2021. GNU MathProg read the whole data file of that cut with no error, and we stopped it while
it generated the constraints, so this page does not state the size of that model.
[Running the written model in OSeMOSYS](../translation_mappings/translation-from-sienna-to-osemosys.md#running-the-written-model-in-osemosys)
states each rule of the toolchain that the leg obeys.

**The round trip loses the reserve tags of the model, so the solve is infeasible.** The AETOS
model keys `ReserveMarginTagTechnology` by country, in 78 files that the canonical schema names
no table for. `extensions.json` carries component records alone, so nothing carries those tables
back to this leg. The written model tags no technology, every technology keeps the OSeMOSYS
default tag of 0, and no technology can hold the reserve that `ReserveMarginTagFuel` asks for.

We repaired that by hand for the solve below. GLPK built the model of 2021, which holds 268,570
rows and 184,522 columns, and HiGHS 1.14.0 reported it infeasible until `ReserveMarginTagFuel`
held no row. It stays infeasible when only `AnnualEmissionLimit` holds no row, and when only the
two annual activity limits hold no row.

That solve is the first OSeMOSYS dispatch of a model that this leg wrote:

| Item | Published | Sienna dispatch | PyPSA dispatch | The written model |
| --- | --- | --- | --- | --- |
| Production of the generators and the storages in 2021 | 4,102.8 TWh | 3,732.6 TWh | 4,140.2 TWh | 4,224.8 TWh |

The first three columns come from
[The dispatch of 2021](aetos-comparison.md#the-dispatch-of-2021). The written model makes 3.0%
more than the published run, and 2.0% more than the PyPSA dispatch. Three facts limit that
comparison:

- **The run holds no reserve.** `ReserveMarginTagFuel` holds no row in it, as the paragraph
  above states, so no constraint of the solve keeps a reserve. The published run and the Sienna
  run both keep one.

- **The solve builds.** It adds 200.6 GW of generator capacity in 2021. The AETOS input bounds
  investment with 78,400 rows of `TotalAnnualMaxCapacityInvestment`, and the model of that solve
  stated none, so nothing bounded the build. The published run also builds in 2021, because 2021
  is the first year of its horizon. The leg now writes a limit of 0 for each technology of a
  fleet, so a run of the model that it writes today builds only the relayed producers. We have
  not re-run the solve under that change, so every number on this page is the free build run.
- **The run holds one year.** The written model states 35 years, and we cut it to 2021 so that
  GLPK could build it in the memory of one machine.

A run that forbids every build is infeasible, and so is a run that allows a build only where the
model states no capacity. The fleet that the written model states therefore does not meet the
demand that it states on its own.

**The storages of the written model charge and discharge.** This model states 4 seasons, 1 day
type and 24 daily time brackets of its own, so GNU MathProg generates every storage constraint of
OSeMOSYS v1.0.1. `SC5_MaxChargeConstraint` and `SC6_MaxDischargeConstraint` bound the charge and
the discharge of each storage by `StorageMaxChargeRate` and `StorageMaxDischargeRate`, whose
default is 0.

We measured both, on the same 2021 cut, the same configuration and the same solver. Both runs
hold the one repair that "What the OSeMOSYS toolchain does with the written model" above states:
`ReserveMarginTagFuel` holds no row, because the written model tags no technology and the solver
reports the model infeasible while that parameter holds its rows. The run with the two rate
parameters is the model that the leg writes today, under that repair. The run without them
removes the two rate files from that same model and changes nothing else:

| What we measured | Unit | The written model | The same model with no rate |
| --- | --- | --- | --- |
| Energy that the 26 storages take in | TWh | 44.6 | 0.0 |
| Energy that the 26 storages put out | TWh | 37.0 | 0.0 |
| Production of the generators | TWh | 4,153.7 | 4,144.4 |
| Emissions | Mt | 897.7 | 903.2 |

The storages put out the energy that they take in, times the efficiency of their discharge. The
charge is the energy that arrives in the storages and the production is what they put on the bus,
so the electricity that they draw off the bus is above the charge by the loss of the charge.
The generators supply 9.3 TWh more and the model emits 5.5 Mt less, because a storage that runs
moves energy from an hour of a cheap plant to an hour of a costly one. The production of the
generators above counts the technologies whose names the Sienna generators and storages hold, which
is not the basis of the 4,224.8 TWh in the table above, so the two numbers do not compare.

**A run that pins the fleet does not suit this model.** The test of the three PLEXOS case
studies that solve wrote one `TotalAnnualMaxCapacity` row for each technology, equal to its
`ResidualCapacity`, so that the solve held the fleet of the source model. The leg now writes
`TotalAnnualMaxCapacityInvestment` of 0 instead, which holds the same fleet without the hand
repair.
[Solving the written model](../translation_mappings/translation-from-sienna-to-osemosys.md#solving-the-written-model)
states that repair. The fuel supply technologies of AETOS carry no residual capacity, because the
published model builds them. Such a run therefore takes 4,268.4 TWh of its 11,418.8 TWh from the
priced technologies that stand for unserved energy. The free build run above is the run that this
model wants.

### What the AETOS round trip does not exercise

- **A reservoir.** The forward leg writes no `HydroReservoir` and no `HydroTurbine` for this
  model, so the round trip does not reach the reservoir group of the reverse leg. The 89 hydro
  plants of the system are `HydroDispatch` generators.
- **A trade route.** The leg writes a `TradeRoute` row for a cross-region `conversion` record.
  AETOS has one region, and each transport technology of AETOS comes back as a technology of two
  modes, so no record of this system reaches the trade group. A Sienna system that came from
  PyPSA, whose lines cross two Sienna areas, needs the trade group instead.
- **A parameter outside OSeMOSYS v1.0.1.** The run asks the sink for all 82 parameters of the
  canonical schema. Every parameter that this leg builds comes from OSeMOSYS v1.0.1, so the sink
  leaves none out and a run that asks for the core 54 writes the same model.

## Expand the portfolio

### The full model

Make the document that PowerSystemsInvestments.jl reads. Do this command:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline sienna-to-power-systems-investments \
  --override 'source.portfolio_json_path=outputs/investments/portfolio.json' \
  --override 'source.system_json_path=outputs/investments/system.json' \
  --override 'source.time_series_h5_path=outputs/investments/system_time_series_storage.h5' \
  --override 'source.extensions_json_path=outputs/investments/extensions.json' \
  --override 'sink[0].portfolio_path=outputs/investments_psi/portfolio.json' \
  --override 'sink[0].h5_output_path=outputs/investments_psi/portfolio_base_system_time_series.h5'
```

The run writes `portfolio.json`, its base system and `portfolio_series.json` to
`outputs/investments_psi/`. Then select `solve`, and give the answers of
[A subset of the model](#a-subset-of-the-model) below, with three changes:

- At `Path to the PowerSystemsInvestments portfolio JSON?`, give
  `outputs/investments_psi/portfolio.json`.
- At `Time limit in seconds?`, give `3600`.
- At `Output directory?`, give `outputs/investments_expanded`.

The full model does not solve in 16 GB of memory. We tried it one time, with the answers
above:

- The solve read the portfolio and started to build the problem 11 minutes after the start.
- The build of the problem took 2,543 seconds, which is 42 minutes. The memory then held 9.8 GB.
- After the build, the memory went up by about 3 GB each minute. We stopped the run at 14.5 GB,
  after 55 minutes, to keep the computer usable. The peak memory was 15.1 GB.
- HiGHS did not start. Thus the time limit of 3600 seconds did not apply.

We did this try on 2026-10-16, on a computer with 8 cores and 16 GB of memory. The runs of
2026-11-03 and 2026-11-05 did not try the full model, because their computer has 8 GB of memory.

The problem holds 35 investment periods, one for each model year, and 1,345 candidate
technologies. The subset below holds 3 periods and 5 countries. To expand the full model, use a
computer with much more memory, or give fewer years at the `step[0].years` prompt of the
portfolio translation.

### A subset of the model

This subset holds five countries, `DE`, `FR`, `ES`, `IT` and `PT`, and three years, 2025, 2030
and 2035. Select `translate`. Give the answers of
[the portfolio translation](#translate-the-model-into-a-sienna-investments-portfolio), with
these changes:

| Prompt | Answer |
| --- | --- |
| `step[0].locations` | `DE, FR, ES, IT, PT` |
| `step[0].years` | `2025, 2030, 2035` |
| `sink[0].output_system_json_file_path` | `outputs/subset/system.json` |
| `sink[1].output_path` | `outputs/subset/portfolio.json` |

The portfolio holds 92 `SupplyTechnology`, 7 `StorageTechnology`, 2
`AggregateTransportTechnology` and 5 `DemandRequirement`. The two transport technologies are
`ESELFRPH1` and `ESELPTPH1`. The scope step keeps no component whose location is outside the
scope, because the `objects:` rows give each fuel and each storage its country.

Select `translate` again. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Source framework?` | `sienna` |
| `Destination framework?` | `power-systems-investments` |
| `Pipeline?` | `sienna-to-power-systems-investments` |
| `source.portfolio_json_path` | `outputs/subset/portfolio.json` |
| `source.system_json_path` | `outputs/subset/system.json` |
| `source.time_series_h5_path` | `outputs/subset/system_time_series_storage.h5` |
| `source.extensions_json_path` | `outputs/subset/extensions.json` |
| `source.portfolio_time_series_h5_path` | Leave it empty. |
| `sink[0].portfolio_path` | `outputs/subset_psi/portfolio.json` |
| `sink[0].h5_output_path` | `outputs/subset_psi/portfolio_base_system_time_series.h5` |

Keep the default at every other prompt. The console shows ten warnings. They say that:

- the package holds the existing capacity of 120 technologies constant;
- the package reads no profile for 60 supply technologies;
- the package gives no operations to the 8 years between the periods;
- the plan has no technology for 17 existing components: 10 conversion lines, 2 lines and 5
  pumped storages, so their capacity is left out.

Select `solve`. Then give these answers:

| Prompt | Answer |
| --- | --- |
| `Model type?` | `sienna-investments` |
| `Path to the PowerSystemsInvestments portfolio JSON?` | `outputs/subset_psi/portfolio.json` |
| `Balance model?` | `multi-region` |
| `Investment treatment?` | `continuous` |
| `Discount rate?` | Leave it empty. The solve then uses the rate of the portfolio, 0.075. |
| `HiGHS solver algorithm?` | `simplex` |
| `Presolve?` | `choose` |
| `Run crossover after IPM?` | `choose` |
| `Time limit in seconds?` | Leave it empty. |
| `Output directory?` | `outputs/subset_expanded` |

If the PowerSystemsInvestments.jl packages are not installed, the prompt
`Download and continue?` comes first. Answer yes.

The solve gives the run status `SUCCESSFULLY_FINALIZED` and the objective 150,999,092,979 USD,
which is 1.50999 × 10¹¹. This is 4.75 times the objective of the run of 2026-10-16, whose
subset held no storage and no fuel other than electricity and gas. We did not measure how much
of the change each of the two causes gives.

Turn the solve into the results format:

```bash
INTEROP_LOG_LEVEL=WARNING uv run interop headless_cli --pipeline power-systems-investments-to-results \
  --override 'source.results_dir=outputs/subset_expanded' \
  --override 'source.series_json_path=outputs/subset_psi/portfolio_series.json' \
  --override 'sink[0].output_dir=outputs/results_expansion_subset'
```

Then select `compare`, and give these answers:

| Prompt | Answer |
| --- | --- |
| `First result's framework?` | `power-systems-investments` |
| `Second result's framework?` | `aetos` |
| `power-systems-investments.results_dir` | `outputs/subset_expanded` |
| `power-systems-investments.series_json_path` | `outputs/subset_psi/portfolio_series.json` |
| `aetos.config_path` | `../case_study_inputs/aetos/AETOS_Runner/config_otoole_AETOS.yaml` |
| `aetos.csv_dir` | `../case_study_inputs/aetos/AETOS_Runner/CSVFiles` |
| `aetos.results_csv_path` | `../case_study_inputs/aetos/AETOS_Runner/results/20260123_UNNZv2.csv` |
| `aetos.first_year` | `2021` |
| `User mappings file for aetos?` | `inputs/aetos_mappings.yaml` |
| `Output path for summary report?` | `outputs/comparison_expansion/comparison_summary.md` |

The console shows `compared results: diffs=1,962`.

The totals below come from `outputs/results_expansion_subset/results.parquet` and
`outputs/results_aetos/results.parquet`. They are the totals of the 219 components that the
expansion results name. The published values are the values of the same components in the
published results:

| Item | Year | Published | Expansion |
| --- | --- | --- | --- |
| Installed capacity | 2025 | 685.6 GW | 508.5 GW |
| Installed capacity | 2030 | 833.1 GW | 509.9 GW |
| Installed capacity | 2035 | 975.8 GW | 510.6 GW |
| New capacity | 2025 | 43.8 GW | 0.1 GW |
| New capacity | 2030 | 75.6 GW | 1.5 GW |
| New capacity | 2035 | 50.2 GW | 0.6 GW |
| Production | 2025 | 1,741.3 TWh | 1,649.4 TWh |
| Production | 2030 | 2,055.8 TWh | 1,942.0 TWh |
| Production | 2035 | 2,193.6 TWh | 2,068.2 TWh |

Over the three years, the published solve builds 64.8 GW of onshore wind, 64.8 GW of solar and
18.5 GW of batteries in these components. The expansion builds 2.3 GW: 1.2 GW of the gas plant
`PTNGCCPN1` and 1.0 GW of the biomass plant `PTBFHPFN1`. The published solve optimises all 78 countries over 35
years, so these totals are an observation and not a test of the translation.

## What the numbers do not cover

[The gap analysis](../translation_mappings/osemosys-to-sienna-gap-analysis.md) gives one entry
for each thing that the translation or the solve loses, with its cause and its effect. These
are the entries that explain the large differences above:

- **The production is 370 TWh lower in the Sienna dispatch, and 36 TWh higher in the PyPSA
  dispatch.** About 400 TWh of the published production is the loss of the conversions between
  two electricity fuels of one country. Each conversion is a line with its loss, but the Sienna
  solve applies no loss of a line. The PyPSA dispatch applies it. Refer to
  [Costs and prices](../translation_mappings/osemosys-to-sienna-gap-analysis.md#costs-and-prices).
- **Gas makes less and coal makes more.** The model gives 24 gas plants a lower limit on their
  energy in 2021, about 450 TWh. A Sienna system has no field for a limit on the energy of a
  year, so the Sienna dispatch does not apply it. The PyPSA dispatch applies it. Refer to
  [Limits on activity and energy](../translation_mappings/osemosys-to-sienna-gap-analysis.md#limits-on-activity-and-energy).
- **The trade is two times the published trade in the Sienna dispatch.** A line has no cost in
  the system, and the solve applies no loss. The PyPSA dispatch applies both. A line that flows
  both ways states one loss. Thus the flow back that leaves its to bus is at most the limit at
  its from bus × (1 − the loss). The 21 imports from outside the model happen in both dispatches,
  but at less than a tenth of the published 69.4 TWh: 5.1 TWh in Sienna and 5.5 TWh in PyPSA.
  The cause is the optimum: the import costs almost what the plants that it replaces cost, so a
  solution with the published import costs 0.32 USD more for each MWh. Refer to
  [Costs and prices](../translation_mappings/osemosys-to-sienna-gap-analysis.md#costs-and-prices)
  and [Operating modes](../translation_mappings/osemosys-to-sienna-gap-analysis.md#operating-modes).
- **The emissions are 609.5 Mt lower in the Sienna dispatch.** The published emissions also count the
  CO2 of the gas that enters a country, and two transit countries have negative emissions. The
  Sienna emissions are those of the power plants only. Refer to
  [Differences that are not a loss](../translation_mappings/osemosys-to-sienna-gap-analysis.md#differences-that-are-not-a-loss).
- **Pumped storage has 8.8 GW less capacity and makes 9.3 TWh more.** Sienna rates a storage on
  its electricity output, and the dispatch runs the days in time order. We did not measure
  the effect of the time order on the output. Refer to
  [Storage](../translation_mappings/osemosys-to-sienna-gap-analysis.md#storage).
- **Two countries have unserved energy.** The only producer of the gas of `MR` and `GW` is a
  backstop. Its cost prices the gas plants of the two countries above the penalty of unserved
  energy, so the dispatch does not run them. The translation now leaves these plants out, and
  reports each one. Refer to
  [Costs and prices](../translation_mappings/osemosys-to-sienna-gap-analysis.md#costs-and-prices).
- **The expansion builds 2.3 GW, and the published solve builds wind, solar and batteries.**
  The package reads no availability profile for a thermal candidate, so a thermal plant can run
  at its full capacity in every hour. The existing fleet does not retire. We did not measure the
  effect of each cause by itself. Refer to
  [The expansion solve](../translation_mappings/osemosys-to-sienna-gap-analysis.md#the-expansion-solve).

The published objective does not compare with the objective of a dispatch or of the
expansion. The dispatch objective is the cost of 96 hours. The published objective is the discounted cost of the whole
model and of every year.

[What PyPSA removes, and what remains](#what-pypsa-removes-and-what-remains) gives the measured
effect of each cause on the PyPSA dispatch.

## What it costs

We measured each run of 2026-11-05 with `/usr/bin/time -v` on a computer with 4 cores and 8 GB
of memory. The time of a solve does not include the download and the compilation of the Julia
packages, which took about 9 min 30 s on the first solve.

| Run | Status | Objective | Time | Peak memory |
| --- | --- | --- | --- | --- |
| `osemosys-csv-to-canonical` | exit 0, 2 warnings | none | 3.9 s | 0.36 GB |
| `osemosys-csv-to-sienna`, year 2021 | exit 0, 30 warnings | none | 7.6 s | 0.40 GB |
| `osemosys-csv-to-sienna-investments`, every year | exit 0, 22 warnings | none | 31.7 s | 0.90 GB |
| `sienna-to-power-simulations` | exit 0 | none | 7.7 s | 0.27 GB |
| Dispatch solve | `SUCCESSFULLY_FINALIZED` | 1.54114 × 10⁹ USD | 4 min 25 s | 2.28 GB |
| `sienna-to-results` | exit 0, 4 warnings | none | 3.8 s | 0.30 GB |
| `aetos-to-results` | exit 0, 5 warnings | none | 6.9 s | 0.58 GB |
| Compare of the dispatch | exit 0, 1,901 differences | none | 8.3 s | 0.60 GB |
| `sienna-to-pypsa` | exit 0, 3 warnings | none | 9.0 s | 0.45 GB |
| PyPSA dispatch solve | `optimal` | 5.54591 × 10⁹ USD | 45.9 s | 1.62 GB |
| `pypsa-to-results` | exit 0, 1 warning | none | 3.8 s | 0.29 GB |
| Compare of the published results and PyPSA | exit 0, 1,901 differences | none | 8.7 s | 0.60 GB |
| Compare of Sienna and PyPSA | exit 0, 113,970 differences | none | 5.7 s | 0.34 GB |
| `sienna-to-power-systems-investments`, full model | exit 0, 9 warnings | none | 1 min 19 s | 1.42 GB |
| `osemosys-csv-to-sienna-investments`, subset | exit 0, 18 warnings | none | 8.1 s | 0.40 GB |
| `sienna-to-power-systems-investments`, subset | exit 0, 10 warnings | none | 3.1 s | 0.26 GB |
| Expansion solve, subset | `SUCCESSFULLY_FINALIZED` | 1.50999 × 10¹¹ USD | 3 min 29 s | 1.79 GB |
| `power-systems-investments-to-results`, subset | exit 0 | none | 1.4 s | 0.15 GB |
| Compare of the expansion | exit 0, 1,962 differences | none | 5.8 s | 0.62 GB |

The expansion solve of the full model is not in the table. We stopped it on 2026-10-16 at
14.5 GB, after 55 min 9 s, before HiGHS started. Its peak memory was 15.1 GB. That computer had
8 cores and 16 GB of memory.

We did the translations and the results runs with `interop headless_cli`. The solves and the
compares called the same use cases as the REPL, from a script. Each time includes the start of
`uv run`. The time changes from one run to the next on the same input. The canonical stage is
1.6 MB on disk. The `decisions.md` of the operations translation is 20.1 MB. The `decisions.md`
of the full expansion leg is 18.0 MB.
