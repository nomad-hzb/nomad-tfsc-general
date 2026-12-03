from nomad.config.models.plugins import ParserEntryPoint


class TFSCGeneralParserEntryPoint(ParserEntryPoint):
    def load(self):
        from nomad_tfsc_general.parsers.tfsc_general_measurement_parser import (
            TFSCGeneralParser,
        )

        return TFSCGeneralParser(**self.dict())


class TFSCGeneralExperimentParserEntryPoint(ParserEntryPoint):
    def load(self):
        from nomad_tfsc_general.parsers.tfsc_general_batch_parser import (
            TFSCGeneralExperimentParser,
        )

        return TFSCGeneralExperimentParser(**self.dict())


class TFSCOutdoorParserEntryPoint(ParserEntryPoint):
    def load(self):
        from nomad_tfsc_general.parsers.outdoor_parser import TFSCOutdoorParser

        return TFSCOutdoorParser(**self.dict())


tfsc_outdoor_parser = TFSCOutdoorParserEntryPoint(
    name='TFSCOutdoorParser',
    description="""
    Outdoor monitoring files of the TFSC outdoor sites. A file is taken only if one
    of the location modules in `file_parser/outdoor` recognizes it.
    """,
    mainfile_name_re=r'^.+\.(csv|CSV|txt|TXT|dat|DAT|tsv|TSV)$',
    mainfile_mime_re=r'(application|text)/.*',
)


tfsc_general_parser = TFSCGeneralParserEntryPoint(
    name='TFSCGeneralParser',
    description='Parser for TFSC General files',
    mainfile_name_re='^.+\.(IV|MPP|JV|iv|jv|mpp)(\..{1,4})?$',
    mainfile_mime_re='(application|text|image)/.*',
)


tfsc_general_experiment_experiment_parser = TFSCGeneralExperimentParserEntryPoint(
    name='TFSCGeneralBatchParser',
    description='Parser for TFSC General Batch xlsx files',
    mainfile_name_re="""^(.+\.xlsx)$""",
    # mainfile_contents_re='Experiment Info',
    mainfile_mime_re='(application|text|image)/.*',
)
