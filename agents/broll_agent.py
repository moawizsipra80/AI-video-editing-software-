"""
Agent 1: B-roll Collector Agent
Searches Pexels for relevant video clips based on job context.
Features a context-aware Roman Urdu / English search query translator to avoid irrelevant results.
"""
import os
import logging
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import subprocess
import shutil
from typing import Optional
import re

logger = logging.getLogger("BrollAgent")

PEXELS_VIDEO_URL = "https://api.pexels.com/v1/videos/search"


class BrollCollectorAgent:
    """
    Searches Pexels for royalty-free B-roll footage relevant to the video topic.
    Includes a semantic translator to map Roman Urdu/raw descriptions to clean English search terms.
    """
    name = "B-roll Collector"

    @staticmethod
    def _is_usable_video(path: str) -> bool:
        """Reject non-video downloads and clips that are effectively black."""
        try:
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=codec_type:format=duration",
                    "-of", "default=noprint_wrappers=1", path,
                ],
                capture_output=True, text=True, timeout=20,
            )
            if probe.returncode != 0 or "codec_type=video" not in probe.stdout:
                return False
            duration_match = re.search(r"duration=([0-9.]+)", probe.stdout)
            duration = float(duration_match.group(1)) if duration_match else 0.0
            if duration < 1.0:
                return False

            sample_duration = min(duration, 8.0)
            scan = subprocess.run(
                [
                    "ffmpeg", "-hide_banner", "-v", "info", "-t", str(sample_duration),
                    "-i", path, "-vf", "scale=160:-2,blackdetect=d=0.4:pic_th=0.96",
                    "-an", "-f", "null", "-",
                ],
                capture_output=True, text=True, timeout=45,
            )
            black_durations = [
                float(value) for value in re.findall(r"black_duration:([0-9.]+)", scan.stderr)
            ]
            return sum(black_durations) < sample_duration * 0.75
        except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
            logger.warning("[BrollAgent] Could not validate %s: %s", path, exc)
            return False

    def _translate_to_clean_query(self, raw_topic: str) -> str:
        """
        Translates Roman Urdu, cleans stop words, and maps context to highly-relevant English search terms
        suitable for Pexels Video Search.
        """
        text = raw_topic.lower().strip()
        logger.info(f"[BrollAgent] Translating raw topic: '{text}'")

        # Define category matchers
        categories = {
            "tech": ["ai", "artificial intelligence", "automation", "backend", "frontend", "saas", "software", "code", "coding", "codding", "developer", "programming", "database", "app", "website", "tech", "system", "computer", "html", "css", "js", "python"],
            "business": ["business", "startup", "office", "agency", "marketing", "client", "sales", "meeting", "corporate", "teamwork", "dashboard"],
            "travel": ["travel", "vlog", "trip", "explore", "mountains", "beach", "city", "tour", "nature", "outdoor", "landscape"],
            "makeup": ["makeup", "beauty", "cosmetics", "skin", "fashion", "lip", "salon", "tutorial"],
            "fitness": ["fitness", "gym", "workout", "exercise", "training", "muscle", "running", "yoga", "health"],
            "review": ["review", "unboxing", "gadget", "phone", "explain", "camera", "product"]
        }

        # Strong subject indicators outrank generic format words such as
        # "review". A SaaS product review is a software story, not a gadget ad.
        if any(keyword in text for keyword in categories["tech"]):
            query = "software developer coding laptop screen"
            logger.info("[BrollAgent] Strong software context -> searching for '%s'", query)
            return query

        # Count keyword occurrences
        scores = {cat: 0 for cat in categories}
        for cat, keywords in categories.items():
            for kw in keywords:
                if kw in text:
                    scores[cat] += 2
                    # Give extra weight to direct matches
                    matches = re.findall(rf"\b{kw}\b", text)
                    scores[cat] += len(matches)

        # Find the category with maximum score
        max_cat = max(scores, key=scores.get)
        if scores[max_cat] > 0:
            if max_cat == "tech":
                query = "software developer computer coding"
            elif max_cat == "business":
                query = "business office teamwork"
            elif max_cat == "travel":
                query = "nature landscape travel"
            elif max_cat == "makeup":
                query = "makeup artist cosmetics beauty tutorial"
            elif max_cat == "fitness":
                query = "fitness workout gym training"
            elif max_cat == "review":
                query = "technology gadget presentation"
            
            logger.info(f"[BrollAgent] Categorized as '{max_cat}' -> searching for '{query}'")
            return query

        # Fallback keyword extraction: Remove common Urdu/English filler words
        stop_words = {
            "hum", "ne", "kar", "liya", "hai", "apna", "aor", "or", "and", "the", "we", "had", 
            "completed", "done", "of", "our", "to", "in", "is", "a", "this", "that", "it"
        }
        words = re.findall(r"\b[a-zA-Z]{3,}\b", text)
        cleaned_words = [w for w in words if w not in stop_words]
        
        if cleaned_words:
            query = " ".join(cleaned_words[:3])
            logger.info(f"[BrollAgent] No direct category. Using cleaned keywords: '{query}'")
            return query

        # Default fallback
        logger.info("[BrollAgent] Defaulting search query to 'office workplace design'")
        return "office workplace design"

    def run(self, job_id: str, input_path: str, output_path: str, width: int, height: int, duration: float, topic: str, temp_dir: str, db, max_clips: int = 3, apply_fullscreen_overlays: bool = True) -> dict:
        pexels_key = os.getenv("PEXELS_API_KEY", "")
        if not pexels_key:
            logger.warning("PEXELS_API_KEY not set. Skipping B-roll collection.")
            db.upsert_agent_step(
                job_id, self.name, "SKIPPED", 100,
                "No Pexels API key configured. Set PEXELS_API_KEY in .env to enable B-roll.",
                {"clips": [], "skipped": True}
            )
            shutil.copy2(input_path, output_path)
            return {"clips": [], "output_path": output_path, "skipped": True}

        # Get translated context-aware query
        clean_query = self._translate_to_clean_query(topic)

        db.upsert_agent_step(job_id, self.name, "RUNNING", 10,
                             f"Searching Pexels for '{clean_query}'...")
        logger.info(f"[BrollAgent] Searching Pexels for query: '{clean_query}'")

        downloaded = []
        try:
            session = requests.Session()
            retry_policy = Retry(
                total=4, connect=4, read=4, status=4,
                backoff_factor=1.0,
                status_forcelist=(429, 500, 502, 503, 504),
                allowed_methods=frozenset(("GET",)),
            )
            session.mount("https://", HTTPAdapter(max_retries=retry_policy))
            headers = {"Authorization": pexels_key}
            params = {"query": clean_query, "per_page": max(12, max_clips * 3), "orientation": "landscape" if width >= height else "portrait"}
            resp = session.get(PEXELS_VIDEO_URL, headers=headers, params=params, timeout=(15, 30))
            resp.raise_for_status()
            data = resp.json()

            videos = data.get("videos", [])
            if clean_query == "software developer coding laptop screen":
                rejected_terms = {
                    "phone", "smartphone", "mobile", "gadget", "unboxing",
                    "tablet", "hand-holding", "holding-phone",
                }
                relevant_terms = {
                    "code", "coding", "computer", "developer", "development",
                    "laptop", "programming", "software", "workspace", "office",
                }
                relevant_videos = []
                for video in videos:
                    descriptor = " ".join([
                        str(video.get("url", "")),
                        str(video.get("user", {}).get("name", "")),
                    ]).lower()
                    if any(term in descriptor for term in rejected_terms):
                        logger.info("[BrollAgent] Rejecting unrelated phone/gadget result: %s", video.get("url", ""))
                        continue
                    if any(term in descriptor for term in relevant_terms):
                        relevant_videos.append(video)
                videos = relevant_videos
            if not videos:
                db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                     "No B-roll found for topic. Copying original.", {"clips": [], "skipped": False})
                shutil.copy2(input_path, output_path)
                return {"clips": [], "output_path": output_path, "skipped": False}

            os.makedirs(temp_dir, exist_ok=True)
            for i, video in enumerate(videos):
                if len(downloaded) >= max_clips:
                    break
                # Pick the smallest HD file
                files = sorted(video.get("video_files", []),
                               key=lambda f: f.get("width", 0))
                hd_files = [f for f in files if f.get("width", 0) >= 640]
                if not hd_files:
                    continue
                url = hd_files[0]["link"]
                out_path = os.path.join(temp_dir, f"{job_id}_broll_{i}.mp4")
                logger.info(f"[BrollAgent] Downloading clip {i+1}: {url}")
                try:
                    r = session.get(url, stream=True, timeout=(15, 90))
                    r.raise_for_status()
                    with open(out_path, "wb") as f:
                        for chunk in r.iter_content(chunk_size=1024 * 256):
                            if chunk:
                                f.write(chunk)
                except requests.RequestException as download_error:
                    logger.warning("[BrollAgent] Clip %s download failed after retries: %s", i + 1, download_error)
                    if os.path.exists(out_path):
                        os.remove(out_path)
                    continue
                if not self._is_usable_video(out_path):
                    logger.warning("[BrollAgent] Rejecting black, invalid, or non-video B-roll: %s", out_path)
                    os.remove(out_path)
                    continue
                downloaded.append(out_path)
                progress = 20 + int((i + 1) / max_clips * 50)
                db.upsert_agent_step(job_id, self.name, "RUNNING", progress,
                                     f"Downloaded {i+1}/{len(videos)} B-roll clips.")

            # The motion-composition pipeline consumes downloaded clips as tile
            # assets. In that mode, preserve the speaker track here and let
            # Remotion place the clips later.
            if downloaded and not apply_fullscreen_overlays:
                shutil.copy2(input_path, output_path)
                db.upsert_agent_step(
                    job_id, self.name, "DONE", 100,
                    f"Collected {len(downloaded)} B-roll asset(s) for motion composition.",
                    {"clips": downloaded, "placement": "motion_graphics"},
                )
                return {"clips": downloaded, "output_path": output_path, "skipped": False}

            # Apply overlay filters for legacy callers that explicitly request it.
            if downloaded:
                db.upsert_agent_step(job_id, self.name, "RUNNING", 80,
                                     "Overlaying B-roll clips onto primary video track...")
                
                inputs = ["ffmpeg", "-y", "-i", input_path]
                filters = []
                last_label = "0:v"

                # Use up to three well-spaced moving stock inserts after the
                # speaker's introduction. Short videos naturally use fewer.
                candidate_segments = [
                    (4.5, 8.5),
                    (12.0, 16.0),
                    (20.0, 24.0),
                ]
                broll_segments = [
                    (start, min(duration, end))
                    for start, end in candidate_segments
                    if start < duration and min(duration, end) > start
                ]
                broll_segments = [(s, e) for s, e in broll_segments if e > s and s < duration]

                num_clips = min(len(downloaded), len(broll_segments))

                for i in range(num_clips):
                    start, end = broll_segments[i]
                    segment_duration = end - start
                    # Loop short stock footage so it remains moving throughout
                    # its placement instead of freezing into a still frame.
                    inputs += ["-stream_loop", "-1", "-i", downloaded[i]]
                    
                    # Label definitions
                    scaled_broll = f"[broll{i}_scaled]"
                    trimmed_broll = f"[broll{i}_trimmed]"
                    
                    fade_duration = min(0.35, segment_duration / 4)
                    fade_out_start = max(0.0, segment_duration - fade_duration)
                    # Fill the canvas without black bars, add a subtle push-in,
                    # and fade at the boundaries. The stock footage remains a
                    # moving video throughout the insert.
                    filters.append(
                        f"[{i+1}:v]scale={width}:{height}:force_original_aspect_ratio=increase,"
                        f"crop={width}:{height},setsar=1,"
                        f"zoompan=z='min(zoom+0.0005,1.04)':d=1:s={width}x{height}:fps=30,"
                        f"eq=brightness=0.035:contrast=1.04:saturation=1.06,"
                        f"fade=t=in:st=0:d={fade_duration},"
                        f"fade=t=out:st={fade_out_start}:d={fade_duration}"
                        f"{scaled_broll}"
                    )
                    # Trim B-roll clip to fit overlay segment duration
                    # Align the stock clip with its actual placement on the
                    # main timeline. Without this offset FFmpeg reaches the
                    # clip's EOF before the overlay becomes visible and holds
                    # its last frame, making video B-roll look like a picture.
                    filters.append(
                        f"{scaled_broll}trim=0:{segment_duration},"
                        f"setpts=PTS-STARTPTS+{start}/TB{trimmed_broll}"
                    )
                    
                    # Overlay B-roll at start timestamp
                    next_label = f"overlay{i}"
                    filters.append(
                        f"[{last_label}]{trimmed_broll}overlay=0:0:"
                        f"eof_action=pass:repeatlast=0:enable='between(t,{start},{end})'"
                        f"[{next_label}]"
                    )
                    last_label = next_label

                filter_complex = ";".join(filters)
                
                # Build FFmpeg command
                cmd = inputs + [
                    "-filter_complex", filter_complex,
                    "-map", f"[{last_label}]", "-map", "0:a",
                    "-c:v", "libx264", "-c:a", "copy",
                    output_path
                ]
                
                result = subprocess.run(cmd, capture_output=True, text=True)
                if result.returncode != 0:
                    raise RuntimeError(result.stderr[-400:])

                db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                     f"Applied {num_clips} context-aware B-roll overlays successfully.",
                                     {"clips": num_clips, "placements": [s for s, _ in broll_segments[:num_clips]]})
                return {
                    "clips": downloaded, "output_path": output_path, "skipped": False,
                    "placements": [s for s, _ in broll_segments[:num_clips]],
                }
            else:
                db.upsert_agent_step(job_id, self.name, "DONE", 100,
                                     "No B-roll clips could be prepared. Passing through.", {"clips": [], "skipped": False})
                shutil.copy2(input_path, output_path)
                return {"clips": [], "output_path": output_path, "skipped": False}

        except Exception as e:
            logger.warning(f"[BrollAgent] Failed or skipped: {e}", exc_info=True)
            shutil.copy2(input_path, output_path)
            msg = "B-roll overlay skipped (FFmpeg missing)." if "ffmpeg" in str(e).lower() or isinstance(e, FileNotFoundError) else f"B-roll overlay failed: {e}"
            db.upsert_agent_step(job_id, self.name, "SKIPPED", 100, msg)
            # The worker owns these files and removes them in its final cleanup.
            return {"clips": downloaded, "output_path": output_path, "skipped": True}
