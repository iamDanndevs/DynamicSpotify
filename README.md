<img width="2400" height="720" alt="image" src="https://github.com/user-attachments/assets/b9be6633-d473-48d1-9465-0c6939f7b5b6" />
DynamicSpotify

DynamicSpotify open and closed, shown with a sample song

A Dynamic Island style mini player for Spotify web in Brave or Chrome. Unofficial project, not affiliated with or endorsed by Spotify or Apple.

Made by Danndevs.

Status

Early version. Not yet fully tested on Windows. Bug reports are welcome.

Install
Install Python 3.11+ (tick "Add Python to PATH").
Click Code > Download ZIP and extract to a folder you will keep.
Open the DynamicSpotify folder and run run.bat. It installs the packages and starts the app with Windows.
Open brave://extensions (or chrome://extensions), turn on Developer mode, click Load unpacked and choose the extension folder.
Refresh open.spotify.com and play a song.
Updating from an older version

Right-click the island and choose Quit, remove the old extension in your browser, then follow the install steps again.

Use
Click the notch to open it. Click the cover to close it.
Scroll on the open island to adjust lyric timing.
Right-click to see the lyrics source, to quit or to stop starting with Windows.
Known limits
The heart button does not save songs.
Lyrics come from Spotify (through an unofficial web player endpoint that may stop working or be against Spotify's terms), otherwise from LRCLIB.
Spotify times lyrics per line, so the word-by-word highlight is estimated.
Only open.spotify.com is followed, not the desktop app.
Exclusive full-screen games may cover the island.
Privacy

The extension talks to the app on your own PC (127.0.0.1). The extension uses your web player session inside the Spotify page to request lyrics; the login token is never sent to the app. The app sends the song title and artist to lrclib.net when Spotify lyrics are not available, and downloads the cover image.

Licenses

Code: MIT. Font: Plus Jakarta Sans, SIL Open Font License (see OFL.txt).
