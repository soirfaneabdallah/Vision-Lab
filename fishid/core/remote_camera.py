
# fishid/core/remote_camera.py
"""Serveur de caméra distante pour Vision Lab.

Le téléphone ouvre la page HTTPS, autorise la caméra et envoie automatiquement
les images JPEG au poste Vision Lab.

Fonctionnalités :
- Transmission vidéo automatique.
- Zoom matériel ou numérique.
- Changement de caméra avant/arrière.
- Choix de résolution et de fréquence.
- Contrôle du flash lorsque disponible.
- Capture d'une image.
- Bouton de sortie avec libération des ressources caméra.
"""

import asyncio
import datetime
import ipaddress
import json
import os
import queue
import socket
import ssl
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


class RemoteCameraServer:
    """Serveur HTTP/HTTPS de réception des images de la caméra distante."""

    def __init__(self, host="0.0.0.0", port=5001, https_port=5443):
        self.host = host
        self.port = int(port)
        self.https_port = int(https_port)

        self.frame_queue = queue.Queue(maxsize=3)
        self.latest_frame = None
        self.frames_received = 0
        self.last_frame_time = 0.0

        self.is_running = False
        self.thread = None
        self.loop = None
        self.runner = None

        self._ready = threading.Event()
        self._stopped = threading.Event()
        self._state_lock = threading.Lock()
        self._stop_requested = threading.Event()

        self.start_error = None
        self.https_available = False

    def _get_local_ip(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(("10.254.254.254", 1))
            return sock.getsockname()[0]
        except OSError:
            return "127.0.0.1"
        finally:
            sock.close()

    def _get_logo_path(self):
        package_dir = Path(__file__).resolve().parent.parent
        meipass = Path(getattr(sys, "_MEIPASS", ""))

        candidates = [
            package_dir / "assets" / "vision_lab_logo.png",
            meipass / "fishid" / "assets" / "vision_lab_logo.png",
            meipass / "assets" / "vision_lab_logo.png",
        ]

        for candidate in candidates:
            if candidate.is_file():
                return candidate

        return None

    def start(self, timeout=8.0):
        if self.is_running:
            return True

        self._ready.clear()
        self._stopped.clear()
        self._stop_requested.clear()
        self.start_error = None
        self.https_available = False

        with self._state_lock:
            self.frames_received = 0
            self.last_frame_time = 0.0
            self.latest_frame = None

        while True:
            try:
                self.frame_queue.get_nowait()
            except queue.Empty:
                break

        self.thread = threading.Thread(
            target=self._run_server,
            name="VisionLabRemoteCamera",
            daemon=True,
        )
        self.thread.start()

        if not self._ready.wait(timeout):
            self.start_error = (
                self.start_error
                or "Délai dépassé au démarrage du serveur caméra."
            )
            self.stop()
            return False

        return self.is_running

    def _run_server(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)

        app = web.Application(client_max_size=8 * 1024 * 1024)

        app.router.add_get("/", self.handle_index)
        app.router.add_get("/status", self.handle_status)
        app.router.add_get("/logo.png", self.handle_logo)
        app.router.add_post("/frame", self.handle_frame)
        app.router.add_post("/stop", self.handle_stop)

        self.runner = web.AppRunner(app, access_log=None)

        try:
            self.loop.run_until_complete(self.runner.setup())

            http_site = web.TCPSite(
                self.runner,
                self.host,
                self.port,
            )
            self.loop.run_until_complete(http_site.start())

            try:
                https_site = web.TCPSite(
                    self.runner,
                    self.host,
                    self.https_port,
                    ssl_context=self._ssl_context(),
                )
                self.loop.run_until_complete(https_site.start())
                self.https_available = True

            except (OSError, ValueError) as exc:
                print(
                    f"Vision Lab : HTTPS local indisponible : {exc}"
                )

            self.is_running = True
            self._ready.set()

            print(
                "Vision Lab caméra : "
                f"http://{self._get_local_ip()}:{self.port}"
            )

            self.loop.run_forever()

        except Exception as exc:
            self.start_error = str(exc)
            self.is_running = False
            self._ready.set()

            print(
                f"Vision Lab — erreur serveur caméra : {exc}"
            )

        finally:
            self.is_running = False

            try:
                if self.runner:
                    self.loop.run_until_complete(
                        self.runner.cleanup()
                    )
            except Exception:
                pass

            try:
                self.loop.close()
            except Exception:
                pass

            self._stopped.set()

    async def handle_index(self, request):
        html = r'''<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport"
      content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#07111f">
<title>Vision Lab | Caméra distante</title>

<style>
:root {
    color-scheme: dark;
    font-family: Inter, "Segoe UI", system-ui, sans-serif;
    --bg: #07111f;
    --panel: rgba(15, 31, 51, .94);
    --panel-soft: #142942;
    --border: rgba(133, 177, 218, .16);
    --text: #eff7ff;
    --muted: #91a9c1;
    --blue: #42a5f5;
    --cyan: #55d5e8;
    --green: #35d69b;
    --orange: #ffbd65;
    --danger: #ff647c;
}

* {
    box-sizing: border-box;
}

body {
    margin: 0;
    min-height: 100vh;
    min-height: 100dvh;
    padding: 22px 16px 30px;
    color: var(--text);
    background:
        radial-gradient(
            ellipse at 50% -15%,
            rgba(37, 111, 173, .38),
            transparent 55%
        ),
        radial-gradient(
            circle at 100% 100%,
            rgba(21, 82, 116, .16),
            transparent 45%
        ),
        var(--bg);
    display: flex;
    justify-content: center;
    align-items: flex-start;
}

button,
select,
input {
    font: inherit;
}

button {
    -webkit-tap-highlight-color: transparent;
}

.app {
    width: min(100%, 480px);
    margin: auto;
}

.brand {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 13px;
    margin: 4px 0 23px;
}

.brand-logo {
    width: 54px;
    height: 54px;
    object-fit: contain;
    border-radius: 15px;
    background: rgba(255,255,255,.06);
    box-shadow: 0 8px 28px rgba(0,0,0,.24);
}

.brand-text {
    text-align: left;
}

.brand-name {
    font-size: 23px;
    font-weight: 800;
    letter-spacing: -.7px;
}

.brand-name span {
    color: var(--cyan);
}

.brand-subtitle {
    margin-top: 3px;
    font-size: 10px;
    color: var(--muted);
    letter-spacing: 2px;
    text-transform: uppercase;
}

.panel {
    overflow: hidden;
    border: 1px solid var(--border);
    border-radius: 25px;
    background: var(--panel);
    box-shadow:
        0 25px 75px rgba(0,0,0,.35),
        inset 0 1px rgba(255,255,255,.035);
}

.panel-header {
    padding: 21px 21px 16px;
}

.eyebrow {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 10px;
    color: var(--cyan);
    font-size: 10px;
    font-weight: 750;
    letter-spacing: 1.8px;
    text-transform: uppercase;
}

.eyebrow-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--cyan);
    box-shadow: 0 0 12px var(--cyan);
}

.heading {
    margin: 0;
    font-size: 21px;
    font-weight: 750;
    letter-spacing: -.45px;
}

.intro {
    margin: 8px 0 0;
    color: var(--muted);
    font-size: 13px;
    line-height: 1.65;
}

.preview-wrap {
    position: relative;
    margin: 0 14px;
    overflow: hidden;
    border: 1px solid rgba(255,255,255,.09);
    border-radius: 18px;
    background: #020812;
}

.preview {
    display: block;
    width: 100%;
    aspect-ratio: 4 / 3;
    object-fit: contain;
    transform-origin: center;
    transition: transform .12s ease-out;
    touch-action: pan-y;
}

.preview-badge {
    position: absolute;
    top: 12px;
    left: 12px;
    display: flex;
    align-items: center;
    gap: 7px;
    padding: 7px 10px;
    border: 1px solid rgba(255,255,255,.12);
    border-radius: 30px;
    background: rgba(3, 12, 22, .75);
    backdrop-filter: blur(10px);
    color: #eaf6ff;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: .7px;
}

.preview-badge-dot {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--orange);
}

.preview-badge-dot.live {
    background: var(--green);
    box-shadow: 0 0 9px var(--green);
}

.state-box {
    display: flex;
    align-items: flex-start;
    gap: 11px;
    margin: 14px 16px 0;
    padding: 13px 14px;
    border: 1px solid var(--border);
    border-radius: 14px;
    background: rgba(255,255,255,.025);
}

.state-indicator {
    width: 9px;
    height: 9px;
    flex: 0 0 9px;
    margin-top: 4px;
    border-radius: 50%;
    background: var(--orange);
}

.state-indicator.live {
    background: var(--green);
    box-shadow: 0 0 12px rgba(53,214,155,.7);
}

.state-title {
    font-size: 12px;
    font-weight: 750;
}

.state-detail {
    margin-top: 4px;
    color: var(--muted);
    font-size: 11px;
    line-height: 1.5;
    overflow-wrap: anywhere;
}

.tools {
    display: grid;
    gap: 15px;
    padding: 20px 17px 17px;
}

.section-title {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 0 2px;
    color: #dceafa;
    font-size: 12px;
    font-weight: 750;
}

.section-title-icon {
    color: var(--cyan);
    font-size: 15px;
}

.tool {
    display: grid;
    grid-template-columns: 90px minmax(0, 1fr);
    align-items: center;
    gap: 10px;
}

.tool label {
    color: var(--muted);
    font-size: 12px;
    font-weight: 600;
}

.tool input[type="range"] {
    width: 100%;
    min-width: 0;
    accent-color: var(--blue);
}

.tool select {
    width: 100%;
    min-width: 0;
    padding: 11px 12px;
    border: 1px solid var(--border);
    border-radius: 11px;
    outline: none;
    background: var(--panel-soft);
    color: var(--text);
    font-size: 12px;
}

.tool select:focus {
    border-color: var(--blue);
}

.value {
    color: var(--cyan);
    font-size: 11px;
    font-weight: 700;
    text-align: right;
}

.zoom-row {
    grid-template-columns: 90px minmax(0, 1fr) 42px;
}

.actions {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 8px;
    margin-top: 2px;
}

.action {
    min-height: 47px;
    padding: 8px 5px;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: #172f49;
    color: #eaf5ff;
    cursor: pointer;
    font-size: 11px;
    font-weight: 650;
    transition: background .18s, border-color .18s, transform .18s;
}

.action:active {
    transform: scale(.97);
}

.action:hover:not(:disabled) {
    border-color: rgba(85,213,232,.5);
    background: #1d3d5c;
}

.action:disabled {
    opacity: .38;
    cursor: not-allowed;
}

.action-primary {
    border-color: rgba(66,165,245,.35);
    background: rgba(37,112,178,.22);
}

.action-exit {
    grid-column: 1 / -1;
    min-height: 48px;
    border-color: rgba(255,100,124,.28);
    background: rgba(255,100,124,.09);
    color: #ff9aaa;
    font-size: 12px;
}

.action-exit:hover:not(:disabled) {
    border-color: rgba(255,100,124,.65);
    background: rgba(255,100,124,.16);
}

.capnote {
    padding: 10px 11px;
    border-radius: 10px;
    background: rgba(255,255,255,.025);
    color: #7f9bb5;
    font-size: 10px;
    line-height: 1.6;
}

.footer {
    padding: 17px 8px 0;
    color: #68839e;
    font-size: 10px;
    text-align: center;
}

.footer strong {
    color: #9bbbd6;
    font-weight: 700;
}

.finished {
    display: none;
    padding: 38px 24px;
    text-align: center;
}

.finished-icon {
    display: grid;
    width: 68px;
    height: 68px;
    place-items: center;
    margin: 0 auto 19px;
    border: 1px solid rgba(53,214,155,.3);
    border-radius: 22px;
    background: rgba(53,214,155,.09);
    color: var(--green);
    font-size: 30px;
}

.finished h2 {
    margin: 0;
    font-size: 22px;
}

.finished p {
    margin: 10px 0 22px;
    color: var(--muted);
    font-size: 13px;
    line-height: 1.7;
}

.finish-button {
    min-height: 45px;
    padding: 0 22px;
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--panel-soft);
    color: var(--text);
    font-size: 12px;
    font-weight: 700;
}

@media (max-width: 360px) {
    body {
        padding: 14px 10px 22px;
    }

    .tool {
        grid-template-columns: 78px minmax(0, 1fr);
    }

    .zoom-row {
        grid-template-columns: 78px minmax(0, 1fr) 38px;
    }

    .action {
        font-size: 10px;
    }

    .panel-header {
        padding: 18px 16px 14px;
    }
}

@media (prefers-reduced-motion: reduce) {
    *,
    *::before,
    *::after {
        transition-duration: .01ms !important;
    }
}
</style>
</head>

<body>
<main class="app">

    <header class="brand">
        <img class="brand-logo"
             src="/logo.png"
             alt="Vision Lab"
             onerror="this.style.display='none'">

        <div class="brand-text">
            <div class="brand-name">Vision <span>Lab</span></div>
            <div class="brand-subtitle">Remote vision system</div>
        </div>
    </header>

    <section class="panel" id="mainPanel">

        <div class="panel-header">
            <div class="eyebrow">
                <span class="eyebrow-dot"></span>
                Connexion sans fil
            </div>

            <h1 class="heading">Caméra distante</h1>

            <p class="intro">
                Votre téléphone est connecté à Vision Lab.
                Autorisez la caméra pour démarrer automatiquement
                la transmission vidéo vers votre poste.
            </p>
        </div>

        <div class="preview-wrap">
            <video id="preview"
                   class="preview"
                   autoplay
                   muted
                   playsinline></video>

            <div class="preview-badge">
                <span id="previewDot" class="preview-badge-dot"></span>
                <span id="previewBadge">INITIALISATION</span>
            </div>
        </div>

        <div class="state-box">
            <span id="dot" class="state-indicator"></span>

            <div>
                <div id="state" class="state-title">
                    Initialisation de la caméra…
                </div>

                <div id="detail" class="state-detail">
                    Préparation de la connexion avec Vision Lab.
                </div>
            </div>
        </div>

        <div class="tools" id="tools">

            <div class="section-title">
                <span class="section-title-icon">◈</span>
                Réglages de la caméra
            </div>

            <div class="tool zoom-row">
                <label for="zoom">Zoom</label>

                <input id="zoom"
                       type="range"
                       min="1"
                       max="4"
                       step="0.1"
                       value="1">

                <span id="zoomValue" class="value">1,0×</span>
            </div>

            <div class="tool">
                <label for="resolution">Résolution</label>

                <select id="resolution">
                    <option value="640x480">
                        Équilibrée · 640 × 480
                    </option>

                    <option value="1280x720" selected>
                        HD · 1280 × 720
                    </option>

                    <option value="1920x1080">
                        Full HD · 1920 × 1080
                    </option>
                </select>
            </div>

            <div class="tool">
                <label for="rate">Fréquence</label>

                <select id="rate">
                    <option value="10">10 images/s · Économie</option>
                    <option value="15" selected>15 images/s · Standard</option>
                    <option value="24">24 images/s · Fluide</option>
                    <option value="30">30 images/s · Maximum</option>
                </select>
            </div>

            <div class="section-title">
                <span class="section-title-icon">⌘</span>
                Commandes
            </div>

            <div class="actions">
                <button id="switchCamera"
                        class="action"
                        type="button">
                    ↻ Caméra
                </button>

                <button id="torch"
                        class="action"
                        type="button"
                        disabled>
                    ⚡ Flash
                </button>

                <button id="capture"
                        class="action action-primary"
                        type="button">
                    ◎ Capture
                </button>

                <button id="quit"
                        class="action action-exit"
                        type="button">
                    ✕ Quitter la caméra
                </button>
            </div>

            <div id="capnote" class="capnote">
                Les réglages disponibles dépendent du téléphone
                et de son navigateur.
            </div>
        </div>

        <div id="finished" class="finished">
            <div class="finished-icon">✓</div>

            <h2>Session terminée</h2>

            <p>
                La transmission vidéo est arrêtée.
                La caméra de votre téléphone a été libérée.
                Vous pouvez maintenant fermer cette page.
            </p>

            <button id="finishButton"
                    class="finish-button"
                    type="button">
                Fermer cette page
            </button>
        </div>

    </section>

    <footer class="footer">
        <strong>VISION LAB</strong>
        <span> · Transmission vidéo distante</span>
    </footer>

</main>

<script>
(() => {
    "use strict";

    const video = document.getElementById("preview");
    const state = document.getElementById("state");
    const detail = document.getElementById("detail");
    const dot = document.getElementById("dot");
    const previewDot = document.getElementById("previewDot");
    const previewBadge = document.getElementById("previewBadge");

    const zoomInput = document.getElementById("zoom");
    const zoomValue = document.getElementById("zoomValue");
    const resolution = document.getElementById("resolution");
    const rate = document.getElementById("rate");

    const switchButton = document.getElementById("switchCamera");
    const torchButton = document.getElementById("torch");
    const captureButton = document.getElementById("capture");
    const quitButton = document.getElementById("quit");
    const finishButton = document.getElementById("finishButton");

    function notifyVisionLabSessionStopped() {
        try {
            const payload = new Blob([], { type: "text/plain" });
            if (navigator.sendBeacon) {
                navigator.sendBeacon("/stop", payload);
            } else {
                fetch("/stop", {
                    method: "POST",
                    headers: {
                        "ngrok-skip-browser-warning": "1"
                    },
                    body: payload,
                    keepalive: true,
                    cache: "no-store"
                }).catch(() => {});
            }
        } catch (_) {
            // La caméra locale doit tout de même être libérée.
        }
    }

    const capnote = document.getElementById("capnote");
    const tools = document.getElementById("tools");
    const finished = document.getElementById("finished");
    const previewWrap = document.querySelector(".preview-wrap");
    const stateBox = document.querySelector(".state-box");

    let stream = null;
    let track = null;

    let stopped = false;
    let sending = false;
    let openingCamera = false;
    let failures = 0;

    let facing = "environment";
    let zoom = 1;
    let hardwareZoom = false;
    let torchOn = false;
    let targetFps = 15;
    let jpegQuality = 0.78;

    let cameraGeneration = 0;
    let lastFrameTime = 0;

    const startedAt = Date.now();

    const sleep = ms =>
        new Promise(resolve => setTimeout(resolve, ms));

    const elapsed = () =>
        Math.max(0, Math.floor((Date.now() - startedAt) / 1000));

    function show(message, ok = false, extra = "") {
        state.textContent = message;

        dot.classList.toggle("live", ok);
        previewDot.classList.toggle("live", ok);

        previewBadge.textContent = ok
            ? "TRANSMISSION ACTIVE"
            : "CONNEXION";

        detail.textContent = extra || (
            "Session active · " + elapsed() + " s."
        );
    }

    function currentTrack() {
        if (!stream || !stream.getVideoTracks) {
            return null;
        }

        return stream.getVideoTracks()[0] || null;
    }

    function stopStream(target) {
        if (!target) {
            return;
        }

        try {
            target.getTracks().forEach(mediaTrack => {
                try {
                    mediaTrack.stop();
                } catch (_) {
                    // La piste peut déjà être arrêtée.
                }
            });
        } catch (_) {
            // Nettoyage défensif.
        }
    }

    function updateZoomLabel() {
        zoomValue.textContent =
            zoom.toFixed(1).replace(".", ",") + "×";

        video.style.transform = hardwareZoom
            ? "none"
            : "scale(" + zoom + ")";
    }

    function capabilities() {
        track = currentTrack();

        if (!track) {
            return;
        }

        let caps = {};

        try {
            caps = track.getCapabilities
                ? track.getCapabilities()
                : {};
        } catch (_) {
            caps = {};
        }

        hardwareZoom = Boolean(
            caps.zoom &&
            Number.isFinite(caps.zoom.max)
        );

        if (caps.zoom) {
            zoomInput.min = String(
                Math.max(1, caps.zoom.min || 1)
            );

            zoomInput.max = String(
                Math.min(4, caps.zoom.max || 4)
            );

            zoom = Number(zoomInput.min);
            zoomInput.value = String(zoom);

        } else {
            zoom = 1;
            zoomInput.min = "1";
            zoomInput.max = "4";
            zoomInput.value = "1";
        }

        const hasTorch = Boolean(caps.torch);

        torchButton.disabled = !hasTorch;

        torchButton.textContent = hasTorch
            ? "⚡ Flash désactivé"
            : "⚡ Flash indisponible";

        const supported = Object.keys(caps).filter(key =>
            [
                "zoom",
                "torch",
                "focusMode",
                "exposureMode",
                "whiteBalanceMode"
            ].includes(key)
        );

        capnote.textContent =
            "Commandes matérielles : " +
            (
                supported.length
                    ? supported.join(", ")
                    : "aucune commande avancée détectée"
            ) +
            ". Zoom " +
            (hardwareZoom ? "matériel" : "numérique") +
            ".";

        updateZoomLabel();
    }

    async function applyZoom(value) {
        if (stopped) {
            return;
        }

        zoom = Number(value);
        updateZoomLabel();

        if (hardwareZoom && track) {
            try {
                await track.applyConstraints({
                    advanced: [{ zoom: zoom }]
                });

            } catch (_) {
                hardwareZoom = false;

                capnote.textContent =
                    "Zoom matériel non accepté ; zoom numérique utilisé.";

                video.style.transform = "scale(" + zoom + ")";
            }
        }
    }

    async function openCamera() {
        if (stopped) {
            throw new Error("La session caméra est terminée.");
        }

        if (openingCamera) {
            throw new Error("Un changement de caméra est déjà en cours.");
        }

        if (
            !navigator.mediaDevices ||
            !navigator.mediaDevices.getUserMedia
        ) {
            throw new Error(
                "Le navigateur exige HTTPS pour accéder à la caméra."
            );
        }

        openingCamera = true;

        const generation = ++cameraGeneration;
        const previousStream = stream;

        stream = null;
        track = null;

        stopStream(previousStream);

        try {
            const wanted = resolution.value
                .split("x")
                .map(Number);

            const constraints = {
                audio: false,
                video: {
                    facingMode: { ideal: facing },
                    width: { ideal: wanted[0] },
                    height: { ideal: wanted[1] },
                    frameRate: {
                        ideal: targetFps,
                        max: 30
                    }
                }
            };

            const next = await navigator.mediaDevices.getUserMedia(
                constraints
            );

            if (stopped || generation !== cameraGeneration) {
                stopStream(next);
                throw new Error("Changement de caméra annulé.");
            }

            stream = next;
            video.srcObject = next;

            await new Promise((resolve, reject) => {
                if (
                    video.readyState >= 2 &&
                    video.videoWidth
                ) {
                    resolve();
                    return;
                }

                const timer = setTimeout(() => {
                    reject(
                        new Error(
                            "Aucune image reçue après 12 secondes."
                        )
                    );
                }, 12000);

                video.onloadedmetadata = () => {
                    video.play()
                        .then(() => {
                            clearTimeout(timer);
                            resolve();
                        })
                        .catch(error => {
                            clearTimeout(timer);
                            reject(error);
                        });
                };

                video.onerror = () => {
                    clearTimeout(timer);
                    reject(
                        new Error("Lecture du flux caméra impossible.")
                    );
                };
            });

            if (stopped || generation !== cameraGeneration) {
                throw new Error("Session caméra interrompue.");
            }

            if (video.paused) {
                await video.play();
            }

            capabilities();

        } catch (error) {
            if (generation === cameraGeneration) {
                stopStream(stream);
                stream = null;
                track = null;
                video.srcObject = null;
            }

            throw error;

        } finally {
            openingCamera = false;
        }
    }

    function stopCameraSession() {
        if (stopped) {
            return;
        }

        stopped = true;
        cameraGeneration++;

        torchOn = false;

        const activeStream = stream;

        stream = null;
        track = null;

        stopStream(activeStream);

        try {
            video.pause();
            video.srcObject = null;
        } catch (_) {
            // Nettoyage défensif.
        }

        sending = false;

        switchButton.disabled = true;
        torchButton.disabled = true;
        captureButton.disabled = true;
        quitButton.disabled = true;

        zoomInput.disabled = true;
        resolution.disabled = true;
        rate.disabled = true;

        tools.style.display = "none";
        previewWrap.style.display = "none";
        stateBox.style.display = "none";

        finished.style.display = "block";

        show(
            "Session terminée",
            false,
            "La caméra et la transmission ont été arrêtées."
        );

        previewBadge.textContent = "SESSION TERMINÉE";

        window.dispatchEvent(
            new CustomEvent("visionlab:camera-stopped")
        );
    }

    async function start() {
        try {
            show(
                "Demande d'autorisation caméra…",
                false,
                "Autorisez l'accès à la caméra dans votre navigateur."
            );

            await openCamera();

            if (stopped) {
                return;
            }

            show(
                "Caméra prête · connexion à Vision Lab…",
                true,
                video.videoWidth + " × " +
                video.videoHeight +
                " · " + elapsed() + " s."
            );

            await transmitLoop();

        } catch (error) {
            if (stopped) {
                return;
            }

            let message = error && error.message
                ? error.message
                : "Vérifiez les autorisations du navigateur.";

            if (error && error.name === "NotAllowedError") {
                message =
                    "Autorisation refusée. Autorisez la caméra puis rechargez cette page.";
            }

            if (error && error.name === "NotReadableError") {
                message =
                    "La caméra est déjà utilisée par une autre application.";
            }

            if (error && error.name === "NotFoundError") {
                message =
                    "Aucune caméra compatible détectée.";
            }

            show("Démarrage impossible", false, message);
        }
    }

    async function transmitLoop() {
        if (sending || stopped) {
            return;
        }

        sending = true;

        const canvas = document.createElement("canvas");
        const ctx = canvas.getContext(
            "2d",
            { alpha: false }
        );

        while (!stopped) {
            const started = performance.now();

            if (
                video.readyState < 2 ||
                !video.videoWidth ||
                !stream
            ) {
                await sleep(100);
                continue;
            }

            try {
                const width = video.videoWidth;
                const height = video.videoHeight;

                const cropWidth = width / zoom;
                const cropHeight = height / zoom;

                const sx = (width - cropWidth) / 2;
                const sy = (height - cropHeight) / 2;

                canvas.width = Math.round(cropWidth);
                canvas.height = Math.round(cropHeight);

                ctx.drawImage(
                    video,
                    sx,
                    sy,
                    cropWidth,
                    cropHeight,
                    0,
                    0,
                    canvas.width,
                    canvas.height
                );

                const blob = await new Promise(resolve => {
                    canvas.toBlob(
                        resolve,
                        "image/jpeg",
                        jpegQuality
                    );
                });

                if (stopped) {
                    break;
                }

                if (!blob) {
                    throw new Error("Capture image impossible.");
                }

                const response = await fetch("/frame", {
                    method: "POST",
                    headers: {
                        "ngrok-skip-browser-warning": "1"
                    },
                    body: blob,
                    cache: "no-store"
                });

                if (!response.ok) {
                    throw new Error(
                        "Serveur Vision Lab : " + response.status
                    );
                }

                failures = 0;
                lastFrameTime = Date.now();

                show(
                    "Connectée · transmission en direct",
                    true,
                    canvas.width + " × " +
                    canvas.height +
                    " · cible " + targetFps +
                    " images/s · " + elapsed() + " s."
                );

            } catch (error) {
                if (stopped) {
                    break;
                }

                failures++;

                show(
                    "Reconnexion à Vision Lab…",
                    false,
                    error.message || "Vérification de la connexion."
                );

                await sleep(
                    Math.min(3000, 300 + failures * 250)
                );
            }

            const delay = Math.max(
                0,
                1000 / targetFps -
                (performance.now() - started)
            );

            if (delay) {
                await sleep(delay);
            }
        }

        sending = false;
    }

    zoomInput.addEventListener("input", event => {
        applyZoom(event.target.value);
    });

    resolution.addEventListener("change", async () => {
        if (stopped) {
            return;
        }

        try {
            show(
                "Modification de la résolution…",
                false,
                "Réinitialisation du flux vidéo."
            );

            await openCamera();

            show(
                "Résolution modifiée",
                true,
                video.videoWidth + " × " + video.videoHeight
            );

        } catch (error) {
            if (!stopped) {
                show(
                    "Réglage non disponible",
                    false,
                    error.message
                );
            }
        }
    });

    rate.addEventListener("change", () => {
        targetFps = Number(rate.value);
    });

    switchButton.addEventListener("click", async () => {
        if (stopped) {
            return;
        }

        const previousFacing = facing;

        facing = facing === "environment"
            ? "user"
            : "environment";

        try {
            show(
                "Changement de caméra…",
                false,
                "Recherche de l'objectif demandé."
            );

            await openCamera();

            show(
                "Objectif changé",
                true,
                facing === "environment"
                    ? "Caméra arrière"
                    : "Caméra avant"
            );

        } catch (error) {
            facing = previousFacing;

            if (!stopped) {
                show(
                    "Changement impossible",
                    false,
                    error.message
                );
            }
        }
    });

    torchButton.addEventListener("click", async () => {
        if (!track || stopped) {
            return;
        }

        const nextTorchState = !torchOn;

        try {
            await track.applyConstraints({
                advanced: [{ torch: nextTorchState }]
            });

            torchOn = nextTorchState;

            torchButton.textContent = torchOn
                ? "⚡ Flash activé"
                : "⚡ Flash désactivé";

        } catch (_) {
            torchOn = false;

            show(
                "Flash indisponible",
                false,
                "Ce téléphone ou navigateur ne permet pas de commander le flash."
            );
        }
    });

    captureButton.addEventListener("click", () => {
        if (
            stopped ||
            !video.videoWidth ||
            !video.videoHeight
        ) {
            return;
        }

        const canvas = document.createElement("canvas");
        const context = canvas.getContext("2d");

        const cropZoom = hardwareZoom ? 1 : zoom;

        const width = video.videoWidth / cropZoom;
        const height = video.videoHeight / cropZoom;

        canvas.width = Math.round(width);
        canvas.height = Math.round(height);

        context.drawImage(
            video,
            (video.videoWidth - width) / 2,
            (video.videoHeight - height) / 2,
            width,
            height,
            0,
            0,
            canvas.width,
            canvas.height
        );

        canvas.toBlob(blob => {
            if (!blob || stopped) {
                return;
            }

            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");

            link.href = url;
            link.download =
                "VisionLab_" +
                new Date().toISOString().replace(/[:.]/g, "-") +
                ".jpg";

            link.click();

            setTimeout(() => URL.revokeObjectURL(url), 1000);

        }, "image/jpeg", 0.95);
    });

    quitButton.addEventListener("click", () => {
        if (
            !window.confirm(
                "Voulez-vous arrêter la caméra et quitter la session ?"
            )
        ) {
            return;
        }

        // Informe le poste Vision Lab avant de libérer la caméra du téléphone.
        notifyVisionLabSessionStopped();
        stopCameraSession();
    });

    finishButton.addEventListener("click", () => {
        window.close();

        // Les navigateurs interdisent souvent la fermeture
        // d'un onglet qui n'a pas été ouvert par script.
        finishButton.textContent = "Vous pouvez fermer cet onglet";
    });

    document.addEventListener("visibilitychange", () => {
        if (
            !stopped &&
            !document.hidden &&
            stream &&
            video.paused
        ) {
            video.play().catch(() => {});
        }
    });

    window.addEventListener("pagehide", () => {
        if (!stopped) {
            notifyVisionLabSessionStopped();
            stopCameraSession();
        }
    });

    window.addEventListener("beforeunload", () => {
        stopped = true;
        cameraGeneration++;
        stopStream(stream);
        stream = null;
        track = null;
    });

    start();
})();
</script>
</body>
</html>'''

        return web.Response(
            text=html,
            content_type="text/html",
            charset="utf-8",
            headers={"Cache-Control": "no-store"},
        )

    async def handle_logo(self, request):
        logo_path = self._get_logo_path()

        if not logo_path:
            raise web.HTTPNotFound(
                text="Logo Vision Lab introuvable"
            )

        return web.FileResponse(
            path=str(logo_path),
            headers={"Cache-Control": "public, max-age=3600"},
        )

    async def handle_status(self, request):
        with self._state_lock:
            payload = {
                "running": bool(self.is_running),
                "frames_received": int(self.frames_received),
                "last_frame_time": float(self.last_frame_time),
            }

        return web.json_response(
            payload,
            headers={"Cache-Control": "no-store"},
        )

    async def handle_stop(self, request):
        """Reçoit la fin explicite de session demandée depuis le téléphone."""
        self._stop_requested.set()
        return web.json_response(
            {"stopped": True},
            headers={"Cache-Control": "no-store"},
        )

    def consume_stop_request(self) -> bool:
        """Consomme une demande d'arrêt distante une seule fois."""
        if self._stop_requested.is_set():
            self._stop_requested.clear()
            return True
        return False

    async def handle_frame(self, request):
        if not self.is_running:
            return web.Response(
                status=503,
                text="Serveur caméra arrêté",
            )

        data = np.frombuffer(
            await request.read(),
            dtype=np.uint8,
        )

        frame = (
            cv2.imdecode(data, cv2.IMREAD_COLOR)
            if data.size
            else None
        )

        if frame is None:
            return web.Response(
                status=400,
                text="JPEG invalide",
            )

        # On conserve les images les plus récentes :
        # aucun retard ne doit s'accumuler dans la file.
        while self.frame_queue.full():
            try:
                self.frame_queue.get_nowait()
            except queue.Empty:
                break

        try:
            self.frame_queue.put_nowait(frame)
        except queue.Full:
            pass

        with self._state_lock:
            self.latest_frame = frame
            self.frames_received += 1
            self.last_frame_time = time.time()

        return web.Response(status=204)

    def _ssl_context(self):
        folder = os.path.join(
            os.environ.get(
                "LOCALAPPDATA",
                os.path.expanduser("~"),
            ),
            "Vision Lab",
            "cert",
        )

        os.makedirs(folder, exist_ok=True)

        cert_path = os.path.join(folder, "cert.pem")
        key_path = os.path.join(folder, "key.pem")

        key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048,
        )

        name = x509.Name([
            x509.NameAttribute(
                NameOID.COMMON_NAME,
                "Vision Lab",
            )
        ])

        now = datetime.datetime.now(datetime.timezone.utc)

        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(
                now - datetime.timedelta(days=1)
            )
            .not_valid_after(
                now + datetime.timedelta(days=365)
            )
            .add_extension(
                x509.SubjectAlternativeName([
                    x509.IPAddress(
                        ipaddress.ip_address(self._get_local_ip())
                    )
                ]),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )

        with open(cert_path, "wb") as handle:
            handle.write(
                cert.public_bytes(serialization.Encoding.PEM)
            )

        with open(key_path, "wb") as handle:
            handle.write(
                key.private_bytes(
                    serialization.Encoding.PEM,
                    serialization.PrivateFormat.PKCS8,
                    serialization.NoEncryption(),
                )
            )

        context = ssl.SSLContext(
            ssl.PROTOCOL_TLS_SERVER
        )

        context.load_cert_chain(
            cert_path,
            key_path,
        )

        return context

    def stop(self):
        if not self.thread:
            self.is_running = False
            return

        self.is_running = False

        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(
                self.loop.stop
            )

        if self.thread and self.thread.is_alive():
            self.thread.join(timeout=4)

        self.thread = None
        self.loop = None
        self.runner = None

        self._ready.clear()

        print("Vision Lab : serveur caméra arrêté")

    def get_frame(self):
        try:
            return self.frame_queue.get_nowait()

        except queue.Empty:
            with self._state_lock:
                return (
                    self.latest_frame.copy()
                    if self.latest_frame is not None
                    else None
                )
