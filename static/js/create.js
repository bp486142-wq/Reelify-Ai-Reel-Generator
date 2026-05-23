/* ═══════════════════════════════════════════════
   Reelify — Create Page JS
   ═══════════════════════════════════════════════ */

// ── Mode switching ────────────────────────────────────────────────────────────
const tabs       = document.querySelectorAll('.mode-tab');
const imagePanel = document.getElementById('image-mode');
const videoPanel = document.getElementById('video-mode');

tabs.forEach(tab => {
  tab.addEventListener('click', () => {
    tabs.forEach(t => t.classList.remove('active'));
    tab.classList.add('active');
    const mode = tab.dataset.mode;
    imagePanel.style.display = mode === 'image' ? 'block' : 'none';
    videoPanel.style.display = mode === 'video' ? 'block' : 'none';
  });
});

// ── Duration slider ───────────────────────────────────────────────────────────
const durationSlider = document.getElementById('duration');
const durationVal    = document.getElementById('duration-val');
if (durationSlider) {
  durationSlider.addEventListener('input', () => {
    durationVal.textContent = durationSlider.value + 's';
  });
}

// ── Image uploads & preview ───────────────────────────────────────────────────
const imageInput   = document.getElementById('image-files');
const previewStrip = document.getElementById('preview-strip');
const phoneMock    = document.getElementById('phone-mock-img');
let   imageFiles   = [];

function renderPreviews() {
  previewStrip.innerHTML = '';
  imageFiles.forEach((file, idx) => {
    const url  = URL.createObjectURL(file);
    const wrap = document.createElement('div');
    wrap.className = 'preview-thumb-wrap';
    wrap.innerHTML = `
      <img src="${url}" class="preview-thumb" alt="${file.name}" />
      <button class="remove-thumb" data-idx="${idx}" title="Remove">✕</button>`;
    previewStrip.appendChild(wrap);
  });

  // Update phone preview with first image
  if (imageFiles.length > 0 && phoneMock) {
    phoneMock.src = URL.createObjectURL(imageFiles[0]);
    phoneMock.style.display = 'block';
    document.getElementById('phone-placeholder')?.remove();
  }

  // Remove-thumb listeners
  previewStrip.querySelectorAll('.remove-thumb').forEach(btn => {
    btn.addEventListener('click', () => {
      imageFiles.splice(parseInt(btn.dataset.idx), 1);
      renderPreviews();
    });
  });
}

if (imageInput) {
  imageInput.addEventListener('change', () => {
    const newFiles = Array.from(imageInput.files);
    imageFiles = [...imageFiles, ...newFiles];
    renderPreviews();
    imageInput.value = '';  // allow re-selecting same files
  });
}

// Drag-and-drop on upload zone
const imageZone = document.getElementById('image-zone');
if (imageZone) {
  imageZone.addEventListener('dragover', e => { e.preventDefault(); imageZone.classList.add('dragover'); });
  imageZone.addEventListener('dragleave', () => imageZone.classList.remove('dragover'));
  imageZone.addEventListener('drop', e => {
    e.preventDefault();
    imageZone.classList.remove('dragover');
    const dropped = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('image/'));
    imageFiles = [...imageFiles, ...dropped];
    renderPreviews();
  });
}

// ── Image reel form submit ────────────────────────────────────────────────────
const imageForm = document.getElementById('image-form');
if (imageForm) {
  imageForm.addEventListener('submit', async (e) => {
    e.preventDefault();
    if (imageFiles.length === 0) {
      showAlert('image-alert', 'Please upload at least one image.', 'error');
      return;
    }

    const recId    = document.getElementById('uuid-field').value;
    const formData = new FormData();
    formData.append('uuid', recId);
    formData.append('text', document.getElementById('image-text').value);
    formData.append('voice_id', document.getElementById('voice-select').value);
    formData.append('language', document.getElementById('language-select').value);
    formData.append('duration', durationSlider ? durationSlider.value : '2');
    imageFiles.forEach((f, i) => formData.append(`file_${i}`, f));

    showProcessing('Generating your reel…', 'Images → ffmpeg slideshow → AI voiceover → 1080×1920 MP4');
    try {
      const resp = await fetch('/create', { method: 'POST', body: formData });
      const data = await resp.json();
      if (data.rec_id) {
        pollReel(data.rec_id);
      } else {
        hideProcessing();
        showAlert('image-alert', data.error || 'Something went wrong.', 'error');
      }
    } catch (err) {
      hideProcessing();
      showAlert('image-alert', 'Network error. Please try again.', 'error');
    }
  });
}

// ── Video upload & AI processing ──────────────────────────────────────────────
const videoInput      = document.getElementById('video-file');
const videoPreview    = document.getElementById('video-preview');
const videoEl         = document.getElementById('video-preview-el');
const analyzeBtn      = document.getElementById('analyze-btn');
const replaceAudioBtn = document.getElementById('replace-audio-btn');
const videoForm       = document.getElementById('video-form');
const clipsSection    = document.getElementById('clips-section');

if (videoInput) {
  videoInput.addEventListener('change', () => {
    const file = videoInput.files[0];
    if (!file) return;
    const url = URL.createObjectURL(file);
    videoEl.src = url;
    videoPreview.classList.add('show');
    analyzeBtn.disabled = false;

    const sizeStr = (file.size / 1024 / 1024).toFixed(1) + ' MB';
    document.getElementById('video-size').textContent = sizeStr;
    document.getElementById('video-name-display').textContent = file.name;
    if (replaceAudioBtn) replaceAudioBtn.disabled = false;
  });
}

// Drag-drop video zone
const videoZone = document.getElementById('video-zone');
if (videoZone) {
  videoZone.addEventListener('dragover', e => { e.preventDefault(); videoZone.classList.add('dragover'); });
  videoZone.addEventListener('dragleave', () => videoZone.classList.remove('dragover'));
  videoZone.addEventListener('drop', e => {
    e.preventDefault();
    videoZone.classList.remove('dragover');
    const file = e.dataTransfer.files[0];
    if (file && file.type.startsWith('video/')) {
      const dt = new DataTransfer();
      dt.items.add(file);
      videoInput.files = dt.files;
      videoInput.dispatchEvent(new Event('change'));
    }
  });
}

// ── Analyze video (send to AI) ────────────────────────────────────────────────
if (analyzeBtn) {
  analyzeBtn.addEventListener('click', async () => {
    const file = videoInput.files[0];
    if (!file) return;

    analyzeBtn.disabled = true;
    analyzeBtn.innerHTML = '<span class="spinner"></span> Analyzing…';

    const formData = new FormData();
    formData.append('video', file);
    formData.append('num_clips', document.getElementById('num-clips').value || '3');
    formData.append('min_duration', document.getElementById('min-dur').value || '10');
    formData.append('max_duration', document.getElementById('max-dur').value || '60');

    try {
      const resp = await fetch('/analyze_video', { method: 'POST', body: formData });
      const data = await resp.json();

      analyzeBtn.innerHTML = '🤖 Re-Analyze';
      analyzeBtn.disabled = false;

      if (data.error) {
        showAlert('video-alert', data.error, 'error');
        return;
      }
      renderClips(data.clips, data.job_id);
    } catch (err) {
      analyzeBtn.disabled = false;
      analyzeBtn.innerHTML = '🤖 Analyze with AI';
      showAlert('video-alert', 'Analysis failed. Please try again.', 'error');
    }
  });
}

if (replaceAudioBtn) {
  replaceAudioBtn.addEventListener('click', async () => {
    const file = videoInput.files[0];
    if (!file) {
      showAlert('video-alert', 'Please upload a short video file first.', 'error');
      return;
    }

    replaceAudioBtn.disabled = true;
    showProcessing('Replacing voice on your video…', 'Uploading video → generating AI narration → encoding 1080×1920');

    const formData = new FormData();
    formData.append('video', file);
    formData.append('text', document.getElementById('video-text-short').value);
    formData.append('voice_id', document.getElementById('voice-select-video').value);
    formData.append('language', document.getElementById('language-select-shortvideo').value);

    try {
      const resp = await fetch('/replace_video_audio', {
        method: 'POST',
        body: formData,
      });
      const data = await resp.json();
      replaceAudioBtn.disabled = false;

      if (data.rec_id) {
        pollReel(data.rec_id);
      } else {
        hideProcessing();
        showAlert('video-alert', data.error || 'Replace failed.', 'error');
      }
    } catch (err) {
      replaceAudioBtn.disabled = false;
      hideProcessing();
      showAlert('video-alert', 'Network error. Please try again.', 'error');
    }
  });
}


function renderClips(clips, jobId) {
  clipsSection.style.display = 'block';
  const grid = document.getElementById('clips-grid');
  grid.innerHTML = '';

  clips.forEach((clip, i) => {
    const card = document.createElement('div');
    card.className = 'ai-clip-card';
    card.dataset.idx = i;
    card.innerHTML = `
      <div class="ai-clip-thumb">
        <video src="/clip_preview/${jobId}/${i}" muted preload="metadata"></video>
      </div>
      <div class="ai-clip-info">
        <div class="ai-clip-label">Clip ${i + 1}</div>
        <div class="ai-clip-time">${fmtTime(clip.start)} → ${fmtTime(clip.end)}</div>
      </div>`;
    card.addEventListener('click', () => {
      card.classList.toggle('selected');
      updateExportBtn();
    });
    grid.appendChild(card);
  });

  // Store job info for export
  grid.dataset.jobId = jobId;
  updateExportBtn();
}

function updateExportBtn() {
  const selected = document.querySelectorAll('.ai-clip-card.selected').length;
  const btn = document.getElementById('export-clips-btn');
  if (btn) {
    btn.disabled = selected === 0;
    btn.textContent = selected > 0
      ? `🎬 Export ${selected} Clip${selected > 1 ? 's' : ''} as Reel${selected > 1 ? 's' : ''}`
      : '🎬 Select Clips to Export';
  }
}

// ── Export selected AI clips ──────────────────────────────────────────────────
const exportBtn = document.getElementById('export-clips-btn');
if (exportBtn) {
  exportBtn.addEventListener('click', async () => {
    const selected = [...document.querySelectorAll('.ai-clip-card.selected')].map(c => parseInt(c.dataset.idx));
    const grid  = document.getElementById('clips-grid');
    const jobId = grid.dataset.jobId;
    const text  = document.getElementById('video-text').value;
    const voice = document.getElementById('voice-select-video').value;

    showProcessing('Creating Reels from AI Clips…', 'Trimming video → adding voiceover → encoding 1080×1920');

    try {
      const resp = await fetch('/export_clips', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ job_id: jobId, clip_indices: selected, text, voice_id: voice, language: document.getElementById('language-select-video').value }),
      });
      const data = await resp.json();
      if (data.rec_ids) {
        pollMultiple(data.rec_ids);
      } else {
        hideProcessing();
        showAlert('video-alert', data.error || 'Export failed.', 'error');
      }
    } catch (err) {
      hideProcessing();
      showAlert('video-alert', 'Network error.', 'error');
    }
  });
}

// ── Polling helpers ───────────────────────────────────────────────────────────
function pollReel(recId) {
  const interval = setInterval(async () => {
    const resp = await fetch(`/reel_status/${recId}`);
    const data = await resp.json();
    if (data.ready) {
      clearInterval(interval);
      hideProcessing();
      window.location.href = '/gallery';
    }
  }, 2500);
}

function pollMultiple(recIds) {
  let done = new Set();
  const interval = setInterval(async () => {
    for (const id of recIds) {
      if (done.has(id)) continue;
      const resp = await fetch(`/reel_status/${id}`);
      const data = await resp.json();
      if (data.ready) done.add(id);
    }
    updateProcessingText(`${done.size}/${recIds.length} reels ready…`);
    if (done.size === recIds.length) {
      clearInterval(interval);
      hideProcessing();
      window.location.href = '/gallery';
    }
  }, 2500);
}

// ── Processing overlay ────────────────────────────────────────────────────────
function showProcessing(title, sub) {
  document.getElementById('proc-title').textContent = title;
  document.getElementById('proc-sub').textContent   = sub;
  document.getElementById('processing-overlay').classList.add('show');
  animateProgressBar();
}
function hideProcessing() {
  document.getElementById('processing-overlay').classList.remove('show');
}
function updateProcessingText(sub) {
  document.getElementById('proc-sub').textContent = sub;
}
function animateProgressBar() {
  const bar = document.getElementById('proc-bar');
  let w = 0;
  const iv = setInterval(() => {
    w = Math.min(w + Math.random() * 3, 90);
    bar.style.width = w + '%';
    if (!document.getElementById('processing-overlay').classList.contains('show')) clearInterval(iv);
  }, 400);
}

// ── Alert helper ──────────────────────────────────────────────────────────────
function showAlert(id, msg, type) {
  const el = document.getElementById(id);
  if (!el) return;
  el.className = `alert alert-${type}`;
  el.textContent = (type === 'error' ? '⚠️ ' : '✅ ') + msg;
  el.style.display = 'flex';
}

// ── Utility ───────────────────────────────────────────────────────────────────
function fmtTime(secs) {
  const m = Math.floor(secs / 60).toString().padStart(2, '0');
  const s = Math.floor(secs % 60).toString().padStart(2, '0');
  return `${m}:${s}`;
}
