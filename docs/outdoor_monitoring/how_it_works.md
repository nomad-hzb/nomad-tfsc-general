# Outdoor monitoring: how it works

This page explains the outdoor stability workflow of nomad-tfsc-general (beta, December
2026): what happens to an uploaded file, what is calculated from it and why, and where
each part lives in the code.

## In short

Solar cells and modules are left outdoors at a test site. A logger measures them
(periodic J–V scans or MPP tracking) and a weather station measures irradiance,
temperature and more. Every week the new files are uploaded to NOMAD, one upload per
sample and site. From these files the plugin builds:

- one **file entry** per data file, with its data and plots,
- one **test entry** per device, which joins all of the device's files and the site's
  weather and calculates the daily values, the degradation and T95/T80,
- an **outdoor monitoring dashboard**, which compares tests of several samples and
  sites.

The site itself (name, coordinates, time zone, ISOS protocol) is a **site entry** that a
user creates once in the ELN. No site information is written in the code.

```text
weekly upload (one per sample and site)
  │
  ├─ outdoor parser: is this an outdoor file? which site? which kind?
  │     └─ file entry (TFSC_General_OutdoorFile): data as in the file, plots
  │
  ├─ test entry per device (TFSC_General_OutdoorStabilityTest), refreshed on every new file:
  │     join the files → leave out low light → daily values → degradation → T95/T80
  │
  └─ dashboard: searches the test entries the user may see and draws them together
```

## The entries

| Entry | Who makes it | What it holds |
| --- | --- | --- |
| Site (`TFSC_General_OutdoorSite`) | a user, once per site, in the ELN | location code, name, latitude/longitude/altitude, tilt and azimuth of the rack, **time zone**, default ISOS protocol and its catalogue entry |
| File (`TFSC_General_OutdoorFile`) | the parser, one per data file | the file's series in NOMAD units: weather, MPP tracking and/or J–V parameters, per device |
| Test (`TFSC_General_OutdoorStabilityTest`) | the parser, one per device, in `outdoor_tests/` | the device's series over all files, the weather of the same period, daily values, normalized efficiency, T95/T80, a searchable summary, the applied ISOS protocol |

The **location code** (e.g. `LOCATION_2`) connects everything: it is the name of the code
module that reads the site's files, the folder the files may be uploaded in, and a field
of the site entry. Files and tests find their site entry by this code. If several site
entries have the same code, a published one wins, then the oldest.

A test is linked to its **sample** by the sample ID taken from the file name: the sample
entry with this lab ID. If the sample entry is uploaded later, the link is made the next
time the test is processed, i.e. with the next weekly file.

## The ISOS protocol of a test

Each site entry says which ISOS outdoor protocol its tests follow: **ISOS-O-1** (J–V
scans under a solar simulator), **ISOS-O-2** (J–V scans under sunlight) or **ISOS-O-3**
(MPP tracking under sunlight, J–V scans under a solar simulator from time to time). The
dropdown **Default standard** picks one; **Default variant** holds choices among the
protocol's options, e.g. the load between scans for ISOS-O-1 and -2.

The full protocols (all conditions, with the references to the ISOS paper) are entries of
the **ISOS catalogue**, an example upload of the FAIRmat package
nomad-pv-stability-standards. The site entry's field **Standard entry** links to the
catalogue entry of its protocol:

- Left empty, it is filled when the site is saved, with the published catalogue entry of
  the dropdown's protocol. If the dropdown is changed later, the link follows it.
- Set by hand, the link wins. If it points to another ISOS-O protocol, the dropdown is
  set to match. If it points to a protocol that is not in the dropdown, the dropdown
  stays and the site's log shows a warning; new tests follow the link.

A new test takes the protocol from its site entry: the linked catalogue entry, else the
protocol named in the dropdown, looked up in the catalogue. If no catalogue entry is
found, the test keeps the protocol's name without a link and looks for the entry again
every time it is processed, so the link appears once the catalogue is published. The
protocol and variant written in a test are never changed afterwards; edit them in the
test entry.

**Once per Oasis, an administrator** creates the example upload "PV stability standards
(ISOS)" and publishes it (or shares it with everyone). Afterwards, save each site entry
again, so that it links its catalogue entry, and reprocess the outdoor uploads (or wait
for the next weekly file), so that the tests link it too.

## Reading the files

Every site has its own file formats, so every site has its own small module,
`file_parser/outdoor/location_<code>.py`. A module answers two questions:

1. **Is this file one of mine, and of which kind?** It looks at the header lines, not
   only at the file extension. This is why outdoor files don't clash with the lab's
   indoor J–V parser.
2. **What is in it?** It converts every column to the units the workflow uses (W/m²,
   °C, mA/cm², %, V, mW) and returns the series.

New modules are found automatically; nothing else needs to be registered.

For location 2 the file name gives the sample and the measurement channel. A NOMAD ID
before the first dot wins (`PERS_VTT_250_J_1_C-1.Ch04_…`). Otherwise the sample is
everything between the channel and the logger's word before `_Lifetime`:
`Ch04_Jun26_Mar25-PE-33G_outdoor_Lifetime_…` → sample `Jun26_Mar25-PE-33G`, channel
`Ch04`. The mounting date in front of the module's name makes a re-mounted module a new
test. The channel and the logger's name of the module (also when a NOMAD ID is put in
front) are stored with the device, shown in the dashboard's overview and searchable
(`data.summary.logger_name`, and the logger's name also in the search box).

Samples made by the TFSC Excel workflow have IDs like `PERS_<project>_<batch>_<subbatch>_C-<n>`.
Put that ID in front of the outdoor file name so that the test links to the sample. If a
file was uploaded without it, upload it again with the ID in front, then delete the old
file and the old test (`outdoor_tests/LOCATION_2_<logger name>.archive.json`), which
nothing removes automatically. The location 2 module
also corrects the logger's conventions: currents change sign, FF goes from a fraction to
%, and the solar intensity goes from mW/cm² to W/m² (× 10).

### Time

Loggers write local clock times without a time zone. The time zone comes from the site
entry (e.g. `Europe/Helsinki`):

- On reading, times are turned into exact moments (stored in UTC, as NOMAD stores all
  times). Daylight saving time is handled by the zone rules.
- Plots show the time **as the file wrote it**, in the site's local time. Tests from
  several sites share one axis, each in its own local time ("Local time at each site").
- Without a site entry or a valid time zone, files are read as UTC and a warning says
  so. Enter the zone in the site entry and reprocess the upload.

## Joining weekly files

A test joins all files of its device in the upload. Weekly files can follow each other,
overlap, or repeat everything that came before (a growing lifetime file). Where files
overlap, **the file whose data end latest wins**: it is the newest export and may
contain re-evaluated rows. The number of duplicate points left out is stored as
`overlapping_points`. The weather is cut to the period of the device's data.

When a new file arrives, the parser refreshes the test of every device in it. A test
that already lists the file and was processed after the file changed is left alone.

## The science: what is calculated

All definitions are in the docstring of `file_parser/outdoor/analysis.py`. The numbers
below are the current defaults.

### Efficiency (PCE)

- With **MPP tracking**, the efficiency is the tracked power density divided by the
  irradiance: `PCE [%] = 1000 · P [mW/cm²] / G [W/m²]` (1 mW/cm² = 10 W/m²).
- With **periodic J–V scans** only, the PCE of each scan is used as the file gives it.
  For location 2 it matches `Pmpp / (G · area)` to 0.1 %.
- The irradiance comes from the device's own sensor if the file has one, else from the
  weather station, interpolated to the device's times.

**Low light is left out.** Below **100 W/m²** (`EFFICIENCY_IRRADIANCE_THRESHOLD`) the
efficiency is not used: the ratio of two small, noisy numbers swings wildly (at dawn the
location 2 file gives efficiencies below –100 %). The file entries keep the file's values unchanged; the
test, its plots and the dashboard use only the points in light. The threshold can be set
per test (`efficiency_irradiance_threshold`).

### Days

A day is a calendar day **in the site's time zone**, so a day's sunshine is never split
at UTC midnight.

### Insolation and energy

- **Insolation** (kWh/m²) is the solar energy that reached a square metre during the
  day: the integral of the irradiance over time (trapezoid rule, negative readings as 0).
  A sunny summer day gives 5–8 kWh/m², a dark winter day less than 0.5.
- **Energy** (Wh) is the energy the device delivered: the integral of its power. With
  tracking it is exact; with J–V scans only it is an estimate from each scan's Pmpp,
  marked as such.
- Integrals never bridge a gap longer than **1 hour** (`MAX_GAP`), so nights and logger
  outages add nothing. The same 1-hour rule stops interpolation and breaks plot lines.

### Daily efficiency, reference and normalized efficiency

- **Daily efficiency**: the median of the day's in-light efficiencies, on days with at
  least 3 points. The median ignores single outliers such as a passing cloud during a
  scan.
- **Reference efficiency**: the daily efficiency of the first valid day, unless the
  user enters one (`reference_efficiency`, e.g. the indoor value before exposure).
- **Normalized efficiency** = daily efficiency / reference. 1.0 means "as at the start";
  0.8 means 20 % lost.

### T95 and T80

The lifetimes of the ISOS consensus: how long until the device keeps only 95 % or 80 %
of its starting efficiency.

1. Smooth the normalized efficiency with a **3-day trailing median**, so that one cloudy
   or badly measured day doesn't count as degradation.
2. T95 (T80) is the time from the start of the test to noon of the first day whose
   smoothed value is below 0.95 (0.80).
3. If that hasn't happened yet, T95/T80 stay empty: the device has lasted at least as
   long as the test so far.

They are stored in `figures_of_merit` with the same section (`StabilityFiguresOfMerit`
from nomad-baseclasses) as indoor MPP tracking, so indoor and outdoor lifetimes can be
compared and searched the same way.

Outdoor efficiency also changes with the weather (temperature, spectrum, angle of
light). The light panel and correlation plots show this, and the dashboard's value
filters can restrict the analysis to comparable conditions, e.g. 800–1000 W/m² and
20–30 °C. With filters set, the daily values and T95/T80 are recalculated from the kept
points only.

### Performance ratio

PR compares the energy delivered with what the device would deliver if it kept its
reference efficiency all day: `PR = (energy / rated power) / (insolation / 1 kW/m²)`,
with `rated power = reference efficiency × area × 1000 W/m²`. It is given only on days
with at least 0.5 kWh/m², because on dark days it is dominated by noise.

## Plots and dashboard

The **test entry** shows: the outdoor test (irradiance, temperature, power, efficiency,
Pmpp over time), the daily values, the degradation with T95/T80 lines, the J–V
parameters over time, and the light panel (Voc, Pmpp, Isc and FF against the solar
intensity, coloured by outdoor temperature).

The **dashboard** opens from the Dashboards page of the new NOMAD GUI ("Outdoor
monitoring"). It uses the GUI's login and shows only tests the user may see (own,
shared, published). Filters: sites, samples, period, and any number of value filters.
Tabs:

- *Overview*: a table of all tests (sample, site, logger name, channel, start, last
  data, device area, days outdoors, PCE source, reference and latest PCE, latest
  normalized, T95, T80, insolation, energy) with a link to each test entry,
- *Time series*, *Degradation*, *Daily*, *Correlations* (light panel and efficiency
  against irradiance and temperature).

*Time series* and *Daily* have no legend: each sample has one colour, and its tracking
and J–V scans (or two temperatures) differ by line and marker. Hovering a point names
its sample; clicking a point shows only that sample, with the weather of its site, and
greys out the rest. Clicking it again, or double-clicking the plot, shows all again.
This happens in the browser only, with no request to NOMAD. A single click takes effect
after a short pause (Plotly's double-click time), so that a double-click is not mistaken
for two clicks.

Below the value filters, *Show the sample with the highest/lowest …* takes one of the
same quantities. It looks among the chosen samples (all tests of the chosen sites if
none are chosen), only in the chosen period and only at the points the value filters
keep. A note names the value, the sample and the local time of that point; the plots
then show only that sample, and the overview lists all tests with that sample in bold.
Clearing the quantity shows all again.

The heavy work is done once, when the weekly file is processed. The dashboard only reads
the stored results and keeps them in memory until the test is processed again, so it
stays fast with many tests.

The entries and the dashboard draw with the same plotting code (`outdoor_plots.py`), so
a plot looks the same in both.

## How it fits NOMAD and the FAIRmat stability packages

- **NOMAD**: all entries are normal NOMAD entries (`EntryData`); plots use NOMAD's
  `PlotSection`, which the new GUI shows; the dashboard is a NOMAD dashboard plugin
  (`DashboardEntryPoint`) and checks access through NOMAD's own search. Sites and
  samples are found by their lab IDs (`results.eln.lab_ids`); a test lists
  `outdoor stability test` and its ISOS protocol as methods (`results.eln.methods`).
- **nomad-pv-stability-standards** (FAIRmat): the only import is `AppliedStandard`.
  Every test records which ISOS outdoor protocol it follows (ISOS-O-1, -2 or -3, taken
  from the site entry) and links to the protocol's catalogue entry when that catalogue
  is published in the Oasis. The site entry links the catalogue entry as well (see "The
  ISOS protocol of a test").
- **nomad-ready-pv** (FAIRmat): nothing is imported. Its ideas were taken over: one
  reading module per institution or site, the way it finds a standard by name, its plot
  settings for the new GUI, and its rule for times without a zone.

Using only these small, stable parts keeps the workflow working while both FAIRmat
packages are still under development.

## Where to find things in the code

All paths are under `src/nomad_tfsc_general/`.

| Part | File |
| --- | --- |
| Units, the `TimeSeries` data class and shared helpers | `schema_packages/file_parser/outdoor/common.py` |
| Finding the site module of a file, time zones | `schema_packages/file_parser/outdoor/__init__.py` |
| One module per site | `schema_packages/file_parser/outdoor/location_*.py` (`location_template.py` documents the interface) |
| Joining files, low-light masking | `schema_packages/file_parser/outdoor/combine.py` |
| Daily values, degradation, T95/T80, summary | `schema_packages/file_parser/outdoor/analysis.py` |
| Site, file and test entries | `schema_packages/outdoor_package.py` |
| All plots | `schema_packages/outdoor_plots.py` |
| Parser and test refresh | `parsers/outdoor_parser.py` |
| Dashboard | `dashboards/outdoor/` (`data.py` reads, `callbacks.py` draws, `filters.py` value filters) |

The `file_parser/outdoor` modules don't import NOMAD, so the science can be tested and
reused on its own.

## Adding a site

1. Copy `location_template.py` to `location_<code>.py` and set `LOCATION = '<CODE>'`.
2. Write its `recognize` (which files, which kind) and `read` (columns → units).
3. Try it: `python -m nomad_tfsc_general.schema_packages.file_parser.outdoor <files>`.
4. Create the site entry in the ELN with the location code and time zone.

## What to watch during the beta

- Every site needs a site entry with a time zone before its files are uploaded;
  otherwise reprocess after entering it.
- The 100 W/m² threshold, the 3-day smoothing and the 0.5 kWh/m² limit for PR are
  starting values. If T95/T80 look too early or too late, these are the first to
  revisit.
- With J–V scans only, energy and PR are estimates from a few scans a day.
