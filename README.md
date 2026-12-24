# Video Saver (personal) for Chrome on Windows

Saves the YouTube video in your current tab as **MP4 (360p to 4K, you choose)** or **MP3 (best quality)** into your Downloads folder.
It can also save the video's thumbnail as a JPG, in the largest size YouTube has.
Everything runs on your own computer: a Chrome extension (the button) talks to a small Python helper,
which runs **yt-dlp** (downloads) and **FFmpeg** (converts). There are no websites or servers in between.

Use it only for videos you own or have permission to download.

## Folder structure

```
extension\                  <- this project folder
├─ extension\               <- the Chrome extension (load this folder in Chrome)
│  ├─ manifest.json
│  ├─ background.js         keeps the download going when the popup closes
│  ├─ popup.html
│  └─ popup.js
├─ helper\
│  ├─ yt_helper.py          the local helper (runs yt-dlp)
│  ├─ yt_helper.bat              (created by install.cmd)
│  └─ com.ytsaver.helper.json    (created by install.cmd)
├─ test_popup.js            checks the thumbnail logic (`node test_popup.js`)
├─ install.cmd / install.ps1     registers the helper with Chrome
├─ uninstall.cmd / uninstall.ps1 removes the registration
└─ README.md
```

## Setup (one time, about 10 minutes)

### 1. Install Python
1. Go to https://www.python.org/downloads/ and download the latest Python 3 installer for Windows.
2. Run it. **On the first screen, tick "Add python.exe to PATH"**, then click *Install Now*.

(Python is already installed on this PC, and the self-test passed with it.)

### 2. Install yt-dlp, FFmpeg and Deno
Open **PowerShell**: press the Windows key, type `powershell`, press Enter. Then run:

```powershell
winget install -e --id yt-dlp.yt-dlp
```

This installs the official yt-dlp build from yt-dlp's GitHub releases. It also installs **yt-dlp.FFmpeg**
Accept any prompts. Afterwards, **close PowerShell**.

### 3. Load the extension in Chrome
1. Open Chrome and go to `chrome://extensions`.
2. Turn on **Developer mode** (switch at the top right).
3. Click **Load unpacked** and select the inner **`extension`** folder (the one containing `manifest.json`).
4. "Video Saver (personal)" appears. **Copy its ID**, the 32-letter code shown on its card.
5. Optional: click the puzzle-piece icon in the toolbar and pin Video Saver.

> The ID depends on where the folder is. If you move the project folder, load it again and re-run step 4.

### 4. Register the helper
1. In File Explorer, open the project folder and double-click **`install.cmd`**.
   (If Windows SmartScreen warns you, click *More info*, then *Run anyway*. It's the script from this folder.)
2. Paste the extension ID when asked, then press Enter.
3. You should see `Self-test passed` and `Done`. Yellow warnings mean a tool is missing; go back to step 2.
4. **Fully close Chrome** (every window) and open it again.

### 5. Use it
Open a YouTube video, click the Video Saver icon, then click **Download MP4**, **Download MP3** or **Download Thumbnail**.
For MP4, pick the quality first (480p unless you change it). If the video doesn't have that quality, you get the next lower one.
You can close the popup while it works. The icon badge shows the progress, ✓ when finished, and ! on an error.

## Keeping yt-dlp up to date
YouTube changes often, and an old yt-dlp is the most common cause of failed downloads. About once a month, run:

```powershell
winget upgrade -e --id yt-dlp.yt-dlp
winget upgrade -e --id yt-dlp.FFmpeg
```

If you used the manual files in `helper\`, run this instead: `.\helper\yt-dlp.exe -U`.
The helper also tells you when your yt-dlp is more than 60 days old and a download fails.

## Uninstall
Double-click `uninstall.cmd`, then remove the extension in `chrome://extensions`.
Optional: `winget uninstall -e --id yt-dlp.yt-dlp` (and `yt-dlp.FFmpeg`, `DenoLand.Deno`).

## Test checklist
- [ ] On a non-YouTube page, the popup says to open a YouTube video, and there are no buttons.
- [ ] On a video, the popup shows the right thumbnail and title.
- [ ] **Download MP4**: progress moves, then "Finished!" appears with "Quality used:" with the quality you chose (or lower if the video doesn't have it).
      The file plays in the Films & TV app or VLC.
- [ ] A vertical **Shorts** video also downloads at the chosen quality.
- [ ] **Download MP3**: finishes, the file plays, and File Explorer → right-click → Properties → Details shows the title. The cover art shows in your music player.
- [ ] **Download Thumbnail**: a JPG named after the video appears in Downloads, usually 1280x720 (480x360 for the old video `jNQXAC9IVRw`).
- [ ] Start a download, close the popup, reopen it: progress is still shown.
- [ ] **Cancel** during a download says "cancelled", and no file appears in Downloads.
- [ ] A video in a playlist (`watch?v=…&list=…`) downloads only that one video.
- [ ] A title with `: / ? " |` gives a valid file name with those characters removed.
- [ ] Turn off Wi-Fi and try: you get "No internet connection…".
- [ ] Run `uninstall.cmd`, restart Chrome, and try: you get "The helper app is not installed…". Run `install.cmd` again afterwards.

## Common problems
| Message / symptom | Fix |
|---|---|
| "The helper app is not installed" | Run `install.cmd`, then fully close and reopen Chrome. |
| "set up for a different extension ID" | You moved or reloaded the folder. Copy the new ID from `chrome://extensions` and run `install.cmd` again. |
| "The helper app stopped unexpectedly" | Python was removed or moved. Reinstall Python and run `install.cmd` again. |
| "yt-dlp is not installed" / "FFmpeg is not installed" but you installed them | Close **all** Chrome windows (also check the system tray) and reopen it, so it sees the new programs. |
| "yt-dlp looks outdated" or "Requested format is not available" | Run `winget upgrade -e --id yt-dlp.yt-dlp`. |
| "confirm you're not a robot" | YouTube is rate-limiting your connection. Wait an hour. This extension never uses your cookies, so it can't sign in for you. |
| "This video can't be downloaded" | It's private, members-only, age-restricted, removed or DRM-protected. This tool doesn't bypass those restrictions, on purpose. |
| `install.cmd` closes instantly or shows red text | Read the message. Usually Python is missing (step 1) or the ID was pasted wrongly. |
| The popup shows the old video's title | YouTube updates the tab title slightly late. Close and reopen the popup. |

## Security and privacy notes
- Permissions: only `activeTab` (read the current tab's address when you click the icon), `downloads` (save the thumbnail) and `nativeMessaging`. No access to all websites, no cookies, no storage, no tracking.
- Links are checked in the popup and again in the helper. Only single videos on `youtube.com`, `www.`/`m.youtube.com` and `youtu.be` are accepted, and the link is rebuilt as `https://www.youtube.com/watch?v=ID`.
- yt-dlp is started with an argument list (never a shell command), with `--ignore-config` (so no config file can add cookies) and `--no-playlist`.
- Only your extension's ID is listed in the helper's `allowed_origins`, and the helper checks the caller's ID again itself.

## Assumptions I made
1. **The MP4 quality is a maximum.** It uses yt-dlp's `-S res:<quality>`, which picks the largest resolution at or below your choice, measured on the *shorter* side, so vertical Shorts work. For ultra-wide films, each YouTube step is a little shorter than its name (a "480p" one is under 480 pixels tall), so "Quality used" can show a smaller number. As a safety net, the helper stops the download if anything above your choice is ever picked.
2. H.264 + AAC is *preferred* (`vcodec:h264,acodec:aac`). If a video has no H.264 at that size (normal for 1440p and 4K), another codec (VP9 or AV1) is merged into MP4 without re-encoding. Some older players can't play those; VLC can.
3. "Unsafe characters removed" means the Windows-forbidden characters `< > : " / \ | ? *` and control characters. The video ID is added to the name, like `Title [dQw4w9WgXcQ].mp4`, so two videos with the same title don't overwrite each other.
4. Partial files go to your Windows temp folder (not Downloads, so OneDrive never syncs half-finished files). They are deleted after each download or cancel.
5. Shorts, `/live/` and `/embed/` links count as video links. `music.youtube.com` doesn't.
6. The thumbnail in the popup loads straight from YouTube's image server (`i.ytimg.com`), and the title comes from the tab.
7. "Outdated yt-dlp" is detected from typical error messages, or a release more than 60 days old. FFmpeg can't report "outdated" reliably, so a failed conversion suggests updating it.
8. Chrome 116 or newer, Windows 10/11, Python 3.8+.
