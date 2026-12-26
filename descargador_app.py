# -*- coding: utf-8 -*-
"""
Descargador Pro — interfaz visual estilo Internet Download Manager.

Novedades de esta versión:
  · Pestañas por plataforma: YouTube, TikTok, Instagram, Pinterest,
    Facebook y Archivos (cada una con su consejo y motor adecuado).
  · Botón PEGAR: copia el enlace del portapapeles al campo URL y
    detecta la plataforma automáticamente.
  · DETENER de verdad: corta también las descargas de vídeo (yt-dlp),
    guardando lo bajado para poder retomar.
  · Gráfico de velocidad rediseñado y adaptativo (se ajusta al tamaño
    de la ventana, con curva suave, pico marcado y punto pulsante).
  · Motor de vídeos = el mismo yt-dlp que el descargador CLI (descargar.py),
    con ffmpeg incluido en el exe y selector de CALIDAD.
  · Más animación: pulso de estado, brillo del botón, barrido de luz.
  · Los archivos se bajan con UNA sola conexión (modo simple y estable),
    sin núcleos paralelos, para no entorpecer servidores sensibles.
"""

import math
import os
import queue
import re
import shutil
import sys
import threading
import time
from collections import deque
from pathlib import Path
from urllib.parse import urlparse, unquote

import tkinter as tk
import customtkinter as ctk
import requests

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("blue")

# ---- Paleta -----------------------------------------------------------------
BG = "#0e1320"
CARD = "#1a1f2b"
CARD2 = "#12161f"
ACCENT = "#2e9bff"
ACCENT_BRIGHT = "#6cb8ff"
GREEN = "#3ddc84"
RED = "#ff5c5c"
ORANGE = "#f5a623"
MUTED = "#8b95a5"
TEXT = "#dfe7f3"

PLATAFORMAS = {
    "instagram.com", "instagr.am",
    "tiktok.com", "vm.tiktok.com",
    "youtube.com", "youtu.be", "music.youtube.com",
    "facebook.com", "fb.watch", "fb.me",
    "twitter.com", "x.com", "fxtwitter.com",
    "pinterest.com", "pin.it",
    "vimeo.com", "dailymotion.com",
    "reddit.com", "redd.it",
    "twitch.tv", "soundcloud.com",
}

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36")

# ---- Pestañas por plataforma --------------------------------------------------
TABS = ["YouTube", "TikTok", "Instagram", "Pinterest", "Facebook", "Archivos"]
TAB_INFO = {
    "YouTube": ("Pega el enlace del vídeo (youtube.com o youtu.be)",
                "Vídeo de YouTube: elige CALIDAD para que pese menos."),
    "TikTok": ("Pega el enlace del vídeo de TikTok (tiktok.com o vm.tiktok.com)",
               "Vídeo de TikTok con el mismo motor que YouTube."),
    "Instagram": ("Pega el enlace del Reel o la publicación (instagram.com)",
                  "Reel o foto de Instagram. Si pide cuenta, te lo diremos."),
    "Pinterest": ("Pega el enlace del pin (pinterest.com o pin.it)",
                  "Pin de Pinterest con vídeo o imagen."),
    "Facebook": ("Pega el enlace del vídeo (facebook.com o fb.watch)",
                 "Vídeo de Facebook. Algunos requieren sesión."),
    "Archivos": ("Pega la URL del archivo (zip, pdf, mp4, exe...)",
                 "Archivo directo: se baja con una sola conexión, estable y sin cortes."),
}


def tab_de_url(url):
    """Devuelve el nombre de la pestaña que corresponde a la URL, o None."""
    h = host_de(url)
    if not h:
        return None
    if "youtu" in h:
        return "YouTube"
    if "tiktok" in h:
        return "TikTok"
    if "instagram" in h or h == "instagr.am":
        return "Instagram"
    if "pinterest" in h or h == "pin.it":
        return "Pinterest"
    if "facebook" in h or h in ("fb.watch", "fb.me") or h.endswith("fb.com"):
        return "Facebook"
    return None


# ---- helpers ----------------------------------------------------------------
def host_de(url):
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def es_plataforma(url):
    h = host_de(url)
    return any(h == p or h.endswith("." + p) for p in PLATAFORMAS)


def recurso(nombre):
    """Busca un archivo dentro del exe empacado o junto al exe."""
    if getattr(sys, "frozen", False):
        p = Path(getattr(sys, "_MEIPASS", "")) / nombre
        if p.exists():
            return str(p)
    p = Path(sys.executable).parent / nombre
    if p.exists():
        return str(p)
    return None


def _fmt_bytes(n):
    n = float(n)
    for unit in ["B", "KB", "MB", "GB"]:
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} TB"


def _fmt_vel(bps):
    return _fmt_bytes(bps) + "/s"


def _fmt_eta(seg):
    if seg <= 0 or seg == float("inf"):
        return "—"
    seg = int(seg)
    if seg < 60:
        return f"{seg}s"
    if seg < 3600:
        return f"{seg // 60}m {seg % 60}s"
    return f"{seg // 3600}h {(seg % 3600) // 60}m"


def _valor_agradable(v):
    if v <= 0:
        return 1.0
    exp = math.floor(math.log10(v))
    base = 10 ** exp
    for m in (1, 2, 2.5, 5, 10):
        if v <= m * base:
            return m * base
    return 10 * base


def _mezcla(c1, c2, k):
    k = max(0.0, min(1.0, k))
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * k):02x}" for x, y in zip(a, b))


def _puntos_redondeado(x0, y0, x1, y1, r, pasos=6):
    p = []
    for cx, cy, a0, a1 in [
        (x0 + r, y0 + r, 180, 270),
        (x1 - r, y0 + r, 270, 360),
        (x1 - r, y1 - r, 0, 90),
        (x0 + r, y1 - r, 90, 180),
    ]:
        for k in range(pasos + 1):
            a = math.radians(a0 + (a1 - a0) * k / pasos)
            p.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return p


def _suavizar(vals):
    """Suaviza con media ponderada [1,2,1] para una curva estable."""
    if len(vals) < 3:
        return list(vals)
    out = [vals[0]]
    for i in range(1, len(vals) - 1):
        out.append((vals[i - 1] + 2 * vals[i] + vals[i + 1]) / 4)
    out.append(vals[-1])
    return out


# ---- estado compartido motor <-> interfaz ----------------------------------
class EstadoDescarga:
    def __init__(self):
        self.lock = threading.Lock()
        self.tam_total = 0
        self.bajados = 0
        self.conns = []          # [{"ini":int,"fin":int,"done":int,"done_flag":bool}]
        self.fase = "espera"     # espera|analizando|descargando|fusionando|completado|error|detenido
        self.error = None
        self.ruta = None
        self.nombre = ""


class DetenidoError(Exception):
    """Se lanza cuando el usuario pulsa DETENER durante una descarga."""


# ---- motor de descarga -------------------------------------------------------
class MotorDescarga:
    def __init__(self, url, carpeta, cancelar, estado, log, max_altura=None):
        self.url = url.strip()
        self.max_altura = max_altura
        self.carpeta = Path(carpeta)
        self.cancelar = cancelar
        self.e = estado
        self.log = log
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA})

    def nombre_desde_url(self):
        return unquote(os.path.basename(urlparse(self.url).path)) or "descarga"

    def iniciar(self):
        try:
            if es_plataforma(self.url):
                # los vídeos pueden fallar por bloqueos temporales (403) o cortes de red:
                # reintentar con esperas crecientes
                for intento in range(3):
                    if self.cancelar.is_set():
                        raise DetenidoError()
                    try:
                        self._descargar_plataforma()
                        break
                    except DetenidoError:
                        raise
                    except Exception:
                        if self.cancelar.is_set():
                            raise DetenidoError()
                        if intento == 2:
                            raise
                        espera = 3 + 5 * intento
                        self.log(f"Bloqueo temporal — reintentando en {espera} segundos...")
                        time.sleep(espera)
            else:
                self._descargar_directo()
        except DetenidoError:
            with self.e.lock:
                self.e.fase = "detenido"
            self.log("Detenido por el usuario. Lo bajado queda guardado y se puede retomar.")
        except Exception as e:
            if self.cancelar.is_set():
                with self.e.lock:
                    self.e.fase = "detenido"
                self.log("Detenido por el usuario. Lo bajado queda guardado y se puede retomar.")
                return
            with self.e.lock:
                self.e.fase = "error"
                self.e.error = str(e)
            self.log(f"Error: {e}")

    # --- archivo directo: una sola conexión, modo simple y estable ----------
    def _descargar_directo(self):
        with self.e.lock:
            self.e.fase = "analizando"
        r = self.s.head(self.url, allow_redirects=True, timeout=15)
        r.raise_for_status()
        tam = int(r.headers.get("Content-Length", 0))
        nombre = None
        m = re.search(r'filename\*?="?([^";]+)"?', r.headers.get("Content-Disposition", ""))
        if m:
            nombre = unquote(m.group(1).strip())
        destino = self.carpeta / (nombre or self.nombre_desde_url())
        self.carpeta.mkdir(parents=True, exist_ok=True)

        with self.e.lock:
            self.e.tam_total = tam
            self.e.nombre = destino.name
            self.e.conns = [{"ini": 0, "fin": tam, "done": 0, "done_flag": False}]
            self.e.fase = "descargando"

        # una sola conexión; si el servidor corta, se reintenta automáticamente
        for intento in range(4):
            if self.cancelar.is_set():
                break
            rr = None
            try:
                rr = self.s.get(self.url, timeout=30, stream=True)
                rr.raise_for_status()
                with open(destino, "wb") as f:
                    for chunk in rr.iter_content(1 << 16):
                        if self.cancelar.is_set():
                            break
                        f.write(chunk)
                        with self.e.lock:
                            self.e.bajados += len(chunk)
                            self.e.conns[0]["done"] += len(chunk)
                rr.close()
                break
            except Exception:
                if rr:
                    try:
                        rr.close()
                    except Exception:
                        pass
                if intento < 3 and not self.cancelar.is_set():
                    self.log(f"Corte de red — reintento de descarga ({intento + 2}/4)...")
                    time.sleep(1 + intento)

        if self.cancelar.is_set():
            if self.e.bajados == 0 and destino.exists():
                try:
                    destino.unlink()
                except Exception:
                    pass
            with self.e.lock:
                self.e.fase = "detenido"
            self.log(f"Detenido por el usuario. Parcial guardado: {destino.name}")
            return

        if not destino.exists():
            raise RuntimeError("La descarga no pudo completarse (sin conexión al servidor)")
        real = destino.stat().st_size
        if tam and real != tam:
            raise RuntimeError(f"Tamaño incorrecto: {real} bytes (esperado {tam})")
        with self.e.lock:
            self.e.ruta = str(destino)
            self.e.fase = "completado"
        self.log(f"Completado: {destino}")

    # --- vídeo / red social (yt-dlp, el motor del descargador CLI) ----------
    def _descargar_plataforma(self):
        import yt_dlp

        with self.e.lock:
            self.e.fase = "analizando"
            self.e.conns = [{"ini": 0, "fin": 0, "done": 0, "done_flag": False}]

        def hook(d):
            # DETENER real: corta la descarga de yt-dlp en cualquier momento
            if self.cancelar.is_set():
                raise DetenidoError()
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
                bajado = d.get("downloaded_bytes") or 0
                with self.e.lock:
                    self.e.tam_total = total
                    self.e.bajados = bajado
                    if self.e.conns:
                        self.e.conns[0]["fin"] = total
                        self.e.conns[0]["done"] = bajado
                self.e.fase = "descargando"
            elif d["status"] == "finished":
                with self.e.lock:
                    self.e.fase = "fusionando"
                self.log("Fusionando vídeo y audio...")

        self.carpeta.mkdir(parents=True, exist_ok=True)
        ff = shutil.which("ffmpeg") or recurso("ffmpeg.exe")
        fmt = "bv*+ba/b"
        if self.max_altura:
            fmt = f"bv*[height<={self.max_altura}]+ba/b[height<={self.max_altura}]"
        cfg = {
            "outtmpl": str(self.carpeta / "%(title).100s [%(id).25s].%(ext)s"),
            "noplaylist": True,
            "format": fmt,
            "merge_output_format": "mp4",
            "retries": 10,
            "fragment_retries": 10,
            "socket_timeout": 15,
            "quiet": True,
            "no_warnings": True,
            "noprogress": True,
            "progress_hooks": [hook],
        }
        if ff:
            cfg["ffmpeg_location"] = ff
        # algunos vídeos (p. ej. TikTok) no ofrecen el formato "bv*+ba/b":
        # se prueba con formatos más simples hasta que uno funcione
        info = None
        ultimo = None
        for f in [fmt, "b", "b[ext=mp4]", "w"]:
            cfg["format"] = f
            try:
                with yt_dlp.YoutubeDL(cfg) as ydl:
                    info = ydl.extract_info(self.url, download=True)
                break
            except DetenidoError:
                raise
            except Exception as exc:
                ultimo = exc
                if "format" not in str(exc).lower():
                    raise
                self.log(f"Formato no disponible en el servidor — reintentando con {f}...")
        if info is None:
            raise ultimo
        titulo = info.get("title")
        if titulo:
            self.log(f"  Título: {titulo}")
        vid = info.get("id", "")
        candidatos = [p for p in self.carpeta.iterdir() if vid[:25] in p.name]
        ruta = max(candidatos, key=lambda p: p.stat().st_mtime) if candidatos else None
        with self.e.lock:
            if self.e.conns:
                self.e.conns[0]["done_flag"] = True
            if self.cancelar.is_set():
                self.e.fase = "detenido"
            else:
                self.e.ruta = str(ruta) if ruta else None
                self.e.fase = "completado"
        if self.cancelar.is_set():
            self.log(f"Detenido por el usuario. El archivo quedó en: {ruta}")
        else:
            self.log(f"Completado: {ruta}")


# ---- aplicación -------------------------------------------------------------
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("Descargador Pro")
        ico = recurso("icono.ico")
        if ico:
            try:
                self.iconbitmap(ico)
            except Exception:
                pass
        self.cola = queue.Queue()
        self.estado = None
        self.cancelar = None
        self._t_detener = None
        self._flag_interno = False
        self._cerrado = True
        self._hist = deque(maxlen=400)
        self._muestas = deque(maxlen=60)
        self._max_vel = 0.0
        self._ultimo_muestreo = 0.0
        self._ultimo_texto = 0.0
        self._ultimo_glow = 0.0
        self._vel_actual = 0.0
        self.tab = "YouTube"
        self._tab_btns = {}
        self._construir()
        self._ajustar_tamano()
        self.after(60, self._animar)
        self.after(100, self._procesar_cola)

    # --- construcción de la interfaz ----------------------------------------
    def _construir(self):
        # encabezado
        cab = ctk.CTkFrame(self, fg_color="transparent")
        cab.pack(fill="x", padx=20, pady=(12, 2))
        ctk.CTkLabel(cab, text="Descargador Pro", font=ctk.CTkFont(size=22, weight="bold")).pack(side="left")
        ctk.CTkLabel(cab, text="  modo estable · archivos y vídeos", text_color=MUTED,
                     font=ctk.CTkFont(size=12)).pack(side="left", padx=6, pady=(5, 0))

        # barra de pestañas por plataforma
        tabs = ctk.CTkFrame(self, fg_color="transparent")
        tabs.pack(fill="x", padx=20, pady=(2, 4))
        for i, nombre in enumerate(TABS):
            b = ctk.CTkButton(tabs, text=nombre, height=32,
                              font=ctk.CTkFont(size=12, weight="bold"),
                              command=lambda n=nombre: self._set_tab(n))
            b.grid(row=0, column=i, padx=3, sticky="ew")
            tabs.columnconfigure(i, weight=1)
            self._tab_btns[nombre] = b
        self._pintar_tabs()

        # tarjeta de entrada
        card = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(card, text="ENLACE", text_color=MUTED,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=16, pady=(10, 2))
        fila_url = ctk.CTkFrame(card, fg_color="transparent")
        fila_url.pack(fill="x", padx=16)
        self.entry_url = ctk.CTkEntry(fila_url, height=42, font=ctk.CTkFont(size=14))
        self.entry_url.pack(side="left", fill="both", expand=True)
        self.btn_pegar = ctk.CTkButton(fila_url, text="PEGAR", width=84, height=42,
                                       fg_color=CARD2, hover_color="#232a36",
                                       font=ctk.CTkFont(size=13, weight="bold"),
                                       command=self._pegar)
        self.btn_pegar.pack(side="right", padx=(8, 0))
        self.lbl_hint = ctk.CTkLabel(card, text="", text_color=MUTED,
                                     font=ctk.CTkFont(size=10), wraplength=880, justify="left")
        self.lbl_hint.pack(anchor="w", padx=16, pady=(2, 0))
        self._set_tab_textos()

        ctk.CTkLabel(card, text="CARPETA", text_color=MUTED,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=16, pady=(8, 2))
        fila = ctk.CTkFrame(card, fg_color="transparent")
        fila.pack(fill="x", padx=16)
        self.entry_carpeta = ctk.CTkEntry(fila, height=38, font=ctk.CTkFont(size=13))
        self.entry_carpeta.pack(side="left", fill="both", expand=True)
        self.entry_carpeta.insert(0, str(Path.home() / "Downloads"))
        ctk.CTkButton(fila, text="Examinar", width=86, height=38, command=self._examinar).pack(side="right", padx=(8, 0))

        # control de calidad (los archivos se bajan con una sola conexión)
        ctrl = ctk.CTkFrame(card, fg_color="transparent")
        ctrl.pack(fill="x", padx=16, pady=(10, 10))
        ctrl.columnconfigure(0, weight=1)
        col2 = ctk.CTkFrame(ctrl, fg_color="transparent")
        col2.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(col2, text="CALIDAD (vídeos)", text_color=MUTED,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w")
        self.opt_calidad = ctk.CTkOptionMenu(col2,
                                             values=["Máxima", "1080p", "720p", "480p", "360p (ligero)"],
                                             height=34, font=ctk.CTkFont(size=13))
        self.opt_calidad.set("Máxima")
        self.opt_calidad.configure(command=self._actualizar_calidad)
        self.opt_calidad.pack(fill="x")
        self.lbl_calidad = ctk.CTkLabel(col2, text="En vídeos largos puede pesar varios GB",
                                        text_color=MUTED, font=ctk.CTkFont(size=10))
        self.lbl_calidad.pack(anchor="w")

        # fila de botones
        fila_btn = ctk.CTkFrame(self, fg_color="transparent")
        fila_btn.pack(fill="x", padx=20, pady=4)
        self.btn = ctk.CTkButton(fila_btn, text="DESCARGAR", height=46, fg_color=ACCENT,
                                 hover_color="#1d7fe0", font=ctk.CTkFont(size=15, weight="bold"),
                                 command=self._descargar)
        self.btn.pack(side="left", fill="both", expand=True)
        self.btn_detener = ctk.CTkButton(fila_btn, text="DETENER", height=46, width=110,
                                         fg_color="#3a2f2f", hover_color="#544040",
                                         font=ctk.CTkFont(size=14, weight="bold"),
                                         command=self._detener, state="disabled")
        self.btn_detener.pack(side="right", padx=(10, 0))

        # tarjeta de estadísticas
        stats = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        stats.pack(fill="x", padx=20, pady=4)
        self.lbl_fase = ctk.CTkLabel(stats, text="●  Listo", text_color=MUTED,
                                     font=ctk.CTkFont(size=13, weight="bold"))
        self.lbl_fase.pack(anchor="w", padx=16, pady=(10, 2))
        grid = ctk.CTkFrame(stats, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(0, 10))
        grid.columnconfigure(0, weight=1)
        grid.columnconfigure(1, weight=1)
        grid.columnconfigure(2, weight=1)
        c1 = ctk.CTkFrame(grid, fg_color="transparent")
        c1.grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(c1, text="VELOCIDAD", text_color=MUTED, font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w")
        self.lbl_vel = ctk.CTkLabel(c1, text="—", text_color=ACCENT, font=ctk.CTkFont(size=22, weight="bold"))
        self.lbl_vel.pack(anchor="w")
        c2 = ctk.CTkFrame(grid, fg_color="transparent")
        c2.grid(row=0, column=1, sticky="w")
        ctk.CTkLabel(c2, text="PROGRESO", text_color=MUTED, font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w")
        self.lbl_prog = ctk.CTkLabel(c2, text="—", text_color=TEXT, font=ctk.CTkFont(size=16, weight="bold"))
        self.lbl_prog.pack(anchor="w")
        c3 = ctk.CTkFrame(grid, fg_color="transparent")
        c3.grid(row=0, column=2, sticky="e")
        ctk.CTkLabel(c3, text="TIEMPO RESTANTE", text_color=MUTED, font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="e")
        self.lbl_eta = ctk.CTkLabel(c3, text="—", text_color=TEXT, font=ctk.CTkFont(size=16, weight="bold"))
        self.lbl_eta.pack(anchor="e")

        # gráfico de velocidad (canvas adaptativo)
        card_g = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card_g.pack(fill="x", padx=20, pady=4)
        ctk.CTkLabel(card_g, text="Velocidad de descarga — últimos 30 segundos", text_color=MUTED,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=16, pady=(10, 0))
        self.c_graph = tk.Canvas(card_g, height=128, bg=CARD2, highlightthickness=0)
        self.c_graph.pack(fill="x", padx=16, pady=(6, 12))

        # barra principal con efectos (canvas adaptativo)
        card_b = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14)
        card_b.pack(fill="x", padx=20, pady=4)
        self.c_barra = tk.Canvas(card_b, height=42, bg=CARD2, highlightthickness=0)
        self.c_barra.pack(fill="x", padx=16, pady=(10, 12))

        # registro
        ctk.CTkLabel(self, text="Actividad", text_color=MUTED,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=20, pady=(6, 2))
        self.log = ctk.CTkTextbox(self, height=88, fg_color=CARD2, font=ctk.CTkFont(family="Consolas", size=11))
        self.log.pack(fill="both", expand=True, padx=20, pady=(0, 12))
        self.log.insert("end", "Listo. Pulsa PEGAR (o Ctrl+V) y luego DESCARGAR.\n")
        self.log.configure(state="disabled")

    def _ajustar_tamano(self):
        """Ajusta la ventana al contenido real para que nothing se corte."""
        self.update_idletasks()
        req_h = self.winfo_reqheight()
        req_w = self.winfo_reqwidth()
        self.geometry(f"1060x{max(req_h, 640)}")
        self.minsize(max(req_w, 900), req_h)

    # --- pestañas -------------------------------------------------------------
    def _pintar_tabs(self):
        for n, b in self._tab_btns.items():
            if n == self.tab:
                b.configure(fg_color=ACCENT, text_color="#ffffff",
                            hover_color="#1d7fe0")
            else:
                b.configure(fg_color=CARD2, text_color=MUTED, hover_color="#232a36")

    def _set_tab(self, nombre):
        self.tab = nombre
        self._pintar_tabs()
        self._set_tab_textos()

    def _set_tab_textos(self):
        ph, hint = TAB_INFO.get(self.tab, ("", ""))
        try:
            self.entry_url.configure(placeholder_text=ph)
        except Exception:
            pass
        self.lbl_hint.configure(text=hint)

    def _pegar(self):
        try:
            txt = self.clipboard_get()
        except Exception:
            self._log("El portapapeles está vacío.")
            return
        m = re.search(r"https?://[^\s\"'<>]+", txt)
        url = m.group(0) if m else txt.strip()
        if not url:
            self._log("El portapapeles está vacío.")
            return
        self.entry_url.delete(0, "end")
        self.entry_url.insert(0, url)
        detectada = tab_de_url(url)
        if detectada and detectada != self.tab:
            self._set_tab(detectada)
            self._log(f"  Detectado automáticamente: {detectada}")
        self._log(f"Pegado del portapapeles: {url}")

    # --- acciones -------------------------------------------------------------
    def _actualizar_calidad(self, val):
        avisos = {
            "Máxima": "Máxima · en vídeos largos puede pesar varios GB",
            "1080p": "1080p · buena calidad, tamaño medio",
            "720p": "720p · equilibrada, tarda menos",
            "480p": "480p · ligera, descarga rápida",
            "360p (ligero)": "360p · la más rápida y ligera",
        }
        self.lbl_calidad.configure(text=avisos.get(val, ""))

    def _examinar(self):
        from tkinter import filedialog
        carpeta = filedialog.askdirectory()
        if carpeta:
            self.entry_carpeta.delete(0, "end")
            self.entry_carpeta.insert(0, carpeta)

    def _log(self, msg):
        self.cola.put(("log", msg))

    def _descargar(self):
        url = self.entry_url.get().strip()
        if not url:
            self._log("Pega o escribe una URL primero (el botón PEGAR usa el portapapeles).")
            return
        if not re.match(r"^https?://", url):
            self._log("La URL debe empezar por http:// o https://")
            return
        detectada = tab_de_url(url)
        if detectada:
            if detectada != self.tab:
                self._set_tab(detectada)
                self._log(f"  La pestaña cambió a {detectada}: el enlace es de esa plataforma.")
        elif self.tab != "Archivos":
            self._log(f"  Nota: la pestaña es {self.tab}, pero el enlace parece un archivo "
                      "directo — lo manejo igualmente con descarga simple.")

        carpeta = self.entry_carpeta.get().strip() or str(Path.home() / "Downloads")

        # reset de estado visual y de medidas
        self._hist.clear()
        self._muestas.clear()
        self._max_vel = 0.0
        self._vel_actual = 0.0
        self._cerrado = False
        self.cancelar = threading.Event()
        self._t_detener = None
        st = EstadoDescarga()
        self.estado = st
        tipo = "vídeo / red social" if es_plataforma(url) else "archivo directo"
        self._log(f"▶ {url}")
        self._log(f"  Tipo: {tipo}" + (f" · calidad {self.opt_calidad.get()}" if es_plataforma(url)
                                       else " · modo simple (una sola conexión, estable)"))

        self.btn.configure(state="disabled", text="Descargando...")
        self.btn_detener.configure(state="normal")
        self.lbl_fase.configure(text="●  Analizando...", text_color=MUTED)

        mapa_calidad = {"Máxima": None, "1080p": 1080, "720p": 720,
                        "480p": 480, "360p (ligero)": 360}
        max_altura = mapa_calidad.get(self.opt_calidad.get())
        if es_plataforma(url):
            self._log("  Analizando vídeo... en enlaces largos puede tardar un momento "
                      "antes de ver el progreso.")
        motor = MotorDescarga(url, carpeta, self.cancelar, st, self._log,
                              max_altura=max_altura)
        threading.Thread(target=motor.iniciar, daemon=True).start()

    def _detener(self):
        if self.cancelar:
            self.cancelar.set()
            self._t_detener = time.time()
            self._log("Deteniendo... se guardará lo bajado hasta ahora (se puede retomar).")

    # --- bucle de animación y actualización ----------------------------------
    def _animar(self):
        # el bucle de animación NUNCA debe morir: si algo interno falla,
        # se registra una vez y se sigue actualizando (la UI nunca queda colgada)
        try:
            self._animar_cuerpo()
        except Exception as exc:
            if not self._flag_interno:
                self._flag_interno = True
                self._log(f"Aviso interno de la interfaz (el bucle sigue vivo): {exc}")
        self.after(60, self._animar)

    def _animar_cuerpo(self):
        st = self.estado
        if st is not None:
            with st.lock:
                bajados = st.bajados
                tam = st.tam_total
                fase = st.fase
            now = time.time()
            # watchdog de DETENER: si el motor se queda colgado (red muerta,
            # fusión que no termina), liberar la interfaz igualmente
            if (self._t_detener is not None
                    and fase in ("analizando", "descargando", "fusionando")
                    and now - self._t_detener > 12.0):
                with st.lock:
                    st.fase = "detenido"
                self._log("Detenido: el motor no respondió en 12 s; se liberó la interfaz. "
                          "Ya puedes descargar otra cosa.")
                fase = "detenido"
            self._hist.append((now, bajados))
            while len(self._hist) > 1 and now - self._hist[0][0] > 3.0:
                self._hist.popleft()
            vel = 0.0
            if len(self._hist) >= 2 and self._hist[-1][0] - self._hist[0][0] > 0.25:
                vel = (self._hist[-1][1] - self._hist[0][1]) / (self._hist[-1][0] - self._hist[0][0])
            self._vel_actual = vel
            if fase == "descargando" and now - self._ultimo_muestreo >= 0.5:
                self._muestas.append(vel)
                self._max_vel = max(self._max_vel, vel)
                self._ultimo_muestreo = now

            # dibujar canvas
            self._dib_graph()
            pct = (bajados / tam) if tam else 0.0
            self._dib_barra(pct, pulso=(fase == "descargando"))

            # textos (limitados para que no parpadeen)
            if now - self._ultimo_texto >= 0.15:
                self._ultimo_texto = now
                if fase == "descargando":
                    self.lbl_vel.configure(text=_fmt_vel(vel))
                elif fase == "fusionando":
                    self.lbl_vel.configure(text="fusionando...")
                else:
                    self.lbl_vel.configure(text="—")
                if tam:
                    self.lbl_prog.configure(text=f"{_fmt_bytes(bajados)} / {_fmt_bytes(tam)}")
                else:
                    self.lbl_prog.configure(text=_fmt_bytes(bajados))
                eta = ((tam - bajados) / vel) if (vel > 0 and tam) else None
                self.lbl_eta.configure(text=_fmt_eta(eta) if eta else "—")

            # punto de fase con pulso de color
            if fase == "descargando":
                k = 0.5 + 0.5 * math.sin(now * 3.0)
                self.lbl_fase.configure(text="●  Descargando",
                                        text_color=_mezcla(ACCENT, ACCENT_BRIGHT, k))
            elif fase == "completado":
                self.lbl_fase.configure(text="●  Completado", text_color=GREEN)
            elif fase == "error":
                self.lbl_fase.configure(text="●  Error", text_color=RED)
            elif fase == "detenido":
                self.lbl_fase.configure(text="●  Detenido", text_color=ORANGE)
            elif fase == "fusionando":
                self.lbl_fase.configure(text="●  Fusionando vídeo...", text_color=ORANGE)
            elif fase == "analizando":
                self.lbl_fase.configure(text="●  Analizando...", text_color=MUTED)

            # brillo suave del botón mientras descarga
            if fase == "descargando" and now - self._ultimo_glow >= 0.12:
                self._ultimo_glow = now
                k = 0.5 + 0.5 * math.sin(now * 2.0)
                self.btn.configure(fg_color=_mezcla(ACCENT, ACCENT_BRIGHT, k * 0.45))

            # cierre final (una sola vez por descarga)
            self._cierre(st, fase)
        else:
            self._dib_graph()
            self._dib_barra(0.0)

    def _cierre(self, st, fase):
        """Cierre final: una sola vez por descarga, devuelve la UI a usable."""
        if fase in ("completado", "error", "detenido") and not self._cerrado:
            self._cerrado = True
            self.btn.configure(state="normal", text="DESCARGAR", fg_color=ACCENT)
            self.btn_detener.configure(state="disabled", text="DETENER")
            if fase == "completado":
                self._log(f"  ✓ Guardado en: {st.ruta}")
            elif fase == "error":
                self._log(f"  ✗ {st.error}")

    # --- dibujo del gráfico de velocidad -------------------------------------
    def _dib_graph(self):
        c = self.c_graph
        c.delete("all")
        W = max(c.winfo_width(), 320)
        H = max(c.winfo_height(), 90)
        pad_l, pad_r, pad_t, pad_b = 64, 14, 14, 20
        plot_w = W - pad_l - pad_r
        plot_h = H - pad_t - pad_b
        vmax = _valor_agradable(max(self._max_vel, 1.0))
        rotular = bool(self._muestas) or self._max_vel > 0
        # rejilla y etiquetas del eje Y
        for i in range(5):
            y = pad_t + plot_h * i / 4
            val = vmax * (4 - i) / 4
            c.create_line(pad_l, y, W - pad_r, y, fill="#232a36")
            if rotular:
                c.create_text(pad_l - 6, y, text=_fmt_vel(val), anchor="e", fill=MUTED, font=("Consolas", 9))
        datos = _suavizar(list(self._muestas))
        if not datos:
            c.create_text(W // 2, H // 2, text="Esperando datos de velocidad...",
                          fill=MUTED, font=("Segoe UI", 11))
            return
        N = 60
        pts = []
        for i, v in enumerate(datos):
            x = pad_l + plot_w * i / (N - 1)
            y = pad_t + plot_h * (1 - min(v / vmax, 1.0))
            pts.append((x, y))
        base_y = pad_t + plot_h
        # área bajo la curva + línea + punto pulsante al final
        c.create_polygon([(pad_l, base_y)] + pts + [(pts[-1][0], base_y)],
                         fill="#16355c", outline="")
        c.create_line(pts, fill=ACCENT_BRIGHT, width=2)
        x, y = pts[-1]
        r = 4 + (1.5 * (0.5 + 0.5 * math.sin(time.time() * 4.0)))
        c.create_oval(x - r, y - r, x + r, y + r, fill=ACCENT_BRIGHT, outline="")
        # etiquetas: velocidad actual (arriba a la derecha) y pico (arriba a la izquierda)
        c.create_text(W - pad_r - 4, pad_t + 2, text=_fmt_vel(self._vel_actual),
                      anchor="ne", fill=ACCENT_BRIGHT, font=("Segoe UI", 12, "bold"))
        if self._max_vel > 0:
            c.create_text(pad_l + 4, pad_t + 2, text=f"Pico {_fmt_vel(self._max_vel)}",
                          anchor="nw", fill=MUTED, font=("Segoe UI", 10))

    # --- dibujo de la barra principal con efectos ----------------------------
    def _dib_barra(self, pct, pulso=False):
        c = self.c_barra
        c.delete("all")
        W = max(c.winfo_width(), 320)
        H = max(c.winfo_height(), 30)
        r = 10
        pad = 8
        c.create_polygon(_puntos_redondeado(pad, pad, W - pad, H - pad, r),
                         fill="#0b0f16", outline="")
        if pct > 0.004:
            fw = (W - 2 * pad) * min(pct, 1.0)
            k = 0.5 + 0.5 * math.sin(time.time() * 2.2) if pulso else 0.35
            fill_col = _mezcla(ACCENT, ACCENT_BRIGHT, k * 0.6)
            c.create_polygon(_puntos_redondeado(pad, pad, pad + fw, H - pad, r),
                             fill=fill_col, outline="")
            # deslizamiento de luz dentro del llenado
            if pulso:
                sx = pad + ((time.time() % 1.8) / 1.8) * fw
                bw = 48
                x0 = max(pad, sx - bw / 2)
                x1 = min(pad + fw, sx + bw / 2)
                if x1 > x0:
                    c.create_rectangle(x0, pad + 2, x1, H - pad - 2,
                                       fill=_mezcla(fill_col, "#ffffff", 0.35), outline="")
            # borde brillante al final del llenado
            c.create_polygon(_puntos_redondeado(pad + fw - 26, pad, pad + fw, H - pad, r),
                             fill=ACCENT_BRIGHT, outline="")
        txt = f"{pct * 100:.1f}%" if pct > 0 else "0%"
        c.create_text(W - pad - 14, H // 2, text=txt, anchor="e", fill=TEXT,
                      font=("Segoe UI", 14, "bold"))

    # --- registro por cola (thread-safe) --------------------------------------
    def _procesar_cola(self):
        try:
            while True:
                tipo, msg = self.cola.get_nowait()
                if tipo == "log":
                    self.log.configure(state="normal")
                    self.log.insert("end", msg + "\n")
                    self.log.configure(state="disabled")
                    self.log.see("end")
        except queue.Empty:
            pass
        # segunda red de seguridad: si el bucle de animación se perdió un
        # estado terminal, se cierra igualmente aquí (la UI nunca queda trabada)
        st = self.estado
        if st is not None:
            with st.lock:
                fase = st.fase
            self._cierre(st, fase)
        self.after(100, self._procesar_cola)


def _modo_prueba(args):
    """Modo interno: descarga sin interfaz y escribe el resultado a prueba_descarga.log."""
    url = args[0] if args else ""
    if not url:
        return
    st = EstadoDescarga()
    motor = MotorDescarga(url, str(Path.home() / "Downloads"),
                          threading.Event(), st, lambda m: None, max_altura=360)
    motor.iniciar()
    log = Path(sys.executable).parent / "prueba_descarga.log"
    with open(log, "w", encoding="utf-8") as f:
        f.write(f"URL: {url}\n")
        f.write(f"FASE: {st.fase}\n")
        f.write(f"ERROR: {st.error}\n")
        f.write(f"RUTA: {st.ruta}\n")
        f.write(f"Bajados: {st.bajados} de {st.tam_total}\n")


if __name__ == "__main__":
    if "--prueba" in sys.argv:
        _modo_prueba([a for a in sys.argv[1:] if a != "--prueba"])
    else:
        app = App()
        app.mainloop()