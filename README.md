# Descargador

Aplicación local de escritorio y línea de comandos para descargar y organizar video y audio desde URLs (uso personal, Windows y Linux).

## Qué incluye

- **Motor en cadena**: `yt-dlp` como motor principal + motor genérico propio para enlaces directos (MP4/WebM), HLS (incluido AES-128 con rotación de claves, `EXT-X-MAP`, `BYTERANGE`), DASH (MPD) y grabación de directos.
- **Cola y post-proceso**: concurrencia global configurable, límite de 1 descarga activa por dominio, reanudación desde parciales, reintentos con retroceso, verificación de integridad con `ffprobe` y remux/conversión con `ffmpeg`.
- **Interfaz de escritorio (`PySide6`)**:
  - **Descargas**: pegado individual o masivo (texto o `.txt`), panel de análisis con selección de calidad/formato/subtítulos, monitor de portapapeles y tarjetas con progreso en tiempo real.
  - **Historial y Biblioteca**: búsqueda, filtros, etiquetas, reproducción local y reencuentro de archivos en la carpeta de descargas.
  - **Para ti / Sugerencias**: fuentes configurables, ánimos, ruleta, gustos, reacciones y recomendaciones locales.
  - **Estadísticas y Sincronización multi-PC**: resumen de descargas y compartición opcional del historial mediante carpeta sincronizada (Syncthing, OneDrive, Drive) sin servidor externo.
  - **Privacidad y comodidad**: modo discreto en miniaturas (`mosaico`, `oculto`, `off`), bandeja del sistema con atajo de pánico (`Ctrl+Shift+H`), notificaciones neutras y actualización integrada de `yt-dlp` y de la propia app en Windows.
- **API local (`FastAPI` + WebSocket)** en `127.0.0.1` protegida por token (`X-Auth-Token`), `Host` y `Origin`, y **CLI (`typer`)**.

## Requisitos (desde código fuente)

- Python 3.12 y `pip install -r requirements.txt`
- `ffmpeg` y `ffprobe` en el PATH
- El binario oficial de `yt-dlp`; `python -m cli comprobar` indica dónde ponerlo
- `deno`, que algunos extractores (YouTube entre ellos) necesitan

## Instalación en Windows (PowerShell)

```powershell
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

Tras instalar `ffmpeg` o `deno`, abre otra terminal y vuelve a activar el entorno.

## Instalable portátil e instalador

Incluye `ffmpeg`, `ffprobe` y `yt-dlp` dentro (no hace falta instalar nada más). Se construye con `python empaquetado/build.py` en la plataforma de destino, o desde GitHub (**Actions → Instalable → Run workflow**).

- En **Windows** también se genera `Descargador-Setup.exe` (Inno Setup) y la copia instalada detecta y aplica actualizaciones automáticamente desde el release `ultima`.
- En **Linux** hace falta `libxcb-cursor0`.
- `yt-dlp` se actualiza desde **Ajustes** o con `python -m cli actualizar-ytdlp`.

## Ventana

```
python -m app
```

Pega una URL y pulsa **Analizar** (o `Ctrl+V` fuera de un campo de texto). En el panel derecho eliges calidad, subtítulos, formato, nombre y carpeta, y pulsas **Descargar** (`Ctrl+Enter`). `Esc` cierra el panel. Varias URLs pegadas o un `.txt` arrastrado abren la confirmación masiva.

La ventana arranca la API local si no hay una en marcha. Al cerrarla, las descargas activas se detienen guardando parciales y continúan la próxima vez. Mientras esté abierta, los comandos de `cli` que modifican la cola no funcionan.

## Línea de comandos

```
python -m cli comprobar
python -m cli analizar URL
python -m cli descargar URL --preset 720p
python -m cli historial listar
python -m cli --help
```

## API local, pruebas y desarrollo

```
python -m api                                # API real en 127.0.0.1
python tools/fake_api.py --scenario all      # API simulada para desarrollar la UI
python -m app --api http://127.0.0.1:PUERTO  # ventana contra otra API
python -m app --smoke-ui                     # comprobación sin pantalla
python scripts/check.py                      # ruff, mypy y pytest
```

Las tipografías (Inter, JetBrains Mono; OFL) y los iconos (Lucide; ISC) están en `assets/` con sus licencias.

## Fuera de alcance

- **DRM** (Widevine, PlayReady, FairPlay): se detecta y se avisa, sin descifrar.
- **Captchas, torrents, paywalls ni controles de acceso**: solo se usan las cookies y sesiones propias.
- **Navegador embebido (pestaña Capturar)**: retirada de la interfaz; `core/sniffer/` se conserva en el núcleo como soporte de detección de manifiestos y caducidad para el motor genérico y los endpoints `/candidates` del contrato de la API.

## Aviso legal

Eres responsable de descargar solo contenido propio, de dominio público, con licencia que lo permita o con autorización, respetando los términos de cada sitio y la ley de derechos de autor aplicable. La app no incluye ni promueve la elusión de DRM.
