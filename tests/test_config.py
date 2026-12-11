from pathlib import Path

import pytest

from resumebuilder.config import ConfigError, data_dir


def test_defaults_to_documents_folder_outside_the_project(tmp_path):
    project = tmp_path / "project"

    assert data_dir(env={}, project_root=project) == (Path.home() / "Documents" / "ResumeBuilder").resolve()


def test_environment_variable_sets_the_data_folder(tmp_path):
    chosen = tmp_path / "my-data"

    assert data_dir(env={"RESUMEBUILDER_DATA_DIR": str(chosen)}, project_root=tmp_path / "project") == chosen.resolve()


def test_data_folder_inside_the_project_is_refused(tmp_path):
    project = tmp_path / "project"

    with pytest.raises(ConfigError, match="inside the project"):
        data_dir(env={"RESUMEBUILDER_DATA_DIR": str(project / "data")}, project_root=project)


def test_the_real_project_refuses_its_own_folder():
    from resumebuilder.config import PROJECT_ROOT

    with pytest.raises(ConfigError):
        data_dir(env={"RESUMEBUILDER_DATA_DIR": str(PROJECT_ROOT)})
