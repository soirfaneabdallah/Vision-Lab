"""Gestion silencieuse d'un Cloudflare Quick Tunnel pour la caméra distante."""
from __future__ import annotations
import logging, os, re, shutil, subprocess, sys, threading, time
from pathlib import Path

_URL_PATTERN = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)

class CloudflareTunnel:
    """Démarre et arrête cloudflared sans ouvrir de fenêtre console."""
    def __init__(self, executable=None, startup_timeout=40.0):
        self.executable = executable
        self.startup_timeout = startup_timeout
        self.process = None
        self.public_url = ""
        self.last_output = []
        self._url_event = threading.Event()
        self._reader = None
        self._lock = threading.Lock()

    @staticmethod
    def resolve_executable(explicit=None):
        if explicit:
            candidate = Path(explicit)
            if candidate.is_file():
                return str(candidate)
            raise FileNotFoundError(f"Exécutable cloudflared introuvable : {explicit}")
        candidates = []
        bundle_root = getattr(sys, "_MEIPASS", None)
        if bundle_root:
            candidates.append(Path(bundle_root) / "tools" / "cloudflared.exe")
        executable_dir = Path(sys.executable).resolve().parent
        candidates.extend([
            executable_dir / "tools" / "cloudflared.exe",
            executable_dir / "cloudflared.exe",
            Path(__file__).resolve().parents[2] / "tools" / "cloudflared.exe",
        ])
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        located = shutil.which("cloudflared") or shutil.which("cloudflared.exe")
        if located:
            return located
        raise FileNotFoundError("cloudflared.exe est absent. Relancez la construction de Vision Lab ou installez cloudflared dans le PATH.")

    def _read_output(self, stream):
        try:
            for raw_line in iter(stream.readline, ""):
                line = raw_line.strip()
                if not line:
                    continue
                with self._lock:
                    self.last_output.append(line)
                    self.last_output = self.last_output[-30:]
                match = _URL_PATTERN.search(line)
                if match:
                    self.public_url = match.group(0)
                    self._url_event.set()
        except Exception:
            logging.getLogger(__name__).debug("Lecture de cloudflared interrompue.", exc_info=True)

    def start(self, local_url):
        if self.process and self.process.poll() is None and self.public_url:
            return self.public_url
        self.stop()
        executable = self.resolve_executable(self.executable)
        self._url_event.clear()
        self.public_url = ""
        self.last_output = []
        kwargs = {
            "stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
            "stdin": subprocess.DEVNULL, "text": True, "encoding": "utf-8",
            "errors": "replace", "bufsize": 1,
            "creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
        }
        if os.name != "nt":
            kwargs["start_new_session"] = True
        self.process = subprocess.Popen(
            [executable, "--no-autoupdate", "tunnel", "--url", local_url], **kwargs
        )
        self._reader = threading.Thread(target=self._read_output, args=(self.process.stdout,),
                                        name="VisionLab-CloudflareTunnel", daemon=True)
        self._reader.start()
        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._url_event.wait(timeout=0.2):
                return self.public_url
            if self.process.poll() is not None:
                break
        diagnostic = "\n".join(self.last_output[-8:])
        self.stop()
        if diagnostic:
            raise RuntimeError("Cloudflare n'a pas fourni d'adresse publique. Sortie : " + diagnostic)
        raise RuntimeError("Délai dépassé : cloudflared n'a pas créé le tunnel. Vérifiez Internet et l'accès à trycloudflare.com.")

    def stop(self):
        process = self.process
        self.process = None
        self.public_url = ""
        self._url_event.clear()
        if process is None:
            return
        try:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=3)
        except (OSError, subprocess.SubprocessError):
            logging.getLogger(__name__).debug("Arrêt de cloudflared impossible.", exc_info=True)
        finally:
            try:
                if process.stdout:
                    process.stdout.close()
            except OSError:
                pass
