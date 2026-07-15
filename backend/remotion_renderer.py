from __future__ import annotations

import json
import logging
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from backend.schemas import EditPlan
from backend.timeline_validator import validate_edit_plan_timeline

logger = logging.getLogger("RemotionRenderer")


class RemotionRenderError(RuntimeError):
    pass


class RemotionRenderer:
    def __init__(self, project_dir: str | Path | None = None):
        self.project_dir = Path(project_dir or Path(__file__).resolve().parents[1] / "motion-renderer").resolve()

    def render(self, edit_plan: EditPlan | dict, output_path: str | Path, job_id: str = "job") -> Path:
        plan = edit_plan if isinstance(edit_plan, EditPlan) else EditPlan.model_validate(edit_plan)
        validate_edit_plan_timeline(plan, require_assets=True)
        output = Path(output_path).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)

        temp_root = self.project_dir.parent / "media" / "temp" / "remotion"
        temp_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f"remotion-{job_id}-", dir=temp_root) as temp_name:
            work = Path(temp_name)
            public = work / "public"
            public.mkdir()
            props = plan.model_dump(mode="json")
            props["source_video_path"] = self._stage(Path(plan.source_video_path), public, "source")
            for scene_index, scene in enumerate(props["graphics_scenes"]):
                for asset_index, asset in enumerate(scene["assets"]):
                    original = Path(plan.graphics_scenes[scene_index].assets[asset_index].asset_path)
                    asset["asset_path"] = self._stage(original, public, f"scene-{scene_index}-asset-{asset_index}")
            for index, scene in enumerate(props["broll_scenes"]):
                scene["asset_path"] = self._stage(Path(plan.broll_scenes[index].asset_path), public, f"broll-{index}")

            props_path = work / "edit-plan.json"
            props_path.write_text(json.dumps(props, indent=2), encoding="utf-8")
            npx = shutil.which("npx.cmd") or shutil.which("npx") or "npx"
            cmd = [
                npx, "remotion", "render", "src/index.ts", "VideoComposition", str(output),
                "--props", str(props_path), "--public-dir", str(public), "--codec", "h264",
                "--pixel-format", plan.output_settings.pixel_format,
                "--concurrency=1",
            ]
            logger.info("[RemotionRenderer] Exact command: %s", subprocess.list2cmdline(cmd))
            try:
                render_env = os.environ.copy()
                npm_cache_dir = Path(self.project_dir.parents[1] / "media" / "temp" / "npm_cache") if len(self.project_dir.parents) > 1 else Path(self.project_dir.parent / "media" / "temp" / "npm_cache")
                npm_cache_dir.mkdir(parents=True, exist_ok=True)
                render_env.update({
                    "TEMP": str(work),
                    "TMP": str(work),
                    "npm_config_cache": str(npm_cache_dir)
                })
                result = subprocess.run(
                    cmd, cwd=self.project_dir, capture_output=True, text=True, check=False,
                    encoding="utf-8", errors="replace", env=render_env,
                )
            except FileNotFoundError as exc:
                raise RemotionRenderError(f"Remotion executable not found: {exc}") from exc
            logger.info("[RemotionRenderer] stdout:\n%s", (result.stdout or "").rstrip())
            if result.stderr:
                logger.info("[RemotionRenderer] stderr:\n%s", result.stderr.rstrip())
            if result.returncode != 0:
                raise RemotionRenderError(
                    f"Remotion failed with exit code {result.returncode}: {result.stderr[-2000:]}"
                )
            if not output.is_file() or output.stat().st_size == 0:
                raise RemotionRenderError(f"Remotion reported success but output is missing or empty: {output}")
            return output

    @staticmethod
    def _stage(source: Path, public: Path, stem: str) -> str:
        if not source.is_file():
            raise RemotionRenderError(f"Required render asset does not exist: {source}")
        name = f"{stem}{source.suffix.lower()}"
        shutil.copy2(source, public / name)
        return name
