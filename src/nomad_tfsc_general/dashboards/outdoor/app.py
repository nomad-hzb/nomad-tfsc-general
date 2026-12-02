"""The FastAPI app that NOMAD mounts at `{api_base_path}/dashboards/{slug}/`, with the
Dash app inside.

Dash is a Flask (WSGI) app; `a2wsgi` runs it inside FastAPI (ASGI). Dash serves its
routes from `/` of the mount (`routes_pathname_prefix`), while the browser requests them
under the full mount path (`requests_pathname_prefix`), which the deployment's
`services` settings give.
"""

from pathlib import Path


def mount_path(slug: str) -> str:
    """Where NOMAD mounts the dashboard, as the browser sees it, ending in `/`."""
    from nomad.config import config

    return config.services.join_path('dashboards', slug).rstrip('/') + '/'


def create_dash(prefix: str):
    """The Dash app, for pages under `prefix`."""
    import dash

    from nomad_tfsc_general.dashboards.outdoor import callbacks, layout

    app = dash.Dash(
        __name__,
        title='Outdoor monitoring',
        requests_pathname_prefix=prefix,
        routes_pathname_prefix='/',
        assets_folder=str(Path(__file__).parent / 'assets'),
        suppress_callback_exceptions=True,
        update_title=None,
    )
    app.layout = layout.page
    callbacks.register(app)
    return app


def create_app(slug: str):
    """The FastAPI app NOMAD mounts for the dashboard `slug`."""
    from a2wsgi import WSGIMiddleware
    from fastapi import FastAPI

    dash_app = create_dash(mount_path(slug))
    app = FastAPI(title='Outdoor monitoring', docs_url=None, redoc_url=None, openapi_url=None)
    app.mount('/', WSGIMiddleware(dash_app.server))
    return app
