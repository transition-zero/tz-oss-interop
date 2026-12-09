# The written OSeMOSYS model dispatches its storages

2026-12-03. This spec covers the `sienna-to-osemosys-csv` leg. It does not replace an
earlier spec.

## What is wrong today

A solve of the written model gives a storage that is wrong in one of two ways, and a
measurement of each way is in the case studies.

OSeMOSYS holds the level of a storage on four variables, and it indexes every one of them
by `SEASON`, `DAYTYPE` and `DAILYTIMEBRACKET`. The leg writes those three sets only where a
`representative_period` record of the sidecar states a season. A system from PLEXOS or from
PyPSA carries no such record, so the leg invents one timeslice for each hour of the series
and writes no season, no day type and no daily time bracket. GNU MathProg then generates no
instance of `SC1` to `SC4`, and it generates `S5` to `S8` over sums that hold no timeslice,
because those four index a region, a storage and a year alone. Nothing ties the discharge of a
storage to a charge before it, so the discharging technology runs at its full power with no
charge at all. A week of the SEM system gives 1,176.5% more storage production than a PyPSA
dispatch of the same system, and the storages take in 0.0 GWh.

`SC5_MaxChargeConstraint` and `SC6_MaxDischargeConstraint` bound the charge and the
discharge of a storage by `StorageMaxChargeRate` and `StorageMaxDischargeRate`. The leg
writes neither parameter, and the default of each one is 0. So a model that holds the three
calendar sets stops every storage. A week of the SEM system with a day structure added by
hand gives 100.0% less storage production than the same PyPSA dispatch.

The two faults are one fault. A model needs the calendar sets for the level equations and
the two rates for the rate constraints, and it is wrong without either.

## What this spec changes

The leg writes two kinds of data. It writes no equation, and it reads no equation. The
storage equations are in the stock OSeMOSYS v1.0.1 model file, and this change does not
touch that file.

### 1. An invented calendar states a three level day structure

Where the sidecar states no `representative_period` record, the leg invents the calendar.
This spec gives each invented timeslice a season, a day type and a daily time bracket:

- the **season** is the position of the calendar date of the snapshot among the dates of the
  series, counted from 1;
- the **day type** is always `1`, because the series states one kind of day and no other;
- the **daily time bracket** is the position of the snapshot in its own date, counted from 1.

A series of 8,760 hourly snapshots gives 365 seasons, 1 day type and 24 brackets. A series of
192 half hourly snapshots over four days gives 4 seasons, 1 day type and 48 brackets.

This is the one mapping of the snapshots on to the three level calendar that keeps the order
of the hours. `S9_and_S10_StorageLevelSeasonStart` carries the level from season `ls-1` to
season `ls`, so a season that is one calendar date carries the level from one date to the
next. `SC1` bounds the level at the start of each bracket of a day, so a bracket that is one
step of the date bounds the level at each step. So the written model tracks the level of a
storage at every step, in order, over the whole window.

A member of `SEASON` and of `DAYTYPE` must be a number, because the model file writes `ls-1`
and `ls+1` and reads the lowest member of each set. The members above are numbers.

`DaysInDayType` is 1 for each season, because each invented date occurs one time.

`DaySplit` of each bracket is the share of the year that one timeslice of that bracket
covers, which is the `YearSplit` of that timeslice. OSeMOSYS reads `YearSplit` in
`S9_and_S10_StorageLevelSeasonStart` and `DaySplit` times `DaysInDayType` in
`S11_and_S12_StorageLevelDayTypeStart`, so the two must agree. `YearSplit` of an invented
timeslice is 1 / the count of snapshots, and `DaysInDayType` is 1, so `DaySplit` is
1 / the count of snapshots too.

A calendar that a `representative_period` record states does not change. There `DaySplit`
stays at one hour of the 8,760 hours of a year, because one timeslice of a record covers one
hour and the record repeats over the days of its day type.

**The leg writes the day structure only where the system holds a storage.** The three sets
multiply the rows of the storage equations by the timeslices of the model, and a model that
holds no storage gets no value from them. A measurement of a week of three systems gives
77,621 rows to 225,608 rows for SEM, 947,332 to 3,447,802 for CAISO and 1,964,621 to
5,071,277 for AEMO. The leg already writes no `STORAGE` set where the system holds no
storage, and no `Conversionls` file where the calendar states no season, so this rule follows
the rule that the leg already obeys.

### 2. Each storage states its two rates

The leg writes `StorageMaxChargeRate` and `StorageMaxDischargeRate` for each storage that
reaches the written model.

`SC5_MaxChargeConstraint` bounds the sum of `RateOfActivity` of the charging technologies of
the storage. `RateOfActivity` is the activity of a technology in a whole year, and
`CAa4_Constraint_Capacity` bounds it by the capacity of the technology times its
`CapacityToActivityUnit`. So a rate in this parameter is in MWh of a year, and not in MW.

The leg writes `TechnologyToStorage` and `TechnologyFromStorage` as 1, so the activity of
each technology is the energy of the storage that it moves. The rate of each side is then the
fleet of that side times the `CapacityToActivityUnit` of the written model, which this leg
always writes as 8760:

- `StorageMaxChargeRate` = `input_active_power_limits.max` x `base_power` x `efficiency.in`
  x 8760;
- `StorageMaxDischargeRate` = `output_active_power_limits.max` x `base_power` /
  `efficiency.out` x 8760.

The first three terms of each line are the `ResidualCapacity` that the leg already writes for
that technology. The `osemosys-csv-to-sienna` leg reads both parameters back with the
opposite formula, so a round trip gives the Sienna power limits that went in.

A rate that is 8760 times too small stops every storage, and a rate that is 8760 times too
large leaves it unbounded. So the unit is the one thing that this change can get wrong
quietly.

## What this spec does not change

- The leg still writes a dispatch model and reads no `portfolio.json`.
- The leg still translates no custom constraint and no formula. Sienna states none, and this
  change reads none.
- A calendar that a `representative_period` record states keeps the season, the day type and
  the daily time bracket that the record gives it.

## What this spec does not prove

No run of a 365 season OSeMOSYS model with correct rates exists before this change. The
measurements above come from two runs that each hold one half of the fix. The case studies
must state the measurement of the whole fix after the change.
