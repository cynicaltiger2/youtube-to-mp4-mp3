const $ = (id) => document.getElementById(id);
let video = null; // { url, title } of the current tab, if it is a YouTube video
let state = { status: 'idle' };

// Same rules as the helper's canonical_url(): single videos on youtube.com or youtu.be only.
function videoId(raw) {
  let u;
  try { u = new URL(raw); } catch { return null; }
  if (!['http:', 'https:'].includes(u.protocol) || u.username || u.password || u.port) return null;
  const host = u.hostname.toLowerCase();
  let id = null;
  if (['youtube.com', 'www.youtube.com', 'm.youtube.com'].includes(host)) {
    if (u.pathname === '/watch') id = u.searchParams.get('v');
    else {
      const m = u.pathname.match(/^\/(?:shorts|live|embed)\/([^/]+)\/?$/);
      id = m && m[1];
    }
  } else if (host === 'youtu.be') {
    id = u.pathname.slice(1).replace(/\/+$/, '');
  }
  return id && /^[A-Za-z0-9_-]{11}$/.test(id) ? id : null;
}

function render() {
  const running = state.status === 'running';
  $('mp4').disabled = $('mp3').disabled = !video || running;
  $('job').hidden = !running;
  const status = $('status');
  status.className = '';
  if (running) {
    if (state.percent == null) $('bar').removeAttribute('value');
    else $('bar').value = state.percent;
    status.textContent = `${state.title ? `${state.title}\n` : ''}${state.phase || ''}${state.percent == null ? '' : ` – ${state.percent}%`}`;
  } else if (state.status === 'done') {
    status.className = 'done';
    status.textContent = `Finished! Saved to Downloads:\n${state.name}` +
      (state.mode === 'mp4' ? `\nQuality used: ${state.quality}` : '');
  } else if (state.status === 'error') {
    status.className = 'error';
    status.textContent = state.message;
  } else if (state.status === 'cancelled') {
    status.textContent = 'Download cancelled. Nothing was saved.';
  } else {
    status.textContent = '';
  }
}

const port = chrome.runtime.connect({ name: 'popup' });
port.onMessage.addListener((s) => { state = s; render(); });

for (const mode of ['mp4', 'mp3']) {
  $(mode).addEventListener('click', () => {
    if (video) port.postMessage({ cmd: 'start', mode, url: video.url, title: video.title });
  });
}
$('cancel').addEventListener('click', () => port.postMessage({ cmd: 'cancel' }));

// activeTab lets us read this tab's URL and title because the user clicked our icon.
chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  const id = tab && tab.url ? videoId(tab.url) : null;
  if (!id) {
    $('none').hidden = false;
  } else {
    video = {
      url: `https://www.youtube.com/watch?v=${id}`,
      title: (tab.title || '').replace(/^\(\d+\)\s*/, '').replace(/\s*-\s*YouTube$/, '') || 'YouTube video',
    };
    $('thumb').src = `https://i.ytimg.com/vi/${id}/mqdefault.jpg`;
    $('title').textContent = video.title;
    $('video').hidden = false;
  }
  render();
});
