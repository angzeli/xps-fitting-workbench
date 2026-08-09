"""Display-coordinate collision handling for fitted-peak annotations."""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np
from matplotlib.artist import Artist
from matplotlib.axes import Axes
from matplotlib.text import Annotation, Text
from matplotlib.transforms import Bbox


def place_automatic_annotations_locally(
    axis: Axes,
    annotations: Sequence[Annotation],
    *,
    obstacles: tuple[Artist, ...],
    max_points: float,
) -> None:
    """Replace excessive collision shifts with the clearest nearby placement."""
    canvas = axis.figure.canvas
    canvas.draw()
    renderer = canvas.get_renderer()
    axes_box = axis.get_window_extent(renderer)
    obstacle_boxes = [artist.get_window_extent(renderer) for artist in obstacles if artist.get_visible()]
    line_vertices = [
        line.get_transform().transform_path(line.get_path()).vertices for line in axis.lines if line.get_visible()
    ]
    placed_boxes: list[Bbox] = []

    def overlap_area(first: Bbox, second: Bbox) -> float:
        """Return overlapping display area in squared pixels."""
        width = max(0.0, min(first.x1, second.x1) - max(first.x0, second.x0))
        height = max(0.0, min(first.y1, second.y1) - max(first.y0, second.y0))
        return width * height

    def placement_score(annotation: Annotation) -> tuple[float, float, float, float, int, float]:
        """Rank local candidates by clipping, collisions, crossings, then travel."""
        box = Text.get_window_extent(annotation, renderer)
        outside = (
            max(axes_box.x0 - box.x0, 0.0)
            + max(box.x1 - axes_box.x1, 0.0)
            + max(axes_box.y0 - box.y0, 0.0)
            + max(box.y1 - axes_box.y1, 0.0)
        )
        obstacle_overlap = sum(overlap_area(box, obstacle) for obstacle in obstacle_boxes)
        annotation_overlap = sum(overlap_area(box, placed) for placed in placed_boxes)
        clearance_y = axis.transData.transform((annotation.xy[0], annotation._xps_clearance_height))[1]
        vertical_clearance = max(clearance_y + 3.0 - box.y0, 0.0) if annotation.get_position()[0] == 0 else 0.0
        line_hits = sum(
            int(
                np.count_nonzero(
                    (vertices[:, 0] >= box.x0)
                    & (vertices[:, 0] <= box.x1)
                    & (vertices[:, 1] >= box.y0)
                    & (vertices[:, 1] <= box.y1)
                )
            )
            for vertices in line_vertices
        )
        return (
            outside,
            obstacle_overlap,
            annotation_overlap,
            vertical_clearance,
            line_hits,
            float(np.hypot(*annotation.get_position())),
        )

    for annotation in annotations:
        if annotation._xps_recipe_placement:
            placed_boxes.append(Text.get_window_extent(annotation, renderer))
            continue
        offset_x, offset_y = annotation.get_position()
        displacement = float(np.hypot(offset_x, offset_y))
        if displacement <= max_points:
            placed_boxes.append(Text.get_window_extent(annotation, renderer))
            continue
        scale = max_points / displacement
        nearby_offsets = [
            (offset_x * scale, offset_y * scale),
            annotation._xps_configured_offset,
            (0.0, 20.0),
            (-20.0, 16.0),
            (20.0, 16.0),
            (-28.0, 8.0),
            (28.0, 8.0),
            (-28.0, -8.0),
            (28.0, -8.0),
            (0.0, -20.0),
            (-16.0, -24.0),
            (16.0, -24.0),
            (0.0, -28.0),
        ]
        valid_offsets = [
            offset for offset in nearby_offsets if offset is not None and float(np.hypot(*offset)) <= max_points
        ]
        best_offset = valid_offsets[0]
        best_score: tuple[float, float, float, float, int, float] | None = None
        for candidate in valid_offsets:
            annotation.set_position(candidate)
            score = placement_score(annotation)
            if best_score is None or score < best_score:
                best_offset = candidate
                best_score = score
        annotation.set_position(best_offset)
        placed_boxes.append(Text.get_window_extent(annotation, renderer))


def lift_annotations_above_clearance(axis: Axes, annotations: list[Annotation]) -> None:
    """Preserve the curve clearance after any automatic y-limit expansion."""
    canvas = axis.figure.canvas
    canvas.draw()
    renderer = canvas.get_renderer()
    points_per_pixel = 72.0 / axis.figure.dpi
    padding = 3.0
    for annotation in annotations:
        clearance_y = axis.transData.transform((annotation.xy[0], annotation._xps_clearance_height))[1]
        text_box = Text.get_window_extent(annotation, renderer)
        shift = clearance_y + padding - text_box.y0
        if shift > 0:
            current_x, current_y = annotation.get_position()
            annotation.set_position((current_x, current_y + shift * points_per_pixel))


def lift_annotations_above_lines(axis: Axes, annotations: list[Annotation]) -> None:
    """Lift text above every visible curve that crosses its rendered width."""
    canvas = axis.figure.canvas
    canvas.draw()
    renderer = canvas.get_renderer()
    points_per_pixel = 72.0 / axis.figure.dpi
    padding = 3.0
    paths = [line.get_transform().transform_path(line.get_path()).vertices for line in axis.lines if line.get_visible()]
    for annotation in annotations:
        text_box = Text.get_window_extent(annotation, renderer)
        crossing_heights = [
            float(np.max(vertices[inside, 1]))
            for vertices in paths
            if np.any(inside := ((vertices[:, 0] >= text_box.x0) & (vertices[:, 0] <= text_box.x1)))
        ]
        if not crossing_heights:
            continue
        shift = max(crossing_heights) + padding - text_box.y0
        if shift > 0:
            current_x, current_y = annotation.get_position()
            annotation.set_position((current_x, current_y + shift * points_per_pixel))


def keep_annotations_inside_axes(
    axis: Axes,
    annotations: list[Annotation],
    obstacles: tuple[Artist, ...],
) -> None:
    """Keep annotation text inside the axes and clear of framed legends."""
    if not annotations:
        return
    canvas = axis.figure.canvas
    padding = 3.0
    points_per_pixel = 72.0 / axis.figure.dpi
    for _ in range(5):
        canvas.draw()
        renderer = canvas.get_renderer()
        axes_box = axis.get_window_extent(renderer)
        obstacle_boxes = [artist.get_window_extent(renderer) for artist in obstacles if artist.get_visible()]
        adjusted = False
        placed_boxes: list[Bbox] = []
        for annotation in annotations:
            box = Text.get_window_extent(annotation, renderer)
            shift_x = 0.0
            shift_y = 0.0
            for obstacle_box in obstacle_boxes:
                if not box.overlaps(obstacle_box):
                    continue
                shift_right = obstacle_box.x1 - box.x0 + padding
                shift_left = obstacle_box.x0 - box.x1 - padding
                if box.x1 + shift_right <= axes_box.x1 - padding:
                    shift_x += shift_right
                elif box.x0 + shift_left >= axes_box.x0 + padding:
                    shift_x += shift_left
                else:
                    shift_y += obstacle_box.y0 - box.y1 - padding
            shifted_box = box.translated(shift_x, shift_y)
            for placed_box in placed_boxes:
                if shifted_box.overlaps(placed_box):
                    extra_y = placed_box.y1 - shifted_box.y0 + padding
                    shift_y += extra_y
                    shifted_box = shifted_box.translated(0.0, extra_y)
            shifted_x0 = box.x0 + shift_x
            shifted_x1 = box.x1 + shift_x
            shifted_y0 = box.y0 + shift_y
            shifted_y1 = box.y1 + shift_y
            shift_x += max(axes_box.x0 + padding - shifted_x0, 0.0)
            shift_x += min(axes_box.x1 - padding - shifted_x1, 0.0)
            shift_y += max(axes_box.y0 + padding - shifted_y0, 0.0)
            shift_y += min(axes_box.y1 - padding - shifted_y1, 0.0)
            if shift_x or shift_y:
                current_x, current_y = annotation.get_position()
                annotation.set_position(
                    (
                        current_x + shift_x * points_per_pixel,
                        current_y + shift_y * points_per_pixel,
                    )
                )
                adjusted = True
            placed_boxes.append(box.translated(shift_x, shift_y))
        if not adjusted:
            break
