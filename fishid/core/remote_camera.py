# core/remote_camera.py
import asyncio
import datetime
import ipaddress
import os
import ssl
import threading
import queue
import socket
import numpy as np
import cv2
from aiohttp import web
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID


class RemoteCameraServer:
    def __init__(self, host="0.0.0.0", port=5001, https_port=5443):
        self.https_port = https_port
        self.host = host
        self.port = port
        self.frame_queue = queue.Queue(maxsize=10)
        self.latest_frame = None
        self.is_running = False
        self.thread = None
        self.loop = None
        self.runner = None

    def _get_local_ip(self):
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(('10.254.254.254', 1))
            ip = s.getsockname()[0]
        except:
            ip = '127.0.0.1'
        finally:
            s.close()
        return ip

    def start(self):
        if self.is_running:
            self.stop()
            # Laisser le temps au port de se libérer
            import time
            time.sleep(0.5)
        self.is_running = True
        self.thread = threading.Thread(target=self._run_server, daemon=True)
        self.thread.start()

    def _run_server(self):
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        app = web.Application(client_max_size=8 * 1024 ** 2)
        app.router.add_get("/", self.handle_index)
        app.router.add_post("/frame", self.handle_frame)
        self.runner = web.AppRunner(app)
        self.loop.run_until_complete(self.runner.setup())
        site = web.TCPSite(self.runner, self.host, self.port)
        try:
            self.loop.run_until_complete(site.start())
            # HTTPS pour le Wi-Fi local : les navigateurs refusent la caméra en HTTP.
            try:
                secure = web.TCPSite(self.runner, self.host, self.https_port,
                                     ssl_context=self._ssl_context())
                self.loop.run_until_complete(secure.start())
            except (OSError, ValueError) as error:
                # Le tunnel ngrok reste utilisable même si le HTTPS local échoue.
                print(f"HTTPS local indisponible : {error}")
            print(f"📱 Téléphone (même Wi-Fi) : https://{self._get_local_ip()}:{self.https_port}")
            self.loop.run_forever()
        except Exception as e:
            print(f"❌ Erreur serveur : {e}")
            self.is_running = False
        finally:
            # Ferme réellement les sockets pour pouvoir redémarrer sur les mêmes ports.
            self.loop.run_until_complete(self.runner.cleanup())
            self.loop.close()

    async def handle_index(self, request):
        html = """
        <!DOCTYPE html>
        <html>
        <head><meta name="viewport" content="width=device-width,initial-scale=1">
        <title>FishID Camera</title>
        <style>body{margin:0;display:flex;justify-content:center;align-items:center;min-height:100vh;background:#000;}
        video{max-width:100%;max-height:100vh;display:none;}</style>
        </head>
        <body>
        <p id="etat">Démarrage de la caméra…</p>
        <video id="video" autoplay muted playsinline style="width:100%"></video>
        <script>
        const video = document.getElementById('video');
        const etat = document.getElementById('etat');
        const canvas = document.createElement('canvas');
        async function send() {
          canvas.width = video.videoWidth; canvas.height = video.videoHeight;
          canvas.getContext('2d').drawImage(video, 0, 0);
          const blob = await new Promise(done => canvas.toBlob(done, 'image/jpeg', 0.8));
          try {
            const reply = await fetch('/frame', {method: 'POST', body: blob});
            etat.textContent = reply.ok ? 'Envoi en cours' : 'Image refusée';
          } catch (error) { etat.textContent = 'Connexion perdue, nouvel essai…'; }
          setTimeout(send, 60);
        }
        async function startCamera() {
          if (!navigator.mediaDevices) throw new Error('Ouvrez l’adresse en https://');
          video.srcObject = await navigator.mediaDevices.getUserMedia(
            {video: {facingMode: 'environment', width: {ideal: 1280}}, audio: false});
          await video.play();
          send();
        }
        startCamera().catch(error => { etat.textContent = error.message; });
        </script>
        </body>
        </html>
        """
        return web.Response(text=html, content_type='text/html')

    async def handle_frame(self, request):
        """Reçoit une image JPEG envoyée par le téléphone."""
        data = np.frombuffer(await request.read(), np.uint8)
        frame = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
        if frame is None:
            return web.Response(status=400)
        if self.frame_queue.full():
            try:
                self.frame_queue.get_nowait()
            except queue.Empty:
                pass
        self.frame_queue.put_nowait(frame)
        self.latest_frame = frame
        return web.Response(status=204)

    def _ssl_context(self) -> ssl.SSLContext:
        """Crée un certificat auto-signé pour l'adresse locale actuelle."""
        folder = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "Vision Lab", "cert")
        os.makedirs(folder, exist_ok=True)
        cert_path, key_path = os.path.join(folder, "cert.pem"), os.path.join(folder, "key.pem")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Vision Lab")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                .public_key(key.public_key()).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1))
                .not_valid_after(now + datetime.timedelta(days=365))
                .add_extension(x509.SubjectAlternativeName(
                    [x509.IPAddress(ipaddress.ip_address(self._get_local_ip()))]), critical=False)
                .sign(key, hashes.SHA256()))
        with open(cert_path, "wb") as handle:
            handle.write(cert.public_bytes(serialization.Encoding.PEM))
        with open(key_path, "wb") as handle:
            handle.write(key.private_bytes(serialization.Encoding.PEM,
                                           serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert_path, key_path)
        return context

    def stop(self):
        if not self.is_running:
            return
        self.is_running = False
        if self.loop and self.runner:
            self.loop.call_soon_threadsafe(self.loop.stop)
            if self.thread:
                self.thread.join(timeout=3)
        self.loop = None
        self.runner = None
        self.thread = None
        print("📱 Serveur caméra arrêté")

    def get_frame(self):
        try:
            return self.frame_queue.get_nowait()
        except queue.Empty:
            return self.latest_frame