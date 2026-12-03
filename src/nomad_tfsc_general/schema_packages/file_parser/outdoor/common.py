"""What every location's reader returns, as plain data, and helpers to read files.

No NOMAD imports here or in the location modules, so that readers stay simple to
write and fast to test. The schema (`outdoor_package.py`) turns this data into entries.

Units: every reader converts its values to the units of the channel tables below. A
current density, a current and a power are positive while the device delivers power.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import numpy as np

#: s: points further apart than this are not connected: no interpolation, no integral and
#: no plotted line across such a gap, e.g. a night or an outage.
MAX_GAP = 3600.0

#: The channels of the site's environment: name -> (unit, description).
ENVIRONMENT_CHANNELS = {
    'irradiance': ('W/m^2', 'Irradiance in the plane of the devices (plane of array).'),
    'global_horizontal_irradiance': ('W/m^2', 'Global horizontal irradiance.'),
    'ambient_temperature': ('degC', 'Temperature of the air.'),
    'module_temperature': (
        'degC',
        'Temperature measured at the site, e.g. of a reference module or the rack.',
    ),
    'relative_humidity': ('%', 'Relative humidity of the air, in %.'),
    'wind_speed': ('m/s', 'Wind speed.'),
    'air_pressure': ('mbar', 'Air pressure.'),
    'precipitation_last_hour': ('mm', 'Precipitation in the hour before.'),
    'precipitation_last_day': ('mm', 'Precipitation in the day before.'),
}

#: The channels of a device's series under load (MPP tracking or a fixed load).
TRACKING_CHANNELS = {
    'voltage': ('V', 'Voltage across the device.'),
    'current': ('A', 'Current delivered by the device.'),
    'current_density': ('mA/cm^2', 'Current density delivered by the device.'),
    'power': ('W', 'Power delivered by the device.'),
    'power_density': ('mW/cm^2', 'Power density delivered by the device.'),
    'efficiency': (
        '%',
        'Power conversion efficiency in %: measured, or derived from the power density '
        'and the irradiance in the plane of the device.',
    ),
    'module_temperature': ('degC', 'Temperature of the device.'),
    'irradiance': ('W/m^2', 'Irradiance measured next to the device.'),
}

#: The figures of merit of the periodic J–V scans of a device.
JV_PARAMETER_CHANNELS = {
    'open_circuit_voltage': ('V', 'Open-circuit voltage.'),
    'short_circuit_current_density': ('mA/cm^2', 'Short-circuit current density.'),
    'short_circuit_current': ('A', 'Short-circuit current.'),
    'fill_factor': ('%', 'Fill factor, in %.'),
    'efficiency': ('%', 'Power conversion efficiency, in %, as the file gives it.'),
    'maximum_power': ('mW', 'Power at the maximum power point.'),
    'voltage_at_maximum_power_point': ('V', 'Voltage at the maximum power point.'),
    'current_at_maximum_power_point': ('A', 'Current at the maximum power point.'),
    'irradiance': ('W/m^2', 'Irradiance during the scan.'),
}


@dataclass
class TimeSeries:
    """Values over time: `time` in seconds since `start`, an aware datetime; the
    values of each channel by its name, as long as `time`. `labels` holds text per
    point, such as the scan direction of a J–V scan."""

    start: datetime
    time: np.ndarray
    channels: dict[str, np.ndarray] = field(default_factory=dict)
    labels: dict[str, list[str]] = field(default_factory=dict)

    @property
    def end(self) -> datetime:
        last = float(self.time[-1]) if len(self.time) else 0.0
        return self.start + timedelta(seconds=last)

    def absolute_times(self) -> np.ndarray:
        """The times as `datetime64[ms]` in UTC."""
        return utc64(self.start) + np.round(self.time * 1000).astype('timedelta64[ms]')

    def local_times(self, zone):
        """The times as a pandas `DatetimeIndex` in the time zone `zone`."""
        import pandas as pd

        return pd.to_datetime(self.absolute_times()).tz_localize('UTC').tz_convert(zone)

    def subset(self, keep: np.ndarray) -> 'TimeSeries | None':
        """The points where `keep` is true, as a series of their own that starts at the
        first of them; `None` where none is kept."""
        keep = np.asarray(keep, dtype=bool)
        if not keep.any():
            return None
        time = self.time[keep]
        return TimeSeries(
            start=self.start + timedelta(seconds=float(time[0])),
            time=time - time[0],
            channels={k: np.asarray(v)[keep] for k, v in self.channels.items()},
            labels={k: [x for x, ok in zip(v, keep) if ok] for k, v in self.labels.items()},
        )


def utc64(moment: datetime) -> np.datetime64:
    """An aware datetime as `datetime64[ms]` in UTC."""
    return np.datetime64(moment.astimezone(timezone.utc).replace(tzinfo=None), 'ms')


def has_values(series: 'TimeSeries | None', channel: str) -> bool:
    """Whether `series` has at least one finite value of `channel`."""
    if series is None:
        return False
    values = series.channels.get(channel)
    return values is not None and bool(np.isfinite(values).any())


@dataclass
class DeviceData:
    """What a file holds about one device (sample)."""

    sample_id: str
    #: The series under load: MPP tracking or a fixed voltage.
    tracking: TimeSeries | None = None
    #: How the load is set during `tracking`, e.g. `MPP`, `OC` or `fixed voltage`.
    load: str | None = None
    #: The figures of merit of the periodic J–V scans.
    jv_parameters: TimeSeries | None = None
    #: cm²: the area the current density and efficiency refer to.
    area: float | None = None
    #: The channel of the setup the device is connected to, e.g. `Ch04`.
    channel: str | None = None
    #: The device's name as the logger wrote it, where the file is named by a NOMAD id.
    logger_name: str | None = None


@dataclass
class OutdoorFileData:
    """What one file holds: the site's environment, devices, or both."""

    #: `LOCATION` of the location module that read the file.
    location: str
    #: The kind of file within its location, e.g. `weather` or `device`.
    kind: str
    environment: TimeSeries | None = None
    devices: list[DeviceData] = field(default_factory=list)

    def series(self) -> list[TimeSeries]:
        found = [self.environment] if self.environment is not None else []
        for device in self.devices:
            found += [s for s in (device.tracking, device.jv_parameters) if s is not None]
        return found

    def period(self) -> tuple[datetime | None, datetime | None]:
        """The first and last time of any series in the file."""
        series = [s for s in self.series() if len(s.time)]
        if not series:
            return None, None
        return min(s.start for s in series), max(s.end for s in series)


def check(data: OutdoorFileData) -> None:
    """Raises `ValueError` where a reader broke the rules above: unknown channel
    names, arrays of the wrong length, times without time zone."""
    tables = {
        'environment': ENVIRONMENT_CHANNELS,
        'tracking': TRACKING_CHANNELS,
        'jv_parameters': JV_PARAMETER_CHANNELS,
    }
    parts = [('environment', data.environment)]
    for device in data.devices:
        if not device.sample_id:
            raise ValueError('a device without sample_id')
        parts += [('tracking', device.tracking), ('jv_parameters', device.jv_parameters)]
    for part, series in parts:
        if series is None:
            continue
        if series.start.tzinfo is None:
            raise ValueError(f'{part}: start time without time zone')
        unknown = set(series.channels) - set(tables[part])
        if unknown:
            raise ValueError(f'{part}: unknown channels {sorted(unknown)}')
        for name, values in [*series.channels.items(), *series.labels.items()]:
            if len(values) != len(series.time):
                raise ValueError(f'{part}: {name} has {len(values)} values for {len(series.time)} times')


def read_head(path: str, size: int = 12000) -> str:
    """The first `size` bytes of the file at `path`, as text; bytes that are not
    UTF-8 become `�`."""
    with open(path, 'rb') as file:
        return file.read(size).decode('utf-8', errors='replace')


def decode(content: bytes) -> str:
    """The text of a file; UTF-8, else Latin-1, which never fails."""
    try:
        return content.decode('utf-8-sig')
    except UnicodeDecodeError:
        return content.decode('latin-1')


def series_from_times(times, zone, channels: dict, labels: dict | None = None) -> TimeSeries:
    """A `TimeSeries` from local times as the file writes them: `times` are datetimes
    or texts that pandas reads, in the time zone `zone` where they have none."""
    import pandas as pd

    stamps = pd.to_datetime(pd.Series(times))
    if stamps.dt.tz is None:
        stamps = stamps.dt.tz_localize(zone, ambiguous='NaT', nonexistent='NaT')
    keep = stamps.notna().to_numpy()
    stamps = stamps[keep]
    start = stamps.iloc[0].to_pydatetime()
    seconds = (stamps - stamps.iloc[0]).dt.total_seconds().to_numpy(dtype=np.float64)
    return TimeSeries(
        start=start,
        time=seconds,
        channels={k: np.asarray(v, dtype=np.float64)[keep] for k, v in channels.items()},
        labels={k: [x for x, ok in zip(v, keep) if ok] for k, v in (labels or {}).items()},
    )
