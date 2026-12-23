"""Windows launcher audio. No access to account state or broker APIs."""
from pathlib import Path
import subprocess
import sys
import time
import webbrowser

def open_dashboard(port):
    url = f"http://127.0.0.1:{port}/"
    sound = Path(__file__).parent / "VoiceLauncher" / "orbit.wav"
    if sys.platform != "win32" or not sound.is_file():
        return webbrowser.open(url)
    # A separate player keeps both the worker and its HTTP server non-blocking.
    if webbrowser.open(url + "#desktop-intro"):
        try:
            subprocess.Popen([sys.executable, str(Path(__file__).resolve())],
                             creationflags=subprocess.CREATE_NO_WINDOW)
        except OSError:
            pass

if __name__ == "__main__":
    import winsound
    time.sleep(.20)
    winsound.PlaySound(str(Path(__file__).parent / "VoiceLauncher" / "orbit.wav"),
                       winsound.SND_FILENAME | winsound.SND_NODEFAULT)
