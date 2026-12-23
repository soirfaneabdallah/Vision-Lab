# fishid/core/remote_camera.py
"""Serveur de caméra distante pour Vision Lab.

Le téléphone ouvre la page HTTPS, autorise la caméra et envoie automatiquement
les images JPEG. Le poste Vision Lab détecte la première image via /status.
"""

import asyncio
import datetime
import ipaddress
import json
import os
import queue
import socket
import ssl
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
        # Logo livré dans fishid/assets/vision_lab_logo.png.
        package_dir = Path(__file__).resolve().parent.parent
        candidates = [
            package_dir / "assets" / "vision_lab_logo.png",
            Path(getattr(__import__("sys"), "_MEIPASS", "")) / "fishid" / "assets" / "vision_lab_logo.png",
            Path(getattr(__import__("sys"), "_MEIPASS", "")) / "assets" / "vision_lab_logo.png",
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
        self.start_error = None
        self.https_available = False
        # Une nouvelle session doit repartir à zéro : sinon le dialogue QR
        # pourrait croire qu'un ancien frame correspond au nouveau téléphone.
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
            self.start_error = self.start_error or "Délai dépassé au démarrage du serveur caméra."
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
        self.runner = web.AppRunner(app, access_log=None)
        try:
            self.loop.run_until_complete(self.runner.setup())
            http_site = web.TCPSite(self.runner, self.host, self.port)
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
                # Le tunnel HTTPS public peut toujours relayer vers le port HTTP.
                print(f"Vision Lab : HTTPS local indisponible : {exc}")
            self.is_running = True
            self._ready.set()
            print(f"Vision Lab caméra : http://{self._get_local_ip()}:{self.port}")
            self.loop.run_forever()
        except Exception as exc:
            self.start_error = str(exc)
            self.is_running = False
            self._ready.set()
            print(f"Vision Lab — erreur serveur caméra : {exc}")
        finally:
            self.is_running = False
            try:
                if self.runner:
                    self.loop.run_until_complete(self.runner.cleanup())
            except Exception:
                pass
            try:
                self.loop.close()
            except Exception:
                pass
            self._stopped.set()

    async def handle_index(self, request):
        html = r'''<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#071426">
<title>Vision Lab — Caméra distante</title>
<style>
:root{color-scheme:dark;font-family:Inter,system-ui,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
*{box-sizing:border-box}body{margin:0;min-height:100vh;min-height:100dvh;background:radial-gradient(circle at 50% -10%,#17436c 0,#0a1d35 42%,#050d19 100%);color:#eef6ff;display:flex;justify-content:center;align-items:center;padding:24px}
main{width:min(100%,440px);text-align:center}.brand{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:8px;margin:4px 0 26px}.brand-name{font-size:27px;font-weight:760;letter-spacing:.2px;text-align:center}.brand img{width:92px;height:92px;object-fit:contain;border-radius:21px;box-shadow:0 8px 30px #0006}.brand-sub{font-size:12px;color:#9bb8d5;margin-top:0;text-align:center;letter-spacing:1.4px;text-transform:uppercase}
.panel{background:#0e2035cc;border:1px solid #29435f;border-radius:24px;padding:22px;box-shadow:0 22px 70px #0005}.heading{font-size:19px;font-weight:650;margin:2px 0 8px}.hint{font-size:14px;color:#a9bfd5;line-height:1.55;margin:0 0 18px}.preview{width:100%;aspect-ratio:4/3;object-fit:cover;background:#020812;border-radius:16px;display:block}.state{display:flex;align-items:center;justify-content:center;gap:9px;margin:17px 0 5px;font-size:14px;color:#c4d7e9}.dot{width:9px;height:9px;border-radius:50%;background:#f0b44d;box-shadow:0 0 12px #f0b44d}.dot.live{background:#39d69a;box-shadow:0 0 12px #39d69a}.detail{font-size:12px;color:#7895af;line-height:1.5;margin-top:10px}.countdown{font-size:42px;font-weight:800;letter-spacing:2px;font-variant-numeric:tabular-nums;margin:13px 0 2px;color:#f5c66b}.countdown-label{font-size:11px;color:#9bb8d5;text-transform:uppercase;letter-spacing:1.2px}.countdown.done{color:#39d69a}.footer{font-size:11px;color:#68839e;margin-top:18px}
</style></head>
<body><main>
<div class="brand"><div class="brand-name">Vision Lab</div><img src="/logo.png" alt="Logo Vision Lab"><div class="brand-sub">Caméra distante</div></div>
<section class="panel"><div class="heading">Connexion à votre poste</div><p class="hint">Autorisez l’accès à la caméra. La transmission vers Vision Lab démarrera automatiquement.</p>
<video id="preview" class="preview" autoplay muted playsinline></video>
<div class="state"><span id="dot" class="dot"></span><span id="state">Initialisation de la caméra…</span></div>
<div id="countdown" class="countdown" aria-live="polite">01:00</div><div id="countdownLabel" class="countdown-label">Temps d’attente indicatif</div>
<div id="detail" class="detail">Gardez cette page ouverte pendant l’utilisation.</div></section>
<div class="footer">Transmission sécurisée · Vision Lab</div></main>
<script>
(() => {
 const video=document.getElementById('preview');
 const state=document.getElementById('state');
 const detail=document.getElementById('detail');
 const dot=document.getElementById('dot');
 const countdown=document.getElementById('countdown');
 const countdownLabel=document.getElementById('countdownLabel');
 const WAIT_SECONDS=60;
 let stream=null, stopped=false, sending=false, failures=0, firstFrameSent=false;
 const startedAt=Date.now();
 const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 const elapsed=()=>Math.max(0,Math.floor((Date.now()-startedAt)/1000));
 function updateCountdown(){
   if(firstFrameSent){countdown.textContent='00:00';countdown.classList.add('done');countdownLabel.textContent='Connexion réussie';return;}
   const remaining=Math.max(0,WAIT_SECONDS-elapsed());
   countdown.textContent=String(Math.floor(remaining/60)).padStart(2,'0')+':'+String(remaining%60).padStart(2,'0');
   if(remaining===0){countdownLabel.textContent='Délai indicatif écoulé · connexion toujours en cours';}
 }
 updateCountdown();
 const countdownTimer=setInterval(()=>{if(!stopped)updateCountdown();},250);
 function show(message,ok=false,extra=''){
   state.textContent=message;
   dot.classList.toggle('live',ok);
   detail.textContent=extra||('Démarrage en cours · '+elapsed()+' s écoulées. Gardez cette page ouverte.');
 }
 const waitTimer=setInterval(()=>{
   if(!stopped && !sending && !stream){
     detail.textContent='Initialisation de la caméra · '+elapsed()+' s écoulées. Si une demande apparaît, autorisez la caméra.';
   }
 },1000);

 async function acquireCamera(){
   if(!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia){
     throw new Error('Ce navigateur exige une connexion HTTPS pour accéder à la caméra.');
   }
   show('Demande d’autorisation de la caméra…',false,
        'Le navigateur peut afficher une demande d’autorisation. Temps écoulé : '+elapsed()+' s.');
   const preferred={audio:false,video:{
     facingMode:{ideal:'environment'},
     width:{ideal:640},height:{ideal:480},frameRate:{ideal:15,max:20}
   }};
   try{
     return await navigator.mediaDevices.getUserMedia(preferred);
   }catch(firstError){
     if(firstError && (firstError.name==='OverconstrainedError'||firstError.name==='NotFoundError')){
       return await navigator.mediaDevices.getUserMedia({audio:false,video:true});
     }
     throw firstError;
   }
 }

 async function start(){
   try{
     show('Ouverture de la caméra…');
     stream=await acquireCamera();
     clearInterval(waitTimer);
     video.srcObject=stream;
     show('Initialisation de l’image…',true,'Caméra autorisée · préparation du premier aperçu.');
     await new Promise((resolve,reject)=>{
       if(video.readyState>=2 && video.videoWidth){resolve();return;}
       const timeout=setTimeout(()=>reject(new Error('La caméra est autorisée, mais aucune image n’arrive. Vérifiez que la caméra n’est pas utilisée par une autre application.')),12000);
       video.onloadedmetadata=()=>{
         video.play().then(()=>{clearTimeout(timeout);resolve();})
           .catch(err=>{clearTimeout(timeout);reject(err);});
       };
       video.onerror=()=>{clearTimeout(timeout);reject(new Error('Impossible de lire le flux de la caméra.'));};
     });
     if(video.paused) await video.play();
     show('Caméra prête · connexion à Vision Lab…',true,'Envoi automatique des images · '+elapsed()+' s depuis l’ouverture.');
     await transmitLoop();
   }catch(err){
     clearInterval(waitTimer);
     let message=err&&err.message?err.message:'Vérifiez les autorisations du navigateur.';
     if(err && err.name==='NotAllowedError') message='Autorisation refusée. Autorisez la caméra dans les paramètres du navigateur puis rechargez cette page.';
     if(err && err.name==='NotReadableError') message='La caméra est occupée par une autre application. Fermez cette application puis rechargez la page.';
     if(err && err.name==='NotFoundError') message='Aucune caméra compatible n’a été détectée sur ce téléphone.';
     show('Démarrage impossible',false,message);
   }
 }
 async function transmitLoop(){
   if(sending)return;
   sending=true;
   clearInterval(waitTimer);
   const canvas=document.createElement('canvas');
   const ctx=canvas.getContext('2d',{alpha:false});
   while(!stopped){
     if(video.readyState<2||!video.videoWidth){await sleep(200);continue;}
     try{
       canvas.width=video.videoWidth;canvas.height=video.videoHeight;
       ctx.drawImage(video,0,0,canvas.width,canvas.height);
       const blob=await new Promise(resolve=>canvas.toBlob(resolve,'image/jpeg',0.76));
       if(!blob)throw new Error('Capture image impossible');
       const response=await fetch('/frame',{method:'POST',body:blob,cache:'no-store'});
       if(!response.ok)throw new Error('Réponse serveur '+response.status);
       failures=0;
       if(!firstFrameSent){firstFrameSent=true;updateCountdown();}
       show('Connectée · transmission en direct',true,
            canvas.width+' × '+canvas.height+' · caméra active depuis '+elapsed()+' s.');
       await sleep(80);
     }catch(err){
       failures++;
       show('Reconnexion à Vision Lab…',false,err.message||'Vérification de la connexion');
       await sleep(Math.min(3000,300+failures*250));
     }
   }
 }
 window.addEventListener('pagehide',()=>{
   stopped=true;clearInterval(waitTimer);clearInterval(countdownTimer);
   if(stream)stream.getTracks().forEach(track=>track.stop());
 });
 start();
})();
</script></body></html>'''
        return web.Response(text=html, content_type="text/html", charset="utf-8", headers={"Cache-Control": "no-store"})

    async def handle_logo(self, request):
        logo_path = self._get_logo_path()
        if not logo_path:
            raise web.HTTPNotFound(text="Logo Vision Lab introuvable")
        return web.FileResponse(path=str(logo_path), headers={"Cache-Control": "public, max-age=3600"})

    async def handle_status(self, request):
        with self._state_lock:
            payload = {
                "running": bool(self.is_running),
                "frames_received": int(self.frames_received),
                "last_frame_time": float(self.last_frame_time),
            }
        return web.json_response(payload, headers={"Cache-Control": "no-store"})

    async def handle_frame(self, request):
        data = np.frombuffer(await request.read(), dtype=np.uint8)
        frame = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
        if frame is None:
            return web.Response(status=400, text="JPEG invalide")
        # On conserve les images les plus récentes : pas de retard qui s'accumule.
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
            os.environ.get("LOCALAPPDATA", os.path.expanduser("~")),
            "Vision Lab", "cert",
        )
        os.makedirs(folder, exist_ok=True)
        cert_path = os.path.join(folder, "cert.pem")
        key_path = os.path.join(folder, "key.pem")
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Vision Lab")])
        now = datetime.datetime.now(datetime.timezone.utc)
        cert = (
            x509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=365))
            .add_extension(
                x509.SubjectAlternativeName([
                    x509.IPAddress(ipaddress.ip_address(self._get_local_ip()))
                ]),
                critical=False,
            )
            .sign(key, hashes.SHA256())
        )
        with open(cert_path, "wb") as handle:
            handle.write(cert.public_bytes(serialization.Encoding.PEM))
        with open(key_path, "wb") as handle:
            handle.write(key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption(),
            ))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert_path, key_path)
        return context

    def stop(self):
        if not self.thread:
            self.is_running = False
            return
        self.is_running = False
        if self.loop and self.loop.is_running():
            self.loop.call_soon_threadsafe(self.loop.stop)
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
                return self.latest_frame.copy() if self.latest_frame is not None else None
