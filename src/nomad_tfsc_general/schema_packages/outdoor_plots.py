"""Figures of the outdoor workflow, shared by the entries and the outdoor dashboard:
stacked rows over a calendar time axis, normalized degradation over days outdoors, and
efficiency against irradiance or temperature.

Settings the new GUI needs (learned in nomad-ready-pv): it replaces the figure's
template, so hovering and zooming are set explicitly; a legend at the right is cut
off, so it stands above; Plotly ignores time zones, so times are written as local
times of the site and the zone is named on the axis. Backgrounds are transparent, so
the figures read in light and dark mode.
"""

from dataclasses import replace
from typing import TYPE_CHECKING

import numpy as np
from nomad.datamodel.metainfo.plot import PlotlyFigure

# W/m²: below it efficiencies are left out, in the file entries' plots as in the test
# entries (there it is set per test); the stored values stay.
from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import (
    EFFICIENCY_IRRADIANCE_THRESHOLD,
)
from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import MAX_GAP, has_values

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
#: The J–V parameters besides the efficiency and power.
JV_DETAIL_ROWS = [
    ('FF (%)', ['fill_factor']),
    ('V<sub>oc</sub> (V)', ['open_circuit_voltage']),
    ('J<sub>sc</sub> (mA/cm²)', ['short_circuit_current_density']),
]
JV_ROWS = [
    ('PCE (%)', ['efficiency']),
    ('P<sub>MPP</sub> (mW)', ['maximum_power']),
    *JV_DETAIL_ROWS,
]
#: The device under the weather: the test entry's overview; the dashboard adds
#: `JV_DETAIL_ROWS`.
TEST_ROWS = [
    ('Irradiance (W/m²)', ['irradiance', 'global_horizontal_irradiance']),
    ('Temperature (°C)', ['ambient_temperature', 'module_temperature']),
    ('Power density (mW/cm²)', ['power_density']),
    ('Efficiency (%)', ['efficiency']),
    ('P<sub>MPP</sub> (mW)', ['maximum_power']),
]
DAILY_ROWS = [
    ('Normalized efficiency', ['normalized_efficiency']),
    ('Median PCE (%)', ['median_efficiency']),
    ('Energy (Wh)', ['energy']),
    ('Insolation (kWh/m²)', ['insolation']),
    ('Performance ratio (%)', ['performance_ratio']),
    ('Mean temperature (°C)', ['mean_ambient_temperature', 'mean_module_temperature']),
]
NAMES = {
    'irradiance': 'irradiance (plane of array)',
    'global_horizontal_irradiance': 'global horizontal irradiance',
    'ambient_temperature': 'ambient',
    'module_temperature': 'module',
    'precipitation_last_hour': 'last hour',
    'precipitation_last_day': 'last day',
    'mean_ambient_temperature': 'ambient',
    'mean_module_temperature': 'module',
}


#: Fractions of the reference efficiency drawn as lines in the degradation figure.
LIFETIME_LEVELS = {'T95': 0.95, 'T80': 0.80}

TRANSPARENT = 'rgba(0, 0, 0, 0)'

#: The colours of the samples where a figure has no legend (Plotly's default colours).
COLOURS = [
    '#636efa',
    '#ef553b',
    '#00cc96',
    '#ab63fa',
    '#ffa15a',
    '#19d3f3',
    '#ff6692',
    '#b6e880',
    '#ff97ff',
    '#fecb52',
]
#: How the traces of one sample in one row differ, e.g. tracking and J–V scans.
DASHES = ['solid', 'dot', 'dash', 'dashdot', 'longdash']
SYMBOLS = ['circle', 'square', 'diamond', 'triangle-up', 'x']


# The entries' figures


def file_figures(entry) -> list[PlotlyFigure]:
    """The figures of a `TFSC_General_OutdoorFile`."""
    from nomad_tfsc_general.schema_packages.outdoor_package import series_of

    zone = entry.time_zone or zone_of(entry.location_code)
    figures = []
    environment = series_of(entry.environment)
    if environment is not None:
        figures.append(('Environment', stacked_figure([('', environment)], ENVIRONMENT_ROWS, zone)))
    devices = entry.devices or []
    tracking = [(d.sample_id, series_of(d.tracking)) for d in devices]
    tracking = [(name, s) for name, s in tracking if s is not None]
    if tracking:
        figures.append(('Devices', stacked_figure(tracking, TRACKING_ROWS, zone)))
    jv = by_direction([(d.sample_id, in_light(series_of(d.jv_parameters))) for d in devices])
    if jv:
        figures.append(('J–V parameters', stacked_figure(jv, JV_ROWS, zone, markers=True)))
    return _plotly(figures)


def test_figures(test) -> list[PlotlyFigure]:
    """The figures of a `TFSC_General_OutdoorStabilityTest`: the device under the
    weather, the daily values and degradation, then its J–V parameters."""
    from nomad_tfsc_general.schema_packages.outdoor_package import series_of

    zone = test.time_zone or zone_of(test.location_code)
    device = test.device
    environment = series_of(test.environment)
    tracking = series_of(device.tracking) if device else None
    jv = by_direction([(test.sample_id, series_of(device.jv_parameters) if device else None)])
    daily = series_of(test.daily)
    figures = []
    traces = test_traces(test.sample_id, environment, tracking, jv)
    if traces:
        figures.append(('Outdoor test', stacked_figure(traces, TEST_ROWS, zone)))
    if daily is not None:
        figures.append(('Daily', stacked_figure([('', daily)], DAILY_ROWS, zone, markers=True, lines=True)))
        figures.append(('Degradation', degradation_figure([(test.sample_id, daily, test.datetime)])))
    if jv:
        figures.append(('J–V parameters', stacked_figure(jv, JV_ROWS, zone, markers=True)))
        jv_series = series_of(device.jv_parameters)
        panel = light_panel_figure([(test.sample_id, jv_series, environment, zone)])
        figures.append(('J–V vs solar intensity', panel))
    return _plotly(figures)


# Building blocks, also used by the dashboard


def test_traces(sample_id: str, environment, tracking, jv: list) -> list:
    """The named series of a test for `TEST_ROWS`: the environment first (its
    irradiance is the one drawn), then the tracking, then the J–V scans by direction."""
    traces = [('', s) for s in (environment,) if s is not None]
    traces += [(f'{sample_id} tracking', s) for s in (tracking,) if s is not None]
    for name, series in jv:
        shown = without_irradiance(series) if environment is not None else series
        traces.append((name.replace(sample_id, f'{sample_id} J–V', 1), shown))
    return traces


def without_irradiance(series):
    """`series` without its irradiance: where the environment is drawn too, the
    irradiance is drawn once, from the environment."""
    return replace(series, channels={k: v for k, v in series.channels.items() if k != 'irradiance'})


def in_light(series, threshold: float = EFFICIENCY_IRRADIANCE_THRESHOLD):
    """`series` with its efficiency left out in low light, for plotting."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import mask_low_light

    if series is not None and {'efficiency', 'irradiance'} <= set(series.channels):
        mask_low_light(series, series.channels['irradiance'], threshold)
    return series


def zone_of(code: str | None) -> str:
    """The default time zone of the site whose location module is `code`; entries carry
    their site entry's zone as `time_zone`, which wins."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor import default_zone, location

    return str(default_zone(location(code)))


def by_direction(named: list) -> list:
    """The J–V series split by scan direction, named `<sample> <direction>`."""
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
            split.append((f'{name} {direction}', series.subset(keep)))
    return split


def local_times(series: 'TimeSeries', zone: str, index=None) -> list[str]:
    """The times of `series` as local times of `zone`, as Plotly reads them."""
    times = series.local_times(zone)
    if index is not None:
        times = times[index]
    return times.strftime('%Y-%m-%d %H:%M:%S').tolist()


def stacked_figure(
    named: list[tuple],
    rows,
    zone: str,
    markers: bool = False,
    lines: bool = False,
    isolate: bool = False,
) -> dict:
    """Stacked rows with a shared time axis: the rows of `rows` that any series has
    data for; one trace per series and channel. Lines break at gaps longer than
    `MAX_GAP`; `markers` draws points, with `lines` also lines.

    Times are drawn as local clock times: each item of `named` is `(name, series)`,
    `(name, series, zone)` or `(name, series, zone, meta)`, and each series is drawn in
    its own zone (default `zone`), the one its files were read in, so it shows the
    times the files hold. Series of sites in different zones share the axis in their
    local times.

    With `isolate` (the dashboard) there is no legend: each sample has one colour, its
    traces in a row differ by dash and marker, and each trace carries its `meta`
    (`{'sample': …, 'site': …}`; `sample` is `None` for the weather), which the
    dashboard's `isolate.js` uses to show one sample when a point is clicked."""
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    named = [
        (
            item[0],
            item[1],
            item[2] if len(item) > 2 else zone,
            item[3] if len(item) > 3 else {'sample': item[0], 'site': None},
        )
        for item in named
    ]
    colours = {}
    for _, _, _, meta in named:
        key = _colour_key(meta)
        colours.setdefault(key, COLOURS[len(colours) % len(COLOURS)])
    shown = [
        (title, channels)
        for title, channels in rows
        if any(has_values(series, c) for _, series, _, _ in named for c in channels)
    ]
    if not shown:
        return _empty_figure()
    figure = make_subplots(rows=len(shown), cols=1, shared_xaxes=True, vertical_spacing=0.04)
    mode = 'lines+markers' if markers and lines else ('markers' if markers else 'lines')
    for row, (title, channels) in enumerate(shown, start=1):
        in_row = {}  # traces of each sample in this row so far
        for name, series, series_zone, meta in named:
            index = _thinned(len(series.time))
            times = local_times(series, series_zone, index)
            for channel in channels:
                if not has_values(series, channel):
                    continue
                label = ' '.join(filter(None, [name, NAMES.get(channel) if len(channels) > 1 else None]))
                x, y = _broken(times, series.time[index], series.channels[channel][index], mode)
                line, marker, extra = dict(width=1.5), dict(size=6), {}
                if isolate:
                    key = _colour_key(meta)
                    place = in_row.get(key, 0)
                    in_row[key] = place + 1
                    line.update(color=colours[key], dash=DASHES[place % len(DASHES)])
                    marker.update(color=colours[key], symbol=SYMBOLS[place % len(SYMBOLS)])
                    extra = dict(meta=meta, showlegend=False)
                else:
                    extra = dict(legendgroup=label, showlegend=row == _first_row(shown, series, channel))
                figure.add_trace(
                    go.Scatter(
                        x=x,
                        y=y,
                        name=label or title,
                        mode=mode,
                        line=line,
                        marker=marker,
                        connectgaps=False,
                        **extra,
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
    zones = sorted({series_zone for _, _, series_zone, _ in named})
    axis = f'Local time ({zones[0]})' if len(zones) == 1 else f'Local time at each site ({", ".join(zones)})'
    figure.update_xaxes(title_text=axis, row=len(shown), col=1)
    _layout(figure, height=ROW_HEIGHT * len(shown) + FRAME_HEIGHT)
    if isolate:
        figure.update_layout(showlegend=False)
    return figure.to_plotly_json()


def degradation_figure(named: list[tuple[str, 'TimeSeries', object]]) -> dict:
    """Normalized efficiency of several tests over days outdoors, with the T95 and T80
    levels. `named` holds `(name, daily series, test start)`; days count from the
    test start, so tests that started at different dates line up."""
    import plotly.graph_objects as go

    figure = go.Figure()
    drawn = False
    for name, daily, start in named:
        if daily is None or not has_values(daily, 'normalized_efficiency'):
            continue
        midnights = daily.absolute_times().astype('datetime64[s]').astype(np.int64)
        origin = start.timestamp() if start is not None else float(midnights[0])
        days = (midnights + 12 * 3600 - origin) / 86400  # each day at its noon
        values = daily.channels['normalized_efficiency']
        keep = np.isfinite(values)
        figure.add_trace(
            go.Scatter(
                x=days[keep].tolist(),
                y=values[keep].tolist(),
                name=name,
                mode='lines+markers',
                line=dict(width=1.5),
                marker=dict(size=6),
            )
        )
        drawn = True
    if not drawn:
        return _empty_figure('No normalized efficiency yet')
    for label, level in LIFETIME_LEVELS.items():
        figure.add_hline(
            y=level,
            line=dict(dash='dash', width=1, color='gray'),
            annotation_text=label,
            annotation_position='bottom right',
        )
    figure.update_xaxes(title_text='Days outdoors', fixedrange=False)
    figure.update_yaxes(title_text='Normalized efficiency', fixedrange=False)
    _layout(figure, height=420)
    return figure.to_plotly_json()


def correlation_figure(named: list[tuple[str, 'TimeSeries']], against: str, title: str) -> dict:
    """Efficiency against the channel `against` (e.g. irradiance), one trace per
    series, coloured by the days since the first point shown."""
    import plotly.graph_objects as go

    figure = go.Figure()
    pairs = [
        (n, s) for n, s in named if s is not None and has_values(s, 'efficiency') and has_values(s, against)
    ]
    if not pairs:
        return _empty_figure(f'No efficiency with {title.lower()}')
    origin = min(float(s.absolute_times()[0].astype('datetime64[s]').astype(np.int64)) for _, s in pairs)
    symbols = ['circle', 'square', 'diamond', 'triangle-up', 'cross', 'x', 'star', 'hexagon']
    for number, (name, series) in enumerate(pairs):
        index = _thinned(len(series.time))
        x = series.channels[against][index]
        y = series.channels['efficiency'][index]
        seconds = series.absolute_times()[index].astype('datetime64[s]').astype(np.int64)
        keep = np.isfinite(x) & np.isfinite(y)
        figure.add_trace(
            go.Scatter(
                x=x[keep].tolist(),
                y=y[keep].tolist(),
                name=name,
                mode='markers',
                marker=dict(
                    size=6,
                    symbol=symbols[number % len(symbols)],
                    color=((seconds[keep] - origin) / 86400).tolist(),
                    colorscale='Viridis',
                    showscale=number == 0,
                    colorbar=dict(title='Days'),
                ),
            )
        )
    figure.update_xaxes(title_text=title, fixedrange=False)
    figure.update_yaxes(title_text='Efficiency (%)', fixedrange=False)
    _layout(figure, height=420)
    return figure.to_plotly_json()


#: The panel of J–V parameters against the solar intensity: (channel, title, factor to
#: the shown unit).
LIGHT_PANEL = [
    ('open_circuit_voltage', 'V<sub>oc</sub> (V)', 1.0),
    ('maximum_power', 'P<sub>MPP</sub> (mW)', 1.0),
    ('short_circuit_current', 'I<sub>sc</sub> (mA)', 1000.0),
    ('fill_factor', 'FF (%)', 1.0),
]


def light_panel_figure(named: list[tuple]) -> dict:
    """Voc, Pmpp, Isc and FF of the J–V scans against the solar intensity (mW/cm²), in
    2 × 2 plots, each point coloured by the outdoor (air) temperature at its time, on one
    colour scale. `named` holds `(name, J–V series, environment, zone)`; the intensity
    is the scan's own, else the site's interpolated, and only points in light (> 0) are
    drawn. Hovering shows the local time of the scan."""
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import (
        interpolate,
        irradiance_at,
    )

    points = []
    for name, series, environment, zone in named:
        if series is None or not any(has_values(series, c) for c, _, _ in LIGHT_PANEL):
            continue
        irradiance = irradiance_at(series, environment)
        if irradiance is None:
            continue
        temperature = None
        if environment is not None and has_values(environment, 'ambient_temperature'):
            temperature = interpolate(environment, 'ambient_temperature', series)
        index = _thinned(len(series.time))
        intensity = np.asarray(irradiance, dtype=np.float64)[index] / 10  # W/m² -> mW/cm²
        light = np.isfinite(intensity) & (intensity > 0)
        points.append((name, series, index, intensity, temperature, light, zone))
    if not points:
        return _empty_figure('No J–V scans with a solar intensity')

    temperatures = np.concatenate(
        [t[index][light] for _, _, index, _, t, light, _ in points if t is not None] or [np.array([])]
    )
    temperatures = temperatures[np.isfinite(temperatures)]
    figure = make_subplots(
        rows=2,
        cols=2,
        subplot_titles=[title for _, title, _ in LIGHT_PANEL],
        horizontal_spacing=0.1,
        vertical_spacing=0.14,
    )
    symbols = ['circle', 'square', 'diamond', 'triangle-up', 'cross', 'x', 'star', 'hexagon']
    for number, (name, series, index, intensity, temperature, light, zone) in enumerate(points):
        times = np.array(local_times(series, zone, index))
        colour = temperature[index] if temperature is not None else np.full(len(index), np.nan)
        for place, (channel, title, factor) in enumerate(LIGHT_PANEL):
            if not has_values(series, channel):
                continue
            values = np.asarray(series.channels[channel], dtype=np.float64)[index] * factor
            keep = light & np.isfinite(values)
            figure.add_trace(
                go.Scatter(
                    x=intensity[keep].tolist(),
                    y=values[keep].tolist(),
                    customdata=np.stack(
                        [times[keep], np.round(colour[keep], 1).astype(object)], axis=-1
                    ).tolist(),
                    name=name or 'J–V scans',
                    legendgroup=name,
                    showlegend=place == 0,
                    mode='markers',
                    marker=dict(
                        size=7,
                        symbol=symbols[number % len(symbols)],
                        color=[None if not np.isfinite(c) else float(c) for c in colour[keep]],
                        coloraxis='coloraxis',
                        line=dict(width=0.5, color='gray'),
                    ),
                    hovertemplate=(
                        f'<b>{name}</b><br>%{{customdata[0]}}<br>'
                        f'intensity %{{x:.2f}} mW/cm²<br>{title} %{{y:.4g}}<br>'
                        'outdoor %{customdata[1]} °C<extra></extra>'
                    ),
                ),
                row=place // 2 + 1,
                col=place % 2 + 1,
            )
    figure.update_xaxes(title_text='Solar intensity (mW/cm²)', fixedrange=False)
    figure.update_yaxes(fixedrange=False)
    _layout(figure, height=720)
    figure.update_layout(
        coloraxis=dict(
            colorscale='RdYlBu_r',
            cmin=float(temperatures.min()) if len(temperatures) else None,
            cmax=float(temperatures.max()) if len(temperatures) else None,
            colorbar=dict(title='Outdoor<br>temperature (°C)', len=0.9),
        )
    )
    return figure.to_plotly_json()


# Helpers


def _layout(figure, height: int) -> None:
    figure.update_layout(
        height=height,
        hovermode='closest',
        showlegend=True,
        legend=dict(orientation='h', x=0, xanchor='left', y=1.02, yanchor='bottom'),
        margin=dict(t=60, b=60),
        paper_bgcolor=TRANSPARENT,
        plot_bgcolor=TRANSPARENT,
    )


def _empty_figure(text: str = 'No data') -> dict:
    import plotly.graph_objects as go

    figure = go.Figure()
    figure.add_annotation(text=text, showarrow=False, x=0.5, y=0.5, xref='paper', yref='paper')
    figure.update_xaxes(visible=False)
    figure.update_yaxes(visible=False)
    _layout(figure, height=200)
    return figure.to_plotly_json()


def _broken(times: list[str], seconds: np.ndarray, values: np.ndarray, mode: str):
    """`x, y` for Plotly, with a `None` point in each gap longer than `MAX_GAP` so
    that lines do not run across nights or outages."""
    y = [None if not np.isfinite(v) else float(v) for v in values]
    if mode == 'markers' or len(seconds) < 2:
        return times, y
    gaps = set(np.nonzero(np.diff(seconds) > MAX_GAP)[0].tolist())
    if not gaps:
        return times, y
    x_out, y_out = [], []
    for i, (t, v) in enumerate(zip(times, y)):
        x_out.append(t)
        y_out.append(v)
        if i in gaps:
            x_out.append(t)
            y_out.append(None)
    return x_out, y_out


def _colour_key(meta: dict) -> str:
    """What a trace takes its colour from: its sample, else its site's weather."""
    return meta.get('sample') or f'site {meta.get("site")}'


def _first_row(shown, series, channel) -> int:
    """The row where the trace of a series' `channel` first appears: only that one
    shows in the legend."""
    for row, (_, channels) in enumerate(shown, start=1):
        if channel in channels and has_values(series, channel):
            return row
    return 0


def _thinned(length: int) -> np.ndarray:
    if length <= MAX_POINTS:
        return np.arange(length)
    return np.unique(np.linspace(0, length - 1, MAX_POINTS).astype(int))


def _plotly(figures: list[tuple[str, dict]]) -> list[PlotlyFigure]:
    return [
        PlotlyFigure(label=label, index=index, open=index == 0, figure=figure)
        for index, (label, figure) in enumerate(figures)
    ]
