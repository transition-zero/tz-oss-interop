# Carry a bus position through to the x and y of a PyPSA bus

A PyPSA network that tz-oss-interop writes gives every bus the position `x = 0.0, y = 0.0`.
PyPSA spells a bus position `x` for longitude and `y` for latitude, under the SRID in
`n.srid`. A tool that draws such a network on a map puts every bus at the same point.

This design makes a position travel from a PLEXOS Node, or from a PyPSA Bus, to the `x` and
the `y` of the written PyPSA bus.

## The route

The pipeline `plexos-to-pypsa` runs `plexos-to-sienna` and then `sienna-to-pypsa`, so every
PLEXOS value reaches PyPSA through a Sienna system. The Sienna `ACBus` holds no position
field. `GeographicInfo` is a SupplementalAttribute, which sits outside the component
document that this translator reads and writes. So the position travels in the
`extensions.json` sidecar, as two new fields of the `bus` record.

## The five parts

### 1. The PLEXOS object attributes stage as a resolved table

PLEXOS keeps a node position in `t_attribute_data`, which is a different table from the
properties in `t_data`. The staging reads `t_attribute` and `t_attribute_data` for the
`Horizon` object alone.

`stage_plexos_xml` gains a resolved table `attributes`, beside `properties` and
`memberships`. One row holds `object_class`, `object_name`, `attribute` and `value`. The
value stays the raw text that the file states, because a PLEXOS attribute holds text as
well as a number. A row whose object id or attribute id names nothing is dropped and
recorded, as a property row is.

The table holds the values that `t_attribute_data` states, and no class default. A class
default applies to every object of the class, so a table of defaults would hold one row for
each object and each attribute of its class. `plexos_horizon` keeps its own reader, which
needs the defaults of the `Horizon`.

### 2. The PyPSA buses table holds a position

`BUSES_DESTINATION_SCHEMA` gains `x` and `y`, both `Float64`. `_add_buses` in the PyPSA
sink names them as optional columns, so a bus with a null position keeps PyPSA's own
default. The sink rounds a float column to six decimal places, which holds a latitude to
about a tenth of a metre.

### 3. The sidecar carries the pair

`BusExtension` gains `longitude` and `latitude`, both degrees.

- `plexos-to-sienna` reads the Node `Latitude` and `Longitude` from the new `attributes`
  table and writes them to the record.
- `pypsa-to-sienna` reads `n.buses.x` and `n.buses.y` and writes them to the record. PyPSA
  omits the column when every bus holds the default, so an absent column gives no position.
  A bus that states `x = 0.0, y = 0.0` in a file whose column is present keeps that pair,
  because PyPSA states no other way to say "no position".
- `sienna-to-pypsa` reads the two fields back into `x` and `y`.

A bus of a fuel that is not electricity reads the pair too, because its whole bus comes
from the record.

### 4. The archived direct pipeline maps the pair

`interop/plugins/shared/plexos_pypsa_translations/_buses.py` serves the archived pipeline
`plexos-to-pypsa-direct`. It maps the Node `Latitude` to `y` and the `Longitude` to `x` as
two `Decision` values, so the two pipelines agree.

### 5. OSeMOSYS holds no position

OSeMOSYS states no geography. A `REGION` is a name and nothing else. The gap analysis
document says so, and no code changes for it.

## What a report says

- A node that states a position gives one `VALUE_DERIVED` event for each of the two values,
  on each leg that carries it.
- A node that states no position gives one `TRANSLATOR_DEFAULT_APPLIED` event naming both
  columns, so the report says that the source states no position.

## What this design leaves undone

- A PLEXOS Generator position, which 990 generators of the CEN model state. PyPSA holds no
  generator position, so there is nowhere to put it.
- The Sienna `GeographicInfo` SupplementalAttribute, which this translator neither reads
  nor writes.
- `n.srid`, which keeps PyPSA's own default of 4326.
