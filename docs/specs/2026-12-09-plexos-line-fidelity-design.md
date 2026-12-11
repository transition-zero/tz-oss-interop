# A PLEXOS line reaches PyPSA with the impedance, the availability and the limits that the model states

Date: 2026-12-09

## What is wrong today

A network that `plexos-to-pypsa` writes does not solve. The solver reports a singular
matrix, and a window that does solve sheds load that the PLEXOS model does not shed. Four
faults in the line translation cause this.

### 1. The translator reads an impedance in the wrong unit

PLEXOS states `Resistance`, `Reactance` and `Susceptance` of a `Line` and of a
`Transformer` in per unit. The XML says so: each of the three properties carries
`unit_id` 10, and the unit table gives `pu` for 10. The base is the `MVA Base` attribute
of the `Transmission` class, which defaults to 100.

`_impedance` in `interop/plugins/shared/plexos_sienna_translations/_transmission.py` reads
the value as an ohm value and divides by the base impedance. The back leg multiplies by
the same base impedance. So a PyPSA line carries the per unit number of the PLEXOS model,
read as an ohm value, and it is too small by the base impedance.

The error grows with the voltage, so a 500 kV line is about 20 times too stiff against a
110 kV line, and the flow divides between the voltage levels in the wrong proportion. The
smallest reactance falls near 1e-9, which is what makes the matrix singular.

Worked example. The line `AJahuel110_Sauzal110_BP1` states `Reactance` 0.1062 pu. The
network holds `x` 0.1062 Ω. The right value is 0.1062 × 110² / 100 = 12.85 Ω.

### 2. A line that PLEXOS takes out of service stays in the network

`Lin_UnitsOut.csv` takes about 20 lines out of service. The line translation reads neither
`Units` nor `Units Out`, so each one stays active with a rating of 0. An active line with
no rating carries no flow, and PyPSA still holds it in the voltage law loops, so it adds a
limit that the PLEXOS model does not have.

### 3. Half of the flow limits should not apply

`Lin_EnforceLimits.csv` states `Enforce Limits` 0 for 170 of the 340 lines, and 2 for the
other 170. 0 is Never and 2 is Always. The line translation reads the property nowhere, so
PyPSA applies all 340 ratings. The network therefore sheds load that PLEXOS does not shed.

### 4. A rating that changes during the horizon loses every value but the first

Ten lines change their rating during the horizon. `AnaMaria220_MariaElena220` goes from 0
to 550 MW on 17 September 2026. The translation keeps the first value for the whole
horizon.

## What the reader sees after this change

A `plexos-to-pypsa` network carries a reactance in the right unit, so the solver builds a
well conditioned matrix. A line that the model takes out of service arrives inactive. A
line whose limit the model never enforces arrives with no binding limit. A rating that
changes during the horizon arrives as a series.

## The route

### The impedance unit comes from the user, and the translator never guesses

A new section of the PLEXOS user mappings file states how the model holds an impedance:

```yaml
network:
  # How this model states Line and Transformer Resistance, Reactance and Susceptance.
  impedance_unit: per_unit   # per_unit or ohm
  # The MVA base of a per unit value, which PLEXOS holds as the Transmission MVA Base.
  impedance_base_mva: 100
```

The default is `per_unit` on a base of 100, which is what PLEXOS declares, so a user who
writes no `network` section gets the right answer for a model that follows the PLEXOS
unit. A user whose model really holds ohms writes `ohm`.

The translator reads the `MVA Base` attribute nowhere. A PLEXOS model holds one
`Transmission` object for each study, this model holds two, and only the chosen `Model`
says which one applies. Reading one of them would be a guess. The user states the base.

A new schema, `PlexosNetworkMappings`, holds the section, and the transmission step of each
PLEXOS leg declares it. The section describes the PLEXOS model alone, so it names no
destination framework. The existing `PlexosSiennaCarrierMappings` does not grow a section, for one
reason: a run that derives the carrier mappings file replaces the user's own file for that
schema, so a `network` section written beside `carriers` would be dropped without a word.
Two schemas read the same file, because `--user-mappings-path` gives one path to every
schema a leg needs.

The section is named `network` rather than `impedance`, so the next PLEXOS convention that
needs stating joins it instead of adding a second top level key.

The conversion becomes:

- `per_unit`: the Sienna value is the PLEXOS value times `100 / impedance_base_mva`, which
  is the identity on the default base. 100 is the Sienna system base.
- `ohm`: the Sienna value is the PLEXOS value times `100 / voltage²`, which is what the code
  does today. The base impedance of a line is its voltage squared over the Sienna system
  base, so the stated `impedance_base_mva` does not enter an ohm conversion.

### Availability comes from Units and Units Out

A line whose `Units` is 0, or which `Units Out` takes out for the whole snapshot window,
takes `available` false on the Sienna branch. The back leg already writes `available` to
PyPSA `active`, so nothing changes there.

A line that `Units Out` takes out for part of the window stays available and records a
`NOT_MAPPED` event, because a Sienna branch holds no availability series.

### A limit that is never enforced travels in the sidecar

SiennaSchemas states a `rating` on a `Line` and no flag that turns it off, so
`Enforce Limits` 0 becomes `s_max_pu` on the line's `extensions.json` record, which is a
new field of `LineExtension`. The sienna to pypsa leg writes it onto the PyPSA line. The
rating itself stays as the model states it, so a report still shows the real rating and a
second forward run reads the same number. The multiple is 1e6, which no flow of a real
network reaches.

The `pypsa_lines` validator refuses an `s_max_pu` above 1 today, and that bound is wrong:
PyPSA reads `s_max_pu` as a multiple of the rating and states no upper bound. The check
refuses a negative value alone.

### A rating that changes becomes a series

A line whose `Max Rating` or `Max Flow` changes inside the horizon writes a companion
parquet file and names it in `rating_series` on its `LineExtension` record. This is the
pattern that `StorageExtension.rating_series` already uses. The static `rating` holds the
peak of the horizon and the series holds the share of it, which is what a dated
`Max Capacity` on a generator already does. The value in force at the first snapshot would
not serve, because a line that starts the horizon at 0 would carry no flow whatever the
series said: the share of a rating of 0.0 is still 0.0.

A line whose limit the model never enforces names no series, because a series would put
the limit back.

## What this design leaves undone

- The `MVA Base` attribute is not read, so a model on a base other than 100 needs the user
  to say so.
- A line that `Units Out` takes out for part of the window keeps its rating for the whole
  window.
- `Units` above 1 on a line is already `num_parallel` in the sidecar, and this change does
  not make it multiply the rating.
- The `Transformer` class carries `Enforce Limits` too, and this change reads it on a
  `Line` alone.
