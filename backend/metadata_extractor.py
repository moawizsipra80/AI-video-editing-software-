import subprocess
import json
import logging
from typing import Dict, Any
from backend.schemas import VideoMetadata

logger = logging.getLogger("VideoMetadataExtractor")

class MetadataExtractionError(Exception):
    pass

def extract_metadata(video_path: str) -> VideoMetadata:
    """
    Extracts video metadata using ffprobe.
    Runs subprocess to query ffprobe for stream and format data in JSON format.
    """
    cmd = [
        "ffprobe",
        "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "stream=width,height,avg_frame_rate,codec_name",
        "-show_entries", "format=duration",
        "-of", "json",
        video_path
    ]
    
    try:
        logger.info(f"Running ffprobe command: {' '.join(cmd)}")
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
    except FileNotFoundError:
        logger.error("ffprobe executable not found in system PATH.")
        raise MetadataExtractionError("ffprobe is not installed or not added to system PATH.")
    except subprocess.CalledProcessError as e:
        logger.error(f"ffprobe command failed: {e.stderr}")
        raise MetadataExtractionError(f"ffprobe failed to read file metadata. Error: {e.stderr}")
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse ffprobe output: {result.stdout}")
        raise MetadataExtractionError(f"Failed to parse ffprobe output. Error: {e}")
    except Exception as e:
        logger.error(f"Unexpected error extracting metadata: {e}")
        raise MetadataExtractionError(f"Unexpected metadata extraction error: {e}")

    try:
        streams = data.get("streams", [])
        if not streams:
            raise MetadataExtractionError("No video streams found in the file.")
            
        video_stream = streams[0]
        format_info = data.get("format", {})
        
        width = int(video_stream.get("width", 0))
        height = int(video_stream.get("height", 0))
        codec = video_stream.get("codec_name", "unknown")
        
        duration_str = format_info.get("duration")
        if duration_str:
            duration = float(duration_str)
        else:
            duration = 0.0
            
        fps_str = video_stream.get("avg_frame_rate", "30/1")
        if "/" in fps_str:
            num, den = fps_str.split("/")
            try:
                fps = float(num) / float(den) if float(den) != 0 else 30.0
            except ValueError:
                fps = 30.0
        else:
            try:
                fps = float(fps_str)
            except ValueError:
                fps = 30.0
                
        if width <= 0 or height <= 0:
            raise MetadataExtractionError(f"Invalid dimensions extracted: {width}x{height}")
            
        return VideoMetadata(
            width=width,
            height=height,
            duration=duration,
            fps=fps,
            codec=codec
        )
    except KeyError as e:
        logger.error(f"Missing expected metadata key in ffprobe output: {e}")
        raise MetadataExtractionError(f"Invalid video metadata structure. Missing key: {e}")
    except Exception as e:
        if isinstance(e, MetadataExtractionError):
            raise e
        logger.error(f"Error parsing metadata fields: {e}")
        raise MetadataExtractionError(f"Failed to parse video metadata: {e}")
