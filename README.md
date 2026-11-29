# Descargador

App local para descargar video y audio desde URLs. Uso personal. En desarrollo:
línea de comandos (Fase 1), API local (2.0) y la ventana todavía sin funciones
(2a).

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

## API local e interfaz

```
python -m api                          # API real en 127.0.0.1
python tools/fake_api.py --scenario all  # API simulada, para desarrollar la UI
python -m app                          # ventana (aún no conectada a la API)
python -m app --smoke-ui               # comprobación sin pantalla
```

Las tipografías (Inter, JetBrains Mono; OFL) y los iconos (Lucide; ISC) están en
`assets/` con sus licencias.

## Fuera de alcance

DRM (Widevine, PlayReady, FairPlay): se detecta y se avisa, sin descifrar.
Tampoco captchas, torrents, paywalls ni controles de acceso. Solo se usan las
cookies y sesiones propias. La grabación de directos aún no está disponible.

## Aviso legal

Eres responsable de descargar solo contenido propio, de dominio público, con
licencia que lo permita o con autorización, respetando los términos de cada
sitio y la ley de derechos de autor aplicable. La app no incluye ni promueve la
elusión de DRM.
