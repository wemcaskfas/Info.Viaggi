"""Info.Viaggi. Avvio: python bus_app.py (nessuna libreria da installare)."""
import csv
import io
import json
import re
from datetime import datetime
import os
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
import hashlib
import shutil
import tempfile
import zipfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONTATTO = "emanuelepera@gmail.com"  # richiesto da Transitous
PORTA = int(os.environ.get("PORT", "8765"))
AMBIENTE_HOSTING = bool(os.environ.get("RENDER") or os.environ.get("PORT"))
API = "https://api.transitous.org"
PWA_MANIFEST = {
    "id": "/", "name": "Info.Viaggi", "short_name": "Info.Viaggi",
    "description": "Orari, percorsi e aggiornamenti dei trasporti pubblici",
    "start_url": "/", "scope": "/", "display": "standalone",
    "orientation": "any", "background_color": "#f3f5f9", "theme_color": "#10213f",
    "icons": [
        {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
        {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ],
}
PWA_WORKER = r'''const CACHE = "infoviaggi-shell-v1";
const SHELL = ["/", "/manifest.webmanifest", "/icon.png", "/icon-192.png", "/icon-512.png"];
self.addEventListener("install", event => {
  event.waitUntil(caches.open(CACHE).then(cache => cache.addAll(SHELL)));
  self.skipWaiting();
});
self.addEventListener("activate", event => {
  event.waitUntil(caches.keys().then(keys => Promise.all(keys.filter(key => key !== CACHE).map(key => caches.delete(key)))));
  self.clients.claim();
});
self.addEventListener("fetch", event => {
  const request = event.request, url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin || url.pathname.startsWith("/api/") || ["/bus", "/bus-info", "/treno", "/treni", "/reverse", "/italo-board", "/stato-vt"].includes(url.pathname)) return;
  if (request.mode === "navigate") {
    event.respondWith(fetch(request).then(response => {
      if (response.ok) caches.open(CACHE).then(cache => cache.put("/", response.clone()));
      return response;
    }).catch(() => caches.match("/")));
    return;
  }
  event.respondWith(caches.match(request).then(cached => cached || fetch(request).then(response => {
    if (response.ok) caches.open(CACHE).then(cache => cache.put(request, response.clone()));
    return response;
  })));
});'''

PERMESSI = {"/api/v1/geocode", "/api/v6/stoptimes", "/api/v6/plan", "/api/v6/trip"}

PAGINA = r"""<!doctype html><html lang="it"><meta charset="utf-8"><meta name="apple-mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-title" content="Info.Viaggi"><meta name="theme-color" content="#10213f"><link rel="manifest" href="/manifest.webmanifest"><link rel="icon" href="/icon.png" type="image/png"><link rel="apple-touch-icon" href="/icon.png"><meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover"><title>Info.Viaggi</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.css">
<style>
*{box-sizing:border-box}
body{margin:0;display:grid;grid-template-columns:400px 1fr;height:100vh;font:15px "Segoe UI",sans-serif;color:#14233b;background:#eef2f7}
aside{overflow:auto;padding:20px}
h1{margin:0 0 14px;font:700 28px Bahnschrift,sans-serif}
h2,h3{margin:14px 0 6px}
input{width:100%;padding:13px 16px;font:inherit;border:2px solid transparent;border-radius:14px;background:#fff;transition:border .2s}
input:focus{outline:0;border-color:#f2a900}
button,.compra{display:inline-block;font:inherit;padding:11px 16px;border:0;border-radius:12px;cursor:pointer;background:#14233b;color:#fff;text-decoration:none;margin:6px 6px 0 0;transition:transform .15s,background .2s}
button:hover,.compra:hover{transform:translateY(-1px);background:#24406b}
button:focus-visible,.compra:focus-visible{outline:3px solid #f2a900}
.compra,.compra:hover{background:#f2a900;color:#14233b}
.lista button{display:block;width:100%;text-align:left;background:#fff;color:#14233b;margin:4px 0}
.lista button:hover{background:#fff3d1}
.recenti{margin:12px 0 4px}
.recenti h3{margin:0 0 6px;font-size:13px;color:#5a6b85;font-weight:600;display:flex;justify-content:space-between;align-items:center}
.recenti h3 button{margin:0;padding:4px 8px;font-size:11px;background:#e9eef5;color:#5a6b85;border-radius:8px}
.recenti .rigaRecente{display:flex;align-items:stretch;gap:0;margin:4px 0;background:#fff;border-radius:12px;overflow:hidden}
.recenti .rigaRecente button.apriRecente{flex:1;margin:0;text-align:left;background:#fff;color:#14233b;border-radius:0;padding:10px 12px}
.recenti .rigaRecente button.apriRecente:hover{background:#fff3d1}
.recenti .rigaRecente button.apriRecente small{display:block;color:#5a6b85;font-size:11px;margin-top:2px}
.recenti .rigaRecente button.eliminaRecente{margin:0;padding:0 12px;background:#f4f7fb;color:#5a6b85;border-radius:0;font-size:16px}
.recenti .rigaRecente button.eliminaRecente:hover{background:#fde7e7;color:#a51e1e}
.recenti:empty,.recenti .vuoto{display:none}
.riga,.scheda{background:#fff;border-radius:14px;padding:12px;margin:8px 0}
.riga{display:flex;gap:10px;align-items:center}
.riga b{background:#f2a900;border-radius:8px;padding:3px 8px}
.riga em{margin-left:auto;font-style:normal;font-weight:600;white-space:nowrap}
#viaggio[hidden]{display:none}
#viaggio>div{margin-top:8px}
.schede{display:grid;grid-template-columns:1fr 1.4fr;gap:4px;background:#dbe3ee;padding:4px;border-radius:16px;margin-bottom:10px}
.schede button{margin:0;background:none;color:#14233b}.schede button.attiva,.schede button.attiva:hover{background:#14233b;color:#fff}
select,#quando{font:inherit;padding:10px;border:0;border-radius:12px;background:#fff;margin:8px 6px 0 0}
[hidden]{display:none!important}
.riga{border-left:8px solid #f2a900}.riga.treno{border-color:#1769d2}.riga.altro{border-color:#16875a}
.icona{font-size:28px}.testo{flex:1;min-width:0}.testo small{display:block;color:#5a6b85}
.riga em{text-align:right;font-size:20px}.riga em small{display:block;font-size:12px;font-weight:400}
.riga em.inPartenza{color:#14233b;background:#ffd21f;padding:3px 8px;border-radius:8px}
.riga em.inArrivo{color:#14233b;background:#ffc45b;padding:3px 8px;border-radius:8px}
.riga em.inRitardo{color:#fff;background:#b3261e;padding:3px 8px;border-radius:8px}
.riga em.datiStimati{color:#14233b;background:#ffd21f;padding:3px 8px;border-radius:8px}
.infoDatiLive{display:inline-flex;align-items:center;justify-content:center;min-width:20px;width:20px;height:20px;margin:0 0 0 5px;padding:0;border:0;border-radius:50%;background:#e8eef5;color:#14233b;font-size:12px;font-weight:800;vertical-align:middle}
.infoDatiLive[hidden]{display:none}
.datiLiveNota{display:block;color:#64748b;font-size:11px;margin-top:4px;line-height:1.35}
.datiLiveNota[hidden]{display:none}
body.dark .infoDatiLive{background:#2b3b59;color:#f2f6fc}
body.dark .datiLiveNota{color:#b8c6dd}
.testa{display:flex;justify-content:space-between;align-items:center;gap:10px}.testa span{text-align:right;font-weight:600}
.tratta{border-left:8px solid #f2a900;padding-left:12px;margin:12px 0}.tratta.treno{border-color:#1769d2}.tratta.altro{border-color:#16875a}
.tratta h3{font-size:23px;margin:0 0 4px}.tratta small{display:block;color:#5a6b85}.tratta li{margin:6px 0}.piedi{color:#5a6b85;font-size:13px}
.tratta{background:#f4f7fb;border-radius:0 12px 12px 0;padding:10px 12px}
.cambio{border-top:3px dashed #9aa9c0;margin:18px 0 8px;padding-top:8px;text-align:center;font-weight:600;color:#a15c00}
.titolo{font:700 25px Bahnschrift,sans-serif}.orario{font-size:34px;font-weight:700;margin:4px 0}
.prezzo{font-weight:600;margin:6px 0}.stato{display:inline-block;background:#14233b;color:#fff;border-radius:8px;padding:5px 10px;margin:8px 0 2px;font-weight:600}
.stato{font:600 14px "Segoe UI",sans-serif;background:#5a6b85;vertical-align:middle;margin:0 0 0 10px}
.stato.rosso,.stato.rossoScuro{background:#8b0000;color:#fff}.stato.ritardoGrave{background:#e57373;color:#4a0000}.stato.verde,.stato.anticipo{background:#1b7f3b;color:#fff}.stato.giallo,.stato.ritardo{background:#ffd21f;color:#14233b}
.reale{font-weight:600;margin-bottom:6px}
.prezzo:empty{display:none}
.fermataStorico{background:#fff;border-radius:10px;padding:8px 10px;margin:6px 0}.tardi{color:#a15c00;font-weight:600}.presto{color:#1b7f3b;font-weight:600}
.fermataStorico.anticipo{border-left:4px solid #0b5227}.fermataStorico.inOrario{border-left:4px solid #1b7f3b}
.badgeScarto{display:inline-block;font-size:11px;font-weight:700;padding:2px 8px;border-radius:8px;margin:2px 0 2px 8px;white-space:nowrap;vertical-align:middle}
.badgeScarto.inOrario{background:#1b7f3b;color:#fff}
.badgeScarto.ritardo{background:#ffd21f;color:#14233b}
.badgeScarto.anticipo{background:#0b5227;color:#fff}
.fermataStoricoTesta{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
.fermataStorico.inOrario{background:#eef8f1}
.fermataStorico.ritardo{border-left:4px solid #f2a900}
.bus{display:inline-block;white-space:nowrap;background:#f2a900;border:2px solid #14233b;border-radius:12px;padding:2px 7px;font-weight:700}
.riga.cliccabile,.titolo.cliccabile{cursor:pointer}
.riga.cliccabile:focus-visible,.titolo.cliccabile:focus-visible{outline:3px solid #f2a900;outline-offset:2px}
.previewOverlay{position:fixed;inset:0;z-index:2000;background:rgba(9,18,32,.58);display:flex;align-items:center;justify-content:center;padding:18px}
.previewBus{width:min(560px,100%);max-height:min(760px,88dvh);overflow:auto;background:#fff;border-radius:20px;box-shadow:0 24px 80px #0005;padding:22px;color:#14233b}
.previewTop{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;border-bottom:1px solid #e3e9f1;padding-bottom:16px}
.previewNome{font-size:22px;font-weight:800;line-height:1.2}
.previewLinea{font-size:13px;color:#64748b;margin-top:5px}
.previewStato{flex:0 0 auto;text-align:right;font-size:13px;font-weight:800;padding:8px 10px;border-radius:11px;background:#e8edf4;max-width:45%}
.previewStato.verde{background:#e2f5e8;color:#176b35}.previewStato.giallo{background:#fff2cf;color:#8a5900}.previewStato.rosso,.previewStato.rossoScuro{background:#8b0000;color:#fff}
.previewStato.ritardoGrave{background:#e57373;color:#4a0000}
.previewStato.anticipo{background:#1b7f3b;color:#fff}
.previewStato.ritardo{background:#ffd21f;color:#14233b}
.previewTempi{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:18px 0}
.previewTempo{background:#f4f7fb;border-radius:13px;padding:13px;min-width:0}
.previewTempo small{display:block;color:#64748b;font-size:12px;margin-bottom:5px}
.previewTempo strong{display:block;font-size:20px;overflow-wrap:anywhere}
.previewTempo .oraProg{font-weight:700}
.previewTempo .oraFreccia{margin:0 .25em;opacity:.55;font-weight:600}
.previewTempo .oraEff.ritardo{color:#b8860b;background:#fff2cf;padding:1px 7px;border-radius:8px;font-weight:800}
.previewTempo .oraEff.anticipo{color:#176b35;background:#e2f5e8;padding:1px 7px;border-radius:8px;font-weight:800}
.previewTempo .oraEff.neutro{font-weight:700}
.previewTempo .doppioRiga{display:block;margin-top:8px;padding-top:8px;border-top:1px solid #e3e9f1}
.previewTempo .doppioRiga small{display:block;color:#64748b;font-size:11px;margin-bottom:3px;font-weight:600}
.previewTempo .doppioRiga strong{display:block;font-size:18px}
.previewDurata{font-weight:700;margin:0 0 10px}
.previewPosizione{display:block;width:100%;text-align:center;margin:0 0 14px;padding:12px 14px;border:0;border-radius:14px;background:#14233b;color:#fff;cursor:default;font:inherit}
.previewPosizione small{display:block;font-size:11px;letter-spacing:.04em;text-transform:uppercase;opacity:.75;margin-bottom:6px;font-weight:600}
.previewPosizione strong{display:block;font-size:15px;line-height:1.35;font-weight:700}
.previewPosizione .posDettaglio{display:block;font-size:12px;opacity:.85;margin-top:5px;font-weight:400}
.previewAzioni{display:flex;gap:8px;border-bottom:1px solid #e3e9f1;padding-bottom:13px}
.previewAzioni button{flex:1;margin:0;padding:11px}
.previewAzioni button.attiva{background:#f2a900;color:#14233b}
.previewContenuto{padding-top:14px;line-height:1.5}
.previewChiudi{margin:0;background:#e9eef5;color:#14233b;padding:8px 12px}
.previewFonte{display:block;color:#64748b;margin-top:12px;font-size:11px}
@media(max-width:700px){.previewOverlay{padding:12px}.previewBus{width:100%;max-height:86dvh;border-radius:17px;padding:17px}.previewNome{font-size:19px}.previewStato{font-size:11px;padding:7px 8px}.previewTempo strong{font-size:18px}}
@media(max-width:360px){.previewTempi{gap:7px}.previewTempo{padding:10px}.previewTempo strong{font-size:16px}}
@media(max-width:700px){
  body{
    grid-template-columns:1fr;
    grid-template-rows:minmax(0,60dvh) minmax(180px,40dvh);
    font-size:13px;
  }
  aside{
  padding:10px;
  min-height:0;
  overflow:auto;
  -webkit-overflow-scrolling:touch;
}

  h1{font-size:22px;margin-bottom:10px}
  h2,h3{margin:10px 0 5px}
  input{padding:9px 11px;border-radius:11px}
  button,.compra{padding:8px 11px;border-radius:10px;margin:4px 4px 0 0}
  .riga,.scheda{padding:9px;margin:6px 0;border-radius:11px}
  .riga{gap:7px}
  .riga b{padding:2px 6px}
  .icona{font-size:22px}
  .riga em{font-size:17px}
  .riga em small{font-size:10px}
  .testa{gap:6px}
  .testa span{font-size:11px}
  .schede{gap:3px;padding:3px;border-radius:12px;margin-bottom:8px}
  .schede button{padding:8px 5px;font-size:12px}
  select,#quando{font-size:13px;padding:8px;margin:6px 4px 0 0;max-width:100%}
  label{font-size:12px}
  .tratta{padding:8px 10px;margin:9px 0}
  .tratta h3{font-size:18px}
  .tratta li{margin:4px 0}
  .titolo{font-size:20px}
  .orario{font-size:26px}
  .prezzo{font-size:12px}
  .stato{font-size:11px;padding:4px 7px}
  .piedi{font-size:11px}
  .cambio{margin:12px 0 6px;padding-top:6px}
  .fermataStorico{padding:7px 8px;margin:5px 0}
  .bus{font-size:11px}
  #map{
  min-height:180px;
  height:100%;
  width:100%;
}

body.risultati{
  grid-template-rows:minmax(0,72dvh) minmax(140px,28dvh);
}

  .leaflet-control-zoom a{width:26px!important;height:26px!important;line-height:26px!important}
  .leaflet-control-attribution{font-size:9px}
}
@media(max-width:380px){
  body{font-size:12px}
  aside{padding:9px}
  h1{font-size:20px}
  .orario{font-size:23px}
  .titolo{font-size:18px}
  .riga em{font-size:15px}
}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
body.dark{color:#e8eef7;background:#0f1724}
body.dark aside{background:#0f1724}
body.dark input,body.dark select,body.dark .lista button,body.dark .riga,body.dark .scheda,body.dark .recenti .rigaRecente,body.dark .recenti .rigaRecente button.apriRecente{background:#182235;color:#e8eef7}
body.dark .lista button:hover,body.dark .recenti .rigaRecente button.apriRecente:hover{background:#24324a}
body.dark .testo small,body.dark .piedi,body.dark .tratta small,body.dark .previewLinea,body.dark .previewTempo small,body.dark .previewFonte{color:#a9b7cc}
body.dark .schede{background:#22304a}
body.dark .schede button{color:#e8eef7}
body.dark .tratta{background:#182235}
body.dark .previewBus{background:#121c2c;color:#e8eef7}
body.dark .previewTempo,body.dark .previewPosizione{background:#182235;color:#e8eef7}
body.dark .previewChiudi,body.dark .recenti h3 button,body.dark #scambia{background:#24324a;color:#e8eef7}
body.dark .previewTop,body.dark .previewAzioni{border-color:#2a3a52}
.topbar{display:flex;align-items:center;justify-content:space-between;gap:10px;margin-bottom:14px}
.topbar h1{margin:0}
.topbar .azioniTop{display:flex;gap:6px}
.topbar .azioniTop button{margin:0;padding:8px 10px;font-size:13px;background:#e9eef5;color:#14233b}
body.dark .topbar .azioniTop button{background:#24324a;color:#e8eef7}
.badgeCmp{display:inline-block;margin:4px 6px 0 0;padding:4px 8px;border-radius:999px;background:#eaf6ee;color:#176b35;font-size:12px;font-weight:700}
.badgeCmp.giallo{background:#fff2cf;color:#8a5900}
.badgeCmp.blu{background:#e8f1ff;color:#1769d2}

.previewFonte{display:none}
.previewContenuto .fermataStorico{border-left:4px solid #cbd5e1}
.previewContenuto .fermataStorico.inOrario{border-left-color:#16834a}
.previewContenuto .fermataStorico.ritardo{border-left-color:#f2a900}
.previewContenuto .fermataStorico.anticipo{border-left-color:#0b5227}
.previewContenuto .fermataStorico small{display:block;color:#64748b;margin-top:3px}

aside h1{letter-spacing:-.5px}.scheda,.riga{box-shadow:0 2px 12px #14233b14}
#mapBtn{display:none}
#langBox{position:relative;margin-right:auto}
.topbar #langBtn,.topbar #langMenu button{margin:0;padding:8px 10px;background:#e9eef5;color:#14233b}
#langMenu{position:absolute;top:44px;left:0;z-index:10;display:grid;gap:4px;background:#fff;padding:6px;border-radius:12px;box-shadow:0 8px 24px #0004}
@media(max-width:700px){
body,body.risultati{display:block!important;overflow:hidden}
aside,#map{position:fixed!important;inset:0;width:100%!important;height:100%!important}
aside{padding:calc(env(safe-area-inset-top) + 10px) 14px 90px!important;overflow-x:hidden!important}
body:not(.showmap) #map{visibility:hidden}
body.showmap aside{visibility:hidden}
input,select{font-size:16px!important;max-width:100%}
select,#quando{width:100%}
.schede{grid-template-columns:minmax(0,1fr) minmax(0,1fr)!important}
#mapBtn{display:block;position:fixed;z-index:1500;left:50%;transform:translateX(-50%)!important;bottom:calc(env(safe-area-inset-bottom) + 14px);padding:13px 26px;border-radius:30px;box-shadow:0 6px 20px #0006;background:#f2a900;color:#14233b;font-weight:700}
.leaflet-top{top:env(safe-area-inset-top)}
}

:root{--ink:#10213f;--sun:#ffb200;--card:#fff;--bg:#f3f5f9;--line:#e3e8f0}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;background:var(--bg);grid-template-columns:430px minmax(0,1fr)}
body.dark{--ink:#e8eef7;--card:#182235;--bg:#0f1724;--line:#2a3a52}
aside{box-shadow:6px 0 30px #10213f1f;z-index:1001;background:var(--bg);min-width:0}
aside *{min-width:0}
.topbar{position:sticky;top:-20px;z-index:20;margin:-20px -20px 16px;padding:16px 20px;background:linear-gradient(135deg,#10213f,#27477e);border-radius:0 0 22px 22px}
.topbar h1{color:#fff;font-size:21px;margin-right:auto}
#langBox{margin:0}
.topbar #langBtn,.topbar .azioniTop button,body.dark .topbar .azioniTop button{background:#ffffff26;color:#fff}
body.dark #langMenu{background:#182235}
#q,#da,#a{border-color:var(--line);box-shadow:0 2px 10px #10213f0f;padding:14px 16px}
.schede{border-radius:30px}.schede button{border-radius:26px}
#viaggio>button:last-child{width:100%;margin:10px 0 0;background:var(--sun);color:#10213f;font-weight:700;padding:14px}
select,#quando{border:1px solid var(--line)}
.scheda,.riga{border:1px solid var(--line);border-radius:18px;box-shadow:0 6px 18px #10213f12}
.riga{border-left-width:6px;padding:14px}
.scheda{padding:16px}.tratta{border-radius:0 14px 14px 0}
.orario{letter-spacing:-1px}
.badgeCmp{font-size:11px}
@media(max-width:700px){
aside{box-shadow:none}
.topbar{top:calc(-1 * (env(safe-area-inset-top) + 10px));margin:calc(-1 * (env(safe-area-inset-top) + 10px)) -14px 14px;padding:calc(env(safe-area-inset-top) + 10px) 14px 12px}
.topbar h1{font-size:18px!important;margin-bottom:0!important;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.schede button{min-height:42px;font-size:13px!important;white-space:normal}
button,.compra{min-height:42px}
.topbar button{min-height:38px}
.riga em{white-space:normal;max-width:38%;font-size:15px!important}
.stato{white-space:normal;margin:4px 0 0}
.titolo{font-size:20px!important}.orario{font-size:28px!important}
body:has(input:focus) #mapBtn{display:none}
}
#langMenu{min-width:160px;top:48px}
#langMenu button,.topbar #langMenu button,body.dark .topbar #langMenu button{display:block;width:100%;text-align:left;white-space:nowrap;background:transparent;color:var(--ink);font-size:14px}
.topbar #langMenu button:hover,body.dark .topbar #langMenu button:hover{background:#ffb20033}
#trackBtn{width:100%;margin:0 0 10px;font-weight:700;background:linear-gradient(135deg,#1769d2,#10213f);color:#fff}
.trk input,.trk select{width:100%;margin:10px 0 0;border:1px solid var(--line,#ccd)}
.trk .big{font-size:26px;font-weight:800;margin:6px 0}
.trk .card{border:1px solid #8884;border-radius:14px;padding:12px;margin:10px 0}
.trk progress{width:100%;accent-color:#ffb200}
.chips{display:flex;gap:6px;overflow-x:auto;scroll-snap-type:x mandatory;padding:6px 2px;margin-top:6px;scrollbar-width:none}
.chips button,body.dark .chips button{flex:0 0 auto;scroll-snap-align:start;margin:0;min-height:36px;padding:7px 13px;border-radius:30px;font-size:13px;background:#e9eef5;color:#10213f;white-space:nowrap}
body.dark .chips button{background:#2b3b59;color:#fff}
.scheda .badgeCmp,.scheda .reale{display:none}
#opts{margin:10px 0;border:1px solid var(--line);border-radius:16px;padding:10px 14px;background:var(--card)}
#opts summary{cursor:pointer;font-weight:600}
#riepilogo{display:none;width:100%;text-align:left;margin:0 0 8px;background:var(--card);color:var(--ink);border:1px solid var(--line)}
aside.conRisultati #riepilogo{display:block}
aside.conRisultati #viaggio,aside.conRisultati .schede{display:none!important}
body.dark{color-scheme:dark}
body.dark .fermataStorico,body.dark #opts .rigaRecente button{background:#22304a;color:#f2f6fc}
body.dark .fermataStorico.inOrario{background:#163326}
body.dark .badgeScarto.inOrario{background:#219150;color:#fff}
body.dark .badgeScarto.ritardo{background:#ffd21f;color:#14233b}
body.dark .badgeScarto.anticipo{background:#0b5227;color:#fff}
body.dark .testo small,body.dark .tratta small,body.dark .piedi,body.dark .recenti h3{color:#c3d0e4}
body.dark button:not(.attiva):not(.compra):not(#mapBtn):not(#trackBtn){color:#fff}
body.dark .schede button:not(.attiva){color:#e8eef7}
body.dark .tardi{color:#ffd166}body.dark .presto{color:#6ee7a0}
body.dark #viaggio>button:last-child{color:#10213f!important}
body.dark #scambia{background:#2b3b59!important;color:#fff!important}
body.dark .schede button.attiva,body.dark .schede button.attiva:hover{background:#ffb200!important;color:#10213f!important}
body.dark input:not([type=checkbox]),body.dark select,body.dark #quando{background:#182235!important;color:#f2f6fc!important;border:1px solid #3a4c6b!important;color-scheme:dark}
body.dark input::placeholder{color:#9fb0ca}
body.dark .recenti .rigaRecente button.eliminaRecente,body.dark .recenti h3 button,body.dark .previewChiudi,body.dark #riepilogo,body.dark .lista button,body.dark .previewAzioni button:not(.attiva){background:#2b3b59!important;color:#f2f6fc!important}
body.dark .previewStato:not(.verde):not(.giallo):not(.rosso):not(.rossoScuro):not(.anticipo):not(.ritardo):not(.ritardoGrave){background:#2b3b59;color:#f2f6fc}
body.dark .riga b,body.dark .previewAzioni button.attiva{color:#10213f!important}
body.dark .recenti .rigaRecente button.apriRecente small,body.dark aside small{color:#b8c6dd}
#filtriBar{display:flex;align-items:center;gap:6px;flex-wrap:wrap;margin:4px 0 8px}
#filtriBar .filtro{margin:0;padding:8px 13px;min-height:34px;border-radius:20px;background:#e9eef5;color:#14233b;font-size:13px;font-weight:600;white-space:nowrap}
#filtriBar .filtro.attiva{background:#14233b;color:#fff}
#filtriBar .filtro.attiva:hover{background:#24406b}
body.dark #filtriBar .filtro{background:#2b3b59;color:#f2f6fc}
body.dark #filtriBar .filtro.attiva{background:#ffb200;color:#10213f}
#filtriBar .infoBtn{margin:0;padding:0;width:24px;height:24px;min-height:24px;line-height:22px;text-align:center;border-radius:50%;font-size:12px;font-weight:700;font-style:italic;background:#e9eef5;color:#14233b}
body.dark #filtriBar .infoBtn{background:#2b3b59;color:#f2f6fc}
#filtriBar #busStato{display:block;flex-basis:100%;color:#5a6b85;font-size:11px}
body.dark #filtriBar #busStato{color:#b8c6dd}
#infoPop{flex-basis:100%;margin:6px 0 10px;padding:10px 12px;border-radius:12px;background:#fff8e1;border:1px solid #f2a90055;font-size:13px;line-height:1.45}
#infoPop h4{margin:0 0 6px;font-size:13px;display:flex;align-items:center;justify-content:space-between}
#infoPop p{margin:4px 0}
#infoPop button{margin:0;padding:2px 8px;font-size:12px;background:#f2a900;color:#14233b}
#notifica{position:sticky;top:0;z-index:50;margin:8px 0;padding:10px 12px;border-radius:12px;background:#fff4d6;border:1px solid #f2a900;color:#14233b;font-size:13px;box-shadow:0 4px 14px #0002}
#notifica button{margin:0 0 0 8px;padding:2px 8px;font-size:12px;float:right;background:#f2a900;color:#14233b}
body.dark #infoPop{background:#2b3b59;color:#f2f6fc;border-color:#ffb20066}
body.dark #notifica{background:#3b3320;color:#fff3d1;border-color:#ffb200}
#opts summary{font-weight:700}
#cronologiaMenu{margin-top:10px;border-top:1px solid var(--line);padding-top:8px}
#cronologiaMenu summary{cursor:pointer;font-weight:600;font-size:14px;color:#5a6b85}
body.dark #cronologiaMenu summary{color:#b8c6dd}
.chips{display:grid;grid-template-columns:1fr 1fr;gap:6px;overflow:visible;max-width:300px}
.chips button,body.dark .chips button{min-width:0;min-height:32px;padding:5px 8px;font-size:12px}
@media(max-width:700px){.chips button{min-height:38px}}
</style>
<aside><div class="topbar"><h1>Info.Viaggi</h1><div class="azioniTop"><button id="optsBtn" type="button" title="Impostazioni">⚙️</button><button id="temaBtn" type="button" title="Tema scuro/chiaro">🌙</button></div></div>
<div class="schede"><button id="tabF" type="button" class="attiva">🔍 Fermata</button><button id="tabV" type="button">🧭 Organizza il tuo viaggio</button></div>
<div id="cercaF"><input id="q" placeholder="Cerca una fermata o stazione" autocomplete="off"></div>
<div id="recentiF" class="recenti"></div>
<form id="viaggio" hidden>
<div><input id="da" placeholder="Partenza" required autocomplete="off"></div>
<button type="button" id="scambia" title="Inverti partenza e arrivo" aria-label="Inverti partenza e arrivo" style="display:block;margin:6px auto;padding:8px 14px;background:#e9eef5;color:#14233b">⇅ Scambia</button>
<div><input id="a" placeholder="Arrivo" autocomplete="off"></div>
<button>Trova percorso</button></form>
<div id="recentiV" class="recenti" hidden></div>
<select id="tipo"><option value="ora">Entro la prossima ora</option><option value="part">Partenza alle</option><option value="arr">Arrivo alle</option><option value="primi">Primi mezzi della giornata</option><option value="ultimi">Ultimi mezzi della giornata</option></select><input id="quando" type="datetime-local" hidden min="">
<div id="filtriBar">
<input id="soloLive" type="checkbox" checked hidden><input id="busMappa" type="checkbox" hidden>
<button id="btnLive" type="button" class="filtro attiva" aria-pressed="true">Mezzi Confermati</button>
<button id="btnGps" type="button" class="filtro" aria-pressed="false">GPS</button>
<button id="infoFiltri" type="button" class="infoBtn" aria-label="Informazioni sui pulsanti" title="Cosa significano questi 2 pulsanti">i</button>
<small id="busStato"></small>
</div>
<div id="out"></div></aside><div id="map"></div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.min.js"></script>
<script>
const map=L.map('map').setView([42.5,12.5],6);
L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png',{attribution:'© OpenStreetMap, <a href="https://transitous.org/sources">Transitous</a>'}).addTo(map);
const $=id=>document.getElementById(id),out=$('out'),segni=L.layerGroup().addTo(map);
const LANGS=['it','en','es','fr'];
const LANG=(()=>{const v=localStorage.getItem('busVicino_lang');return LANGS.includes(v)?v:'it'})();
const LOCALE={it:'it-IT',en:'en-GB',es:'es-ES',fr:'fr-FR'}[LANG];
document.documentElement.lang=LANG;
let io=null,tu=null,timer=null,vista=0;
const mobile=()=>matchMedia('(max-width:700px)').matches;
const STORIA_KEY='busVicino_ricerche';
const STORIA_MAX=12;
function leggiStoria(){
  try{return JSON.parse(localStorage.getItem(STORIA_KEY)||'[]')}catch(e){return[]}
}
function scriviStoria(lista){
  try{localStorage.setItem(STORIA_KEY,JSON.stringify(lista.slice(0,STORIA_MAX)))}catch(e){}
}
function salvaRicerca(voce){
  const lista=leggiStoria().filter(x=>x.id!==voce.id);
  lista.unshift({...voce,quando:Date.now()});
  scriviStoria(lista);
  renderStoria();
}
function eliminaRicerca(id){
  scriviStoria(leggiStoria().filter(x=>x.id!==id));
  renderStoria();
}
function svuotaStoria(){
  scriviStoria([]);
  renderStoria();
}
function renderStoria(){
  const lista=leggiStoria();
  const boxF=$('recentiF'),boxV=$('recentiV');
  if(!boxF||!boxV)return;
  const fer=lista.filter(x=>x.tipo==='fermata');
  const via=lista.filter(x=>x.tipo==='viaggio');
  const disegna=(box,items,titolo)=>{
    box.textContent='';
    if(!items.length){box.hidden=true;return}
    box.hidden=false;
    const h=el('h3',titolo,box);
    const pulisci=el('button','Cancella',h);pulisci.type='button';
    pulisci.onclick=e=>{e.stopPropagation();svuotaStoria()};
    for(const v of items.slice(0,8)){
      const riga=el('div','',box,'rigaRecente');
      const b=el('button','',riga,'apriRecente');b.type='button';
      if(v.tipo==='fermata'){
        el('span',v.nome,b);
        el('small','Fermata · '+(v.quando?new Date(v.quando).toLocaleString(LOCALE,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):''),b);
        b.onclick=()=>{
          if(v.stop){apri(v.stop);$('q').value=v.nome;$('q').scelta=v.stop}
        };
      }else{
        el('span',(v.daNome||'La mia posizione')+' → '+v.aNome,b);
        el('small','Percorso · '+(v.quando?new Date(v.quando).toLocaleString(LOCALE,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'}):''),b);
        b.onclick=()=>{
          scheda(true);
          const da=$('da'),a=$('a');
          if(v.daStop){da.value=v.daNome;da.scelta=v.daStop}else{da.value='';da.scelta=null}
          if(v.aStop){a.value=v.aNome;a.scelta=v.aStop}
          if(a.scelta)setTimeout(()=>$('viaggio').requestSubmit(),50);
        };
      }
      const x=el('button','×',riga,'eliminaRecente');x.type='button';x.title='Rimuovi';
      x.onclick=e=>{e.stopPropagation();eliminaRicerca(v.id)};
    }
  };
  disegna(boxF,fer,'Ricerche recenti');
  disegna(boxV,via,'Percorsi recenti');
  const tabViaggio=!$('viaggio').hidden;
  if(tabViaggio)boxF.hidden=true;
  else boxV.hidden=true;
}


function adattaMobile(conRisultati=false){
  document.body.classList.toggle(
    'risultati',
    mobile() && conRisultati
  );

  setTimeout(()=>map.invalidateSize(),50);
}

addEventListener(
  'resize',
  ()=>adattaMobile(!!out.children.length)
);

navigator.geolocation.watchPosition(p=>{
  const primo=!io;io=[p.coords.latitude,p.coords.longitude];
  if(primo){tu=L.circleMarker(io,{radius:8,color:'#f2a900',fillOpacity:.9}).addTo(map).bindTooltip('Tu');if(!vista)map.setView(io,15)}else tu.setLatLng(io)
});
function el(tag,testo='',padre=out,classe=''){const e=document.createElement(tag);e.textContent=testo;e.className=classe;padre.append(e);return e}
function aggiungiInfoDatiStimati(padre,visibile=true){
  const b=el('button','ⓘ',padre,'infoDatiLive');b.type='button';b.hidden=!visibile;
  const msg=TX('Non abbiamo trovato nessun tracking per questo servizio. L’orario mostrato è quello della timetable; controlla i tabelloni in stazione.','We found no tracking for this service. The displayed time comes from the timetable; check the station boards.');
  b.title=msg;b.setAttribute('aria-label',msg);
  const nota=el('small',msg,padre,'datiLiveNota');nota.hidden=true;
  b.onclick=e=>{e.stopPropagation();nota.hidden=!nota.hidden};
  return b
}
const CACHE_RICHIESTE=new Map(),VITA={'/treno':25000,'/api/v6/trip':20000,'/italo-board':20000,'/reverse':600000};
let richiesteAttive=0,bloccoFino=0;const codaRichieste=[];
const pausa=ms=>new Promise(r=>setTimeout(r,ms));
const MSG_OCCUPATO='troppe richieste, il server è temporaneamente protetto. Riprova tra poco';
function avvisoBlocco(){
  if(document.getElementById('avvisoBlocco'))return;
  const d=el('div',MSG_OCCUPATO+' ',document.body);d.id='avvisoBlocco';
  d.style.cssText='position:fixed;left:12px;right:12px;bottom:12px;z-index:99999;background:#ffd21f;color:#14233b;padding:12px;border-radius:10px';
  el('button','Ricarica',d).onclick=()=>location.reload()
}
async function scaricaTesto(url){
  if(richiesteAttive>=3)await new Promise(r=>codaRichieste.push(r));else richiesteAttive++;
  try{
    for(let prova=0;;prova++){
      if(Date.now()<bloccoFino)throw new Error(MSG_OCCUPATO);
      const r=await fetch(url),testo=await r.text(),pagina=/^\s*<(!doctype|html)/i.test(testo);
      if(r.ok&&!pagina){document.getElementById('avvisoBlocco')?.remove();return testo}
      const sfida=r.status===429||r.headers.get('cf-mitigated')==='challenge'||(pagina&&/just a moment/i.test(testo));
      if(!sfida)throw new Error(pagina?'servizio non disponibile ('+r.status+')':testo);
      if(prova>=2){bloccoFino=Date.now()+30000;avvisoBlocco();throw new Error(MSG_OCCUPATO)}
      await pausa(prova?3500:1000)
    }
  }finally{const prossimo=codaRichieste.shift();if(prossimo)prossimo();else richiesteAttive--}
}
// le richieste dei treni fatte nello stesso momento partono insieme
let lottoTreni=new Map(),lottoInAttesa=false;
function inLotto(numero){
  return new Promise((ok,no)=>{
    if(!lottoTreni.has(numero))lottoTreni.set(numero,[]);
    lottoTreni.get(numero).push({ok,no});
    if(!lottoInAttesa){lottoInAttesa=true;setTimeout(spedisciLotto,40)}
  })
}
async function spedisciLotto(){
  const lotto=lottoTreni,numeri=[...lotto.keys()];lottoTreni=new Map();lottoInAttesa=false;
  for(let i=0;i<numeri.length;i+=30){
    const gruppo=numeri.slice(i,i+30);
    try{
      const r=JSON.parse(await scaricaTesto('/treni?n='+gruppo.join(',')));
      for(const n of gruppo)for(const x of lotto.get(n))r[n]?x.ok(JSON.stringify(r[n])):x.no(new Error('dati del treno non disponibili'))
    }catch(e){for(const n of gruppo)for(const x of lotto.get(n))x.no(e)}
  }
}
async function chiedi(percorso,dati){
  const url=percorso+'?'+new URLSearchParams(dati),vita=VITA[percorso]||0,c=CACHE_RICHIESTE.get(url);
  if(c&&Date.now()<c.fino)return JSON.parse(await c.testo);
  const testo=percorso==='/treno'?inLotto(String(dati.n)):scaricaTesto(url);
  if(vita){
    if(CACHE_RICHIESTE.size>150)CACHE_RICHIESTE.clear();
    CACHE_RICHIESTE.set(url,{fino:Date.now()+vita,testo});testo.catch(()=>CACHE_RICHIESTE.delete(url))
  }
  return JSON.parse(await testo)
}
const durata=m=>{
  const tot=Math.round(m),h=Math.floor(tot/60),min=tot%60,parti=[];
  const U={it:['ora','ore','minuto','minuti'],en:['h','h','min','min'],es:['h','h','min','min'],fr:['h','h','min','min']}[LANG];
  const J={it:' e ',en:' and ',es:' y ',fr:' et '}[LANG];
  if(h)parti.push(h+' '+(h===1?U[0]:U[1]));
  if(min||!h)parti.push(min+' '+(min===1?U[2]:U[3]));
  return parti.join(J)
};
const ora=t=>new Date(t).toLocaleTimeString(LOCALE,{hour:'2-digit',minute:'2-digit'});
function badgeScarto(m){
  if(!Number.isFinite(m))return null;
  const r=Math.round(m);
  if(r<0)return{testo:TX('Anticipo ')+durata(-r),classe:'anticipo'};
  if(r>0)return{testo:TX('Ritardo +')+durata(r),classe:'ritardo'};
  return{testo:TX('In orario'),classe:'inOrario'};
}
function msO(v){if(v==null||v==='')return null;const n=Number(v);return Number.isFinite(n)?n:Date.parse(v)}
// Scarto in minuti di una fermata: dati reali se presenti, altrimenti stima dal ritardo del treno
function scartoFermata(x,rit,live=false){
  const aT=msO(x.arrivo_teorico||x.arrivo_programmato||x.scheduledArrival||x.programmata);
  const pT=msO(x.partenza_teorica||x.partenza_programmata||x.scheduledDeparture);
  const aR=msO(x.arrivoReale),pR=msO(x.partenzaReale);
  let m=null;
  if(aR&&aT)m=Math.round((aR-aT)/60000);
  if(pR&&pT){const pm=Math.max(0,Math.round((pR-pT)/60000));if(m===null||pm>m)m=pm}
  if(m===null&&Number.isFinite(rit)&&(rit!==0||live)){
    if(aT)m=rit;else if(pT)m=Math.max(0,rit);
  }
  return Number.isFinite(m)?m:null;
}
function aggiungiBadge(rig,m){
  const b=badgeScarto(m);if(b)el('span',b.testo,rig,'badgeScarto '+b.classe);
}
const errore=e=>{out.textContent='Non riesco a caricare i dati: '+e.message};
const nome=s=>{const z=(s.areas||[]).find(a=>a.default);return s.name+(z&&z.name!==s.name?', '+z.name:'')};
function nuovaVista(){
  clearInterval(timer);
  $('notifica')?.remove();
  out.textContent='';
  segni.clearLayers();
  adattaMobile(false);
  return ++vista;
}


function suggerisci(campo,soloFermate,scelto){
  const box=el('div','',campo.parentNode,'lista');let attesa,giro=0;
  campo.oninput=()=>{
    campo.scelta=null;clearTimeout(attesa);box.textContent='';const n=++giro,testo=campo.value.trim();
    if(testo.length<2)return;
    el('p','Cerco suggerimenti…',box);
    attesa=setTimeout(async()=>{
      try{
        const d={text:testo,language:LANG};if(soloFermate)d.type='STOP';if(io)d.place=io.join(',');
        const lista=await chiedi('/api/v1/geocode',d);if(n!==giro)return;box.textContent='';
        if(!lista.length)el('p','Nessun risultato. Aggiungi la città.',box);
        for(const s of lista.slice(0,6)){
          const b=el('button',nome(s),box);b.type='button';
          b.onclick=()=>{giro++;box.textContent='';campo.value=nome(s);campo.scelta=s;scelto&&scelto(s)}
        }
      }catch(e){if(n===giro)el('p','Suggerimenti non disponibili: '+e.message,box)}
    },250)
  };
  campo.onkeydown=e=>{if(e.key==='Enter'&&!campo.scelta){e.preventDefault();box.querySelector('button')?.click()}}
}
suggerisci($('q'),true,apri);suggerisci($('da'),false);suggerisci($('a'),false);
renderStoria();
const temaKey='busVicino_tema';
function applicaTema(){
  const dark=localStorage.getItem(temaKey)==='dark';
  document.body.classList.toggle('dark',dark);
  const b=$('temaBtn'); if(b){b.textContent=dark?'☀️':'🌙'; b.title=dark?'Tema chiaro':'Tema scuro';}
}
$('temaBtn').onclick=()=>{localStorage.setItem(temaKey,document.body.classList.contains('dark')?'light':'dark');applicaTema()};
applicaTema();
function mostraNotifica(testo){
  $('notifica')?.remove();
  const n=document.createElement('div');n.textContent=testo;n.id='notifica';n.setAttribute('role','status');
  document.querySelector('aside').insertBefore(n,$('opts')||$('out'));
  const x=el('button','✕',n);x.type='button';x.title=TX('Chiudi','Close');x.onclick=()=>n.remove();
  setTimeout(()=>n.isConnected&&n.remove(),12000);
}
function aggiornaFiltri(){
  const live=$('soloLive').checked,gps=$('busMappa').checked;
  $('btnLive').classList.toggle('attiva',live);$('btnLive').setAttribute('aria-pressed',String(live));
  $('btnGps').classList.toggle('attiva',gps);$('btnGps').setAttribute('aria-pressed',String(gps));
}
$('btnLive').onclick=()=>{$('soloLive').checked=!$('soloLive').checked;aggiornaFiltri();$('soloLive').dispatchEvent(new Event('change'))};
$('btnGps').onclick=()=>{$('busMappa').checked=!$('busMappa').checked;aggiornaFiltri();$('busMappa').dispatchEvent(new Event('change'))};
$('infoFiltri').onclick=()=>{
  const prec=$('infoPop');if(prec){prec.remove();return}
  const box=el('div','',$('filtriBar'),'');box.id='infoPop';
  const h=el('h4',TX('Cosa significano questi 2 pulsanti','What these 2 buttons mean'),box);
  const x=el('button','✕',h);x.type='button';x.onclick=()=>box.remove();
  el('p',TX('Mezzi Confermati: mostra solo le corse con dati in tempo reale confermati. Se non ce ne sono, il filtro si disattiva da solo e mostra i primi mezzi disponibili.','Confirmed vehicles: shows only trips with confirmed real-time data. If none are found, the filter turns off automatically and shows the first available departures.'),box);
  el('p',TX('GPS: mostra tutti i mezzi con posizione GPS sulla mappa (aggiornamento ogni 20 secondi). Clicca un mezzo per aprire la sua scheda.','GPS: shows all vehicles with GPS positions on the map (refreshed every 20 seconds). Click a vehicle to open its card.'),box);
};
aggiornaFiltri();
$('scambia').onclick=()=>{
  const da=$('da'),a=$('a');
  const tv=da.value,ts=da.scelta;
  da.value=a.value;da.scelta=a.scelta;
  a.value=tv;a.scelta=ts;
};
function minQuando(){
  const d=new Date(),p=n=>String(n).padStart(2,'0');
  const s=d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(d.getHours())+':'+p(d.getMinutes());
  $('quando').min=s;
  if($('quando').value&&$('quando').value<s)$('quando').value=s;
}
minQuando();
setInterval(minQuando,30000);
$('quando').addEventListener('change',()=>{minQuando();if($('quando').value&&$('quando').value<$('quando').min)$('quando').value=$('quando').min});
let fermata=null;
function scheda(v){$('viaggio').hidden=!v;$('cercaF').hidden=v;$('tabV').className=v?'attiva':'';$('tabF').className=v?'':'attiva';fermata=null;nuovaVista();if($('recentiF'))$('recentiF').hidden=v;if($('recentiV'))$('recentiV').hidden=!v;renderStoria()}
$('tabF').onclick=()=>scheda(false);$('tabV').onclick=()=>scheda(true);
let aggiornaOrario;
function cambia(){
  $('quando').hidden=['ora','primi','ultimi'].includes($('tipo').value);

  clearTimeout(aggiornaOrario);

  aggiornaOrario=setTimeout(()=>{
    if(fermata){
      apri(fermata);
    }else if(
      !$('viaggio').hidden &&
      $('a').scelta &&
      $('da').scelta
    ){
      $('viaggio').requestSubmit();
    }
  },250);
}

$('tipo').onchange=cambia;
$('quando').oninput=cambia;
$('quando').onchange=cambia;

function momento(){
  const m=$('tipo').value,n=new Date();
  if(m==='primi'){
    if(n.getHours()>=5&&n.getHours()<18)return{quando:n,arrivo:false};
    const q=new Date(n);if(n.getHours()>=18)q.setDate(q.getDate()+1);q.setHours(5,0,0,0);return{quando:q,arrivo:false}
  }
  if(m==='ultimi'){const q=new Date(n);q.setHours(23,59,0,0);return{quando:q,arrivo:true}}
const t=$('tipo').value,v=$('quando').value;return{quando:t!=='ora'&&v?new Date(v):new Date(),arrivo:t==='arr'&&!!v}}
function mezzo(m=''){
  if(/RAIL|LONG_DISTANCE|SUBURBAN/.test(m))return['🚆','Treno','treno'];
  if(m==='BUS'||m==='COACH')return['🚌','Bus',''];
  if(m==='TRAM')return['🚊','Tram','altro'];
  if(m==='SUBWAY'||m==='METRO')return['🚇','Metro','altro'];
  return m==='FERRY'?['⛴️','Traghetto','altro']:['🚏','Mezzo','altro']
}
function direzioneVerso(da,a){
  const y=(a[0]-da[0]), x=(a[1]-da[1])*Math.cos(da[0]*Math.PI/180);
  const ang=(Math.atan2(x,y)*180/Math.PI+360)%360;
  const nomi=['nord','nord-est','est','sud-est','sud','sud-ovest','ovest','nord-ovest'];
  return nomi[Math.round(ang/45)%8];
}
function infoDistanza(s){
  if(!io)return 'posizione non disponibile';
  const metri=map.distance(io,[s.lat,s.lon]);
  const km=(metri/1000).toFixed(1);
  const min=Math.max(1,Math.round(metri/75)); // ~4.5 km/h
  return 'a '+km+' km da te · ~'+durata(min)+' a piedi verso '+direzioneVerso(io,[s.lat,s.lon]);
}
const km=s=>infoDistanza(s);
function linkTrainline(daNome,aNome,quando){
  const d=new Date(quando||Date.now());
  if(Number.isNaN(+d))d.setTime(Date.now());
  const p=n=>String(n).padStart(2,'0');
  const local=d.getFullYear()+'-'+p(d.getMonth()+1)+'-'+p(d.getDate())+'T'+p(d.getHours())+':'+p(d.getMinutes())+':00';
  const q=new URLSearchParams();
  q.set('origin',(daNome||'').replace(/,/g,' ').trim());
  q.set('destination',(aNome||'').replace(/,/g,' ').trim());
  q.set('outwardDate',local);
  q.set('outwardDateType','departAfter');
  q.set('journeySearchType','single');
  q.append('passengers[]','1990-01-01');
  return 'https://www.thetrainline.com/book/results?'+q.toString();
}
function linkBiglietto(azienda,url){
  const a=(azienda||'').toLowerCase();
  const map=[
    [/trenitalia|fs\b/, 'https://www.trenitalia.com/'],
    [/italo/, 'https://www.italotreno.it/'],
    [/atac/, 'https://www.atac.roma.it/biglietti-e-abbonamenti'],
    [/anm/, 'https://www.anm.it/index.php?option=com_content&task=view&id=14&Itemid=91'],
    [/tper/, 'https://www.tper.it/biglietti-abbonamenti'],
    [/atm/, 'https://www.atm.it/it/ViaggiaConNoi/Biglietti/'],
    [/gtt/, 'https://www.gtt.to.it/cms/biglietti-abbonamenti/biglietti'],
    [/actv/, 'https://actv.avmspa.it/it/content/biglietti'],
    [/autolinee toscane|at\b/, 'https://www.at-bus.it/it/biglietti-e-abbonamenti'],
    [/trenord/, 'https://www.trenord.it/biglietti/'],
    [/eav/, 'https://www.eavsrl.it/web/biglietti'],
    [/busitalia/, 'https://www.fsbusitalia.it/'],
    [/cotral/, 'https://www.cotralspa.it/biglietti/'],
    [/sat/, 'https://www.satbus.it/']
  ];
  if(/^https?:\/\//.test(url||''))return url;
  for(const [re,href] of map) if(re.test(a)) return href;
  return 'https://www.google.com/search?q='+encodeURIComponent('biglietti '+(azienda||'trasporto pubblico')+' ufficiale');
}
function biglietto(padre,azienda,url){
  const href=linkBiglietto(azienda,url);
  const a=el('a','Biglietti '+(azienda||'operatore'),padre,'compra');a.target='_blank';a.rel='noopener';
  a.href=href;
}
function dataCorta(x){
  if(!x)return '—';
  const d=new Date(x);
  return Number.isNaN(+d)?'—':d.toLocaleString(LOCALE,{day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit'});
}
function formattaScarto(min){
  if(!Number.isFinite(min)||Math.abs(min)<1)return{testo:TX('In orario','On time'),classe:'verde',min:0};
  const m=Math.round(min);
  if(m<0)return{testo:TX('In anticipo ','Early ')+durata(-m),classe:'anticipo',min:m};
  if(m>=60)return{testo:TX('In ritardo +','Late +')+durata(m),classe:'ritardoGrave',min:m};
  return{testo:TX('In ritardo +','Late +')+durata(m),classe:'ritardo',min:m}
}
function effettivoNonInAnticipo(prog,eff){
  if(!prog||!eff)return eff||prog||null;
  const tp=Date.parse(prog),te=Date.parse(eff);
  if(!Number.isFinite(tp)||!Number.isFinite(te))return eff||prog;
  return te<tp?prog:eff;
}
let timerScheda=null;
function apriSchedaMezzo(parent,t,contesto={}){
  document.querySelector('.previewOverlay')?.remove();
  clearInterval(timerScheda);
  const overlay=document.createElement('div');overlay.className='previewOverlay';overlay.setAttribute('role','dialog');overlay.setAttribute('aria-modal','true');
  const box=el('section','',overlay,'previewBus');
  const top=el('div','',box,'previewTop'),titoli=el('div','',top);
  const [icona,tipo]=mezzo(t.mode||contesto.mode||'BUS');
  const linea=t.displayName||t.routeShortName||contesto.linea||'non indicata';
  el('div',icona+' '+tipo+' · '+linea,titoli,'previewNome');
  el('div',(t.agencyName||contesto.gestore||'Servizio autobus')+(t.headsign||contesto.destinazione?' · '+(t.headsign||contesto.destinazione):''),titoli,'previewLinea');
  const stato=el('div','Caricamento…',top,'previewStato');
  const chiudi=el('button','✕',top,'previewChiudi');chiudi.type='button';chiudi.setAttribute('aria-label','Chiudi anteprima');chiudi.onclick=()=>overlay.remove();
  const tempi=el('div','',box,'previewTempi');
  const part=el('div','',tempi,'previewTempo'),arr=el('div','',tempi,'previewTempo');
  el('small','PARTENZA',part);const oraPart=el('strong','—',part);
  el('small','ARRIVO',arr);const oraArr=el('strong','—',arr);
  const posBox=el('button','',box,'previewPosizione');posBox.type='button';
  el('small','Posizione stimata',posBox);
  const posNome=el('strong','Cerco sulla mappa…',posBox);
  const posDett=el('span','',posBox,'posDettaglio');
  const durataBox=el('div','⏱️ Tempo necessario: —',box,'previewDurata');
  const azioni=el('div','',box,'previewAzioni');
  const infoBtn=el('button','Informazioni',azioni);infoBtn.className='attiva';
  const storicoBtn=el('button','Storico',azioni);
  const contenuto=el('div','Carico i dettagli della corsa…',box,'previewContenuto');
  const fonte=el('small','Fonte: Transitous · dati in tempo reale quando disponibili',box,'previewFonte');
  overlay.onclick=e=>{if(e.target===overlay){clearInterval(timerScheda);overlay.remove()}};
  const esc=e=>{if(e.key==='Escape'){clearInterval(timerScheda);overlay.remove();document.removeEventListener('keydown',esc)}};
  document.addEventListener('keydown',esc);
  document.body.append(overlay);
  const mostraTab=tab=>{
    infoBtn.classList.toggle('attiva',tab==='info');storicoBtn.classList.toggle('attiva',tab==='storico');
    contenuto.textContent='';
    if(tab==='info'){
      const righe=[['Linea',linea],['Direzione',t.headsign||contesto.destinazione],['Gestore',t.agencyName||contesto.gestore],['Partenza',contesto.fermata||t.from?.name],['Arrivo',t.to?.name||contesto.destinazione]];
      for(const [k,v] of righe)if(v){const r=el('p','',contenuto);el('strong',k+': ',r);el('span',String(v),r)}
      if(!righe.some(x=>x[1]))el('p','Informazioni aggiuntive non fornite dal servizio.',contenuto);
    }else{
      if(vt&&(vt.fermate||[]).length){
        el('small',vt.fonte_italo||vt.compagnia==='Italo'?'Fonte: Italo (live)':(vt.fonte?'Stima da BusOne (orari NAP), non ufficiale':'Fonte: ViaggiaTreno'),contenuto);
        for(const f of vt.fermate){
          const r=el('div','',contenuto,'fermataStorico');
          el('strong',(f.arrivoReale||f.partenzaReale?'✓ ':'○ ')+(f.stazione||'Fermata'),r);
          orariFermata(r,f,vt.ritardo,!!vt.oraUltimoRilevamento);
          const bin=f.binarioEffettivoPartenzaDescrizione||f.binarioEffettivoArrivoDescrizione||f.binarioProgrammatoPartenzaDescrizione;
          if(bin)el('div','Binario: '+bin,r);
        }
        if(vt.oraUltimoRilevamento)el('div','📝 Ultimo rilevamento alle '+ora(vt.oraUltimoRilevamento)+(vt.stazioneUltimoRilevamento?' a '+vt.stazioneUltimoRilevamento:''),contenuto);
        return;
      }
      if(!fermateDati.length){el('p','Lo storico completo non è disponibile per questa corsa. (nessuna fermata intermedia dal servizio)',contenuto);return}
      el('small','Fonte: Transitous',contenuto);
      for(const f of fermateDati){
        const r=el('div','',contenuto,'fermataStorico'),x=daTransitous(f,t.realTime);
        const passato=Date.parse(f.departure||f.arrival||f.scheduledDeparture||f.scheduledArrival)<Date.now();
        el('strong',(passato?'✓ ':'○ ')+x.stazione,r);
        orariFermata(r,x,0,false);
        if(f.track)el('div','Fermata/binario: '+f.track,r);
      }
    }
  };
  let fermateDati=[],vt=null,vtQui=null;
  infoBtn.onclick=()=>mostraTab('info');storicoBtn.onclick=()=>mostraTab('storico');
  (async()=>{
    try{
      const isTrenoGuess=/RAIL|LONG_DISTANCE|SUBURBAN/.test(t.mode||contesto.mode||'');
      const numeroTreno=isTrenoGuess?String(t.tripShortName||t.displayName||t.routeShortName||contesto.linea||'').match(/\d+/)?.[0]:null;
      const pTrip=t.tripId?chiedi('/api/v6/trip',{tripId:t.tripId}).catch(()=>null):Promise.resolve(null);
      const pTreno=numeroTreno?chiedi('/treno',{n:numeroTreno}).catch(()=>null):Promise.resolve(null);
      const [risposta,corseTreno]=await Promise.all([pTrip,pTreno]);
      if(!overlay.isConnected)return;
      let g=null;
      if(risposta)g=risposta.legs?.find(x=>x.mode!=='WALK')||risposta.legs?.[0]||null;
      fermateDati=g?[g.from,...(g.intermediateStops||[]),g.to]:[];
      const stopTargetId=contesto.stopId||t.place?.stopId||t.from?.stopId;
      const stopTargetName=pulito(contesto.fermata||t.place?.name||t.from?.name||'');
      const stopTargetCity=pulito((contesto.fermata||'').split(/[,\s(]/)[0]||'');
      const stopPlaceMs=Date.parse(t.place?.scheduledDeparture||t.place?.departure||t.place?.scheduledArrival||t.place?.arrival||contesto.orario||'');
      let fermataQui=null;
      if(fermateDati.length){
        fermataQui=fermateDati.find(f=>stopTargetId&&f.stopId===stopTargetId)
          ||fermateDati.find(f=>stopTargetName&&pulito(f.name)===stopTargetName)
          ||fermateDati.find(f=>stopTargetName&&(pulito(f.name).includes(stopTargetName)||stopTargetName.includes(pulito(f.name))))
          ||(Number.isFinite(stopPlaceMs)?fermateDati.find(f=>{
              const ft=Date.parse(f.scheduledDeparture||f.departure||f.scheduledArrival||f.arrival||'');
              return Number.isFinite(ft)&&Math.abs(ft-stopPlaceMs)<120000;
            }):null)
          ||(stopTargetCity.length>=4?fermateDati.find(f=>pulito(f.name).includes(stopTargetCity)):null)
          ||null;
      }
      vt=null;vtQui=null;
      const isTreno=/RAIL|LONG_DISTANCE|SUBURBAN/.test(t.mode||contesto.mode||g?.mode||'');
      if(isTreno&&corseTreno){
        try{
          const corse=Array.isArray(corseTreno)?corseTreno:[];
          const nomeCerca=pulito(contesto.fermata||t.from?.name||g?.from?.name||'');
          const nomeDest=pulito(contesto.destinazione||t.to?.name||g?.to?.name||'');
          const token=s=>(s||'').replace(/smaria|santamaria|santa/g,'sm').replace(/novella/g,'nov');
          const matchNome=(a,b)=>{
            if(!a||!b)return false;
            if(a===b)return true;
            const ta=token(a),tb=token(b);
            if(ta===tb)return true;
            const minL=Math.min(ta.length,tb.length);
            if(minL>=5&&(ta.includes(tb)||tb.includes(ta)))return true;
            const pezzi=s=>[...s.matchAll(/[a-z]{4,}/g)].map(m=>m[0]);
            const pa=pezzi(ta),pb=pezzi(tb);
            return pa.some(x=>pb.some(y=>x===y||(x.length>=5&&y.length>=5&&(x.includes(y)||y.includes(x)))));
          };
          const ha=(corsa,n)=>(corsa.fermate||[]).some(f=>matchNome(pulito(f.stazione),n));
          const rifMs=Number.isFinite(stopPlaceMs)?stopPlaceMs:(Date.parse(t.scheduledStartTime||'')||0);
          const score=c=>{
            let s=0;
            if(ha(c,nomeCerca))s+=50;
            if(ha(c,nomeDest))s+=30;
            if(c.fonte_italo||c.compagnia==='Italo')s+=8;
            if(rifMs&&nomeCerca){
              for(const f of c.fermate||[]){
                if(!matchNome(pulito(f.stazione),nomeCerca))continue;
                const t0=msO(f.partenza_teorica||f.arrivo_teorico||f.programmata);
                if(t0&&Math.abs(t0-rifMs)<45*60000)s+=25;
              }
            }
            return s;
          };
          const ordinati=[...corse].filter(c=>(c.fermate||[]).length).sort((a,b)=>score(b)-score(a));
          vt=ordinati[0]||(corse.length===1?corse[0]:null);
          if(vt&&(vt.fermate||[]).length&&nomeCerca){
            const cand=(vt.fermate||[]).filter(f=>matchNome(pulito(f.stazione),nomeCerca));
            if(cand.length>1&&rifMs){
              cand.sort((a,b)=>{
                const ta=msO(a.partenza_teorica||a.arrivo_teorico||a.programmata)||0;
                const tb=msO(b.partenza_teorica||b.arrivo_teorico||b.programmata)||0;
                return Math.abs(ta-rifMs)-Math.abs(tb-rifMs);
              });
            }
            vtQui=cand[0]||null;
          }
          if((!fermateDati||!fermateDati.length)&&vt&&vt.fermate&&vt.fermate.length){
            fermateDati=vt.fermate.map(f=>({
              name:f.stazione,
              scheduledArrival:f.arrivo_teorico?new Date(f.arrivo_teorico).toISOString():null,
              scheduledDeparture:f.partenza_teorica?new Date(f.partenza_teorica).toISOString():null,
              arrival:(f.arrivoReale||f.arrivo_stimato)?new Date(f.arrivoReale||f.arrivo_stimato).toISOString():null,
              departure:(f.partenzaReale||f.partenza_stimata)?new Date(f.partenzaReale||f.partenza_stimata).toISOString():null,
              track:f.binarioEffettivoPartenzaDescrizione||f.binarioEffettivoArrivoDescrizione||null
            }));
            if(vtQui)fermataQui=fermateDati.find(f=>pulito(f.name)===pulito(vtQui.stazione))||fermateDati[0];
          }
        }catch(e){vt=null}
      }
      const arrProg=contesto.daFermata?(fermataQui?.scheduledArrival||t.place?.scheduledArrival):(g?.scheduledEndTime||t.scheduledEndTime);
      const arrReal=contesto.daFermata?(fermataQui?.arrival||t.place?.arrival):(g?.endTime||t.endTime);
      const partProg=contesto.daFermata?(fermataQui?.scheduledDeparture||t.place?.scheduledDeparture||contesto.orario):(g?.scheduledStartTime||t.scheduledStartTime||contesto.orario);
      const partReal=contesto.daFermata?(fermataQui?.departure||t.place?.departure):(g?.startTime||t.startTime);
      // orari VT sulla fermata corrente (ms epoch)
      const vtPartProg=vtQui?(vtQui.partenza_teorica||vtQui.programmata):null;
      const vtPartReal=vtQui?(vtQui.partenzaReale||vtQui.partenza_stimata||null):null;
      const vtArrProg=vtQui?(vtQui.arrivo_teorico||vtQui.programmata):null;
      const vtArrReal=vtQui?(vtQui.arrivoReale||vtQui.arrivo_stimato||null):null;
      const partProgU=vtPartProg?new Date(vtPartProg).toISOString():partProg;
      let partRealU=partReal;
      if(vtPartReal)partRealU=new Date(Math.max(vtPartReal,vtPartProg||vtPartReal)).toISOString();
      else if(vt&&vt.oraUltimoRilevamento&&vtPartProg&&Number(vt.ritardo)>0)
        partRealU=new Date(vtPartProg+Number(vt.ritardo)*60000).toISOString();
      const arrProgU=vtArrProg?new Date(vtArrProg).toISOString():arrProg;
      let arrRealU=arrReal;
      if(vtArrReal)arrRealU=new Date(Math.max(vtArrReal,vtArrProg||vtArrReal)).toISOString();
      else if(vt&&vt.oraUltimoRilevamento&&vtArrProg&&Number(vt.ritardo)>0)
        arrRealU=new Date(vtArrProg+Number(vt.ritardo)*60000).toISOString();
      const live=!!(g?.realTime||t.realTime||(vt&&(vt.oraUltimoRilevamento||vt.ritardo!=null)));
      // arricchisci la fermata corrente nello storico con orari reali del place/trip
      if(fermataQui){
        if(arrRealU&&!fermataQui.arrival)fermataQui.arrival=arrRealU;
        if(arrProgU&&!fermataQui.scheduledArrival)fermataQui.scheduledArrival=arrProgU;
        if(partRealU&&!fermataQui.departure)fermataQui.departure=partRealU;
        if(partProgU&&!fermataQui.scheduledDeparture)fermataQui.scheduledDeparture=partProgU;
        if(t.place){
          if(t.place.arrival&&!fermataQui.arrival)fermataQui.arrival=t.place.arrival;
          if(t.place.scheduledArrival&&!fermataQui.scheduledArrival)fermataQui.scheduledArrival=t.place.scheduledArrival;
          if(t.place.departure&&!fermataQui.departure)fermataQui.departure=t.place.departure;
          if(t.place.scheduledDeparture&&!fermataQui.scheduledDeparture)fermataQui.scheduledDeparture=t.place.scheduledDeparture;
        }
      }

      const riempiOrario=(el,prog,eff,consentAnticipo=false)=>{
        el.textContent='';
        if(!prog&&!eff){el.textContent='—';return}
        // Partenze: non anticipare. Arrivi: mostra anticipo reale.
        const eff2=consentAnticipo?(eff||prog):effettivoNonInAnticipo(prog,eff);
        const tProg=prog?Date.parse(prog):NaN,tEff=eff2?Date.parse(eff2):NaN;
        const scarto=(Number.isFinite(tProg)&&Number.isFinite(tEff))?Math.round((tEff-tProg)/60000):0;
        if(Number.isFinite(tProg)&&Number.isFinite(tEff)&&Math.abs(scarto)>=1){
          const sProg=document.createElement('span');sProg.className='oraProg';sProg.textContent=ora(prog);
          const sFreccia=document.createElement('span');sFreccia.className='oraFreccia';sFreccia.textContent='→';
          const sEff=document.createElement('span');
          sEff.className='oraEff '+(scarto>0?'ritardo':'anticipo');
          sEff.textContent=ora(eff2);
          el.append(sProg,sFreccia,sEff);
        }else{
          el.textContent=ora(prog||eff2);
        }
      };
      if(contesto.daFermata){
        const etichettaFermata=(contesto.fermata||fermataQui?.name||'FERMATA').toUpperCase();
        const nomeFinale=(g?.to?.name||t.to?.name||contesto.destinazione||'DESTINAZIONE').toUpperCase();
        const fineProg=g?.scheduledEndTime||t.scheduledEndTime;
        const fineReal=g?.endTime||t.endTime;
        // orari arrivo alla fermata corrente (non la destinazione finale)
        let arrQuiProg=arrProgU||fermataQui?.scheduledArrival||t.place?.scheduledArrival||arrProg;
        let arrQuiReal=arrRealU||fermataQui?.arrival||t.place?.arrival||arrReal;
        let partProgX=partProgU||partProg;
        let partRealX=partRealU||partReal;
        if(vtQui){
          const va=vtQui.arrivo_teorico||vtQui.programmata;
          const vr=vtQui.arrivoReale||vtQui.arrivo_stimato;
          const vp=vtQui.partenza_teorica||vtQui.programmata;
          const vpr=vtQui.partenzaReale||vtQui.partenza_stimata;
          if(va)arrQuiProg=new Date(va).toISOString();
          if(vr)arrQuiReal=new Date(vr).toISOString();
          else if(vt&&Number.isFinite(Number(vt.ritardo))&&va)
            arrQuiReal=new Date(va+Number(vt.ritardo)*60000).toISOString();
          if(vp)partProgX=new Date(vp).toISOString();
          if(vpr){
            const base=vp||vpr;
            partRealX=new Date(Math.max(Number(vpr),Number(base))).toISOString();
          }else if(vt&&Number.isFinite(Number(vt.ritardo))&&vp){
            const rit=Math.max(0,Number(vt.ritardo));
            partRealX=new Date(vp+rit*60000).toISOString();
          }
        }

        const tArrQui=Date.parse(arrQuiReal||arrQuiProg||'');
        const tPartQui=Date.parse(partRealX||partProgX||'');
        const adessoMs=Date.now();
        // mostra arrivo+partenza se abbiamo orario di arrivo alla fermata e la partenza non è già passata da >2 min
        const haArrivoQui=!!(arrQuiProg||arrQuiReal);
        const partenzaGiaFatta=Number.isFinite(tPartQui)&&tPartQui<adessoMs-120000;
        const mostraArrivoEPartenza=haArrivoQui&&!partenzaGiaFatta;
        arr.querySelector('small').textContent='ARRIVO A '+nomeFinale;
        riempiOrario(oraArr,fineProg,fineReal,true);
        part.querySelectorAll('.doppioRiga').forEach(x=>x.remove());
        if(mostraArrivoEPartenza){
          // Box sinistro: ARRIVO (freccia se ritardo) + PARTENZA sotto
          part.querySelector('small').textContent='ARRIVO A '+etichettaFermata;
          riempiOrario(oraPart,arrQuiProg,arrQuiReal,true);
          const riga=document.createElement('div');riga.className='doppioRiga';
          el('small','PARTENZA DA '+etichettaFermata,riga);
          const oraP2=el('strong','—',riga);
          riempiOrario(oraP2,partProgX,partRealX,false);
          part.append(riga);
        }else{
          part.querySelector('small').textContent='PARTENZA DA '+etichettaFermata;
          riempiOrario(oraPart,partProgX,partRealX);
        }
        const basePart=partRealX||partProgX||arrQuiReal||arrQuiProg;
        const baseFine=fineReal||fineProg;
        const minutiDaQui=basePart&&baseFine?Math.max(0,Math.round((Date.parse(baseFine)-Date.parse(basePart))/60000)):null;
        durataBox.textContent='⏱️ Tempo da qui a destinazione: '+(minutiDaQui!==null?durata(minutiDaQui):'non disponibile');
      }else{
        riempiOrario(oraPart,partProg,partReal);
        riempiOrario(oraArr,arrProg,arrReal);
        const baseInizio=partReal||partProg,baseFine=arrReal||arrProg;
        const minuti=baseInizio&&baseFine?Math.max(0,Math.round((Date.parse(baseFine)-Date.parse(baseInizio))/60000)):null;
        durataBox.textContent='⏱️ Tempo necessario: '+(minuti!==null?durata(minuti):'non disponibile');
      }
      // Posizione attuale: stima lungo il percorso + reverse geocode (strada)
      (async function aggiornaPosizione(){
        let velocitaKmh=null;
        const setPos=(titolo,dett)=>{posNome.textContent=titolo;const extra=(velocitaKmh&&velocitaKmh>15&&velocitaKmh<400)?(' · ~'+velocitaKmh+' km/h'):'';posDett.textContent=(dett||'')+extra;};
        const coordDi=f=>{
          if(!f)return null;
          const lat=f.lat??f.stop?.lat??f.latitude;
          const lon=f.lon??f.stop?.lon??f.longitude;
          if(lat==null||lon==null)return null;
          return [Number(lat),Number(lon)];
        };
        const tempoDi=f=>{
          const r=Date.parse(f.departure||f.arrival||'');
          const p=Date.parse(f.scheduledDeparture||f.scheduledArrival||'');
          return Number.isFinite(r)?r:(Number.isFinite(p)?p:null);
        };
        try{
          if(vt&&vt.stazioneUltimoRilevamento){
            const quando=vt.oraUltimoRilevamento?ora(vt.oraUltimoRilevamento):'';
            setPos(vt.stazioneUltimoRilevamento,
              (quando?'Rilevato alle '+quando:'Ultimo rilevamento ViaggiaTreno')
              +(Number.isFinite(Number(vt.ritardo))&&Number(vt.ritardo)?' · ritardo '+formattaScarto(Number(vt.ritardo)).testo:''));
            // continua comunque con stima strada se possibile, ma almeno abbiamo la stazione
          }
          if(!fermateDati.length&&!(vt&&vt.stazioneUltimoRilevamento)){setPos('Non disponibile','Nessuna fermata sulla corsa');return}
          if(!fermateDati.length){return}
          const adessoMs=Date.now();
          let iUlt=-1,iProx=-1;
          for(let i=0;i<fermateDati.length;i++){
            const tt=tempoDi(fermateDati[i]);
            if(tt!=null&&tt<adessoMs-60000)iUlt=i;
            else if(iProx<0)iProx=i;
          }
          let lat=null,lon=null,hint='';
          const arrivoDi=f=>Date.parse(f.arrival||f.scheduledArrival||f.departure||f.scheduledDeparture||'');
          const fermo=iProx>=0&&arrivoDi(fermateDati[iProx])<=adessoMs;
          if(fermo)iUlt=-1;
          const cUlt=iUlt>=0?coordDi(fermateDati[iUlt]):null;
          const cProx=iProx>=0?coordDi(fermateDati[iProx]):null;
          if(cUlt&&cProx&&iProx>iUlt){
            const t0=tempoDi(fermateDati[iUlt]),t1=arrivoDi(fermateDati[iProx]);
            let frac=0.5;
            if(t0!=null&&t1!=null&&t1>t0)frac=Math.min(0.98,Math.max(0.02,(adessoMs-t0)/(t1-t0)));
            lat=cUlt[0]+(cProx[0]-cUlt[0])*frac;
            lon=cUlt[1]+(cProx[1]-cUlt[1])*frac;
            hint='tra '+ (fermateDati[iUlt].name||'')+' e '+(fermateDati[iProx].name||'');
            if(t0!=null&&t1!=null&&t1>t0){
              const metri=map.distance(cUlt,cProx);
              const ore=(t1-t0)/3600000;
              if(ore>0.02&&metri>500)velocitaKmh=Math.round(metri/1000/ore);
            }
          }else if(cProx&&iUlt<0){
            lat=cProx[0];lon=cProx[1];hint=(fermo?'in stazione a ':'vicino a ')+(fermateDati[iProx].name||'partenza');
          }else if(cUlt){
            lat=cUlt[0];lon=cUlt[1];hint='presso '+(fermateDati[iUlt].name||'ultima fermata');
          }else{
            // prova geometria tratta
            const geom=g?.legGeometry||t.legGeometry||null;
            const punti=geom?.points?decodifica(geom.points,geom.precision||6):[];
            if(punti.length>=2){
              let frac=0.5;
              if(iUlt>=0&&iProx>iUlt){
                const t0=tempoDi(fermateDati[iUlt]),t1=tempoDi(fermateDati[iProx]);
                if(t0!=null&&t1!=null&&t1>t0)frac=Math.min(0.98,Math.max(0.02,(adessoMs-t0)/(t1-t0)));
                const base=iUlt/(Math.max(1,fermateDati.length-1));
                const span=(iProx-iUlt)/(Math.max(1,fermateDati.length-1));
                frac=base+span*frac;
              }
              const k=Math.min(punti.length-1,Math.max(0,Math.round((punti.length-1)*frac)));
              lat=punti[k][0];lon=punti[k][1];
              hint='stima sul tracciato';
            }
          }
          if(lat==null||lon==null){
            // ultimo fallback testuale fermate
            const u=iUlt>=0?fermateDati[iUlt]:null,p=iProx>=0?fermateDati[iProx]:null;
            if(u&&p)setPos('Tra '+(u.name||'…')+' e '+(p.name||'…'),'Coordinate fermate non disponibili per la strada');
            else setPos('Non disponibile','Serve almeno una fermata con coordinate');
            return;
          }
          setPos('Cerco la strada…',hint);
          const rev=await chiedi('/reverse',{lat:String(lat),lon:String(lon)});
          const titolo=rev.strada||rev.display||'Posizione stimata';
          const pezzi=[];
          if(rev.dettaglio)pezzi.push(rev.dettaglio);
          if(rev.citta)pezzi.push(rev.citta);
          if(hint)pezzi.push(hint);
          setPos(titolo,pezzi.filter(Boolean).join(' · '));
        }catch(e){
          setPos('Posizione non disponibile',(e&&e.message)?e.message:'errore geocoding');
        }
      })();
      let scartoMin=null;
      if(live){
        const scarti=[];
        // priorità: fermata corrente (quella da cui apri la scheda)
        if(fermataQui){
          const depP=fermataQui.scheduledDeparture,depR=fermataQui.departure;
          const arrP=fermataQui.scheduledArrival,arrR=fermataQui.arrival;
          if(depP&&depR)scarti.push(Math.round((Date.parse(depR)-Date.parse(depP))/60000));
          if(arrP&&arrR)scarti.push(Math.round((Date.parse(arrR)-Date.parse(arrP))/60000));
        }
        if(partProg&&partReal)scarti.push(Math.round((Date.parse(partReal)-Date.parse(partProg))/60000));
        if(arrProg&&arrReal)scarti.push(Math.round((Date.parse(arrReal)-Date.parse(arrProg))/60000));
        // se siamo a una fermata, preferisci lo scarto della partenza da qui;
        // se la partenza è in orario ma l'arrivo qui era in ritardo, mostra il ritardo all'arrivo
        if(fermataQui&&scarti.length){
          const depP=fermataQui.scheduledDeparture,depR=fermataQui.departure;
          if(depP&&depR){
            const d=Math.round((Date.parse(depR)-Date.parse(depP))/60000);
            scartoMin=d;
          }else{
            const arrP=fermataQui.scheduledArrival,arrR=fermataQui.arrival;
            if(arrP&&arrR)scartoMin=Math.round((Date.parse(arrR)-Date.parse(arrP))/60000);
            else scartoMin=scarti[0];
          }
          // se partenza in orario (±0) ma arrivo qui aveva ritardo, usa il ritardo arrivo
          if(scartoMin!==null&&Math.abs(scartoMin)<1){
            const arrP=fermataQui.scheduledArrival,arrR=fermataQui.arrival;
            if(arrP&&arrR){
              const a=Math.round((Date.parse(arrR)-Date.parse(arrP))/60000);
              if(Math.abs(a)>=1)scartoMin=a;
            }
          }
        }else if(scarti.length){
          scartoMin=scarti.reduce((a,b)=>Math.abs(b)>Math.abs(a)?b:a);
        }
      }
      const tArrMs=Date.parse(arrReal||arrProg||'');
      const tPartMs=Date.parse(partReal||partProg||'');
      const adesso=Date.now();
      // Progresso reale sulle fermate: ultima già passata vs fermata corrente
      let idxQui=-1,idxUltPass=-1;
      if(fermateDati.length){
        for(let i=0;i<fermateDati.length;i++){
          const f=fermateDati[i];
          const stesso=fermataQui&&((fermataQui.stopId&&f.stopId===fermataQui.stopId)||(fermataQui.name&&f.name===fermataQui.name));
          const perNome=stopTargetName&&pulito(f.name||'')===stopTargetName;
          if(stesso||perNome)idxQui=i;
          const tt=Date.parse(f.departure||f.arrival||f.scheduledDeparture||f.scheduledArrival||'');
          if(Number.isFinite(tt)&&tt<adesso-60000)idxUltPass=i;
        }
      }
      // ancora in arrivo a questa fermata se la fermata corrente non risulta ancora "passata"
      const ancoraInArrivo=contesto.daFermata&&idxQui>=0&&idxUltPass<idxQui;
      // in fermata / in partenza: fermata corrente già raggiunta e partenza imminente o in corso
      const inFermataOra=contesto.daFermata&&idxQui>=0&&idxUltPass>=idxQui
        &&Number.isFinite(tPartMs)&&tPartMs>=adesso-60000&&tPartMs<=adesso+20*60000;
      // scarto sull'ARRIVO alla fermata (prioritario se deve ancora arrivare)
      const scartoArrivoQui=(()=>{
        if(vtQui){
          const ap=vtQui.arrivo_teorico||vtQui.programmata;
          const ar=vtQui.arrivoReale||vtQui.arrivo_stimato;
          if(ap&&ar)return Math.round((ar-ap)/60000);
          if(Number.isFinite(Number(vt.ritardo)))return Number(vt.ritardo);
        }
        const ap=fermataQui?.scheduledArrival||t.place?.scheduledArrival||arrProg;
        const ar=fermataQui?.arrival||t.place?.arrival||arrReal;
        if(ap&&ar&&(live||ar!==ap))return Math.round((Date.parse(ar)-Date.parse(ap))/60000);
        if(scartoMin!==null&&Number.isFinite(scartoMin))return scartoMin;
        return null;
      })();
      let testo='Dati Stimati',colore='giallo';
      if(g?.cancelled||t.cancelled||contesto.cancellato||vt?.provvedimento===1){testo='Corsa soppressa';colore='rossoScuro'}
      else if(!live){testo='Dati Stimati';colore='giallo'}
      else if(isTreno&&contesto.daFermata&&Date.parse(arrRealU||'')<=adesso&&Date.parse(partRealU||'')>=adesso-60000&&Date.parse(partRealU||'')<=adesso+15*60000){
        const rit=Math.round((Date.parse(partRealU)-Date.parse(partProgU||partRealU))/60000);
        testo='In Partenza'+(rit>0?' · ritardo +'+durata(rit):'');colore=rit>0?'ritardo':'verde'
      }
      else if(inFermataOra&&!ancoraInArrivo){
        const scartoPart=scartoMin!==null&&Number.isFinite(scartoMin)?Math.max(0,scartoMin):null;
        const infoPart=scartoPart!==null?formattaScarto(scartoPart):null;
        testo=TX('In Partenza','Departing')+' ('+ora(tPartMs)+')';
        colore=infoPart&&infoPart.min>0?infoPart.classe:'verde';
        if(infoPart&&infoPart.min>0)testo=TX('In Partenza','Departing')+' · '+infoPart.testo;
      }
      else if(ancoraInArrivo||(contesto.daFermata&&!inFermataOra)){
        // deve ancora arrivare: stato su arrivo (ritardo / orario / anticipo)
        const sc=scartoArrivoQui!==null?scartoArrivoQui:(vt&&Number.isFinite(Number(vt.ritardo))?Number(vt.ritardo):null);
        if(sc!==null&&Number.isFinite(sc)){const info=formattaScarto(sc);testo=info.testo;colore=info.classe}
        else if(live){testo='In orario';colore='verde'}
        else{testo='In arrivo';colore='giallo'}
      }
      else if(vt&&Number.isFinite(Number(vt.ritardo))){const info=formattaScarto(Number(vt.ritardo));testo=info.testo;colore=info.classe}
      else if(scartoMin!==null&&Number.isFinite(scartoMin)){const info=formattaScarto(scartoMin);testo=info.testo;colore=info.classe}
      else if(vt&&!vt.fonte&&!vt.oraUltimoRilevamento){testo='Non partito';colore='rossoScuro'}
      else if(live){testo='In orario';colore='verde'}
      stato.textContent=testo;if(colore)stato.classList.add(colore);
      if(vt?.fonte_italo||vt?.compagnia==='Italo')fonte.textContent='Fonte: Italo · '+(vt.oraUltimoRilevamento?'ultimo aggiornamento '+ora(vt.oraUltimoRilevamento):(Number.isFinite(Number(vt.ritardo))?'ritardo '+vt.ritardo+' min':'orari live'));
      else if(vt?.oraUltimoRilevamento)fonte.textContent='Fonte: ViaggiaTreno · ultimo rilevamento alle '+ora(vt.oraUltimoRilevamento)+(vt.stazioneUltimoRilevamento?' a '+vt.stazioneUltimoRilevamento:'');
      else if(vt?.fonte)fonte.textContent='Stima da BusOne (orari NAP), non ufficiale';
      else if(g?.realTime)fonte.textContent='Fonte: Transitous · rilevazioni in tempo reale';
      else fonte.textContent='Fonte: Transitous · orari programmati, rilevazioni live non disponibili';
      mostraTab('info');
    }catch(e){
      if(!overlay.isConnected)return;
      stato.textContent='Dati non disponibili';stato.classList.add('giallo');
      oraPart.textContent=contesto.orario?ora(contesto.orario):'—';
      oraArr.textContent='—';durataBox.textContent='⏱️ Tempo necessario: non disponibile';
      posNome.textContent='Non disponibile';
      posDett.textContent='Dettagli corsa non recuperati';
      contenuto.textContent='Non è stato possibile recuperare i dettagli live. Sono mostrati solo i dati disponibili nella ricerca.';
      if(contesto.destinazione)el('p','Destinazione: '+contesto.destinazione,contenuto);
      fonte.textContent='Fonte: dati della fermata / planning';
    }
  })();
  // aggiornamento automatico scheda mentre è aperta
  clearInterval(timerScheda);
  timerScheda=setInterval(async()=>{
    if(!overlay.isConnected){clearInterval(timerScheda);return}
    try{
      let g=null;
      if(t.tripId){const risposta=await chiedi('/api/v6/trip',{tripId:t.tripId});g=risposta.legs?.find(x=>x.mode!=='WALK')||risposta.legs?.[0]||null}
      const arrProg=g?.scheduledEndTime||t.scheduledEndTime;
      const arrReal=g?.endTime||t.endTime;
      const partProg=g?.scheduledStartTime||t.scheduledStartTime||contesto.orario;
      const partReal=g?.startTime||t.startTime;
      const live=!!(g?.realTime||t.realTime);
      if(live){
        const scartoMin=(partProg&&partReal)?Math.round((Date.parse(partReal)-Date.parse(partProg))/60000):null;
        if(scartoMin!==null){const info=formattaScarto(scartoMin);stato.textContent=info.testo;stato.className='previewStato '+info.classe;}
        else {stato.textContent='In orario';stato.className='previewStato verde';}
        fonte.textContent='Fonte: Transitous · aggiornato alle '+new Date().toLocaleTimeString(LOCALE,{hour:'2-digit',minute:'2-digit',second:'2-digit'});
      }
    }catch(e){}
  },45000);
  chiudi.focus();
}
// Partenza effettiva: un mezzo non parte prima dell'orario programmato (al massimo in ritardo o in orario)
function partenzaEff(c){
  const sch=Date.parse(c.place?.scheduledDeparture||'');
  const re=Date.parse(c.place?.departure||'');
  const v=Number.isFinite(re)?re:sch;
  const base=Number.isFinite(v)?(Number.isFinite(sch)?Math.max(v,sch):v):Date.parse(c.place?.arrival||c.place?.scheduledArrival||'');
  return base
}
const FINESTRA_ARRIVO=20; // minuti: "In Arrivo" solo se l'arrivo reale cade entro questo tempo
// x: orari programmati (progArr, progPart) e reali/previsti (etaArr, etaPart) alla fermata, in millisecondi
function statoTreno(x,soloArrivi,adesso=Date.now()){
  const parte=soloArrivi?x.etaArr:(x.etaPart||x.etaArr),arriva=x.etaArr||x.etaPart,prog=x.etaArr?x.progArr:x.progPart;
  const rit=Number.isFinite(arriva-prog)?Math.round((arriva-prog)/60000):0;
  const m=Math.round((parte-adesso)/60000),fino=(arriva-adesso)/60000;
  let testo,classe='';
  if(parte<adesso-180000)testo=TX('Già passato');
  else if(!soloArrivi&&((x.etaArr&&x.etaArr<=adesso&&x.etaArr<parte&&parte<=adesso+15*60000)||(parte<=adesso+120000&&(!x.etaArr||x.etaArr<=adesso+60000)))){testo=TX('In Partenza');classe='inPartenza'}
  else if(fino>=-1&&fino<=FINESTRA_ARRIVO){testo=TX('In Arrivo');classe='inArrivo'}
  else if(rit>=1){testo=TX('In ritardo','Late')+' +'+durata(rit);classe='inRitardo'}
  else testo=m<1?'ora':m<=90?TX('tra ','in ')+durata(m):ora(parte);
  return{testo,classe,quando:parte,oraTesto:classe==='inArrivo'?TX('arrivo ','arrival ')+ora(arriva):ora(parte)}
}
// Orari reali della fermata selezionata presi da ViaggiaTreno (o BusOne); null se non c'è tracking
async function orariRealiFermata(c,stazione,x){
  const numero=String(c.tripShortName||c.displayName||c.routeShortName||'').match(/\d+/)?.[0];
  const riferimento=x.progArr||x.progPart;
  if(!numero||!riferimento)return null;
  const corse=await chiedi('/treno',{n:numero});
  const qui=pulito(stazione.name);
  for(const corsa of corse){
    const f=(corsa.fermate||[]).find(f=>{
      const n=pulito(f.stazione),t=msO(f.arrivo_teorico||f.partenza_teorica||f.programmata);
      return n&&(n===qui||(Math.min(n.length,qui.length)>=6&&(n.includes(qui)||qui.includes(n))))&&Math.abs(t-riferimento)<=15*60000
    });
    if(!f)continue;
    const rit=Number(corsa.ritardo)||0;
    if(!(corsa.oraUltimoRilevamento||corsa.fonte||f.arrivoReale||rit))return null;
    const pa=msO(f.arrivo_teorico),pp=msO(f.partenza_teorica);
    const etaArr=msO(f.arrivoReale)||msO(f.arrivo_stimato)||(pa?pa+rit*60000:null);
    const etaPart=msO(f.partenzaReale)||msO(f.partenza_stimata)||(pp?Math.max(pp,pp+rit*60000,etaArr||0):null);
    return{progArr:pa,progPart:pp,etaArr,etaPart}
  }
  return null
}
function scriviSeCambia(e,testo){if(e.dataset.testo!==testo){e.dataset.testo=testo;e.textContent=testo}e.hidden=!testo}
function disegnaRiga(em,testo,classe,sotto,stima=false){
  const firma=JSON.stringify([testo,classe,sotto,stima]);
  if(em.dataset.firma===firma)return;
  em.dataset.firma=firma;em.textContent=testo;em.className=classe;
  el('small',sotto,em);if(stima)aggiungiInfoDatiStimati(em)
}
function apri(s){
  fermata=s;salvaRicerca({id:'f:'+s.id,tipo:'fermata',nome:nome(s),stop:{id:s.id,name:s.name,lat:s.lat,lon:s.lon,areas:s.areas||[]}});
  const mia=nuovaVista();map.flyTo([s.lat,s.lon],16);
  let tabellone=null;
  L.marker([s.lat,s.lon]).addTo(segni).bindPopup(document.createTextNode(s.name));
  const aggiorna=async()=>{
    try{
      const modo=$('tipo').value;
      const {quando:T,arrivo}=momento();
      const orario=c=>{
        const arr=Date.parse(c.place?.arrival||c.place?.scheduledArrival||'');
        return arrivo&&Number.isFinite(arr)?arr:partenzaEff(c)
      };
      let dati={stopId:s.id,n:80,language:LANG,time:T.toISOString()};
      let fineGiorno=null,inizioGiorno=null;
      let sogliaPrimi=null;
      if(modo==='primi'||modo==='ultimi'){
        const base=new Date();
        if(modo==='primi'){
          sogliaPrimi=base;
          inizioGiorno=base;
          fineGiorno=new Date(base.getFullYear(),base.getMonth(),base.getDate()+1,23,59,59,999);
          dati={stopId:s.id,n:80,language:LANG,time:sogliaPrimi.toISOString(),direction:'LATER'};
        }else{
          inizioGiorno=new Date(base.getFullYear(),base.getMonth(),base.getDate()+1,0,0,0,0);
          fineGiorno=new Date(base.getFullYear(),base.getMonth(),base.getDate()+1,23,59,59,999);
          dati={stopId:s.id,n:80,language:LANG,time:fineGiorno.toISOString(),direction:'EARLIER'};
        }
      }else if(arrivo){
        dati.arriveBy=true;dati.direction='EARLIER';
      }
      const d=await chiedi('/api/v6/stoptimes',dati);
      if(mia!==vista)return;
      const corseDisponibili=[...(d.stopTimes||[])];
      try{
        const tabItalo=await chiedi('/italo-board',{name:s.name,lat:s.lat,lon:s.lon});
        const righeItalo=arrivo?tabItalo.arrivi:tabItalo.partenze;
        for(const x of righeItalo||[]){
          const tempi=arrivo?{scheduledArrival:x.programmata,arrival:x.prevista}:{scheduledDeparture:x.programmata,departure:x.prevista};
          const inArrivoItalo=(tabItalo.arrivi||[]).find(y=>String(y.numero)===String(x.numero));
          corseDisponibili.push({mode:'RAIL',displayName:'Italo '+x.numero,routeShortName:'Italo',tripShortName:String(x.numero),
            headsign:x.destinazione,agencyName:'Italo',realTime:true,scheduledStartTime:x.programmata,
            startTime:x.prevista||x.programmata,place:{stopId:s.id,...tempi},
            italoBoard:true,italoDelayMin:x.ritardo,italoPlatform:x.binario,italoInfo:x.informazioni,
            italoArrivoPrevisto:inArrivoItalo?.prevista||null,italoArrivoRitardo:inArrivoItalo?.ritardo||0});
        }
      }catch(e){}
      adattaMobile(true);
      const da=arrivo?T-3600000:+T,fino=da+3600000,aziende=new Map();
      const calcolaCorse=live=>{
        const lista=corseDisponibili.filter(c=>{
          const t=orario(c);
          if(!Number.isFinite(t))return false;
          if(live&&!c.realTime)return false;
          if(modo==='primi')return t>=sogliaPrimi.getTime();
          if(modo==='ultimi')return t>=inizioGiorno.getTime()&&t<=fineGiorno.getTime();
          return t>=da-60000&&t<=fino;
        }).sort((x,y)=>orario(x)-orario(y))
          .filter((c,i,tutte)=>!tutte.slice(0,i).some(p=>p.headsign===c.headsign&&stessoMezzo(c,p,orario(c),orario(p))));
        return modo==='primi'?lista.slice(0,10):modo==='ultimi'?lista.slice(-10):lista
      };
      let corse=calcolaCorse($('soloLive').checked),notaFiltro='';
      if(!corse.length&&$('soloLive').checked){
        const tutte=calcolaCorse(false);
        if(tutte.length){
          corse=tutte;$('soloLive').checked=false;aggiornaFiltri();
          notaFiltro=TX('Nessun mezzo confermato: "Mezzi Confermati" disattivato automaticamente. Ecco i primi mezzi disponibili.','No confirmed vehicles: "Confirmed vehicles" turned off automatically. Here are the first available departures.');
          mostraNotifica(notaFiltro);
        }
      }
      if(!tabellone?.lista.isConnected){
        out.textContent='';
        const testa=el('div','',out,'testa');el('h2',nome(s),testa);
        tabellone={distanza:el('span','',testa),nota:el('p','',out,'reale'),vuoto:el('p','',out),lista:el('div','',out),biglietti:el('div','',out),righe:new Map()}
      }
      const {distanza,nota,vuoto,lista,biglietti,righe}=tabellone;
      scriviSeCambia(distanza,km(s));
      scriviSeCambia(nota,modo==='primi'?'Primi 10 mezzi utili dopo le '+ora(sogliaPrimi)
        :modo==='ultimi'?'Ultimi 10 mezzi di '+inizioGiorno.toLocaleDateString(LOCALE,{weekday:'long',day:'numeric',month:'long'}):'');
      scriviSeCambia(vuoto,corse.length?'':$('soloLive').checked?'Nessun mezzo confermato in diretta. Togli la spunta per vedere gli orari.':'Nessun passaggio trovato.');
      const visibili=new Set(),attese=[];
      for(const c of corse){
        if(c.agencyName)aziende.set(c.agencyName,c.agencyUrl);
        const [icona,tipo,classe]=mezzo(c.mode);
        const tArr=Date.parse(c.place?.arrival||c.place?.scheduledArrival||'');
        const tPart=partenzaEff(c),adesso=Date.now();
        const oraMostrata=Number.isFinite(tPart)?tPart:tArr;
        let chiave=(c.tripId||c.displayName||c.routeShortName)+'|'+(c.place?.scheduledDeparture||c.place?.scheduledArrival||c.scheduledStartTime||'')+'|'+(c.headsign||'');
        while(visibili.has(chiave))chiave+='+';
        visibili.add(chiave);
        let riga=righe.get(chiave);
        if(!riga){
          const r=el('div','',lista,'riga '+classe+' cliccabile');r.tabIndex=0;r.setAttribute('role','button');r.title='Apri la scheda completa del mezzo';
          el('span',icona,r,'icona');
          const testo=el('div','',r,'testo');el('strong',tipo+', linea '+(c.displayName||c.routeShortName||'non indicata'),testo);
          el('small','per '+(c.headsign||'destinazione non indicata'),testo);
          riga={r,em:el('em','',r),live:null};righe.set(chiave,riga)
        }
        const {r,em}=riga;
        const apriDettaglio=()=>apriSchedaMezzo(r,c,{fermata:s.name,stopId:s.id,daFermata:true,orario:oraMostrata,destinazione:c.headsign,linea:c.displayName||c.routeShortName,mode:c.mode,cancellato:c.cancelled||c.place.cancelled});
        r.onclick=apriDettaglio;r.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();apriDettaglio()}};
        if(c.cancelled||c.place?.cancelled){r.dataset.quando=oraMostrata;disegnaRiga(em,'Soppresso','','orario '+ora(oraMostrata))}
        else if(classe!=='treno'){
          const min=Math.round((tPart-adesso)/60000),via=Date.parse(c.tripFrom?.departure||c.tripFrom?.scheduledDeparture);
          const inPartenza=!arrivo&&tPart<=adesso+120000&&tPart>=adesso-180000&&(!Number.isFinite(tArr)||tArr<=adesso+60000);
          const testo=inPartenza?'In Partenza':tPart<adesso-180000?'Già passato':min<1?'ora':min<=90?'tra '+durata(min):ora(tPart);
          r.dataset.quando=oraMostrata;
          disegnaRiga(em,testo,inPartenza?'inPartenza':c.realTime?'':'datiStimati',
            !c.realTime?TX('Dati Stimati, orario ','Estimated data, schedule ')+ora(oraMostrata):via>adesso?'NON PARTITO':'in diretta, '+ora(oraMostrata),!c.realTime)
        }else{
          const ms=v=>Date.parse(v||'')||null;
          const x={progArr:ms(c.place?.scheduledArrival),progPart:ms(c.place?.scheduledDeparture),etaArr:ms(c.place?.arrival||c.place?.scheduledArrival),etaPart:ms(c.place?.departure||c.place?.scheduledDeparture)};
          if(c.italoBoard&&!arrivo){
            const prevista=ms(c.italoArrivoPrevisto);
            x.etaArr=prevista;x.progArr=prevista?prevista-(Number(c.italoArrivoRitardo)||0)*60000:null
          }
          const mostraStato=(dati,live)=>{
            const st=statoTreno(dati,arrivo);
            r.dataset.quando=st.quando||'';
            disegnaRiga(em,st.testo,st.classe||(live?'':'datiStimati'),live?'in diretta, '+st.oraTesto:TX('Dati Stimati, orario ','Estimated data, schedule ')+st.oraTesto,!live)
          };
          // finché arrivano i dati nuovi restano quelli in diretta già ricevuti
          if(riga.live)mostraStato(riga.live,true);else mostraStato(x,c.realTime);
          const t=x.progArr||x.progPart;
          if(!c.italoBoard&&t>adesso-6*3600000&&t<adesso+90*60000)
            attese.push(orariRealiFermata(c,s,x).then(v=>{riga.live=v;if(em.isConnected)mostraStato(v||x,v?true:c.realTime)}).catch(()=>{}));
        }
      }
      for(const [chiave,riga] of righe)if(!visibili.has(chiave)){riga.r.remove();righe.delete(chiave)}
      // sposta solo le righe fuori posto: chi è in ritardo scende
      const riordina=()=>{if(mia!==vista||!lista.isConnected)return;
        [...lista.children].sort((a,b)=>a.dataset.quando-b.dataset.quando).forEach((r,i)=>{if(lista.children[i]!==r)lista.insertBefore(r,lista.children[i])})};
      riordina();Promise.all(attese).then(riordina);
      const firma=[...aziende].join('|');
      if(biglietti.dataset.firma!==firma){biglietti.dataset.firma=firma;biglietti.textContent='';for(const [az,url] of aziende)biglietto(biglietti,az,url)}
    }catch(e){if(mia===vista&&!tabellone?.lista.isConnected)errore(e)}
  };
  el('p','Carico la fermata…');aggiorna();if($('tipo').value==='ora')timer=setInterval(aggiorna,60000)
}
function decodifica(testo,precisione){
  const f=10**precisione,punti=[];let i=0,lat=0,lon=0;
  const leggi=()=>{let r=0,m=1,b;do{b=testo.charCodeAt(i++)-63;r+=(b&31)*m;m*=32}while(b>=32);return r%2?-(r+1)/2:r/2};
  while(i<testo.length){lat+=leggi();lon+=leggi();punti.push([lat/f,lon/f])}
  return punti
}
let tracciato=null;
function disegna(geometria,fermate){
  if(tracciato)segni.removeLayer(tracciato);
  tracciato=L.layerGroup().addTo(segni);
  const punti=geometria?.points?decodifica(geometria.points,geometria.precision||6):fermate.map(f=>[f.lat,f.lon]);
  L.polyline(punti,{color:'#14233b',weight:5}).addTo(tracciato);
  for(const f of fermate)L.circleMarker([f.lat,f.lon],{radius:5,color:'#f2a900',fillOpacity:1}).bindTooltip(document.createTextNode(f.name)).addTo(tracciato);
  map.flyToBounds(punti,{padding:[50,50]})
}
function stessoMezzo(x,y,ora1,ora2){
  const ms=v=>typeof v==='number'?v:Date.parse(v);
  const treno=mezzo(x.mode)[2]==='treno';
  const id=t=>treno?String(t.tripShortName||t.displayName||t.routeShortName||'').match(/\d+/)?.[0]:t.displayName||t.routeShortName;
  return mezzo(x.mode)[1]===mezzo(y.mode)[1]&&id(x)===id(y)&&Math.abs(ms(ora1)-ms(ora2))<=(treno?900000:180000)
}
function doppione(g,h){
  const x=g.legs.filter(t=>t.mode!=='WALK'),y=h.legs.filter(t=>t.mode!=='WALK');
  return x.length>0&&x.length===y.length&&x.every((t,i)=>stessoMezzo(t,y[i],t.scheduledStartTime||t.startTime,y[i].scheduledStartTime||y[i].startTime))
}
$('soloLive').onchange=()=>{if(fermata)apri(fermata);else if(!$('viaggio').hidden&&$('a').scelta)$('viaggio').requestSubmit()};
function numeroLinea(t){
  const [,tipo,classe]=mezzo(t.mode);
  if(classe==='treno')return[(t.routeShortName||'Treno').replace(/^R(?=$| |\d)/,'Reg'),t.tripShortName].filter(Boolean).join(' ');
  return(tipo==='Bus'?'Linea ':tipo+' ')+(t.displayName||t.routeShortName||'non indicata')
}
function prezzo(d,mezzi){
  const gruppi=new Map();
  for(const t of mezzi){
    const tariffe=d.fareTransfers?.[t.fareTransferIndex]?.effectiveFareLegProducts?.[t.effectiveFareLegIndex];
    const voci=(tariffe||[]).flat(2).filter(p=>p&&p.amount>0);
    if(!voci.length)return'';
    gruppi.set(t.fareTransferIndex+'-'+t.effectiveFareLegIndex,voci.reduce((x,y)=>y.amount<x.amount?y:x))
  }
  const voci=[...gruppi.values()];
  return'Biglietto da '+voci.reduce((n,p)=>n+p.amount,0).toLocaleString(LOCALE,{style:'currency',currency:voci[0].currency||'EUR'})
}
const pulito=x=>(x||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toUpperCase().replace(/\bC\.\s?LE\b/g,'CENTRALE').replace(/\b(SANTA|SANTO|SAN)\b/g,'S').replace(/[^A-Z0-9]/g,'');
async function trenoLive(t){
  const numero=String(t.tripShortName||t.displayName||t.routeShortName||'').match(/\d+/)?.[0];
  if(!numero)return null;
  const corse=await chiedi('/treno',{n:numero});
  const partenza=Date.parse(t.scheduledStartTime||t.startTime),origine=pulito(t.from?.name),destinazione=pulito(t.to?.name);
  if(!Number.isFinite(partenza)||!origine)return null;
  const compatibile=(a,b)=>{const x=pulito(a),y=pulito(b);return !!x&&!!y&&(x===y||(Math.min(x.length,y.length)>=6&&(x.includes(y)||y.includes(x))))};
  const candidati=[];
  for(const c of corse){
    const fermate=c.fermate||[];
    const qui=fermate.find(f=>pulito(f.stazione)===origine)||fermate.find(f=>compatibile(f.stazione,origine));
    const teorica=qui&&(qui.partenza_teorica||qui.programmata),scarto=teorica?Math.abs(teorica-partenza):Infinity;
    if(!teorica||scarto>=900000)continue;
    const trattaCompatibile=fermate.some(f=>compatibile(f.stazione,destinazione));
    candidati.push({c,qui,teorica,punteggio:scarto+(trattaCompatibile?0:300000)})
  }
  candidati.sort((a,b)=>a.punteggio-b.punteggio);
  const migliore=candidati[0];return migliore?{c:migliore.c,qui:migliore.qui,teorica:migliore.teorica}:null
}
function orarioTreno({c,qui,teorica},t,scheda){
  if(scheda.querySelectorAll('.stato').length!==1)return;
  const meta=c.fermate.find(f=>pulito(f.stazione)===pulito(t.to.name));if(!meta)return;
  const arrivo=meta.arrivo_teorico||meta.programmata,scarto=(c.ritardo||0)*60000;
  const parte=qui.partenzaReale||(c.oraUltimoRilevamento||c.fonte?teorica+Math.max(0,scarto):null);
  const arriva=meta.arrivoReale||meta.arrivo_stimato||(c.oraUltimoRilevamento?arrivo+scarto:null);
  const diff=x=>{const m=Math.round(x/60000);return m?durata(Math.abs(m))+(m>0?' di ritardo':' di anticipo'):'puntuale'};
  scheda.querySelector('.orario').textContent=ora(teorica)+' → '+ora(arrivo);
  const prossima=c.oraUltimoRilevamento&&c.fermate.find(f=>!f.arrivoReale&&!f.partenzaReale&&!f.effettiva);
  scheda.querySelector('.reale').textContent=arriva?frase('Treno',arriva-arrivo,prossima&&[prossima.stazione,prossima.programmata+scarto],[meta.stazione,arriva]):'Il treno non è ancora partito.'
}
function frase(tipo,scarto,prossima,finale){
  const m=Math.round(scarto/60000),stato=m>0?'in ritardo di '+durata(m):m<0?'in anticipo di '+durata(-m):'in orario';
  let testo=(tipo==='Metro'?'La metro':'Il '+tipo.toLowerCase())+' è '+stato+'.';
  if(prossima&&prossima[0]!==finale[0])testo+=' Arrivo stimato alla prossima fermata ('+prossima[0]+') alle '+ora(prossima[1])+'.';
  return testo+' Arrivo stimato alla tua fermata finale ('+finale[0]+') alle '+ora(finale[1])+'.'
}
function orariFermata(box,x,rit,partito){
  const passata=!!(x.arrivoReale||x.partenzaReale);
  for(const [nomeV,prog,reale,stimato,riparte] of[
    [TX('Arrivo','Arrival'),msO(x.arrivo_teorico),msO(x.arrivoReale),msO(x.arrivo_stimato),false],
    [TX('Partenza','Departure'),msO(x.partenza_teorica),msO(x.partenzaReale),msO(x.partenza_stimata),true]]){
    if(!prog)continue;
    let val=reale||stimato||(partito&&!passata?prog+(rit||0)*60000:null);
    if(val&&!reale&&riparte)val=Math.max(val,prog);
    let testo=nomeV+' '+ora(prog),classe='';
    if(val){
      const m=Math.round((val-prog)/60000);
      if(m)testo+=' → '+ora(val);
      testo+=' · '+(m>0?durata(m)+TX(' di ritardo',' late'):m<0?durata(-m)+TX(' di anticipo',' early'):TX('in orario','on time'));
      if(!reale)testo+=' ('+TX('previsto','expected')+')';
      classe=m>0?'tardi':m<0?'presto':''
    }else testo+=' · '+(passata?TX('non rilevato','not recorded'):TX('da timetable','timetable'));
    el('div',testo,box,classe)
  }
}
const daTransitous=(f,live)=>({stazione:f.name||f.stop?.name||'Fermata',
  arrivo_teorico:msO(f.scheduledArrival),partenza_teorica:msO(f.scheduledDeparture),
  arrivo_stimato:live?msO(f.arrival):null,partenza_stimata:live?msO(f.departure):null});
function voce(nomeVoce,prog,reale,fatto){
  if(!prog)return'';
  const m=reale?Math.round((reale-prog)/60000):0;
  const esito=!reale?'':m>0?' → '+ora(reale)+', +'+m+' min ritardo':m<0?' → '+ora(reale)+', '+m+' min anticipo':', in orario';
  return nomeVoce+' '+ora(prog)+esito+(reale&&!fatto&&m!==0?' (stima)':'')
}
async function storico(box,t,treno){
  box.textContent='Carico lo storico…';
  try{
    let c=null;
    if(treno){
      const numero=String(t.tripShortName||t.displayName||t.routeShortName||'').match(/\d+/)?.[0];
      try{
        const corse=numero?await chiedi('/treno',{n:numero}):[];
        const ha=(x,n)=>(x.fermate||[]).some(f=>pulito(f.stazione)===pulito(n));
        c=corse.find(x=>ha(x,t.from.name)&&ha(x,t.to.name))
      }catch(e){}
    }
    let fermate,fonte,rit=0,partito=false;
    if(c){
      fermate=c.fermate;rit=c.ritardo||0;partito=!!c.oraUltimoRilevamento;
      fonte=c.fonte?'Stima da BusOne (orari NAP), non ufficiale':'Fonte: ViaggiaTreno'
    }else{
      const g=(await chiedi('/api/v6/trip',{tripId:t.tripId})).legs[0];
      fermate=[g.from,...(g.intermediateStops||[]),g.to].map(f=>daTransitous(f,g.realTime));
      fonte=g.realTime?'Fonte: Transitous, orari previsti e non rilevati':'Dati Stimati: orari da timetable'
    }
    box.textContent='';el('small',fonte,box);
    for(const f of fermate){
      const v=el('div','',box,'fermataStorico');
      el('strong',(f.arrivoReale||f.partenzaReale?'✅ ':'⬜ ')+f.stazione,v);
      orariFermata(v,f,rit,partito);
      const bin=f.binarioEffettivoPartenzaDescrizione||f.binarioEffettivoArrivoDescrizione;
      if(bin)el('div','Binario '+bin,v)
    }
  }catch(e){box.textContent='Storico non disponibile: '+e.message}
}
function pulsanteStorico(tratta,lista,t,treno){
  const b=el('button',TX('🕘 Fermate','🕘 Stops'),tratta),box=el('div','',tratta);box.hidden=true;
  tratta.insertBefore(b,lista);
  b.onclick=()=>{box.hidden=!box.hidden;b.textContent=box.hidden?TX('🕘 Fermate','🕘 Stops'):TX('✕ Fermate','✕ Stops');if(!box.hidden)storico(box,t,treno)}
}
function avviso(lista,testo){
  const v=lista.querySelector('.avviso')||el('li','',lista,'avviso');v.textContent='ViaggiaTreno: '+testo
}
function mostraTreno({c,qui,teorica},mostra,lista){
  if(c.fonte==='BusOne'){
    const parte=qui.partenza_stimata||teorica,min=Math.round((parte-Date.now())/60000),rit=Math.round((parte-teorica)/60000);
    if(min<0)mostra('Già passato');
    else if(rit>0)mostra('In ritardo +'+durata(rit)+' · '+durata(min),rit>=60?'ritardoGrave':'ritardo');
    else if(rit<0)mostra('-'+durata(-rit)+' in anticipo','anticipo');
    else mostra(durata(min)+', in orario','verde');
    lista.textContent='';
    for(const f of c.fermate){const li=el('li',f.stazione,lista);orariFermata(li,f,c.ritardo,false)}
    el('li','Stima da BusOne (orari NAP), non ufficiale',lista);return
  }
  const rilevato=c.oraUltimoRilevamento,prevista=qui.partenzaReale||teorica+Math.max(0,c.ritardo||0)*60000;
  const min=Math.round((prevista-Date.now())/60000),ritardo=Math.round((prevista-teorica)/60000);
  if(c.provvedimento===1||qui.actualFermataType===3)mostra('Soppresso','rossoScuro');
  else if(qui.partenzaReale||min<0&&rilevato)mostra('Già passato');
  else if(!rilevato)mostra('Non partito','rossoScuro');
  else if(ritardo>=60)mostra('In ritardo +'+durata(ritardo)+' · '+durata(Math.max(0,min)),'ritardoGrave');
  else if(ritardo>=1)mostra('In ritardo +'+durata(ritardo)+' · '+durata(Math.max(0,min)),'ritardo');
  else if(qui.arrivo_teorico&&Math.round(((qui.arrivoReale||qui.arrivo_teorico+(c.ritardo||0)*60000)-qui.arrivo_teorico)/60000)<=-1)
    mostra('-'+durata(-Math.round(((qui.arrivoReale||qui.arrivo_teorico+c.ritardo*60000)-qui.arrivo_teorico)/60000))+' in anticipo','anticipo');
  else mostra(durata(Math.max(0,min))+', in orario','verde');
  lista.textContent='';
  for(const f of c.fermate){
    const li=el('li',(f.arrivoReale||f.partenzaReale?'✅ ':'⬜ ')+f.stazione,lista);
    orariFermata(li,f,c.ritardo,!!rilevato);
    const binario=f.binarioEffettivoPartenzaDescrizione||f.binarioEffettivoArrivoDescrizione,previsto=f.binarioProgrammatoPartenzaDescrizione||f.binarioProgrammatoArrivoDescrizione;
    if(binario||previsto)el('div',binario?'Binario '+binario:'Binario previsto '+previsto,li)
  }
  if(rilevato)el('li','📝 Ultimo rilevamento alle '+ora(rilevato)+' presso '+c.stazioneUltimoRilevamento,lista)
}
async function segui(box,t,mia,lista,treno){
  let giro,dati=null;
  const mostra=(testo,colore='')=>{
    const stimato=testo==='Dati Stimati';
    if(stimato){
      const m=Math.round((Date.parse(t.startTime)-Date.now())/60000);
      testo=m<-3?'Già passato':TX('Dati Stimati','Estimated data')+(m>0?' · '+TX('tra ','in ')+durata(m):'');colore='giallo'
    }
    box.textContent=testo;box.className='stato '+colore;box.dataset.vivo=stimato||testo==='Già passato'?'':'1';
    const info=box.nextElementSibling;
    if(info?.classList.contains('infoDatiLive')){info.hidden=!stimato;if(!stimato&&info.nextElementSibling)info.nextElementSibling.hidden=true}
    const scheda=box.closest('.scheda');
    scheda.hidden=$('soloLive').checked&&!['primi','ultimi'].includes($('tipo').value)&&![...scheda.querySelectorAll('.stato')].some(b=>b.dataset.vivo!=='');
    scheda.previousElementSibling.hidden=scheda.hidden
  };
  const aggiorna=async()=>{
    if(mia!==vista||!box.isConnected)return clearInterval(giro);
    if(treno){
      try{const v=await trenoLive(t);if(v){orarioTreno(v,t,box.closest('.scheda'));return mostraTreno(v,mostra,lista)}if(!t.italoBoard)avviso(lista,'treno non trovato')}catch(e){if(!t.italoBoard)avviso(lista,'non raggiungibile, '+e.message)}
    }
    if(treno&&t.italoBoard){
      const ritardo=Math.max(Number(t.italoDelayMin)||0,Number(t.italoArrivalDelayMin)||0),min=Math.round((Date.parse(t.startTime)-Date.now())/60000);
      if(min<-3)mostra('Già passato');
      else if(ritardo>=60)mostra('In ritardo +'+durata(ritardo)+' · parte tra '+durata(Math.max(0,min)),'ritardoGrave');
      else if(ritardo>0)mostra('In ritardo +'+durata(ritardo)+' · parte tra '+durata(Math.max(0,min)),'ritardo');
      else if(min<=0)mostra('In Partenza','verde');
      else mostra(durata(min)+', in orario','verde');
      return
    }
    try{if(t.tripId)dati=(await chiedi('/api/v6/trip',{tripId:t.tripId})).legs[0]}catch(e){dati=null}
    const fermate=dati?[dati.from,...(dati.intermediateStops||[]),dati.to]:[];
    const qui=fermate.find(f=>f.stopId===t.from.stopId)||fermate.find(f=>f.name===t.from.name);
    const arrivoStimato=qui?.arrival||qui?.departure||t.startTime;
    const arrivoProgrammato=qui?.scheduledArrival||qui?.scheduledDeparture||t.scheduledStartTime||t.startTime;
    let prevista=Date.parse(arrivoStimato);const orario=Date.parse(arrivoProgrammato);
    const min=Math.round((prevista-Date.now())/60000),ritardo=Math.round((prevista-orario)/60000);
    const inDiretta=dati?dati.realTime:t.realTime;
    const scheda=box.closest('.scheda');
    if(inDiretta&&scheda.querySelectorAll('.stato').length===1){
      const fine=fermate.find(f=>f.stopId===t.to.stopId),dopo=fermate.find(f=>Date.parse(f.arrival)>Date.now());
      const arriva=fine?.arrival||t.endTime,previsto=fine?.scheduledArrival||t.scheduledEndTime||t.endTime;
      scheda.querySelector('.reale').textContent=frase(mezzo(t.mode)[1],Date.parse(arriva)-Date.parse(previsto),dopo&&Date.parse(dati.startTime)<Date.now()&&[dopo.name,dopo.arrival],[fine?.name||t.to.name,arriva])
    }
    if(dati?.cancelled||qui?.cancelled)mostra('Soppresso','rossoScuro');
    else if(!inDiretta)mostra('Dati Stimati');
    else if(min<-3||(treno&&min<0))mostra('Già passato');
    else if(min<=0)mostra('In Partenza','verde');
    else if(dati&&Date.parse(dati.startTime)>Date.now())mostra('Non partito','rossoScuro');
    else if(ritardo>=60)mostra('In ritardo +'+durata(ritardo)+' · arriva tra '+durata(Math.max(0,min)),'ritardoGrave');
    else if(ritardo>=1)mostra('In ritardo +'+durata(ritardo)+' · arriva tra '+durata(Math.max(0,min)),'ritardo');
    else if(ritardo<=-1)mostra('In anticipo di '+durata(-ritardo)+' · arriva tra '+durata(Math.max(0,min)),'anticipo');
    else mostra(durata(min)+', in orario','verde')
  };
  giro=setInterval(aggiorna,60000);aggiorna()
}
const veicoli=L.layerGroup().addTo(map);let giroBus;
let busInCorso=false,busDaRifare=false;
async function mostraBus(){
  if(!$('busMappa').checked)return;
  if(map.getZoom()<11){veicoli.clearLayers();$('busStato').textContent='Ingrandisci la mappa per vedere i bus';return}
  if(busInCorso){busDaRifare=true;return}
  busInCorso=true;
  try{
    const area=map.getBounds().pad(.2);
    const risposta=await chiedi('/bus',{s:area.getSouth(),o:area.getWest(),n:area.getNorth(),e:area.getEast()});if(!$('busMappa').checked)return;
    veicoli.clearLayers();const lista=risposta.mezzi;
    const freschi=lista.filter(b=>(!b.ora||Date.now()/1000-b.ora<300)).slice(0,400);
    for(const b of freschi){
      const segno=document.createElement('span');segno.className='bus';segno.textContent='\uD83D\uDE8C '+b.linea;
      const m=L.marker([b.lat,b.lon],{icon:L.divIcon({html:segno,className:'',iconSize:null})}).addTo(veicoli);
      m.on('click',()=>apriSchedaBusMappa(b));
    }
    $('busStato').textContent=freschi.length+' in questa zona'+(risposta.fonti.length?', fonte '+risposta.fonti.join(' e '):risposta.errori.length?'. '+risposta.errori.join('; '):', zona non coperta')
  }catch(e){$('busStato').textContent=e.message}
  finally{busInCorso=false;if(busDaRifare){busDaRifare=false;setTimeout(mostraBus,800)}}
}
function apriSchedaBusMappa(b){
  document.querySelector('.previewOverlay')?.remove();
  const overlay=document.createElement('div');overlay.className='previewOverlay';overlay.setAttribute('role','dialog');overlay.setAttribute('aria-modal','true');
  const box=el('section','',overlay,'previewBus');
  const top=el('div','',box,'previewTop'),titoli=el('div','',top);
  const linea=b.linea||'?';
  el('div','🚌 Linea '+linea,titoli,'previewNome');
  el('div',(b.vehicle_label||b.vehicle_id||b.fonte||'Fonte GPS')+(b.ora?' · GPS '+ora(b.ora*1000):''),titoli,'previewLinea');
  const fresco=b.ora&&Date.now()/1000-b.ora<120;
  el('div',fresco?'GPS aggiornato':'GPS non recente',top,'previewStato '+(fresco?'verde':'giallo'));
  const chiudi=el('button','✕',top,'previewChiudi');chiudi.type='button';chiudi.onclick=()=>overlay.remove();
  const az=el('div','',box,'previewAzioni');
  const infoBtn=el('button','Informazioni',az);infoBtn.type='button';infoBtn.className='attiva';
  const storicoBtn=el('button','Storico fermate',az);storicoBtn.type='button';
  const contenuto=el('div','',box,'previewContenuto');
  const fmt=t=>t?ora(t*1000):'—';
  const occupazione=()=>{
    if(b.occupancy_percentage!==null&&b.occupancy_percentage!==undefined&&b.occupancy_percentage>=0)
      return b.occupancy_percentage+'% di occupazione';
    const stati={0:'Vuoto',1:'Posti a sedere disponibili',2:'Pochi posti a sedere',3:'Solo posti in piedi',4:'Molto affollato',5:'Pieno',6:'Non accetta passeggeri',7:'Dato non disponibile',8:'Non accessibile'};
    return b.occupancy_status!==null&&b.occupancy_status!==undefined&&b.occupancy_status!==7?stati[b.occupancy_status]||'Non disponibile':'Non rilevata dalla fonte';
  };
  const renderInfo=async()=>{
    contenuto.textContent='';
    const add=(label,value)=>{const p=el('p','',contenuto);el('strong',label+': ',p);p.append(document.createTextNode(value||'Non disponibile'))};
    add('Linea',linea);
    add('Azienda',(b.dataset==='anm'||b.dataset==='busone:anm')?'ANM':b.fonte||'Non identificata');
    add('Veicolo',b.vehicle_label||b.vehicle_id||'Identificativo non pubblicato');
    add('Ultimo GPS',b.ora?new Date(b.ora*1000).toLocaleString(LOCALE):'Non disponibile');
    add('Affollamento',occupazione());
    add('Coordinate',(+b.lat).toFixed(5)+', '+(+b.lon).toFixed(5));
    if(b.trip_id){
      const loading=el('p','Carico corsa, ritardi e fermate…',contenuto);
      try{
        const d=await chiedi('/bus-info',{trip:b.trip_id,dataset:b.dataset||'',startDate:b.start_date||'',lat:b.lat,lon:b.lon,vehicle:b.vehicle_id||''});
        loading.remove();box._datiBus=d;
        if(d.disponibile){
          add('Destinazione',d.destinazione);
          add('Nome linea',d.nome_linea);
          add('Ritardo',d.ritardo_minuti===null||d.ritardo_minuti===undefined?'Non stimabile':d.ritardo_minuti>0?'+'+d.ritardo_minuti+' min':d.ritardo_minuti<0?d.ritardo_minuti+' min':'In orario');
          add('Fonte corse',d.fonte_realtime);
          const f=d.fermate||[],i=d.indice_gps;
          add('Posizione sul percorso',i===null||i===undefined?'Non determinabile':f[i]?.nome||'Non determinabile');
          const nota=el('small','Orari programmati dal GTFS; gli orari previsti sono mostrati solo se pubblicati nel feed real-time.',contenuto);nota.className='previewFonte';
        }else add('Dettagli corsa',d.motivo||'Non disponibili');
      }catch(e){loading.textContent='Dettagli della corsa non disponibili: '+e.message}
    }else{
      const p=el('p',b.trip_id?'Dettagli di percorso non ancora disponibili per questa rete.':'La fonte GPS non ha fornito un identificativo della corsa: non è possibile associare con certezza il mezzo al suo percorso.',contenuto);
    }
  };
  const renderStorico=()=>{
    contenuto.textContent='';
    const d=box._datiBus;
    if(!d||!d.disponibile){el('p',d?.motivo||'Lo storico delle fermate non è disponibile per questa corsa o questa rete.',contenuto);return}
    const f=d.fermate||[],idx=d.indice_gps;
    el('p','Fermate previste della corsa. Il punto GPS più vicino è usato per stimare il tratto già percorso.',contenuto);
    const lista=el('div','',contenuto);
    f.forEach((x,i)=>{
      const passato=idx!==null&&idx!==undefined&&i<idx;
      const attuale=idx===i;
      const r=el('div','',lista,'fermataStorico '+(passato?'inOrario':attuale?'ritardo':''));
      const stato=passato?'✓ Effettuata (stimata)':attuale?'● Zona GPS più vicina':'○ Da effettuare';
      el('strong',stato+' · '+x.nome,r);
      const prog=x.arrivo_programmato||x.partenza_programmata;
      const prev=x.arrivo_previsto||x.partenza_prevista;
      const det=prog?' · '+fmt(prog):'';
      const reale=prev&&prog&&Math.abs(prev-prog)>60?' → '+fmt(prev):'';
      el('small',det+reale+(x.saltata?' · Fermata saltata':'') ,r);
    });
  };
  infoBtn.onclick=()=>{infoBtn.className='attiva';storicoBtn.className='';renderInfo()};
  storicoBtn.onclick=()=>{storicoBtn.className='attiva';infoBtn.className='';renderStorico()};
  const az2=el('div','',box,'previewAzioni');
  const copia=el('button','Copia posizione',az2);copia.type='button';copia.onclick=async()=>{try{await navigator.clipboard.writeText(b.lat+','+b.lon);copia.textContent='Copiato!';}catch(e){copia.textContent='Non disponibile'}};
  const aggiorna=el('button','Aggiorna dati',az2);aggiorna.type='button';aggiorna.onclick=()=>renderInfo();
  renderInfo();
  overlay.onclick=e=>{if(e.target===overlay)overlay.remove()};
  const esc=e=>{if(e.key==='Escape'){overlay.remove();document.removeEventListener('keydown',esc)}};document.addEventListener('keydown',esc);document.body.append(overlay);chiudi.focus();
}
$('busMappa').onchange=()=>{
  clearInterval(giroBus);veicoli.clearLayers();$('busStato').textContent='';
  if($('busMappa').checked){$('busStato').textContent='Carico\u2026';mostraBus();giroBus=setInterval(mostraBus,20000)}
};
map.on('moveend',mostraBus);
async function corseItaloDirette(da,a,quando,arrivo){
  if(!da?.lat||!da?.lon||!a?.lat||!a?.lon)return[];
  const oggi=new Date(),giorno=new Date(quando);
  if(oggi.getFullYear()!==giorno.getFullYear()||oggi.getMonth()!==giorno.getMonth()||oggi.getDate()!==giorno.getDate())return[];
  const [origine,destinazione]=await Promise.all([
    chiedi('/italo-board',{name:da.name,lat:da.lat,lon:da.lon}),
    chiedi('/italo-board',{name:a.name,lat:a.lat,lon:a.lon})
  ]);
  if(!origine.disponibile||!destinazione.disponibile)return[];
  const arrivi=new Map((destinazione.arrivi||[]).map(x=>[String(x.numero),x])),risultati=[];
  for(const p of origine.partenze||[]){
    const q=arrivi.get(String(p.numero));if(!q)continue;
    const partProg=Date.parse(p.programmata),partPrev=Date.parse(p.prevista||p.programmata);
    const arrProg=Date.parse(q.programmata),arrPrev=Date.parse(q.prevista||q.programmata);
    const partenzaUsata=Number.isFinite(partPrev)?partPrev:partProg,arrivoUsato=Number.isFinite(arrPrev)?arrPrev:arrProg;
    if(!Number.isFinite(partenzaUsata)||!Number.isFinite(arrivoUsato)||arrivoUsato<=partenzaUsata)continue;
    if(arrivo?arrivoUsato>Date.parse(quando)+60000:partenzaUsata<Date.parse(quando)-60000)continue;
    const tratta={mode:'RAIL',routeShortName:'Italo',tripShortName:String(p.numero),displayName:'Italo '+p.numero,
      agencyName:'Italo',agencyUrl:'https://www.italotreno.com/it/',headsign:a.name,realTime:true,italoBoard:true,
      italoDelayMin:Number(p.ritardo)||0,italoArrivalDelayMin:Number(q.ritardo)||0,
      startTime:new Date(partenzaUsata).toISOString(),scheduledStartTime:new Date(partProg||partenzaUsata).toISOString(),
      endTime:new Date(arrivoUsato).toISOString(),scheduledEndTime:new Date(arrProg||arrivoUsato).toISOString(),
      duration:(arrivoUsato-partenzaUsata)/1000,from:{name:da.name,lat:da.lat,lon:da.lon,stopId:da.id},
      to:{name:a.name,lat:a.lat,lon:a.lon,stopId:a.id},intermediateStops:[],track:p.binario||'',
      italoInfo:p.informazioni||q.informazioni||'',tripId:''};
    risultati.push({startTime:tratta.startTime,endTime:tratta.endTime,duration:tratta.duration,legs:[tratta],italoBoard:true});
  }
  return risultati
}
$('viaggio').onsubmit=async ev=>{
  ev.preventDefault();const mia=nuovaVista(),da=$('da'),a=$('a');
  const punto=s=>s.type==='STOP'?s.id:s.lat+','+s.lon;
  if(!a.scelta||!da.scelta){el('p','Scegli partenza e arrivo dai suggerimenti.');return}
  if(!da.value&&!io){el('p','Posizione non disponibile: scrivi la partenza.');return}
  salvaRicerca({id:'v:'+(da.scelta?da.scelta.id||(da.scelta.lat+','+da.scelta.lon):'gps')+'→'+(a.scelta.id||(a.scelta.lat+','+a.scelta.lon)),tipo:'viaggio',daNome:da.scelta?nome(da.scelta):'La mia posizione',aNome:nome(a.scelta),daStop:da.scelta?{id:da.scelta.id,name:da.scelta.name,lat:da.scelta.lat,lon:da.scelta.lon,type:da.scelta.type,areas:da.scelta.areas||[]}:null,aStop:{id:a.scelta.id,name:a.scelta.name,lat:a.scelta.lat,lon:a.scelta.lon,type:a.scelta.type,areas:a.scelta.areas||[]}});
  el('p','Calcolo il percorso…');
  try{
    const {quando:T,arrivo}=momento();
    const d=await chiedi('/api/v6/plan',{withFares:true,maxDirectTime:3600,maxPreTransitTime:1800,maxPostTransitTime:1800,time:T.toISOString(),arriveBy:arrivo,fromPlace:da.scelta?punto(da.scelta):io.join(','),toPlace:punto(a.scelta),language:LANG});
    if(mia!==vista)return;
    let italoDiretti=[];
    try{italoDiretti=await corseItaloDirette(da.scelta,a.scelta,T,arrivo)}catch(e){}
    if(mia!==vista)return;
    out.textContent='';
    adattaMobile(true);
    let giri=[...(d.direct||[]),...(d.itineraries||[]),...italoDiretti];
    if($('tipo').value==='ora')giri=giri.filter(g=>Date.parse(g.startTime)<=+T+3600000);
    giri=giri.filter(g=>{const x=g.legs.find(t=>t.mode!=='WALK');return Date.parse(x?x.startTime:g.startTime)>=Date.now()-60000});
    if($('tipo').value==='primi')el('p',TX('Primi percorsi dal ','First routes from ')+dataCorta(T0(T)),out,'reale');
    if(!giri.length)el('p','Nessun percorso trovato.');
    const partenza=da.scelta?nome(da.scelta):'La mia posizione';
    const meta=[a.scelta.lat,a.scelta.lon];
    giri=giri.map(g=>{
      for(let k=0;k<g.legs.length;k++){
        const t=g.legs[k];if(t.mode==='WALK')continue;
        const metri=map.distance([t.from.lat,t.from.lon],meta)*1.3,pronto=Date.parse(k?g.legs[k-1].endTime:g.startTime),arrivo=pronto+metri/80*60000;
        if(metri<=3000&&arrivo<Date.parse(g.endTime)-300000){
          const piedi={mode:'WALK',from:t.from,to:{name:'END'},duration:metri/80*60,startTime:new Date(pronto).toISOString(),endTime:new Date(arrivo).toISOString(),stima:true};
          return{...g,legs:[...g.legs.slice(0,k),piedi],endTime:piedi.endTime,duration:(arrivo-Date.parse(g.startTime))/1000}
        }
      }
      return g
    }).sort((x,y)=>Date.parse(x.endTime)-Date.parse(y.endTime));
    const breve=Math.min(...giri.map(g=>g.duration)),viste=new Set();
    giri=giri.filter(g=>{
      const chiave=g.startTime+g.endTime+g.legs.map(t=>t.routeShortName||t.mode).join();
      if(viste.has(chiave)||g.duration>breve*1.8+1200)return false;
      viste.add(chiave);return true
    });
    const diretta=g=>g.legs.filter(t=>t.realTime).length;
    const tuttiSenzaDoppioni=giri.reduce((tenuti,g)=>{
      const i=tenuti.findIndex(h=>doppione(g,h));
      if(i<0)tenuti.push(g);else if(diretta(g)>diretta(tenuti[i]))tenuti[i]=g;
      return tenuti
    },[]);
    const opzioneItalo=tuttiSenzaDoppioni.find(g=>g.legs.some(t=>t.italoBoard));
    giri=tuttiSenzaDoppioni.slice(0,4);
    if(opzioneItalo&&!giri.includes(opzioneItalo))giri=[...giri.slice(0,3),opzioneItalo].sort((x,y)=>Date.parse(x.endTime)-Date.parse(y.endTime));
    if(giri.length){
      const minDur=Math.min(...giri.map(g=>g.duration));
      const minCambi=Math.min(...giri.map(g=>Math.max(0,g.legs.filter(t=>t.mode!=='WALK').length-1)));
      const minWalk=Math.min(...giri.map(g=>g.legs.filter(t=>t.mode==='WALK').reduce((s,t)=>s+(t.duration||0),0)));
      for(const g of giri){
        g._tagVeloce=g.duration===minDur;
        g._tagCambi=Math.max(0,g.legs.filter(t=>t.mode!=='WALK').length-1)===minCambi;
        g._tagCammino=g.legs.filter(t=>t.mode==='WALK').reduce((s,t)=>s+(t.duration||0),0)===minWalk;
      }
    }
    const stessoTreno=g=>{const x=g.legs.filter(t=>t.mode!=='WALK').map(t=>mezzo(t.mode)[2]==='treno'&&String(t.tripShortName||t.displayName||t.routeShortName||'').match(/\d+/)?.[0]);return x.some((v,i)=>i&&v&&v===x[i-1])};
    if(giri.some(g=>!stessoTreno(g)))giri=giri.filter(g=>!stessoTreno(g));
    for(const [n,g] of giri.entries()){
      let precedente=null;
      el('h2','Opzione '+(n+1)+(n?'':', arrivi prima'),out);
      const sc=el('div','',out,'scheda'),aziende=new Map();
      const mezzi=g.legs.filter(t=>t.mode!=='WALK');
      const cambi=Math.max(0,mezzi.length-1);
      const cammino=Math.round(g.legs.filter(t=>t.mode==='WALK').reduce((s,t)=>s+(t.duration||0),0)/60);
      const titolo=el('div',mezzi.length?mezzi.map(t=>mezzo(t.mode)[0]+' '+numeroLinea(t)).join('  +  '):'\uD83D\uDEB6 A piedi',sc,'titolo');
      const primo=mezzi[0],ultimo=mezzi[mezzi.length-1];
      const tabella=primo?[primo.scheduledStartTime||primo.startTime,ultimo.scheduledEndTime||ultimo.endTime]:[g.startTime,g.endTime];
      el('div',ora(tabella[0])+' \u2192 '+ora(tabella[1]),sc,'orario');
      if(primo)el('div',primo.realTime?frase(mezzo(primo.mode)[1],Date.parse(ultimo.endTime)-Date.parse(tabella[1]),null,[ultimo.to.name==='END'?a.value:ultimo.to.name,ultimo.endTime]):'Orari stimati dalla timetable.',sc,'reale');
      const metaBox=el('div','',sc);
      if(g._tagVeloce)el('span','Pi\u00F9 veloce',metaBox,'badgeCmp');
      if(g._tagCambi)el('span','Meno cambi',metaBox,'badgeCmp blu');
      if(g._tagCammino)el('span','Meno cammino',metaBox,'badgeCmp giallo');
      const metaR=el('div','',sc);
      metaR.textContent='\u23F1\uFE0F Durata: '+durata(g.duration/60)+' \u00B7 cambi: '+cambi+' \u00B7 a piedi: '+durata(cammino);
      if(mezzi.length&&!mezzi.some(t=>t.italoBoard))el('div',prezzo(d,mezzi),sc,'prezzo');
      const primoStart=primo?(primo.scheduledStartTime||primo.startTime||g.startTime):g.startTime;
      const barraAz=el('div','',sc);
      const btnProm=el('button','\u23F0 Promemoria partenza',barraAz);btnProm.type='button';
      btnProm.onclick=async()=>{
        const partMs=Date.parse(primoStart); if(!Number.isFinite(partMs)){btnProm.textContent='Orario non disponibile';return}
        const leadMin=Math.max(1,Math.round((Date.parse(primoStart)-Date.now())/60000 - 10));
        const quando=new Date(partMs-10*60000);
        const testo='Esci alle '+ora(quando)+' per prendere: '+(mezzi[0]?numeroLinea(mezzi[0]):'percorso')+' ('+ora(primoStart)+')';
        try{
          if('Notification' in window){
            const perm=Notification.permission==='granted'?'granted':await Notification.requestPermission();
            if(perm==='granted'){
              const attesa=Math.max(0,quando.getTime()-Date.now());
              setTimeout(()=>{try{new Notification('Promemoria partenza',{body:testo})}catch(e){alert(testo)}},attesa);
              btnProm.textContent=attesa<1000?'Promemoria: ora!':'Promemoria impostato ('+ora(quando)+')';
              return;
            }
          }
        }catch(e){}
        // fallback: calendario .ics
        const dt=x=>new Date(x).toISOString().replace(/[-:]/g,'').replace(/\.\d{3}Z$/,'Z');
        const ics='BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nDTSTART:'+dt(quando)+'\nDTEND:'+dt(new Date(partMs))+'\nSUMMARY:Esci per il bus\nDESCRIPTION:'+testo.replace(/[,\n]/g,' ')+'\nEND:VEVENT\nEND:VCALENDAR';
        const blob=new Blob([ics],{type:'text/calendar'});
        const url=URL.createObjectURL(blob); const a=document.createElement('a'); a.href=url; a.download='promemoria-partenza.ics'; a.click(); URL.revokeObjectURL(url);
        btnProm.textContent='Promemoria scaricato (.ics)';
      };
      for(const t of g.legs){
        const inizio=t.from.name==='START'?partenza:t.from.name,fine=t.to.name==='END'?a.value:t.to.name;
        if(t.mode==='WALK'){el('p','🚶 '+durata(Math.max(1,t.duration/60))+' a piedi fino a '+fine+(t.stima?' (conviene rispetto ad aspettare, tempo stimato)':''),sc,'piedi');continue}
        if(precedente)el('div','Cambio, attesa fino alle '+ora(t.startTime)+' ('+durata((Date.parse(t.startTime)-Date.parse(precedente.endTime))/60000)+')',sc,'cambio');
        precedente=t;
        const [icona,tipo,classe]=mezzo(t.mode),tr=el('div','',sc,'tratta '+classe);
        const intestazione=mezzi.length>1?el('h3',icona+' '+numeroLinea(t),tr):titolo;
        if(tipo==='Bus'){
          intestazione.classList.add('cliccabile');intestazione.tabIndex=0;intestazione.title='Clicca per aprire la scheda completa del bus';
          intestazione.onclick=()=>apriSchedaMezzo(tr,t,{fermata:inizio,destinazione:fine,linea:numeroLinea(t),mode:t.mode});
          intestazione.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();apriSchedaMezzo(tr,t,{fermata:inizio,destinazione:fine,linea:numeroLinea(t),mode:t.mode})}};
        }
        el('div',inizio+' → '+fine,tr);
        el('small',ora(classe==='treno'?Math.max(Date.parse(t.startTime),Date.parse(t.scheduledStartTime||t.startTime)):t.startTime)+' - '+ora(t.endTime)+(t.headsign?', direzione '+t.headsign:''),tr);
        const soloOrario=!t.realTime;
        const badge=el('span',soloOrario?TX('Dati Stimati'):TX('Verifico…','Checking…'),intestazione,'stato '+(soloOrario?'giallo':''));
        aggiungiInfoDatiStimati(intestazione,soloOrario);
        const bottone=el('button','ⓘ Info',tr),lista=el('ol','',tr);lista.hidden=true;
        if(tipo==='Bus'){
          const schedaBus=el('button',TX('🚌 Scheda','🚌 Card'),tr);
          schedaBus.onclick=()=>apriSchedaMezzo(tr,t,{fermata:inizio,destinazione:fine,linea:numeroLinea(t),mode:t.mode});
        }
        const fermate=[t.from,...(t.intermediateStops||[]),t.to];
        fermate.forEach((f,n)=>el('li',ora(n?f.arrival||f.scheduledArrival||t.endTime:t.startTime)+' '+(n===0?inizio:n===fermate.length-1?fine:f.name),lista));
        segui(badge,t,mia,lista,classe==='treno');
        if(classe==='treno'||tipo==='Metro')pulsanteStorico(tr,lista,t,classe==='treno');
        const numTreno=String(t.tripShortName||t.displayName||t.routeShortName||'').match(/\d+/)?.[0];
        if(classe==='treno'&&numTreno){const bt=el('button','📡 Live',tr);bt.type='button';bt.onclick=()=>apriTracking(numTreno,t.from.name,t.tripId);tr.insertBefore(bt,lista)}
        bottone.onclick=()=>{
          lista.hidden=!lista.hidden;bottone.textContent=lista.hidden?'ⓘ Info':'✕ Info';
          if(!lista.hidden)disegna(t.legGeometry,fermate)
        };
        if(t.agencyName)aziende.set(t.agencyName,t.agencyUrl)
        const cond=el('button',TX('↗ Condividi','↗ Share'),tr);cond.type='button';
        cond.onclick=async()=>{const testo=numeroLinea(t)+': '+inizio+' '+ora(t.startTime)+' → '+fine+' '+ora(t.endTime);
          try{if(navigator.share)await navigator.share({text:testo});else{await navigator.clipboard.writeText(testo);cond.textContent=TX('✓ Copiato','✓ Copied')}}catch(e){}};
        const chips=el('div','',tr,'chips');chips.append(...tr.querySelectorAll(':scope>button'));tr.insertBefore(chips,lista)
      }
      for(const [az,url] of aziende)biglietto(sc,az,url)
      ;(function(){
        const partNome=partenza, arrNome=a.scelta?nome(a.scelta):a.value;
        const quandoIso=primoStart||g.startTime;
        const href=linkTrainline(partNome,arrNome,quandoIso);
        const aBuy=el('a',TX('🛒 Acquista viaggio','🛒 Buy journey'),sc,'compra');
        aBuy.href=href;aBuy.target='_blank';aBuy.rel='noopener';
        aBuy.title=TX('Apre Trainline con questo percorso','Opens Trainline with this journey');
      })();
    }
    const punti=[da.scelta?[da.scelta.lat,da.scelta.lon]:io,[a.scelta.lat,a.scelta.lon]];
    punti.forEach(p=>L.marker(p).addTo(segni));map.flyToBounds(punti,{padding:[50,50]})
  }catch(e){if(mia===vista)errore(e)}
};
</script>
<button id="mapBtn" type="button">🗺️ Mappa</button>
<script>
function showMap(on){document.body.classList.toggle('showmap',on);$('mapBtn').textContent=on?TX('☰ Indietro','☰ Back'):TX('🗺️ Mappa','🗺️ Map');map.invalidateSize()}
$('mapBtn').onclick=()=>showMap(!document.body.classList.contains('showmap'));
const EN=LANG!=='it';
const box=document.createElement('div');box.id='langBox';document.querySelector('.topbar').prepend(box);
const lb=el('button','🌐',box);lb.id='langBtn';lb.type='button';lb.title='Language / Lingua / Idioma / Langue';
const menu=el('div','',box);menu.id='langMenu';menu.hidden=true;
for(const[code,label]of[['it','Italiano'],['en','English'],['es','Español'],['fr','Français']]){
  const b=el('button',(code===LANG?'✓ ':'')+label,menu);b.type='button';
  b.onclick=()=>{localStorage.setItem('busVicino_lang',code);location.reload()}
}
lb.onclick=()=>{menu.hidden=!menu.hidden};
$('tabF').addEventListener('click',()=>showMap(false));$('tabV').addEventListener('click',()=>showMap(false));
addEventListener('orientationchange',()=>setTimeout(()=>map.invalidateSize(),300));
$('busMappa').addEventListener('change',e=>{if(e.target.checked&&mobile())showMap(true)});
const draw0=disegna;disegna=(g,f)=>{if(mobile())showMap(true);draw0(g,f)};
const T_IDX={it:0,en:1,es:2,fr:3},COL=T_IDX[LANG]||0;
const WHOLE={
  'Cancella':['Clear','Borrar','Effacer'],
  'Scambia':['Swap','Intercambiar','Inverser'],
  'Storico':['History','Historial','Historique'],
  'Informazioni':['Details','Detalles','Détails'],
  'Nascondi':['Hide','Ocultar','Masquer'],
  'Chiudi':['Close','Cerrar','Fermer'],
  'ora':['now','ahora','maintenant'],
  'Soppresso':['Cancelled','Suprimido','Supprimé'],
  'Linea:':['Line:','Línea:','Ligne :'],
  'Arrivo':['Arrival','Llegada','Arrivée'],
  'Partenza':['Departure','Salida','Départ']
};
const PARTS=`Info.Viaggi|Info.Viaggi|Info.Viaggi|Info.Viaggi
Impostazioni|Settings|Configuración|Paramètres
⚙️ Impostazioni|⚙️ Settings|⚙️ Configuración|⚙️ Paramètres
🕘 Cronologia|🕘 History|🕘 Historial|🕘 Historique
Mezzi Confermati|Confirmed vehicles|Vehículos confirmados|Véhicules confirmés
GPS|GPS|GPS|GPS
Cosa significano questi 2 pulsanti|What these 2 buttons mean|Qué significan estos 2 botones|Signification de ces 2 boutons
Mezzi Confermati: mostra solo le corse con dati in tempo reale confermati. Se non ce ne sono, il filtro si disattiva da solo e mostra i primi mezzi disponibili.|Confirmed vehicles: shows only trips with confirmed real-time data. If none are found, the filter turns off automatically and shows the first available departures.|Vehículos confirmados: muestra solo los viajes con datos en tiempo real confirmados. Si no hay ninguno, el filtro se desactiva automáticamente y muestra las primeras salidas disponibles.|Véhicules confirmés : affiche uniquement les courses avec des données temps réel confirmées. Si aucune n’est trouvée, le filtre se désactive automatiquement et affiche les premiers départs disponibles.
GPS: mostra tutti i mezzi con posizione GPS sulla mappa (aggiornamento ogni 20 secondi). Clicca un mezzo per aprire la sua scheda.|GPS: shows all vehicles with GPS positions on the map (refreshed every 20 seconds). Click a vehicle to open its card.|GPS: muestra todos los vehículos con posición GPS en el mapa (actualización cada 20 segundos). Haz clic en un vehículo para abrir su ficha.|GPS : affiche tous les véhicules avec position GPS sur la carte (mise à jour toutes les 20 secondes). Cliquez sur un véhicule pour ouvrir sa fiche.
Nessun mezzo confermato: "Mezzi Confermati" disattivato automaticamente. Ecco i primi mezzi disponibili.|No confirmed vehicles: "Confirmed vehicles" turned off automatically. Here are the first available departures.|Sin vehículos confirmados: «Vehículos confirmados» desactivado automáticamente. Estas son las primeras salidas disponibles.|Aucun véhicule confirmé : «Véhicules confirmés» désactivé automatiquement. Voici les premiers départs disponibles.
Bus vicino a te|Bus Near You|Cerca de ti|Près de chez vous
🗺️ Mappa|🗺️ Map|🗺️ Mapa|🗺️ Carte
☰ Indietro|☰ Back|☰ Volver|☰ Retour
Cerca una fermata o stazione|Search stop or station|Buscar una parada o estación|Rechercher un arrêt ou une gare
Organizza il tuo viaggio|Plan a trip|Planificar un viaje|Préparer un trajet
Fermata ·|Stop ·|Parada ·|Arrêt ·
Fermata|Stop|Parada|Arrêt
Partenza (vuoto = la mia posizione)|From (empty = my location)|Origen (vacío = mi ubicación)|Départ (vide = ma position)
⇅ Scambia|⇅ Swap|⇅ Intercambiar|⇅ Inverser
Trova percorso|Find route|Buscar ruta|Rechercher un itinéraire
Entro la prossima ora|Next hour|Próxima hora|Prochaine heure
Partenza alle|Depart at|Salir a|Partir à
Arrivo alle|Arrive by|Llegar a|Arriver à
Primi mezzi della giornata|First services|Primeros servicios|Premiers services
Ultimi mezzi della giornata|Last services|Últimos servicios|Derniers services
Ricerche recenti|Recent|Recientes|Récents
Percorsi recenti|Recent trips|Viajes recientes|Trajets récents
Percorso ·|Trip ·|Viaje ·|Trajet ·
La mia posizione|My location|Mi ubicación|Ma position
Cerco suggerimenti…|Searching…|Buscando…|Recherche…
Nessun risultato. Aggiungi la città.|No results. Add the city.|Sin resultados. Añade la ciudad.|Aucun résultat. Ajoutez la ville.
Carico la fermata…|Loading…|Cargando…|Chargement…
Calcolo il percorso…|Finding routes…|Calculando rutas…|Recherche d’itinéraires…
Nessun percorso trovato.|No routes found.|No se encontraron rutas.|Aucun itinéraire trouvé.
Nessun mezzo confermato in diretta. Togli la spunta per vedere gli orari.|No live vehicles. Untick “Live only”.|Sin vehículos en directo. Desactive «Vehículos confirmados».|Aucun véhicule en direct. Désactivez «Véhicules confirmés».
Nessun passaggio trovato.|No departures found.|No se encontraron salidas.|Aucun passage trouvé.
Nessuna informazione in tempo reale.|No live data.|Sin datos en tiempo real.|Aucune donnée en temps réel.
Nessuna informazione, orario|Scheduled|Sin datos, horario|Horaires théoriques
Nessuna informazione|No live data|Sin datos|Aucune donnée
in diretta,|live,|en directo,|en direct,
NON PARTITO|NOT DEPARTED|SIN SALIR|NON PARTI
Non partito|Not departed|Sin salir|Non parti
Già passato|Passed|Ya pasó|Déjà passé
In Partenza|Departing|Saliendo|Départ imminent
In Arrivo|Arriving|Llegando|En approche
Dati Stimati|Estimated data|Datos estimados|Données estimées
Non abbiamo trovato nessun tracking per questo servizio. L’orario mostrato è quello della timetable; controlla i tabelloni in stazione.|We found no tracking for this service. The displayed time comes from the timetable; check the station boards.|No hay seguimiento en directo para este servicio. La hora mostrada es la programada; consulta los paneles de la estación.|Aucun suivi en direct n’est disponible pour ce train. L’horaire affiché est théorique ; vérifiez les panneaux en gare.
In ritardo|Late|Retrasado|En retard
in anticipo|early|adelantado|en avance
in orario|on time|a tiempo|à l’heure
In orario|On time|A tiempo|À l’heure
arriva tra|arrives in|llega en|arrive dans
tra |in |en |dans 
 minuti| min| min| min
 minuto| min| min| min
 ore| h| h| h
 ora e | h  | h  | h 
Treno, linea|Train|Tren, línea|Train, ligne
Bus, linea|Bus|Autobús, línea|Bus, ligne
Linea |Line |Línea |Ligne 
per |to |a |vers 
Opzione|Option|Opción|Option
, arrivi prima|, earliest|, llegas antes|, arrivée la plus tôt
Più veloce|Fastest|Más rápido|Plus rapide
Meno cambi|Fewest changes|Menos transbordos|Moins de correspondances
Meno cammino|Least walking|Menos a pie|Moins de marche
Durata:|Duration:|Duración:|Durée :
cambi:|changes:|transbordos:|correspondances :
a piedi fino a|walk to|caminar hasta|marcher jusqu’à
a piedi verso|walk|caminar hacia|marcher vers
a piedi|walking|a pie|à pied
Cambio, attesa fino alle|Change, wait until|Transbordo, espera hasta|Correspondance, attente jusqu’à
(conviene rispetto ad aspettare, tempo stimato)|(quicker than waiting, estimate)|(más rápido que esperar, estimación)|(plus rapide que d’attendre, estimation)
Biglietto da|Ticket from|Billete desde|Billet à partir de
Biglietti|Tickets|Billetes|Billets
🛒 Acquista viaggio|🛒 Buy journey|🛒 Comprar viaje|🛒 Acheter le trajet
Apre Trainline con questo percorso|Opens Trainline with this journey|Abre Trainline con este viaje|Ouvre Trainline avec ce trajet
Promemoria partenza|Remind me|Recordatorio|Rappel de départ
direzione|towards|hacia|direction
 km da te| km away| km de ti| km de vous
Scheda completa|Full view|Ficha completa|Fiche complète
PARTENZA DA|DEPARTS|SALIDA DESDE|DÉPART DE
ARRIVO A|ARRIVES|LLEGADA A|ARRIVÉE À
PARTENZA|DEPARTURE|SALIDA|DÉPART
ARRIVO|ARRIVAL|LLEGADA|ARRIVÉE
Ultima posizione rilevata|Last known position|Última posición registrada|Dernière position connue
Tempo necessario:|Travel time:|Tiempo de viaje:|Durée du trajet :
Tempo da qui a destinazione:|Time from here:|Tiempo desde aquí:|Temps depuis ici :
Direzione:|Direction:|Dirección:|Direction :
Gestore:|Operator:|Operador:|Opérateur :
Binario|Platform|Andén|Quai
binario|platform|andén|quai
min ritardo|min late|min de retraso|min de retard
min anticipo|min early|min de adelanto|min d’avance
puntuale|on time|a tiempo|à l’heure
Ultimo rilevamento alle|Last update at|Última actualización a|Mise à jour à
 presso | at | en | à 
in questa zona|in this area|en esta zona|dans cette zone
zona non coperta|area not covered|zona no cubierta|zone non couverte
Cerca fermate vicine|Nearby stops|Paradas cercanas|Arrêts à proximité
Copia posizione|Copy position|Copiar posición|Copier la position
🕘 Fermate|🕘 Stops|🕘 Paradas|🕘 Arrêts
✕ Fermate|✕ Stops|✕ Paradas|✕ Arrêts
🚌 Scheda|🚌 Card|🚌 Ficha|🚌 Fiche
↗ Condividi|↗ Share|↗ Compartir|↗ Partager
✓ Copiato|✓ Copied|✓ Copiado|✓ Copié
Primi percorsi dal |First routes from |Primeras rutas desde |Premiers itinéraires depuis 
📡 Tracking treno|📡 Track a train|📡 Seguir un tren|📡 Suivre un train
Segui il tuo treno|Follow your train|Seguir tu treno|Suivre votre train
Numero treno, es. 9320|Train number, e.g. 9320|Número de tren, ej. 9320|Numéro de train, ex. 9320
Segui|Track|Seguir|Suivre
Treno |Train |Tren |Train 
Apri ViaggiaTreno ufficiale|Open official ViaggiaTreno|Abrir ViaggiaTreno oficial|Ouvrir ViaggiaTreno officiel
Soppresso|Cancelled|Suprimido|Supprimé
Non ancora partito|Not departed yet|Aún no ha salido|Pas encore parti
 min di ritardo| min late| min de retraso| min de retard
 min di anticipo| min early| min de adelanto| min d’avance
Ultimo rilevamento: |Last seen: |Última señal: |Dernier relevé : 
Prossima fermata: |Next stop: |Próxima parada: |Prochain arrêt : 
Binario |Platform |Andén |Quai 
⚠️ Cambiato: era previsto il |⚠️ Changed: was |⚠️ Cambiado: estaba previsto |⚠️ Modifié : prévu 
Confermato|Confirmed|Confirmado|Confirmé
Previsto, non ancora confermato|Planned, not confirmed yet|Previsto, aún sin confirmar|Prévu, non encore confirmé
Non ancora comunicato|Not announced yet|Aún no comunicado|Pas encore annoncé
Arrivo|Arrival|Llegada|Arrivée
Partenza|Departure|Salida|Départ
 · tra | · in | · en | · dans 
bin. |plat. |andén |quai 
Aggiornato alle |Updated at |Actualizado a |Mis à jour à 
. Controlla sempre i tabelloni in stazione.|. Always check the station boards.|. Comprueba siempre los paneles de la estación.|. Vérifiez toujours les panneaux en gare.
Dati stimati da Transitous|Estimated data from Transitous|Datos estimados por Transitous|Données estimées par Transitous
Solo orario programmato, nessun dato in diretta|Timetable only, no live data|Solo horario programmado, sin datos en directo|Horaires théoriques uniquement, sans données en direct
ViaggiaTreno non disponibile|ViaggiaTreno unavailable|ViaggiaTreno no disponible|ViaggiaTreno indisponible
Treno non trovato.|Train not found.|Tren no encontrado.|Train introuvable.
Dati non disponibili: |Data unavailable: |Datos no disponibles: |Données indisponibles : 
Cerco…|Searching…|Buscando…|Recherche…
Carico…|Loading…|Cargando…|Chargement…
Chiudi|Close|Cerrar|Fermer
Tracking treno|Track a train|Seguir un tren|Suivre un train
Orario programmato|Scheduled|Horario programado|Horaire théorique
Ritardo +|Late +|Retraso +|Retard +
Anticipo |Early |Adelanto |Avance `.split('\n').map(x=>x.split('|'));
PARTS.sort((a,b)=>b[0].length-a[0].length);
const T_MAP=new Map(PARTS.map(p=>[p[0],p[COL]||p[1]||p[0]]));
const RX_BY_LANG={
  en:[[/(?:Il|La) (\w+) è /g,'The $1 is '],[/in ritardo di ([^.]+)/g,'$1 late'],[/in anticipo di ([^.]+)/g,'$1 early'],[/Arrivo stimato alla prossima fermata \((.*?)\) alle/g,'Next stop $1 at'],[/Arrivo stimato alla tua fermata finale \((.*?)\) alle/g,'Arriving at $1 at']],
  es:[[/(?:Il|La) (\w+) è /g,'El $1 está '],[/in ritardo di ([^.]+)/g,'$1 de retraso'],[/in anticipo di ([^.]+)/g,'$1 de adelanto'],[/Arrivo stimato alla prossima fermata \((.*?)\) alle/g,'Llegada estimada a la próxima parada ($1) a las'],[/Arrivo stimato alla tua fermata finale \((.*?)\) alle/g,'Llegada estimada a tu parada final ($1) a las']],
  fr:[[/(?:Il|La) (\w+) è /g,'Le $1 est '],[/in ritardo di ([^.]+)/g,'$1 de retard'],[/in anticipo di ([^.]+)/g,'$1 d’avance'],[/Arrivo stimato alla prossima fermata \((.*?)\) alle/g,'Arrivée estimée au prochain arrêt ($1) à'],[/Arrivo stimato alla tua fermata finale \((.*?)\) alle/g,'Arrivée à votre arrêt final ($1) à']]
};
const RX=RX_BY_LANG[LANG]||[];
function tr(x){
  const k=x.trim();if(!k)return x;
  if(COL>0&&WHOLE[k])return x.replace(k,WHOLE[k][COL-1]);
  for(const[r,v]of RX)x=x.replace(r,v);
  if(COL>0)for(const p of PARTS){const a=p[0],b=p[COL]||p[1];if(!b||b===a)continue;const i=x.indexOf(a);if(i>=0&&(i===0||!/\p{L}/u.test(x[i-1])||a[0]===' '))x=x.split(a).join(b)}
  return x
}
function sweep(){
  const w=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);let n;
  while(n=w.nextNode()){if(n.parentElement.closest('script,style,.leaflet-container'))continue;const v=tr(n.nodeValue);if(v!==n.nodeValue)n.nodeValue=v}
  for(const e of document.querySelectorAll('[placeholder],[title]'))for(const k of['placeholder','title']){const o=e.getAttribute(k);if(o&&tr(o)!==o)e.setAttribute(k,tr(o))}
}
if(EN){let waiting=false;new MutationObserver(()=>{if(!waiting){waiting=true;requestAnimationFrame(()=>{waiting=false;sweep()})}}).observe(document.body,{childList:true,subtree:true,characterData:true});sweep()}else{$('mapBtn').textContent='🗺️ Mappa'}
</script>
<script>
function TX(it,en){return T_MAP.get(it)||(LANG==='it'?it:en)}
const T0=d=>d;
(()=>{
const b=el('button','📡 '+TX('Tracking treno','Track a train'),document.querySelector('aside'));b.id='trackBtn';b.type='button';
document.querySelector('.schede').before(b);
let giro;
b.onclick=()=>apriTracking();
window.apriTracking=(numero='',dove='',corsaId='')=>{
  document.querySelector('.previewOverlay')?.remove();clearInterval(giro);
  const o=el('div','',document.body,'previewOverlay'),box=el('section','',o,'previewBus trk');
  const chiudi=el('button','✕',box,'previewChiudi');chiudi.onclick=()=>{clearInterval(giro);o.remove()};
  el('div',TX('Segui il tuo treno','Follow your train'),box,'previewNome');
  const num=el('input','',box);num.inputMode='numeric';num.placeholder=TX('Numero treno, es. 9320','Train number, e.g. 9320');
  const vai=el('button',TX('Segui','Track'),box),auto=!!numero;num.hidden=vai.hidden=auto;
  if(auto)el('div',TX('Treno ','Train ')+numero,box,'big');
  const corsa=el('select','',box),staz=el('select','',box),res=el('div','',box);
  corsa.hidden=staz.hidden=true;let corse=[];
  const capo=c=>c.fermate[0].stazione+' → '+c.fermate[c.fermate.length-1].stazione;
  function scegli(){
    staz.textContent='';
    for(const [i,f] of corse[corsa.value||0].fermate.entries())el('option',f.stazione,staz).value=i;
    const k=corse[corsa.value||0].fermate.findIndex(f=>pulito(f.stazione)===pulito(dove));if(k>=0)staz.value=k;
    staz.hidden=false;mostra()
  }
  function mostra(){
    const c=corse[corsa.value||0],f=c.fermate[+staz.value],rit=c.ritardo||0,partito=!!c.oraUltimoRilevamento;
    if(c.fonte&&!c.posizione){
      const adesso=Date.now(),a=x=>x.arrivo_stimato||x.partenza_stimata||x.programmata,p=x=>x.partenza_stimata||a(x);
      const i=c.fermate.findIndex(x=>p(x)>adesso),x=c.fermate[i];
      c.passate=i<0?c.fermate.length:i;
      c.posizione=i<0?TX('Arrivato a ','Arrived at ')+c.fermate.at(-1).stazione:a(x)<=adesso?TX('In stazione a ','At ')+x.stazione:i===0?TX('Non ancora partito da ','Not yet departed from ')+x.stazione:TX('In viaggio tra ','Between ')+c.fermate[i-1].stazione+TX(' e ',' and ')+x.stazione;
      c.prossima=x&&{nome:x.stazione,quando:a(x)}
    }
    res.textContent='';
    if(c.nota){const av=el('div','⚠️ '+c.nota+' ',res,'card'),link=el('a',TX('Apri ViaggiaTreno ufficiale','Open official ViaggiaTreno'),av,'compra');link.href='http://www.viaggiatreno.it/infomobilita/index.jsp';link.target='_blank';link.rel='noopener'}
    const stato=el('div','',res,'card');
    el('div',capo(c),stato);
    el('div',c.stimato||c.fonte?TX('Dati Stimati','Estimated data')+(rit>0?' · +'+rit+' min':''):c.provvedimento===1?TX('Soppresso','Cancelled'):!partito?TX('Non ancora partito','Not departed yet'):rit>0?'+'+rit+TX(' min di ritardo',' min late'):rit<0?-rit+TX(' min di anticipo',' min early'):TX('In orario','On time'),stato,'big');
    if(partito)el('div',TX('Ultimo rilevamento: ','Last seen: ')+c.stazioneUltimoRilevamento+', '+ora(c.oraUltimoRilevamento),stato);
    if(c.stimato||c.fonte){
      stato.lastChild.className='stato giallo';
      if(c.stimato)aggiungiInfoDatiStimati(stato);else el('small','Stima da BusOne (orari NAP), non ufficiale',stato);
      el('div',TX('Posizione stimata: ','Estimated position: ')+c.posizione,stato);
      if(c.prossima)el('div',TX('Prossima fermata: ','Next stop: ')+c.prossima.nome+' ~'+ora(c.prossima.quando),stato)
    }
    const fatte=c.stimato||c.fonte?c.passate:c.fermate.filter(x=>x.partenzaReale||x.arrivoReale).length,p=el('progress','',stato);p.max=c.fermate.length;p.value=fatte;
    const prossima=partito&&c.fermate.find(x=>!x.arrivoReale&&!x.partenzaReale);
    if(prossima)el('div',TX('Prossima fermata: ','Next stop: ')+prossima.stazione+' ~'+ora((prossima.arrivo_teorico||prossima.programmata)+rit*60000),stato);
    const mia=el('div','',res,'card');el('strong',f.stazione,mia);
    const eff=f.binarioEffettivoPartenzaDescrizione||f.binarioEffettivoArrivoDescrizione,prev=f.binarioProgrammatoPartenzaDescrizione||f.binarioProgrammatoArrivoDescrizione;
    el('div',TX('Binario ','Platform ')+(eff||prev||'—'),mia,'big');
    el('div',eff?(prev&&prev!==eff?TX('⚠️ Cambiato: era previsto il ','⚠️ Changed: was ')+prev:TX('Confermato','Confirmed')):prev?TX('Previsto, non ancora confermato','Planned, not confirmed yet'):TX('Non ancora comunicato','Not announced yet'),mia);
    orariFermata(mia,f,rit,partito);
    const lista=el('div','',res);
    for(const x of c.fermate){
      const r=el('div','',lista,'fermataStorico');
      el('strong',(x.arrivoReale||x.partenzaReale?'✅ ':'⬜ ')+x.stazione,r);
      orariFermata(r,x,rit,partito);
      const bin=x.binarioEffettivoPartenzaDescrizione||x.binarioEffettivoArrivoDescrizione||x.binarioProgrammatoPartenzaDescrizione||x.binarioProgrammatoArrivoDescrizione;
      if(bin)el('div',TX('bin. ','plat. ')+bin,r)
    }
    el('small',TX('Aggiornato alle ','Updated at ')+ora(Date.now())+TX('. Controlla sempre i tabelloni in stazione.','. Always check the station boards.'),res,'previewFonte').style.display='block'
  }
  async function riserva(motivo){
    const g=(await chiedi('/api/v6/trip',{tripId:corsaId})).legs[0],ms=x=>x?Date.parse(x):null,adesso=Date.now();
    const tutte=[g.from,...(g.intermediateStops||[]),g.to];
    const arrivo=f=>ms(f.arrival||f.departure||f.scheduledArrival||f.scheduledDeparture),parte=f=>ms(f.departure||f.arrival||f.scheduledDeparture||f.scheduledArrival);
    const fermate=tutte.map(f=>({stazione:f.name,arrivo_teorico:ms(f.scheduledArrival),partenza_teorica:ms(f.scheduledDeparture),
      arrivo_stimato:g.realTime?ms(f.arrival):null,partenza_stimata:g.realTime?ms(f.departure):null,
      binarioProgrammatoPartenzaDescrizione:f.scheduledTrack,binarioEffettivoPartenzaDescrizione:f.track!==f.scheduledTrack?f.track:null}));
    let ultima=-1;tutte.forEach((f,i)=>{if(parte(f)<=adesso)ultima=i});
    const prossima=tutte[ultima+1];
    const posizione=!prossima?TX('Arrivato a ','Arrived at ')+g.to.name
      :arrivo(prossima)<=adesso?TX('In stazione a ','At ')+prossima.name
      :ultima<0?TX('Non ancora partito da ','Not yet departed from ')+g.from.name
      :TX('In viaggio tra ','Between ')+tutte[ultima].name+TX(' e ',' and ')+prossima.name;
    const rif=prossima||g.to,rit=g.realTime?Math.round((arrivo(rif)-ms(rif.scheduledArrival||rif.scheduledDeparture))/60000)||0:0;
    return{fermate,ritardo:rit,oraUltimoRilevamento:null,stimato:true,posizione,passate:ultima+1,
      prossima:prossima&&{nome:prossima.name,quando:arrivo(prossima)},senzaDati:!g.realTime,
      nota:TX('Nessun tracking trovato per questo servizio','No tracking found for this service')+' ('+motivo+')'}
  }
  async function carica(){
    const n=num.value.replace(/\D/g,'');if(!n)return;
    try{
      let nuove=[],motivo=TX('ViaggiaTreno non disponibile','ViaggiaTreno unavailable');
      try{nuove=(await chiedi('/treno',{n})).filter(c=>c.fermate?.length)}catch(e){motivo=e.message}
      if(!nuove.length&&corsaId)nuove=[await riserva(motivo)];
      if(!o.isConnected)return clearInterval(giro);
      const primo=!corse.length;corse=nuove;
      if(!corse.length){staz.hidden=corsa.hidden=true;res.textContent=TX('Treno non trovato.','Train not found.');return}
      if(primo){corsa.textContent='';corse.forEach((c,i)=>el('option',capo(c),corsa).value=i);corsa.value=Math.max(0,corse.findIndex(c=>c.fermate.some(f=>pulito(f.stazione)===pulito(dove))));corsa.hidden=corse.length<2;scegli()}else mostra()
    }catch(e){res.textContent=TX('Dati non disponibili: ','Data unavailable: ')+e.message}
  }
  const avvia=()=>{clearInterval(giro);corse=[];res.textContent=TX('Cerco…','Searching…');carica();giro=setInterval(()=>o.isConnected?carica():clearInterval(giro),30000)};
  vai.onclick=avvia;num.onkeydown=e=>{if(e.key==='Enter')avvia()};corsa.onchange=scegli;staz.onchange=mostra;
  if(numero){num.value=numero;avvia()}else num.focus()
}
})();
</script>
<script>
(()=>{
const lato=document.querySelector('aside'),esito=$('out');
const d=document.createElement('details');d.id='opts';esito.before(d);
el('summary',TX('⚙️ Impostazioni','⚙️ Settings'),d);
const cron=document.createElement('details');cron.id='cronologiaMenu';
el('summary',TX('🕘 Cronologia','🕘 History'),cron);
cron.append($('recentiF'),$('recentiV'));
d.append($('filtriBar'),$('tipo'),$('quando'),cron);
$('optsBtn').onclick=()=>{d.open=true;d.scrollIntoView({behavior:'smooth',block:'start'})};
const r=el('button','',lato);r.id='riepilogo';r.type='button';$('viaggio').before(r);
r.onclick=()=>lato.classList.remove('conRisultati');
new MutationObserver(()=>{
  const si=!!esito.querySelector('.scheda');
  if(si){r.textContent='✎ '+$('da').value.split(',')[0]+' → '+$('a').value.split(',')[0];d.open=false}
  lato.classList.toggle('conRisultati',si)
}).observe(esito,{childList:true});
})();
</script><script>if('serviceWorker' in navigator&&(location.protocol==='https:'||location.hostname==='localhost'||location.hostname==='127.0.0.1'))navigator.serviceWorker.register('/service-worker.js').catch(()=>{});</script></html>"""


VT = "http://www.viaggiatreno.it/infomobilita/resteasy/viaggiatreno/"


def scarica(url, timeout=5):
    richiesta = urllib.request.Request(url, headers={"User-Agent": f"Mozilla/5.0 (compatible; BusVicino/0.1; {CONTATTO})"})
    for tentativo in (1, 2):
        try:
            with urllib.request.urlopen(richiesta, timeout=timeout) as r:
                return r.read().decode("utf-8")
        except urllib.error.HTTPError:
            raise
        except OSError:
            if tentativo == 2:
                raise


def cerca_treno(numero):
    """ViaggiaTreno: autocomplete + andamento in parallelo (max 4)."""
    corse, errore = [], None
    try:
        righe = scarica(VT + "cercaNumeroTrenoTrenoAutocomplete/" + numero, timeout=4).splitlines()
    except Exception:
        raise
    jobs = []
    for riga in righe:
        try:
            num, stazione, orario = riga.split("|")[1].split("-")
            jobs.append((stazione, num, orario))
        except (IndexError, ValueError):
            continue
    jobs = jobs[:4]
    if not jobs:
        return []
    def uno(job):
        stazione, num, orario = job
        try:
            testo = scarica(f"{VT}andamentoTreno/{stazione}/{num}/{orario}", timeout=5)
            return json.loads(testo) if testo else None
        except urllib.error.HTTPError as e:
            if e.code == 403:
                raise
            return e
        except OSError as e:
            return e
        except Exception:
            return None
    with ThreadPoolExecutor(max_workers=min(4, len(jobs))) as pool:
        for r in pool.map(uno, jobs):
            if isinstance(r, urllib.error.HTTPError) and r.code == 403:
                raise r
            if isinstance(r, Exception):
                errore = r
            elif r:
                corse.append(r)
    if errore and not corse:
        raise errore
    return corse


def png_icon(size=180):
    """Icona Info.Viaggi: autobus stilizzato su sfondo blu/ambra (solo stdlib)."""
    import struct, zlib

    NAVY = b"\x10\x21\x3f"
    AMBER = b"\xff\xb2\x00"
    WHITE = b"\xff\xff\xff"

    def rr(x, y, x0, y0, x1, y1, r):
        if not (x0 <= x < x1 and y0 <= y < y1):
            return False
        cx = min(max(x, x0 + r), x1 - r - 1)
        cy = min(max(y, y0 + r), y1 - r - 1)
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r

    def circ(x, y, cx, cy, r):
        return (x - cx) ** 2 + (y - cy) ** 2 <= r * r

    def pixel(x, y):
        # sfondo arrotondato blu + pannello ambra
        if circ(x, y, 90, 90, 82) or rr(x, y, 8, 8, 172, 172, 32):
            pass
        else:
            return b"\x00\x00\x00"
        if rr(x, y, 16, 16, 164, 164, 26):
            col = AMBER
        else:
            col = NAVY
        # ruote
        if rr(x, y, 48, 134, 68, 154, 6) or rr(x, y, 112, 134, 132, 154, 6):
            return NAVY
        # corpo del bus
        if rr(x, y, 36, 38, 144, 140, 18):
            col = WHITE
        # parabrezza
        if rr(x, y, 46, 50, 134, 98, 10):
            col = NAVY
        # divisorio parabrezza e display destinazione
        if 89 <= x <= 91 and 52 <= y <= 96:
            col = WHITE
        if rr(x, y, 56, 58, 124, 72, 4):
            col = AMBER
        # fari e paraurti
        if circ(x, y, 55, 118, 9) or circ(x, y, 125, 118, 9):
            col = AMBER
        if rr(x, y, 44, 128, 136, 137, 4):
            col = NAVY
        # badge "i" di Info.Viaggi (in alto a destra)
        if circ(x, y, 146, 34, 19):
            col = NAVY
            if circ(x, y, 146, 27, 3.5) or rr(x, y, 144, 32, 148, 46, 1):
                col = WHITE
        return col

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    if size not in (180, 192, 512):
        raise ValueError("Dimensione icona non supportata")
    rows = b"".join(b"\0" + b"".join(pixel(x * 180 // size, y * 180 // size) for x in range(size)) for y in range(size))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))

def italo(numero):
    """Italo live data, converted to the same shape as ViaggiaTreno (fermate complete + ritardo)."""
    from datetime import datetime
    url = "https://italoinviaggio.italotreno.com/api/RicercaTrenoService?TrainNumber=" + numero
    try:
        req = urllib.request.Request(url, headers={
            "User-Agent": "Mozilla/5.0 (compatible; Info.Viaggi/1.0)",
            "Accept": "application/json",
            "Referer": "https://italoinviaggio.italotreno.com/it/",
        })
        with urllib.request.urlopen(req, timeout=6) as r:
            payload = json.load(r)
        t = payload.get("TrainSchedule") or payload
        if not t:
            return []
        partenza = t.get("StazionePartenza")
        ferme = t.get("StazioniFerme") or []
        non_ferme = t.get("StazioniNonFerme") or []
        destinazione = t.get("StazioneArrivo") or t.get("DestinationStation")
        stops = []
        for s in ([partenza] + list(ferme) + list(non_ferme) + ([destinazione] if destinazione else [])):
            if s:
                stops.append(s)
        delay = 0
        for key in ("Distruption", "Disruption", "disruption"):
            d = t.get(key) or {}
            if isinstance(d, dict) and d.get("DelayAmount") is not None:
                try:
                    delay = int(d.get("DelayAmount") or 0)
                except (TypeError, ValueError):
                    delay = 0
                break
        if not delay:
            try:
                delay = int(t.get("DelayAmount") or t.get("Ritardo") or 0)
            except (TypeError, ValueError):
                delay = 0
    except Exception as e:
        print("Italo API", numero, ":", repr(e))
        return []

    def ms(hhmm):
        if not hhmm:
            return None
        try:
            parti = str(hhmm).strip().split(":")
            h, m = int(parti[0]), int(parti[1])
        except (AttributeError, ValueError, IndexError):
            return None
        now = datetime.now()
        v = now.replace(hour=h, minute=m, second=0, microsecond=0).timestamp()
        if v - now.timestamp() > 43200:
            v -= 86400
        elif now.timestamp() - v > 43200:
            v += 86400
        return int(v * 1000)

    def pick(f, *keys):
        for k in keys:
            if f.get(k) not in (None, ""):
                return f.get(k)
        return None

    fermate, seen, last = [], set(), None
    passed = len(ferme) + (1 if partenza else 0)
    for i, f in enumerate(stops):
        nome = pick(f, "LocationDescription", "StationName", "Name", "Descrizione")
        if not nome:
            continue
        chiave = nome.strip().upper()
        if chiave in seen:
            continue
        seen.add(chiave)
        arr_teo = ms(pick(f, "ScheduledArrivalTime", "ArrivalTime", "OraArrivo"))
        dep_teo = ms(pick(f, "ScheduledDepartureTime", "DepartureTime", "OraPartenza"))
        arr_est = ms(pick(f, "EstimatedArrivalTime", "EstimatedArrival"))
        dep_est = ms(pick(f, "EstimatedDepartureTime", "EstimatedDeparture"))
        arr_act = ms(pick(f, "ActualArrivalTime", "ActualArrival"))
        dep_act = ms(pick(f, "ActualDepartureTime", "ActualDeparture"))
        if arr_teo is None:
            arr_teo = arr_est
        if dep_teo is None:
            dep_teo = dep_est
        binario = pick(f, "ActualArrivalPlatform", "ActualDeparturePlatform",
                       "ArrivalPlatform", "DeparturePlatform", "Platform", "Binario")
        x = {
            "stazione": nome,
            "arrivo_teorico": arr_teo,
            "partenza_teorica": dep_teo,
            "programmata": dep_teo or arr_teo,
            "arrivo_stimato": arr_est,
            "partenza_stimata": dep_est,
            "binarioEffettivoArrivoDescrizione": binario,
            "binarioEffettivoPartenzaDescrizione": binario,
            "binarioProgrammatoPartenzaDescrizione": pick(f, "ScheduledDeparturePlatform", "ScheduledArrivalPlatform"),
        }
        adesso_ms = datetime.now().timestamp() * 1000
        if arr_act:
            x["arrivoReale"] = arr_act
        if dep_act and dep_act <= adesso_ms + 60000:
            x["partenzaReale"] = dep_act
            last = (dep_act, nome)
        elif arr_act and arr_act <= adesso_ms and not dep_act:
            last = (arr_act, nome)
        if i < passed and not x.get("arrivoReale") and arr_est and arr_est <= adesso_ms:
            x["arrivoReale"] = arr_est
        fermate.append(x)

    if not fermate:
        return []
    if not delay:
        for f in reversed(fermate):
            for reale, teorico in (
                (f.get("partenzaReale"), f.get("partenza_teorica")),
                (f.get("arrivoReale"), f.get("arrivo_teorico")),
            ):
                if reale and teorico:
                    delay = round((reale - teorico) / 60000)
                    break
            if delay:
                break
    return [{
        "fermate": fermate,
        "ritardo": delay,
        "oraUltimoRilevamento": last and last[0],
        "stazioneUltimoRilevamento": last and last[1],
        "compagnia": "Italo",
        "fonte_italo": True,
    }]

trenitalia = cerca_treno
bloccato_fino = 0
CACHE_TRENI = {}
CACHE_TRENI_LOCK = threading.Lock()
POOL_TRENI = ThreadPoolExecutor(max_workers=6)


def cerca_treno(numero):
    global bloccato_fino
    adesso = time.monotonic()
    with CACHE_TRENI_LOCK:
        cache = CACHE_TRENI.get(numero)
        if cache and adesso < cache[0]:
            return cache[1]
    def _vt():
        if time.time() < bloccato_fino:
            return []
        try:
            return trenitalia(numero)
        except urllib.error.HTTPError as e:
            if e.code == 403:
                globals()['bloccato_fino'] = time.time() + 180
                print("ViaggiaTreno rifiuta l'accesso (403): uso gli altri dati, riprovo tra 3 minuti.")
            else:
                print("ViaggiaTreno, treno", numero, ":", repr(e))
            return []
        except Exception as e:
            print("ViaggiaTreno, treno", numero, ":", repr(e))
            return []
    def _italo():
        try:
            return italo(numero)
        except Exception as e:
            print("Italo, treno", numero, ":", repr(e))
            return []
    def _busone():
        try:
            return treno_busone(numero)
        except Exception as e:
            print("BusOne, treno", numero, ":", repr(e))
            return []
    fut_vt = POOL_TRENI.submit(_vt)
    fut_it = POOL_TRENI.submit(_italo)
    fut_bo = POOL_TRENI.submit(_busone)
    risultato, visti = [], set()
    def aggiungi(lista):
        for c in lista or []:
            chiave = (len(c.get('fermate') or []), (c.get('fermate') or [{}])[0].get('stazione'), c.get('fonte'), c.get('fonte_italo'))
            if chiave in visti:
                continue
            visti.add(chiave)
            risultato.append(c)
    done, _pending = wait([fut_vt, fut_it, fut_bo], timeout=7, return_when=FIRST_COMPLETED)
    for f in done:
        try:
            aggiungi(f.result())
        except Exception:
            pass
    if not risultato:
        wait([fut_vt, fut_it, fut_bo], timeout=5)
    for f in (fut_vt, fut_it, fut_bo):
        if f.done():
            try:
                aggiungi(f.result())
            except Exception:
                pass
    durata_cache = 25 if risultato else 8
    if not risultato and cache and adesso - cache[0] < 300:
        risultato = cache[1]
    with CACHE_TRENI_LOCK:
        CACHE_TRENI[numero] = (time.monotonic() + durata_cache, risultato)
        if len(CACHE_TRENI) > 250:
            scadute = [n for n, valore in CACHE_TRENI.items() if time.monotonic() >= valore[0]]
            for n in scadute:
                CACHE_TRENI.pop(n, None)
    return risultato



TOS = "https://regionetoscana.smartregion.toscana.it/mobility/artifacts/"
ROMA = "https://romamobilita.it/sites/default/files/rome_"
ONE = "https://proxy.busone.app/{}/gtfs-rt/vehicle-positions.pb"


def fonte(nome, url, orari=None):
    return (nome, url, orari)


# zona (sud, ovest, nord, est) e fonti in ordine: se la prima non risponde si prova la seguente
ZONE = [
    ((42.2, 9.6, 44.5, 12.4), [fonte("Regione Toscana", TOS + "gtfs-rt/vehicle-positions", TOS + "gtfs"),
                               fonte("BusOne", ONE.format("toscana"))]),
    ((41.6, 12.1, 42.2, 13.0), [fonte("Roma Mobilità", ROMA + "rtgtfs_vehicle_positions_feed.pb",
                                      ROMA + "static_gtfs.zip")]),
    ((40.7, 14.0, 41.1, 14.6), [fonte("BusOne", ONE.format("anm")), fonte("BusOne", ONE.format("napoli"))]),
    ((44.3, 11.1, 44.6, 11.6), [fonte("BusOne", ONE.format("tper")), fonte("BusOne", ONE.format("bologna"))]),
    ((45.35, 9.0, 45.60, 9.35), [fonte("BusOne", ONE.format("atm")), fonte("BusOne", ONE.format("milano"))]),
    ((44.35, 8.8, 44.50, 9.05), [fonte("BusOne", ONE.format("amt-genova")), fonte("BusOne", ONE.format("genova"))]),
    ((38.05, 13.25, 38.20, 13.50), [fonte("BusOne", ONE.format("amat")), fonte("BusOne", ONE.format("palermo"))]),
    ((37.42, 14.95, 37.58, 15.15), [fonte("BusOne", ONE.format("amt-catania")), fonte("BusOne", ONE.format("catania"))]),
    ((45.60, 13.72, 45.72, 13.86), [fonte("BusOne", ONE.format("triestetrasporti")), fonte("BusOne", ONE.format("trieste"))]),
    ((45.40, 12.20, 45.58, 12.45), [fonte("BusOne", ONE.format("actv-aut")), fonte("BusOne", ONE.format("actv-nav")), fonte("BusOne", ONE.format("venezia"))]),
    ((43.72, 10.35, 43.76, 10.45), [fonte("BusOne", ONE.format("autolinee-toscane")), fonte("BusOne", ONE.format("pisa"))]),
    ((43.75, 11.20, 43.82, 11.32), [fonte("BusOne", ONE.format("autolinee-toscane")), fonte("BusOne", ONE.format("firenze"))]),
    ((44.7, 7.3, 45.3, 8.0), [fonte("BusOne", ONE.format("gtt"))]),
    ((45.2, 12.0, 45.7, 12.7), [fonte("BusOne", ONE.format("actv-aut"))]),
    ((45.2, 12.0, 45.7, 12.7), [fonte("BusOne", ONE.format("actv-nav"))]),
    ((45.0, 11.5, 45.7, 12.2), [fonte("BusOne", ONE.format("biv"))]),
    ((40.9, 16.6, 41.3, 17.1), [fonte("BusOne", ONE.format("amtab"))]),
    ((44.4, 9.8, 45.0, 10.6), [fonte("BusOne", ONE.format("tep"))]),
    ((46.2, 10.4, 47.1, 12.5), [fonte("BusOne", ONE.format("sta"))]),
]
BUSONE_DATASETS = {url.split("proxy.busone.app/")[-1].split("/")[0]
                   for _, fonti in ZONE for _, url, _ in fonti if "proxy.busone.app/" in url}
linee = {}


def apri_url(url, attesa=20):
    richiesta = urllib.request.Request(url, headers={
        "User-Agent": f"Info.Viaggi/1.0 ({CONTATTO})",
        "X-BusOne-Client": f"Info.Viaggi; {CONTATTO}",
        "X-BusOne-Use": "personal",
    })
    with urllib.request.urlopen(richiesta, timeout=attesa) as r:
        return r.read()


DISCO_LOCK = threading.Lock()
LAVORO_BUS = threading.Semaphore(1)  # un solo lavoro pesante sui bus alla volta


def scarica_su_disco(url, durata=21600):
    """Salva un GTFS su file a pezzi, senza tenerlo in memoria, e restituisce il percorso."""
    percorso = os.path.join(tempfile.gettempdir(), "gtfs-" + hashlib.sha1(url.encode()).hexdigest() + ".zip")
    with DISCO_LOCK:
        if os.path.exists(percorso) and time.time() - os.path.getmtime(percorso) < durata:
            return percorso
        richiesta = urllib.request.Request(url, headers={
            "User-Agent": f"Info.Viaggi/1.0 ({CONTATTO})",
            "X-BusOne-Client": f"Info.Viaggi; {CONTATTO}", "X-BusOne-Use": "personal"})
        with urllib.request.urlopen(richiesta, timeout=60) as r, open(percorso + ".tmp", "wb") as f:
            shutil.copyfileobj(r, f, 65536)
        os.replace(percorso + ".tmp", percorso)
    return percorso


def nomi_linee(url):
    if not url:
        return {}
    if url not in linee:
        try:
            with zipfile.ZipFile(scarica_su_disco(url)) as z, z.open("routes.txt") as f:
                linee[url] = {x["route_id"]: x["route_short_name"]
                              for x in csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"))}
        except (OSError, KeyError, zipfile.BadZipFile):
            linee[url] = {}
    return linee[url]


def bus_in_zona(sud, ovest, nord, est):
    if nord - sud > 1.2 or est - ovest > 1.8:
        return {"mezzi": [], "fonti": [], "errori": ["Ingrandisci la mappa per vedere i bus"]}
    with LAVORO_BUS:
        return leggi_bus(sud, ovest, nord, est)


def leggi_bus(sud, ovest, nord, est):
    from google.transit import gtfs_realtime_pb2
    mezzi, usate, errori = [], [], []
    for (s, o, n, e), fonti in ZONE:
        if s > nord or n < sud or o > est or e < ovest:
            continue
        for nome, url, orari in fonti:
            try:
                feed = gtfs_realtime_pb2.FeedMessage()
                feed.ParseFromString(apri_url(url))
                if not feed.entity:
                    raise ValueError("nessun mezzo")
            except Exception as ex:
                errori.append(f"{nome}: {ex}")
                continue
            nomi = nomi_linee(orari)
            for x in feed.entity:
                v = x.vehicle
                if x.HasField("vehicle") and sud <= v.position.latitude <= nord and ovest <= v.position.longitude <= est:
                    mezzi.append({
                    "lat": v.position.latitude, "lon": v.position.longitude, "ora": v.timestamp,
                    "linea": nomi.get(v.trip.route_id) or v.trip.route_id or "?",
                    "route_id": v.trip.route_id or "", "trip_id": v.trip.trip_id or "",
                    "vehicle_id": v.vehicle.id or "", "vehicle_label": v.vehicle.label or "",
                    "direction_id": int(v.trip.direction_id),
                    "start_time": v.trip.start_time or "", "start_date": v.trip.start_date or "",
                     "occupancy_status": int(v.occupancy_status) if v.HasField("occupancy_status") else None,
                    "occupancy_percentage": int(v.occupancy_percentage) if v.HasField("occupancy_percentage") else None,
                    "dataset": ("busone:" + url.split("proxy.busone.app/")[-1].split("/")[0] if "proxy.busone.app/" in url
                                else "toscana" if url.startswith(TOS) else "roma" if url.startswith(ROMA) else ""),
                    "fonte": nome
                })
            usate.append(nome)
            break
    return {"mezzi": mezzi, "fonti": sorted(set(usate)), "errori": errori}



GTFS_BUS_RT_CACHE = {}
GTFS_BUS_CACHE_LOCK = threading.Lock()


def fonti_gtfs_bus(dataset):
    if dataset == "roma":
        return ROMA + "static_gtfs.zip", ROMA + "rtgtfs_trip_updates_feed.pb"
    if dataset == "toscana":
        return TOS + "gtfs", TOS + "gtfs-rt/trip-updates"
    slug = dataset.removeprefix("busone:")
    if dataset.startswith("busone:") and slug in BUSONE_DATASETS:
        base = f"https://proxy.busone.app/{slug}/"
        return base + "gtfs.zip", base + "gtfs-rt/trip-updates.pb"
    return None, None


def gtfs_riga(archivio, nome, predicato):
    try:
        with archivio.open(nome + ".txt") as f:
            return next((r for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")) if predicato(r)), {})
    except KeyError:
        return {}


def gtfs_fermate_corsa(archivio, trip_id):
    try:
        with archivio.open("stop_times.txt") as f:
            righe = [r for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")) if r.get("trip_id") == trip_id]
    except KeyError:
        return []
    righe.sort(key=lambda r: int(r.get("stop_sequence") or 0))
    ids = {r.get("stop_id") for r in righe}
    stops = {}
    try:
        with archivio.open("stops.txt") as f:
            for r in csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig")):
                if r.get("stop_id") in ids:
                    stops[r["stop_id"]] = r
    except KeyError:
        pass
    return [(r, stops.get(r.get("stop_id"), {})) for r in righe]


def gtfs_bus_realtime(dataset, url):
    now = time.monotonic()
    with GTFS_BUS_CACHE_LOCK:
        hit = GTFS_BUS_RT_CACHE.get(dataset)
        if hit and now < hit[0]:
            return hit[1], hit[2]
    from google.transit import gtfs_realtime_pb2
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(apri_url(url))
    timestamp = int(feed.header.timestamp) if feed.header.HasField("timestamp") else None
    by_trip = {}
    for entity in feed.entity:
        if not entity.HasField("trip_update"):
            continue
        update = entity.trip_update
        trip_id = update.trip.trip_id
        if not trip_id:
            continue
        timestamp = max(timestamp or 0, int(update.timestamp) if update.HasField("timestamp") else 0) or None
        rt = {}
        for stop_update in update.stop_time_update:
            key = str(stop_update.stop_sequence) if stop_update.HasField("stop_sequence") else stop_update.stop_id
            dato = {}
            if stop_update.HasField("arrival"):
                if stop_update.arrival.HasField("time"): dato["arrivo"] = int(stop_update.arrival.time)
                if stop_update.arrival.HasField("delay"): dato["ritardo"] = int(stop_update.arrival.delay)
            if stop_update.HasField("departure"):
                if stop_update.departure.HasField("time"): dato["partenza"] = int(stop_update.departure.time)
                if stop_update.departure.HasField("delay"): dato["ritardo"] = int(stop_update.departure.delay)
            if stop_update.schedule_relationship == gtfs_realtime_pb2.TripUpdate.StopTimeUpdate.SKIPPED:
                dato["saltata"] = True
            rt[key] = dato
        by_trip[trip_id] = rt
    with GTFS_BUS_CACHE_LOCK:
        GTFS_BUS_RT_CACHE[dataset] = (time.monotonic() + 15, by_trip, timestamp)
        while len(GTFS_BUS_RT_CACHE) > 8:
            GTFS_BUS_RT_CACHE.pop(next(iter(GTFS_BUS_RT_CACHE)))
    return by_trip, timestamp


def dettagli_bus(trip_id, lat=None, lon=None, dataset="", start_date=""):
    if dataset == "anm":
        dataset = "busone:anm"
    if not trip_id:
        return {"disponibile": False, "motivo": "Il feed GPS non fornisce l’identificativo della corsa."}
    static_url, rt_url = fonti_gtfs_bus(dataset)
    if not static_url:
        return {"disponibile": False, "motivo": "Questa fonte GPS non espone un GTFS statico associabile alla corsa."}
    try:
        from datetime import date, datetime, time as dt_time, timedelta
        from zoneinfo import ZoneInfo
        archivio = zipfile.ZipFile(scarica_su_disco(static_url))
        viaggio = gtfs_riga(archivio, "trips", lambda r: r.get("trip_id") == trip_id)
        if not viaggio:
            return {"disponibile": False, "motivo": "Corsa GPS non trovata nel GTFS statico della rete."}
        route = gtfs_riga(archivio, "routes", lambda r: r.get("route_id") == viaggio.get("route_id"))
        agency_id = route.get("agency_id", "")
        agency = gtfs_riga(archivio, "agency", lambda r: r.get("agency_id", "") == agency_id) if agency_id else {}
        if not agency:
            agency = gtfs_riga(archivio, "agency", lambda r: True)
        orari = gtfs_fermate_corsa(archivio, trip_id)
        archivio.close()
        if not orari:
            return {"disponibile": False, "motivo": "Il GTFS non contiene le fermate di questa corsa."}
    except Exception as e:
        return {"disponibile": False, "motivo": "Feed GTFS non disponibile: " + str(e)}

    rt, timestamp_rt = {}, None
    if rt_url:
        try:
            aggiornamenti, timestamp_rt = gtfs_bus_realtime(dataset, rt_url)
            rt = aggiornamenti.get(trip_id, {})
        except Exception:
            pass

    try:
        zona = ZoneInfo("Europe/Rome")
    except Exception:
        zona = datetime.now().astimezone().tzinfo
    try:
        giorno = datetime.strptime(start_date, "%Y%m%d").date() if start_date else datetime.now(zona).date()
    except ValueError:
        giorno = datetime.now(zona).date()
    base = datetime.combine(giorno, dt_time.min, tzinfo=zona)
    def epoch_gtfs(orario):
        if not orario: return None
        try:
            hh, mm, ss = map(int, orario.split(":"))
            return int((base + timedelta(hours=hh, minutes=mm, seconds=ss)).timestamp())
        except (ValueError, TypeError):
            return None

    fermate = []
    for x, stop in orari:
        seq = x.get("stop_sequence", "")
        upd = rt.get(str(seq), {}) or rt.get(x.get("stop_id", ""), {})
        arr_prog, dep_prog = epoch_gtfs(x.get("arrival_time")), epoch_gtfs(x.get("departure_time"))
        arr_real, dep_real = upd.get("arrivo"), upd.get("partenza")
        if arr_real is None and arr_prog is not None and upd.get("ritardo") is not None:
            arr_real = arr_prog + upd["ritardo"]
        if dep_real is None and dep_prog is not None and upd.get("ritardo") is not None:
            dep_real = dep_prog + upd["ritardo"]
        fermate.append({
            "id": x.get("stop_id"), "nome": stop.get("stop_name") or x.get("stop_id"),
            "lat": float(stop["stop_lat"]) if stop.get("stop_lat") else None,
            "lon": float(stop["stop_lon"]) if stop.get("stop_lon") else None,
            "sequenza": int(seq or 0), "arrivo_programmato": arr_prog,
            "partenza_programmata": dep_prog, "arrivo_previsto": arr_real,
            "partenza_prevista": dep_real, "saltata": upd.get("saltata", False),
        })
    indice = None
    if lat is not None and lon is not None:
        vicine = [((f["lat"]-lat)**2 + (f["lon"]-lon)**2, i)
                  for i, f in enumerate(fermate) if f["lat"] is not None and f["lon"] is not None]
        if vicine: indice = min(vicine)[1]
    ordine = list(range(indice, len(fermate))) + list(range(0, indice)) if indice is not None else list(range(len(fermate)))
    delay = None
    for j in ordine:
        f = fermate[j]
        prog = f.get("partenza_programmata") or f.get("arrivo_programmato")
        prev = f.get("partenza_prevista") or f.get("arrivo_previsto")
        if prog and prev:
            delay = round((prev-prog)/60)
            break
    return {
        "disponibile": True, "linea": route.get("route_short_name") or route.get("route_long_name") or "?",
        "nome_linea": route.get("route_long_name") or "", "destinazione": viaggio.get("trip_headsign") or "",
        "agenzia": agency.get("agency_name") or dataset, "fermate": fermate, "indice_gps": indice,
        "ritardo_minuti": delay, "timestamp_realtime": timestamp_rt,
        "fonte_realtime": "GTFS-RT della rete" if rt else "Nessun TripUpdate per questa corsa; mostro solo il percorso programmato",
    }


ITALO_API = "https://italoinviaggio.italotreno.com/api/"
ITALO_STATIONS_CACHE = {"scadenza": 0, "stazioni": []}
ITALO_BOARD_CACHE = {}
ITALO_CACHE_LOCK = threading.Lock()


def italo_get_json(url, referer="https://italoinviaggio.italotreno.com/it/"):
    richiesta = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 (compatible; Info.Viaggi/1.0)",
        "Accept": "application/json", "Referer": referer,
    })
    with urllib.request.urlopen(richiesta, timeout=15) as risposta:
        return json.loads(risposta.read().decode("utf-8"))


def italo_stazioni():
    now = time.time()
    with ITALO_CACHE_LOCK:
        if ITALO_STATIONS_CACHE["stazioni"] and now < ITALO_STATIONS_CACHE["scadenza"]:
            return ITALO_STATIONS_CACHE["stazioni"]
    dati = italo_get_json(ITALO_API + "getStations?includeWhiteLabel=true&lang=it&ntvAjaxControlAction=getStations")
    stazioni = []
    for s in dati.get("stations", []):
        if not s.get("isItaloStation") or s.get("stationClass") != "T":
            continue
        try:
            stazioni.append({"codice": s["stationCode"], "nome": s["name"],
                             "lat": float(s["latitude"]), "lon": float(s["longitude"])})
        except (KeyError, TypeError, ValueError):
            continue
    with ITALO_CACHE_LOCK:
        ITALO_STATIONS_CACHE.update(stazioni=stazioni, scadenza=time.time() + 86400)
    return stazioni


def nome_stazione_normale(testo):
    import re, unicodedata
    testo = unicodedata.normalize("NFKD", testo or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]", "", testo)


def trova_stazione_italo(nome, lat=None, lon=None):
    stazioni = italo_stazioni()
    n = nome_stazione_normale(nome)
    esatta = next((s for s in stazioni if nome_stazione_normale(s["nome"]) == n), None)
    if esatta:
        return esatta
    if lat is None or lon is None:
        return None
    vicine = []
    for s in stazioni:
        # Approssimazione sufficiente per associare il marciapiede alla stazione, non per navigazione.
        metri = abs(s["lat"] - lat) * 111000 + abs(s["lon"] - lon) * 85000
        vicine.append((metri, s))
    distanza, stazione = min(vicine, default=(float("inf"), None), key=lambda x: x[0])
    return stazione if distanza <= 1800 else None


def italo_iso_orario(orario):
    if not orario:
        return None
    from datetime import datetime, timedelta, time as dt_time
    try:
        from zoneinfo import ZoneInfo
        zona = ZoneInfo("Europe/Rome")
    except Exception:
        zona = datetime.now().astimezone().tzinfo
    try:
        h, m = map(int, orario.split(":")[:2])
        adesso = datetime.now(zona)
        valore = adesso.replace(hour=h, minute=m, second=0, microsecond=0)
        if (valore - adesso).total_seconds() < -43200:
            valore += timedelta(days=1)
        elif (valore - adesso).total_seconds() > 43200:
            valore -= timedelta(days=1)
        return valore.isoformat()
    except (ValueError, TypeError):
        return None


def italo_tabellone(nome, lat=None, lon=None):
    stazione = trova_stazione_italo(nome, lat, lon)
    if not stazione:
        return {"disponibile": False, "motivo": "Nessuna stazione Italo corrispondente alla fermata selezionata.",
                "partenze": [], "arrivi": []}
    now = time.time()
    with ITALO_CACHE_LOCK:
        hit = ITALO_BOARD_CACHE.get(stazione["codice"])
        if hit and now < hit[0]:
            return hit[1]
    query = urllib.parse.urlencode({"CodiceStazione": stazione["codice"], "NomeStazione": stazione["nome"].lower()})
    url = ITALO_API + "RicercaStazioneService?" + query
    pagina = "https://italoinviaggio.italotreno.com/it/stazione/" + urllib.parse.quote(stazione["nome"].lower().replace(" ", "-"))
    dati = italo_get_json(url, pagina)
    def normalizza(lista):
        corse = []
        for x in lista or []:
            partenza = italo_iso_orario(x.get("OraPassaggio"))
            prevista = italo_iso_orario(x.get("NuovoOrario") or x.get("OraPassaggio"))
            if not partenza:
                continue
            try: ritardo = int(x.get("Ritardo") or 0)
            except (TypeError, ValueError): ritardo = 0
            corse.append({
                "numero": str(x.get("Numero") or ""),
                "destinazione": x.get("DescrizioneLocalita") or "",
                "programmata": partenza, "prevista": prevista or partenza,
                "ritardo": ritardo, "binario": x.get("Binario") or "",
                "informazioni": x.get("Informazioni") or x.get("Descrizione") or "",
            })
        return corse
    risultato = {"disponibile": not dati.get("IsEmpty", True), "stazione": stazione,
                 "aggiornato": dati.get("LastUpdate"),
                 "partenze": normalizza(dati.get("ListaTreniPartenza")),
                 "arrivi": normalizza(dati.get("ListaTreniArrivo"))}
    with ITALO_CACHE_LOCK:
        ITALO_BOARD_CACHE[stazione["codice"]] = (time.time() + 20, risultato)
        if len(ITALO_BOARD_CACHE) > 40:
            ITALO_BOARD_CACHE.pop(next(iter(ITALO_BOARD_CACHE)))
    return risultato


# Riserva treni: orari NAP + aggiornamenti GTFS-RT di BusOne (uso non commerciale, con attribuzione)
TRENI_GTFS = {d: {"zip": None, "indice": {}, "scadenza": 0, "rt": {}, "rt_scadenza": 0, "corse": {}}
              for d in ("trenitalia", "italo")}
TRENI_GTFS_LOCK = threading.Lock()


def righe_gtfs(archivio, nome):
    with archivio.open(nome + ".txt") as f:
        yield from csv.DictReader(io.TextIOWrapper(f, encoding="utf-8-sig"))


def indice_treni(dataset):
    d = TRENI_GTFS[dataset]
    if d["zip"] and time.time() < d["scadenza"]:
        return d
    raw = scarica_su_disco(f"https://proxy.busone.app/{dataset}/gtfs.zip")
    indice = {}
    with zipfile.ZipFile(raw) as z:
        linee = {r["route_id"]: r for r in righe_gtfs(z, "routes")}
        for r in righe_gtfs(z, "trips"):
            linea = linee.get(r.get("route_id"), {})
            for testo in (r.get("trip_short_name"), linea.get("route_short_name"),
                          linea.get("route_long_name"), r.get("trip_id")):
                numero = re.search(r"\d{2,6}", testo or "")
                if numero:
                    indice.setdefault(numero.group(), set()).add(r["trip_id"])
                    break
    d.update(zip=raw, indice=indice, corse={}, scadenza=time.time() + 21600)
    return d


def aggiornamenti_treni(dataset):
    d = TRENI_GTFS[dataset]
    if time.time() < d["rt_scadenza"]:
        return d["rt"]
    from google.transit import gtfs_realtime_pb2
    feed = gtfs_realtime_pb2.FeedMessage()
    feed.ParseFromString(apri_url(f"https://proxy.busone.app/{dataset}/gtfs-rt/trip-updates.pb"))
    d["rt"] = {e.trip_update.trip.trip_id: e.trip_update for e in feed.entity if e.HasField("trip_update")}
    d["rt_scadenza"] = time.time() + 30
    return d["rt"]


def orari_corsa(d, trip_id):
    if trip_id not in d["corse"]:
        with zipfile.ZipFile(d["zip"]) as z:
            righe = [r for r in righe_gtfs(z, "stop_times") if r["trip_id"] == trip_id]
            righe.sort(key=lambda r: int(r["stop_sequence"]))
            ids = {r["stop_id"] for r in righe}
            nomi = {r["stop_id"]: r["stop_name"] for r in righe_gtfs(z, "stops") if r["stop_id"] in ids}
        d["corse"][trip_id] = [(r, nomi.get(r["stop_id"], r["stop_id"])) for r in righe]
    return d["corse"][trip_id]


def mezzanotte_servizio(data):
    try:
        from zoneinfo import ZoneInfo
        fuso = ZoneInfo("Europe/Rome")
    except Exception:  # Windows senza il pacchetto tzdata: usa l'ora del computer
        fuso = None
    giorno = datetime.strptime(data, "%Y%m%d") if data else datetime.now(fuso)
    mezzogiorno = giorno.replace(hour=12, minute=0, second=0, microsecond=0, tzinfo=fuso)
    return mezzogiorno.timestamp() - 43200


def treno_busone(numero):
    corse = []
    for dataset in TRENI_GTFS:
        try:
            with TRENI_GTFS_LOCK:
                d = indice_treni(dataset)
                rt = aggiornamenti_treni(dataset)
                for trip_id in d["indice"].get(numero, set()) & set(rt):
                    corsa = converti_corsa(orari_corsa(d, trip_id), rt[trip_id])
                    if corsa:
                        corse.append(corsa)
        except Exception as e:
            print("BusOne", dataset, "treno", numero, ":", repr(e))
    return corse


def converti_corsa(orari, update):
    base = mezzanotte_servizio(update.trip.start_date)

    def ms(hhmmss):
        if not hhmmss:
            return None
        h, m, sec = map(int, hhmmss.split(":"))
        return int((base + h * 3600 + m * 60 + sec) * 1000)

    per_fermata = {}
    for u in update.stop_time_update:
        per_fermata[str(u.stop_sequence) if u.HasField("stop_sequence") else u.stop_id] = u
    fermate, ritardo, trovato = [], 0, False
    for riga, nome in orari:
        arr, par = ms(riga.get("arrival_time")), ms(riga.get("departure_time"))
        u = per_fermata.get(str(int(riga["stop_sequence"]))) or per_fermata.get(riga["stop_id"])
        stime = {}
        for chiave, campo, teorico in (("arrivo_stimato", "arrival", arr), ("partenza_stimata", "departure", par)):
            if u is not None and u.HasField(campo) and teorico:
                evento = getattr(u, campo)
                if evento.HasField("time"):
                    ritardo, trovato = int(evento.time) - teorico // 1000, True
                elif evento.HasField("delay"):
                    ritardo, trovato = evento.delay, True
            stime[chiave] = teorico + ritardo * 1000 if teorico and trovato else None
        fermate.append({"stazione": nome, "arrivo_teorico": arr, "partenza_teorica": par,
                        "programmata": par or arr, **stime})
    if not fermate or not trovato:
        return None
    adesso = time.time() * 1000
    prossima = next((f for f in fermate if (f["partenza_stimata"] or f["arrivo_stimato"] or f["programmata"] or 0) > adesso), fermate[-1])
    stima = prossima["arrivo_stimato"] or prossima["partenza_stimata"]
    teorico = prossima["arrivo_teorico"] or prossima["partenza_teorica"]
    return {"fonte": "BusOne", "fermate": fermate, "oraUltimoRilevamento": None, "stazioneUltimoRilevamento": None,
            "ritardo": round((stima - teorico) / 60000) if stima and teorico else 0}


# POOL_TRENI definito vicino alla cache treni


def treni_insieme(numeri):
    lavori = {n: POOL_TRENI.submit(cerca_treno, n) for n in numeri}
    wait(lavori.values(), timeout=12)
    return {n: f.result() if f.done() and not f.exception() else None for n, f in lavori.items()}


class Gestore(BaseHTTPRequestHandler):
    def rispondi(self, codice, tipo, corpo, headers=None):
        self.send_response(codice)
        charset = "; charset=utf-8" if tipo.startswith(("text/", "application/json", "application/manifest+json", "application/javascript")) else ""
        self.send_header("Content-Type", tipo + charset)
        for nome, valore in (headers or {}).items():
            self.send_header(nome, valore)
        if not any(nome.lower() == "content-length" for nome in (headers or {})):
            self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(corpo)

    def do_HEAD(self):
        percorso = urllib.parse.urlparse(self.path).path
        if percorso == "/":
            return self.rispondi(200, "text/html", PAGINA.encode())
        return self.rispondi(404, "text/plain", b"Non trovato")

    def do_GET(self):
        percorso = urllib.parse.urlparse(self.path).path
        if percorso == "/":
            return self.rispondi(200, "text/html", PAGINA.encode())
        if percorso == "/icon.png":
            return self.rispondi(200, "image/png", png_icon(180), {"Cache-Control": "public, max-age=86400"})
        if percorso == "/icon-192.png":
            return self.rispondi(200, "image/png", png_icon(192), {"Cache-Control": "public, max-age=86400"})
        if percorso == "/icon-512.png":
            return self.rispondi(200, "image/png", png_icon(512), {"Cache-Control": "public, max-age=86400"})
        if percorso == "/manifest.webmanifest":
            return self.rispondi(200, "application/manifest+json", json.dumps(PWA_MANIFEST, ensure_ascii=False).encode(), {"Cache-Control": "no-cache"})
        if percorso == "/service-worker.js":
            return self.rispondi(200, "application/javascript", PWA_WORKER.encode(), {"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})
        if percorso == "/italo-board":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                nome_stazione = q.get("name", [""])[0]
                lat = float(q["lat"][0]) if q.get("lat") else None
                lon = float(q["lon"][0]) if q.get("lon") else None
                return self.rispondi(200, "application/json", json.dumps(italo_tabellone(nome_stazione, lat, lon), ensure_ascii=False).encode())
            except Exception as e:
                return self.rispondi(502, "application/json", json.dumps({"disponibile": False, "motivo": str(e)}).encode())
        if percorso == "/bus":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                area = [float(q[k][0]) for k in ("s", "o", "n", "e")]
                return self.rispondi(200, "application/json", json.dumps(bus_in_zona(*area)).encode())
            except ImportError:
                return self.rispondi(500, "text/plain", b"Esegui prima: pip install gtfs-realtime-bindings")
            except Exception as e:
                return self.rispondi(502, "text/plain", f"Posizioni non disponibili: {e}".encode())
        if percorso == "/bus-info":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                trip_id = q.get("trip", [""])[0]
                lat = float(q["lat"][0]) if q.get("lat") else None
                lon = float(q["lon"][0]) if q.get("lon") else None
                dataset = q.get("dataset", [""])[0]
                start_date = q.get("startDate", [""])[0]
                with LAVORO_BUS:
                    payload = dettagli_bus(trip_id, lat, lon, dataset, start_date)
                return self.rispondi(200, "application/json", json.dumps(payload, ensure_ascii=False).encode())
            except ImportError:
                return self.rispondi(500, "text/plain", b"Esegui prima: pip install gtfs-realtime-bindings")
            except Exception as e:
                return self.rispondi(502, "text/plain", f"Dettagli autobus non disponibili: {e}".encode())
        if percorso == "/stato-vt":
            try:
                testo = scarica(VT + "cercaNumeroTrenoTrenoAutocomplete/9544")
                esito = "ok" if testo.strip() else "risposta vuota"
            except Exception as e:
                esito = repr(e)
            try:
                with TRENI_GTFS_LOCK:
                    d = indice_treni("trenitalia")
                    rt = aggiornamenti_treni("trenitalia")
                collegate = set().union(*d["indice"].values()) & set(rt)
                feed = f"{len(d['indice'])} numeri treno, {len(rt)} aggiornamenti, {len(collegate)} collegati all'orario"
            except Exception as e:
                feed = repr(e)
            return self.rispondi(200, "text/plain", f"ViaggiaTreno: {esito}\nBusOne: {feed}".encode())
        if percorso == "/treni":
            richiesti = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("n", [""])[0]
            numeri = [n for n in dict.fromkeys(richiesti.split(",")) if n.isdigit() and len(n) <= 6][:30]
            return self.rispondi(200, "application/json", json.dumps(treni_insieme(numeri)).encode())
        if percorso == "/treno":
            numero = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).get("n", [""])[0]
            if not numero.isdigit():
                return self.rispondi(400, "text/plain", b"Numero non valido")
            try:
                return self.rispondi(200, "application/json", json.dumps(cerca_treno(numero)).encode())
            except Exception as e:
                return self.rispondi(502, "text/plain", f"Dati treno non disponibili: {e}".encode())
        if percorso == "/reverse":
            try:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                lat, lon = float(q["lat"][0]), float(q["lon"][0])
                url = (
                    "https://nominatim.openstreetmap.org/reverse?"
                    + urllib.parse.urlencode(
                        {
                            "lat": lat,
                            "lon": lon,
                            "format": "jsonv2",
                            "zoom": 17,
                            "addressdetails": 1,
                            "namedetails": 1,
                        }
                    )
                )
                req = urllib.request.Request(
                    url, headers={"User-Agent": f"BusVicino/0.1 ({CONTATTO})"}
                )
                with urllib.request.urlopen(req, timeout=12) as r:
                    dati = json.loads(r.read().decode())
                addr = dati.get("address") or {}
                # priorità: autostrada / superstrada / strada con ref
                candidati = []
                for chiave in (
                    "motorway",
                    "motorway_link",
                    "trunk",
                    "trunk_link",
                    "primary",
                    "secondary",
                    "road",
                    "unclassified",
                    "tertiary",
                    "residential",
                    "pedestrian",
                ):
                    if addr.get(chiave):
                        candidati.append(addr[chiave])
                ref = addr.get("ref") or ""
                nome = candidati[0] if candidati else (dati.get("name") or "")
                if ref and nome and ref not in nome:
                    strada = f"{nome} ({ref})"
                elif ref and not nome:
                    strada = ref
                elif nome:
                    strada = nome
                else:
                    # display_name tipo "A1, ..."
                    strada = (dati.get("display_name") or "").split(",")[0].strip()
                dettaglio = ""
                for chiave in ("suburb", "neighbourhood", "city_district", "hamlet", "quarter"):
                    if addr.get(chiave):
                        dettaglio = addr[chiave]
                        break
                citta = (
                    addr.get("city")
                    or addr.get("town")
                    or addr.get("village")
                    or addr.get("municipality")
                    or addr.get("county")
                    or ""
                )
                payload = {
                    "strada": strada,
                    "dettaglio": dettaglio,
                    "citta": citta,
                    "provincia": addr.get("state") or addr.get("county") or "",
                    "display": dati.get("display_name") or "",
                    "lat": lat,
                    "lon": lon,
                }
                return self.rispondi(200, "application/json", json.dumps(payload, ensure_ascii=False).encode())
            except Exception as e:
                return self.rispondi(502, "text/plain", f"Geocoding non disponibile: {e}".encode())
        if percorso not in PERMESSI:
            return self.rispondi(404, "text/plain", b"Non trovato")
        richiesta = urllib.request.Request(
            API + self.path, headers={"User-Agent": f"BusVicino/0.1 ({CONTATTO})"})
        try:
            with urllib.request.urlopen(richiesta, timeout=20) as r:
                self.rispondi(200, "application/json", r.read())
        except urllib.error.HTTPError as e:
            self.rispondi(e.code, "text/plain", f"errore {e.code} del servizio".encode())
        except OSError:
            self.rispondi(502, "text/plain", b"controlla la connessione")

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    if not CONTATTO:
        raise SystemExit("Apri bus_app.py e scrivi la tua email in CONTATTO, poi riavvia.")
    server = ThreadingHTTPServer(("0.0.0.0", PORTA), Gestore)
    indirizzo = f"http://localhost:{PORTA}"
    print("Info.Viaggi in ascolto sulla porta", PORTA)
    if not AMBIENTE_HOSTING:
        print("App aperta su", indirizzo, "- chiudi questa finestra per fermarla.")
        threading.Timer(1, webbrowser.open, [indirizzo]).start()
    server.serve_forever()
