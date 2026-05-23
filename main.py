"""
Reelify — Flask app
Routes:
  GET  /            → landing page
  GET  /create      → create page
  POST /create      → image reel (JSON response with rec_id)
  POST /analyze_video → AI: find highlight clips in a long video
  GET  /clip_preview/<job_id>/<idx> → serve a detected clip preview
  POST /export_clips  → turn selected AI clips into reels
  GET  /reel_status/<rec_id> → poll whether a reel is ready
  GET  /gallery     → gallery page
"""

import os
import json
import uuid
import shutil
import threading
import hashlib
import re
from functools import wraps
from flask import Flask, render_template, request, redirect, jsonify, send_file, session, flash
from werkzeug.utils import secure_filename

from config import ELEVENLABS_API_KEY
from text_to_speech import text_to_speech_file
from generate_process import build_reel_from_images, build_reel_from_clip, build_reel_from_short_video
from video_analyzer import analyze_video, extract_clip

# ── App setup ─────────────────────────────────────────────────────────────────
UPLOAD_FOLDER = "user_uploads"
JOBS_FOLDER   = "jobs"           # temporary AI analysis jobs
REELS_DIR     = "static/reels"
ALLOWED_IMG   = {"png", "jpg", "jpeg"}
ALLOWED_VID   = {"mp4", "mov", "avi", "mkv", "webm", "m4v"}

app = Flask(__name__)
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 * 1024  # 2 GB max upload
app.secret_key = "reelify-secret-key-change-in-production"

for d in (UPLOAD_FOLDER, JOBS_FOLDER, REELS_DIR):
    os.makedirs(d, exist_ok=True)

# ── User database ─────────────────────────────────────────────────────────────
USERS_DB = "users.json"

def load_users():
    if os.path.exists(USERS_DB):
        with open(USERS_DB, "r") as f:
            return json.load(f)
    return {}

def save_users(users):
    with open(USERS_DB, "w") as f:
        json.dump(users, f, indent=2)

def hash_password(password):
    """Hash password using SHA-256."""
    return hashlib.sha256(password.encode()).hexdigest()

def validate_email(email):
    """Simple email validation."""
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def validate_password(password):
    """Validate password strength."""
    if len(password) < 8:
        return False, "Password must be at least 8 characters"
    return True, "Password is valid"


def allowed(filename: str, exts: set) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in exts


# ── Auth decorator ─────────────────────────────────────────────────────────────
def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            return redirect("/login")
        return f(*args, **kwargs)
    return decorated_function


# ── Landing ───────────────────────────────────────────────────────────────────
@app.route("/")
@login_required
def home():
    return render_template("index.html", active="home")


# ── Create page ───────────────────────────────────────────────────────────────
@app.route("/create", methods=["GET", "POST"])
@login_required
def create():
    if request.method == "GET":
        return render_template("create.html", active="create", myid=uuid.uuid1())

    # ── POST: image → reel ────────────────────────────────────────────────────
    rec_id   = request.form.get("uuid", str(uuid.uuid4()))
    text     = request.form.get("text", "").strip()
    voice_id = request.form.get("voice_id", "pNInz6obpgDQGcFmaJgB")
    language = request.form.get("language", "en")
    duration = int(request.form.get("duration", "2"))

    folder = os.path.join(UPLOAD_FOLDER, rec_id)
    os.makedirs(folder, exist_ok=True)

    # Save metadata
    with open(os.path.join(folder, "desc.txt"), "w") as f:
        f.write(text)
    with open(os.path.join(folder, "settings.txt"), "w") as f:
        f.write(f"voice_id={voice_id}\nlanguage={language}\nduration={duration}\n")

    # Save images
    image_files = []
    for key in request.files:
        f = request.files[key]
        if f and allowed(f.filename, ALLOWED_IMG):
            fname = secure_filename(f.filename)
            f.save(os.path.join(folder, fname))
            image_files.append(fname)

    if not image_files:
        return jsonify({"error": "Please upload at least one image."}), 400

    # Write ffmpeg concat list (absolute paths)
    concat_path = os.path.join(folder, "input.txt")
    with open(concat_path, "w") as f:
        for fn in image_files:
            abs_path = os.path.abspath(os.path.join(folder, fn))
            f.write(f"file '{abs_path}'\nduration {duration}\n")
        # Repeat last frame so ffmpeg doesn't cut early
        abs_last = os.path.abspath(os.path.join(folder, image_files[-1]))
        f.write(f"file '{abs_last}'\n")

    # Background thread: TTS + ffmpeg
    def _run():
        audio_path = None
        if text:
            try:
                audio_path = text_to_speech_file(text, rec_id, voice_id, language)
            except Exception as e:
                print(f"[TTS] Error: {e}")
        build_reel_from_images(folder, rec_id, concat_path, audio_path)

    threading.Thread(target=_run, daemon=True).start()

    return jsonify({"rec_id": rec_id})


# ── AI Video analysis ─────────────────────────────────────────────────────────
@app.route("/analyze_video", methods=["POST"])
@login_required
def analyze_video_route():
    video_file  = request.files.get("video")
    num_clips   = int(request.form.get("num_clips", 5))
    min_dur     = int(request.form.get("min_duration", 15))
    max_dur     = int(request.form.get("max_duration", 60))

    if not video_file or not allowed(video_file.filename, ALLOWED_VID):
        return jsonify({"error": "Please upload a valid video file (MP4, MOV, AVI, MKV)."}), 400

    job_id   = str(uuid.uuid4())
    job_dir  = os.path.join(JOBS_FOLDER, job_id)
    os.makedirs(job_dir, exist_ok=True)

    # Save video
    filename   = secure_filename(video_file.filename)
    video_path = os.path.join(job_dir, filename)
    video_file.save(video_path)

    # Run AI analysis (sync — returns quickly with timestamps only)
    try:
        clips = analyze_video(video_path, num_clips=num_clips, min_dur=min_dur, max_dur=max_dur)
    except Exception as e:
        print(f"[analyze_video] Error: {e}")
        return jsonify({"error": f"Analysis failed: {str(e)}"}), 500

    # Save job metadata
    meta = {"video_path": video_path, "clips": clips}
    with open(os.path.join(job_dir, "meta.json"), "w") as f:
        json.dump(meta, f)

    return jsonify({"job_id": job_id, "clips": clips})


# ── Clip preview ──────────────────────────────────────────────────────────────
@app.route("/clip_preview/<job_id>/<int:idx>")
@login_required
def clip_preview(job_id, idx):
    """Extract a clip on-the-fly and serve it for preview."""
    meta_path = os.path.join(JOBS_FOLDER, job_id, "meta.json")
    if not os.path.exists(meta_path):
        return "Not found", 404

    with open(meta_path) as f:
        meta = json.load(f)

    clips = meta["clips"]
    if idx >= len(clips):
        return "Clip index out of range", 404

    clip     = clips[idx]
    out_path = os.path.join(JOBS_FOLDER, job_id, f"preview_{idx}.mp4")

    if not os.path.exists(out_path):
        extract_clip(meta["video_path"], clip["start"], clip["end"], out_path)

    return send_file(out_path, mimetype="video/mp4")


# ── Export selected clips as reels ────────────────────────────────────────────
@app.route("/export_clips", methods=["POST"])
@login_required
def export_clips():
    data         = request.get_json()
    job_id       = data.get("job_id")
    clip_indices = data.get("clip_indices", [])
    text         = data.get("text", "").strip()
    voice_id     = data.get("voice_id", "pNInz6obpgDQGcFmaJgB")
    language     = data.get("language", "en")

    if not job_id or not clip_indices:
        return jsonify({"error": "No clips selected."}), 400

    meta_path = os.path.join(JOBS_FOLDER, job_id, "meta.json")
    if not os.path.exists(meta_path):
        return jsonify({"error": "Job not found."}), 404

    with open(meta_path) as f:
        meta = json.load(f)

    clips    = meta["clips"]
    rec_ids  = []

    for idx in clip_indices:
        if idx >= len(clips):
            continue
        clip   = clips[idx]
        rec_id = str(uuid.uuid4())
        rec_ids.append(rec_id)

        # Extract the clip to a temp file first
        clip_path = os.path.join(JOBS_FOLDER, job_id, f"clip_{idx}_{rec_id}.mp4")
        if not os.path.exists(clip_path):
            extract_clip(meta["video_path"], clip["start"], clip["end"], clip_path)

        # Background: optional TTS + build portrait reel
        def _run(cp=clip_path, rid=rec_id, tx=text, vid=voice_id, lang=language):
            audio_path = None
            if tx:
                try:
                    audio_path = text_to_speech_file(tx, rid, vid, lang)
                except Exception as e:
                    print(f"[TTS] Error: {e}")
            build_reel_from_clip(cp, rid, audio_path)

        threading.Thread(target=_run, daemon=True).start()

    return jsonify({"rec_ids": rec_ids})


@app.route("/replace_video_audio", methods=["POST"])
@login_required
def replace_video_audio():
    video_file = request.files.get("video")
    text = request.form.get("text", "").strip()
    voice_id = request.form.get("voice_id", "pNInz6obpgDQGcFmaJgB")
    language = request.form.get("language", "en")

    if not video_file or not allowed(video_file.filename, ALLOWED_VID):
        return jsonify({"error": "Please upload a valid short video file (MP4, MOV, AVI, MKV)."}), 400

    rec_id = str(uuid.uuid4())
    folder = os.path.join(UPLOAD_FOLDER, rec_id)
    os.makedirs(folder, exist_ok=True)

    filename = secure_filename(video_file.filename)
    video_path = os.path.join(folder, filename)
    video_file.save(video_path)

    with open(os.path.join(folder, "desc.txt"), "w") as f:
        f.write(text)
    with open(os.path.join(folder, "settings.txt"), "w") as f:
        f.write(f"voice_id={voice_id}\nlanguage={language}\n")

    def _run():
        audio_path = None
        if text:
            try:
                audio_path = text_to_speech_file(text, rec_id, voice_id, language)
            except Exception as e:
                print(f"[TTS] Error: {e}")
        build_reel_from_short_video(video_path, rec_id, audio_path)

    threading.Thread(target=_run, daemon=True).start()

    return jsonify({"rec_id": rec_id})


# ── Reel status polling ───────────────────────────────────────────────────────
# ── Delete reel ───────────────────────────────────────────────────────────────────
@app.route("/delete_reel", methods=["POST"])
@login_required
def delete_reel():
    data = request.get_json()
    reel = data.get("reel", "").strip()
    
    if not reel or not reel.endswith(".mp4"):
        return jsonify({"success": False, "error": "Invalid reel name"}), 400
    
    reel_id = reel.replace(".mp4", "")
    
    # Delete from reels directory
    reel_path = os.path.join(REELS_DIR, reel)
    if os.path.exists(reel_path):
        try:
            os.remove(reel_path)
        except Exception as e:
            return jsonify({"success": False, "error": f"Failed to delete reel: {str(e)}"}), 500
    
    # Delete from user_uploads if exists
    for user_folder in os.listdir(UPLOAD_FOLDER):
        user_path = os.path.join(UPLOAD_FOLDER, user_folder)
        if os.path.isdir(user_path):
            try:
                desc_file = os.path.join(user_path, "desc.txt")
                input_file = os.path.join(user_path, "input.txt")
                settings_file = os.path.join(user_path, "settings.txt")
                
                if reel_id in user_folder or (os.path.exists(desc_file) or os.path.exists(input_file)):
                    if os.path.basename(user_path) == reel_id:
                        shutil.rmtree(user_path)
            except Exception as e:
                pass
    
    # Delete from jobs if exists
    for job_folder in os.listdir(JOBS_FOLDER):
        job_path = os.path.join(JOBS_FOLDER, job_folder)
        if os.path.isdir(job_path):
            try:
                if job_folder == reel_id:
                    shutil.rmtree(job_path)
            except Exception as e:
                pass
    
    return jsonify({"success": True})


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login")


@app.route("/reel_status/<rec_id>")
@login_required
def reel_status(rec_id):
    path = os.path.join(REELS_DIR, f"{rec_id}.mp4")
    return jsonify({"ready": os.path.exists(path), "path": f"/static/reels/{rec_id}.mp4"})


# ── Gallery ───────────────────────────────────────────────────────────────────
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        return render_template("login.html", active="login")
    
    # POST: Handle login
    email = request.form.get("username", "").strip()
    password = request.form.get("password", "").strip()
    
    # Validation
    if not email or not password:
        return render_template("login.html", active="login", error="Email and password are required", email=email), 400
    
    if not validate_email(email):
        return render_template("login.html", active="login", error="Invalid email format", email=email), 400
    
    # Load users and check credentials
    users = load_users()
    if email not in users:
        return render_template("login.html", active="login", error="Email not found. Please sign up first.", email=email), 401
    
    # Verify password
    hashed_password = hash_password(password)
    if users[email]["password"] != hashed_password:
        return render_template("login.html", active="login", error="Incorrect password. Please try again.", email=email), 401
    
    # Login successful
    session["user_id"] = str(uuid.uuid4())
    session["email"] = email
    session["fullname"] = users[email].get("fullname", email)
    
    flash(f"Welcome back, {session['fullname']}! Login successful!", "success")
    return redirect("/")


@app.route("/signup", methods=["GET", "POST"])
def signup():
    if request.method == "GET":
        return render_template("signup.html", active="signup")
    
    # POST: Handle signup
    fullname = request.form.get("fullname", "").strip()
    email = request.form.get("email", "").strip()
    password = request.form.get("password", "").strip()
    confirm_password = request.form.get("confirm_password", "").strip()
    
    # Validation
    if not fullname or not email or not password or not confirm_password:
        return render_template("signup.html", active="signup", error="All fields are required", 
                             fullname=fullname, email=email), 400
    
    if not validate_email(email):
        return render_template("signup.html", active="signup", error="Invalid email format", 
                             fullname=fullname, email=email), 400
    
    # Check password strength
    is_valid, msg = validate_password(password)
    if not is_valid:
        return render_template("signup.html", active="signup", error=msg, 
                             fullname=fullname, email=email), 400
    
    # Check if passwords match
    if password != confirm_password:
        return render_template("signup.html", active="signup", 
                             error="Passwords do not match. Please try again.", 
                             fullname=fullname, email=email), 400
    
    # Load users and check if email already exists
    users = load_users()
    if email in users:
        return render_template("signup.html", active="signup", 
                             error="Email already registered. Please log in or use a different email.", 
                             fullname=fullname, email=email), 409
    
    # Register new user
    hashed_password = hash_password(password)
    users[email] = {
        "fullname": fullname,
        "password": hashed_password,
        "created_at": str(uuid.uuid4())
    }
    save_users(users)
    
    # Auto-login after signup
    session["user_id"] = str(uuid.uuid4())
    session["email"] = email
    session["fullname"] = fullname
    
    flash(f"Welcome, {fullname}! Account created successfully!", "success")
    return redirect("/")


@app.route("/gallery")
@login_required
def gallery():
    reels = [r for r in os.listdir(REELS_DIR) if r.endswith(".mp4")]
    reels.sort(key=lambda x: os.path.getmtime(os.path.join(REELS_DIR, x)), reverse=True)
    return render_template("gallery.html", active="gallery", reels=reels)


# ── Run ───────────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    app.run(debug=True, port=5000)
