"""The interactions of the outdoor dashboard.

Every callback that shows data checks the user again: the list of tests in the browser
only chooses among the tests that NOMAD's search returns for the user now.
"""

import logging
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import numpy as np
from dash import ALL, MATCH, Input, Output, State, ctx, dash_table, dcc, html

from nomad_tfsc_general.dashboards.outdoor import data, filters
from nomad_tfsc_general.dashboards.outdoor.layout import filter_row

logger = logging.getLogger(__name__)

#: The rows of the time-series tab: the device under the weather, then the J–V scans.
TIMESERIES_ROWS = [
    ('Irradiance (W/m²)', ['irradiance', 'global_horizontal_irradiance']),
    ('Temperature (°C)', ['ambient_temperature', 'module_temperature']),
    ('Efficiency (%)', ['efficiency']),
    ('P<sub>MPP</sub> (mW)', ['maximum_power']),
    ('Power density (mW/cm²)', ['power_density']),
    ('FF (%)', ['fill_factor']),
    ('V<sub>oc</sub> (V)', ['open_circuit_voltage']),
    ('J<sub>sc</sub> (mA/cm²)', ['short_circuit_current_density']),
]

#: The overview table: column id -> (header, summary key, factor to the shown unit).
OVERVIEW_COLUMNS = {
    'sample': ('Sample', 'sample_id', None),
    'site': ('Site', 'site_name', None),
    'start': ('Start', 'start', None),
    'last_data': ('Last data', 'last_data', None),
    'days': ('Days', 'days_outdoors', 1),
    'source': ('Efficiency from', 'efficiency_source', None),
    'reference': ('Reference PCE (%)', 'reference_efficiency', 1),
    'latest': ('Latest PCE (%)', 'latest_efficiency', 1),
    'normalized': ('Latest normalized', 'latest_normalized_efficiency', 1),
    't95': ('T95 (h)', 't95', 1 / 3600),
    't80': ('T80 (h)', 't80', 1 / 3600),
    'insolation': ('Insolation (kWh/m²)', 'total_insolation', 1),
    'energy': ('Energy (Wh)', 'total_energy', 1),
}


def register(app) -> None:
    @app.callback(
        Output('tests', 'data'),
        Output('status', 'children'),
        Output('sites', 'options'),
        Input('url', 'pathname'),
        Input('refresh', 'n_clicks'),
    )
    def load_tests(_pathname, _clicks):
        user_id = data.current_user_id()
        if user_id is None:
            return [], 'Log in to NOMAD to see your outdoor tests.', []
        try:
            rows = [_row(ref) for ref in data.visible_tests(user_id)]
        except Exception:
            logger.exception('could not list the outdoor tests')
            return [], 'The outdoor tests could not be loaded.', []
        sites = sorted({(r['location_code'], r['site']) for r in rows if r['location_code']})
        options = [{'label': name or code, 'value': code} for code, name in sites]
        return rows, f'{len(rows)} outdoor tests', options

    @app.callback(
        Output('samples', 'options'),
        Input('sites', 'value'),
        Input('tests', 'data'),
    )
    def sample_options(sites, rows):
        rows = _in_sites(rows or [], sites)
        return [{'label': f'{r["sample"]} · {r["site"]}', 'value': r['entry_id']} for r in rows]

    @app.callback(
        Output('filter-rows', 'children'),
        Input('add-filter', 'n_clicks'),
        Input({'type': 'filter-remove', 'index': ALL}, 'n_clicks'),
        State('filter-rows', 'children'),
        State('samples', 'value'),
        prevent_initial_call=True,
    )
    def edit_filters(_add, _removes, rows, samples):
        rows = list(rows or [])
        trigger = ctx.triggered_id
        if trigger == 'add-filter':
            used = [row['props']['id']['index'] for row in rows]
            return [*rows, filter_row(max(used, default=0) + 1, _quantity_options(samples))]
        if isinstance(trigger, dict) and trigger.get('type') == 'filter-remove':
            if not ctx.triggered[0]['value']:  # a new row's button, not a click
                return rows
            return [row for row in rows if row['props']['id']['index'] != trigger['index']]
        return rows

    @app.callback(
        Output({'type': 'filter-quantity', 'index': ALL}, 'options'),
        Input('samples', 'value'),
        State({'type': 'filter-quantity', 'index': ALL}, 'id'),
    )
    def filter_options(samples, ids):
        return [_quantity_options(samples)] * len(ids)

    @app.callback(
        Output({'type': 'filter-min', 'index': MATCH}, 'placeholder'),
        Output({'type': 'filter-max', 'index': MATCH}, 'placeholder'),
        Input({'type': 'filter-quantity', 'index': MATCH}, 'value'),
        Input('samples', 'value'),
    )
    def filter_placeholders(name, samples):
        tests = _selected_or_none(samples)
        found = filters.span(tests, name) if name and tests else None
        if found is None:
            return 'min', 'max'
        return f'min {found[0]:.4g}', f'max {found[1]:.4g}'

    @app.callback(
        Output('content', 'children'),
        Input('tab', 'value'),
        Input('samples', 'value'),
        Input('sites', 'value'),
        Input('period', 'start_date'),
        Input('period', 'end_date'),
        Input({'type': 'filter-quantity', 'index': ALL}, 'value'),
        Input({'type': 'filter-min', 'index': ALL}, 'value'),
        Input({'type': 'filter-max', 'index': ALL}, 'value'),
        State('tests', 'data'),
    )
    def render(tab, samples, sites, start, end, quantities, lows, highs, rows):  # noqa: PLR0913, PLR0917  (Dash: one argument per input)
        user_id = data.current_user_id()
        if user_id is None:
            return html.P('Log in to NOMAD to see your outdoor tests.')
        try:
            if tab == 'overview':
                return _overview(_in_sites(rows or [], sites))
            tests = _selected(user_id, samples or [])
            if not tests:
                return html.P('Choose one or more samples above.')
            period = _period(start, end)
            set_ranges = filters.ranges(list(zip(quantities, lows, highs)))
            content = _TABS[tab](tests, period, set_ranges)
            if not set_ranges:
                return content
            note = html.P(f'Filtered: {filters.describe(set_ranges)}', className='note')
            return html.Div([note, content])
        except Exception:
            logger.exception('could not draw the outdoor dashboard')
            return html.P('This view could not be drawn; see the server log.')


# Overview


def _row(ref: data.TestRef) -> dict:
    summary = data.summary_of(ref)
    row = {
        'entry_id': ref.entry_id,
        'upload_id': ref.upload_id,
        'location_code': summary.get('location_code'),
        'link': f'[open]({data.entry_url(ref.upload_id, ref.entry_id)})',
    }
    for column, (_, key, factor) in OVERVIEW_COLUMNS.items():
        value = summary.get(key)
        if factor is not None and value is not None:
            value = round(float(value) * factor, 3)
        elif isinstance(value, str) and key in ('start', 'last_data'):
            value = _local_text(value, summary.get('time_zone'))
        row[column] = value
    if not summary:  # processed before tests had a summary
        row['sample'] = ref.name
        row['site'] = ''
        row['source'] = 'reprocess the upload'
    return row


def _overview(rows: list[dict]):
    if not rows:
        return html.P('No outdoor tests to show.')
    columns = [{'name': header, 'id': column} for column, (header, _, _) in OVERVIEW_COLUMNS.items()]
    columns.append({'name': 'Entry', 'id': 'link', 'presentation': 'markdown'})
    return dash_table.DataTable(
        data=rows,
        columns=columns,
        sort_action='native',
        filter_action='native',
        page_size=25,
        # in a new tab; embedded, assets/links.js opens it in the surrounding GUI instead
        markdown_options={'link_target': '_blank'},
        style_table={'overflowX': 'auto'},
        style_cell={'textAlign': 'left', 'padding': '4px 8px'},
        style_header={'fontWeight': 'bold'},
    )


def _in_sites(rows: list[dict], sites) -> list[dict]:
    return [r for r in rows if not sites or r.get('location_code') in sites]


# The graphs


def _timeseries(tests, period, set_ranges):
    from nomad_tfsc_general.schema_packages.outdoor_plots import by_direction, stacked_figure

    named, environments = [], set()
    for test in tests:
        zone = _zone_of(test)  # every series in the local time its files were read in
        environment = _clip(test.environment, period, zone)
        if environment is not None and test.location_code not in environments:
            environments.add(test.location_code)
            named.append((test.site_name, environment, zone))
        tracking = filters.apply(_clip(test.tracking, period, zone), test.environment, set_ranges)
        if tracking is not None:
            named.append((f'{test.label} tracking', tracking, zone))
        jv = filters.apply(_clip(test.jv_parameters, period, zone), test.environment, set_ranges)
        if jv is not None:
            if environment is not None:  # the irradiance is drawn from the environment
                jv = replace(jv, channels={k: v for k, v in jv.channels.items() if k != 'irradiance'})
            named += [(name, series, zone) for name, series in by_direction([(f'{test.label} J–V', jv)])]
    return _graph(stacked_figure(named, TIMESERIES_ROWS, _zone_of(tests[0])))


def _degradation(tests, period, set_ranges):
    from nomad_tfsc_general.schema_packages.outdoor_plots import degradation_figure

    analyses = [(test, *_analysis_of(test, set_ranges)) for test in tests]
    named = [(test.label, daily, test.start) for test, daily, _ in analyses]
    reference = (
        'the first day with at least 3 kept points'
        if set_ranges
        else "its entry's reference (first day with at least 3 points, or as entered)"
    )
    note = html.P(
        f"Each test's daily median efficiency, normalized to {reference}. T95/T80: from the "
        'first data to noon of the first day whose normalized value, as a median over that day '
        "and the 2 days before, is below 0.95/0.80; days count from each test's start.",
        className='note',
    )
    table = dash_table.DataTable(
        data=[
            {
                'test': test.label,
                't95': _hours(lifetimes.get('T95')),
                't80': _hours(lifetimes.get('T80')),
            }
            for test, _, lifetimes in analyses
        ],
        columns=[
            {'name': 'Test', 'id': 'test'},
            {'name': 'T95 (h)', 'id': 't95'},
            {'name': 'T80 (h)', 'id': 't80'},
        ],
        style_cell={'textAlign': 'left', 'padding': '4px 8px'},
        style_header={'fontWeight': 'bold'},
    )
    return html.Div([_graph(degradation_figure(named)), table, note])


def _hours(seconds) -> str:
    return f'{seconds / 3600:.1f}' if seconds is not None else 'not reached'


def _quantity_options(entry_ids) -> list[dict]:
    """The quantities a filter can use: those of the chosen tests, else all known."""
    tests = _selected_or_none(entry_ids)
    names = filters.available(tests) if tests else filters.known()
    return [{'label': filters.label(name), 'value': name} for name in names]


def _selected_or_none(entry_ids) -> list:
    """The chosen tests the current user may see; empty when not logged in."""
    user_id = data.current_user_id()
    if user_id is None or not entry_ids:
        return []
    return _selected(user_id, entry_ids)


def _daily(tests, period, set_ranges):
    from nomad_tfsc_general.schema_packages.outdoor_plots import DAILY_ROWS, stacked_figure

    named = [
        (test.label, _clip(_analysis_of(test, set_ranges)[0], period, _zone_of(test)), _zone_of(test))
        for test in tests
    ]
    named = [item for item in named if item[1] is not None]
    figure = stacked_figure(named, DAILY_ROWS, _zone_of(tests[0]), markers=True, lines=True)
    return _graph(figure)


def _correlations(tests, period, set_ranges):
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.common import TimeSeries
    from nomad_tfsc_general.schema_packages.outdoor_plots import (
        correlation_figure,
        light_panel_figure,
    )

    panel = [
        (
            test.label,
            filters.apply(_clip(test.jv_parameters, period, _zone_of(test)), test.environment, set_ranges),
            test.environment,
            _zone_of(test),
        )
        for test in tests
    ]
    named = []
    for test in tests:
        series = test.tracking if _has(test.tracking, 'efficiency') else test.jv_parameters
        series = filters.apply(_clip(series, period, _zone_of(test)), test.environment, set_ranges)
        if not _has(series, 'efficiency'):
            continue
        irradiance = filters.values_of(series, test.environment, 'irradiance')
        temperature = filters.values_of(series, test.environment, 'temperature')
        channels = {'efficiency': np.array(series.channels['efficiency'], dtype=np.float64)}
        if irradiance is not None:
            channels['irradiance'] = irradiance
        if temperature is not None:
            channels['temperature'] = temperature
        named.append((test.label, TimeSeries(start=series.start, time=series.time, channels=channels)))
    return html.Div(
        [
            _graph(light_panel_figure(panel)),
            _graph(correlation_figure(named, 'irradiance', 'Irradiance (W/m²)')),
            _graph(correlation_figure(named, 'temperature', 'Module or air temperature (°C)')),
        ]
    )


_TABS = {
    'timeseries': _timeseries,
    'degradation': _degradation,
    'daily': _daily,
    'correlations': _correlations,
}


# Helpers


def _selected(user_id: str, entry_ids: list[str]) -> list[data.TestData]:
    """The chosen tests that the user may see now, in the order chosen."""
    visible = {ref.entry_id: ref for ref in data.visible_tests(user_id)}
    return [data.test_data(visible[e]) for e in entry_ids if e in visible]


def _period(start: str | None, end: str | None):
    """The chosen days `(first, last)`, each a date or `None`; `None` for all days.
    They are local days: each site's in its own time zone (see `_clip`)."""
    if not start and not end:
        return None
    first = datetime.fromisoformat(start[:10]).date() if start else None
    last = datetime.fromisoformat(end[:10]).date() if end else None
    return first, last


def _clip(series, period, zone: str):
    """The part of `series` on the chosen days, as local days in `zone`."""
    from zoneinfo import ZoneInfo

    from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import clip

    if series is None or period is None:
        return series
    first, last = period
    zone = ZoneInfo(zone)
    low = (
        datetime.combine(first, datetime.min.time(), zone)
        if first
        else datetime(1970, 1, 1, tzinfo=timezone.utc)
    )
    high = (
        datetime.combine(last + timedelta(days=1), datetime.min.time(), zone)
        if last
        else datetime(2100, 1, 1, tzinfo=timezone.utc)
    )
    return clip(series, low, high - timedelta(microseconds=1))


def _analysis_of(test: data.TestData, set_ranges: list):
    """The test's daily values and T95/T80 (s, by name): as stored without filters;
    with filters, derived again from the points they keep (the reference is then the
    first day with enough of them)."""
    from nomad_tfsc_general.schema_packages.file_parser.outdoor import location
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.analysis import analyse
    from nomad_tfsc_general.schema_packages.file_parser.outdoor.combine import CombinedTest
    from nomad_tfsc_general.schema_packages.outdoor_package import valid_zone

    if not set_ranges:
        stored = {'T95': test.summary.get('t95'), 'T80': test.summary.get('t80')}
        return test.daily, {name: value for name, value in stored.items() if value is not None}
    module = location(test.location_code)
    from nomad_tfsc_general.schema_packages.file_parser.outdoor import default_zone

    zone = valid_zone(test.summary.get('time_zone')) or default_zone(module)
    kept = CombinedTest(
        sample_id=test.sample_id,
        environment=test.environment,
        tracking=filters.apply(test.tracking, test.environment, set_ranges),
        jv_parameters=filters.apply(test.jv_parameters, test.environment, set_ranges),
        load=test.load,
        area=test.area,
    )
    result = analyse(kept, zone)
    return result.daily, result.lifetimes


def _has(series, channel: str) -> bool:
    if series is None:
        return False
    values = series.channels.get(channel)
    return values is not None and bool(np.isfinite(values).any())


def _zone_of(test) -> str:
    """The time zone the test's files were read in, so its plots show their times."""
    from nomad_tfsc_general.schema_packages.outdoor_plots import zone_of

    return test.summary.get('time_zone') or zone_of(test.location_code)


def _local_text(value: str, zone: str | None) -> str:
    """An ISO time as stored (UTC), written as local time of `zone`."""
    from nomad_tfsc_general.schema_packages.outdoor_package import valid_zone

    try:
        moment = datetime.fromisoformat(value.replace('Z', '+00:00'))
        local = valid_zone(zone)
        if local is not None:
            moment = moment.astimezone(local)
        return moment.strftime('%Y-%m-%d %H:%M')
    except ValueError:
        return value[:16].replace('T', ' ')


def _graph(figure: dict):
    return dcc.Graph(figure=figure, config={'displaylogo': False, 'responsive': True})
