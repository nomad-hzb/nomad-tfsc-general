"""The outdoor monitoring dashboard: a Dash app, mounted by NOMAD as a dashboard.

- `app.py`: the FastAPI app NOMAD mounts, with the Dash (Flask) app inside.
- `data.py`: who is logged in, which tests they may see, and their data, cached.
- `layout.py`, `callbacks.py`: the page and its interactions.
- `assets/`: the GUI's colours and light/dark mode for the embedded page.

The figures come from `schema_packages/outdoor_plots.py`, shared with the entries.
"""
