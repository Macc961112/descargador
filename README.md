# Descargador Pro para Windows

Aplicación de escritorio en Python para descargar archivos y vídeos. Pega el enlace, selecciona la carpeta y la calidad si corresponde y pulsa **DESCARGAR**. La ventana muestra el progreso y la velocidad. **DETENER** interrumpe la descarga.

## Versión portátil

En [Releases](../../releases) descarga **Descargador.exe**. Incluye FFmpeg. El ZIP del código fuente se distribuye por separado.

SHA-256 del ejecutable original del 16 de diciembre de 2026

    01b656c2594e031e0f5687feb6cef6252e0135e1b9db3b90fef8b7b1670baf81

## Ejecutar desde el código

Usa Python 3.12 con Tk y FFmpeg disponible en PATH. Desde PowerShell en la carpeta del proyecto ejecuta

    py -3.12 -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    .\.venv\Scripts\python.exe descargador_app.py

La interfaz usa CustomTkinter, Requests y yt-dlp. La compatibilidad con cada plataforma puede variar. Usa enlaces de contenido que tengas permiso para descargar.

## Compilar

    .\.venv\Scripts\python.exe -m PyInstaller --clean Descargador.spec

El resultado queda en **dist/Descargador.exe**. Si FFmpeg está fuera de PATH, define la variable FFMPEG_EXE con la ruta completa a ffmpeg.exe antes de compilar. El icono está incluido y se puede regenerar con gen_icono.py.

La variante de consola tiene su propio punto de entrada y configuración.

    .\.venv\Scripts\python.exe descargar.py --help
    .\.venv\Scripts\python.exe -m PyInstaller --clean descargar.spec

## Pruebas manuales

Los scripts test_cancel.py y test_gui_loop.py requieren conexión y realizan descargas reales. El primero prueba la cancelación en una carpeta temporal. El segundo abre la interfaz y prueba un enlace de TikTok en la carpeta de descarga predeterminada.
