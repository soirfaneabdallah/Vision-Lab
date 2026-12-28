"""Gestion silencieuse d'un Cloudflare Quick Tunnel pour la caméra distante."""
from __future__ import annotations

import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path


_LOGGER = logging.getLogger(__name__)
_URL_PATTERN = re.compile(
    r"https://[a-z0-9-]+\\.trycloudflare\\.com",
    re.IGNORECASE,
)


class CloudflareTunnel:
    """Démarre, surveille et arrête cloudflared sans fenêtre console."""

    def __init__(self, executable=None, startup_timeout=40.0):
        self.executable = executable
        self.startup_timeout = float(startup_timeout)
        self.process = None
        self.public_url = ""
        self.last_output = []
        self._url_event = threading.Event()
        self._reader = None
        self._lock = threading.Lock()

    @staticmethod
    def resolve_executable(explicit=None):
        """Retrouve le binaire dans le dépôt ou dans l'application packagée."""
        if explicit:
            candidate = Path(explicit)
            if candidate.is_file():
                return str(candidate)
            raise FileNotFoundError(
                f"Exécutable cloudflared introuvable : {explicit}"
            )

        candidates = []
        bundle_root = getattr(sys, "_MEIPASS", None)
        if bundle_root:
            candidates.append(Path(bundle_root) / "tools" / "cloudflared.exe")

        executable_dir = Path(sys.executable).resolve().parent
        candidates.extend(
            [
                executable_dir / "tools" / "cloudflared.exe",
                executable_dir / "cloudflared.exe",
                Path(__file__).resolve().parents[2]
                / "tools"
                / "cloudflared.exe",
            ]
        )

        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)

        located = shutil.which("cloudflared") or shutil.which("cloudflared.exe")
        if located:
            return located

        raise FileNotFoundError(
            "cloudflared.exe est absent. Relancez la construction de Vision Lab "
            "ou installez cloudflared dans le PATH."
        )

    @staticmethod
    def _popen_options():
        """Construit les options de lancement, sans fenêtre sous Windows."""
        options = {
            "stdout": subprocess.PIPE,
            "stderr": subprocess.STDOUT,
            "stdin": subprocess.DEVNULL,
            "text": True,
            "encoding": "utf-8",
            "errors": "replace",
            "bufsize": 1,
        }

        if os.name == "nt":
            startup_info = subprocess.STARTUPINFO()
            startup_info.dwFlags |= subprocess.STARTF_USESHOWWINDOW
            startup_info.wShowWindow = subprocess.SW_HIDE
            options["startupinfo"] = startup_info
            options["creationflags"] = subprocess.CREATE_NO_WINDOW
        else:
            options["start_new_session"] = True

        return options

    def _read_output(self, stream):
        """Lit la sortie en arrière-plan pour éviter de bloquer cloudflared."""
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
                    with self._lock:
                        self.public_url = match.group(0)
                    self._url_event.set()
        except (OSError, ValueError):
            _LOGGER.debug(
                "Flux de sortie cloudflared fermé.",
                exc_info=True,
            )
        except Exception:
            _LOGGER.exception("Erreur pendant la lecture de cloudflared.")

    def start(self, local_url):
        """Démarre le tunnel et attend une véritable URL Quick Tunnel."""
        if self.process and self.process.poll() is None and self.public_url:
            return self.public_url

        self.stop()
        executable = self.resolve_executable(self.executable)

        self._url_event.clear()
        with self._lock:
            self.public_url = ""
            self.last_output = []

        command = [
            executable,
            "--no-autoupdate",
            "tunnel",
            "--url",
            local_url,
        ]

        try:
            self.process = subprocess.Popen(
                command,
                **self._popen_options(),
            )
        except OSError as exc:
            self.process = None
            raise RuntimeError(
                f"Impossible de lancer cloudflared : {exc}"
            ) from exc

        self._reader = threading.Thread(
            target=self._read_output,
            args=(self.process.stdout,),
            name="VisionLab-CloudflareTunnel",
            daemon=True,
        )
        self._reader.start()

        deadline = time.monotonic() + self.startup_timeout
        while time.monotonic() < deadline:
            if self._url_event.wait(timeout=0.2):
                if self.process and self.process.poll() is None:
                    with self._lock:
                        return self.public_url
                break

            if self.process.poll() is not None:
                break

        with self._lock:
            diagnostic = "\\n".join(self.last_output[-8:])

        self.stop()

        if diagnostic:
            raise RuntimeError(
                "Cloudflare n'a pas fourni d'adresse publique. Sortie : "
                + diagnostic
            )

        raise RuntimeError(
            "Délai dépassé : cloudflared n'a pas créé le tunnel. "
            "Vérifiez Internet et l'accès à trycloudflare.com."
        )

    def stop(self):
        """Termine le processus et son lecteur de sortie sans laisser de tâche."""
        process = self.process
        reader = self._reader
        self.process = None
        self._reader = None
        self._url_event.clear()

        with self._lock:
            self.public_url = ""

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
            _LOGGER.debug(
                "Arrêt de cloudflared impossible.",
                exc_info=True,
            )
        finally:
            if reader and reader.is_alive():
                reader.join(timeout=1.5)

            try:
                if process.stdout:
                    process.stdout.close()
            except (OSError, ValueError):
                pass
