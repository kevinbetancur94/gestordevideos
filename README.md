# Descargador

App local para descargar video y audio desde URLs. Uso personal. En desarrollo:
por ahora solo hay línea de comandos (Fase 1).

## Requisitos

- Python 3.12 y `pip install -r requirements.txt`
- `ffmpeg` y `ffprobe` en el PATH
- El binario oficial de yt-dlp; `python -m cli comprobar` indica dónde ponerlo
- `deno`, que algunos extractores (YouTube entre ellos) necesitan

## Uso

```
python -m cli comprobar
python -m cli analizar URL
python -m cli descargar URL --preset 720p
python -m cli historial listar
python -m cli --help
```

## Fuera de alcance

DRM (Widevine, PlayReady, FairPlay): se detecta y se avisa, sin descifrar.
Tampoco captchas, torrents, paywalls ni controles de acceso. Solo se usan las
cookies y sesiones propias. La grabación de directos aún no está disponible.

## Aviso legal

Eres responsable de descargar solo contenido propio, de dominio público, con
licencia que lo permita o con autorización, respetando los términos de cada
sitio y la ley de derechos de autor aplicable. La app no incluye ni promueve la
elusión de DRM.
