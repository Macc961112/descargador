# -*- coding: utf-8 -*-
"""Genera icono.ico para el Descargador Pro (insignia azul con flecha de descarga)."""
from PIL import Image, ImageDraw

W = H = 256
img = Image.new("RGBA", (W, H), (0, 0, 0, 0))

# insignia con degradado vertical (azul claro -> azul oscuro)
strip = Image.new("RGBA", (1, H))
for y in range(H):
    t = y / (H - 1)
    r = int(0x2e + (0x16 - 0x2e) * t)
    g = int(0x9b + (0x5c - 0x9b) * t)
    b = int(0xff + (0xd8 - 0xff) * t)
    strip.putpixel((0, y), (r, g, b, 255))
badge = strip.resize((W, H))

# mascara de esquina redondeada
mask = Image.new("L", (W, H), 0)
dm = ImageDraw.Draw(mask)
dm.rounded_rectangle([10, 10, W - 10, H - 10], radius=58, fill=255)
img.paste(badge, (0, 0), mask)

# flecha de descarga blanca (cano + punta)
d = ImageDraw.Draw(img)
cano = [(106, 46), (150, 46), (150, 166), (106, 166)]
punta = [(62, 152), (194, 152), (128, 224)]
d.polygon(cano, fill=(255, 255, 255, 255))
d.polygon(punta, fill=(255, 255, 255, 255))

# brillo sutil superior
d.rounded_rectangle([10, 10, W - 10, 70], radius=58, outline=(255, 255, 255, 40), width=3)

img.save("icono.ico", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("icono.ico generado")
