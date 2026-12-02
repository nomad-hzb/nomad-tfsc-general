from nomad.config.models.plugins import DashboardEntryPoint


class OutdoorDashboardEntryPoint(DashboardEntryPoint):
    def load(self):
        from nomad_tfsc_general.dashboards.outdoor.app import create_app

        return create_app(self.id_url_safe)


tfsc_outdoor_dashboard = OutdoorDashboardEntryPoint(
    name='Outdoor monitoring',
    description="""
    The outdoor stability tests of TFSC samples across sites: overview, time series,
    normalized degradation with T95/T80, daily yield and correlations with the weather.
    """,
    id_url_safe='outdoor-monitoring',
    launch_modes=['embedded', 'tab'],
)
