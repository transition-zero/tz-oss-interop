from interop_testing import run_pipeline, write_pipeline
from pytest_bdd import given, parsers, scenarios, when

scenarios("sienna_to_osemosys/round_trip.feature")

# Written by the test rather than shipped: going out and back checks that the two legs agree,
# which is not a translation that the menu is asked for, and shipping it would offer OSeMOSYS
# as a destination from OSeMOSYS. The chain asks the sink for every parameter, because the
# core OSeMOSYS parameter set leaves 28 of the 82 out.
_ROUND_TRIP_PIPELINE = """\
source_framework: osemosys-csv
destination_framework: osemosys-csv
compose:
  - pipeline: osemosys-csv-to-sienna
    params:
      osemosys_to_sienna_map_components.year: earliest
      emit_sienna_files.output_system_json_file_path: system.json
      emit_sienna_files.output_h5_file_path: system_time_series_storage.h5
      emit_sienna_files.output_extensions_file_path: extensions.json
  - pipeline: sienna-to-osemosys-csv
    params:
      stage_sienna_system_json.system_json_path: {system}
      stage_sienna_system_json.time_series_h5_path: {h5}
      stage_sienna_system_json.extensions_json_path: {extensions}
      emit_osemosys_csv.wants_every_parameter: true
""".format(
    system="$osemosys-csv-to-sienna.emit_sienna_files.output_system_json_file_path",
    h5="$osemosys-csv-to-sienna.emit_sienna_files.output_h5_file_path",
    extensions="$osemosys-csv-to-sienna.emit_sienna_files.output_extensions_file_path",
)
_MAPPINGS_PATH = "user_mappings.yaml"
_WRITTEN_MAPPINGS_PATH = "outputs/osemosys_mappings.yaml"


@given(parsers.parse('a project-local pipeline "{name}" chaining osemosys-csv-to-sienna then back'))
def given_round_trip_pipeline(name: str) -> None:
    write_pipeline(name, _ROUND_TRIP_PIPELINE)


@when(
    parsers.parse('I run the round trip "{pipeline}" from "{source_dir}" into "{output_dir}"'),
    target_fixture="pipeline_exit_code",
)
def run_the_round_trip(pipeline: str, source_dir: str, output_dir: str) -> int:
    overrides = [
        f"source.config_path={source_dir}/config.yaml",
        f"source.csv_dir={source_dir}/csv",
        f"sink[0].output_config_path={output_dir}/config.yaml",
        f"sink[0].output_csv_dir={output_dir}/csv",
        f"sink[0].output_mappings_path={_WRITTEN_MAPPINGS_PATH}",
    ]
    return run_pipeline(pipeline, overrides=overrides, user_mappings_path=_MAPPINGS_PATH)
