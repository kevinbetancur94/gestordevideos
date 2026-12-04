# Descargador

App local para descargar video y audio desde URLs. Uso personal. En desarrollo:
línea de comandos (Fase 1), API local (2.0) y ventana con la vista Descargas (2b).

## Requisitos

- Python 3.12 y `pip install -r requirements.txt`
- `ffmpeg` y `ffprobe` en el PATH
- El binario oficial de yt-dlp; `python -m cli comprobar` indica dónde ponerlo
- `deno`, que algunos extractores (YouTube entre ellos) necesitan

## Instalación en Windows (PowerShell)

```
git clone -b fase-2 https://github.com/kevinbetancur94/gestordevideos
cd gestordevideos
py -m venv .venv
Set-ExecutionPolicy -Scope Process RemoteSigned
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
winget install ffmpeg
winget install DenoLand.Deno
$bin = "$env:LOCALAPPDATA\descargador\bin"
New-Item -ItemType Directory -Force $bin
curl.exe -L -o "$bin\yt-dlp.exe" https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe
```

Tras instalar ffmpeg o deno, abre otra terminal y vuelve a activar el entorno.

## Instalable portátil

Trae ffmpeg, ffprobe y yt-dlp dentro (no hace falta instalar nada más). Se construye
con `python empaquetado/build.py` en la plataforma de destino, o en GitHub: pestaña
**Actions → Instalable → Run workflow** y se descarga el artefacto de Windows o Linux.
Descomprime y ejecuta `descargador` (`descargador.exe` en Windows). En Linux hace falta
`libxcb-cursor0`. yt-dlp se actualiza con `python -m cli actualizar-ytdlp`
(el botón de la ventana llega cuando se apruebe el endpoint).

## Ventana

```
python -m app
```

Pega una URL y pulsa **Analizar** (o Ctrl+V fuera de un campo de texto). En el
panel de la derecha eliges calidad, subtítulos, formato, nombre y carpeta, y
pulsas **Descargar** (Ctrl+Enter). Esc lo cierra. Varias URLs pegadas o un .txt
arrastrado se encolan todas sin preguntar.

La ventana arranca la API local si no hay una en marcha. Al cerrarla, las
descargas se detienen y continúan la próxima vez. Mientras esté abierta, los
comandos de `cli` que usan la cola no funcionan.

## Línea de comandos

```
python -m cli comprobar
python -m cli analizar URL
python -m cli descargar URL --preset 720p
python -m cli historial listar
python -m cli --help
```

## API local y desarrollo

```
python -m api                          # API real en 127.0.0.1
python tools/fake_api.py --scenario all  # API simulada, para desarrollar la UI
python -m app --api http://127.0.0.1:PUERTO  # ventana contra otra API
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
