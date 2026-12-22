"""Used by .github/workflows/planted-flake.yml: only green after a rerun."""
import os


def test_passes_on_the_second_attempt():
    assert os.environ["GITHUB_RUN_ATTEMPT"] != "1"


def test_always_passes():
    assert True
