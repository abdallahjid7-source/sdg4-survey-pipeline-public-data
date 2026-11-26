import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sdg4_pipeline.ingest import read_folder  # noqa: E402
from sdg4_pipeline.schema import default_round  # noqa: E402
from sdg4_pipeline.sources.worldbank import build  # noqa: E402
from sdg4_pipeline.submissions import generate_submissions  # noqa: E402


@pytest.fixture(scope="session")
def survey():
    return default_round(2024)


@pytest.fixture(scope="session")
def snapshot():
    return build()


@pytest.fixture(scope="session")
def submissions_dir(tmp_path_factory, survey):
    folder = tmp_path_factory.mktemp("submissions")
    generate_submissions(folder, survey=survey)
    return folder


@pytest.fixture(scope="session")
def submissions(submissions_dir):
    data, _ = read_folder(submissions_dir)
    return data


@pytest.fixture(scope="session")
def read_log(submissions_dir):
    _, log = read_folder(submissions_dir)
    return log
