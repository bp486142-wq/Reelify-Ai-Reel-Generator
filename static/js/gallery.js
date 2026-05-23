/* ═══════════════════════════════════════════════
   Reelify — Gallery Page JS
   ═══════════════════════════════════════════════ */

// ── Delete reel ──────────────────────────────────────────────────────────────
function deleteReel(reel, event) {
  event.stopPropagation();
  const reelName = reel.replace('.mp4', '');
  if (!confirm(`Delete reel "${reelName}"? This action cannot be undone.`)) {
    return;
  }
  
  fetch('/delete_reel', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ reel: reel })
  })
  .then(response => response.json())
  .then(data => {
    if (data.success) {
      alert('Reel deleted successfully!');
      location.reload();
    } else {
      alert('Error deleting reel: ' + (data.error || 'Unknown error'));
    }
  })
  .catch(err => alert('Failed to delete reel: ' + err));
}

// ── Lightbox ──────────────────────────────────────────────────────────────────
function openLightbox(reel) {
  const lb  = document.getElementById('lightbox');
  const vid = document.getElementById('lightbox-video');
  vid.src = '/static/reels/' + reel;
  lb.classList.add('active');
  vid.play();
}

function closeLightbox(e) {
  if (e && e.target !== document.getElementById('lightbox')) return;
  const lb  = document.getElementById('lightbox');
  const vid = document.getElementById('lightbox-video');
  lb.classList.remove('active');
  vid.pause();
  vid.src = '';
}

document.addEventListener('keydown', e => {
  if (e.key === 'Escape') closeLightbox({ target: document.getElementById('lightbox') });
});

// ── Hover video play ──────────────────────────────────────────────────────────
document.querySelectorAll('.reel-card').forEach(card => {
  const vid = card.querySelector('video');
  if (!vid) return;
  card.addEventListener('mouseenter', () => { vid.play().catch(() => {}); });
  card.addEventListener('mouseleave', () => { vid.pause(); vid.currentTime = 0; });
});

// ── Filter tabs ───────────────────────────────────────────────────────────────
const filterTabs = document.querySelectorAll('.filter-tab');
filterTabs.forEach(tab => {
  tab.addEventListener('click', () => {
    filterTabs.forEach(t => t.classList.remove('active'));
    tab.classList.add('active');
    const filter = tab.dataset.filter;
    document.querySelectorAll('.reel-card').forEach(card => {
      if (filter === 'all') {
        card.style.display = '';
      } else if (filter === 'ai') {
        card.style.display = card.dataset.type === 'ai' ? '' : 'none';
      } else {
        card.style.display = card.dataset.type === 'image' ? '' : 'none';
      }
    });
  });
});

// ── Auto-reload if no reels ───────────────────────────────────────────────────
const isEmpty = document.querySelector('.empty-state');
if (isEmpty) {
  setTimeout(() => location.reload(), 5000);
}
