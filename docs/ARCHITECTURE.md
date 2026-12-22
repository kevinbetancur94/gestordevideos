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
La CLI (`cli/`) llama al núcleo directamente; pasarla a la API está pendiente
de decidir.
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
ui/views/    downloads history library suggestions stats settings onboarding analysis_panel
tools/fake_api.py
assets/fonts  assets/icons  assets/app-icon.svg  assets/app-icon-neutral.svg
```

El sniffer ya no tiene pantalla: se quitó la pestaña Capturar (y con ella `ui/browser/`, el
panel de candidatos y la acción «Iniciar sesión en Capturar»). `core/sniffer/` y los
endpoints `/candidates` siguen en el servidor, sin uso desde la interfaz.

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
| POST `/tools/ytdlp/update` (aprobado 4/12/2026) | | `ToolUpdate` |
| POST `/tools/ytdlp/restore` | | `ToolUpdate` |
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

### Implementación (Fase 2.0, 29/11/2026)

`api/` tiene una sola capa de rutas y autenticación (`server.py`, `security.py`)
sobre un `Backend`: el real (`real.py`) o el falso (`tools/fake_backend.py`).
Así ambos cumplen el mismo contrato por construcción. `python -m api` sirve la
real; `python tools/fake_api.py --scenario all` la falsa. Token y puerto (8787)
están en `api.json`, en la carpeta de configuración. El servidor es el dueño de
la cola: mientras corre, la CLI solo puede consultar. El esquema generado se
guarda en `docs/openapi.json` (`python -m api --openapi docs/openapi.json`).

Detalles que el contrato congelado no fijaba (revísalos):

- `sort` de `/history`: `created_at`, `title`, `site`, `size_bytes`,
  `duration_s`; con `-` delante, descendente.
- `GET /downloads` excluye las descartadas; `/history` las incluye.
- `ErrorCode` no tiene códigos para 401, 403, 404 o 409: llegan como `unknown`
  con el motivo en `detail`.
- `/downloads/{id}/stop` responde 409 hasta la Fase 3 (directos).
- Sin `core/sniffer` (2c), `/candidates` devuelve una lista vacía y añadir o
  descargar un candidato responde 501.
- `GET /settings` devuelve el proxy completo, con contraseña si la tiene, para
  poder guardarlo de vuelta.
- No hay endpoint para "Limpiar completadas": lo resolverá la interfaz.


### Implementación (Fase 2a, 29/11/2026): capturas aprobadas por Kev

Hecho: `ui/theme.py`, `qss.py`, `icons.py`, `anim.py`, `shell.py`, barra lateral,
barra de estado y las cuatro vistas vacías. Capturas en `docs/ui-shots/`
(`QT_SCALE_FACTOR=2 python scripts/ui_shots.py`), con datos de muestra.

- Añadidos respecto a §2: `app.py` (arranque), `ui/fonts.py`, `ui/smoke.py` y
  `ui/metrics.py`. `Metrics` va aparte porque el anexo solo permite importar de
  `theme.py` `active`, `Theme`, `set_theme` y `bus`.
- El color activo se lee como `theme.active`; importar `active` suelto dejaría
  el valor antiguo tras cambiar de tema, y una prueba lo impide.
- La ventana aún no habla con la API: `ui/api_client.py` llega en la 2b.
- La prueba de cambio de tema cubre fondo y barra lateral; tarjeta, progreso y
  chips se añaden cuando existan (2b).
- Sin validar en Windows ni en una pantalla real.

### Implementación (Fase 2b, paso 1, 29/11/2026): cliente de la API

Hecho: `ui/api_http.py`, `ui/api_client.py` y `ui/api_events.py`. Pruebas en
`tests/test_ui_api.py`, contra la API falsa servida por uvicorn en un hilo.

- El anexo §4 prevé un solo `api_client.py`; se dividió por el límite de 300
  líneas: transporte (`api_http.py`), una operación por endpoint
  (`api_client.py`) y WebSocket (`api_events.py`).
- REST con httpx en un `QThreadPool` de 4 hilos; `on_ok` y `on_error` se llaman
  siempre en el hilo de la interfaz. `analyze` espera hasta 120 s; el resto 20 s.
- WebSocket con `QWebSocket`: el `Origin` se fija en el constructor y el token
  va como cabecera de `QNetworkRequest`. Verificado: el `Guard` real lo acepta
  y rechaza un token distinto. Reintenta con espera creciente (0,5 a 5 s) y
  avisa con `connected` en cada reconexión para volver a pedir la lista.
- La cookie de `RequestContext` se envía en claro (`context_body`):
  `model_dump` la enmascara.
- El cliente ignora los proxies del sistema (`trust_env=False`): con uno
  configurado, las peticiones locales y el token salían hacia él.
- Sin validar: Windows, y la caída y reconexión con un servidor que se apaga y
  vuelve (solo se probó el reintento con token erróneo).

### Implementación (Fase 2b, paso 2, 29/11/2026): widgets base

Hecho: `ui/widgets/status_pill.py` (tono por estado y píldora),
`progress_bar.py` y `sparkline.py`, con `tests/test_ui_widgets.py`. Faltan el
modelo (`ui/state.py`) y la tarjeta, que los usarán.

- El mapa estado a color vive en `status_pill.py` (`Tone`, `tone_of`,
  `tone_color`) para que píldora, barra y tarjeta coincidan. Una descarga pausada
  se ve con el tono apagado aunque su estado sea `downloading`.
- `ProgressBar` anima el brillo con el reloj compartido; el reloj solo corre si
  la barra está visible, el tono es de descarga activa y hay algo que recorrer.
- Constantes nuevas en `Metrics`: `BAR_H`, `SPARK_*`, `PILL_H`, `GLOW_MS`.
- Sin validar: el aspecto. Las pruebas comprueban colores y geometría, no el
  diseño; hay que revisarlo en las capturas de la tarjeta.

### Implementación (Fase 2b, paso 3, 29/11/2026): modelo y tarjeta

Hecho: `ui/state.py`, `ui/widgets/download_card.py`, `error_actions.py` y
`card_parts.py`, más `ui/formatting.py`. Kev aprobó las capturas
`docs/ui-shots/2b-*.png` el 29/11. La vista Descargas aún no los usa.

- El modelo agrupa el progreso: avisa como mucho 4 veces por segundo y por
  descarga. El requisito de repintados con 20 descargas está sin medir.
- La tarjeta no lleva `StatusPill`: el estado va como texto en la fila 4, para
  respetar las filas del anexo §8.
- Miniatura: solo el hueco; imagen y modo discreto en la 2d.
- Acciones que el anexo no fijaba: reintentar para red, tiempo agotado y fallo
  desconocido; ver instrucciones si falta yt-dlp o deno; solo descartar para
  país no disponible, URL no válida o red privada.
- "Actualizar yt-dlp" no tiene endpoint en el contrato y "Conservar parcial"
  tampoco: se decide al conectar las acciones.
- Textos de error propios (`UI_ERRORS`): los de la CLI citan opciones de la CLI.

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

### Línea de comandos (Fase 1)

`python -m cli` desde la raíz del proyecto; `--help` lista los comandos. Los
textos visibles de la CLI están en `strings.py`; los detalles técnicos de error
y los mensajes del registro siguen escritos en `core/`.

- Un cerrojo (`cola.lock`) permite un solo proceso que cambie la cola: crear el
  gestor devuelve a la cola lo que esté a medias. Mientras uno descarga, los
  demás solo consultan (tampoco pueden añadir URLs).
- La cookie manual se pide oculta (`--pedir-cookie`); no hay opción para pasarla
  como argumento.
- Ctrl+C, SIGTERM o cerrar la terminal dejan lo activo en cola, con parciales.

### Cambios de comportamiento aprobados (28/11/2026)

- Con el extractor genérico (URL directa, HLS, DASH), el ID es un resumen de la
  URL normalizada. Antes era el nombre del archivo, así que un segundo
  `master.m3u8` de otro sitio se omitía como duplicado. El nombre queda como
  `titulo [a1b2c3d4e5]`.
- Un fallo provocado por la propia parada (yt-dlp o ffmpeg interrumpidos) ya no
  marca la descarga como fallida: vuelve a la cola.
- Sin duración del sitio y sin recorte, en mp4 y mkv/webm los datos deben
  llegar a la duración que declara la cabecera (mismo margen: 2 %, mínimo
  0,5 s).

### Implementación (Fase 2b, paso 4, 29/11/2026): barra de comando

Hecho: `ui/urls.py` (extraer y validar URLs), `ui/widgets/command_bar.py` y
`tests/test_ui_command_bar.py`; reglas de `QLineEdit` y botón primario en
`ui/qss.py`. La vista Descargas aún no la usa.

- Una URL emite `analyze`; varias (pegadas con Ctrl+V, arrastradas o leídas de
  un .txt) emiten `bulk` y no se insertan en el campo. Lo que no parece una URL
  se marca en ámbar y no se envía.
- El pegado desde el menú contextual del campo no pasa por `keyPressEvent`: se
  inserta tal cual y se reparte al pulsar Analizar.
- El botón primario lleva texto `text_primary` sobre el degradado: el anexo no
  fija el color del texto y no se ha medido el contraste. Revisar en capturas.
- Sin hacer: el diálogo de pegado masivo con duplicados marcados.

### Implementación (Fase 2b, paso 5, 29/11/2026): vista Descargas

Hecho: `ui/views/downloads.py`, `ui/widgets/filter_chips.py`, la vista dentro
de `ui/shell.py` (con su `DownloadListModel`) y `tests/test_ui_downloads.py`.
Capturas nuevas en `docs/ui-shots/2b-descargas-*.png`, aprobadas por Kev el
29/11. La ventana en su PC aún **no la ha abierto**.

- La vista solo muestra y avisa: emite `analyze`, `bulk` y `action(id, acción)`.
  Nada llama aún a la API; eso lo hará un controlador en el paso siguiente.
- Las tarjetas se reutilizan: solo se crean las que faltan y se quitan las que
  sobran. Con más de 50 en el filtro, «Ver más» suma otras 50.
- Teclado: Espacio pausa o reanuda la tarjeta enfocada, Supr la cancela y
  Ctrl+L enfoca la barra de comando. Si el foco está en un botón de la tarjeta,
  Espacio lo pulsa, como siempre.
- Orden: lo más reciente primero (el anexo no fija uno).
- QSS nuevo: el área de la lista y la barra de desplazamiento toman el tema;
  sin él, Qt pintaba el gris claro por defecto detrás de las tarjetas.
- Sin hacer: diálogo de pegado masivo, confirmación al cancelar, barra de estado
  alimentada por el modelo, toasts y panel de análisis. Las capturas no muestran
  el sparkline porque el modelo solo tiene una muestra de velocidad.

### Implementación (Fase 2b, paso 6, 29/11/2026): ventana conectada a la API

Hecho: `ui/controller.py` (une vista y API), `ui/launcher.py` (arranca y apaga
`python -m api`), `ui/dialogs.py`, `ui/widgets/toast.py`, `--vigilar-stdin` en
la API y `tests/test_ui_app.py`.

- Sin panel de análisis ni diálogo de pegado masivo, `analyze` y `bulk` encolan
  directamente con los ajustes. El botón sigue diciendo «Analizar».
- Ctrl+V fuera de un campo pega en la barra **sin enviar**. El anexo pide «pega y
  analiza»; se hará cuando analizar no descargue.
- Si el alta falla, las URLs vuelven al campo.
- «Reproducir» solo abre extensiones de audio y video.
- Cambiar carpeta, editar cabeceras y actualizar yt-dlp avisan de que aún no se
  pueden hacer. «Conservar parcial» solo descarta la tarjeta.
- La ventana apaga la API cerrando su entrada estándar. Comprobado en Linux con
  API y yt-dlp reales (descarga, cierre a mitad, reanudación con `Range`, sin
  procesos huérfanos). **Sin comprobar en Windows.**
- El cliente enviaba siempre `duplicate_policy`, así que el ajuste por defecto
  no se aplicaba; corregido en `ui/api_http.py`.
- `strings.py` pasa algo de las 300 líneas.
- Sin hacer: panel de análisis, miniaturas, prueba de rendimiento (20 trabajos).

### Prueba de rendimiento de la lista (Fase 2b, 29/11/2026)

`tests/test_ui_perf.py` cubre el criterio de rendimiento del anexo §17 para la
lista de Descargas: 20 trabajos a 4 eventos/s y, aparte, 20 a 10 eventos/s
durante 3 s en tiempo real.

- Mide la mayor espera de un temporizador de 10 ms (límite: 100 ms) y cuántas
  veces se refresca cada tarjeta (límite: 4 por segundo, más un margen de uno
  por la ventana de medida).
- Comprobada su utilidad: con `FLUSH_MS = 20` la prueba falla (28 refrescos en
  3 s); con 250 pasa.
- Pasa en Linux, offscreen. **No medida en Windows.** La latencia depende de la
  máquina; si la prueba falla allí con un valor cercano a 100 ms, es ruido de
  esa máquina y no necesariamente un defecto.
- Cubre el modelo y la lista, no el pintado real con GPU. Las 5.000 filas del
  Historial se probarán cuando exista esa vista (2d).

### Implementación (Fase 2b, paso 7, 29/11/2026): calidades del panel de análisis

Hecho: `ui/analysis.py` (lógica sin Qt), `ui/widgets/quality_chip.py`,
`tests/test_ui_analysis.py` y la captura `docs/ui-shots/2b-calidades.png`
(**pendiente de que Kev la revise**). El panel todavía no existe: «Analizar»
sigue encolando directamente.

- `video_choices` ordena de más a menos calidad (altura, fps, bitrate) y marca
  como mejor la más alta que se pueda elegir; `audio_choices` solo marca una
  mejor si el contenido no tiene video.
- Una variante se bloquea por DRM (la suya o la de todo el contenido) o porque
  exige sesión (`accessible=False`); nunca es «la mejor».
- Los códecs se nombran por prefijo (`avc1` es H.264, `vp09` es VP9, `mp4a` es
  AAC...). Uno desconocido sale como su familia en mayúsculas.
- `preset_enabled`: «Solo audio» y «Solo video» exigen esa pista; sin lista de
  variantes (motor genérico) todos valen.
- El chip de la mejor y el de una elegida se parecen: ambos tienen relleno
  distinto, y la mejor, borde de acento. Revisarlo en la captura.
- `strings.py` ya pasa de 300 líneas (más de lo que tenía); falta decidir cómo
  dividirlo sin romper «todos los textos en `strings.py`».

### Implementación (Fase 2b, paso 8, 30/11/2026): panel de análisis

Hecho: `ui/views/analysis_panel.py`, `ui/widgets/analysis_form.py`,
`option_group.py`, `side_panel.py` y `tests/test_ui_analysis_panel.py`, sobre
`ui/analysis.py` y `QualityChip`. «Analizar» ya no descarga: abre el panel.
Capturas `docs/ui-shots/2b-panel*.png`, **pendientes de que Kev las revise**.

- Probado con API y yt-dlp reales sobre un HLS local de dos calidades: elegir
  360p baja 360p. **Sin probar en Windows ni con sitios reales.**
- Solo se envía lo que se cambia; el resto lo deciden los ajustes.
- Si el análisis falla se puede «Descargar igualmente»: la tarjeta fallida
  ofrece las acciones (importar cookies, etc.).
- Ctrl+V fuera de un campo pega y analiza; con varias URLs solo pega.
- `shell.setup` conectaba el cambio de tema en cada llamada; las pruebas se
  volvían cada vez más lentas. Ahora se conecta una vez.
- Faltan: miniatura, recorte, opciones avanzadas (Referer, cookie, proxy,
  límite), pistas de audio (las filas de solo audio no se muestran), elegir
  videos de una lista, vista previa de la plantilla y diálogo de pegado masivo.

Kev pidió el 30/11 seguir sin probar en su PC. Lo pendiente de comprobar sigue
pendiente, incluido el cierre a mitad de una descarga en Windows.

### Implementación (Fase 2b, paso 9, 1/12/2026): registro y pegado masivo

Hecho: `ui/widgets/text_dialogs.py` (registro con copiar y exportar; pegado
masivo), acción «Registro» en toda tarjeta fallida y `tests/test_ui_dialogs.py`.
Capturas `docs/ui-shots/2b-dialogo-*.png`, **pendientes de que Kev las revise**.

- Varias URLs (pegadas, arrastradas o de un .txt) abren el diálogo con las ya
  conocidas marcadas, comparadas con las descargas y el historial (hasta 10 000).
  Al aceptar se encolan con los ajustes por defecto; al cancelar vuelven al campo.
- Ctrl+V con varias URLs ahora también va al diálogo.
- El diálogo de confirmar al cancelar salía con fondo blanco y texto ilegible;
  ahora usa el tema y botones en español.
- La etiqueta es «Registro» (no «Ver registro») para que quepa la fila de
  «login requerido» en el ancho mínimo.
- Sin hacer: marcar duplicados por ID de video (solo por URL), vista previa de
  plantilla, miniaturas.

### Implementación (Fase 2d, paso 1, 1/12/2026): vista Historial

Hecho: `ui/history_model.py` (modelo de tabla), `ui/views/history.py` (vista),
`ui/history_controller.py` (conexión con la API) y `tests/test_ui_history.py`
(13 pruebas). Capturas `docs/ui-shots/2d-historial*.png`, **pendientes de que
Kev las revise**. La subfase 2d sigue abierta (faltan Ajustes, primer arranque,
modo discreto y bandeja).

- Búsqueda (con espera de 300 ms), filtro por estado y por sitio, y orden por
  columna: los hace la API (`GET /history`) y se piden por páginas de 200 al
  bajar con la rueda. El contrato no cambió.
- Panel de detalle al seleccionar: mensaje de error y los botones de
  `ErrorActions`. Reintentar, Registro y Descartar funcionan; el resto sigue
  como antes (aviso «pendiente»).
- Menú contextual: abrir carpeta, reproducir, volver a descargar (con política
  «renombrar» para que no se omita como duplicada), copiar URL, eliminar del
  historial y eliminar con el archivo, ambos con confirmación.
- 5 000 filas se cargan, seleccionan y pintan en menos de 1 s (prueba).
- Sin hacer: columna de miniatura (llega con el modo discreto) y la confirmación
  en color de peligro del anexo §11 (usa el diálogo común).
- **Botones sin función por contrato congelado**: «Cambiar carpeta» y «Editar
  cabeceras» necesitan que `retry` acepte carpeta y cabeceras, y «Actualizar
  yt-dlp» necesita un endpoint (Fase 5). Se propondrá antes de tocar el contrato.

### Implementación (Fase 2d, 1/12/2026): primer arranque, vista y estado

Hecho: `ui/first_run.py` (estado y textos de instalación), `ui/views/onboarding.py`
(tres pasos: aviso legal, ffmpeg/ffprobe y carpeta de descargas),
`tests/test_ui_onboarding.py` y capturas `docs/ui-shots/2d-arranque-*.png`
(**pendientes de que Kev las revise**). **Aún no se muestra al abrir la app**:
falta enlazarla en la ventana (siguiente módulo).

- La aceptación del aviso legal se guarda en el `QSettings` de la ventana
  (`primer_arranque/aviso_legal` = versión aceptada), no en la API: el contrato
  no cambia. Subir `LEGAL_VERSION` vuelve a pedirlo.
- La vista no habla con la API. Quien la use le pasa las herramientas con
  `show_tools` y la carpeta con `set_folder`, y escucha `recheck` y `finished`.
- Sin ffmpeg y ffprobe no se puede continuar (aviso bloqueante del prompt
  maestro). Tras instalarlos hay que reabrir la app: la API los busca al
  arrancar. Las instrucciones (`winget install Gyan.FFmpeg`, `brew install
  ffmpeg`, `apt install ffmpeg`) **no se han comprobado en una máquina limpia**.
- «Continuar» y «Empezar» se apagan hasta que el paso esté completo.
- Se añadió la regla `QLabel[tone="warning"]` al QSS para marcar en ámbar lo que
  falta.

### Implementación (Fase 2d, paso 3, 2/12/2026): vista Ajustes

Hecho: `ui/widgets/settings_form.py` (campos), `ui/views/settings.py` (vista),
`ui/settings_controller.py` (API) y `tests/test_ui_settings.py` (6 pruebas).
Capturas `docs/ui-shots/2d-ajustes*.png`, **pendientes de que Kev las revise**.

- Secciones: General, Red y límites, Discreto, Avanzado, Cookies y Acerca de
  (versiones y aviso legal). Guardado explícito (`PUT /settings`) y
  «Restablecer» (`POST /settings/reset`); contrato sin cambios.
- Cookies: lista de dominios con su cuenta (nunca los valores), importar
  cookies.txt y borrar un dominio.
- El límite de velocidad se edita en MB/s y se guarda en bytes/s; 0 = sin límite.
- Sin hacer: vista previa de la plantilla de nombres, flechas de los campos
  numéricos con estilo propio, y que los ajustes de discreto, bandeja y
  portapapeles tengan efecto (se guardan, pero aún nada los lee: llegan con el
  modo discreto, la bandeja y el monitor de portapapeles).
- Aviso: otra sesión subió el primer arranque (`2bcf02c`) mientras trabajaba; el
  rebase fue limpio. Conviene que solo una sesión toque la rama a la vez.

### Implementación (Fase 2d, paso 4, 2/12/2026): modo discreto en miniaturas

Hecho: `ui/discreet.py` (nivel y transformaciones), `ui/thumbs.py` (descarga y
caché) y `Thumbnail` real en las tarjetas; `tests/test_ui_discreet.py` (18
pruebas). Capturas `docs/ui-shots/2d-discreto-*.png`, **pendientes de que Kev
las revise**.

- Hasta ahora las tarjetas nunca mostraban la imagen (solo un hueco con icono).
- `mosaico` (por defecto): se reduce a 32 px de ancho y se amplía sin suavizado;
  `oculto`: rectángulo con icono; `off`: imagen normal. En los dos primeros la
  versión nítida solo se ve con el cursor encima o con el foco en la tarjeta.
- El nivel sale de `discreet_level` de los ajustes y cambia al guardarlos.
- Las imágenes se bajan en hilos, solo http/https y sin localhost ni redes
  privadas, máx. 5 MB, sin seguir redirecciones; se guardan solo en memoria
  (300), así que «no guardar en disco» se cumple siempre.
- Sin hacer: miniaturas en el panel de análisis, el Historial y el sniffer (aún
  no las muestran; deberán usar `discreet`), bandeja y notificaciones neutras,
  atajo Ctrl+Shift+H, «Vaciar caché de miniaturas». La subfase 2d sigue abierta.
- Sin verificar en Windows ni con miniaturas reales de un sitio.

### Implementación (Fase 2d, paso 5, 2/12/2026): bandeja y pánico

Hecho: `ui/tray.py`, cambios en `ui/shell.py` y `ui/controller.py`,
`tests/test_ui_tray.py` (7 pruebas).

- Icono neutro con tooltip fijo (nombre de la app, nunca sitios ni títulos) y
  menú Mostrar / Pausar todo / Salir. «Pausar todo» pausa las descargas activas
  y en cola, no las ya pausadas.
- Ctrl+Shift+H (solo dentro de la app) oculta la ventana; las descargas siguen y
  el reloj de animación se para. Se restaura desde el icono. Si el escritorio no
  tiene bandeja, minimiza en vez de ocultar para no dejarla irrecuperable.
- `close_to_tray` de Ajustes: cerrar la ventana la oculta; «Salir» cierra de verdad.
- Sin verificar con una bandeja real (en las pruebas se simula que existe; en
  Linux/Wayland y Windows hay que probarlo), y las notificaciones del sistema
  neutras siguen sin hacer.

### Implementación (Fase 2d, paso 6, 2/12/2026): primer arranque enlazado

Hecho: `ui/first_run_controller.py`, la ventana tiene ahora dos páginas
(la app y el asistente, `Shell.show_onboarding`), el controlador emite
`health_changed` y `settings_changed`, y `app.py` lo crea. 3 pruebas nuevas
(`tests/test_ui_first_run_link.py`). Contrato sin cambios.

- Al abrir la app, si el aviso legal vigente no está aceptado, el asistente
  cubre toda la ventana; Ctrl+V no hace nada mientras tanto.
- Las herramientas salen de `GET /health`; la carpeta propuesta, de los ajustes.
  Al terminar se guarda `download_dir` con `PUT /settings` y la aceptación en
  `ventana.ini`. Si se cierra a medias, vuelve a aparecer.
- Sin verificar en Windows ni sin la API arrancada (solo se enlaza cuando hay
  conexión; sin ella, «Finalizar» avisa de que no hay conexión).
- El aviso legal del primer arranque queda cubierto; el del README ya existía.

### Implementación (Fase 2d, paso 7, 2/12/2026): avisos neutros y caché de miniaturas

Hecho: `Tray.notify`, `Controller._notify`, `ThumbLoader.clear` y el botón
«Vaciar caché de miniaturas» (Ajustes, Acerca de); `tests/test_ui_notify.py`
(6 pruebas).

- Al pasar una descarga a completada o fallida sale un aviso del sistema con el
  nombre neutro de la app como título y «Descarga completada» / «Descarga
  fallida» como texto: nunca título del video, sitio ni miniatura.
- Solo si `notifications` está activo y la ventana no es la activa (si la miras,
  ya está el aviso dentro de la app).
- Sin verificar con una bandeja real de Windows/Linux.
- **Kev (2/12/2026) revisó y aprobó** el Historial, Ajustes, el modo discreto, la
  bandeja y el primer arranque («todo bien»).
- Sin hacer en la 2d: miniaturas en el panel de análisis y el Historial, vista
  previa de la plantilla de nombres, monitor de portapapeles (Fase 4).

### Registro de la tarjeta, solo icono (Fase 2d, 2/12/2026)

Una prueba de geometría fallaba en el Windows de Kev: a 588 px la tarjeta de
«login requerido» necesitaba 597 px (en Linux, 584: casi sin margen). La causa
era el botón «Registro» con texto, que se añadió a las acciones del error.

- En la tarjeta, `ErrorActions(compact_log=True)` pinta el registro como icono
  (`assets/icons/file-text.svg`, de lucide-static 1.84.0) con tooltip y nombre
  accesible «Registro». El panel de detalle del Historial conserva el texto.
- El peor mínimo medido ahora es 555 px en Linux. `tests/test_ui_log_button.py`
  exige 20 px de holgura a 588 para cubrir tipografías más anchas.
- Sin validar en Windows tras el cambio.

### Fase 2c, paso 1 (2/12/2026): núcleo del sniffer sin Qt

Hecho: `core/sniffer/classify.py`, `content.py`, `expiry.py` y
`tests/test_sniffer_content.py` (44 pruebas). Todavía no hay sondeo con red,
registro de candidatos, API ni vista Capturar.

- `classify`: por URL y tipo de recurso, decide candidato (`.m3u8`, `.mpd`,
  `.mp4`, `.webm`), segmento suelto (`.ts`, `.m4s`, `init.mp4`, `seg-12.mp4`...),
  ruido (imágenes, JS, subtítulos) o «sondear» (sin extensión pero con pistas
  como `playlist` o `manifest`, y solo en `xhr`, `fetch`, `media` u `other`).
- `dedupe_key`: ignora `token`, `exp`, `sig`, `hash`... para no repetir el mismo
  manifiesto con otro token; conserva parámetros reales como `id`.
- `expiry_of`: lee `exp`, `expires`, `e` (epoch en segundos o milisegundos) y
  `X-Amz-Date` + `X-Amz-Expires`; descarta valores fuera de 2001-2100.
- `parse_hls` / `parse_mpd`: variantes, mejor BANDWIDTH y altura, directo y DRM.
  AES-128 con clave normal no es DRM. Es DRM un `KEYFORMAT` distinto de
  `identity` (en `EXT-X-KEY` o `EXT-X-SESSION-KEY`) y cualquier
  `ContentProtection` de un MPD (Widevine, PlayReady, FairPlay, ClearKey, o
  `cenc` sin sistema: sin clave no se puede descifrar).
- Decisiones que el prompt no fija: `SAMPLE-AES` con `identity` no se marca como
  DRM (el motor aún no lo descifra; está sin comprobar), y un MPD con DTD se
  rechaza por seguridad.
- **Sin comprobar contra sitios reales**: solo contra textos escritos a mano.

### Fase 2c, paso 3 (2/12/2026): sondeo y registro conectados a la API real

Hecho: `RealBackend` crea el `CandidateRegistry` al arrancar y lo cierra al
parar; `api/real_config.py` implementa `/candidates` (listar, añadir, vaciar) y
`/candidates/{id}/download`; cada cambio sale por `/events` como `candidate`.
`tests/test_api_candidates.py` (4 pruebas con un servidor local que exige cookie).
Contrato y snapshot de OpenAPI sin cambios.

- Añadir comprueba antes la red de destino (`check_public`; localhost y redes
  privadas solo con `allow_private_networks`): 422 si no. Un segmento suelto o
  algo que no es media también da 422. Listar marca como caducados los vencidos.
- «Descargar esto» solo acepta candidatos `valid` (409 si no, 404 si ya no
  existe) y encola la URL con el Referer, Origin, User-Agent y Cookie con que se
  capturó, usando el motor de yt-dlp y política de duplicado «renombrar».
- **Limitación conocida**: el motor genérico (Fase 3) aún no existe; si yt-dlp no
  sabe descargar ese manifiesto, la descarga fallará y se verá en la tarjeta.
  El camino captura → descarga queda sin cerrar hasta la Fase 3.
- Sin hacer: `ui/browser/` (vista QtWebEngine, interceptor, cookies de Qt) y la
  vista Capturar. Sigue sin resolver el aviso de la Fase 0 (script que fuerza
  `isTypeSupported` sin efecto): hay que probarlo en el PC de Kev.
- Sin comprobar con sitios reales ni en Windows. Banco B, URL con login: **Kev no
  tiene cuenta en ningún sitio, así que se pospone**; sigue pendiente y las pruebas
  de cookies usan un servidor local, no un login real.

### Implementación (Fase 2d, paso 8, 2/12/2026): miniaturas en panel e Historial

Hecho: `Thumbnail` pasa a `ui/widgets/thumbnail.py` y admite modo ancho (16:9,
ocupa el ancho del panel, se revela con cursor o foco); `ui/widgets/thumb_delegate.py`
pinta la columna de miniatura del Historial (64x36, nítida con cursor o fila
elegida); `discreet.render` es la lógica común. +2 pruebas en
`tests/test_ui_discreet.py`. Capturas `2b-panel*.png` y `2d-historial*.png`
regeneradas, **pendientes de que Kev las revise**.

- Con esto las tarjetas, el panel de análisis y el Historial siguen el mismo
  nivel de modo discreto. Falta solo el panel de candidatos del sniffer (2c).
- Sin hacer en la 2d: vista previa de la plantilla de nombres. Pendiente de
  validar por Kev en Windows: bandeja, avisos y miniaturas reales de un sitio.

### Fase 2c, paso 2 (2/12/2026): sondeo y registro de candidatos

Hecho: `core/sniffer/probe.py`, `registry.py` y sus pruebas
(`tests/test_sniffer_probe.py`, `test_sniffer_registry.py`: 30). **Aún no están
conectados a la API**: `/candidates` sigue devolviendo vacío y `501` al añadir
(`api/real_config.py`). Sigue la vista Capturar.

Sondeo (`probe_url`, nunca lanza):
- Pide la URL con el Referer, Origin, User-Agent y Cookie capturados y confirma
  por contenido (`#EXTM3U`, `<MPD`). Para `.mp4`/`.webm` pide `Range: bytes=0-1023`
  y comprueba que el tipo sea de video.
- 401/403: `forbidden`. 404/410: `expired`. DRM: `drm`. URL con caducidad ya
  pasada: `expired` sin pedir nada.
- **Limitación del contrato**: no existe un estado «error». Un 5xx, un tiempo
  agotado o una conexión rechazada también salen como `forbidden`, con el motivo
  en `detail` (que nunca lleva la cookie). Proponer un estado `error` es un
  cambio de contrato que hay que acordar.
- Cada salto de redirección se vuelve a comprobar contra redes privadas
  (`check_public`), el máximo son 5, y la cookie no viaja a otro host.
- Lee como mucho 2 MB y no usa los proxies del sistema (`trust_env=False`); usa
  el `proxy` y `no_check_certificate` del contexto.

Registro (`CandidateRegistry`):
- Un candidato seguro (`.m3u8`, `.mpd`, `.mp4`...) se devuelve al instante como
  `probing` y se sondea en un hilo. Uno dudoso (sin extensión) se sondea antes de
  contestar, porque puede no ser media: entonces no se registra (`NotMedia`).
- Duplicados por `dedupe_key`: el mismo manifiesto con otro token es un solo
  candidato; queda el contexto más reciente. Si el anterior falló o caducó, se
  vuelve a sondear con el token nuevo.
- `sweep()` marca como `expired` los válidos cuya caducidad ya pasó, sin red.
- `best()`: el maestro con más variantes y, a igualdad, mayor BANDWIDTH; si no
  hay manifiestos, el primer válido. Descarta DRM, caducados y bloqueados.
- Tope de 200; al pasarse se descartan los más antiguos.
- `close()` cancela los sondeos aún en cola.
- **Sin comprobar contra sitios reales ni en Windows**: las pruebas usan un
  transporte simulado de httpx.

### Fase 3, paso 1 (2/12/2026): plan de descarga de DASH

Hecho: `core/generic/mpd.py`, `mpd_segments.py`, `mpd_text.py` y
`tests/test_generic_mpd.py` (28 pruebas). Es solo el **plan** (qué piezas pedir y
en qué orden), sin red ni descarga: el motor genérico que lo consuma, junto con
HLS y AES-128, es otro paso. `core/generic/` no tiene `__init__.py` todavía
(paquete de espacio de nombres) para no chocar con el que cree el parser de HLS.

- Soporta `SegmentTemplate` (`$Number$`, `$Time$`, `$Bandwidth$`,
  `$RepresentationID$`, relleno `%05d` y `$$`), `SegmentTimeline` (`t`, `d`, `r`,
  con `r=-1` hasta el final del periodo), `SegmentBase`, `SegmentList` con rangos
  de bytes y `BaseURL` anidado (MPD, Period, AdaptationSet, Representation).
- Los atributos de `SegmentTemplate` se heredan y el más cercano a la
  representación manda. Un `SegmentBase` es un archivo entero (su `sidx` va
  dentro).
- Varios `Period`: se conservan en orden, con su inicio y duración (la duración
  se deduce del siguiente periodo o de `mediaPresentationDuration`). Unirlos sin
  recodificar es cosa del motor.
- Por periodo elige una pista de video (la mejor, con tope `max_height`) y una de
  audio (por idioma y, si no, la de más bitrate); los subtítulos salen aparte.
- Cualquier `ContentProtection` lanza `EngineError(DRM)` antes de planificar.
  Un DTD, un MPD de más de 2 MB o un XML ilegible lanzan `MpdError`.
- Con `r=-1` el último segmento puede pasarse del final del periodo (así lo
  define DASH); el motor debe recortar o aceptarlo.
- **No hace todavía**: directos con plantilla por número sin `SegmentTimeline`
  (la ventana depende del reloj), `presentationTimeOffset`, ni propagar el token
  de la query del MPD a los segmentos relativos (queda como decisión del
  descargador, que debe comprobar si el servidor lo exige). Hay una prueba que lo
  documenta.
- **Sin comprobar contra MPD de sitios reales**: solo textos escritos a mano.

### Fallos del banco A corregidos (29/11/2026)

- Si el contenedor pedido no admite los códecs (visto con un `.webm` 4K y
  salida mp4), antes fallaba toda la descarga. Ahora **se guarda en el formato
  original**, sin recodificar, así que el archivo puede no ser mp4.
- Una página con 404 se clasificaba como `network` y se reintentaba. Ahora es
  `unsupported_url`; el detalle conserva el 404.

- Reanudar un HLS tras una pausa fallaba con HTTP 416 en los fragmentos que
  estaban en vuelo (visto por Kev en Windows). Antes de reanudar se borran los
  `*.part-Frag*.part`. Reproducido y comprobado con yt-dlp real y un servidor
  local; **sin confirmar** en el sitio donde falló.

### Límites hallados al probar (sin resolver)

- La comparación con la cabecera no sirve si yt-dlp convierte el contenedor
  (p. ej. un MP4 cortado pedido como mkv): la cabecera se reescribe y el archivo
  se completa. Tampoco aplica a contenedores que no declaran duración.
- La verificación mide del primer al último paquete: no ve huecos intermedios.
  Se depende de `--abort-on-unavailable-fragments`. Un yt-dlp sin
  `pycryptodomex` delega el HLS AES-128 en ffmpeg, que salta segmentos
  perdidos y la descarga se daba por completada. **Sin validar** que el binario
  oficial de cada plataforma lo incluya (`yt-dlp -v` lista las librerías).
- Un 404 se informa como fallo de red y un fragmento ausente como desconocido.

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
| `requirements.txt` y `scripts/check.py` (28/11) | **Verificado** en Linux, Python 3.12.3: ruff, mypy estricto y 144 pruebas |
| CLI con yt-dlp 2026.11.23 (paquete de PyPI) y servidor local (28/11, Linux, ffmpeg 6.1.1) | Probados MP4, HLS, HLS AES-128, DASH, audio MP3, duplicados, segmento ausente, cerrojo, Ctrl+C y SIGTERM; **sin validar** en Windows ni con el binario oficial |
| Reanudación desde el parcial vía CLI | **Sin validar**: el servidor de prueba no admite rangos |
| API real (29/11): HLS con yt-dlp real y servidor local, eventos y rechazos | **Verificado** en Linux; **sin validar** en Windows |
| `scripts/check.py` con Python 3.12, 3.13 y 3.14 (29/11) | **Verificado** en Linux: 179 pruebas; **sin validar** en Windows |
| `scripts/check.py` en el PC de Kev (29/11, Windows, commit `09fba1e`) | **Verificado**: 202 pruebas, 3 omitidas |
| `python -m cli comprobar` (29/11, Windows) | **Verificado**: yt-dlp 2026.11.23, ffmpeg y ffprobe 9.1, deno 2.9.8 |
| API falsa y snapshot de OpenAPI (29/11) | **Verificado** con pruebas en Linux |
| Archivo cortado sin duración conocida (28/11) | Detectado en mp4 con yt-dlp y servidor local en Linux; **sin validar** en Windows |
| Herramienta `tools/probar_banco.py` (28/11) | Probada con servidor local; **sin ejecutar contra los bancos** |
| `scripts/check.py` en el PC de Kev (29/11, Windows, commit `7542485`) | **Verificado**: 221 pruebas, 3 omitidas |
| Banco A: A2, A3, A4, A5 y A7 (29/11, Windows, descarga) | Completadas según la herramienta (1080p, 528p, 1080p, 750p, 2160p); Kev informa que se reproducen bien (29/11) |
| Banco A: A1 (`network`) y A6 (`forbidden_referer`) (29/11, Windows) | **Fallan**: A1 da 404 (el enlace ya no existe); A6 da 403 también con `curl` |
| Banco A: A8 (YouTube, 2160p) y A11 (archive.org, 720p) (29/11, Windows, descarga) | Completadas según la herramienta; Kev informa que se reproducen bien (29/11) |
| Banco A: A9 (`login_required`) y A10 (`unknown`) (29/11, Windows) | **Fallan**: A9 exige sesión (yt-dlp); A10 fue la conversión a mp4, corregida |
| Banco A: A10 tras la corrección (29/11, Windows, commit `7e8b090`) | Completada según la herramienta: 2250p, 2965,2 MB |
| `scripts/check.py` en el PC de Kev (29/11, Windows, commit `7e8b090`) | **Verificado**: 224 pruebas, 3 omitidas |
| Banco A, 12 (token caducado) | Pendiente: Fase 3 |
| Banco B, URLs yt-dlp (29/11, Windows, solo simulación) | 7 correctas; fallaron las líneas 7 (`extractor_outdated`) y 9 (`network`) de la herramienta. Kev cambió esas dos URLs y ambas pasan: **las 9 simulan bien** |
| Banco B, filas sniffer (`--list-extractors`, 28/11) | **Verificado**: yt-dlp 2026.11.23 tiene extractor Beeg, Chaturbate y Stripchat |
| Banco B, URL con login | Pendiente: la aporta Kev antes de la 2c |
| Cobertura mínima del banco B | Incompleta: falta login y `blob:` confirmado |

**Decisión:** se mantiene QtWebEngine; no hace falta el plan B (Playwright).
Límites: solo se probó una página; el video H.264/AAC no se reproduce en el
navegador embebido, y un sitio que compruebe códecs antes de pedir el manifiesto
o que solo lo pida durante la reproducción podría no capturarse.

### Para validar en el PC (desde la raíz, con el entorno activado)

```
python scripts/check.py
python -m cli comprobar
python tools/probar_banco.py docs/banco-a.txt --descargar downloads/banco-a
python tools/probar_banco.py docs/banco-urls.txt
python -m app
```

El banco B solo simula; las filas `sniffer` quedan para la Fase 2.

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

### Fase 2c, paso 4 (3/12/2026): vista Capturar y navegador embebido

- `ui/browser/`: `adblock.py` (dominios publicitarios), `cookies.py` (`CookieMirror`:
  cabecera `Cookie` por URL y exportación cookies.txt), `profile.py` (perfil propio y
  persistente, sin autoplay, sin ventanas de JS, sin plugins; sandbox de Chromium
  activo, nunca `--no-sandbox`), `interceptor.py` (bloquea anuncios y avisa de lo que
  `core.sniffer.classify` marca como candidato o sondeo), `page.py` (`createWindow`
  devuelve `None` y cuenta popups; script `isTypeSupported`/`canPlayType` en
  `MainWorld`; sin QWebChannel) y `runtime.py` (lo monta todo; es lo único que importa
  QtWebEngine).
- `ui/widgets/`: `candidate_row.py`, `candidate_panel.py` (colapsable, 360 px),
  `browser_bar.py`. `ui/views/capture.py` pone el navegador con `attach`; sin
  WebEngine muestra un aviso.
- `ui/capture_controller.py`: crea el navegador al entrar por primera vez, registra
  cada media vista con `add_candidate` (referer, origin, user agent y cookie),
  recibe `CandidateEvent`, descarga/copia/descarta, envía las cookies a la jarra por
  `/cookies/import` con 2 s de debounce y suma insignia en el sidebar si llegan
  candidatos válidos fuera de la vista.
- Capturas: `docs/ui-shots/2c-capturar*.png` (con el aviso en lugar de la página).
- Pruebas: `test_ui_candidates.py` (20) y `test_ui_capture.py` (9, con navegador doble).
  `scripts/check.py`: todo en verde, 503 pruebas.
- **Sin validar (solo se puede en el PC de Kev):** QtWebEngine no arranca en el
  contenedor (root sin `--no-sandbox`). Perfil, interceptor, página, cookies reales y
  el script de `--forzar` no se han ejecutado. Hipótesis del fallo de `--forzar` en
  el spike: el mundo de scripts por defecto es el aislado; aquí va en `MainWorld`.

### Fase 2d, cierre (3/12/2026): vista previa de la plantilla de nombres

- Ajustes muestra bajo la plantilla un nombre de ejemplo hecho con `build_stem` del
  núcleo (mismas reglas que al descargar) o el motivo si no es válida. Sin cambios de
  contrato. Prueba en `tests/test_ui_settings.py`.

### Cambios de contrato aprobados por Kev (3/12/2026)

- `RetryChanges` (`directory`, `referer`, `origin`, `user_agent`): cuerpo opcional de
  `POST /downloads/{id}/retry`. `RealBackend` reescribe el `spec_json` (carpeta
  absoluta o 422); `spec_json` pasa a ser columna editable. Habilita "Cambiar carpeta" y
  "Reintentar editando headers" en las tarjetas con error (`ui/retry_actions.py`).
- Estado `error` de candidato: 5xx y fallos de red (antes `forbidden`). Se vuelve a
  sondear como `forbidden` y `expired`. `docs/openapi.json` regenerado.

### Fase 2, cierre (3/12/2026)

- **2c, pulido:** el encabezado del panel de candidatos pulsa una vez (700 ms) cuando
  entra un candidato válido (`PulseTitle`, sobre el único `AnimationClock`; en reposo
  el reloj se para). `CaptureView` y `CandidatePanel` reciben el reloj.
- **2c, prueba aparte y marcada** (anexo §17): `tests/test_ui_webengine.py`, marca
  `webengine`, se omite como root. Con QtWebEngine real comprueba que se detecta un
  `.m3u8` pedido por la página, que se bloquea un dominio publicitario y que
  `MediaSource.isTypeSupported` y `canPlayType` devuelven verdadero (esto último
  decide la hipótesis del `--forzar`). Ejecutar en el PC de Kev: `pytest -m webengine`.
- **2e:** `tests/test_ui_real_e2e.py` levanta `RealBackend` (cola y base reales, motor
  simulado) tras uvicorn y conduce la ventana completa: pegar enlace → analizar →
  descargar → Historial con el archivo en disco; una descarga fallida (DRM) con su
  código; ajustes leídos de la API real. El banco A con descargas reales ya se
  verificó en Windows (tabla de validaciones).
- Atajos del anexo §14 comprobados en el código: Ctrl+V, Ctrl+L, Ctrl+Enter, Esc,
  Espacio, Supr, Ctrl+1..4, Ctrl+, y Ctrl+Shift+H.
- **Pendiente de Kev antes de dar la Fase 2 por cerrada:** revisar las capturas
  (`docs/ui-shots/`), probar en Windows bandeja, avisos, miniaturas, los diálogos de
  "Cambiar carpeta" y "Reintentar editando headers", y ejecutar `pytest -m webengine`
  y la vista Capturar con una página real.

### Fase 3, paso 2 (3/12/2026): descargador HLS (sin motor ni re-resolución todavía)

Hecho: `core/generic/playlist.py` (parser), `http.py` (cliente), `pieces.py` (piezas en
paralelo, AES-128 por segmento con claves en caché, avance), `assemble.py` (tramos y
`concat` con `-c copy`), `hls.py` (`HlsDownloader`: elige calidad por preajuste o
`v<n>`, pista de audio aparte, mezcla en `media.<contenedor>`). Pruebas con
segmentos reales de ffmpeg (TS, fMP4 con `EXT-X-MAP`, AES-128 con clave rotada y IV
explícito/por secuencia, audio separado, reanudación, lista cambiada, cancelación).

- Reanudar: cada pieza se escribe en `.part` y se renombra; el nombre lleva el hash
  de URL+rango+clave, así que una lista distinta reutiliza lo que sigue igual y avisa
  ("la lista cambió: se reutilizan N de M"). `resume.json` guarda la huella de la lista.
- La cookie solo viaja a hosts de la misma familia que la URL original.
- Dependencia nueva: `cryptography==51.0.0` (AES-CBC). Justificación: segmentos con
  claves rotadas se descifran uno a uno; ffmpeg no puede hacerlo por segmento suelto.
- **Falta** (siguientes pasos): re-resolución por 403/410 y por caducidad, directos,
  URL directa (mp4), `analyze` y el motor que se enchufa a la cola (yt-dlp → genérico),
  DASH descargable (el plan ya existe, lo hizo la otra sesión), BYTERANGE probado solo
  en el parser (no con descarga), audio-solo se copia a m4a sin convertir a mp3/opus.
- **Sin probar contra sitios reales.**

### Fase 3, paso 3 (3/12/2026): motor genérico enchufado a la cola

- `core/generic/engine.py` (`GenericEngine`): reconoce por contenido (HLS, MPD, archivo
  directo por tipo MIME o bytes), `analyze` (variantes, duración, directo) y
  `download`. `core/generic/direct.py`: archivo directo con `.part`, rango y `direct.json`
  (ETag y tamaño; si cambian, se empieza de cero). Usa la jarra de cookies si el
  contexto no trae cookie propia.
- `core/engine/chain.py` (`ChainEngine`): manifiestos y archivos por extensión van
  primero al genérico; lo demás, a yt-dlp y, si dice `unsupported_url`,
  `extractor_outdated` o `unknown`, al genérico. DRM, geobloqueo, login y dirección
  bloqueada no se reintentan con el otro motor. Si fallan los dos, se informa el error
  del primero. Enchufado en `api/real.py` y `cli/runtime.py`.
- Códigos HTTP del genérico: 401 login, 403 Referer, 410 token caducado, 451 geo.
- Pruebas: `test_generic_engine.py` y `test_generic_e2e.py` (cola, base de datos y
  verificación reales; HLS, AES-128, mp4 directo y 403).
- **Falta:** re-resolución por caducidad/403/410, directos, DASH descargable, Cloudflare
  por cookies, `pausar y reanudar` probado en el motor genérico con la cola.
- **Sin probar contra sitios reales** (en particular un 403 por Referer real).

### Fase 3, paso 4 (3/12/2026): re-resolución por caducidad y calidad de invitado

- `core/generic/refresh.py` (`Refresher`): ante 401/403/410 en una pieza se pide **una**
  lista nueva (una "generación" compartida por los hilos), se sustituyen las URL por
  índice y se reintenta; tope por pieza = `segment_retries` (3 por defecto). Si agota
  los intentos: 410 → `token_expired`, 403 → `forbidden_referer`. El nombre en disco de
  cada pieza ignora la query, así que lo ya bajado se conserva al cambiar el token.
- `core/generic/resolve.py`: re-resolver = pedir la página (Referer y cookie de la
  captura), buscar URL `.m3u8`/`.mpd` en su texto (JSON escapado, `&amp;`, relativas)
  y elegir la de la misma ruta (o mismo host y extensión, o la única). Pausa de 1 a 3 s
  antes de cada petición de resolución.
- `GenericEngine.download`: si la URL trae una caducidad (`exp`, `expires`, `e`,
  X-Amz-*) ya vencida, re-resuelve antes de empezar; si el propio manifiesto da
  401/403/410, lo re-resuelve una vez.
- Calidad de invitado: `analyze` comprueba las 3 mejores calidades; las que dan 401/403
  salen `accessible=False` y `guest_quality_limited=True`; `download` no baja la baja
  en silencio: falla con `login_required`.
- **Límites conocidos:** no hay instante de captura en el contrato (`DownloadSpec`), así
  que `manifest_max_age_min` no se aplica todavía (solo la caducidad de la URL y la
  reacción al 403/410). Re-resolver depende de que la página sirva el manifiesto en su
  HTML; si lo pone un script que corre en el navegador, no lo encuentra (se avisa con el
  error). La re-resolución solo cubre HLS. **Sin probar en sitios reales.**

### Fase 3, paso 5 (4/12/2026): DASH descargable

- `core/generic/dash.py`: `describe` (calidades `v<n>` en orden del MPD, duración, directo),
  `selection` (altura máxima por `v<n>` o preajuste) y `DashDownloader`. Usa el plan de
  `mpd.py` (otra sesión); cada pista de cada periodo (inicialización + segmentos, con
  `byte_range` → `ByteRange`) se baja con `fetch_all` (paralelo, reanudable por pieza),
  se une como fMP4 con `-c copy`; video y audio se mezclan con `remux`; varios periodos
  se concatenan sin recodificar (`assemble.join`). Preajuste AUDIO → `media.m4a`.
- `GenericEngine.analyze/download` ya despachan DASH. DRM (`ContentProtection`) →
  `drm`; directo (`type="dynamic"`) se lista con `is_live` y la descarga se rechaza
  hasta el modo en vivo.
- Pruebas: `tests/test_generic_dash.py` con DASH real de ffmpeg (SegmentTemplate +
  SegmentTimeline, audio y video aparte, dos periodos, reanudación, AUDIO, DRM y directo).
- **Límites:** DASH no usa aún la re-resolución por caducidad de piezas (solo la del
  manifiesto); `SegmentBase`/`SegmentList` con rangos solo están verificados en el plan
  (no con servidor); subtítulos de DASH no se descargan; `engine.py` ronda 310 líneas.
  **Sin probar en sitios reales.**

### Fase 3, paso 6 (4/12/2026): modo en vivo de HLS

- `core/generic/live.py` (`LiveRecorder`): `HlsDownloader` lanza `IsLive` si la lista no
  trae `ENDLIST`; el motor entonces graba. Cada ciclo recarga la lista (cada ½ duración
  objetivo, mínimo 1 s), baja los segmentos de secuencia mayor que el último (nombre en
  disco estable por secuencia → sin duplicados) y guarda `live.json` por pista (tramos y
  última secuencia) para **reanudar tras pausa** sin rebajar lo grabado.
- Termina con: `ENDLIST`; orden del usuario; `live_stale_cycles` recargas sin novedades;
  `live_max_hours`; `live_max_gb`; o la lista cerrada por el servidor (401/403/404/410)
  habiendo grabado algo. Siempre une lo grabado (`-c copy`, sin cancelar ffmpeg), así que
  el archivo es reproducible. Cancelar/pausar sí interrumpe (la pausa conserva los
  segmentos). Un segmento 404/410 se salta y se avisa en el registro ("hueco").
- Cola: `Stop.request_finish()/wants_finish()` (no es cancelar: el worker sigue a
  verificar y colocar). `QueueManager.finish`, y `POST /downloads/{id}/stop` ya no da
  409 en HLS genérico en marcha; sin grabación en curso sigue siendo 409. El worker solo
  acepta directos del motor genérico (los de yt-dlp siguen rechazados: `directos: solo HLS`).
- `Tracker` admite `total=None` (progreso sin total ni ETA).
- Pruebas: `test_generic_live.py` (ventana deslizante, fin por usuario, lista estancada,
  tope de bytes, segmento perdido, pausa/reanudación, motor) y un e2e por la cola real
  con `/stop` (`test_generic_e2e.py`).
- **Límites:** el tope de horas no cuenta lo grabado antes de una pausa; un hueco deja un
  salto en las marcas de tiempo; DASH en vivo y directos de yt-dlp siguen sin soporte; la
  UI no muestra aún un botón "Terminar grabación" específico (usa el `stop` de la API).
  **Sin probar en sitios reales.**

### Fase 3, paso 7 (4/12/2026): Cloudflare por cookies y pausa/reanudación

- Cloudflare no se evade: se reenvía lo que el navegador integrado ya obtuvo (cookie
  `cf_clearance` del jar o de la captura) con el **mismo User-Agent** (viene en el
  contexto de la captura) y solo al dominio de la misma familia. Un reto
  (`cf-mitigated: challenge`, 403/503) llega como `HttpStatus.challenge`: no se reintenta,
  no cuenta como caducidad (no dispara re-resolución) y se informa con
  `forbidden_referer` y el detalle "Cloudflare pide una verificación; ábrelo en el
  navegador integrado, supérala y reintenta". Sin código de error nuevo (contrato intacto).
- Cola: 1 trabajo activo por dominio (ya existente) y pausas de 1–3 s en la re-resolución.
- Pruebas: `test_generic_cloudflare.py` (cookie + UA pasan; reto explicado; el reto no
  se reintenta y un 503 normal sí) y un e2e de pausa/reanudación por la cola real
  (`test_generic_e2e.py`: las piezas ya bajadas no se piden otra vez).
- **Límites:** un reto con otro formato (sin `cf-mitigated`, HTML "Just a moment" con 200)
  no se detecta como tal; `sniff` lo rechaza como "no es un video ni un manifiesto".
  **Sin probar contra un Cloudflare real.**

### Fase 3, paso 8 (4/12/2026): audio con formato y criterios de aceptación pendientes

- `core/generic/audio.py` (`to_audio`): con el preajuste AUDIO el motor genérico entrega
  `media.<audio_format>` (mp3 con libmp3lame, opus con libopus; m4a copia el AAC si
  puede y si no recodifica a AAC). Vale para HLS, DASH, directos y archivos directos.
- `tests/test_generic_byterange.py` con HLS real de un solo archivo (`EXT-X-MAP` +
  `EXT-X-BYTERANGE`): descarga y reproduce, nunca pide el archivo entero, la
  reanudación no repite trozos y un segmento 404 falla (`network`) sin dejar `media.*`.
- Con esto los criterios de aceptación de la Fase 3 están cubiertos **contra servidores
  locales**; pendiente lo que exige sitios reales (banco de URLs, Cloudflare, tokens).
- **Límite:** subtítulos de DASH/HLS no se descargan.

### Nota de pruebas (4/12/2026): SIGSEGV intermitente al cerrar

Con las pruebas de UI, Qt a veces se cae al destruirse al final del intérprete (código
139/-11 con todas las pruebas en verde; ~1 de cada 2 corridas de `tests/test_ui*.py` en
el contenedor, sin marco de Python). `tests/conftest.py` sale con `os._exit(<código real>)`
al terminar la sesión si Qt está cargado: un fallo real sigue dando código distinto de 0.
No afecta a la aplicación (solo al cierre del proceso de pruebas).

## Fase 5 (4/12/2026): actualizador, herramientas empaquetadas e instalable

Kev descartó la extensión del navegador (Fase 4) y pidió pasar al instalable.

### Actualizador de yt-dlp (`core/updater/ytdlp.py`)
- `update(binary)`: baja `SHA2-256SUMS` → si el SHA-256 del binario actual ya coincide,
  "al día" sin descargar → baja el binario a `.new` → compara SHA-256 → `--version` y una
  **extracción de prueba** sobre un archivo local (`--enable-file-urls --simulate
  --dump-json`, sin red) → solo entonces reemplaza (`os.replace`) y deja el anterior como
  `.bak`. Cualquier fallo borra el `.new` y conserva el binario actual. `restore()` vuelve
  al `.bak`. Solo https (http únicamente en pruebas). El checksum viene del mismo origen:
  detecta corrupción, no un origen comprometido.
- CLI: `actualizar-ytdlp` y `actualizar-ytdlp --restaurar`. Probado además con el binario
  real de GitHub (2026.11.23): primera instalación y segunda corrida "al día".
- **Pendiente de aprobación (contrato congelado):** el botón «Actualizar yt-dlp» de la UI
  necesita endpoints. Propuesta: `POST /api/v1/tools/ytdlp/update` y
  `POST /api/v1/tools/ytdlp/restore`, ambos devolviendo `{before, after, changed}`
  (o `ApiError`). Hasta que se apruebe, la UI no los usa.

### Herramientas (`core/tools.py`)
- `locate(nombre)`: variable `DESCARGADOR_BIN`, carpeta `bin/` junto al ejecutable
  empaquetado, directorio de datos del usuario y por último el PATH. Sustituye a
  `shutil.which` en motor, post-proceso, API, CLI y `comprobar`.
- `seed_ytdlp()`: en la app empaquetada, si falta el yt-dlp del directorio de datos, copia
  el de `bin/` (primer arranque); el actualizador lo mantiene después y no se pisa.

### Instalable (`empaquetado/`)
(La carpeta no se llama `packaging` porque taparía la biblioteca del mismo nombre.)
- `descargador.spec` (PyInstaller 6.22.3, **onedir**), `build.py` (PyInstaller + ffmpeg y
  ffprobe de BtbN rama n8.1 con SHA-256 verificado + yt-dlp con el actualizador + prueba +
  `.tar.gz`/`.zip`), `smoke.py` (herramientas de `bin/`, `--smoke-ui` y la API empaquetada
  con un HOME temporal: la salud debe ver yt-dlp, ffmpeg y ffprobe).
- El ejecutable se relanza como servidor con `--servir-api` (`ui/launcher.api_command`):
  empaquetado no hay `python -m api`.
- `.github/workflows/instalable.yml`: construye en `windows-latest` y `ubuntu-latest`,
  corre `scripts/check.py` en Linux y sube el artefacto (Actions → Instalable → Run
  workflow). **El `.exe` solo se puede construir ahí o en un Windows**: PyInstaller no
  compila para otra plataforma.
- Resultado verificado aquí (Linux): 409 MB comprimido (QtWebEngine pesa ~600 MB sin
  comprimir); `empaquetado/smoke.py` → "instalable en verde". Linux necesita
  `libxcb-cursor0` en el sistema.
- **Sin probar:** el instalable de Windows, una instalación limpia en otro PC y el
  navegador integrado dentro del paquete (aquí QtWebEngine no corre como root).

### Hallazgo de la CI (4/12/2026): dependencia transitiva que rompía la API
`fastapi==0.165.0` exige `opentelemetry-api>=1.44.0` sin tope; una instalación limpia
trae la 1.46.0, cuyo `_logs.get_logger` ya no coincide con la telemetría de FastAPI y
**toda petición HTTP/WebSocket falla** (`TypeError: get_logger()...`). Quedó fijada
`opentelemetry-api==1.45.2` en `requirements.txt` (la del entorno de desarrollo). Esto
afectaba también a una reinstalación limpia en tu PC. Además, `app.py` ya no depende de
que existan `stdout`/`stderr` (el ejecutable de Windows no trae consola).

### Resultado de la CI (4/12/2026, ejecución 47410759804, commit 162dec2)
Verde en `ubuntu-latest` (con `scripts/check.py` completo) y en `windows-latest`: el
instalable se construye, y `empaquetado/smoke.py` comprueba en cada plataforma ffmpeg,
ffprobe y yt-dlp de `bin/`, la interfaz (`--smoke-ui`) y la API empaquetada (la salud
ve las tres herramientas). Artefactos de 30 días: `descargador-Windows` (374 MB) y
`descargador-Linux` (427 MB) en Actions → ejecución → Artifacts.
**Lo que la CI no cubre:** el navegador integrado dentro del paquete, tray y
notificaciones en el Windows real, y una instalación limpia en otro PC (lo prueba Kev).

### Endpoints de yt-dlp (4/12/2026, aprobados por Kev)
Contrato ampliado (solo adición): `ToolUpdate{before, after, changed}`, `POST
/api/v1/tools/ytdlp/update` y `/restore` (`docs/openapi.json` regenerado). La API real
rechaza con 409 si hay descargas en curso o en cola (en Windows no se puede reemplazar un
ejecutable en uso) y mapea `UpdateError` a 409 con el mensaje; tras actualizar refresca
la versión que muestra `/health`. UI: botones «Actualizar yt-dlp» y «Volver a la versión
anterior» en Ajustes, y la acción «Actualizar yt-dlp» de un error `extractor_outdated`
actualiza y, si cambió, reintenta esa descarga (`ui/ytdlp_actions.py`).

## Propuesta (4/12/2026, PENDIENTE de aprobación): historial compartido entre PCs

Objetivo de Kev: instalar la app en otros PCs y ver sus descargas en un historial
principal. Solo se comparten **metadatos**; los archivos se quedan en cada PC.

**Diseño (opción A: carpeta sincronizada, sin servidor ni red):**
- Cada instalación escribe **solo su propio archivo** `historial-<PC>.jsonl` en una
  carpeta que Kev ya sincroniza (Syncthing, OneDrive, Drive…). Un solo escritor por
  archivo → sin conflictos. Se añade una línea al llegar una descarga a un estado final
  (completada, fallida, cancelada) y una línea-lápida `{"id":…,"deleted":true}` al
  borrarla del historial.
- Línea: `id, url (sin token ni query sensibles, con `redact`), title, site, state,
  quality, size_bytes, duration_s, created_at, finished_at, device, file` (nombre del
  archivo, no la ruta). Nunca cabeceras, cookies, rutas completas ni registros.
- Al consultar el historial, la API lee los `historial-*.jsonl` de las demás PCs (con
  caché por fecha de modificación), se queda con la última línea por `id`, ignora
  lápidas y los archivos "conflicted copy" que repitan un `id`, y los mezcla en memoria:
  **la base local no cambia** (sin migración de esquema).
- Lo remoto es de solo lectura: se puede copiar la URL, «Volver a descargar» (se encola
  aquí) y ocultar de la vista; abrir carpeta o reproducir no aplican.

**Cambios al contrato (solo adiciones):**
- `Settings.device_name: str` (por omisión el nombre del equipo) y
  `Settings.sync_dir: str | None` (vacío = función apagada).
- `Download.device: str | None` (`None` = esta PC).
- `GET /history?device=` (opcional) para filtrar por PC.
- UI: columna/etiqueta «PC» y filtro en Historial; dos campos en Ajustes.

**Límites a aceptar:** el historial remoto aparece cuando la carpeta termina de
sincronizar; no se controlan descargas de otra PC; las descargas en curso de otra PC no
se ven hasta que terminan.

### Historial compartido, paso 1 (4/12/2026): núcleo y API (aprobado; solo el PC principal lo ve)
Aprobado por Kev con la condición de que el historial combinado se vea **solo en el PC
principal**. Implementado: `core/sync/share.py` (`ShareWriter`, `ShareReader`, `Hidden`),
`Settings.device_name/sync_dir/sync_main`, `Download.device`, `GET /history?device=`
(`docs/openapi.json` regenerado). Todos los PCs con `sync_dir` escriben su
`historial-<PC>.jsonl` (solo al llegar a un estado final, más una lápida al borrar); solo
con `sync_main` la API lee los de los demás y los mezcla en el historial (los locales se
etiquetan con el nombre de este PC). Lo ajeno es de solo lectura (`retry` → 404; borrar
solo lo quita de esta vista, `ocultos.json`). Un fallo de la carpeta se registra y no
afecta a la descarga; una línea rota no tumba la lectura (la prueba lo encontró: una línea
JSON que no es objeto la hacía fallar). Sin migración de esquema.
**Falta:** la ventana (campos en Ajustes, etiqueta y filtro «PC» en Historial).

### Historial compartido, paso 2 (4/12/2026): ventana
Ajustes → «Historial compartido»: nombre de este PC, carpeta sincronizada (elegir/quitar) y
«Este es el PC principal». Historial: con `sync_main` y carpeta aparecen la columna y el
filtro «PC» (`HistoryView.set_multi_pc`, reacciona a `settings_changed`); las filas de
otro PC (`id` con «PC:id») son de solo lectura en la ventana: sin abrir carpeta,
reproducir ni borrar archivo, sin acciones de reintento; «Eliminar» solo las quita de esa
vista. En los demás PCs no aparece nada de esto. Pruebas: `test_sync_share.py`
(núcleo y API con varios PCs sobre una carpeta común), `test_ui_history.py` y
`test_ui_settings.py`. **Sin probar con carpetas sincronizadas reales** (Syncthing,
OneDrive…) ni en dos PCs; capturas de Ajustes e Historial sin regenerar (las revisa Kev).

## Pestaña Sugerencias (pedida por Kev tras instalar el .exe)

- Contrato nuevo (aprobado por las respuestas de Kev): `Suggestion`, `SuggestionKind` (related/retry/missing), `SuggestionList` y `GET /suggestions?refresh=`. Descargar una sugerencia usa el `POST /downloads` existente.
- Relacionados: `core/suggest/related.py` lanza **un** yt-dlp con `ytsearchN:<título limpio>` por cada una de las últimas 5 descargas completadas (este PC); excluye lo ya conocido en el historial. Los títulos salen hacia YouTube, y la pestaña lo avisa. Caché en `sugerencias.json` (6 h); si falla, se conservan los anteriores y no se reintenta solo durante 10 min.
- Atajos del historial: `core/suggest/tips.py` (falló, se canceló, o completada pero sin archivo en disco). Solo descargas de este PC.
- UI: sidebar con 5 entradas (Sugerencias = índice 3, Ajustes pasa a 4; Ctrl+4 / Ctrl+5), `ui/views/suggestions.py`, `ui/suggestions_controller.py`.
- Sin probar con YouTube real desde el entorno de desarrollo (sin red a YouTube): solo con yt-dlp simulado.

## Limpiar historial

- Contrato nuevo: `DELETE /history?state=` → `ClearResult{removed}`. Sin `state` quita completadas, fallidas y canceladas; solo acepta esos tres estados (422 si no). Nunca borra archivos ni toca lo activo o en cola. Solo entradas de este PC (las de otros PCs se quitan una a una con «Eliminar»).
- UI: botones «Borrar fallidas» y «Borrar historial» en la barra de Historial, con confirmación.

## Instalador de Windows y actualización de la app

- `empaquetado/instalador.iss` (Inno Setup 6): instala por usuario en `%LOCALAPPDATA%\Programs\Descargador`, crea icono en el escritorio (casilla marcada) y en Inicio, con el icono neutro (`empaquetado/icono.py` genera el .ico). Los datos del usuario viven fuera de esa carpeta.
- CI (`instalable.yml`): cada push a fase-2 (salvo docs) calcula la versión `AAAA.MM.DD.N` (N = nº de ejecución), la escribe en `core/buildinfo.py`, construye, prueba (Linux: `check.py`; Windows: smoke del onedir y de la **instalación real** con icono) y, solo si todo pasa, publica el release `ultima` (prerelease móvil) con `Descargador-Setup.exe` y `version.json` (versión, SHA-256, URL, nota = 1.ª línea del commit).
- App: `core/updater/app.py` (manifiesto con URL solo `https` de github.com, SHA-256, instalador `/SILENT /CLOSEAPPLICATIONS /RELAUNCH=1 /WAITPID=<API,ventana> /LOG=<carpeta del instalador>\instalacion.log`: el instalador espera a que terminen la API y la ventana antes de copiar archivos, porque el instalable tiene dos procesos del mismo `descargador.exe`), contrato `GET/POST /app/update` (`AppUpdate`; el POST ya no exige cola inactiva: al cerrarse la app lo activo vuelve a la cola y continúa al reabrirla, y el aviso lo dice), `ui/app_update.py` (consulta silenciosa al abrir, botón en Ajustes; tras aceptar la app se cierra y el instalador la reabre). Compilaciones `dev` nunca se actualizan solas. Solo Windows.
- Limitación: el SHA-256 viene del mismo origen que el instalador (detecta corrupción, no un origen comprometido); el instalador no está firmado (SmartScreen avisa en la 1.ª instalación).

## Portapapeles inteligente y Estadísticas

- Portapapeles: `ui/clipboard_watcher.py` usa el interruptor ya existente `clipboard_monitor` (Ajustes). Con la ventana fuera de primer plano, un enlace nuevo copiado muestra un aviso con botón «Analizar» (varios enlaces: «Añadir todos»); si la ventana está oculta, también un aviso de bandeja. Ignora textos de más de 2000 caracteres y no repite el mismo enlace. El texto no se guarda ni se envía. `Toasts.show` admite ahora una acción.
- Estadísticas: contrato nuevo `GET /stats` → `Stats` (completadas, fallidas, total, horas de contenido, 8 semanas, 6 sitios por tamaño, espacio libre); cálculo en `core/stats.py` solo con descargas de este PC. Pestaña con tarjetas y dos gráficos de barras (`ui/widgets/bar_chart.py`, dibujado a mano). Barra lateral: orden y atajos en `ui/nav.py` (Ajustes pasa a Ctrl+6).

## Biblioteca y subtítulos HLS/DASH

- Biblioteca (`ui/views/library.py`, `ui/library_controller.py`, `ui/widgets/library_delegate.py`): tarjetas con miniatura (respeta el modo discreto), búsqueda por título/sitio/etiqueta, filtro por etiqueta, menú Reproducir / Mostrar carpeta / Etiquetas. Reproducir abre el reproductor del sistema; **no hay reproductor integrado** (QtMultimedia añadiría mucho peso al instalador y no se puede probar en el entorno de desarrollo). Etiquetas: contrato `GET /tags` y `PUT /tags/{id}` (`TagMap`, `TagSet`), guardadas en `etiquetas.json` (`core/tags.py`: minúsculas, sin repetir, máx. 8 de 24 caracteres); se borran con la entrada del historial. Barra lateral: Biblioteca = índice 3 (`ui/nav.py`).
- Subtítulos (`core/generic/subtitles.py`): HLS (`#EXT-X-MEDIA:TYPE=SUBTITLES`) y DASH de un solo periodo (representaciones de texto con WebVTT o TTML, uno o varios archivos). `MediaInfo.subtitles` lista ids (idioma o nombre, únicos); se bajan los de `subtitle_ids` como `media.<id>.vtt` junto al video, y un subtítulo roto se omite con una nota sin tirar la descarga. Límites: no cubre subtítulos dentro de fMP4 (`stpp`/`wvtt` con inicialización), no aplica `X-TIMESTAMP-MAP`, y en MPD de varios periodos no se ofrecen. Probado solo con servidores locales.

## Correcciones tras la primera prueba de Kev (portapapeles y velocidad)

- Portapapeles: el aviso en un toast dentro de la ventana no se veía con la app detrás; ahora es una ventana flotante propia (`ui/widgets/clip_popup.py`, esquina inferior derecha, sin robar foco, 15 s). El interruptor `clipboard_monitor` pasa a estar activado de fábrica (los ajustes ya guardados con `false` lo conservan: hay que activarlo en Ajustes).
- Velocidad: para YouTube se añade `--http-chunk-size 10M` (evita el freno que YouTube aplica a descargas de un solo archivo largo). `--concurrent-fragments` solo acelera formatos fragmentados (HLS/DASH). Sin medir en un PC real todavía.

## Velocidad (independiente del sitio)

- Archivos directos: si el servidor declara `Accept-Ranges: bytes` y el archivo pesa
  ≥ 8 MB, `core/generic/direct.py` lo baja en trozos de 4 MB con `fragment_concurrency`
  conexiones a la vez sobre `media.multi` (progreso en `multi.json`, reanudable). Si el
  servidor ignora el rango (responde 200), vuelve a una sola conexión.
- HLS/DASH: `fragment_concurrency` por defecto sube de 4 a 8.
- El motor yt-dlp conserva `--http-chunk-size` solo en YouTube (donde está comprobado).

## Biblioteca y Sugerencias vacías (correcciones)

- Biblioteca: en el PC principal con carpeta sincronizada el servidor marca las descargas
  propias con el nombre del PC; la vista descartaba todo lo que tuviera `device`. Ahora
  solo descarta las de OTROS PCs (`device` distinto de este equipo).
- Sugerencias: `parse` ya no depende de que `id` coincida con la consulta (cae al título
  y luego al orden de líneas); una búsqueda sin resultados no se guarda en caché (antes
  quedaba "vacía" 6 h) y reintenta tras una pausa; las semillas salen de todo el historial.

## Recomendaciones del PC principal (un solo sentido)

- El PC principal (`sync_main` + `sync_dir`) escribe `recomendaciones.json` en la carpeta
  sincronizada: un solo escritor, escritura atómica, máximo 10 (la más vieja cae; la
  misma URL se reemplaza). `core/suggest/recommend.py` (`RecommendStore`).
- API: `POST /v1/recommendations` (409 si no es el principal con carpeta; la URL se
  guarda sin parámetros secretos; sin título se intenta analizar) y
  `GET /v1/recommendations`.
- Los demás PCs las ven al principio de Sugerencias (`kind=recommended`, «Recomendado por
  <PC>»), si son para todos o para su nombre (`target`) y aún no las descargaron.
- UI del principal: menú «Recomendar a mis otros PCs» en Biblioteca y un campo de enlace
  en Sugerencias; ambos solo visibles en el principal con carpeta.
- Relacionadas por búsquedas propias: como máximo 5 en total (`MAX_RELATED`).

## Gustos (primer arranque)

- La primera vez (o desde «Mis gustos» en Sugerencias) se abre un diálogo con casillas:
  generales (acción, terror…) y un grupo «Para adultos» en dos niveles (sugerente: erótico, sensual, pasional, solo
  adultos; explícito: porno, amateur, parejas, lencería, lésbico, maduras) que sigue deshabilitado hasta confirmar ser mayor de 18. El servidor descarta
  las etiquetas de adultos si `adult` es falso. Omitir cuenta como contestado.
- `GET/PUT /v1/tastes`: se guardan en `gustos.json` (datos locales). Solo si la persona
  marca «Compartir con el PC principal» y el PC tiene carpeta sincronizada, se escribe
  `gustos-<PC>.json` (un escritor por archivo); sin permiso se borra.
- `GET /v1/tastes/others`: solo el PC principal; lista lo compartido por los demás y la
  pestaña Sugerencias lo muestra en una línea. Nada más sale del PC.

## «Para ti» (antes Sugerencias): ánimos, sorpresa y resumen

- Cabecera con saludo según la hora (`ui/home.py`) y tres ánimos: «Suave y lento»,
  «Intenso», «Algo nuevo», «Romántico», «Provocador», «En pareja», «Salvaje», «Noche oscura», «Adrenalina», «Para reír», «Directo al grano», «Casero», «Solo ellas», «Prohibido» (cada uno con sus etiquetas en `POOLS`; solo «Prohibido» busca lo explícito, los demás se quedan en lo sugerente y lo general), más «Más de eso» (lo de la semana). `GET /v1/moods/{name}`
  arma de 1 a 3 búsquedas con las etiquetas de gustos de la persona
  (`core/suggest/moods.py`); los ánimos +18 solo usan etiquetas de adultos si la persona
  confirmó la mayoría de edad. Sin caché; la búsqueda es la misma de relacionados
  (yt-dlp `ytsearch`), así que sus resultados dependen de lo que ofrezca ese buscador.
- «Sorpréndeme»: abre en el reproductor del sistema un video ya descargado al azar,
  distinto del anterior (`HomeController.pick`).
- `GET /v1/summary/weekly`: completadas de los últimos 7 días contadas por palabras clave
  de los títulos (`core/insights.py`), todo local. Se muestra como «Esta semana tu onda
  fue: …». Incluye géneros generales (acción, suspenso…) y los +18.
- Las recomendaciones del PC principal llegan veladas: un aviso «Tu PC principal te dejó N
  sorpresa(s)…» y un botón «Descubrir» (por sesión). El modo discreto (mosaico, revelar al
  pasar el ratón) ya existía en la Biblioteca.

## Fuentes de búsqueda (las configura la persona)

- Botón «Fuentes» en «Para ti»: una por línea, `Nombre | dirección con {q} [| +18]`; `#` delante la
  desactiva. `+18` (o `Source.adult`) marca un sitio de adultos; la app marca sola los dominios
  +18 que conoce (`sources.ADULT_HOSTS`) y los archivos viejos sin la clave `adult`. Se guardan solo en este PC (`fuentes.json`), máximo 40; cada búsqueda consulta 6 al azar entre las activas, con 3 etiquetas cada una, y devuelve hasta 24 (`GET/PUT /v1/sources`).
- Un ánimo pide la página de resultados de hasta 3 fuentes activas, con 1–2 etiquetas
  cada una, en paralelo (`RealBackend.fetch_page`: mismas protecciones de red y cookies
  del usuario). `core/suggest/sources.py::extract` toma los enlaces con imagen del mismo
  sitio que parezcan videos (título, miniatura, duración) y los mezcla con lo de YouTube.
- Es una heurística sobre HTML: captcha, inicio de sesión o diseños raros pueden dar
  pocos o ningún resultado; una fuente caída no rompe el resto. Las descargas siguen el
  camino normal (yt-dlp o motor genérico).

## Interfaz: catálogo, chips, colores y movimiento

- «Para ti» muestra filas horizontales de tarjetas (`ui/widgets/shelf.py`, con el mismo
  delegado que la Biblioteca): *Recomendado por tu PC principal*, *Parecido a lo que ves*
  (relacionados y ánimos), *Para retomar* y *Tu biblioteca reciente*. Doble clic o Enter:
  descargar (o reproducir, en la fila reciente). Un distintivo sobre la miniatura marca
  «Recomendado» y «En cola».
- Biblioteca: las etiquetas son chips (`ui/widgets/chips.py`): «Todas», «Recientes»
  (últimos 7 días, combinable) y una por etiqueta.
- Color de la app: Ajustes → Apariencia (rosa, vino, violeta, dorado). Solo cambia el
  acento; se guarda en el `QSettings` de la ventana (`ui/palettes.py`), sin tocar la API.
- Movimiento: fundido de 160 ms al cambiar de pestaña (`ui/transitions.py`, apagado en las
  pruebas) y un brillo del color de acento alrededor de la tarjeta bajo el cursor.
- Pendiente de ver en pantalla real: tamaños y espaciados de filas y chips.

### Abrir el enlace en vez de descargar (también en la Biblioteca: «Abrir enlace original» y «Copiar enlace original»)

Clic derecho sobre una tarjeta de sugerencias (recomendadas, parecidas, consejos) abre un
menú: «Descargar», «Abrir enlace en el navegador» (`Dialogs.open_link`, solo http/https) y
«Copiar enlace». El doble clic sigue descargando. Es solo interfaz: no cambia el contrato.

### Actualización automática

`ui/app_update.py::AutoUpdate` (activada por defecto; casilla en Ajustes, guardada en
`QSettings` «app/actualizar_sola»): al abrir consulta en silencio y, si hay versión nueva,
la instala **solo cuando no hay descargas en curso ni en cola** (`DownloadListModel.busy_count`,
una vez cargada la primera lista). Si la cola se vacía después, vuelve a consultar. Sin la
casilla, queda el aviso con confirmación de siempre. Es solo interfaz: no cambia el contrato.

### Acciones sobre todas las descargas

En Descargas, junto a los chips, el botón «Todas las descargas» (visible si hay algo en curso
o en cola) abre un menú: pausar todas, reanudar todas, terminar las grabaciones en directo
(conserva lo grabado; «detener» solo existe para directos) y cancelar todas (pide
confirmación; lo descargado se conserva). `ui/batch_actions.py` repite la acción de cada
tarjeta con las llamadas de siempre; no cambia el contrato.

### Recomendaciones anónimas con nota (8/12/2026, aprobado por Kev)
La recomendación se presenta como hecha **por la app**: ya no se muestra el PC que la envió
(`author` se guarda por dentro). Campo nuevo opcional `note` en `Recommend` y
`Recommendation` (compatible hacia atrás: un PC con versión vieja no la ve). `reason` de la
sugerencia = «La app te susurra: <nota>»; sin nota, `core/suggest/teasers.py` arma una frase
según las etiquetas del título (la misma para el mismo título). En el PC principal la barra
de recomendar tiene un segundo campo para la nota (máx. 140 caracteres).

### Reacciones «Me encendió» / «No me prendió» (8/12/2026, aprobado por Kev)
Clic derecho en una sugerencia o en un vídeo de la Biblioteca: «🔥 Me encendió» / «❄️ No me prendió». Contrato nuevo:
`GET/PUT /v1/reactions` (`ReactionSet`, `ReactionList`) y `GET /v1/reactions/others`
(`DeviceReactionsList`, solo el PC principal). Se guardan en `reacciones.json` (local,
`core/suggest/reactions.py`, máx. 300). Efectos: lo «frío» no vuelve a sugerirse (ni en
recomendadas, parecidos ni ánimos); lo «caliente» aporta hasta 2 títulos como semillas de
«Parecido a lo que ves» y sus etiquetas pesan en los ánimos. Si la persona permitió compartir
gustos, cada PC publica `reacciones-<PC>.json` en la carpeta sincronizada (un escritor por
archivo); el principal ve «Lo que les encendió» bajo «Mis gustos». Sin permiso se retira.

### Tono provocativo, «Probar carpeta» y recomendar a un PC concreto (8/12/2026, aprobado por Kev)
- **Tono:** con la mayoría de edad confirmada en «Mis gustos» (`Tastes.adult`), `SuggestionsView.set_spicy`
  cambia saludo, títulos de estantes, aviso y botón «Descubrir» a las variantes `UI_SPICY_*`.
  Sin la confirmación se queda el tono neutro. No hay imágenes explícitas en la interfaz.
- **Probar carpeta:** `GET /v1/sync/check` (`SyncCheck`: `no_folder | missing | read_only | ok`, PCs
  vistos con sus archivos y última señal, y si hay recomendaciones). Escribe y borra
  `prueba-<PC>.tmp`. Botón junto a «Quitar» en Ajustes → Historial compartido; prueba la carpeta
  **guardada** (si el campo difiere pide guardar antes).
- **Recomendar a un PC:** la barra del principal trae un selector «Todos los PCs» + los PCs
  vistos en la carpeta; usa el `target` que ya existía (ahora comparado por nombre de archivo).

### Probar fuentes (11/12/2026)

Contrato nuevo: `POST /v1/sources/check` → `SourceCheckList` (`SourceCheck`: `name`,
`template`, `status` ok | empty | error, `count`, `seconds`, `detail`).

- **Qué hace:** pide a cada fuente activa la página de resultados de la palabra de prueba
  (`feeds.CHECK_WORD`, «amateur») con el mismo lector que usan los ánimos, 6 a la vez, y
  cuenta los videos que `extract` reconoce. Las desactivadas no se piden.
- **Estados:** `ok` (trae videos), `empty` (la página abrió pero no se reconoció ninguno;
  si pesa menos de 2 000 bytes se dice «casi vacía»: bloqueo o JavaScript) y `error` (no
  abrió: el motivo de red va en `detail`).
- **Interfaz:** botón «Probar fuentes» junto a «Fuentes». Muestra el informe (las que
  sirven primero) y, si alguna no trajo videos, pregunta si desactivarlas; desactivar solo
  pone `enabled=false`, no borra la línea.
- **Límite:** no ejecuta JavaScript ni resuelve captchas, igual que la búsqueda; una fuente
  que «no sirve» aquí tampoco serviría en los ánimos. Una página con la verificación de
  edad dentro del propio HTML puede dar `empty` aunque el sitio funcione en un navegador.

**Ajuste tras el primer informe real (11/12/2026):** el lector de páginas (`feeds.extract`)
ahora une por dirección los enlaces de un mismo video (imagen en uno, título en otro, como
en muchos sitios) y, si no hay tarjetas, lee los `VideoObject` del JSON-LD. Una fuente
`empty` ahora dice el título de la página, cuántos enlaces tiene y cuántos con imagen, avisa
si parece un muro anti-robots, y guarda la página en `fuentes-diagnostico/<nombre>.html`
dentro de la carpeta de datos para poder revisarla. Sin cambios de contrato.

**Respaldo con yt-dlp (11/12/2026):** `core/suggest/listing.py`. Si el lector de HTML no
reconoce videos en la página de una fuente —o el sitio la rechaza con 403, 429 o 503—, se
le pide a `yt-dlp --flat-playlist --dump-single-json --playlist-end 6` esa misma dirección.
Solo valen resultados que yt-dlp entregue como lista (`entries`). Se usa en la búsqueda por
ánimo y en «Probar fuentes» (que entonces dice «funciona con yt-dlp»). Tope de 45 s por
página; no se usa con errores de conexión o DNS. No se sabe de antemano qué sitios
admiten páginas de búsqueda: depende de los extractores de yt-dlp. Sin cambios de contrato.

### Ocultar de nuevo y botones bajo la tarjeta (11/12/2026)

Solo interfaz, sin cambios de contrato.

- **Volver a ocultar:** con las sorpresas del PC principal a la vista, la franja de «Para ti»
  sigue visible con «Volver a ocultar» (o «Tápalas otra vez» en tono provocativo) en vez de
  «Descubrir». `SuggestionsController.hide_again()` pone `revealed=False` y vuelve a pintar.
- **Botones bajo la tarjeta:** `Shelf.set_actions()` muestra, al elegir una tarjeta, su título
  y una fila de botones: Descargar (destacado), Ver en línea, Copiar enlace, 🔥 Me encendió y
  ❄️ No me prendió. Usan la misma señal `chosen` que el clic derecho, que sigue existiendo, y
  el doble clic sigue descargando. «Tu biblioteca reciente» no los muestra.

### Eliminar una recomendación (12/12/2026)

Contrato nuevo: `DELETE /v1/recommendations/{id}` → `RecommendationList` (404 si ya no está,
409 sin carpeta sincronizada).

- **En un PC que recibe:** no puede escribir en `recomendaciones.json` (un solo escritor),
  así que el enlace se anota en `descartadas.json` (local, `core/suggest/dismissed.py`) y
  `_recommended_for_me` ya no lo muestra. No cuenta como «no me prendió»: no toca
  `reacciones.json` ni los gustos. Los demás PCs la siguen viendo.
- **En el principal:** la retira del archivo compartido (`RecommendStore.remove`), así que
  desaparece para todos. Hoy el principal no tiene una lista de lo que envió; el endpoint
  ya funciona, falta una vista para usarlo.
- **Interfaz:** botón «Eliminar recomendación» (y entrada del clic derecho) solo en el
  estante de recomendaciones; quita la tarjeta, actualiza la franja de sorpresas y avisa.

## Buscador en «Para ti»

- Contrato nuevo: `GET /v1/search?q=` (1 a 100 caracteres) devuelve una `SuggestionList` con
  `kind = search`. La interfaz los muestra en su propio estante, «Resultados de tu búsqueda»,
  con los mismos botones y menú que los demás (descargar, ver en línea, copiar, 🔥, ❄️).
- Parámetro `adult` (falso de fábrica; el botón «+18» junto a «Buscar», visible solo con la
  mayoría de edad confirmada). Sin él busca el texto en YouTube (`PER_SEARCH_YT` resultados)
  y en hasta `SEARCH_SOURCES` fuentes generales al azar, con la `{q}` sustituida y el respaldo
  de yt-dlp de `listing`. Con él (y la confirmación) busca solo en las fuentes +18 y no
  consulta YouTube.
- Las fuentes +18 y las generales nunca se mezclan: solo el ánimo «Prohibido» y la búsqueda
  con «+18» consultan las +18, y solo a ellas; el resto de ánimos y de búsquedas, solo las
  generales. Sin fuentes +18 activas lo dicen en vez de buscar en otro sitio.
- Excluye lo ya descargado y lo marcado «No me prendió». Máximo `MAX_SEARCH` resultados.

## Memoria de fuentes

- `core/suggest/health.py` guarda en `fuentes-estado.json` (solo este PC) cuántas veces cada
  fuente trajo videos y cuántas no, y cuántos fallos seguidos lleva.
- Lo anotan las búsquedas escritas, los ánimos y «Probar fuentes».
- Al elegir qué fuentes consultar se muestrea con pesos (`pick`): las que funcionan salen más
  a menudo; con 3 fallos seguidas descansan 6 h (`REST_S`) y vuelven a intentarse después.
  Una fuente sin historial pesa lo máximo. Nunca se apaga ni se borra nada.
- El historial se divide a la mitad al pasar de 40 lecturas, para que pese lo reciente.


## Pestaña Capturar eliminada

- Se quitaron la vista, su controlador, el panel de candidatos, el navegador integrado
  (QtWebEngine) y sus pruebas. Las pestañas pasan a ser: Descargas, Historial, Biblioteca,
  Para ti, Estadísticas y Ajustes (atajos Ctrl+1 a Ctrl+6, y Ctrl+, para Ajustes).
- Un error de inicio de sesión ahora ofrece solo importar cookies.
- El servidor conserva `core/sniffer` y `/candidates`; si no se vuelven a usar, se pueden
  quitar en otra pasada.

## Rediseño de «Para ti»

- **Ánimos con carácter:** cada ánimo tiene su degradado (`theme.MOOD_COLORS`, la única
  tabla con esos colores) y su icono (`strings.UI_MOOD_ICONS`). El QSS genera una regla por
  ánimo; los botones llenan el ancho de su fila y se reparten en más o menos columnas.
- **Portada (`ui/widgets/hero.py`):** una tarjeta grande con miniatura, título, motivo y
  botones Descargar, Ver en línea y Otra. Sale de la primera sugerencia con miniatura, en el
  orden búsqueda, enviada, parecida; «Otra» recorre las demás. Sin miniaturas no se muestra.
  La miniatura respeta el modo discreto igual que las tarjetas.
- **Estantes:** el título lleva una barra de acento a la izquierda.

## Miniaturas más fiables

- **Repintado:** las tarjetas de los estantes y de la Biblioteca no se repintaban cuando llegaba
  una imagen (solo lo hacían el Historial y la miniatura grande), así que se veían vacías hasta
  pasar el cursor o desplazar. `LibraryDelegate` ahora repinta su vista con `loader.ready`.
- **Descarga:** 6 hilos en vez de 2, cabeceras de navegador y `Referer` del propio sitio, hasta 3
  redirecciones (cada destino pasa por `allowed`, así que no se puede llegar a la red local) y
  un reintento inmediato.
- **Reintentos:** una URL que falló se vuelve a pedir pasados 45 s, hasta 3 veces en total, en
  vez de quedar vacía hasta cambiar de ajuste.
- Siguen sin guardarse en disco.
