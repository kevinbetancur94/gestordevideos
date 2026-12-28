"""Textos visibles de la aplicación, en español y sin sistema de traducciones."""

from core.contracts import ErrorCode, JobState

APP_HELP = "Descarga video y audio desde URLs. Uso personal."

# Los errores son serios y accionables: dicen qué pasó y qué hacer.
ERRORS: dict[ErrorCode, str] = {
    ErrorCode.GEO_BLOCKED: "El contenido no está disponible en tu país. "
    "Prueba con un proxy propio (--proxy).",
    ErrorCode.LOGIN_REQUIRED: "Este video pide inicio de sesión. "
    "Importa tus cookies con `cookies importar`.",
    ErrorCode.DRM: "El contenido está protegido con DRM y no se puede descargar.",
    ErrorCode.FORBIDDEN_REFERER: "El servidor rechazó la petición (403). "
    "Prueba con --referer, tus cookies u otro --user-agent.",
    ErrorCode.TOKEN_EXPIRED: "El enlace caducó. Reintenta para obtener uno nuevo.",
    ErrorCode.TIMEOUT: "El servidor tardó demasiado. Reintenta más tarde.",
    ErrorCode.DISK_FULL: "No hay espacio suficiente en el disco. "
    "Libera espacio o cambia la carpeta con --carpeta.",
    ErrorCode.EXTRACTOR_OUTDATED: "yt-dlp no pudo leer la página. "
    "Actualiza yt-dlp y reintenta.",
    ErrorCode.FFMPEG_MISSING: "Falta ffmpeg o ffprobe. Instálalos y asegúrate "
    "de que estén en el PATH (Windows: `winget install ffmpeg`; "
    "Linux: el paquete `ffmpeg` de tu distribución).",
    ErrorCode.INTEGRITY_FAILED: "El archivo descargado no pasó la verificación "
    "de integridad. No se marcó como completado; reintenta.",
    ErrorCode.YTDLP_MISSING: "No se encontró yt-dlp. Descarga el binario oficial "
    "y colócalo en la ruta que muestra `comprobar`.",
    ErrorCode.JS_RUNTIME_MISSING: "Este sitio necesita un runtime de JavaScript. "
    "Instala deno y reintenta.",
    ErrorCode.UNSUPPORTED_URL: "No se puede descargar esta URL.",
    ErrorCode.BLOCKED_ADDRESS: "La URL apunta a este equipo o a una red privada. "
    "Si es intencional, activa `allow_private_networks`.",
    ErrorCode.NETWORK: "Fallo de red. Revisa la conexión y reintenta.",
    ErrorCode.UNKNOWN: "Fallo no reconocido. Revisa el registro de la descarga.",
}

STATES: dict[JobState, str] = {
    JobState.QUEUED: "en cola",
    JobState.RESOLVING: "analizando",
    JobState.DOWNLOADING: "descargando",
    JobState.PROCESSING: "procesando",
    JobState.COMPLETED: "completada",
    JobState.FAILED: "fallida",
    JobState.CANCELED: "cancelada",
}
PAUSED = "pausada"
DISMISSED = "descartada"
UNKNOWN_VALUE = "?"

# Ayuda de comandos y opciones
H_ANALYZE = "Analiza una URL y muestra las calidades, sin descargar."
H_DOWNLOAD = "Encola una o varias URLs y procesa la cola."
H_DOCTOR = "Comprueba ffmpeg, ffprobe, yt-dlp, deno y el espacio libre."
H_UPDATE_YTDLP = "Actualiza yt-dlp (descarga, verifica y prueba antes de cambiarlo)."
H_UPDATE_RESTORE = "Vuelve a la versión anterior de yt-dlp."
U_UPDATED = "yt-dlp actualizado: {before} → {after}"
U_CURRENT = "yt-dlp ya está al día ({version})"
U_RESTORED = "yt-dlp restaurado a {version}"
U_FAILED = "No se actualizó: {reason}"
H_QUEUE = "Controla las descargas en cola."
H_RUN = "Procesa lo que haya en la cola."
H_PAUSE = "Pausa una descarga en cola."
H_RESUME = "Quita la pausa. Se procesa con `cola ejecutar`."
H_CANCEL = "Cancela una descarga."
H_RETRY = "Vuelve a encolar una descarga fallida o cancelada."
H_DISMISS = "Marca una descarga fallida como descartada."
H_HISTORY = "Consulta el historial."
H_LIST = "Lista las descargas, las más recientes primero."
H_REMOVE = "Elimina una descarga del historial."
H_LOG = "Muestra el registro de una descarga o lo exporta a un archivo."
H_OPEN = "Abre la carpeta de una descarga completada."
H_PLAY = "Reproduce una descarga completada."
H_COOKIES = "Gestiona la jarra de cookies."
H_COOKIES_IMPORT = "Importa un cookies.txt en formato Netscape."
H_COOKIES_LIST = "Muestra los dominios con cookies, sin valores."
H_COOKIES_DELETE = "Borra las cookies de un dominio."
H_CONFIG = "Consulta y cambia los ajustes."
H_CONFIG_SHOW = "Muestra los ajustes actuales."
H_CONFIG_SET = "Cambia un ajuste. Usa `ninguno` para vaciar uno opcional."
H_CONFIG_RESET = "Restaura los ajustes de fábrica."

O_URLS = "Una o varias URLs."
O_FILE = "Archivo de texto con una URL por línea."
O_PRESET = "Calidad: best, 1080p, 720p, audio o video."
O_AUDIO_FORMAT = "Formato al extraer audio: m4a, mp3 u opus."
O_CONTAINER = "Contenedor de salida: mp4, mkv o webm."
O_VARIANT = "ID de calidad que muestra `analizar`."
O_AUDIO_ID = "ID de pista de audio (repetible; requiere --variante)."
O_SUBS = "Idioma de subtítulos (repetible)."
O_START = "Inicio del recorte (segundos o HH:MM:SS)."
O_END = "Fin del recorte (segundos o HH:MM:SS)."
O_NAME = "Título para el nombre del archivo."
O_DIR = "Carpeta de destino."
O_DUPLICATES = "Duplicados: skip, rename u overwrite."
O_ITEMS = "Elementos de una playlist, p. ej. 1,3,5-8."
O_REFERER = "Cabecera Referer."
O_ORIGIN = "Cabecera Origin."
O_USER_AGENT = "Cabecera User-Agent."
O_ASK_COOKIE = "Pide la cookie sin mostrarla ni dejarla en el historial."
O_PROXY = "Proxy HTTP o SOCKS5."
O_RATE = "Límite de velocidad por descarga, p. ej. 500K o 2M (bytes/s)."
O_NO_CERT = "No verificar el certificado TLS de esta descarga."
O_JSON = "Salida en JSON."
O_DELETE_PART = "Borra también los archivos parciales."
O_SEARCH = "Texto a buscar en el título o la URL."
O_STATE = "Filtra por estado."
O_SITE = "Filtra por sitio (dominio)."
O_LIMIT = "Máximo de filas."
O_DELETE_FILE = "Borra también el archivo, sus acompañantes y los parciales."
O_YES = "No pedir confirmación."
O_EXPORT = "Guarda el registro en este archivo."

# Mensajes de la línea de comandos
PROMPT_COOKIE = "Cookie (nombre=valor; ...)"
NO_URLS = "No hay URLs: pásalas como argumento o con --archivo."
CANNOT_READ = "No se pudo leer {path}: {reason}"
CANNOT_WRITE = "No se pudo escribir {path}: {reason}"
BAD_TIME = "Tiempo no válido: {value}"
BAD_TRIM = "El final del recorte debe ser posterior al inicio."
BAD_RATE = "Límite de velocidad no válido: {value}"
BAD_ITEMS = "Selección de elementos no válida: {value}"
BAD_VALUE = "Valor no válido en: {fields}"
AUDIO_NEEDS_VARIANT = "--audio requiere --variante."
BAD_ID_VALUE = "ID de calidad, audio o idioma no válido: {value}"
BAD_CONFIG = "El archivo de ajustes no es válido ({reason}). "
BAD_CONFIG += "Corrígelo o usa `config restablecer`."
UNKNOWN_SETTING = "Ajuste desconocido: {key}"
BAD_TEMPLATE = "Plantilla no válida: {reason}"
BUSY = "Otra instancia está procesando descargas. Espera a que termine "
BUSY += "o deténla con Ctrl+C."
NOT_FOUND = "No hay ninguna descarga con el ID {job}."
AMBIGUOUS = "El ID {job} coincide con varias descargas; escribe más caracteres."
SKIPPED = "Omitida por duplicada: {url}"
INVALID_URL = "URL no válida: {url}. {reason}"
QUEUED = "{job}  en cola  {url}"
STATE_LINE = "{job}  {state}  {title}"
PROGRESS_LINE = "{job}  {percent:>5}  {speed:>11}  ETA {eta}  {size}"
SAVED = "{job}  guardada en {path}"
DUPLICATE = "{job}  omitida: ya estaba descargada"
FAILED_LINE = "{job}  ERROR: {message}"
DETAIL_LINE = "          {detail}"
LOG_HINT = "          Detalle: registro {job}"
INTERRUPTED = "Detenido. Los parciales se conservan; sigue con `cola ejecutar`."
SUMMARY = "Completadas: {done} · fallidas: {failed} · omitidas: {skipped}"
EMPTY_QUEUE = "No hay nada pendiente en la cola."
EMPTY_HISTORY = "El historial está vacío."
TOTAL = "{shown} de {total}"
DONE_PAUSE = "{job}  pausada"
DONE_RESUME = "{job}  reanudada; procésala con `cola ejecutar`"
DONE_CANCEL = "{job}  cancelada"
DONE_RETRY = "{job}  en cola; procésala con `cola ejecutar`"
DONE_DISMISS = "{job}  descartada"
DONE_REMOVE = "{job}  eliminada del historial"
WRONG_STATE = "No se puede: la descarga está {state}."
CONFIRM_REMOVE = "¿Borrar del historial y también los archivos de «{title}»?"
ABORTED = "No se borró nada."
NO_FILE = "La descarga no tiene un archivo disponible."
NOT_PLAYABLE = "El archivo no es de audio ni de video reconocido."
CANNOT_OPEN = "No se pudo abrir: {reason}"
EMPTY_LOG = "Sin registro."
EXPORTED = "Registro guardado en {path}"
NO_COOKIES = "La jarra está vacía."
COOKIE_LINE = "{domain}  {count} cookies  caduca: {expires}"
SESSION = "sesión"
COOKIES_DELETED = "Cookies de {domain} borradas."
BAD_COOKIES = "cookies.txt no válido: {reason}"
SETTING_SAVED = "{key} = {value}"
SETTINGS_RESET = "Ajustes restaurados."
NONE_VALUE = "ninguno"

# Análisis
A_TITLE = "Título:    {value}"
A_UPLOADER = "Autor:     {value}"
A_DURATION = "Duración:  {value}"
A_EXTRACTOR = "Extractor: {value}"
A_LIVE = "Es un directo: la grabación aún no está disponible."
A_GUEST = "Hay una calidad mayor tras iniciar sesión."
A_SUBS = "Subtítulos: {value}"
A_ENTRIES = "Lista con {count} elementos:"
A_VARIANTS = "Calidades:"
A_VIDEO_AUDIO = "video+audio"
A_VIDEO = "video"
A_AUDIO = "audio"

# Comprobación del entorno
D_FOUND = "{name:<8} {value}"
D_MISSING = "{name:<8} NO ENCONTRADO"
D_EXPECTED = "{name:<8} NO ENCONTRADO (se espera en {path})"
D_FREE = "libre    {size} en {path}"
D_CONFIG = "ajustes  {path}"
LEGAL = (
    "Eres responsable de descargar solo contenido propio, de dominio público, "
    "con licencia que lo permita o con autorización, respetando los términos "
    "de cada sitio y la ley de derechos de autor."
)

# Servidor de la API local
API_HELP = "Servidor de la API local, solo en 127.0.0.1."
API_PORT = "Puerto; por defecto, el guardado en api.json."
API_OPENAPI = "Escribe el esquema OpenAPI en este archivo y termina."
API_LISTENING = "API en http://127.0.0.1:{port} · token en {path}"

# Interfaz gráfica. El tono ligero va solo en estados vacíos; los errores, serios.
UI_WINDOW_TITLE = "Descargador"
UI_NAV_DOWNLOADS = "Descargas"
UI_NAV_HISTORY = "Historial"
UI_NAV_SUGGESTIONS = "Para ti"
UI_NAV_STATS = "Estadísticas"
UI_NAV_SETTINGS = "Ajustes"
UI_NAV_TIP = "{name} ({shortcut})"
UI_NAV_BADGE = "{name}, {count} nuevos"

# Primer arranque
UI_OB_STEP = "Paso {n} de {total}"
UI_OB_LEGAL_TITLE = "Antes de empezar, lo serio"
UI_OB_LEGAL_NAME = "Aviso legal"
UI_OB_LEGAL_ACCEPT = "He leído el aviso y lo acepto"
UI_OB_TOOLS_TITLE = "Herramientas de video"
UI_OB_TOOLS_INTRO = (
    "El Descargador necesita ffmpeg y ffprobe para unir, convertir y "
    "comprobar los archivos."
)
UI_OB_TOOL_MISSING = "No encontrado"
UI_OB_CHECKING = "Comprobando…"
UI_OB_RECHECK = "Volver a comprobar"
UI_OB_RESTART = (
    "Al terminar la instalación, cierra y vuelve a abrir el Descargador "
    "para que lo encuentre."
)
UI_OB_INSTALL_WIN = "En Windows, en una terminal: winget install Gyan.FFmpeg"
UI_OB_INSTALL_MAC = "En macOS, en una terminal: brew install ffmpeg"
UI_OB_INSTALL_LINUX = (
    "En Linux, en una terminal: sudo apt install ffmpeg "
    "(o el gestor de paquetes de tu distribución)"
)
UI_OB_FOLDER_TITLE = "¿Dónde guardo tus descargas?"
UI_OB_FOLDER_CHANGE = "Cambiar carpeta"
UI_OB_FOLDER_PICK = "Elige la carpeta de descargas"
UI_OB_BACK = "Atrás"
UI_OB_NEXT = "Continuar"
UI_OB_FINISH = "Empezar"
UI_EMPTY_DOWNLOADS = "Aquí no hay nada… todavía."
UI_EMPTY_DOWNLOADS_HINT = (
    "Pega un enlace arriba, o deja que la app te proponga algo para empezar."
)
UI_EMPTY_GO_SUGGESTIONS = "✨  Ver qué hay para ti"
UI_EMPTY_GO_ROULETTE = "🎰  Probar la ruleta"
UI_EMPTY_HISTORY = "Sin pasado, de momento."
UI_EMPTY_HISTORY_HINT = "Lo que descargues quedará guardado aquí."
UI_EMPTY_SETTINGS = "Todo a tu gusto, pronto."
UI_EMPTY_SETTINGS_HINT = "Los ajustes se podrán cambiar desde esta vista."
UI_STATUS_ACTIVE = "{active}/{limit} activas"
UI_STATUS_FREE = "{size} libres"
UI_STATUS_YTDLP = "yt-dlp {version}"
UI_STATUS_UNKNOWN = "—"
UI_SPEED = "{value:.1f} {unit}/s"
UI_SPEED_BYTES = "{value:.0f} {unit}/s"
UI_SIZE = "{value:.0f} {unit}"
UI_STATE_QUEUED = "En cola"
UI_STATE_RESOLVING = "Resolviendo"
UI_STATE_DOWNLOADING = "Descargando"
UI_STATE_PROCESSING = "Procesando"
UI_STATE_COMPLETED = "Completada"
UI_STATE_FAILED = "Fallida"
UI_STATE_CANCELED = "Cancelada"
UI_STATE_PAUSED = "Pausada"
UI_STATE_LIVE = "En vivo"

# Tarjeta de descarga
UI_CARD_RESOLVING = "Analizando…"
UI_CARD_QUEUED = "En cola"
UI_CARD_PAUSED = "En pausa. Aquí te espero."
UI_CARD_PROCESSING = "Procesando"
UI_CARD_CANCELED = "Cancelada"
UI_CARD_COMPLETED = "Completada"
UI_CARD_NAME = "{title}: {state}"
UI_PERCENT = "{value:.0f}%"
UI_ETA = "ETA {time}"
UI_STOP = "Detener"
UI_BATCH = "Todas las descargas"
UI_BATCH_PAUSE = "Pausar todas"
UI_BATCH_RESUME = "Reanudar todas"
UI_BATCH_STOP = "Terminar grabaciones en directo (conserva lo grabado)"
UI_BATCH_CANCEL = "Cancelar todas…"
UI_CONFIRM_CANCEL_ALL = (
    "¿Cancelar las {count} descargas en curso o en cola? Lo ya descargado se conserva."
)
UI_TOAST_BATCH_NONE = "No hay nada que hacer con esa acción."
UI_ACTION_PAUSE = "Pausar"
UI_ACTION_RESUME = "Reanudar"
UI_ACTION_CANCEL = "Cancelar"
UI_ACTION_OPEN_FOLDER = "Abrir carpeta"
UI_ACTION_PLAY = "Reproducir"
UI_ACTION_RETRY = "Reintentar"
UI_ACTION_DISMISS = "Descartar"
UI_ACTION_IMPORT_COOKIES = "Importar cookies"
UI_ACTION_EDIT_HEADERS = "Reintentar editando headers"
UI_ACTION_RERESOLVE = "Re-resolver y reintentar"
UI_ACTION_SHOW_INSTRUCTIONS = "Ver instrucciones"
UI_HEADERS_TITLE = "Reintentar con otra página de origen"
UI_HEADERS_LABEL = "Dirección de la página donde viste el video:"
UI_ACTION_CHANGE_FOLDER = "Cambiar carpeta"
UI_ACTION_UPDATE_YTDLP = "Actualizar yt-dlp"
UI_ACTION_KEEP_PARTIAL = "Conservar parcial"

# Errores en la tarjeta: una línea corta, sin chistes ni opciones de la CLI.
UI_ERRORS: dict[ErrorCode, str] = {
    ErrorCode.GEO_BLOCKED: "No está disponible en tu país.",
    ErrorCode.LOGIN_REQUIRED: "Este video pide inicio de sesión.",
    ErrorCode.DRM: "Protegido con DRM: no se puede descargar.",
    ErrorCode.FORBIDDEN_REFERER: "El servidor rechazó la petición (403).",
    ErrorCode.TOKEN_EXPIRED: "El enlace caducó.",
    ErrorCode.TIMEOUT: "El servidor tardó demasiado.",
    ErrorCode.DISK_FULL: "No hay espacio suficiente en el disco.",
    ErrorCode.EXTRACTOR_OUTDATED: "yt-dlp no pudo leer la página.",
    ErrorCode.FFMPEG_MISSING: "Falta ffmpeg o ffprobe.",
    ErrorCode.INTEGRITY_FAILED: "El archivo no pasó la verificación.",
    ErrorCode.YTDLP_MISSING: "No se encontró yt-dlp.",
    ErrorCode.JS_RUNTIME_MISSING: "Este sitio necesita deno.",
    ErrorCode.UNSUPPORTED_URL: "No se puede descargar esta URL.",
    ErrorCode.BLOCKED_ADDRESS: "La URL apunta a una red privada.",
    ErrorCode.NETWORK: "Fallo de red. Revisa la conexión.",
    ErrorCode.UNKNOWN: "Fallo no reconocido. Revisa el registro.",
}
UI_COMMAND_PLACEHOLDER = "Pega algo jugoso…"
UI_COMMAND_NAME = "Barra de comando"
UI_ANALYZE = "Analizar"
UI_FILTER_ALL = "Todas"
UI_FILTER_ACTIVE = "Activas"
UI_FILTER_QUEUED = "En cola"
UI_FILTER_COMPLETED = "Completadas"
UI_FILTER_FAILED = "Fallidas"
UI_FILTER_NAME = "{name}, {count}"
UI_FILTERS_GROUP = "Filtros de descargas"
UI_CLEAR_COMPLETED = "Limpiar completadas"
UI_CLEAR_FAILED = "Limpiar fallidas"
UI_SHOW_MORE = "Ver más ({count})"
UI_LIST_NAME = "Lista de descargas"
UI_TOAST_SKIPPED = "Ya estaba en tus descargas: {count}"
UI_TOAST_DONE = "Listo. Disfrútalo."
UI_TOAST_ERROR = "No se pudo: {reason}"
UI_TOAST_OFFLINE = "Sin conexión con la API. Reintentando…"
UI_TOAST_NO_FILE = "El archivo ya no está en su sitio."
UI_TOAST_PENDING = "Todavía no se puede hacer desde la ventana."
UI_TOAST_COOKIES = "Cookies importadas. Reintentando."
UI_TOAST_CLOSE = "Cerrar aviso"
UI_STATUS_OFFLINE = "Sin conexión con la API"
UI_CONFIRM_TITLE = "Cancelar descarga"
UI_CONFIRM_CANCEL = "¿Cancelar «{title}»?"
UI_PICK_COOKIES = "Elige tu cookies.txt"
UI_INSTRUCTIONS_TITLE = "Cómo arreglarlo"
UI_INSTRUCTIONS: dict[ErrorCode, str] = {
    ErrorCode.FFMPEG_MISSING: "Instala ffmpeg (en Windows: winget install ffmpeg) "
    "y vuelve a abrir la aplicación.",
    ErrorCode.YTDLP_MISSING: "Descarga el binario oficial de yt-dlp y ponlo en la "
    "carpeta que indica el README.",
    ErrorCode.JS_RUNTIME_MISSING: "Instala deno (en Windows: winget install "
    "DenoLand.Deno) y vuelve a abrir la aplicación.",
}
API_WATCH = "Se detiene cuando se cierra la entrada estándar (lo usa la ventana)."
UI_SEP = " · "
UI_BEST = "Mejor"
UI_BLOCK_DRM = "DRM"
UI_BLOCK_LOGIN = "Inicia sesión"
UI_VARIANT_HEIGHT = "{height}p"
UI_VARIANT_FPS = "{fps:g} fps"
UI_VARIANT_KBPS = "{kbps} kbps"
UI_VARIANT_SIZE = "~{size}"
UI_VARIANT_VIDEO = "Video"
UI_VARIANT_AUDIO = "Audio"
UI_PRESET_BEST = "Mejor"
UI_PRESET_1080 = "1080p"
UI_PRESET_720 = "720p"
UI_PRESET_AUDIO = "Solo audio"
UI_PRESET_VIDEO = "Solo video"

# Panel de análisis
UI_PANEL_NAME = "Panel de análisis"
UI_ANALYZING = "Analizando…"
UI_ANALYZE_FAILED = "No se pudo analizar"
UI_VARIANTS = "Variantes"
UI_SUBTITLES = "Subtítulos"
UI_CONTAINER = "Formato de salida"
UI_AUDIO_FORMAT = "Formato de audio"
UI_FILENAME = "Nombre del archivo"
UI_FILENAME_HINT = "Según tu plantilla"
UI_FOLDER = "Carpeta de destino"
UI_CHANGE = "Cambiar"
UI_PICK_FOLDER = "Elige la carpeta de destino"
UI_DOWNLOAD = "Descargar"
UI_DOWNLOAD_ANYWAY = "Descargar igualmente"
UI_CANCEL = "Cancelar"
UI_GUEST_LIMIT = "Hay una calidad mayor tras iniciar sesión."
UI_LIVE_NOTICE = "Es una emisión en directo."
UI_PLAYLIST_NOTICE = "Es una lista: se descargan los {count} videos."

# Diálogos
UI_ACTION_LOG = "Registro"
UI_LOG_TITLE = "Registro de la descarga"
UI_LOG_EMPTY = "El registro está vacío."
UI_LOG_FILE = "registro.txt"
UI_COPY = "Copiar"
UI_EXPORT = "Exportar…"
UI_CLOSE = "Cerrar"
UI_BULK_TITLE = "Pegado masivo"
UI_BULK_SUMMARY = "{count} enlaces; {repeated} ya estaban en tus descargas."
UI_BULK_KNOWN = "Ya descargada · {url}"
UI_BULK_ACCEPT = "Analizar todas"
UI_CONFIRM_YES = "Sí, cancelar"
UI_CONFIRM_NO = "No"

# --- Historial (2d)
UI_DATE_FORMAT = "%Y-%m-%d %H:%M"
UI_HISTORY_COL_TITLE = "Título"
UI_HISTORY_COL_SITE = "Sitio"
UI_HISTORY_COL_STATE = "Estado"
UI_HISTORY_COL_SIZE = "Tamaño"
UI_HISTORY_COL_DURATION = "Duración"
UI_HISTORY_COL_DATE = "Fecha"
UI_HISTORY_COL_PATH = "Ruta"
UI_HISTORY_COL_PC = "PC"
UI_HISTORY_PC_NAME = "Filtrar por PC"
UI_HISTORY_ALL_PCS = "Todos los PC"
UI_HISTORY_SEARCH = "Buscar en el historial…"
UI_HISTORY_SEARCH_NAME = "Buscar en el historial"
UI_HISTORY_STATE_NAME = "Filtrar por estado"
UI_HISTORY_SITE_NAME = "Filtrar por sitio"
UI_HISTORY_ALL_STATES = "Todos los estados"
UI_HISTORY_ALL_SITES = "Todos los sitios"
UI_HISTORY_TABLE_NAME = "Historial de descargas"
UI_HISTORY_COUNT = "{shown} de {total}"
UI_HISTORY_NO_MATCH = "Nada coincide con ese filtro."
UI_HISTORY_NO_ERROR = "Sin errores."
UI_MENU_OPEN_FOLDER = "Abrir carpeta"
UI_MENU_PLAY = "Reproducir"
UI_MENU_REDOWNLOAD = "Volver a descargar"
UI_MENU_COPY_URL = "Copiar URL"
UI_MENU_DELETE = "Eliminar del historial"
UI_MENU_DELETE_FILE = "Eliminar y borrar el archivo"
UI_DELETE_TITLE = "Eliminar del historial"
UI_DELETE_ENTRY = "¿Quitar «{title}» del historial?"
UI_DELETE_FILE = "¿Quitar «{title}» del historial y borrar el archivo del disco?"
UI_DELETE_YES = "Sí, eliminar"
UI_HISTORY_CLEAR_FAILED = "Borrar fallidas"
UI_HISTORY_CLEAR_ALL = "Borrar historial"
UI_CLEAR_FAILED_ASK = "¿Quitar del historial todas las descargas fallidas?"
UI_CLEAR_ALL_ASK = (
    "¿Quitar del historial todas las descargas terminadas "
    "(completadas, fallidas y canceladas)?"
)
UI_CLEAR_NOTE = "Los archivos descargados no se borran."
UI_TOAST_CLEARED = "Se quitaron {count} del historial."
UI_TOAST_CLEARED_NONE = "No había nada que quitar."
UI_TOAST_URL_COPIED = "URL copiada."
UI_TOAST_YTDLP_RUNNING = "Actualizando yt-dlp…"
UI_TOAST_YTDLP_UPDATED = "yt-dlp actualizado a {after}."
UI_TOAST_YTDLP_UPDATED_RETRY = "yt-dlp actualizado a {after}. Reintentando."
UI_TOAST_YTDLP_CURRENT = "yt-dlp ya está al día ({after})."
UI_TOAST_YTDLP_RESTORED = "yt-dlp restaurado a {after}."
UI_TOAST_REDOWNLOAD = "Descarga añadida a la cola."
UI_HISTORY_NO_MATCH_HINT = "Prueba con otra búsqueda o quita los filtros."

# --- Ajustes (2d)
UI_SET_GENERAL = "General"
UI_SET_NETWORK = "Red y límites"
UI_SET_COOKIES = "Cookies"
UI_SET_DISCREET = "Discreto"
UI_SET_ADVANCED = "Avanzado"
UI_SET_ABOUT = "Acerca de"
UI_SET_DIR = "Carpeta de descargas"
UI_SET_DIR_PICK = "Elegir…"
UI_SET_TEMPLATE = "Plantilla de nombres"
UI_SET_TEMPLATE_PREVIEW = "Ejemplo: {path}"
UI_SET_TEMPLATE_BAD = "Plantilla no válida: {reason}"
UI_SET_TEMPLATE_SAMPLE = {
    "autor_o_estudio": "Canal de ejemplo",
    "titulo": "Un video de ejemplo",
    "id": "a1b2c3d4e5",
    "sitio": "ejemplo.test",
}
UI_SET_TEMPLATE_EXT = ".mp4"
UI_SET_DUPLICATES = "Si la descarga ya existe"
UI_SET_DUP_SKIP = "Saltarla"
UI_SET_DUP_RENAME = "Renombrar"
UI_SET_DUP_OVERWRITE = "Sobrescribir"
UI_SET_CONCURRENT = "Descargas a la vez"
UI_SET_FRAGMENTS = "Fragmentos por descarga"
UI_SET_RETRIES = "Reintentos por segmento"
UI_SET_RATE = "Límite de velocidad (MB/s, 0 = sin límite)"
UI_SET_PROXY = "Proxy (http o socks5)"
UI_SET_DISCREET_LEVEL = "Miniaturas"
UI_SET_LEVEL_MOSAIC = "Mosaico"
UI_SET_LEVEL_HIDDEN = "Ocultas"
UI_SET_LEVEL_OFF = "Normales"
UI_SET_CACHE = "Guardar miniaturas en disco"
UI_SET_MANIFEST_AGE = "Caducidad del manifiesto (minutos)"
UI_SET_LIVE_HOURS = "Tope de directo (horas)"
UI_SET_LIVE_GB = "Tope de directo (GB)"
UI_SET_LIVE_STALE = "Ciclos sin cambios para cerrar un directo"
UI_SET_LOW_DISK = "Avisar con menos de (GB libres)"
UI_SET_PRIVATE = "Permitir direcciones de redes privadas"
UI_SET_NOTIFY = "Notificaciones del sistema"
UI_SET_CLIPBOARD = "Vigilar el portapapeles"
UI_CLIP_ONE = "Copiaste un enlace de {host}."
UI_CLIP_MANY = "Copiaste {count} enlaces."
UI_CLIP_ANALYZE = "Analizar"
UI_CLIP_ADD = "Añadir todos"
UI_CLIP_DISMISS = "Cerrar aviso"
UI_SET_TRAY = "Cerrar a la bandeja"
UI_SET_COOKIES_NONE = "Sin sesiones guardadas."
UI_SET_COOKIES_ROW = "{domain} · {count}"
UI_SET_COOKIES_IMPORT = "Importar cookies.txt"
UI_SET_COOKIES_DELETE = "Borrar dominio"
UI_SET_SAVE = "Guardar"
UI_SET_RESET = "Restablecer"
UI_SET_NAME = "Ajustes"
UI_SET_ABOUT_LINE = "{name}: {value}"
UI_SET_ABOUT_APP = "Gestor de videos"
UI_SET_MISSING = "no encontrado"
UI_TOAST_SAVED = "Ajustes guardados."
UI_TOAST_RESET = "Ajustes restablecidos."
UI_TOAST_COOKIES_DELETED = "Cookies de {domain} borradas."
UI_PICK_FOLDER = "Elegir carpeta de descargas"
UI_TOAST_COOKIES_IMPORTED = "Cookies importadas."

# --- Bandeja (2d)
UI_TRAY_SHOW = "Mostrar"
UI_TRAY_PAUSE = "Pausar todo"
UI_TRAY_QUIT = "Salir"

# --- Notificaciones y caché (2d). Neutras: sin títulos ni sitios.
UI_NOTIFY_DONE = "Descarga completada"
UI_NOTIFY_FAILED = "Descarga fallida"
UI_LIB_SUBTITLES = "💬 Generar subtítulos en español"
UI_LIB_SUBTITLES_REDO = "💬 Regenerar subtítulos en español"
UI_LIB_SUB_BADGE = "💬 Sub ES"
UI_LIB_VIEW = "Vista de biblioteca"
UI_LIB_VIEW_GRID = "⊞ Cuadrícula"
UI_LIB_VIEW_LARGE = "🖼 Iconos grandes"
UI_LIB_VIEW_LIST = "☰ Lista"
UI_SUB_START = "Preparando subtítulos en español…"
UI_SUB_BANNER_TITLE = "💬 Subtitulando: {title}"
UI_SUB_CANCELED = "Generación de subtítulos cancelada."
UI_SUB_BUSY = "Ya se están generando subtítulos para un video. Espera a que termine."
UI_SUB_MISSING = "El archivo de video ya no existe en disco."
UI_SUB_DONE = "Subtítulos listos: {name}"
UI_SUB_ERROR = "No se pudieron generar los subtítulos: {reason}"
UI_EXT_SECTION = "Extensión de Chrome"
UI_EXT_COPY_KEY = "Copiar clave de conexión"
UI_EXT_OPEN_FOLDER = "Abrir carpeta de la extensión"
UI_EXT_KEY_COPIED = "Clave copiada. Pégala en la extensión de Chrome."
UI_EXT_FOLDER_MISSING = "No se encontró la carpeta de la extensión."
UI_SET_CLEAR_THUMBS = "Vaciar caché de miniaturas"
UI_SET_SYNC = "Historial compartido"
UI_SET_SYNC_HELP = (
    "Cada PC guarda su historial (solo datos, no los videos) en una carpeta que "
    "ya sincronizas. Solo el PC principal junta los de todos."
)
UI_SET_SYNC_DEVICE = "Nombre de este PC"
UI_SET_SYNC_DEVICE_HINT = "Si lo dejas vacío se usa el nombre del equipo"
UI_SET_SYNC_FOLDER = "Carpeta sincronizada"
UI_SET_SYNC_CLEAR = "Quitar"
UI_SYNC_TEST = "Probar carpeta"
UI_SYNC_SAVE_FIRST = "Guarda los ajustes y vuelve a probar."
UI_SYNC_STATUS = {
    "no_folder": "Todavía no has elegido una carpeta sincronizada.",
    "missing": (
        "La carpeta guardada no existe en este PC. Revisa que Drive (o el programa "
        "que uses) esté abierto y sincronizando."
    ),
    "read_only": (
        "La carpeta existe, pero este PC no puede escribir en ella. Revisa los "
        "permisos o que no sea de solo lectura."
    ),
    "ok": "La carpeta funciona: este PC puede escribir en ella.",
}
UI_SYNC_DEVICES = "PCs que dejaron archivos ahí:"
UI_SYNC_DEVICE_LINE = "• {name} — {files} (última señal: {seen})"
UI_SYNC_NO_DEVICES = (
    "Aún no hay archivos de ningún PC. Termina una descarga en cada PC y espera "
    "a que sincronice."
)
UI_SYNC_RECOS = "Hay recomendaciones guardadas en la carpeta."
UI_SYNC_FILES = {
    "historial": "historial",
    "gustos": "gustos",
    "reacciones": "reacciones",
}
UI_RECO_TARGET_ALL = "Todos los PCs"
UI_SET_SYNC_MAIN = "Este es el PC principal (ve el historial de todos)"
UI_SET_UPDATE_YTDLP = "Actualizar yt-dlp"
UI_SET_UPDATE_APP = "Buscar actualizaciones de la aplicación"
UI_UPDATE_TITLE = "Actualización disponible"
UI_UPDATE_ASK = (
    "Hay una versión nueva ({latest}); tienes la {current}.\n\n"
    "¿Actualizar ahora? La aplicación se cerrará y volverá a abrirse sola."
)
UI_UPDATE_BUSY = (
    "Hay {n} descarga(s) en curso o en cola. Se detendrán y continuarán solas "
    "cuando la aplicación se vuelva a abrir."
)
UI_SET_AUTO_UPDATE = (
    "Instalar solo las versiones nuevas cuando no haya descargas pendientes"
)
UI_UPDATE_YES = "Actualizar ahora"
UI_UPDATE_LATER = "Más tarde"
UI_TOAST_APP_CURRENT = "Ya tienes la última versión."
UI_TOAST_APP_DEV = (
    "Esta copia se ejecuta desde el código fuente («dev») y no se actualiza sola. "
    "Haz «git pull» o instala el instalador de la última versión."
)
UI_TOAST_APP_DOWNLOADING = "Descargando la actualización…"
UI_TOAST_APP_INSTALLING = "Instalando la versión {v}; la aplicación se reiniciará."
UI_SET_RESTORE_YTDLP = "Volver a la versión anterior de yt-dlp"
UI_TOAST_THUMBS_CLEARED = "Caché de miniaturas vaciada."
UI_PANEL_THUMB = "Miniatura del video"

# --- Sugerencias
UI_SUGGEST_TITLE = "Para ti"
UI_SUGGEST_HINT = "Parecidas a lo último que descargaste, y atajos de tu historial."
UI_SUGGEST_REFRESH = "Buscar de nuevo"
UI_SUGGEST_DOWNLOAD = "Descargar"
UI_SUGGEST_QUEUED = "En cola"
UI_SUGGEST_BUTTON_NAME = "Descargar: {title}"
UI_SUGGEST_TABLE_NAME = "Lista de sugerencias"
UI_SUGGEST_BUSY = "Buscando videos parecidos…"
UI_SUGGEST_UPDATED = "Última búsqueda: {when}"
UI_SUGGEST_NEVER = "Aún sin búsqueda de parecidos."
UI_SUGGEST_ERROR = "No se pudo buscar ahora ({detail}); se muestran las anteriores."
UI_SUGGEST_PRIVACY = (
    "Para buscar, los títulos de tus últimas descargas se envían a YouTube."
)
UI_EMPTY_SUGGEST = "Aquí no hay nada todavía… ¿empezamos?"
UI_EMPTY_SUGGEST_HINT = "Descarga algo, o elige un ánimo arriba, y te sorprendo."
UI_TOAST_SUGGEST_QUEUED = "Anotada. Ya casi es tuya."
UI_RECO_FIELD = "Enlace para recomendar a tus otros PCs"
UI_RECO_BUTTON = "Recomendar"
UI_RECO_NOTE = "Frase para acompañarla (opcional)"
UI_RECO_MENU = "Recomendar a mis otros PCs"
UI_RECO_SENT = "Recomendado ({count} activas). Los otros PCs lo verán en «Para ti»."
UI_RECO_HINT = "Solo tú, desde este PC principal, puedes recomendar."
UI_SUGGEST_LOAD_FAILED = "No se pudieron cargar las sugerencias."

# --- Estadísticas
UI_STATS_TITLE = "Estadísticas"
UI_STATS_REFRESH = "Actualizar"
UI_STATS_NONE = "—"
UI_STATS_COMPLETED = "Completadas"
UI_STATS_FAILED = "Fallidas"
UI_STATS_BYTES = "Total descargado"
UI_STATS_HOURS = "Contenido"
UI_STATS_HOURS_VALUE = "{hours:.1f} h"
UI_STATS_FREE = "Espacio libre"
UI_STATS_WEEKS = "Descargado por semana"
UI_STATS_SITES = "Sitios con más descargas"
UI_STATS_WEEK_OF = "Semana del {day}"
UI_STATS_TIP = "{name}: {count} descargas, {size}"
UI_STATS_NOTE = "Cuenta lo descargado en este PC; lo borrado del historial no suma."

# --- Biblioteca
UI_LIB_TITLE = "Biblioteca"
UI_LIB_SEARCH = "Buscar por título, sitio o etiqueta"
UI_LIB_TAG_FILTER = "Filtrar por etiqueta"
UI_LIB_ALL_TAGS = "Todas las etiquetas"
UI_LIB_LIST_NAME = "Videos descargados"
UI_LIB_COUNT = "{shown} de {total}"
UI_LIB_EMPTY = "Aún no hay nada que mostrar"
UI_LIB_EMPTY_HINT = "Lo que descargues aparecerá aquí, con su miniatura."
UI_LIB_MISSING = "El archivo ya no está"
UI_LIB_EDIT_TAGS = "Etiquetas…"
UI_LIB_TAGS_TITLE = "Etiquetas"
UI_LIB_TAGS_PROMPT = "Separadas por comas (máximo 8):"
UI_LIB_LOAD_FAILED = "No se pudo cargar la biblioteca."
UI_NAV_LIBRARY = "Biblioteca"

# --- Gustos (primer arranque y Sugerencias)
UI_TASTE_TITLE = "Cuéntanos tus gustos"
UI_TASTE_INTRO = (
    "Marca lo que te interesa para recibir mejores sugerencias. Es opcional: "
    "puedes omitirlo y cambiarlo cuando quieras desde Sugerencias."
)
UI_TASTE_ADULT_CONFIRM = "Soy mayor de 18 años (habilita las opciones para adultos)"
UI_TASTE_GROUP_SUGGESTIVE = "Para adultos: sugerente"
UI_TASTE_GROUP_EXPLICIT = "Para adultos: explícito"
UI_TASTE_GROUP_GENERAL = "Generales"
UI_TASTE_SHARE = (
    "Compartir mis gustos con el PC principal para que me recomiende videos"
)
UI_TASTE_SHARE_NOTE = (
    "Solo los ve quien administra la aplicación (el PC principal) y solo sirven "
    "para recomendarte videos. Puedes dejar de compartirlos cuando quieras."
)
UI_TASTE_SAVE = "Guardar"
UI_TASTE_SKIP = "Omitir"
UI_TASTE_BUTTON = "Mis gustos"
UI_TASTE_SAVED = "Anotado. Ahora te conozco un poco mejor."
UI_TASTE_OTHERS = "Gustos de tus otros PCs: {lines}"
UI_TASTE_OTHERS_NONE = "Ningún otro PC ha compartido sus gustos todavía."
UI_TASTE_NO_TAGS = "sin marcar"
UI_TASTE_LABELS = {
    "erotico": "Erótico",
    "sensual": "Sensual",
    "pasional": "Pasional",
    "solo_adultos": "Solo adultos",
    "porno": "Porno",
    "amateur": "Amateur",
    "parejas": "Parejas",
    "lenceria": "Lencería",
    "lesbico": "Lésbico",
    "maduras": "Maduras",
    "pov": "POV",
    "masajes": "Masajes",
    "latinas": "Latinas",
    "rubias": "Rubias",
    "morenas": "Morenas",
    "accion": "Acción",
    "terror": "Terror",
    "comedia": "Comedia",
    "ciencia_ficcion": "Ciencia ficción",
    "drama": "Drama",
    "animacion": "Animación",
    "musica": "Música",
    "documentales": "Documentales",
    "misterio": "Misterio",
    "suspenso": "Suspenso",
    "aventura": "Aventura",
}

# --- Para ti: saludo, ánimos, sorpresa, resumen y sorpresas del principal
UI_HOME_GREET_NIGHT = "Todavía despierto… ¿qué se te antoja?"
UI_HOME_GREET_MORNING = "Buenos días… ¿qué se te antoja hoy?"
UI_HOME_GREET_AFTERNOON = "Buenas tardes… ¿qué se te antoja hoy?"
UI_HOME_GREET_EVENING = "Buenas noches… ¿qué se te antoja hoy?"
UI_MOOD_SOFT = "Música"
UI_MOOD_INTENSE = "Suspenso"
UI_MOOD_NEW = "Ciencia ficción"
UI_MOOD_ROMANTIC = "Romance"
UI_MOOD_TEASE = "Provocador"
UI_MOOD_COUPLE = "En pareja"
UI_MOOD_WILD = "Salvaje"
UI_MOOD_NIGHT = "Terror"
UI_MOOD_ADRENALINE = "Acción"
UI_MOOD_LAUGH = "Comedia"
UI_MOOD_DIRECT = "Directo al grano"
UI_MOOD_HOMEMADE = "Animación"
UI_MOOD_GIRLS = "Solo ellas"
UI_MOOD_FORBIDDEN = "Tentación"
UI_HERO_KICKER = "Para ti, ahora"
UI_HERO_KICKER_SPICY = "Esta noche, para ti"
UI_HERO_NEXT = "Otra"
UI_ROULETTE_BUTTON = "🎰  Ruleta"
UI_ROULETTE_TITLE = "Ruleta"
UI_ROULETTE_KICKER = "La ruleta eligió"
UI_ROULETTE_KICKER_SPICY = "La ruleta dice que esta noche…"
UI_ROULETTE_SPIN = "Girar otra vez"
UI_ROULETTE_EMPTY = (
    "Aún no hay sugerencias para girar. Elige una categoría o busca algo."
)
UI_HERO_HIDE = "Ocultar portada"
UI_SET_HERO = "Mostrar una portada destacada en «Para ti»"
UI_HERO_NAME = "Video destacado: {title}"
UI_MOOD_ICONS = {
    "adrenaline": "🎬",
    "night": "👻",
    "intense": "🔍",
    "laugh": "😂",
    "new": "🚀",
    "homemade": "🎌",
    "soft": "🎵",
    "romantic": "❤️",
    "forbidden": "🔥",
}
UI_MOOD_SURPRISE = "Sorpréndeme"
UI_HOME_MOOD_STATUS = "Resultados de la categoría."
UI_HOME_MOOD_EMPTY = "Esta vez no encontré nada. Prueba otra categoría."
UI_HOME_WEEK = "Esta semana tu onda fue: {tags}."
UI_HOME_WEEK_MORE = "Más de eso"
UI_HOME_TEASER = "La app te guardó {count} sorpresa(s) para esta noche…"
UI_HOME_REVEAL = "Descubrir"
UI_HOME_HIDE = "Volver a ocultar"
UI_HOME_SHOWN = "Tienes {count} sorpresa(s) a la vista."
# Tono provocativo: solo se usa si la persona confirmó ser mayor de edad.
UI_SPICY_GREET_NIGHT = "Sigues despierto… y yo también tengo ganas de algo."
UI_SPICY_GREET_MORNING = "Buen día… empieza con algo que te caliente."
UI_SPICY_GREET_AFTERNOON = "Buenas tardes… ¿algo para subir la temperatura?"
UI_SPICY_GREET_EVENING = "Buenas noches… la mejor hora para lo que quieres."
UI_TEASER_KICKER = "✨ SELECCIÓN PARA TI"
UI_SPICY_TEASER_KICKER = "🔥 SELECCIÓN VIP · SOLO PARA TI"
UI_SPICY_TEASER = (
    "Tienes {count} video(s) elegidos para subir la temperatura… ¿te atreves a verlos?"
)
UI_SPICY_REVEAL = "🔥 Destápame"
UI_SPICY_HIDE = "Tápalas otra vez"
UI_SPICY_SHOWN = "{count} tentación(es) destapada(s) solo para ti…"
UI_SPICY_SHELF_RECOMMENDED = "🔥 Lo que te va a encender esta noche"
UI_SPICY_SHELF_RELATED = "Si te gustó eso, esto te va a encantar"
UI_SPICY_SHELF_TIPS = "Lo que dejaste a medias"
UI_SPICY_SHELF_RECENT = "Tu colección privada"
UI_HOME_SURPRISE_PICK = "Esta es para ti: {title}"
UI_HOME_SURPRISE_NONE = "Aún no tienes videos para sorprenderte. Prueba un ánimo."
UI_SEARCH_PLACEHOLDER = "Busca lo que quieras"
UI_SEARCH_PLACEHOLDER_ADULT = "Buscar en sitios +18 por palabra clave…"
UI_SEARCH_BUTTON = "Buscar"
UI_SEARCH_ADULT = "🔞 +18"
UI_SEARCH_ADULT_TIP = (
    "Apagado: busca en YouTube y en tus fuentes generales. "
    "Encendido: busca solo en tus fuentes +18."
)
UI_SEARCH_NO_ADULT_SOURCES = (
    "No tienes fuentes +18 activas. Márcalas en «Fuentes» con «| +18» al final."
)
UI_SEARCH_BUSY = "Buscando «{q}»…"
UI_SEARCH_STATUS = "Resultados de «{q}»."
UI_SEARCH_EMPTY = "No encontré nada para «{q}». Prueba otras palabras."
UI_SHELF_SEARCH = "Resultados de tu búsqueda"
UI_SPICY_SHELF_SEARCH = "Lo que andabas buscando"
UI_SRC_BUTTON = "Fuentes"
UI_SRC_TITLE = "Fuentes de búsqueda"
UI_SRC_PROMPT = (
    "Una por línea: Nombre | dirección de búsqueda con {q} donde va la palabra.\n"
    "Ejemplo: Mi sitio | https://sitio.example/buscar?q={q}\n"
    "Los sitios para adultos llevan «| +18» al final (la app marca solos los que "
    "conoce); solo «Prohibido» y la búsqueda con +18 los consultan."
)
UI_SRC_SAVED = "Fuentes guardadas ({count})."
UI_SRC_CHECK_BUTTON = "Probar fuentes"
UI_SRC_CHECKING = "Probando las fuentes activas…"
UI_SRC_CHECK_NONE = "No hay fuentes activas que probar. Agrega alguna en «Fuentes»."
UI_SRC_REPORT_TITLE = "Resultado de las fuentes"
UI_SRC_REPORT_OK = "✔ {name}: {count} videos"
UI_SRC_REPORT_BAD = "✖ {name}: {detail}"
UI_SRC_DISABLE_ASK = (
    "¿Desactivar las {n} que no trajeron videos? Quedan guardadas y puedes "
    "reactivarlas quitando el # en «Fuentes»."
)
UI_SRC_DISABLED = "Fuentes desactivadas ({count})."
UI_SRC_ADULT_FLAG = "+18"
UI_SRC_HINT_EMPTY = (
    "la página abrió ({size} KB, «{title}»: {links} enlaces, {images} con imagen) "
    "pero no se reconoció ningún video; puede cargarlos con JavaScript"
)
UI_SRC_HINT_GATE = (
    "el sitio muestra una comprobación anti-robots o de edad («{title}»), no resultados"
)
UI_SRC_VIA_YTDLP = "funciona con yt-dlp (el HTML solo no se entendía)"
UI_SRC_HINT_SAVED = "página guardada para revisarla en {path}"
UI_SRC_HINT_TINY = (
    "la página llegó casi vacía ({size} bytes): el sitio bloquea o exige JavaScript"
)
UI_SRC_HINT_ERROR = "no se pudo abrir: {why}"
UI_SRC_HINT_NO_DOWNLOAD = (
    "encontró {count} videos, pero yt-dlp no puede descargarlos ({why})"
)
UI_SET_APPEARANCE = "Apariencia"
UI_SET_ACCENT = "Atmósfera y color"
UI_ACCENT_NAMES = {
    "rosa": "Terciopelo (Rosa)",
    "vino": "Vino Nocturno",
    "violeta": "Medianoche (Índigo)",
    "dorado": "Oro & Obsidiana",
    "esmeralda": "Esmeralda Nocturna",
}
UI_LIB_RECENT = "Recientes"
UI_LIB_TAGS_BAR = "Filtrar por etiqueta"
UI_SHELF_RECOMMENDED = "Lo que la app cree que te va a encantar"
UI_SHELF_RELATED = "Parecido a lo que ves"
UI_SHELF_TIPS = "Para retomar"
UI_SHELF_RECENT = "Tu biblioteca reciente"
UI_SHELF_HIDE = "Ocultar"
UI_SET_SHELF_RELATED = "Mostrar «Parecido a lo que ves» en «Para ti»"
UI_SET_SHELF_TIPS = "Mostrar «Para retomar» en «Para ti»"
UI_SEARCH_SOURCE_ALL = "General (todos)"
UI_SEARCH_SOURCE_YT = "Solo YouTube"
UI_SEARCH_SOURCE_ADULT_ALL = "🔞 Todos los sitios +18"
UI_SEARCH_SOURCE_ADULT_ITEM = "🔞 {name}"
UI_SEARCH_SOURCE_TIP = "Elige dónde buscar: general, YouTube o tus sitios +18"
UI_FILTER_DURATION = "Duración:"
UI_FILTER_DUR_ANY = "Cualquiera"
UI_FILTER_DUR_SHORT = "Cortos (< 5 min)"
UI_FILTER_DUR_MID = "Medios (5–20 min)"
UI_FILTER_DUR_LONG = "Largos (> 20 min)"
UI_FILTER_SITE = "Sitio:"
UI_FILTER_SITE_ALL = "Todos"
UI_FILTER_SORT = "Orden:"
UI_FILTER_SORT_DEFAULT = "Destacados"
UI_FILTER_SORT_LONG = "Más largos primero"
UI_FILTER_SORT_SHORT = "Más cortos primero"
UI_FILTER_EMPTY = "Ningún resultado coincide con ese filtro."
UI_RESULTS_ANOTHER = "🔄 Otra ronda"
UI_LIB_SITE_ALL = "Todos los sitios"
UI_LIB_SORT_RECENT = "Más recientes"
UI_LIB_SORT_LONG = "Más largos"
UI_LIB_SORT_SHORT = "Más cortos"
UI_LIB_SORT_BIG = "Más pesados"
UI_LIB_DELETE = "Eliminar video y registro"
UI_LIB_DELETED = "Video eliminado"
UI_SET_ADV_SHOW = "▸ Mostrar opciones avanzadas (red, cookies, sincronización)"
UI_SET_ADV_HIDE = "▾ Ocultar opciones avanzadas"
UI_RETRY_FAILED = "Reintentar fallidas"
UI_ACT_RECOMMEND = "💌 Recomendar"
UI_RECO_NEW_NOTIFY = "Tienes una recomendación nueva en «Para ti»."
UI_RECO_PICK_TITLE = "Recomendar video"
UI_RECO_PICK_WHO = "¿Para quién?"
UI_SET_BROWSER = "Sesión del navegador (redes)"
UI_SET_BROWSER_NONE = "Ninguno"
UI_SET_BROWSER_FIREFOX = "Firefox"
UI_SET_BROWSER_EDGE = "Microsoft Edge"
UI_SET_BROWSER_CHROME = "Google Chrome"
UI_SET_BROWSER_BRAVE = "Brave"
UI_SET_BROWSER_OPERA = "Opera"
UI_SET_BROWSER_HINT = (
    "Para Instagram, Facebook, TikTok o X que piden sesión. "
    "En Windows funciona mejor con Firefox o cerrando Chrome/Edge."
)
UI_SEARCH_PIN = "Guardar"
UI_SEARCH_PIN_TIP = "Guarda esta búsqueda como botón rápido debajo del buscador"
UI_SEARCH_FAVS = "Guardadas:"
UI_SEARCH_FAV_TIP = "Clic para buscar · Clic derecho para quitar"
UI_SEARCH_FAV_REMOVE = "Quitar búsqueda guardada"
UI_SEARCH_FAV_SAVED = "Búsqueda guardada como botón rápido."
UI_SRC_DIALOG_INTRO = (
    "Activa o desactiva cada sitio con un clic. Los marcados con +18 solo "
    "se usan en «Prohibido» y cuando enciendes el botón +18 del buscador."
)
UI_SRC_ADD_NAME = "Nombre (ej. Eporner)"
UI_SRC_ADD_URL = "Dirección con {q} (ej. https://sitio.com/search?q={q})"
UI_SRC_ADD_BUTTON = "Añadir"
UI_SRC_ADD_INVALID = "La dirección debe empezar por https:// y contener {q}."
UI_SRC_REMOVE = "Quitar"
UI_SRC_EMPTY = "Todavía no hay fuentes guardadas. Añade una abajo o pega una lista."
UI_SRC_MODE_TEXT = "Editar como texto"
UI_SRC_MODE_VISUAL = "Ver como lista"
UI_SRC_SAVE = "Guardar"
UI_SHELF_HINT = (
    "Toca una tarjeta y debajo salen sus botones: descargarla, verla en línea o "
    "copiar el enlace. El doble clic también la descarga, o la reproduce si ya "
    "la tienes."
)
UI_ACT_DOWNLOAD = "Descargar"
UI_ACT_QUALITY = "Elegir calidad"
UI_ACT_SIMILAR = "Más parecidos"
UI_ACT_WATCH = "Ver en línea"
UI_ACT_COPY = "Copiar enlace"
UI_ACT_REMOVE = "Eliminar recomendación"
UI_RECO_REMOVED = "Recomendación eliminada."
UI_ACT_SELECTED = "Elegida: {title}"
UI_MENU_DOWNLOAD = "Descargar"
UI_MENU_OPEN = "Abrir enlace en el navegador"
UI_MENU_COPY = "Copiar enlace"
UI_MENU_HOT = "🔥 Me encendió"
UI_MENU_COLD = "❄️ No me prendió"
UI_REACT_HOT = "Anotado: la app buscará más así."
UI_REACT_COLD = "Anotado: no te volverá a mostrar esto."
UI_REACT_OTHERS = "Lo que les encendió: {lines}"
UI_TOAST_LINK_COPIED = "Enlace copiado."
UI_LIB_OPEN_LINK = "Abrir enlace original en el navegador"
UI_LIB_COPY_LINK = "Copiar enlace original"
UI_SHELF_BADGE_RECOMMENDED = "✨ Para ti"
UI_SPICY_BADGE_RECOMMENDED = "🔥 Hot · Para ti"
