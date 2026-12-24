// Holds the connection to the helper, so a download keeps going after the popup closes.
// An open native messaging port keeps this service worker alive (Chrome 105+).
const HOST = 'com.ytsaver.helper';

let state = { status: 'idle' };
let nativePort = null;
const popups = new Set();

function setState(next) {
  state = next;
  for (const p of popups) p.postMessage(state);
  const badge = { running: state.percent == null ? '…' : `${state.percent}`, done: '✓', error: '!' }[state.status] || '';
  chrome.action.setBadgeText({ text: badge });
  chrome.action.setBadgeBackgroundColor({ color: state.status === 'error' ? '#c62828' : '#2e7d32' });
}

function friendlyDisconnect(err) {
  if (/not found/i.test(err)) {
    return 'The helper app is not installed. Run install.cmd from the project folder, then restart Chrome.';
  }
  if (/forbidden/i.test(err)) {
    return `The helper is set up for a different extension ID. Run install.cmd again and paste this ID: ${chrome.runtime.id}`;
  }
  if (/failed to start|exited/i.test(err)) {
    return 'The helper app stopped unexpectedly. Python may be missing or moved. Run install.cmd again.';
  }
  return `Lost contact with the helper app${err ? `: ${err}` : '.'}`;
}

function finish(next) {
  const port = nativePort;
  nativePort = null;
  setState(next);
  if (port) port.disconnect();
}

function start({ url, mode, title, quality }) {
  if (state.status === 'running') return;
  const job = { mode, title };
  setState({ status: 'running', ...job, percent: null, phase: 'Starting…' });

  const port = chrome.runtime.connectNative(HOST);
  nativePort = port;
  port.onMessage.addListener((m) => {
    if (nativePort !== port) return;
    if (m.type === 'progress') setState({ ...state, percent: m.percent, phase: m.phase });
    else if (m.type === 'done') finish({ status: 'done', ...job, name: m.name, quality: m.quality });
    else if (m.type === 'cancelled') finish({ status: 'cancelled', ...job });
    else if (m.type === 'error') finish({ status: 'error', ...job, message: m.message });
  });
  port.onDisconnect.addListener(() => {
    const err = chrome.runtime.lastError ? chrome.runtime.lastError.message : '';
    if (nativePort === port) finish({ status: 'error', ...job, message: friendlyDisconnect(err) });
  });
  // The helper checks the link again; it never trusts what we send.
  port.postMessage({ cmd: 'download', url, mode, quality });
}

chrome.runtime.onConnect.addListener((port) => {
  if (port.name !== 'popup') return;
  popups.add(port);
  port.postMessage(state);
  port.onDisconnect.addListener(() => popups.delete(port));
  port.onMessage.addListener((msg) => {
    if (msg.cmd === 'start' && (msg.mode === 'mp4' || msg.mode === 'mp3')) start(msg);
    else if (msg.cmd === 'cancel' && nativePort) {
      setState({ ...state, phase: 'Cancelling…' });
      nativePort.postMessage({ cmd: 'cancel' });
    }
  });
});
