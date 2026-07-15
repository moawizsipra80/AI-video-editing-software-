from __future__ import annotations

from pathlib import Path

from backend.schemas import EditPlan, ElementAnimation, GraphicsScene


class TimelineValidationError(ValueError):
    pass


LAYOUT_ASSET_COUNTS = {"mosaic_4": 4, "mosaic_6": 6, "split_3": 3, "headline_card": 0}


def _validate_animation(animation: ElementAnimation, scene_duration: float, label: str) -> None:
    if animation.loop:
        raise TimelineValidationError(f"{label} animation must have loop=false")
    total = (
        animation.enter.delay + animation.enter.duration
        + animation.hold.duration + animation.exit.duration
    )
    if total > scene_duration + 1e-6:
        raise TimelineValidationError(
            f"{label} animation phases ({total:.3f}s) exceed scene duration ({scene_duration:.3f}s)"
        )


def validate_edit_plan_timeline(plan: EditPlan, require_assets: bool = True) -> EditPlan:
    if require_assets and not Path(plan.source_video_path).is_file():
        raise TimelineValidationError(f"Source video does not exist: {plan.source_video_path}")

    replacement_scenes: list[tuple[float, float, str]] = []
    for scene in plan.graphics_scenes:
        _validate_replacement_scene(plan, scene.start_time, scene.duration, scene.id)
        required = LAYOUT_ASSET_COUNTS[scene.layout]
        if len(scene.assets) < required:
            raise TimelineValidationError(
                f"Scene {scene.id} layout {scene.layout} requires {required} assets; got {len(scene.assets)}"
            )
        seen_tiles = set()
        for asset in scene.assets:
            if asset.tile_index in seen_tiles:
                raise TimelineValidationError(f"Scene {scene.id} has duplicate tile_index {asset.tile_index}")
            seen_tiles.add(asset.tile_index)
            if require_assets and not Path(asset.asset_path).is_file():
                raise TimelineValidationError(f"Scene {scene.id} asset does not exist: {asset.asset_path}")
            _validate_animation(asset.animation, scene.duration, f"Scene {scene.id} tile {asset.tile_index}")
        _validate_animation(scene.headline_animation, scene.duration, f"Scene {scene.id} headline")
        replacement_scenes.append((scene.start_time, scene.start_time + scene.duration, scene.id))

    for index, scene in enumerate(plan.broll_scenes):
        label = f"broll[{index}]"
        _validate_replacement_scene(plan, scene.start_time, scene.duration, label)
        if require_assets and not Path(scene.asset_path).is_file():
            raise TimelineValidationError(f"{label} asset does not exist: {scene.asset_path}")
        replacement_scenes.append((scene.start_time, scene.start_time + scene.duration, label))

    for caption in plan.captions:
        if caption.end_time <= caption.start_time or caption.end_time > plan.duration + 1e-6:
            raise TimelineValidationError(f"Caption is outside timeline: {caption.start_time}-{caption.end_time}")

    replacement_scenes.sort()
    for previous, current in zip(replacement_scenes, replacement_scenes[1:]):
        if current[0] < previous[1] - 1e-6:
            raise TimelineValidationError(f"Incompatible replacement scenes overlap: {previous[2]} and {current[2]}")
    return plan


def _validate_replacement_scene(plan: EditPlan, start: float, duration: float, label: str) -> None:
    if start < plan.protected_intro_seconds - 1e-6:
        raise TimelineValidationError(
            f"{label} begins at {start:.3f}s before protected intro {plan.protected_intro_seconds:.3f}s"
        )
    if start + duration > plan.duration + 1e-6:
        raise TimelineValidationError(f"{label} ends after video duration {plan.duration:.3f}s")
