"""
Graphics & Motion Composition Agent.

This agent does not render or copy video files.
It generates structured motion-scene instructions for the EditPlan.
"""

from __future__ import annotations

import logging
import random
from itertools import cycle, islice
from typing import Any
from backend.schemas import GraphicsScene

logger = logging.getLogger("GraphicsAgent")


class GraphicsAgent:
    name = "Graphics & Motion Composition"

    PROTECTED_INTRO_SECONDS = 4.5

    SUPPORTED_LAYOUTS = {
        "mosaic_4",
        "mosaic_6",
        "mosaic_9",
        "split_vertical_2",
        "split_horizontal_2",
        "split_3",
        "website_showcase",
        "image_with_text",
        "headline_card",
    }

    def run(
        self,
        job_id: str,
        db: Any,
        transcript_segments: list[dict],
        selected_assets: list[dict],
        video_duration: float,
        video_topic: str = "",
    ) -> dict:
        db.upsert_agent_step(
            job_id,
            self.name,
            "RUNNING",
            20,
            "Planning motion graphics scenes...",
        )

        try:
            planned = self._create_motion_grid_scenes(
                job_id=job_id,
                transcript_segments=transcript_segments,
                selected_assets=selected_assets,
                video_duration=video_duration,
                video_topic=video_topic,
            )

            scenes = [GraphicsScene.model_validate(scene).model_dump() for scene in planned]

            result = {
                "graphics_scenes": scenes,
                "protected_intro_seconds": self.PROTECTED_INTRO_SECONDS,
            }

            db.upsert_agent_step(
                job_id,
                self.name,
                "DONE",
                100,
                f"Created {len(scenes)} motion graphics scene(s).",
            )

            return result

        except Exception as exc:
            logger.exception("[GraphicsAgent] Planning failed")

            db.upsert_agent_step(
                job_id,
                self.name,
                "FAILED",
                100,
                f"Graphics planning failed: {exc}",
            )

            return {
                "graphics_scenes": [],
                "error": str(exc),
            }

    def _create_motion_grid_scenes(
        self,
        job_id: str,
        transcript_segments: list[dict],
        selected_assets: list[dict],
        video_duration: float,
        video_topic: str,
    ) -> list[dict]:
        eligible_segments = [
            segment
            for segment in transcript_segments
            if float(segment.get("start", 0)) >= self.PROTECTED_INTRO_SECONDS
        ]

        # Weak/short transcription must not silently remove all motion
        # graphics. Create well-spaced topic-based moments so every normal
        # length export still contains visible animated scenes.
        if not eligible_segments and video_duration >= 8.0:
            fallback_starts = [
                start for start in (8.0, 16.0, 24.0)
                if start + 3.0 <= video_duration
            ]
            eligible_segments = [
                {
                    "start": start,
                    "end": min(start + 3.5, video_duration),
                    "text": video_topic or "Featured moment",
                }
                for start in fallback_starts
            ]

        if not eligible_segments:
            return []

        # Pick up to three transcript moments, spaced far enough apart that
        # replacement scenes never overlap or overwhelm the speaker footage.
        chosen = []
        previous_end = self.PROTECTED_INTRO_SECONDS - 2.0
        for segment in eligible_segments:
            start = float(segment.get("start", 0))
            if start >= previous_end + 2.0 and start + 2.0 <= video_duration:
                chosen.append(segment)
                previous_end = start + 4.0
            if len(chosen) == 3:
                break

        rng = random.Random(job_id)
        scenes = []
        layout_cycle = ["split_3", "mosaic_4", "mosaic_6"]
        for scene_index, segment in enumerate(chosen):
            start_time = max(self.PROTECTED_INTRO_SECONDS, float(segment["start"]))
            scene_duration = min(4.0, video_duration - start_time)
            if scene_duration < 2.0:
                continue
            available_assets = list(selected_assets)
            rng.shuffle(available_assets)
            if available_assets:
                layout = layout_cycle[scene_index % len(layout_cycle)]
                needed = {"split_3": 3, "mosaic_4": 4, "mosaic_6": 6}[layout]
                # The product deliberately collects one relevant stock video.
                # Reuse that moving video across an animated layout rather than
                # requiring multiple unrelated stock clips.
                assets = list(islice(cycle(available_assets), needed))
            else:
                layout, assets = "headline_card", []
            scenes.append(self._build_scene(
                scene_index, segment, assets, layout, start_time,
                scene_duration, video_topic, rng,
            ))
        return scenes

    def _build_scene(self, scene_index, segment, assets, layout, start_time,
                     scene_duration, video_topic, rng) -> dict:
        return {
            "id": f"motion-grid-{int(start_time * 1000)}",
            "type": "motion_grid",
            "start_time": start_time,
            "duration": scene_duration,
            "layout": layout,
            "headline": self._create_headline(str(segment.get("text", "")), video_topic),
            "assets": [
                {
                    "asset_path": asset.get("local_path")
                    or asset.get("storage_path"),
                    "asset_type": asset.get("asset_type", "video"),
                    "tile_index": index,
                    "relevance_score": asset.get("relevance_score"),
                    "animation": self._animation_for_tile(index, scene_duration, rng),
                }
                for index, asset in enumerate(assets)
            ],
            "headline_animation": {
                "enter": {
                    "type": rng.choice([
                        "slide_from_right", "slide_from_left", "drop_bounce", "rotate_in",
                        "zoom_in", "flip_in", "pop_in", "blur_in",
                    ]),
                    "duration": 0.45,
                },
                "hold": {
                    "duration": max(0.5, scene_duration - 1.0),
                },
                "exit": {
                    "type": rng.choice([
                        "slide_to_left", "slide_to_right", "rotate_out", "zoom_out",
                        "flip_out", "blur_out", "fade_out",
                    ]),
                    "duration": 0.55,
                },
                "loop": False,
            },
        }

    def _create_headline(
        self,
        segment_text: str,
        video_topic: str,
    ) -> str:
        cleaned = " ".join(segment_text.split())

        if cleaned:
            words = cleaned.split()
            return " ".join(words[:10])

        if video_topic:
            return video_topic[:80]

        return "Key moment"

    def _animation_for_tile(self, index: int, scene_duration: float, rng: random.Random) -> dict:
        animations = [
            ("slide_from_left", "slide_to_top"),
            ("slide_from_right", "slide_to_left"),
            ("slide_from_bottom", "fade_out"),
            ("scale_in", "scale_out"),
            ("slide_from_top", "slide_to_bottom"),
            ("fade_in", "slide_to_right"),
            ("rotate_in", "rotate_out"),
            ("zoom_in", "zoom_out"),
            ("drop_bounce", "blur_out"),
            ("flip_in", "flip_out"),
            ("pop_in", "scale_out"),
            ("blur_in", "blur_out"),
        ]

        enter, exit_animation = rng.choice(animations)

        delay = index * 0.08
        enter_duration = min(0.4, scene_duration * 0.2)
        exit_duration = min(0.5, scene_duration * 0.25)
        hold_duration = max(0.0, scene_duration - delay - enter_duration - exit_duration)
        return {
            "enter": {
                "type": enter,
                "duration": enter_duration,
                "delay": delay,
            },
            "hold": {
                "duration": hold_duration,
            },
            "exit": {
                "type": exit_animation,
                "duration": exit_duration,
            },
            "loop": False,
        }
