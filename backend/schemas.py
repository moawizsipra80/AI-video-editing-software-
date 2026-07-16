from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import List, Literal, Optional

from pydantic import AliasChoices, BaseModel, ConfigDict, Field, model_validator


class JobStatus(str, Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class VideoMetadata(BaseModel):
    width: int
    height: int
    duration: float
    fps: float
    codec: str


class CropPlan(BaseModel):
    x_offset: int
    y_offset: int
    width: int
    height: int


class OutputSettings(BaseModel):
    target_format: str = "vertical"
    width: int = 720
    height: int = 1280
    codec: str = "h264"
    pixel_format: str = "yuv420p"


AnimationType = Literal[
    "none", "slide_from_left", "slide_from_right", "slide_from_top",
    "slide_from_bottom", "slide_to_left", "slide_to_right", "slide_to_top",
    "slide_to_bottom", "scale_in", "scale_out", "fade_in", "fade_out",
    "rotate_in", "rotate_out", "zoom_in", "zoom_out", "drop_bounce",
    "flip_in", "flip_out", "pop_in", "blur_in", "blur_out",
]


class AnimationPhase(BaseModel):
    type: AnimationType = "none"
    duration: float = Field(ge=0)
    delay: float = Field(default=0.0, ge=0)


class ElementAnimation(BaseModel):
    enter: AnimationPhase
    hold: AnimationPhase
    exit: AnimationPhase
    loop: Literal[False] = False


# Backwards-compatible name used by earlier callers.
Animation = ElementAnimation


class MotionAsset(BaseModel):
    asset_path: str
    asset_type: Literal["video", "image"] = "video"
    tile_index: int = Field(ge=0)
    relevance_score: Optional[float] = None
    animation: ElementAnimation


class GraphicsScene(BaseModel):
    id: str
    type: str = "motion_grid"
    start_time: float = Field(ge=0)
    duration: float = Field(gt=0)
    layout: Literal["mosaic_4", "mosaic_6", "split_3", "headline_card"]
    headline: str = ""
    assets: List[MotionAsset] = Field(default_factory=list)
    headline_animation: ElementAnimation


class BrollScene(BaseModel):
    asset_path: str
    start_time: float = Field(ge=0)
    duration: float = Field(gt=0)
    fade_in_duration: float = Field(default=0.3, ge=0)
    fade_out_duration: float = Field(default=0.3, ge=0)


class CaptionScene(BaseModel):
    text: str
    start_time: float = Field(ge=0)
    end_time: float = Field(gt=0)


class AudioTrack(BaseModel):
    path: str
    volume: float = Field(default=1.0, ge=0)
    start_time: float = Field(default=0.0, ge=0)
    duration: Optional[float] = Field(default=None, gt=0)


class AudioPlan(BaseModel):
    preserve_source_audio: bool = True
    voiceover: Optional[AudioTrack] = None
    background_music: Optional[AudioTrack] = None
    sfx: List[AudioTrack] = Field(default_factory=list)


class TransitionScene(BaseModel):
    type: str = "fade"
    start_time: float = Field(ge=0)
    duration: float = Field(gt=0)


class EditPlan(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    source_video_path: str = Field(
        validation_alias=AliasChoices("source_video_path", "video_path")
    )
    duration: float = Field(default=0.0, ge=0)
    fps: float = Field(default=30.0, gt=0)
    width: int = Field(default=720, gt=0)
    height: int = Field(default=1280, gt=0)
    protected_intro_seconds: float = Field(default=4.5, ge=0)
    crop: Optional[CropPlan] = None
    graphics_scenes: List[GraphicsScene] = Field(default_factory=list)
    broll_scenes: List[BrollScene] = Field(default_factory=list)
    captions: List[CaptionScene] = Field(default_factory=list)
    audio_plan: AudioPlan = Field(default_factory=AudioPlan)
    transitions: List[TransitionScene] = Field(default_factory=list)
    output_settings: OutputSettings = Field(default_factory=OutputSettings)
    blurred_background: bool = False

    @property
    def video_path(self) -> str:
        return self.source_video_path

    @model_validator(mode="after")
    def fill_legacy_dimensions(self) -> "EditPlan":
        if self.duration == 0 and not (self.graphics_scenes or self.broll_scenes):
            # Legacy formatting-only plans do not know duration yet.
            return self
        if self.duration <= 0:
            raise ValueError("duration must be positive for a timeline EditPlan")
        return self


class Job(BaseModel):
    id: str
    video_path: str
    output_path: Optional[str] = None
    target_format: str
    status: JobStatus
    progress: int = 0
    settings: Optional[EditPlan] = None
    error_message: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
