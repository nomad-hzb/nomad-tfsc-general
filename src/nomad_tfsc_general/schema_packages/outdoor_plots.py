"""Figures of the outdoor entries, for NOMAD's new GUI: stacked rows over a calendar
time axis in the site's time zone.

Settings the new GUI needs (learned in nomad-ready-pv): it replaces the figure's
template, so hovering and zooming are set explicitly; a legend at the right is cut
off, so it stands above; Plotly ignores time zones, so times are written as local
times of the site and the zone is named on the axis.
"""

from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np
from nomad.datamodel.metainfo.plot import PlotlyFigure

if TYPE_CHECKING:
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import TimeSeries

#: At most this many points per trace; longer series are thinned evenly.
MAX_POINTS = 4000

#: px: the height of one row, and of everything around the rows.
ROW_HEIGHT = 170
FRAME_HEIGHT = 140

ENVIRONMENT_ROWS = [
    ('Irradiance (W/m²)', ['irradiance', 'global_horizontal_irradiance']),
    ('Temperature (°C)', ['ambient_temperature', 'module_temperature']),
    ('Relative humidity (%)', ['relative_humidity']),
    ('Wind speed (m/s)', ['wind_speed']),
    ('Air pressure (mbar)', ['air_pressure']),
    ('Precipitation (mm)', ['precipitation_last_hour', 'precipitation_last_day']),
]
TRACKING_ROWS = [
    ('Power density (mW/cm²)', ['power_density']),
    ('Power (W)', ['power']),
    ('Efficiency (%)', ['efficiency']),
    ('Voltage (V)', ['voltage']),
    ('Current density (mA/cm²)', ['current_density']),
    ('Module temperature (°C)', ['module_temperature']),
]
JV_ROWS = [
    ('PCE (%)', ['efficiency']),
    ('P<sub>MPP</sub> (mW)', ['maximum_power']),
    ('FF (%)', ['fill_factor']),
    ('V<sub>oc</sub> (V)', ['open_circuit_voltage']),
    ('J<sub>sc</sub> (mA/cm²)', ['short_circuit_current_density']),
]
NAMES = {
    'irradiance': 'irradiance (plane of array)',
    'global_horizontal_irradiance': 'global horizontal irradiance',
    'ambient_temperature': 'ambient',
    'module_temperature': 'module',
    'precipitation_last_hour': 'last hour',
    'precipitation_last_day': 'last day',
}

#: W/m²: in the file entries' plots, efficiencies below this irradiance are left out,
#: as in the test entries (there it is set per test); the stored values stay.
EFFICIENCY_IRRADIANCE_THRESHOLD = 200.0


def file_figures(entry) -> list[PlotlyFigure]:
    """The figures of a `TFSC_General_OutdoorFile`."""
    from nomad_tfsc_general.schema_packages.outdoor_package import series_of

    zone = _zone(entry.location_code)
    figures = []
    environment = series_of(entry.environment)
    if environment is not None:
        figures.append(('Environment', _figure([('', environment)], ENVIRONMENT_ROWS, zone)))
    devices = entry.devices or []
    tracking = [(d.sample_id, series_of(d.tracking)) for d in devices]
    tracking = [(name, s) for name, s in tracking if s is not None]
    if tracking:
        figures.append(('Devices', _figure(tracking, TRACKING_ROWS, zone)))
    jv = _by_direction([(d.sample_id, _in_light(series_of(d.jv_parameters))) for d in devices])
    if jv:
        figures.append(('J–V parameters', _figure(jv, JV_ROWS, zone, markers=True)))
    return _plotly(figures)


def _in_light(series):
    """`series` with its efficiency left out in low light, for plotting."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import mask_low_light

    if series is not None and {'efficiency', 'irradiance'} <= set(series.channels):
        mask_low_light(series, series.channels['irradiance'], EFFICIENCY_IRRADIANCE_THRESHOLD)
    return series


def test_figures(test) -> list[PlotlyFigure]:
    """The figures of a `TFSC_General_OutdoorStabilityTest`: the device under the
    weather, then its J–V parameters."""
    from nomad_tfsc_general.schema_packages.outdoor_package import series_of

    zone = _zone(test.location_code)
    device = test.device
    environment = series_of(test.environment)
    tracking = series_of(device.tracking) if device else None
    jv = _by_direction([(test.sample_id, series_of(device.jv_parameters) if device else None)])
    figures = []
    # the environment first: its irradiance is the one drawn where both have one
    traces = [('', s) for s in (environment,) if s is not None]
    traces += [(f'{test.sample_id} tracking', s) for s in (tracking,) if s is not None]
    for name, series in jv:
        shown = series
        if environment is not None:  # its irradiance is drawn once, from the environment
            channels = {k: v for k, v in series.channels.items() if k != 'irradiance'}
            shown = replace(series, channels=channels)
        traces.append((name.replace(test.sample_id, f'{test.sample_id} J–V', 1), shown))
    rows = [
        ('Irradiance (W/m²)', ['irradiance', 'global_horizontal_irradiance']),
        ('Temperature (°C)', ['ambient_temperature', 'module_temperature']),
        ('Power density (mW/cm²)', ['power_density']),
        ('Efficiency (%)', ['efficiency']),
        ('P<sub>MPP</sub> (mW)', ['maximum_power']),
    ]
    if traces:
        figures.append(('Outdoor test', _figure(traces, rows, zone)))
    if jv:
        figures.append(('J–V parameters', _figure(jv, JV_ROWS, zone, markers=True)))
    return _plotly(figures)


def _zone(code: str | None) -> str:
    """The time zone of the site whose location module is `code`."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor import location

    module = location(code)
    return str(module.TIME_ZONE) if module is not None else 'UTC'


def _by_direction(named: list) -> list:
    """The J–V series split by scan direction, named `<sample> <direction>`."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import TimeSeries

    split = []
    for name, series in named:
        if series is None:
            continue
        directions = series.labels.get('scan_direction')
        if not directions:
            split.append((name, series))
            continue
        for direction in dict.fromkeys(directions):
            keep = np.array([d == direction for d in directions])
            split.append(
                (
                    f'{name} {direction}',
                    TimeSeries(
                        start=series.start,
                        time=series.time[keep],
                        channels={k: v[keep] for k, v in series.channels.items()},
                    ),
                )
            )
    return split


def _figure(named: list[tuple[str, 'TimeSeries']], rows, zone: str, markers=False) -> dict:
    """Stacked rows with a shared time axis: the rows of `rows` that any series has
    data for; one trace per series and channel."""
    import pandas as pd
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    shown = [
        (title, channels)
        for title, channels in rows
        if any(_has(series, c) for _, series in named for c in channels)
    ]
    figure = make_subplots(
        rows=len(shown),
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.04,
        subplot_titles=None,
    )
    for row, (title, channels) in enumerate(shown, start=1):
        for name, series in named:
            index = _thinned(len(series.time))
            times = (
                pd.to_datetime(series.absolute_times()[index])
                .tz_localize('UTC')
                .tz_convert(zone)
                .strftime('%Y-%m-%d %H:%M:%S')
                .tolist()
            )
            for channel in channels:
                if not _has(series, channel):
                    continue
                label = ' '.join(filter(None, [name, NAMES.get(channel) if len(channels) > 1 else None]))
                values = series.channels[channel][index]
                figure.add_trace(
                    go.Scatter(
                        x=times,
                        y=[None if np.isnan(v) else float(v) for v in values],
                        name=label or title,
                        legendgroup=label,
                        showlegend=row == _first_row(shown, name, series, channel),
                        mode='markers' if markers else 'lines',
                        line=dict(width=1.5),
                        marker=dict(size=6),
                    ),
                    row=row,
                    col=1,
                )
        figure.update_yaxes(title_text=title, row=row, col=1, fixedrange=False)
    figure.update_xaxes(
        fixedrange=False,
        tickformatstops=[
            dict(dtickrange=[None, 86_400_000], value='%b %d %H:%M'),
            dict(dtickrange=[86_400_000, None], value='%b %d, %Y'),
        ],
        nticks=8,
        tickangle=0,
    )
    figure.update_xaxes(title_text=f'Time ({zone})', row=len(shown), col=1)
    figure.update_layout(
        height=ROW_HEIGHT * len(shown) + FRAME_HEIGHT,
        hovermode='closest',
        showlegend=True,
        legend=dict(orientation='h', x=0, xanchor='left', y=1.02, yanchor='bottom'),
        margin=dict(t=60, b=60),
    )
    return figure.to_plotly_json()


def _first_row(shown, name, series, channel) -> int:
    """The row where the trace of `name`'s `channel` first appears: only that one
    shows in the legend."""
    for row, (_, channels) in enumerate(shown, start=1):
        if channel in channels and _has(series, channel):
            return row
    return 0


def _has(series, channel: str) -> bool:
    values = series.channels.get(channel)
    return values is not None and bool(np.isfinite(values).any())


def _thinned(length: int) -> np.ndarray:
    if length <= MAX_POINTS:
        return np.arange(length)
    return np.unique(np.linspace(0, length - 1, MAX_POINTS).astype(int))


def _plotly(figures: list[tuple[str, dict]]) -> list[PlotlyFigure]:
    return [
        PlotlyFigure(label=label, index=index, open=index == 0, figure=figure)
        for index, (label, figure) in enumerate(figures)
    ]
