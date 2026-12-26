# -*- coding: utf-8 -*-
r"""
descargar.py — Descargador inteligente de archivos de internet.

Analiza cualquier URL y decide la mejor estrategia:
  * Plataforma de vídeo/social (Instagram Reels, TikTok, Pinterest, YouTube,
    X/Twitter, Facebook, Vimeo, Reddit)  ->  extracción con yt-dlp y descarga
    por fragmentos en paralelo, mejor calidad disponible.
  * Archivo directo (zip, pdf, iso, mp4, imágenes...)  ->  descarga paralela
    con peticiones HTTP Range, reanudación y reintentos automáticos.

Uso:
  python descargar.py URL [URL2 ...]
  python descargar.py URL -o C:\Descargas -c 16
Opciones:
  -o, --outcarpeta   Carpeta destino (por defecto .\descargas)
  -c, --conexiones   Nº de conexiones paralelas (por defecto 8)
  --nombre           Forzar nombre del archivo de salida
  --metadatos        Vídeos: incrustar portada y metadatos
"""

import argparse
import json
import os
import re
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlparse, unquote

import requests

# Consolas Windows (cp1252): forzar UTF-8 y sustituir lo que no se pueda mostrar
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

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


def host_de(url):
    try:
        return (urlparse(url).hostname or "").lower()
    except Exception:
        return ""


def es_plataforma(url):
    h = host_de(url)
    return any(h == p or h.endswith("." + p) for p in PLATAFORMAS)


# ---------------------------------------------------------------------------
# Descarga paralela de archivos directos (multi-connection + reanudación)
# ---------------------------------------------------------------------------
class DescargaParalela:
    def __init__(self, url, destino, conexiones=8, sesion=None):
        self.url = url
        self.destino = Path(destino)
        self.n = max(1, conexiones)
        self.s = sesion or requests.Session()
        self.s.headers.update({"User-Agent": UA})
        self.lock = threading.Lock()
        self.bajados = 0
        self.inicio = time.time()
        self.tam_total = 0

    def analizar(self):
        r = self.s.head(self.url, allow_redirects=True, timeout=15)
        r.raise_for_status()
        tam = int(r.headers.get("Content-Length", 0))
        soporta_range = "bytes" in r.headers.get("Accept-Ranges", "").lower()
        nombre = None
        m = re.search(r'filename\*?="?([^";]+)"?', r.headers.get("Content-Disposition", ""))
        if m:
            nombre = unquote(m.group(1).strip())
        return tam, soporta_range, nombre

    def nombre_desde_url(self):
        return unquote(os.path.basename(urlparse(self.url).path)) or "descarga"

    def ejecutar(self, nombre_forzado=None):
        tam, soporta_range, nombre = self.analizar()
        if nombre_forzado:
            self.destino = self.destino.parent / nombre_forzado
        elif nombre:
            self.destino = self.destino.parent / nombre
        else:
            self.destino = self.destino.parent / self.nombre_desde_url()
        self.tam_total = tam
        meta_path = self.destino.with_suffix(self.destino.suffix + ".dl.json")

        if not soporta_range or tam < 2 * 1024 * 1024 or tam == 0:
            self._secuencial()
            return self.destino

        trozos = self._plan(tam, meta_path)
        # Reservar el espacio exacto primero; cada hilo luego abre SU PROPIO
        # descriptor r+b (posición de escritura independiente por hilo).
        with open(self.destino, "wb") as f:
            f.truncate(tam)
        pendientes = [(i, ini, fin) for i, (ini, fin, done) in enumerate(trozos) if done < fin - ini]
        self.bajados = sum(t[2] for t in trozos)
        if pendientes:
            th = [threading.Thread(target=self._trozo, args=(i, ini, fin, trozos), daemon=False)
                  for i, ini, fin in pendientes]
            for t in th:
                t.start()
            for t in th:
                t.join()
        # Verificación final: el archivo debe medir exactamente lo anunciado
        real = self.destino.stat().st_size
        if tam and real != tam:
            raise RuntimeError(f"Tamaño incorrecto: {real} bytes (esperado {tam})")
        if meta_path.exists():
            meta_path.unlink()
        print()
        return self.destino

    def _plan(self, tam, meta_path):
        base = max(1, tam // self.n)
        trozos = []
        for i in range(self.n):
            ini = i * base
            fin = tam if i == self.n - 1 else ini + base
            trozos.append([ini, fin, 0])
        if meta_path.exists():
            try:
                prev = json.loads(meta_path.read_text())
                if prev.get("url") == self.url and prev.get("tam") == tam:
                    for i, done in enumerate(prev.get("done", [])):
                        if i < len(trozos) and done == trozos[i][1] - trozos[i][0]:
                            trozos[i][2] = done
            except Exception:
                pass
        return trozos

    def _guardar_meta(self, trozos):
        done = [t[2] for t in trozos]
        tmp = self.destino.with_suffix(self.destino.suffix + ".dl.tmp")
        tmp.write_text(json.dumps({"url": self.url, "tam": self.tam_total, "done": done}))
        os.replace(tmp, self.destino.with_suffix(self.destino.suffix + ".dl.json"))

    def _trozo(self, i, ini, fin, trozos):
        # Cada hilo usa SU PROPIA Session y SU PROPIO descriptor de archivo:
        # compartir Session o posición de escritura entre hilos corrompe datos.
        s = requests.Session()
        s.headers.update({"User-Agent": UA})
        fh = open(self.destino, "r+b")
        offset = 0
        try:
            for intento in range(5):
                try:
                    r = s.get(self.url, headers={"Range": f"bytes={ini + offset}-{fin - 1}"},
                              timeout=30, stream=True)
                    if r.status_code != 206:
                        r.close()
                        raise RuntimeError(f"El servidor no respetó el Range (status {r.status_code})")
                    fh.seek(ini + offset)
                    for chunk in r.iter_content(1 << 16):
                        fh.write(chunk)
                        with self.lock:
                            self.bajados += len(chunk)
                            self._progreso()
                    offset = fin - ini
                    with self.lock:
                        trozos[i][2] = offset
                        self._guardar_meta(trozos)
                    return
                except Exception:
                    try:
                        r.close()
                    except Exception:
                        pass
                    time.sleep(1 + intento)
            raise RuntimeError(f"El trozo {i + 1} falló tras 5 intentos")
        finally:
            fh.close()

    def _secuencial(self):
        r = self.s.get(self.url, timeout=30, stream=True)
        r.raise_for_status()
        with open(self.destino, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
                self.bajados += len(chunk)
                self._progreso()
        print()

    def _progreso(self):
        if self.tam_total:
            pct = 100 * self.bajados / self.tam_total
            seg = max(time.time() - self.inicio, 0.001)
            vel = self.bajados / seg / 1024
            eta = (self.tam_total - self.bajados) / max(self.bajados / seg, 1)
            barra = "#" * int(pct // 4)
            sys.stdout.write(f"\r  [{barra:<25}] {pct:5.1f}%  {vel:8.1f} KB/s  ETA {int(eta):>4}s  ")
            sys.stdout.flush()


# ---------------------------------------------------------------------------
# Vídeos / redes sociales con yt-dlp
# ---------------------------------------------------------------------------
def descargar_plataforma(url, carpeta, conexiones, metadatos, cookies=None):
    import yt_dlp

    cfg = {
        "outtmpl": str(Path(carpeta) / "%(title).100s [%(id).25s].%(ext)s"),
        "concurrent_fragments": conexiones,
        "noplaylist": True,
        "format": "bv*+ba/b",
        "merge_output_format": "mp4",
        "retries": 10,
        "fragment_retries": 10,
        "quiet": True,
        "no_warnings": True,
        "noprogress": True,
    }
    if metadatos:
        cfg["writethumbnail"] = True
    if cookies:
        cfg["cookiefile"] = cookies

    with yt_dlp.YoutubeDL(cfg) as ydl:
        info = ydl.extract_info(url, download=True)
    vid = info.get("id", "")
    titulo = info.get("title") or url
    print(f"  Título: {titulo}")
    # buscar literalmente el id en el nombre (glob con [ ] sería clase de caracteres)
    candidatos = [p for p in Path(carpeta).iterdir() if vid[:25] in p.name]
    return max(candidatos, key=lambda p: p.stat().st_mtime) if candidatos else None


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def pausar():
    """Espera sin romperse si no hay consola real."""
    try:
        input("\nPulsa Enter para cerrar...")
    except Exception:
        pass


def main():
    # Modo interactivo: doble clic sin argumentos -> pide la URL y espera
    interactivo = len(sys.argv) == 1 and sys.stdin.isatty()
    argv = sys.argv[1:]
    if interactivo:
        argv = []
    ap = argparse.ArgumentParser(description="Descargador inteligente de archivos")
    ap.add_argument("urls", nargs="*" if interactivo else "+", help="URL(s) a descargar")
    ap.add_argument("-o", "--outcarpeta", default="descargas")
    ap.add_argument("-c", "--conexiones", type=int, default=8)
    ap.add_argument("--nombre", help="forzar nombre del archivo de salida")
    ap.add_argument("--metadatos", action="store_true", help="incrustar portada y metadatos en vídeos")
    ap.add_argument("--cookies", help="archivo de cookies (p.ej. si YouTube pide verificación)")
    args = ap.parse_args(argv)
    if interactivo and not args.urls:
        try:
            u = input("\nEscribe o pega la URL y pulsa Enter (vacío para salir):\n> ").strip()
        except Exception:
            u = ""
        if u:
            args.urls = [u]
    if not args.urls:
        print("Sin URL. Uso: descargar.exe <url> [más urls...]")
        if interactivo:
            pausar()
        return 0

    carpeta = Path(args.outcarpeta).resolve()
    carpeta.mkdir(parents=True, exist_ok=True)
    sesion = requests.Session()
    fallos = 0

    for url in args.urls:
        print(f"\n>> Analizando: {url}")
        if es_plataforma(url):
            print("  Tipo: vídeo / red social  ->  extracción + fragmentos en paralelo")
            try:
                r = descargar_plataforma(url, carpeta, args.conexiones, args.metadatos, args.cookies)
                print(f"  Guardado en: {r}")
            except Exception as e:
                fallos += 1
                print(f"  Fallo: {e}")
        else:
            print("  Tipo: archivo directo  ->  descarga paralela multi-conexión")
            d = DescargaParalela(url, carpeta / "archivo", args.conexiones, sesion)
            try:
                r = d.ejecutar(args.nombre)
                print(f"  Guardado en: {r}")
            except Exception as e:
                fallos += 1
                print(f"  Fallo: {e}")

    print(f"\nFin: {len(args.urls) - fallos} ok, {fallos} fallo(s). Carpeta: {carpeta}")
    if interactivo:
        pausar()
    return 1 if fallos else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nCancelado.")
        sys.exit(130)
