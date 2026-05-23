"""
Reelify — generate_process.py
Handles actual ffmpeg calls to produce reels.
"""
import os
import subprocess

REELS_DIR = "static/reels"
os.makedirs(REELS_DIR, exist_ok=True)


def _run_ffmpeg(cmd: list, label: str) -> bool:
    """Run an ffmpeg command. Returns True on success."""
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[ffmpeg:{label}] FAILED\n{result.stderr[-2000:]}")
        return False
    print(f"[ffmpeg:{label}] OK")
    return True


def build_reel_from_images(folder: str, rec_id: str, concat_path: str, audio_path: str | None) -> str | None:
    """
    Build a portrait reel from an ffmpeg concat image list.
    If audio_path is provided it is muxed in.
    Returns the output path on success, None on failure.
    """
    output = os.path.join(REELS_DIR, f"{rec_id}.mp4")
    tmp    = os.path.join(folder, "tmp_slideshow.mp4")

    # Step 1 — slideshow (no audio yet)
    slideshow_cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", concat_path,
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
        tmp,
    ]
    if not _run_ffmpeg(slideshow_cmd, "slideshow"):
        return None

    # Step 2 — mux audio (or just copy)
    if audio_path and os.path.exists(audio_path):
        mux_cmd = [
            "ffmpeg", "-y",
            "-i", tmp, "-i", audio_path,
            "-c:v", "copy", "-c:a", "aac", "-shortest",
            output,
        ]
    else:
        mux_cmd = ["ffmpeg", "-y", "-i", tmp, "-c:v", "copy", output]

    if not _run_ffmpeg(mux_cmd, "mux"):
        return None

    print(f"[Reelify] ✅ Reel ready: {output}")
    return output


def build_reel_from_short_video(video_path: str, rec_id: str, audio_path: str | None) -> str | None:
    """
    Scale a short video to 1080×1920 portrait format and replace its audio with TTS if provided.
    Returns the output path on success, None on failure.
    """
    output = os.path.join(REELS_DIR, f"{rec_id}.mp4")
    vf_filter = (
        "scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1"
    )

    if audio_path and os.path.exists(audio_path):
        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-i", audio_path,
            "-vf", vf_filter,
            "-map", "0:v",
            "-map", "1:a",
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            "-c:a", "aac",
            "-shortest",
            output,
        ]
    else:
        cmd = [
            "ffmpeg", "-y",
            "-i", video_path,
            "-vf", vf_filter,
            "-c:v", "libx264",
            "-pix_fmt", "yuv420p",
            "-r", "30",
            "-c:a", "aac",
            output,
        ]

    if not _run_ffmpeg(cmd, "short-video"):
        return None

    print(f"[Reelify] ✅ Short video reel ready: {output}")
    return output


def build_reel_from_clip(clip_path: str, rec_id: str, audio_path: str | None) -> str | None:
    """
    Scale an extracted video clip to 1080×1920 portrait format and replace audio with optional TTS.
    Returns the output path on success, None on failure.
    """
    output = os.path.join(REELS_DIR, f"{rec_id}.mp4")
    tmp    = os.path.join(os.path.dirname(clip_path), f"tmp_portrait_{rec_id}.mp4")

    # Step 1 — scale to portrait
    scale_cmd = [
        "ffmpeg", "-y", "-i", clip_path,
        "-vf",
        "scale=1080:1920:force_original_aspect_ratio=decrease,"
        "pad=1080:1920:(ow-iw)/2:(oh-ih)/2:black,"
        "setsar=1",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac",
        tmp,
    ]
    if not _run_ffmpeg(scale_cmd, "scale-clip"):
        return None

    # Step 2 — replace original audio if TTS is provided, otherwise keep original audio
    if audio_path and os.path.exists(audio_path):
        mux_cmd = [
            "ffmpeg", "-y",
            "-i", tmp, "-i", audio_path,
            "-map", "0:v", "-map", "1:a",
            "-c:v", "copy", "-c:a", "aac",
            "-shortest", output,
        ]
    else:
        mux_cmd = ["ffmpeg", "-y", "-i", tmp, "-c:v", "copy", "-c:a", "aac", output]

    if not _run_ffmpeg(mux_cmd, "mux-clip"):
        return None

    print(f"[Reelify] ✅ AI Clip reel ready: {output}")
    return output
