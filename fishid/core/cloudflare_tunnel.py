"""Gestion silencieuse et autonome d'un Cloudflare Quick Tunnel."""
from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path


_LOGGER = logging.getLogger(__name__)
_URL_PATTERN = re.compile(
    r"https://[a-z0-9-]+\\.trycloudflare\\.com",
    re.IGNORECASE,
)

_CLOUDFLARED_VERSION = "2026.12.1"
_CLOUDFLARED_URL = (
    "https://github.com/cloudflare/cloudflared/releases/download/"
    f"{_CLOUDFLARED_VERSION}/cloudflared-windows-amd64.exe"
)
_CLOUDFLARED_SHA256 = (
    "a2d069c637a199e208a83fc38247ae7cccd128d90d2335ed74f31224cb83db3b"
)


class CloudflareTunnel:
    """Démarre, surveille et arrête cloudflared sans fenêtre console."""

    def __init__(self, executable=None, startup_timeout=60.0):
        self.executable = executable
        self.startup_timeout = float(startup_timeout)
        self.process = None
        self.public_url = ""
        self.last_output = []
        self._url_event = threading.Event()
        self._reader = None
        self._lock = threading.Lock()

    @staticmethod
    def _download_cloudflared():
        """Télécharge cloudflared dans le profil utilisateur et vérifie son SHA-256."""
        if os.name != "nt":
            raise FileNotFoundError(
                "cloudflared est absent. Le téléchargement automatique est "
                "pris en charge sur Windows."
            )

        local_app_data = os.environ.get("LOCALAPPDATA")
        if local_app_data:
            base_directory = Path(local_app_data)
        else:
            base_directory = Path.home() / "AppData" / "Local"

        tools_directory = base_directory / "Vision Lab" / "tools"
        tools_directory.mkdir(parents=True, exist_ok=True)
        destination = tools_directory / "cloudflared.exe"

        if destination.is_file():
            digest = hashlib.sha256(destination.read_bytes()).hexdigest()
            if digest == _CLOUDFLARED_SHA256:
                return str(destination)
            destination.unlink(missing_ok=True)

        descriptor, temporary_name = tempfile.mkstemp(
            prefix="cloudflared-",
            suffix=".download",
            dir=str(tools_directory),
        )
        os.close(descriptor)
        temporary_path = Path(temporary_name)

        try:
            request = urllib.request.Request(
                _CLOUDFLARED_URL,
                headers={"User-Agent": "Vision-Lab/1.0"},
            )
            with urllib.request.urlopen(request, timeout=90) as response:
                with temporary_path.open("wb") as output:
                    shutil.copyfileobj(response, output)

            digest = hashlib.sha256(temporary_path.read_bytes()).hexdigest()
            if digest != _CLOUDFLARED_SHA256:
                raise RuntimeError(
                    "Le contrôle SHA-256 de cloudflared a échoué. "
                    "Le fichier téléchargé a été rejeté."
                )

            with temporary_path.open("rb") as binary:
                if binary.read(2) != b"MZ":
                    raise RuntimeError(
                        "Le fichier téléchargé n'est pas un exécutable Windows valide."
                    )

            os.replace(temporary_path, destination)
            return str(destination)

        except Exception as exc:
            temporary_path.unlink(missing_ok=True)
            raise FileNotFoundError(
                "Impossible de préparer automatiquement cloudflared. "
                "Vérifiez la connexion Internet et l'accès à github.com. "
                f"Détail : {exc}"
            ) from exc

    @staticmethod
    def resolve_executable(explicit=None):
        """Retrouve le binaire embarqué ou le prépare automatiquement."""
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

        return CloudflareTunnel._download_cloudflared()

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
            _LOGGER.debug("Flux de sortie cloudflared fermé.", exc_info=True)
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
            self.process = subprocess.Popen(command, **self._popen_options())
        except OSError as exc:
            self.process = None
            raise RuntimeError(f"Impossible de lancer cloudflared : {exc}") from exc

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
            _LOGGER.debug("Arrêt de cloudflared impossible.", exc_info=True)
        finally:
            if reader and reader.is_alive():
                reader.join(timeout=1.5)

            try:
                if process.stdout:
                    process.stdout.close()
            except (OSError, ValueError):
                pass
