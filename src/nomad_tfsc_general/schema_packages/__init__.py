from nomad.config.models.plugins import SchemaPackageEntryPoint


class TFSCGeneralPackageEntryPoint(SchemaPackageEntryPoint):
    def load(self):
        from nomad_tfsc_general.schema_packages.tfsc_general_package import m_package

        return m_package


class TFSCOutdoorPackageEntryPoint(SchemaPackageEntryPoint):
    def load(self):
        from nomad_tfsc_general.schema_packages.outdoor_package import m_package

        return m_package


tfsc_outdoor_package = TFSCOutdoorPackageEntryPoint(
    name='TFSC Outdoor',
    description='Outdoor monitoring files and outdoor stability tests of TFSC.',
)


tfsc_general_package = TFSCGeneralPackageEntryPoint(
    name='TFSC General',
    description='General Thin Film Solar Cell Package',
)
