# -*- coding: utf-8 -*-
"""Prueba: cancelar una descarga en curso debe llegar a fase 'detenido' pronto."""
import sys
import threading
import time
from tempfile import TemporaryDirectory
carpeta = TemporaryDirectory()

import descargador_app as da

st = da.EstadoDescarga()
ev = threading.Event()
motor = da.MotorDescarga("https://proof.ovh.net/files/100Mb.dat",
                         carpeta.name, ev, st, lambda m: None)
t = threading.Thread(target=motor.iniciar, daemon=True)
t.start()
time.sleep(4)
ev.set()  # simulate DETENER
deadline = time.time() + 10
while time.time() < deadline and st.fase not in ("detenido", "completado", "error"):
    time.sleep(0.2)
print("FASE:", st.fase)
print("BAJADOS:", st.bajados, "de", st.tam_total)
t.join(2)
assert st.fase == "detenido", st.fase
