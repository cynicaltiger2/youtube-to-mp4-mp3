const $ = (id) => document.getElementById(id);
let video = null; // { id, url, title } of the current tab, if it is a YouTube video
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

// Loads every size and returns the largest real one. YouTube answers a missing size with a
// 120x90 grey placeholder, so onerror means a network problem, not a missing size.
async function bestThumbnail(id) {
  const sizes = await Promise.all(['maxresdefault', 'hq720', 'sddefault', 'hqdefault', 'mqdefault'].map((name) =>
    new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error('YouTube could not be reached. Check your connection and try again.'));
      img.src = `https://i.ytimg.com/vi/${id}/${name}.jpg`;
    })));
  const best = sizes.filter((img) => img.naturalWidth > 120).sort((a, b) => b.naturalWidth - a.naturalWidth)[0];
  if (!best) throw new Error('This video has no thumbnail to download.');
  return best;
}

// Same "Title [id]" naming as the helper. Chrome also rejects ~, invisible characters and leading dots.
function thumbFilename({ id, title }) {
  const safe = [...title.replace(/[<>:"/\\|?*~\p{Cc}\p{Cf}]+/gu, '')].slice(0, 150).join('').replace(/^[\s.]+/, '').trim();
  return `${safe} [${id}].jpg`.trim();
}

// Resolves when the file is really on disk, not just when the download starts.
function saveFile(url, filename) {
  return new Promise((resolve, reject) => {
    chrome.downloads.download({ url, filename }).then((id) => {
      const check = async () => {
        const [item] = await chrome.downloads.search({ id });
        if (!item || item.state === 'in_progress') return;
        chrome.downloads.onChanged.removeListener(check);
        if (item.state === 'complete') resolve(item.filename.split(/[\\/]/).pop());
        else reject(new Error(`The thumbnail was not saved (${item.error}).`));
      };
      chrome.downloads.onChanged.addListener(check);
      check(); // it may have finished already
    }, reject);
  });
}

function render() {
  const running = state.status === 'running';
  $('mp4').disabled = $('mp3').disabled = $('quality').disabled = !video || running;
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
    if (video) port.postMessage({ cmd: 'start', mode, url: video.url, title: video.title, quality: Number($('quality').value) });
  });
}
$('saveThumb').addEventListener('click', async () => {
  const status = $('thumbStatus');
  $('saveThumb').disabled = true;
  status.className = '';
  status.textContent = 'Saving thumbnail…';
  try {
    const best = await bestThumbnail(video.id);
    const name = await saveFile(best.src, thumbFilename(video));
    status.className = 'done';
    status.textContent = `Thumbnail saved to Downloads:\n${name}\nSize: ${best.naturalWidth}x${best.naturalHeight}`;
  } catch (e) {
    status.className = 'error';
    status.textContent = e.message;
  }
  $('saveThumb').disabled = false;
});
$('cancel').addEventListener('click', () => port.postMessage({ cmd: 'cancel' }));

// activeTab lets us read this tab's URL and title because the user clicked our icon.
chrome.tabs.query({ active: true, currentWindow: true }).then(([tab]) => {
  const id = tab && tab.url ? videoId(tab.url) : null;
  if (!id) {
    $('none').hidden = false;
  } else {
    video = {
      id,
      url: `https://www.youtube.com/watch?v=${id}`,
      title: (tab.title || '').replace(/^\(\d+\)\s*/, '').replace(/\s*-\s*YouTube$/, '') || 'YouTube video',
    };
    $('thumb').src = `https://i.ytimg.com/vi/${id}/mqdefault.jpg`;
    $('title').textContent = video.title;
    $('video').hidden = false;
  }
  render();
});
