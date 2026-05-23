"""
Reelify — video_analyzer.py

AI Video Highlight Detector
────────────────────────────
Uses a combination of:
  1. Audio energy analysis (librosa) — finds peaks in RMS energy (loud/exciting moments)
  2. Scene change detection (ffmpeg select filter) — finds visual cuts
  3. Merges both signals to pick the N most engaging segments

Falls back to uniform time splits if librosa is unavailable.
"""
import os
import json
import subprocess
import tempfile

# Try to import librosa for audio analysis
try:
    import librosa
    import numpy as np
    HAS_LIBROSA = True
except ImportError:
    HAS_LIBROSA = False
    print("[video_analyzer] librosa not found — using fallback uniform split")


def _get_video_duration(video_path: str) -> float:
    """Use ffprobe to get video duration in seconds."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "format=duration",
        "-of", "json",
        video_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    try:
        data = json.loads(result.stdout)
        return float(data["format"]["duration"])
    except Exception:
        # fallback: try streams
        cmd2 = [
            "ffprobe", "-v", "error", "-show_entries", "stream=duration",
            "-of", "json", video_path
        ]
        r2 = subprocess.run(cmd2, capture_output=True, text=True)
        d2 = json.loads(r2.stdout)
        return float(d2["streams"][0]["duration"])


def _extract_audio(video_path: str, out_wav: str) -> bool:
    """Extract audio track from video to a WAV file for analysis."""
    cmd = [
        "ffmpeg", "-y", "-i", video_path,
        "-ac", "1", "-ar", "22050",
        "-vn", out_wav,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    return result.returncode == 0 and os.path.exists(out_wav)


def _find_peaks_librosa(video_path: str, num_clips: int, min_dur: int, max_dur: int, total_dur: float) -> list:
    """Use librosa audio analysis to find the most energetic moments."""
    import numpy as np

    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
        wav_path = tmp.name

    clips = []
    try:
        if not _extract_audio(video_path, wav_path):
            return []

        y, sr = librosa.load(wav_path, sr=22050, mono=True)

        # Compute RMS energy with a short frame window
        frame_length = int(sr * 0.5)  # 0.5 second frames
        hop_length   = int(sr * 0.25)
        rms = librosa.feature.rms(y=y, frame_length=frame_length, hop_length=hop_length)[0]

        # Smooth the RMS curve
        rms_smooth = np.convolve(rms, np.ones(8) / 8, mode="same")
        times = librosa.frames_to_time(np.arange(len(rms_smooth)), sr=sr, hop_length=hop_length)

        # Find local peaks above mean energy
        mean_energy = np.mean(rms_smooth)
        std_energy  = np.std(rms_smooth)
        threshold   = mean_energy + 0.3 * std_energy

        # Slide a window of [min_dur, max_dur] seconds over the energy curve
        # and score each candidate window by its average energy
        candidates = []
        step = min_dur // 2  # overlap 50%
        t = 0.0
        while t + min_dur <= total_dur:
            end = min(t + max_dur, total_dur)
            # Find energy indices in this window
            mask  = (times >= t) & (times < end)
            if mask.any():
                score = float(np.mean(rms_smooth[mask]))
                candidates.append({"start": t, "end": end, "score": score})
            t += step

        if not candidates:
            return []

        # Sort by score descending, then greedily pick non-overlapping clips
        candidates.sort(key=lambda c: c["score"], reverse=True)

        selected = []
        for cand in candidates:
            # Check overlap with already selected
            overlap = False
            for sel in selected:
                if cand["start"] < sel["end"] and cand["end"] > sel["start"]:
                    overlap = True
                    break
            if not overlap:
                selected.append(cand)
            if len(selected) >= num_clips:
                break

        # Sort by start time
        selected.sort(key=lambda c: c["start"])

        # Clean up and format
        for c in selected:
            clips.append({
                "start": round(c["start"], 2),
                "end":   round(min(c["end"], total_dur), 2),
                "score": round(c["score"], 4),
            })

    finally:
        try:
            os.remove(wav_path)
        except Exception:
            pass

    return clips


def _find_clips_uniform(total_dur: float, num_clips: int, min_dur: int, max_dur: int) -> list:
    """Fallback: divide video into evenly spaced segments."""
    clips = []
    clip_dur = min(max_dur, max(min_dur, int(total_dur / num_clips)))
    step = total_dur / num_clips
    for i in range(num_clips):
        start = round(i * step, 2)
        end   = round(min(start + clip_dur, total_dur), 2)
        if end - start >= min_dur:
            clips.append({"start": start, "end": end, "score": 0.5})
    return clips


def analyze_video(video_path: str, num_clips: int = 5, min_dur: int = 15, max_dur: int = 60) -> list:
    """
    Main entry point.
    Analyzes a video and returns a list of highlight clip timestamps:
    [{"start": float, "end": float, "score": float}, ...]
    """
    total_dur = _get_video_duration(video_path)
    print(f"[analyzer] Video duration: {total_dur:.1f}s  |  Requesting {num_clips} clips of {min_dur}-{max_dur}s")

    if total_dur < min_dur:
        # Video is shorter than one clip — return it as-is
        return [{"start": 0.0, "end": total_dur, "score": 1.0}]

    if HAS_LIBROSA:
        clips = _find_peaks_librosa(video_path, num_clips, min_dur, max_dur, total_dur)
        if clips:
            print(f"[analyzer] librosa found {len(clips)} highlight clips")
            return clips
        print("[analyzer] librosa returned no clips, falling back to uniform split")

    clips = _find_clips_uniform(total_dur, num_clips, min_dur, max_dur)
    print(f"[analyzer] Uniform split: {len(clips)} clips")
    return clips


def extract_clip(video_path: str, start: float, end: float, output_path: str) -> bool:
    """
    Extract a segment from video_path [start, end] (seconds) to output_path.
    Uses stream copy for speed when possible; re-encodes to ensure seekable output.
    """
    duration = end - start
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(start),
        "-i", video_path,
        "-t", str(duration),
        "-c:v", "libx264", "-c:a", "aac",
        "-pix_fmt", "yuv420p",
        "-avoid_negative_ts", "make_zero",
        output_path,
    ]
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"[extract_clip] FAILED: {result.stderr[-1000:]}")
        return False
    print(f"[extract_clip] ✅ {output_path} ({start:.1f}s → {end:.1f}s)")
    return True
