from unittest.mock import MagicMock

from agents.graphics_agent import GraphicsAgent
from backend.schemas import EditPlan
from backend.timeline_validator import validate_edit_plan_timeline


def test_real_job_data_creates_valid_split_scene(tmp_path):
    source = tmp_path / "source.mp4"
    source.write_bytes(b"source")
    assets = []
    for index in range(3):
        path = tmp_path / f"broll-{index}.mp4"
        path.write_bytes(b"asset")
        assets.append({"local_path": str(path), "asset_type": "video", "relevance_score": None})

    result = GraphicsAgent().run(
        job_id="job",
        db=MagicMock(),
        transcript_segments=[
            {"start": 0.0, "end": 2.06, "text": "Welcome to Day 5"},
            {"start": 6.28, "end": 9.74, "text": "After that, we completed our frontend"},
        ],
        selected_assets=assets,
        video_duration=36.0,
        video_topic="SaaS product review",
    )

    assert len(result["graphics_scenes"]) == 1
    assert result["graphics_scenes"][0]["layout"] == "split_3"
    assert result["graphics_scenes"][0]["headline"].startswith("After that")

    plan = EditPlan(
        source_video_path=str(source), duration=36, fps=30, width=720, height=1280,
        graphics_scenes=result["graphics_scenes"],
    )
    validate_edit_plan_timeline(plan)


def test_weak_transcript_still_creates_visible_motion_scenes(tmp_path):
    asset = tmp_path / "single-broll.mp4"
    asset.write_bytes(b"asset")

    result = GraphicsAgent().run(
        job_id="fallback-job",
        db=MagicMock(),
        transcript_segments=[
            {"start": 0.0, "end": 2.0, "text": "Short introduction"},
        ],
        selected_assets=[
            {"local_path": str(asset), "asset_type": "video", "relevance_score": None},
        ],
        video_duration=40.0,
        video_topic="SaaS product review",
    )

    assert len(result["graphics_scenes"]) == 3
    assert result["graphics_scenes"][0]["layout"] == "split_3"
    assert len(result["graphics_scenes"][0]["assets"]) == 3
    assert all(scene["start_time"] >= 4.5 for scene in result["graphics_scenes"])
