"""Value filters of the dashboard, chosen by the user: rows of a quantity and a range
that keep only the device points inside all of them.

- A filter applies to the device data (tracking or J–V scans), point by point: a point
  is kept only where every filter holds. The weather stays as context.
- The quantities offered are those the chosen tests have: every channel of their device
  series, plus the irradiance and the temperature, which are the device's own where it
  has them, else the site's, interpolated to the device's times (temperature: module,
  else air).
- A quantity a series does not have (e.g. FF for MPP tracking) does not filter it.
- A point without a value of a filtered quantity (e.g. PCE left out in low light) is
  dropped.
"""

import numpy as np

from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import (
    interpolate,
    irradiance_at,
)
from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
    JV_PARAMETER_CHANNELS,
    TRACKING_CHANNELS,
    TimeSeries,
    has_values,
)

#: Quantities looked up with the weather as well, for any device series.
WEATHER_QUANTITIES = ('irradiance', 'temperature')

#: Short names of the quantities, without unit.
NAMES = {
    'irradiance': 'Irradiance',
    'temperature': 'Temperature (module, else air)',
    'efficiency': 'PCE',
    'fill_factor': 'FF',
    'open_circuit_voltage': 'Voc',
    'short_circuit_current_density': 'Jsc',
    'short_circuit_current': 'Isc',
    'maximum_power': 'Pmpp',
    'voltage_at_maximum_power_point': 'Vmpp',
    'current_at_maximum_power_point': 'Impp',
    'voltage': 'Voltage',
    'current': 'Current',
    'current_density': 'Current density',
    'power': 'Power',
    'power_density': 'Power density',
    'module_temperature': 'Module temperature',
}

_UNITS = {**TRACKING_CHANNELS, **JV_PARAMETER_CHANNELS, 'temperature': ('degC', '')}
_SHOWN_UNITS = {'W/m^2': 'W/m²', 'mA/cm^2': 'mA/cm²', 'mW/cm^2': 'mW/cm²', 'degC': '°C'}


def label(name: str) -> str:
    """`Jsc (mA/cm²)` for `short_circuit_current_density`."""
    unit = _UNITS.get(name, ('', ''))[0]
    unit = _SHOWN_UNITS.get(unit, unit)
    text = NAMES.get(name, name.replace('_', ' ').capitalize())
    return f'{text} ({unit})' if unit else text


def known() -> list[str]:
    """Every quantity a filter can use, in a stable order."""
    return list(dict.fromkeys([*WEATHER_QUANTITIES, *JV_PARAMETER_CHANNELS, *TRACKING_CHANNELS]))


def available(tests) -> list[str]:
    """The quantities that the device series of `tests` have values of."""
    return [name for name in known() if any(_test_has(test, name) for test in tests)]


def _test_has(test, name: str) -> bool:
    for series in (test.tracking, test.jv_parameters):
        values = values_of(series, test.environment, name) if series is not None else None
        if values is not None and np.isfinite(values).any():
            return True
    return False


def span(tests, name: str) -> tuple[float, float] | None:
    """The smallest and largest value of `name` in the device series of `tests`."""
    lows, highs = [], []
    for test in tests:
        for series in (test.tracking, test.jv_parameters):
            if series is None:
                continue
            values = values_of(series, test.environment, name)
            if values is None:
                continue
            values = np.asarray(values, dtype=np.float64)
            values = values[np.isfinite(values)]
            if len(values):
                lows.append(values.min())
                highs.append(values.max())
    return (float(min(lows)), float(max(highs))) if lows else None


def extreme(tests, name: str, kind: str, prepare=None):
    """The device point with the largest (`kind='max'`) or smallest (`'min'`) value of
    `name` among `tests`: `(test, value, series, index)`, or `None` if no test has
    values of it. `prepare(test, series)` gives the part of a series to look at (the
    chosen period, the value filters); the whole series by default."""
    best = None
    for test in tests:
        for whole in (test.tracking, test.jv_parameters):
            series = prepare(test, whole) if whole is not None and prepare is not None else whole
            if series is None:
                continue
            values = values_of(series, test.environment, name)
            if values is None:
                continue
            values = np.asarray(values, dtype=np.float64)
            if not np.isfinite(values).any():
                continue
            index = int(np.nanargmax(values) if kind == 'max' else np.nanargmin(values))
            value = float(values[index])
            if best is None or (value > best[1] if kind == 'max' else value < best[1]):
                best = (test, value, series, index)
    return best


def ranges(rows: list) -> list[tuple[str, float | None, float | None]]:
    """The filters the user set, from rows of `(quantity, low, high)`, without those
    with no quantity or neither bound."""
    result = []
    for name, low_text, high_text in rows:
        low, high = _number(low_text), _number(high_text)
        if name and (low is not None or high is not None):
            result.append((name, low, high))
    return result


def values_of(series: TimeSeries, environment: TimeSeries | None, name: str):
    """The values of the quantity `name` at the times of `series`, or `None`."""
    if name == 'irradiance':
        return irradiance_at(series, environment)
    if name == 'temperature':
        if has_values(series, 'module_temperature'):
            return series.channels['module_temperature']
        for channel in ('module_temperature', 'ambient_temperature'):
            if has_values(environment, channel):
                return interpolate(environment, channel, series)
        return None
    return series.channels.get(name)


def apply(series: TimeSeries | None, environment: TimeSeries | None, set_ranges: list):
    """The points of `series` inside all `set_ranges`; `None` where none are left."""
    if series is None or not set_ranges:
        return series
    keep = np.ones(len(series.time), dtype=bool)
    for name, low, high in set_ranges:
        values = values_of(series, environment, name)
        if values is None:
            continue
        values = np.asarray(values, dtype=np.float64)
        inside = np.isfinite(values)
        if low is not None:
            inside &= values >= low
        if high is not None:
            inside &= values <= high
        keep &= inside
    return series.subset(keep)


def describe(set_ranges: list) -> str:
    """The filters in words, e.g. `Irradiance (W/m²) 600–1000, FF (%) ≥ 30`."""
    parts = []
    for name, low, high in set_ranges:
        if low is not None and high is not None:
            parts.append(f'{label(name)} {low:g}–{high:g}')
        elif low is not None:
            parts.append(f'{label(name)} ≥ {low:g}')
        else:
            parts.append(f'{label(name)} ≤ {high:g}')
    return ', '.join(parts)


def _number(value) -> float | None:
    try:
        return None if value is None or value == '' else float(value)
    except (TypeError, ValueError):
        return None
