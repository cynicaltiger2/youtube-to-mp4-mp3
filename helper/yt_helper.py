"""Native messaging helper for the Video Saver extension.

Chrome starts this script (through yt_helper.bat) and talks to it over stdin/stdout.
It downloads one YouTube video at a time with yt-dlp and converts with FFmpeg.
Run `python yt_helper.py --self-test` to check the URL and error logic.
"""
import ctypes
import datetime
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(HERE, 'com.ytsaver.helper.json')
NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: no console flashes
VIDEO_ID = re.compile(r'[A-Za-z0-9_-]{11}')
YT_HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com'}
OUTDATED_DAYS = 60
QUALITIES = (2160, 1440, 1080, 720, 480, 360)  # keep in sync with popup.html

# Chrome may have been started before winget changed PATH, so look in the usual places too.
SEARCH_PATH = os.pathsep.join([
    HERE,
    os.path.expandvars(r'%LOCALAPPDATA%\Microsoft\WinGet\Links'),
    os.path.expandvars(r'%USERPROFILE%\.deno\bin'),
    os.environ.get('PATH', ''),
])

MSG_NO_YTDLP = ('yt-dlp is not installed. Open PowerShell and run:  winget install -e --id yt-dlp.yt-dlp  '
                'then fully close and reopen Chrome.')
MSG_NO_FFMPEG = ('FFmpeg is not installed. Open PowerShell and run:  winget install -e --id yt-dlp.FFmpeg  '
                 'then fully close and reopen Chrome.')
MSG_OUTDATED = ('yt-dlp looks outdated (YouTube changes often). Open PowerShell and run:  '
                'winget upgrade -e --id yt-dlp.yt-dlp  then try again.')
MSG_FFMPEG_FAILED = ('FFmpeg failed while converting. It may be outdated or broken. Open PowerShell and run:  '
                     'winget upgrade -e --id yt-dlp.FFmpeg  then try again.')
MSG_DISK_FULL = 'Your disk is full. Free up some space and try again.'
MSG_OFFLINE = 'No internet connection, or YouTube could not be reached. Check your connection and try again.'
MSG_BOT = "YouTube asked to confirm you're not a robot. Wait a while, then try again."
MSG_UNAVAILABLE = ('This video can\'t be downloaded: it is unavailable, private, members-only, age-restricted, '
                   'removed, protected, or blocked in your country.')

# Checked in order: the first group with a matching phrase wins.
ERROR_RULES = [
    (('no space left', 'not enough space', 'errno 28', 'winerror 112', 'disk full'), MSG_DISK_FULL),
    (('getaddrinfo', 'failed to resolve', 'name or service not known', 'network is unreachable',
      'winerror 10051', 'winerror 10060', 'winerror 10065', 'winerror 11001', 'timed out',
      'connection refused', 'unable to connect', 'no route to host'), MSG_OFFLINE),
    (('not a bot',), MSG_BOT),
    (('private video', 'members-only', 'members only', 'join this channel', 'confirm your age',
      'age-restricted', 'video unavailable', 'this video is not available', 'has been removed',
      'copyright', 'premieres in', 'drm', 'live event will begin', 'paid content'), MSG_UNAVAILABLE),
    (('signature', 'nsig', 'unable to extract', 'http error 403', 'requested format is not available',
      'js runtime', 'javascript runtime', 'challenge', 'please report this issue'), MSG_OUTDATED),
    (('ffmpeg', 'ffprobe', 'postprocessing', 'conversion failed'), MSG_FFMPEG_FAILED),
]

_out_lock = threading.Lock()


# ---------- native messaging framing ----------

def send(msg):
    data = json.dumps(msg).encode('utf-8')
    with _out_lock:
        sys.stdout.buffer.write(struct.pack('=I', len(data)) + data)
        sys.stdout.buffer.flush()


def read_message():
    """Returns a dict, {} for an unreadable message, or None when Chrome closes the pipe."""
    header = sys.stdin.buffer.read(4)
    if len(header) < 4:
        return None
    size = struct.unpack('=I', header)[0]
    if size > 64 * 1024:  # our messages are tiny; anything bigger is not from our extension
        return None
    data = sys.stdin.buffer.read(size)
    if len(data) < size:
        return None
    try:
        msg = json.loads(data.decode('utf-8'))
    except ValueError:
        return {}
    return msg if isinstance(msg, dict) else {}


# ---------- validation ----------

def canonical_url(raw):
    """Return https://www.youtube.com/watch?v=ID for a valid single-video link, else None."""
    if not isinstance(raw, str) or len(raw) > 2048:
        return None
    try:
        u = urlsplit(raw.strip())
        port = u.port
    except ValueError:
        return None
    if u.scheme not in ('http', 'https') or u.username or u.password or port:
        return None
    host = (u.hostname or '').lower()
    vid = None
    if host in YT_HOSTS:
        if u.path == '/watch':
            vid = parse_qs(u.query).get('v', [None])[0]
        else:
            m = re.fullmatch(r'/(?:shorts|live|embed)/([^/]+)/?', u.path)
            vid = m.group(1) if m else None
    elif host == 'youtu.be':
        vid = u.path[1:].rstrip('/')
    if vid and VIDEO_ID.fullmatch(vid):
        return 'https://www.youtube.com/watch?v=' + vid
    return None


def classify_error(text, outdated):
    low = text.lower()
    for phrases, message in ERROR_RULES:
        if any(p in low for p in phrases):
            return message
    if outdated:
        return MSG_OUTDATED
    last = [ln for ln in text.splitlines() if ln.startswith('ERROR:')] or text.splitlines() or ['unknown error']
    return 'Download failed: ' + last[-1].replace('ERROR:', '').strip()[:300]


# ---------- environment ----------

def downloads_dir():
    """The real Downloads folder, even if it was moved (Windows Known Folder API)."""
    try:
        from ctypes import wintypes

        class GUID(ctypes.Structure):
            _fields_ = [('d1', wintypes.DWORD), ('d2', wintypes.WORD), ('d3', wintypes.WORD),
                        ('d4', ctypes.c_ubyte * 8)]

        g = uuid.UUID('374DE290-123F-4565-9164-39C4925E467B')  # FOLDERID_Downloads
        guid = GUID(g.time_low, g.time_mid, g.time_hi_version, (ctypes.c_ubyte * 8)(*g.bytes[8:]))
        fn = ctypes.windll.shell32.SHGetKnownFolderPath
        fn.argtypes = [ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE, ctypes.POINTER(ctypes.c_wchar_p)]
        fn.restype = ctypes.c_long
        out = ctypes.c_wchar_p()
        if fn(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
            path = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            if path and os.path.isdir(path):
                return path
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser('~'), 'Downloads')


def find_tool(name):
    return shutil.which(name, path=SEARCH_PATH)


def run_quiet(args, timeout=30):
    return subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                          timeout=timeout, creationflags=NO_WINDOW)


def ytdlp_release_date(path):
    try:
        out = run_quiet([path, '--version']).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.match(r'(\d{4})\.(\d{1,2})\.(\d{1,2})', out)
    return datetime.date(*map(int, m.groups())) if m else None


def ffmpeg_works(path):
    try:
        return run_quiet([path, '-version']).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


# ---------- download job ----------

def build_args(ytdlp, ffmpeg, url, mode, quality, out_dir, tmp_dir):
    args = [
        ytdlp,
        '--ignore-config',          # a user config can't add cookies or other options
        '--no-playlist',
        '--encoding', 'utf-8',
        '--newline', '--progress',
        '--no-mtime',               # file shows today's date in Downloads
        '--ffmpeg-location', ffmpeg,
        '-P', out_dir,
        '-P', 'temp:' + tmp_dir,    # partial files stay out of Downloads
        '--windows-filenames', '--trim-filenames', '150',
        # Copy the title into a separate field and strip unsafe characters from it, so the
        # embedded MP3 title keeps its original punctuation.
        '--parse-metadata', 'title:%(safe_title)s',
        '--replace-in-metadata', 'safe_title', r'[\x00-\x1f<>:"/\\|?*]+', '',
        '-o', '%(safe_title)s [%(id)s].%(ext)s',
        '--progress-template', 'download:PROG|%(progress.downloaded_bytes)s|%(progress.total_bytes)s|'
                               '%(progress.total_bytes_estimate)s|%(info.vcodec)s',
        '--progress-template', 'postprocess:PP|%(progress.postprocessor)s',
        '--print', 'after_move:DONE|%(width)s|%(height)s|%(filepath)s',
    ]
    if mode == 'mp4':
        args += [
            '-f', 'bv*+ba/b',
            # res = smallest side, so portrait Shorts work too. Picks the largest at or
            # under the chosen quality.
            '-S', f'res:{quality},vcodec:h264,acodec:aac',
            '--merge-output-format', 'mp4', '--remux-video', 'mp4',
            '--print', 'before_dl:FMT|%(width)s|%(height)s',
        ]
    else:
        args += [
            '-f', 'ba/b', '-x', '--audio-format', 'mp3', '--audio-quality', '0',
            '--embed-metadata', '--embed-thumbnail', '--convert-thumbnails', 'jpg',
        ]
    return args + ['--', url]


def to_num(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def resolution(w, h):
    w, h = to_num(w), to_num(h)
    if w and h:
        return int(min(w, h))
    return int(h) if h else None


class Job:
    def __init__(self):
        self.proc = None
        self.cancelled = False
        self.reason = None  # error to report after we stop yt-dlp ourselves

    def stop(self, reason=None):
        self.cancelled = True
        self.reason = self.reason or reason
        proc = self.proc
        if proc and proc.poll() is None:
            # yt-dlp.exe starts a child process and ffmpeg, so kill the whole tree.
            subprocess.run(['taskkill', '/PID', str(proc.pid), '/T', '/F'], stdin=subprocess.DEVNULL,
                           capture_output=True, creationflags=NO_WINDOW)


job = None


def run_download(this_job, url, mode, quality):
    ytdlp, ffmpeg = find_tool('yt-dlp'), find_tool('ffmpeg')
    if not ytdlp:
        return send({'type': 'error', 'message': MSG_NO_YTDLP})
    if not ffmpeg:
        return send({'type': 'error', 'message': MSG_NO_FFMPEG})
    released = ytdlp_release_date(ytdlp)
    if released is None:
        return send({'type': 'error', 'message': 'yt-dlp is installed but does not start. Reinstall it: '
                                                 'winget install -e --force --id yt-dlp.yt-dlp'})
    if not ffmpeg_works(ffmpeg):
        return send({'type': 'error', 'message': MSG_FFMPEG_FAILED})
    outdated = (datetime.date.today() - released).days > OUTDATED_DAYS

    out_dir = downloads_dir()
    tmp_dir = os.path.join(tempfile.gettempdir(), 'video-saver', uuid.uuid4().hex)
    os.makedirs(tmp_dir, exist_ok=True)
    env = dict(os.environ, PATH=SEARCH_PATH)  # lets yt-dlp find Deno and FFmpeg
    tail, result, last_sent = [], None, None
    send({'type': 'progress', 'percent': None, 'phase': 'Looking up the video…'})
    try:
        this_job.proc = subprocess.Popen(build_args(ytdlp, ffmpeg, url, mode, quality, out_dir, tmp_dir),
                                         stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, creationflags=NO_WINDOW, env=env)
        if this_job.cancelled:  # cancel arrived before the process existed
            this_job.stop()
        for raw in this_job.proc.stdout:
            line = raw.decode('utf-8', 'replace').strip()
            if line.startswith('PROG|'):
                _, done, total, estimate, vcodec = (line.split('|') + [''] * 5)[:5]
                done, total = to_num(done), to_num(total) or to_num(estimate)
                pct = int(min(done / total * 100, 100)) if done is not None and total else None
                if mode == 'mp3':
                    phase = 'Downloading audio'
                else:
                    phase = 'Downloading audio stream' if vcodec == 'none' else 'Downloading video stream'
                if (pct, phase) != last_sent:
                    last_sent = (pct, phase)
                    send({'type': 'progress', 'percent': pct, 'phase': phase})
            elif line.startswith('PP|'):
                name = line[3:]
                phase = ('Merging video and audio' if 'Merger' in name else
                         'Converting to MP3' if 'ExtractAudio' in name else 'Finishing up')
                if (None, phase) != last_sent:
                    last_sent = (None, phase)
                    send({'type': 'progress', 'percent': None, 'phase': phase})
            elif line.startswith('FMT|'):
                _, w, h = (line.split('|') + [''] * 3)[:3]
                res = resolution(w, h)
                if res and res > quality:  # never download higher than what was chosen
                    this_job.stop(f'This video has no {quality}p or lower version, so nothing was downloaded. '
                                  'Choose a higher quality.')
            elif line.startswith('DONE|'):
                _, w, h, path = (line.split('|', 3) + [''] * 4)[:4]
                result = (path, resolution(w, h))
            elif line:
                tail = (tail + [line])[-40:]
        code = this_job.proc.wait()
    except OSError as e:
        tail, code = [str(e)], -1
    finally:
        cleanup(tmp_dir)

    if this_job.reason:
        send({'type': 'error', 'message': this_job.reason})
    elif this_job.cancelled:
        send({'type': 'cancelled'})
    elif code == 0 and result:
        path, res = result
        send({'type': 'done', 'file': path, 'name': os.path.basename(path),
              'quality': f'{res}p' if mode == 'mp4' and res else ('MP3 (best quality)' if mode == 'mp3' else 'unknown')})
    else:
        send({'type': 'error', 'message': classify_error('\n'.join(tail), outdated)})


def cleanup(tmp_dir):
    for _ in range(5):  # files can stay locked for a moment after taskkill
        shutil.rmtree(tmp_dir, ignore_errors=True)
        if not os.path.exists(tmp_dir):
            break
        time.sleep(0.5)
    try:
        os.rmdir(os.path.dirname(tmp_dir))  # only removes it if empty
    except OSError:
        pass


# ---------- main loop ----------

def allowed_origins():
    try:
        with open(MANIFEST, encoding='utf-8-sig') as f:
            return [o.rstrip('/') for o in json.load(f).get('allowed_origins', [])]
    except (OSError, ValueError):
        return []


def main():
    global job
    # Chrome already enforces allowed_origins; checking again costs nothing.
    origin = (sys.argv[1] if len(sys.argv) > 1 else '').rstrip('/')
    if origin not in allowed_origins():
        sys.exit(1)
    worker = None
    while True:
        msg = read_message()
        if msg is None:
            break
        cmd = msg.get('cmd')
        if cmd == 'download':
            if worker and worker.is_alive():
                send({'type': 'error', 'message': 'A download is already running. Wait for it or cancel it.'})
                continue
            url, mode = canonical_url(msg.get('url')), msg.get('mode')
            if not url or mode not in ('mp4', 'mp3'):
                send({'type': 'error', 'message': 'That is not a valid YouTube video link.'})
                continue
            quality = msg.get('quality', 480)
            if quality not in QUALITIES:
                send({'type': 'error', 'message': 'That is not a valid video quality.'})
                continue
            job = Job()
            worker = threading.Thread(target=run_download, args=(job, url, mode, quality), daemon=True)
            worker.start()
        elif cmd == 'cancel' and job:
            job.stop()
    if job:  # Chrome closed the connection: don't leave yt-dlp running
        job.stop()
    if worker:
        worker.join(timeout=10)


def self_test():
    ok = 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'
    assert canonical_url(ok) == ok
    assert canonical_url('https://youtu.be/dQw4w9WgXcQ?t=5') == ok
    assert canonical_url('https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123') == ok
    assert canonical_url('https://www.youtube.com/shorts/dQw4w9WgXcQ') == ok
    assert canonical_url('http://youtube.com/watch?feature=x&v=dQw4w9WgXcQ') == ok
    for bad in ['https://www.youtube.com/playlist?list=PL123', 'https://evil.com/watch?v=dQw4w9WgXcQ',
                'https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ', 'https://youtube.com@evil.com/watch?v=dQw4w9WgXcQ',
                'https://www.youtube.com/watch?v=dQw4w9WgXc', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ;rm',
                'javascript:alert(1)', 'file:///C:/x', 'https://www.youtube.com:8080/watch?v=dQw4w9WgXcQ',
                'https://music.youtube.com/watch?v=dQw4w9WgXcQ', '', None, 42]:
        assert canonical_url(bad) is None, bad
    assert classify_error('ERROR: [Errno 28] No space left on device', False) == MSG_DISK_FULL
    assert classify_error('ERROR: [WinError 112] There is not enough space on the disk', False) == MSG_DISK_FULL
    assert classify_error('ERROR: Unable to download webpage: <urlopen error [Errno 11001] getaddrinfo failed>', False) == MSG_OFFLINE
    assert classify_error('ERROR: [youtube] abc: Private video. Sign in if you\'ve been granted access', False) == MSG_UNAVAILABLE
    assert classify_error('ERROR: [youtube] abc: Video unavailable', False) == MSG_UNAVAILABLE
    assert classify_error('ERROR: [youtube] abc: Sign in to confirm you’re not a bot', False) == MSG_BOT
    assert classify_error('ERROR: [youtube] abc: Requested format is not available', False) == MSG_OUTDATED
    assert classify_error('ERROR: Postprocessing: Conversion failed!', False) == MSG_FFMPEG_FAILED
    assert classify_error('ERROR: something odd', True) == MSG_OUTDATED
    assert classify_error('ERROR: something odd', False) == 'Download failed: something odd'
    assert resolution('480', '854') == 480 and resolution('NA', '360') == 360 and resolution('NA', 'NA') is None
    args = build_args('yt-dlp', 'ffmpeg', ok, 'mp4', 1080, 'D', 'T')
    assert args[-2:] == ['--', ok] and 'res:1080,vcodec:h264,acodec:aac' in args
    assert '--audio-quality' in build_args('yt-dlp', 'ffmpeg', ok, 'mp3', 480, 'D', 'T')
    print('Self-test passed. Downloads folder:', downloads_dir())
    print('yt-dlp:', find_tool('yt-dlp') or 'NOT FOUND')
    print('ffmpeg:', find_tool('ffmpeg') or 'NOT FOUND')
    print('deno:  ', find_tool('deno') or 'NOT FOUND')


if __name__ == '__main__':
    if '--self-test' in sys.argv:
        self_test()
    else:
        main()
