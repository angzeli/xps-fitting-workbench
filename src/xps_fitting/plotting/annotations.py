"""Build semantic labels and collision-aware fitted-peak annotations."""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.text import Annotation

from ..result import FitResult
from .annotation_layout import (
    keep_annotations_inside_axes as _keep_annotations_inside_axes,
)
from .annotation_layout import (
    lift_annotations_above_clearance as _lift_annotations_above_clearance,
)
from .annotation_layout import lift_annotations_above_lines as _lift_annotations_above_lines
from .annotation_layout import (
    place_automatic_annotations_locally as _place_automatic_annotations_locally,
)
from .annotation_options import (
    COMPONENT_DISPLAY_LABELS,
    PDI_H_C1S_LABELS,
    SEMANTIC_ANNOTATION_DEFAULTS,
    PeakAnnotationOptions,
    statistics_text,
    validate_peak_annotation_options,
)
from .annotation_options import with_semantic_annotation_defaults as _with_semantic_annotation_defaults
from .themes import PlotTheme


def annotate_peak_positions(
    axis: Axes,
    result: FitResult,
    displayed_components: Mapping[str, np.ndarray],
    component_colours: Mapping[str, str],
    theme: PlotTheme,
    *,
    precision: int = 1,
    include_unit: bool = True,
    leaders: bool = True,
    offsets: Mapping[str, tuple[float, float]] | None = None,
    annotation_options: Mapping[str, Mapping[str, object]] | None = None,
    include_negligible: bool = False,
    clearance_curves: Sequence[np.ndarray] = (),
    obstacles: tuple[Artist, ...] = (),
) -> list[Annotation]:
    """Label fitted centres while anchoring leaders at component apices.

    Candidate text reports each stored fitted centre in eV, but its leader anchor
    uses the sampled component apex. Recipe placement takes precedence over
    semantic defaults and automatic collision handling. Display-point offsets,
    pixel collision geometry, and the configured displacement cap are kept
    separate from scientific data coordinates.
    """
    if isinstance(precision, bool) or not isinstance(precision, int) or precision < 0:
        raise ValueError("peak-position precision must be a non-negative integer")
    manual_offsets = dict(offsets or {})
    for label, offset in manual_offsets.items():
        try:
            offset_x, offset_y = offset
        except (TypeError, ValueError) as exc:
            raise ValueError(f"peak annotation offset for {label!r} must contain two finite values") from exc
        if not all(np.isfinite(value) for value in (offset_x, offset_y)):
            raise ValueError(f"peak annotation offset for {label!r} must contain two finite values")
    recipe_options = dict(annotation_options or {})
    configured_options = validate_peak_annotation_options(
        _with_semantic_annotation_defaults(recipe_options),
        default_connector=leaders,
        max_connector_points=theme.peak_annotation_max_connector_points,
    )

    if not displayed_components:
        return []
    source_maximum = max(
        (float(np.nanmax(np.abs(np.asarray(result.components[label])))) for label in displayed_components),
        default=0.0,
    )
    energy = np.asarray(result.energy)
    clearance_arrays = [np.asarray(curve) for curve in clearance_curves]
    candidates = []
    for label, displayed_curve in displayed_components.items():
        centre = result.fitted_parameters.get(f"{label}.centre")
        if centre is None or not np.isfinite(centre):
            continue
        source_curve = np.asarray(result.components[label])
        amplitude = float(np.nanmax(np.abs(source_curve)))
        if (
            not include_negligible
            and source_maximum > 0
            and amplitude < theme.negligible_component_fraction * source_maximum
        ):
            continue
        displayed_curve = np.asarray(displayed_curve)
        apex_index = int(np.nanargmax(source_curve))
        apex_energy = float(energy[apex_index])
        clearance_height = max(
            [float(displayed_curve[apex_index])]
            + [float(curve[apex_index]) for curve in clearance_arrays if curve.shape == energy.shape]
        )
        candidates.append((float(centre), label, apex_energy, float(displayed_curve[apex_index]), clearance_height))

    x_lower, x_upper = sorted(axis.get_xlim())
    x_span = max(x_upper - x_lower, np.finfo(float).eps)
    collision_distance = theme.peak_annotation_collision_fraction * x_span
    x_margin = 0.015 * x_span
    annotations: list[Annotation] = []
    previous_centre: float | None = None
    stagger_level = 0
    for centre, label, apex_energy, apex_height, clearance_height in sorted(candidates):
        if previous_centre is not None and abs(centre - previous_centre) < collision_distance:
            stagger_level += 1
        else:
            stagger_level = 0
        previous_centre = centre
        configured = configured_options.get(label)
        manual_x, manual_y = (
            configured.offset_points if configured is not None else manual_offsets.get(label, (0.0, 0.0))
        )
        anchor_x = min(max(apex_energy, x_lower + x_margin), x_upper - x_margin)
        apex_y_pixels = axis.transData.transform((anchor_x, apex_height))[1]
        clearance_y_pixels = axis.transData.transform((anchor_x, clearance_height))[1]
        clearance_points = max(0.0, clearance_y_pixels - apex_y_pixels) * 72.0 / axis.figure.dpi
        text = f"{centre:.{precision}f}" + (" eV" if include_unit else "")
        colour = component_colours[label]
        connector = configured.connector if configured is not None else leaders
        arrowprops = None
        if connector:
            arrowprops = {
                "arrowstyle": "-",
                "color": colour,
                "linewidth": theme.peak_annotation_leader_width,
                "shrinkA": 2,
                "shrinkB": 2,
            }
        if configured is None:
            text_offset_y = (
                theme.peak_annotation_offset_points
                + clearance_points
                + stagger_level * theme.peak_annotation_stagger_points
                + manual_y
            )
            horizontal_alignment = "center"
            vertical_alignment = "bottom"
        else:
            text_offset_y = manual_y + (clearance_points if not connector else 0.0)
            horizontal_alignment = configured.horizontal_alignment
            vertical_alignment = configured.vertical_alignment
        annotation = axis.annotate(
            text,
            xy=(anchor_x, apex_height),
            xytext=(
                manual_x,
                text_offset_y,
            ),
            textcoords="offset points",
            ha=horizontal_alignment,
            va=vertical_alignment,
            color=colour,
            fontsize=theme.peak_annotation_size,
            fontweight="bold",
            arrowprops=arrowprops,
            annotation_clip=True,
            zorder=9,
        )
        annotation.set_clip_on(True)
        annotation.set_gid(f"peak-position:{label}")
        # Private Matplotlib metadata carries placement evidence between local passes.
        annotation._xps_component_label = label
        annotation._xps_fitted_centre = centre
        annotation._xps_stagger_level = stagger_level
        annotation._xps_clearance_height = clearance_height
        annotation._xps_explicit_placement = configured is not None
        annotation._xps_recipe_placement = label in recipe_options or label in manual_offsets
        annotation._xps_configured_offset = (manual_x, manual_y) if configured is not None else None
        annotations.append(annotation)
    automatic_annotations = [item for item in annotations if not item._xps_explicit_placement]
    for _ in range(3):
        _lift_annotations_above_lines(axis, automatic_annotations)
        _lift_annotations_above_clearance(axis, automatic_annotations)
    _keep_annotations_inside_axes(axis, annotations, obstacles)
    _place_automatic_annotations_locally(
        axis,
        annotations,
        obstacles=obstacles,
        max_points=theme.peak_annotation_max_automatic_displacement_points,
    )
    return annotations


__all__ = [
    "COMPONENT_DISPLAY_LABELS",
    "PDI_H_C1S_LABELS",
    "SEMANTIC_ANNOTATION_DEFAULTS",
    "PeakAnnotationOptions",
    "annotate_peak_positions",
    "statistics_text",
    "validate_peak_annotation_options",
]
