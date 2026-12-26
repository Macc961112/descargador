# -*- coding: utf-8 -*-
"""Reproduce el bug: abre la GUI real, lanza la descarga del enlace que se
quedaba colgado y bombea el bucle Tk hasta el cierre. Verifica que la UI
siempre vuelve al estado usable."""
import time

import descargador_app as da

app = da.App()
app.entry_url.insert(0, "https://www.tiktok.com/t/ZPFNvsgXm/")
app._descargar()
t0 = time.time()
while time.time() - t0 < 75 and not app._cerrado:
    app.update()
    time.sleep(0.05)
print("FASE:", app.estado.fase if app.estado else None)
print("BOTON:", app.btn.cget("text"), "| estado:", app.btn.cget("state"))
print("DETN:", app.btn_detener.cget("state"), "|", app.btn_detener.cget("text"))
print("CIERRO:", app._cerrado)
app.destroy()
