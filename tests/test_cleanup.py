"""Verify cleanup remains allowlisted and dry runs preserve every file."""

from xps_fitting.cleanup import clean_generated
from xps_fitting.project import initialise_project


def test_cleanup_is_allowlisted_and_dry_run_preserves_everything(tmp_path) -> None:
    project = initialise_project(tmp_path / "project")
    diagnostic = project / "plots" / "diagnostic" / "fit.pdf"
    final_plot = project / "plots" / "final" / "fit.pdf"
    reviewed = project / "artifacts" / "reviewed" / "sample" / "manifest.json"
    raw = project / "data" / "raw" / "sample" / "C1s Scan.VGD"
    for path in (diagnostic, final_plot, reviewed, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("data")

    planned = clean_generated(project, dry_run=True)
    assert set(planned) == {diagnostic}
    assert all(path.exists() for path in (diagnostic, final_plot, reviewed, raw))

    removed = clean_generated(project, dry_run=False)
    assert set(removed) == {diagnostic}
    assert not diagnostic.exists()
    assert final_plot.exists() and reviewed.exists() and raw.exists()
