"""What an outdoor test derives from its combined data, for its entry and the dashboard:
the efficiency series, daily aggregates, the normalized degradation, T95/T80 and a
summary. No NOMAD imports.

Definitions:
- **Efficiency series**: the tracking's efficiency where the device is tracked, else the
  PCE of the periodic J–V scans; both already left out below the irradiance threshold.
- **Days** are calendar days in the site's time zone.
- **Insolation**: the integral of the irradiance (negative readings as 0) over the day;
  **energy**: the integral of the delivered power. Integrals run between consecutive
  points of the same day that are at most `MAX_GAP` apart, so nights and outages add
  nothing. From J–V scans only, the energy is an estimate from their Pmpp.
- **Reference efficiency**: the daily median efficiency of the first day with at least
  `MIN_POINTS_PER_DAY` points, unless one is given.
- **Normalized efficiency**: daily median efficiency / reference efficiency.
- **T95, T80**: the time from the start of the test to the noon of the first day whose
  normalized efficiency, as a trailing median over `SMOOTHING_DAYS` days, is below 0.95 or
  0.80. Smoothing keeps a single cloudy day from counting as degradation.
- **Performance ratio**: final yield / reference yield, with the rated power from the
  reference efficiency and the device area at 1000 W/m²; only on days with at least
  `MIN_INSOLATION_FOR_PR`.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import CombinedTest
from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import TimeSeries

#: s: points further apart are not integrated across.
MAX_GAP = 3600.0
#: A day counts for the efficiency only with at least this many points.
MIN_POINTS_PER_DAY = 3
#: kWh/m²: below this daily insolation no performance ratio is given; on dark days the
#: inflated low-light efficiencies make it meaningless (e.g. 356 % on an overcast day).
MIN_INSOLATION_FOR_PR = 0.5
#: Days of the trailing median for T95 and T80.
SMOOTHING_DAYS = 3
#: Name -> fraction of the reference efficiency.
LIFETIMES = {'T95': 0.95, 'T80': 0.80}

#: The daily channels: name -> (unit, description), like the tables in `common.py`.
DAILY_CHANNELS = {
    'insolation': ('kWh/m^2', 'Irradiation of the day.'),
    'energy': ('Wh', 'Energy delivered on the day; from J–V scans an estimate.'),
    'median_efficiency': ('%', 'Median efficiency of the day, in light.'),
    'max_efficiency': ('%', 'Highest efficiency of the day, in light.'),
    'normalized_efficiency': ('dimensionless', 'Median efficiency / reference efficiency.'),
    'performance_ratio': ('%', 'Final yield / reference yield, in %.'),
    'mean_ambient_temperature': ('degC', 'Mean air temperature of the day.'),
    'mean_module_temperature': ('degC', 'Mean device temperature of the day.'),
}


@dataclass
class Analysis:
    """What `analyse` derives from a test."""

    efficiency: TimeSeries | None = None
    #: `tracking` or `J–V scans`
    efficiency_source: str | None = None
    daily: TimeSeries | None = None
    #: How the energy was found, e.g. `tracking power` or `J–V scans (Pmpp), estimate`.
    energy_method: str | None = None
    #: % : given, or the first valid day's median.
    reference_efficiency: float | None = None
    #: name (`T95`, `T80`) -> s since the start of the test.
    lifetimes: dict[str, float] = field(default_factory=dict)
    summary: dict = field(default_factory=dict)


def efficiency_series(test: CombinedTest) -> tuple[TimeSeries | None, str | None]:
    """The efficiency over time and where it comes from."""
    for series, source in ((test.tracking, 'tracking'), (test.jv_parameters, 'J–V scans')):
        if series is not None and _finite(series.channels.get('efficiency')):
            return series, source
    return None, None


def analyse(test: CombinedTest, zone, reference: float | None = None) -> Analysis:
    """Everything derived from `test` for the site's time zone `zone`; `reference` (%)
    overrides the reference efficiency."""
    result = Analysis()
    result.efficiency, result.efficiency_source = efficiency_series(test)
    columns = {}

    if result.efficiency is not None:
        frame = pd.DataFrame(
            {
                'day': _days(result.efficiency, zone),
                'value': result.efficiency.channels['efficiency'],
            }
        ).dropna()
        groups = frame.groupby('day')['value']
        enough = groups.count() >= MIN_POINTS_PER_DAY
        columns['median_efficiency'] = groups.median().where(enough)
        columns['max_efficiency'] = groups.max().where(enough)

    irradiance = _with_channel('irradiance', test.environment, test.tracking, test.jv_parameters)
    if irradiance is not None:
        values = np.clip(irradiance.channels['irradiance'], 0, None)
        columns['insolation'] = _integral_per_day(irradiance, values, zone) / 1000  # Wh -> kWh

    power, result.energy_method = _power(test)
    if power is not None:
        columns['energy'] = _integral_per_day(power[0], power[1], zone)

    ambient = _with_channel('ambient_temperature', test.environment)
    if ambient is not None:
        columns['mean_ambient_temperature'] = _mean_per_day(ambient, 'ambient_temperature', zone)
    module = _with_channel('module_temperature', test.tracking, test.environment)
    if module is not None:
        columns['mean_module_temperature'] = _mean_per_day(module, 'module_temperature', zone)

    if not columns:
        return result
    table = pd.DataFrame(columns).sort_index()

    if reference is None and 'median_efficiency' in table:
        valid = table['median_efficiency'].dropna()
        reference = float(valid.iloc[0]) if len(valid) else None
    result.reference_efficiency = reference
    if reference and 'median_efficiency' in table:
        table['normalized_efficiency'] = table['median_efficiency'] / reference
    if reference and test.area and {'energy', 'insolation'} <= set(table):
        rated = reference * test.area * 1e-3  # W at 1000 W/m²: % × cm² × 1e-4 m²/cm² × 10 W/m²/%
        with np.errstate(divide='ignore', invalid='ignore'):
            ratio = 100 * (table['energy'] / rated) / table['insolation']
        table['performance_ratio'] = ratio.where(table['insolation'] >= MIN_INSOLATION_FOR_PR)

    start = _start(test)
    result.daily = _daily_series(table, zone)
    if 'normalized_efficiency' in table and start is not None:
        smooth = table['normalized_efficiency'].rolling(SMOOTHING_DAYS, min_periods=1).median()
        for name, level in LIFETIMES.items():
            below = smooth[smooth < level]
            if len(below):
                noon = _midnight(below.index[0], zone) + timedelta(hours=12)
                result.lifetimes[name] = max((noon - start).total_seconds(), 0.0)
    result.summary = _summary(test, result, table, start)
    return result


def _summary(test: CombinedTest, result: Analysis, table: pd.DataFrame, start) -> dict:
    series = [s for s in (test.tracking, test.jv_parameters) if s is not None]
    end = max((s.end for s in series), default=None)
    summary = {
        'start': start,
        'last_data': end,
        'days_outdoors': (end - start).total_seconds() / 86400 if start and end else None,
        'efficiency_source': result.efficiency_source,
        'energy_method': result.energy_method,
        'reference_efficiency': result.reference_efficiency,
        't95': result.lifetimes.get('T95'),
        't80': result.lifetimes.get('T80'),
    }
    for name, column in (
        ('latest_efficiency', 'median_efficiency'),
        ('latest_normalized_efficiency', 'normalized_efficiency'),
    ):
        valid = table[column].dropna() if column in table else []
        summary[name] = float(valid.iloc[-1]) if len(valid) else None
    for name, column in (('total_insolation', 'insolation'), ('total_energy', 'energy')):
        summary[name] = float(table[column].sum()) if column in table else None
    return summary


# Helpers


def _finite(values) -> bool:
    return values is not None and bool(np.isfinite(values).any())


def _with_channel(name: str, *candidates) -> TimeSeries | None:
    """The first of `candidates` that has values of `name`."""
    for series in candidates:
        if series is not None and _finite(series.channels.get(name)):
            return series
    return None


def _power(test: CombinedTest):
    """`((series, W), method)` of the delivered power, or `(None, None)`."""
    tracking, jv = test.tracking, test.jv_parameters
    if tracking is not None and _finite(tracking.channels.get('power')):
        return (tracking, tracking.channels['power']), 'tracking power'
    if tracking is not None and test.area and _finite(tracking.channels.get('power_density')):
        watts = tracking.channels['power_density'] * test.area / 1000  # mW/cm² × cm² -> W
        return (tracking, watts), 'tracking power density × area'
    if jv is not None and _finite(jv.channels.get('maximum_power')):
        return (jv, jv.channels['maximum_power'] / 1000), 'J–V scans (Pmpp), estimate'
    return None, None


def _local(series: TimeSeries, zone) -> pd.DatetimeIndex:
    return pd.to_datetime(series.absolute_times()).tz_localize('UTC').tz_convert(zone)


def _days(series: TimeSeries, zone) -> np.ndarray:
    return np.asarray(_local(series, zone).date)


def _integral_per_day(series: TimeSeries, values: np.ndarray, zone) -> pd.Series:
    """The integral of `values` over each day, in value × hours."""
    days = _days(series, zone)
    seconds = series.time
    values = np.asarray(values, dtype=np.float64)
    step = np.diff(seconds)
    usable = (days[1:] == days[:-1]) & (step <= MAX_GAP) & np.isfinite(values[1:]) & np.isfinite(values[:-1])
    pieces = (values[1:] + values[:-1]) / 2 * step / 3600
    frame = pd.DataFrame({'day': days[:-1][usable], 'value': pieces[usable]})
    return frame.groupby('day')['value'].sum()


def _mean_per_day(series: TimeSeries, channel: str, zone) -> pd.Series:
    frame = pd.DataFrame({'day': _days(series, zone), 'value': series.channels[channel]})
    return frame.dropna().groupby('day')['value'].mean()


def _midnight(day, zone) -> datetime:
    return pd.Timestamp(day).tz_localize(zone).to_pydatetime()


def _start(test: CombinedTest) -> datetime | None:
    series = [s for s in (test.tracking, test.jv_parameters) if s is not None]
    return min((s.start for s in series), default=None)


def _daily_series(table: pd.DataFrame, zone) -> TimeSeries:
    """The daily table as a series: one point at the local midnight of each day."""
    midnights = [_midnight(day, zone) for day in table.index]
    first = midnights[0]
    return TimeSeries(
        start=first,
        time=np.array([(m - first).total_seconds() for m in midnights], dtype=np.float64),
        channels={name: table[name].to_numpy(dtype=np.float64) for name in table.columns},
    )
