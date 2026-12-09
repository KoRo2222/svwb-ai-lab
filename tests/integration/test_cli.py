import subprocess
from importlib.metadata import version


def test_installed_cli_displays_help() -> None:
    result = subprocess.run(["svlab", "--help"], capture_output=True, text=True, check=True)

    assert "usage: svlab" in result.stdout
    assert "--version" in result.stdout
    assert not result.stderr


def test_installed_cli_displays_version() -> None:
    result = subprocess.run(["svlab", "--version"], capture_output=True, text=True, check=True)

    assert result.stdout.strip() == f"svlab {version('svwb-ai-lab')}"
    assert not result.stderr


def test_installed_cli_without_arguments_displays_help() -> None:
    result = subprocess.run(["svlab"], capture_output=True, text=True, check=True)

    assert "usage: svlab" in result.stdout
    assert not result.stderr
