# Arquitectura (Fase 0, aprobada el 28/11/2026)

## 1. Capas

```
ui/ (PySide6)   CLI (typer)   extensión
        \            |            /
         API local 127.0.0.1 (FastAPI)
                     |
                   core/
   queue -> engine (yt-dlp) | generic -> postprocess -> storage
   sniffer · auth (cookies) · metadata
```

`core/` no importa Qt. La GUI solo habla con la API y nunca importa el motor.
Orden de resolución: yt-dlp → genérico/sniffer → error con `ErrorCode`.

| Módulo | Responsabilidad |
|---|---|
| `core/contracts.py` | Estados, errores, modelos, interfaz `DownloadEngine` |
| `core/api_schema.py` | Contrato REST y WebSocket |
| `core/engine/` | yt-dlp por subprocess |
| `core/generic/` | URL directa, HLS, DASH, directos |
| `core/sniffer/` | Clasificación, sondeo httpx, caducidad, DRM (sin Qt) |
| `core/queue/` | Concurrencia, 1 job por dominio, reintentos |
| `core/postprocess/` | ffmpeg, verificación con ffprobe |
| `core/metadata/` | Nombres seguros, `.info.json` |
| `core/auth/` | Jarra de cookies compartida, redacción de secretos |
| `core/storage/` | SQLite, config TOML |
| `strings.py` | Todos los textos visibles |

## 2. Estructura de `ui/` (anexo §4)

```
ui/theme.py qss.py icons.py anim.py api_client.py state.py shell.py
ui/widgets/  CommandBar DownloadCard ProgressBar Sparkline QualityChip StatusPill
             CandidateRow ErrorActions EmptyState Toast Sidebar
ui/views/    downloads capture history settings onboarding analysis_panel
ui/browser/  vista QtWebEngine, interceptor, cookies de Qt
tools/fake_api.py
assets/fonts  assets/icons  assets/app-icon.svg  assets/app-icon-neutral.svg
```

División del sniffer: `ui/browser/` observa peticiones y cookies y envía
`CandidateIn`; `core/sniffer/` clasifica, sondea y decide.

## 3. Estados

`queued → resolving → downloading → processing → completed | failed | canceled`.
Pausa es un indicador (`paused`), no un estado. `downloading → resolving` sirve
para re-resolver un token caducado. Al arrancar, los estados activos vuelven a
`queued`. `failed` y `canceled` vuelven a `queued` al reintentar. La tabla
completa es `TRANSITIONS` en `core/contracts.py`.

## 4. Esquema SQL (`PRAGMA user_version = 1`)

```sql
CREATE TABLE downloads (
  id TEXT PRIMARY KEY,
  url TEXT NOT NULL,
  url_normalized TEXT NOT NULL,
  engine TEXT,
  extractor TEXT,
  media_id TEXT,
  title TEXT,
  uploader TEXT,
  site TEXT,
  domain TEXT NOT NULL,
  state TEXT NOT NULL CHECK (state IN ('queued','resolving','downloading',
    'processing','completed','failed','canceled')),
  paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1)),
  dismissed INTEGER NOT NULL DEFAULT 0 CHECK (dismissed IN (0,1)),
  is_live INTEGER NOT NULL DEFAULT 0 CHECK (is_live IN (0,1)),
  spec_json TEXT NOT NULL,
  quality TEXT,
  path TEXT,
  work_dir TEXT,
  thumbnail_url TEXT,
  size_bytes INTEGER,
  duration_s REAL,
  avg_speed_bps REAL,
  attempts INTEGER NOT NULL DEFAULT 0,
  error_code TEXT,
  error_detail TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  finished_at TEXT
);
CREATE INDEX idx_downloads_state ON downloads(state, created_at);
CREATE INDEX idx_downloads_url ON downloads(url_normalized);
CREATE INDEX idx_downloads_media ON downloads(extractor, media_id);
```

Una sola tabla sirve de cola e historial. `spec_json` no guarda la cookie: va a
la jarra (archivo con permisos restringidos). Los candidatos viven en memoria,
los ajustes en TOML y la reanudación en el sidecar JSON junto al `.part`.

## 5. API local

Escucha solo en 127.0.0.1. Toda petición lleva `X-Auth-Token`; se validan `Host`
y `Origin`. GUI y CLI envían `Origin: app://descargador`; el origen de la
extensión se registra en la Fase 4. Sin `Origin` esperado se rechaza.
Prefijo `/api/v1`. Los errores devuelven `ApiError`.

| Método y ruta | Entrada | Salida |
|---|---|---|
| GET `/health` | | `Health` |
| POST `/analyze` | `AnalyzeRequest` | `MediaInfo` |
| POST `/downloads` | `CreateDownloads` | `CreateResult` |
| GET `/downloads?state&offset&limit` | | `DownloadList` |
| POST `/downloads/{id}/pause` | | `Download` |
| POST `/downloads/{id}/resume` | | `Download` |
| POST `/downloads/{id}/cancel?delete_part=false` | | `Download` |
| POST `/downloads/{id}/retry` | | `Download` |
| POST `/downloads/{id}/dismiss` | | `Download` |
| POST `/downloads/{id}/stop` (directo: cerrar y remuxar) | | `Download` |
| GET `/downloads/{id}/log` | | texto redactado |
| GET `/history?q&state&site&sort&offset&limit` | | `DownloadList` |
| DELETE `/history/{id}?delete_file=false` | | 204 |
| GET, PUT `/settings` | `Settings` | `Settings` |
| POST `/settings/reset` | | `Settings` |
| GET `/cookies` | | `list[CookieDomain]` |
| POST `/cookies/import` | `CookieImport` | `list[CookieDomain]` |
| DELETE `/cookies/{domain}` | | 204 |
| GET `/candidates` | | `list[Candidate]` |
| POST `/candidates` | `CandidateIn` | `Candidate` |
| DELETE `/candidates` | | 204 |
| POST `/candidates/{id}/download` | | `Download` |
| WS `/events` | | `ProgressEvent`, `DownloadEvent`, `RemovedEvent`, `CandidateEvent` |

## 6. yt-dlp

Binario oficial en el directorio de datos, invocado con lista de argumentos.
Contrastado con `docs/yt-dlp-help.txt` (versión 2026.11.23, Windows):

| Uso | Opción | Línea |
|---|---|---|
| No leer configuraciones ajenas | `--ignore-config` | 44 |
| Runtime JS (solo `deno` activo por defecto) | `--js-runtimes` | 67 |
| Proxy | `--proxy` | 151 |
| Rango de playlist | `-I, --playlist-items` | 183 |
| Fragmentos concurrentes (1 por defecto) | `-N, --concurrent-fragments` | 259 |
| Límite de velocidad | `-r, --limit-rate` | 262 |
| Cookies | `--cookies` | 422 |
| Análisis | `-J, --dump-single-json` | 501 |
| Progreso | `--newline`, `--progress-template` | 510, 514 |
| Sin verificar certificado | `--no-check-certificates` | 538 |
| Cabeceras | `--add-headers` | 541 |
| Pausas de resolución | `--sleep-requests` | 547 |

`--cookies` lee **y vuelca** la jarra en el archivo (líneas 422-423): cada
ejecución recibe una copia temporal con permisos restringidos, que se borra al
terminar. El runtime JS ausente se informa con `js_runtime_missing`.

## 7. Cambios aprobados (28/11/2026)

1. `.info.json` guarda dominios y nombres de las cookies usadas, nunca valores.
2. Python 3.12 como objetivo.
3. GUI y CLI envían `Origin: app://descargador` (§5).
4. `core/contracts.py` y `core/api_schema.py` quedan congelados.
5. Las URLs de manifiesto con token se redactan en logs y `.info.json`.
6. Con contenedor mp4 se prefieren H.264 y AAC, siempre después de la resolución.

7. (28/11) La verificación de duración
usa 2 % con un mínimo de 0,5 s y, si hay recorte, admite hasta 10 s de más,
porque sin recodificar el corte cae en fotogramas clave.

Límites conocidos de la cola: el bloqueo de direcciones privadas solo revisa la
URL entregada (yt-dlp sigue sus redirecciones por su cuenta); los directos se
rechazan hasta la Fase 3; el límite de velocidad general se aplica a cada
descarga, no a la suma de todas.

## 8. Estado de la verificación

| Punto | Estado |
|---|---|
| Spike QtWebEngine: captura (28/11, Windows, PySide6 6.12.0, Python 3.14) | **Verificado**: el interceptor registró el maestro de Mux en la demo de hls.js |
| Códecs H.264/AAC en esa instalación | **Verificado: no disponibles** (`isTypeSupported` = false; hls.js aborta con `manifestIncompatibleCodecsError`) |
| Script que fuerza `isTypeSupported` (`--forzar`) | **No surtió efecto**; causa sin determinar. Resolver antes de la 2c |
| Ayuda y versión de yt-dlp | **Verificado**: 2026.11.23, volcado en `docs/yt-dlp-help.txt` |
| Banco A, 8 (YouTube, 720p) y 10 (Wikimedia, 480p y 1080p): análisis y descarga (28/11, Windows, yt-dlp 2026.11.23, deno) | **Verificado**; audio y video comprobados |
| Cancelar y reanudar en Windows (Wikimedia 1080p) | **Verificado**: sin procesos huérfanos, reanudó desde el parcial |
| Preferencia H.264/AAC en mp4 (28/11) | **Sin validar en el PC de Kev**; solo pruebas unitarias |
| Verificación y remux con ffmpeg (28/11) | Probado en Linux con ffmpeg 6.1.1; **sin validar** en Windows (ffmpeg 9.1) |
| Cola: concurrencia, dominio, pausa, reintentos, duplicados (28/11) | Probada en Linux con motor simulado; **sin validar** con descargas reales ni en Windows |
| Registros, proxy y límite generales, carátula (28/11) | Probados en Linux; carátula con miniaturas reales **sin validar** |
| Banco A, resto de URLs 1-11 | Pendiente: ejecutar en el PC de Kev |
| Banco A, 12 (token caducado) | Pendiente: Fase 3 |
| Banco B, URLs yt-dlp | Pendiente: ejecutar en el PC de Kev |
| Banco B, URL con login | Pendiente: la aporta Kev antes de la 2c |
| Cobertura mínima del banco B | Incompleta: falta login y `blob:` confirmado |
| `requirements.txt`, `scripts/check.py` | Pendiente: no puedo fijar versiones sin instalarlas |

**Decisión:** se mantiene QtWebEngine; no hace falta el plan B (Playwright).
Límites: solo se probó una página; el video H.264/AAC no se reproduce en el
navegador embebido, y un sitio que compruebe códecs antes de pedir el manifiesto
o que solo lo pida durante la reproducción podría no capturarse.

## 9. Plan

1. **Fase 1:** storage y config; auth; engine yt-dlp; queue; postprocess; CLI.
   Incluye `check.py`, `requirements.txt` y tests con servidor HTTP local.
2. **Fase 2:** 2.0 a 2e según el anexo §17.
3. **Fase 3:** genérico HLS/DASH, re-resolución, AES-128, directos.
4. **Fase 4:** extensión y portapapeles.
5. **Fase 5:** actualizador de yt-dlp y empaquetado.

## 10. Fuera de alcance

DRM (Widevine, PlayReady, FairPlay): se detecta y se avisa. Captchas, torrents,
paywalls y controles de acceso. Solo cookies y sesiones propias. El usuario es
responsable de descargar contenido propio, de dominio público, con licencia o
autorización, respetando términos de cada sitio y derechos de autor.
