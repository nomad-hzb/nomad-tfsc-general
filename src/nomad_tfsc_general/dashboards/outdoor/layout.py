"""The page of the outdoor dashboard: filters on top, one tab per kind of graph."""

from dash import dcc, html

TABS = [
    ('overview', 'Overview'),
    ('timeseries', 'Time series'),
    ('degradation', 'Degradation'),
    ('daily', 'Daily'),
    ('correlations', 'Correlations'),
]


def filter_row(index: int, options: list):
    """One filter, chosen by the user: a quantity, a range, and a button to remove it.
    Its parts have pattern-matching ids `{'type': 'filter-…', 'index': index}`."""

    def part(kind: str) -> dict:
        return {'type': f'filter-{kind}', 'index': index}

    def bound(kind: str):
        return dcc.Input(id=part(kind), type='number', placeholder=kind, debounce=True, className='bound')

    return html.Div(
        id=part('row'),
        className='filter',
        children=[
            dcc.Dropdown(
                id=part('quantity'),
                options=options,
                placeholder='Quantity',
                clearable=False,
                className='filter-quantity',
            ),
            bound('min'),
            html.Span('–'),
            bound('max'),
            html.Button('×', id=part('remove'), n_clicks=0, className='remove', title='Remove this filter'),
        ],
    )


def _control(label: str, component, grow: int = 1):
    return html.Div(
        className='control',
        style={'flexGrow': grow},
        children=[html.Label(label), component],
    )


def page():
    """The page; a function, so that every visit starts fresh."""
    return html.Div(
        className='page',
        children=[
            dcc.Location(id='url'),
            dcc.Store(id='tests'),
            html.Div(
                className='header',
                children=[
                    html.H2('Outdoor monitoring'),
                    html.Span(id='status', className='status'),
                ],
            ),
            html.Div(
                className='controls',
                children=[
                    _control('Sites', dcc.Dropdown(id='sites', multi=True, placeholder='All sites')),
                    _control(
                        'Samples',
                        dcc.Dropdown(id='samples', multi=True, placeholder='Choose samples'),
                        grow=3,
                    ),
                    _control(
                        'Period',
                        dcc.DatePickerRange(id='period', display_format='YYYY-MM-DD', clearable=True),
                    ),
                    html.Button('Refresh', id='refresh', n_clicks=0, className='refresh'),
                ],
            ),
            html.Details(
                className='filters',
                open=True,
                children=[
                    html.Summary('Filters: keep only device points inside these ranges'),
                    html.Div(id='filter-rows', className='filter-rows', children=[]),
                    html.Button('+ Add filter', id='add-filter', n_clicks=0, className='add'),
                    html.Div(
                        className='filter extreme',
                        children=[
                            html.Span('Show the sample with the'),
                            dcc.RadioItems(
                                id='extreme-kind',
                                options=[
                                    {'label': 'highest', 'value': 'max'},
                                    {'label': 'lowest', 'value': 'min'},
                                ],
                                value='max',
                                inline=True,
                                className='extreme-kind',
                            ),
                            dcc.Dropdown(
                                id='extreme-quantity',
                                placeholder='Quantity',
                                className='filter-quantity',
                            ),
                        ],
                    ),
                    html.P(
                        'Add a filter, choose a quantity of the chosen samples and set a minimum, '
                        "a maximum or both; the fields show the data's range. Points must pass all "
                        'filters. The weather stays as context; a quantity a device does not have '
                        '(e.g. FF with MPP tracking) does not filter it. Daily values, degradation '
                        'and T95/T80 are derived again from the kept points, with the first day '
                        'with enough of them as reference. "Show the sample with the highest/'
                        'lowest" looks among the chosen samples (all of the chosen sites if none '
                        'are chosen), in the chosen period and after the filters, names the '
                        'sample, the value and its time, and shows only that sample; clear the '
                        'quantity to show all again.',
                        className='note',
                    ),
                ],
            ),
            dcc.Tabs(
                id='tab',
                value='overview',
                children=[dcc.Tab(label=label, value=value) for value, label in TABS],
            ),
            dcc.Loading(html.Div(id='content', className='content')),
        ],
    )
