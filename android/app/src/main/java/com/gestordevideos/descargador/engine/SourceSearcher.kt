package com.gestordevideos.descargador.engine

import com.gestordevideos.descargador.model.DefaultSources
import com.gestordevideos.descargador.model.MediaSource
import com.yausername.youtubedl_android.YoutubeDL
import com.yausername.youtubedl_android.YoutubeDLRequest
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URI
import java.net.URL
import java.net.URLEncoder

data class VideoResult(
    val url: String,
    val title: String,
    val site: String,
    val thumbUrl: String?,
    val duration: String = "",
    val isAdult: Boolean = false,
)

data class Category(
    val key: String,
    val label: String,
    val icon: String,
    val queries: List<String>,
    val isAdult: Boolean = false,
)

object SourceSearcher {
    private const val UA =
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"

    val CATEGORIES: List<Category> = listOf(
        Category("adrenaline", "Acción", "⚡", listOf("accion trailer", "peliculas de accion")),
        Category("night", "Terror", "👻", listOf("terror suspenso", "cortometraje terror")),
        Category("intense", "Suspenso", "🔍", listOf("suspenso thriller", "misterio")),
        Category("laugh", "Comedia", "😂", listOf("comedia stand up", "videos graciosos")),
        Category("new", "Ciencia ficción", "🚀", listOf("ciencia ficcion", "sci fi short film")),
        Category("homemade", "Animación", "🎨", listOf("animacion corto", "anime trailer")),
        Category("soft", "Música", "🎵", listOf("musica oficial", "concierto en vivo")),
        Category("romantic", "Romance", "💘", listOf("romance drama", "pelicula romantica")),
        Category(
            "forbidden", "Tentación", "🔥",
            listOf("amateur", "latina", "milf", "pov", "lesbian", "brunette", "massage"),
            isAdult = true,
        ),
    )

    private val anchorRegex = Regex("""<a\b([^>]+)>(.*?)</a>""", setOf(RegexOption.IGNORE_CASE, RegexOption.DOT_MATCHES_ALL))
    private val imgRegex = Regex("""<img\b([^>]+)>""", RegexOption.IGNORE_CASE)
    private val attrRegex = Regex("""([a-zA-Z0-9_-]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
    private val clockRegex = Regex("""\b(\d{1,2}:\d{2}(?::\d{2})?)\b""")
    private val videoishRegex = Regex("""video|watch|/v/|/out/n/|viewkey|\d{4,}""", RegexOption.IGNORE_CASE)
    private val notVideoRegex = Regex("""/categor(?:y|ies)/|/video\?c=|/tags?/|/channels?/|/pornstars?/|/gif/|/sites/""", RegexOption.IGNORE_CASE)
    private val placeholderRegex = Regex("""blank\.|spacer\.|pixel\.|transparent|1x1""", RegexOption.IGNORE_CASE)

    private const val CACHE_TTL_MS = 300_000L
    private val searchCache = LinkedHashMap<String, Pair<Long, List<VideoResult>>>()

    suspend fun search(
        query: String,
        adult: Boolean,
        onlySource: String? = null,
        excludeUrls: Set<String> = emptySet(),
    ): List<VideoResult> = withContext(Dispatchers.IO) {
        val clean = query.trim().take(100)
        if (clean.isBlank()) return@withContext emptyList()
        val cacheKey = "${clean.lowercase()}|$adult|${onlySource.orEmpty()}"
        if (excludeUrls.isEmpty()) {
            synchronized(searchCache) {
                val hit = searchCache[cacheKey]
                if (hit != null && System.currentTimeMillis() - hit.first < CACHE_TTL_MS) {
                    return@withContext hit.second
                }
            }
        }
        val batches = mutableListOf<List<VideoResult>>()

        coroutineScope {
            val jobs = mutableListOf<kotlinx.coroutines.Deferred<List<VideoResult>>>()

            if (!adult && (onlySource == null || onlySource == "youtube")) {
                jobs += async {
                    withTimeoutOrNull(12_000L) { searchYouTube(clean) }.orEmpty()
                }
            }

            if (onlySource != "youtube") {
                val pool = if (adult) DefaultSources.ADULT_SOURCES else DefaultSources.GENERAL_SOURCES
                val chosen = if (onlySource != null) {
                    pool.filter { it.name == onlySource }
                } else {
                    pool.shuffled().take(6)
                }
                for (src in chosen) {
                    jobs += async {
                        withTimeoutOrNull(8_000L) { searchHtmlSource(src, clean) }.orEmpty()
                    }
                }
            }

            jobs.awaitAll().filter { it.isNotEmpty() }.forEach { batches.add(it) }
        }

        val seen = excludeUrls.toMutableSet()
        val merged = mutableListOf<VideoResult>()
        val maxLen = batches.maxOfOrNull { it.size } ?: 0
        for (i in 0 until maxLen) {
            for (b in batches) {
                if (i < b.size && seen.add(b[i].url)) {
                    merged += b[i]
                }
            }
        }
        val final = merged.take(24)
        if (excludeUrls.isEmpty() && final.isNotEmpty()) {
            synchronized(searchCache) {
                searchCache[cacheKey] = System.currentTimeMillis() to final
                if (searchCache.size > 30) {
                    searchCache.remove(searchCache.keys.first())
                }
            }
        }
        final
    }

    suspend fun searchCategory(
        category: Category,
        excludeUrls: Set<String> = emptySet(),
    ): List<VideoResult> {
        val word = category.queries.random()
        return search(word, adult = category.isAdult, excludeUrls = excludeUrls)
    }

    private fun searchYouTube(query: String): List<VideoResult> {
        return runCatching {
            val req = YoutubeDLRequest("ytsearch8:$query").apply {
                addOption("--dump-single-json")
                addOption("--flat-playlist")
                addOption("--no-warnings")
            }
            val resp = YoutubeDL.getInstance().execute(req)
            val json = JSONObject(resp.out)
            val entries = json.optJSONArray("entries") ?: return emptyList()
            val out = mutableListOf<VideoResult>()
            for (i in 0 until entries.length()) {
                val e = entries.optJSONObject(i) ?: continue
                val url = e.optString("url").ifBlank { e.optString("webpage_url") }
                val title = e.optString("title")
                if (url.isBlank() || title.isBlank()) continue
                val fullUrl = if (url.startsWith("http")) url else "https://www.youtube.com/watch?v=$url"
                val thumbs = e.optJSONArray("thumbnails")
                val thumb = if (thumbs != null && thumbs.length() > 0) {
                    thumbs.optJSONObject(thumbs.length() - 1)?.optString("url")
                } else {
                    e.optString("thumbnail").ifBlank { null }
                }
                val dur = e.optInt("duration", 0)
                out += VideoResult(
                    url = fullUrl,
                    title = title,
                    site = "YouTube",
                    thumbUrl = thumb,
                    duration = if (dur > 0) formatClock(dur) else "",
                    isAdult = false,
                )
            }
            out
        }.getOrDefault(emptyList())
    }

    private fun searchHtmlSource(source: MediaSource, query: String): List<VideoResult> {
        return runCatching {
            val encoded = URLEncoder.encode(query, "UTF-8")
            val pageUrl = source.template.replace("{q}", encoded)
            val conn = (URL(pageUrl).openConnection() as HttpURLConnection).apply {
                connectTimeout = 6_000
                readTimeout = 7_000
                instanceFollowRedirects = true
                setRequestProperty("User-Agent", UA)
                setRequestProperty("Accept-Language", "es-ES,es;q=0.9,en;q=0.8")
                if (pageUrl.contains("pornhub.com", ignoreCase = true)) {
                    setRequestProperty("Cookie", "accessAgeDisclaimerPH=1")
                }
            }
            val html = try {
                if (conn.responseCode != 200) return emptyList()
                conn.inputStream.bufferedReader().use { it.readText().take(900_000) }
            } finally {
                conn.disconnect()
            }
            extractCards(html, pageUrl, source)
        }.getOrDefault(emptyList())
    }

    private fun extractCards(html: String, baseUrl: String, source: MediaSource): List<VideoResult> {
        val baseUri = URI(baseUrl)
        val baseHost = (baseUri.host ?: "").removePrefix("www.").lowercase()
        val found = mutableListOf<VideoResult>()
        val seen = mutableSetOf<String>()

        for (m in anchorRegex.findAll(html)) {
            val aAttrs = parseAttrs(m.groupValues[1])
            val href = aAttrs["href"] ?: continue
            val inner = m.groupValues[2]
            val imgMatch = imgRegex.find(inner) ?: continue
            val imgAttrs = parseAttrs(imgMatch.groupValues[1])

            val resolvedUrl = runCatching { baseUri.resolve(href).toString() }.getOrNull() ?: continue
            val resolvedUri = runCatching { URI(resolvedUrl) }.getOrNull() ?: continue
            val host = (resolvedUri.host ?: "").removePrefix("www.").lowercase()
            if (host != baseHost || resolvedUri.path.isNullOrBlank() || resolvedUri.path == "/") continue
            val tail = (resolvedUri.path ?: "") + "?" + (resolvedUri.query ?: "")
            if (!videoishRegex.containsMatchIn(tail) || notVideoRegex.containsMatchIn(tail)) continue

            val rawThumb = listOf(
                imgAttrs["data-src"],
                imgAttrs["data-original"],
                imgAttrs["data-mediumthumb"],
                imgAttrs["data-thumb"],
                imgAttrs["data-image"],
                imgAttrs["src"],
            ).firstOrNull { c ->
                !c.isNullOrBlank() && !c.startsWith("data:") && !placeholderRegex.containsMatchIn(c)
            } ?: continue
            val thumb = runCatching { baseUri.resolve(rawThumb).toString() }.getOrNull() ?: continue

            val title = listOf(
                aAttrs["title"],
                imgAttrs["alt"],
                imgAttrs["title"],
                inner.replace(Regex("<[^>]+>"), " ").replace(Regex("\\s+"), " ").trim(),
            ).firstOrNull { !it.isNullOrBlank() && !clockRegex.matches(it.trim()) }?.trim() ?: continue

            if (!seen.add(resolvedUrl)) continue
            val dur = clockRegex.find(inner)?.groupValues?.get(1) ?: ""
            found += VideoResult(
                url = resolvedUrl,
                title = decodeHtml(title).take(160),
                site = source.name,
                thumbUrl = thumb,
                duration = dur,
                isAdult = source.adult,
            )
            if (found.size >= 6) break
        }
        return found
    }

    private fun parseAttrs(raw: String): Map<String, String> {
        val map = mutableMapOf<String, String>()
        for (m in attrRegex.findAll(raw)) {
            val key = m.groupValues[1].lowercase()
            val value = m.groupValues[2].ifEmpty { m.groupValues[3] }
            map[key] = value
        }
        return map
    }

    private fun decodeHtml(text: String): String = text
        .replace("&amp;", "&")
        .replace("&quot;", "\"")
        .replace("&#39;", "'")
        .replace("&lt;", "<")
        .replace("&gt;", ">")

    private fun formatClock(seconds: Int): String {
        val h = seconds / 3600
        val m = (seconds % 3600) / 60
        val s = seconds % 60
        return if (h > 0) String.format("%d:%02d:%02d", h, m, s) else String.format("%d:%02d", m, s)
    }
}
