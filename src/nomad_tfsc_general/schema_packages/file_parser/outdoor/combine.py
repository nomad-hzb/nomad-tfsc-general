"""Combining the files of one outdoor test: all series of one device, and the site's
environment over the same period, in time order. No NOMAD imports."""

from dataclasses import dataclass
from datetime import datetime, timezone

import numpy as np

from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import (
    OutdoorFileData,
    TimeSeries,
)

#: Below this irradiance (W/m²) no efficiency is derived: the ratio is too noisy.
EFFICIENCY_IRRADIANCE_THRESHOLD = 100.0


@dataclass
class CombinedTest:
    """The data of one device's outdoor test, from all its files."""

    sample_id: str
    environment: TimeSeries | None
    tracking: TimeSeries | None
    jv_parameters: TimeSeries | None
    load: str | None
    #: cm²
    area: float | None = None
    #: Device points that more than one file holds (overlapping files); each is kept
    #: once, from the file whose data end latest.
    overlapping_points: int = 0


def concatenate(series: list[TimeSeries]) -> TimeSeries | None:
    """One series from several, sorted by time; of points at equal times the one from
    the series listed first is kept, so list the preferred series first. Channels
    missing in some series are NaN there."""
    series = [s for s in series if s is not None and len(s.time)]
    if not series:
        return None
    times = np.concatenate([s.absolute_times() for s in series])
    names = list(dict.fromkeys(name for s in series for name in s.channels))
    labels = list(dict.fromkeys(name for s in series for name in s.labels))
    channels = {
        name: np.concatenate([s.channels.get(name, np.full(len(s.time), np.nan)) for s in series])
        for name in names
    }
    texts = {name: sum((s.labels.get(name, [''] * len(s.time)) for s in series), []) for name in labels}
    order = np.argsort(times, kind='stable')
    times = times[order]
    keep = np.concatenate([[True], times[1:] != times[:-1]])
    order, times = order[keep], times[keep]
    # the first time kept, in the time zone of the first series
    first = times[0].astype('datetime64[ms]').astype(datetime).replace(tzinfo=timezone.utc)
    return TimeSeries(
        start=first.astimezone(series[0].start.tzinfo),
        time=(times - times[0]).astype('timedelta64[ms]').astype(np.float64) / 1000,
        channels={name: values[order] for name, values in channels.items()},
        labels={name: [values[i] for i in order] for name, values in texts.items()},
    )


def clip(series: TimeSeries | None, start, end) -> TimeSeries | None:
    """The part of `series` from `start` to `end` (aware datetimes)."""
    if series is None:
        return None
    times = series.absolute_times()
    low = np.datetime64(start.astimezone(timezone.utc).replace(tzinfo=None), 'ms')
    high = np.datetime64(end.astimezone(timezone.utc).replace(tzinfo=None), 'ms')
    keep = (times >= low) & (times <= high)
    if not keep.any():
        return None
    return concatenate(
        [
            TimeSeries(
                start=series.start,
                time=series.time[keep],
                channels={k: v[keep] for k, v in series.channels.items()},
                labels={k: [x for x, ok in zip(v, keep) if ok] for k, v in series.labels.items()},
            )
        ]
    )


def interpolate(series: TimeSeries, channel: str, onto: TimeSeries) -> np.ndarray:
    """The values of `channel` of `series` at the times of `onto`; NaN outside
    `series` and across gaps longer than an hour."""
    x = series.absolute_times().astype(np.int64)
    y = series.channels[channel]
    at = onto.absolute_times().astype(np.int64)
    values = np.interp(at, x, y, left=np.nan, right=np.nan)
    # no values across long gaps
    index = np.clip(np.searchsorted(x, at), 1, max(len(x) - 1, 1))
    gap = (x[index] - x[index - 1]) > 3600 * 1000
    values[gap & (at != x[index])] = np.nan
    return values


def combine(
    files: list[OutdoorFileData],
    sample_id: str,
    threshold: float = EFFICIENCY_IRRADIANCE_THRESHOLD,
) -> CombinedTest:
    """The test of device `sample_id` from `files`: its tracking and J–V parameters
    over all files, the environment of the same period, and the efficiency where the
    tracking has none and an irradiance of at least `threshold` is known."""
    # Weekly files may continue each other, overlap, or repeat everything before them.
    # Where files overlap, the file whose data end latest wins: a later export of a
    # growing file holds the same rows, possibly re-evaluated.
    files = sorted(files, key=_data_end, reverse=True)
    devices = [d for f in files for d in f.devices if d.sample_id == sample_id]
    tracking = concatenate([d.tracking for d in devices])
    jv_parameters = concatenate([d.jv_parameters for d in devices])
    environment = concatenate([f.environment for f in files])
    given = sum(len(s.time) for d in devices for s in (d.tracking, d.jv_parameters) if s is not None)
    kept = sum(len(s.time) for s in (tracking, jv_parameters) if s is not None)
    device_series = [s for s in (tracking, jv_parameters) if s is not None]
    if environment is not None and device_series:
        start = min(s.start for s in device_series)
        end = max(s.end for s in device_series)
        environment = clip(environment, start, end)

    if tracking is not None and 'power_density' in tracking.channels:
        irradiance = irradiance_at(tracking, environment)
        if irradiance is not None and 'efficiency' not in tracking.channels:
            with np.errstate(divide='ignore', invalid='ignore'):
                # mW/cm² × 10 = W/m²; in %
                tracking.channels['efficiency'] = 1000 * tracking.channels['power_density'] / irradiance
        if irradiance is not None:
            mask_low_light(tracking, irradiance, threshold)
    if jv_parameters is not None and 'efficiency' in jv_parameters.channels:
        irradiance = irradiance_at(jv_parameters, environment)
        if irradiance is not None:
            mask_low_light(jv_parameters, irradiance, threshold)

    loads = {d.load for d in devices if d.load}
    areas = [d.area for d in devices if d.area]
    return CombinedTest(
        sample_id=sample_id,
        environment=environment,
        tracking=tracking,
        jv_parameters=jv_parameters,
        load=', '.join(sorted(loads)) or None,
        area=areas[0] if areas else None,
        overlapping_points=given - kept,
    )


def _data_end(data: OutdoorFileData):
    """When the file's data end, for ordering files newest first."""
    from datetime import datetime, timezone

    end = data.period()[1]
    return end or datetime.min.replace(tzinfo=timezone.utc)


def irradiance_at(series: TimeSeries, environment: TimeSeries | None) -> np.ndarray | None:
    """The irradiance at the times of `series`: its own, else the environment's."""
    if 'irradiance' in series.channels:
        return series.channels['irradiance']
    if environment is not None and 'irradiance' in environment.channels:
        return interpolate(environment, 'irradiance', series)
    return None


def mask_low_light(series: TimeSeries, irradiance: np.ndarray, threshold: float) -> None:
    """Sets the efficiency of `series` to NaN where the irradiance is below
    `threshold` (W/m²) or unknown: there it is noise, e.g. −177 % at dusk."""
    efficiency = np.array(series.channels['efficiency'], dtype=np.float64)
    efficiency[~(irradiance >= threshold)] = np.nan
    series.channels['efficiency'] = efficiency
