package com.gestordevideos.descargador.engine

import android.content.Context
import android.media.MediaScannerConnection
import android.net.Uri
import android.os.Environment
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.io.File
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.util.UUID

enum class QualityPreset(val label: String) {
    BEST("Mejor"),
    P1080("1080p"),
    P720("720p"),
    AUDIO("Audio MP3"),
}

enum class TaskStatus { RUNNING, DONE, ERROR }

data class DownloadTask(
    val id: String = UUID.randomUUID().toString(),
    val url: String,
    val title: String,
    val preset: QualityPreset,
    val progress: Float = 0f,
    val etaSeconds: Long = 0L,
    val status: TaskStatus = TaskStatus.RUNNING,
    val message: String = "Iniciando…",
    val filePath: String? = null,
)

class DownloadManager(private val context: Context) {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    private val _tasks = MutableStateFlow<List<DownloadTask>>(emptyList())
    val tasks: StateFlow<List<DownloadTask>> = _tasks

    private val _library = MutableStateFlow<List<File>>(emptyList())
    val library: StateFlow<List<File>> = _library

    private val cookiesFile: File
        get() = File(context.filesDir, "cookies.txt")

    fun hasCookies(): Boolean = cookiesFile.isFile && cookiesFile.length() > 0L

    fun importCookies(uri: Uri): Boolean = runCatching {
        context.contentResolver.openInputStream(uri)?.use { input ->
            cookiesFile.outputStream().use { output -> input.copyTo(output) }
        } ?: return false
        hasCookies()
    }.getOrDefault(false)

    fun clearCookies() {
        cookiesFile.delete()
    }

    fun mergeNetscapeCookies(domainCookies: Map<String, String>): Int {
        if (domainCookies.isEmpty()) return 0
        val newDomains = domainCookies.keys.map { it.lowercase() }.toSet()
        val kept = if (cookiesFile.isFile) {
            runCatching {
                cookiesFile.readLines().filter { line ->
                    val trimmed = line.trim()
                    if (trimmed.isEmpty() || trimmed.startsWith("#")) return@filter false
                    val dom = trimmed.substringBefore('\t').lowercase()
                    dom !in newDomains
                }
            }.getOrDefault(emptyList())
        } else {
            emptyList()
        }
        val expiry = (System.currentTimeMillis() / 1000L) + 31_536_000L
        val added = mutableListOf<String>()
        for ((domain, rawHeader) in domainCookies) {
            val seen = mutableSetOf<String>()
            for (pair in rawHeader.split(';')) {
                val idx = pair.indexOf('=')
                if (idx <= 0) continue
                val name = pair.substring(0, idx).trim()
                val value = pair.substring(idx + 1).trim()
                if (name.isEmpty() || !seen.add(name)) continue
                added += "$domain\tTRUE\t/\tTRUE\t$expiry\t$name\t$value"
            }
        }
        if (added.isEmpty()) return 0
        val content = buildString {
            appendLine("# Netscape HTTP Cookie File")
            for (line in kept) appendLine(line)
            for (line in added) appendLine(line)
        }
        cookiesFile.writeText(content)
        return added.size
    }

    private val urlRegex = Regex("""https?://[^\s<>"']+""", RegexOption.IGNORE_CASE)
    private val socialHosts = listOf(
        "youtube.com", "youtu.be", "tiktok.com", "instagram.com", "instagr.am",
        "facebook.com", "fb.watch", "fb.com", "x.com", "twitter.com", "t.co",
        "threads.net", "threads.com", "reddit.com", "redd.it", "pinterest.com",
        "pin.it", "twitch.tv", "bsky.app", "kwai.com", "snapchat.com", "linkedin.com"
    )

    init {
        refreshLibrary()
        scope.launch { cleanupTempFiles(24L * 3_600_000L) }
    }

    fun extractUrl(raw: String): String? {
        val match = urlRegex.find(raw) ?: return null
        return match.value.trimEnd('.', ',', ';', ':', '!', '?', ')', ']', '}')
    }

    fun outputDir(): File {
        val publicDir = File(
            Environment.getExternalStoragePublicDirectory(Environment.DIRECTORY_DOWNLOADS),
            "Descargador"
        )
        if (publicDir.exists() || publicDir.mkdirs()) {
            if (publicDir.canWrite()) return publicDir
        }
        val fallback = File(context.getExternalFilesDir(null), "Descargador")
        fallback.mkdirs()
        return fallback
    }

    private fun isSocialOrYouTube(url: String): Boolean {
        val host = runCatching { URI(url).host?.lowercase() ?: "" }.getOrDefault("")
        return socialHosts.any { host == it || host.endsWith(".$it") }
    }

    private fun isThreads(url: String): Boolean {
        val host = runCatching { URI(url).host?.lowercase() ?: "" }.getOrDefault("")
        return host == "threads.com" || host == "threads.net" ||
            host.endsWith(".threads.com") || host.endsWith(".threads.net")
    }

    private fun resolveThreads(url: String): Pair<String, String>? {
        return runCatching {
            val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                connectTimeout = 10_000
                readTimeout = 12_000
                instanceFollowRedirects = true
                setRequestProperty(
                    "User-Agent",
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36",
                )
                setRequestProperty("Accept", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
                setRequestProperty("Sec-Fetch-Mode", "navigate")
            }
            val html = try {
                if (conn.responseCode != 200) return null
                conn.inputStream.bufferedReader().use { it.readText() }
            } finally {
                conn.disconnect()
            }
            val vv = Regex(""""video_versions"\s*:\s*(\[[^\]]+\])""").findAll(html)
            var mp4: String? = null
            for (m in vv) {
                val arr = runCatching { JSONArray(m.groupValues[1]) }.getOrNull() ?: continue
                for (i in 0 until arr.length()) {
                    val u = arr.optJSONObject(i)?.optString("url") ?: ""
                    if (u.startsWith("http")) {
                        mp4 = u
                        break
                    }
                }
                if (mp4 != null) break
            }
            val finalUrl = mp4 ?: return null
            val titleMatch = Regex("""property=["']og:title["'][^>]+content=["']([^"']+)["']""", RegexOption.IGNORE_CASE).find(html)
            val safeTitle = (titleMatch?.groupValues?.get(1) ?: "Threads_${System.currentTimeMillis() / 1000}")
                .replace(Regex("""[\\/:*?"<>|]"""), "_")
                .take(70)
            finalUrl to safeTitle
        }.getOrNull()
    }

    fun enqueue(rawInput: String, preset: QualityPreset) {
        val url = extractUrl(rawInput) ?: return
        val task = DownloadTask(url = url, title = url, preset = preset)
        _tasks.update { listOf(task) + it }
        DownloadService.start(context)
        scope.launch { runDownload(task) }
    }

    private suspend fun runDownload(task: DownloadTask) {
        val dir = outputDir()
        val before = dir.listFiles()?.map { it.name }?.toSet() ?: emptySet()
        try {
            var targetUrl = task.url
            var forcedName: String? = null
            if (isThreads(task.url)) {
                val resolved = resolveThreads(task.url)
                    ?: throw IllegalStateException("No se encontró video en esa publicación de Threads")
                targetUrl = resolved.first
                forcedName = resolved.second
            }
            val outputPattern = if (forcedName != null) {
                "${dir.absolutePath}/$forcedName.%(ext)s"
            } else {
                "${dir.absolutePath}/%(title).80s [%(id)s].%(ext)s"
            }
            val request = YoutubeDLRequest(targetUrl).apply {
                addOption("-o", outputPattern)
                addOption("--no-playlist")
                addOption("--no-mtime")
                val host = runCatching { URI(targetUrl).host?.lowercase() ?: "" }.getOrDefault("")
                if (host == "redtube.com" || host.endsWith(".redtube.com")) {
                    addOption("--referer", "https://$host/")
                }
                if (hasCookies()) {
                    addOption("--cookies", cookiesFile.absolutePath)
                }
                when (task.preset) {
                    QualityPreset.AUDIO -> {
                        addOption("-x")
                        addOption("--audio-format", "mp3")
                        addOption("-f", "ba/b")
                    }
                    QualityPreset.P720 -> {
                        addOption("-f", "bv*[height<=720]+ba/b[height<=720]/b")
                        addOption("--merge-output-format", "mp4")
                    }
                    QualityPreset.P1080 -> {
                        addOption("-f", "bv*[height<=1080]+ba/b[height<=1080]/b")
                        addOption("--merge-output-format", "mp4")
                    }
                    QualityPreset.BEST -> {
                        addOption("-f", "bv*+ba/b")
                        addOption("--merge-output-format", "mp4")
                    }
                }
                if (!isSocialOrYouTube(task.url)) {
                    addOption("--downloader", "libaria2c.so")
                    addOption("--downloader", "dash,m3u8:native")
                    addOption("--external-downloader-args", "aria2c:-x 8 -s 8 -k 1M")
                }
            }

            YoutubeDL.getInstance().execute(request, task.id) { progress, eta, line ->
                val pct = if (progress >= 0f) (progress / 100f).coerceIn(0f, 1f) else 0f
                val msg = if (progress >= 0f) {
                    "${progress.toInt()}%" + if (eta > 0) " · ${eta}s" else ""
                } else {
                    line.take(60)
                }
                updateTask(task.id) {
                    it.copy(progress = pct, etaSeconds = eta, message = msg)
                }
            }

            val created = dir.listFiles()
                ?.filter { it.isFile && it.name !in before && !it.name.endsWith(".part") }
                ?.maxByOrNull { it.lastModified() }
            if (created != null) {
                MediaScannerConnection.scanFile(context, arrayOf(created.absolutePath), null, null)
            }
            updateTask(task.id) {
                it.copy(
                    title = created?.nameWithoutExtension ?: it.title,
                    progress = 1f,
                    status = TaskStatus.DONE,
                    message = "Listo en Descargas/Descargador",
                    filePath = created?.absolutePath,
                )
            }
            refreshLibrary()
        } catch (e: Exception) {
            val rawErr = (e.localizedMessage ?: "Error al descargar").trim()
            val friendly = when {
                "no video could be found in this tweet" in rawErr.lowercase() ->
                    "X/Twitter oculta videos sensibles sin sesión iniciada."
                "login" in rawErr.lowercase() || "sign in" in rawErr.lowercase() ->
                    "Este enlace pide iniciar sesión en la red social."
                else -> rawErr.lines().lastOrNull()?.take(140) ?: "Error al descargar"
            }
            updateTask(task.id) {
                it.copy(status = TaskStatus.ERROR, message = friendly)
            }
        }
    }

    private fun updateTask(id: String, transform: (DownloadTask) -> DownloadTask) {
        _tasks.update { list -> list.map { if (it.id == id) transform(it) else it } }
    }

    fun clearFinished() {
        _tasks.update { list -> list.filter { it.status == TaskStatus.RUNNING } }
    }

    fun cancel(taskId: String) {
        runCatching { YoutubeDL.getInstance().destroyProcessById(taskId) }
        updateTask(taskId) {
            it.copy(status = TaskStatus.ERROR, message = "Cancelada")
        }
        scope.launch {
            delay(350)
            if (_tasks.value.none { it.status == TaskStatus.RUNNING }) {
                cleanupTempFiles(0L)
            }
        }
    }

    fun cleanupTempFiles(maxAgeMs: Long = 0L): Int {
        val dir = outputDir()
        val cutoff = System.currentTimeMillis() - maxAgeMs
        var removed = 0
        dir.listFiles()?.forEach { file ->
            if (!file.isFile) return@forEach
            val lower = file.name.lowercase()
            val isTemp = lower.endsWith(".part") ||
                lower.endsWith(".ytdl") ||
                lower.endsWith(".tmp") ||
                lower.contains(".part-frag")
            if (isTemp && (maxAgeMs <= 0L || file.lastModified() < cutoff)) {
                if (file.delete()) removed++
            }
        }
        return removed
    }

    fun retry(task: DownloadTask) {
        _tasks.update { list -> list.filterNot { it.id == task.id } }
        enqueue(task.url, task.preset)
    }

    fun freeSpaceGb(): Double = runCatching {
        outputDir().usableSpace / 1_073_741_824.0
    }.getOrDefault(0.0)

    fun refreshLibrary() {
        val dir = outputDir()
        val mediaExts = setOf("mp4", "mkv", "webm", "mov", "mp3", "m4a", "opus")
        val files = dir.listFiles()
            ?.filter { it.isFile && it.extension.lowercase() in mediaExts }
            ?.sortedByDescending { it.lastModified() }
            ?: emptyList()
        _library.value = files
    }

    fun deleteFile(file: File) {
        if (file.delete()) {
            refreshLibrary()
        }
    }

    suspend fun updateYtDlp(): String = withContext(Dispatchers.IO) {
        runCatching {
            val status = YoutubeDL.getInstance()
                .updateYoutubeDL(context, YoutubeDL.UpdateChannel.STABLE)
            when (status) {
                YoutubeDL.UpdateStatus.DONE -> "yt-dlp actualizado correctamente"
                YoutubeDL.UpdateStatus.ALREADY_UP_TO_DATE -> "yt-dlp ya está al día"
                else -> "Actualización finalizada"
            }
        }.getOrElse { "No se pudo actualizar: ${it.localizedMessage}" }
    }
}
