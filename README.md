<img width="512" height="512" alt="image" src="https://github.com/user-attachments/assets/160ae0b2-3725-4ba1-80a3-811d1fbd5d06" />
# DynamicSpotify

A Dynamic Island style mini player for Spotify web in Brave or Chrome (Windows).
Unofficial project, not affiliated with or endorsed by Spotify or Apple.

Made by **Danndevs**.

## Status
Early version. Not yet fully tested on Windows. Bug reports are welcome.

## Install
1. Install Python 3.11+ (tick "Add Python to PATH").
2. Click **Code > Download ZIP** and extract to a folder you will keep.
3. Run `run.bat`. It installs the packages and starts the app with Windows.
4. Open `brave://extensions` (or `chrome://extensions`), turn on Developer mode,
   click **Load unpacked** and choose the `extension` folder.
5. Refresh open.spotify.com and play a song.

## Use
- Click the notch to open it. Click the cover to close it.
- Scroll on the open island to adjust lyric timing.
- Right-click to quit or to stop starting with Windows.

## Known limits
- The heart button does not save songs.
- Lyrics come from Spotify web when its Lyrics view is open, otherwise from LRCLIB.
- Exclusive full-screen games may cover the island.

## Privacy
The extension talks to the app on your own PC (127.0.0.1).
The app sends the song title and artist to lrclib.net to look up lyrics.

## Licenses
Code: MIT. Font: Plus Jakarta Sans, SIL Open Font License (see OFL.txt).
