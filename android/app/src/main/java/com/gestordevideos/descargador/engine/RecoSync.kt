package com.gestordevideos.descargador.engine

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.URI
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

data class SyncedReco(
    val id: String,
    val url: String,
    val title: String,
    val site: String,
    val thumbUrl: String?,
    val note: String?,
    val target: String?,
)

object RecoSync {
    private const val PREFS = "descargador_dismissed_recos"
    private const val RECO_FILE = "recomendaciones.json"

    private val adultMarkers = listOf(
        "porn", "xxx", "xvideos", "xnxx", "xhamster", "redtube", "youporn",
        "tube8", "eporner", "tnaflix", "spankbang", "txxx", "hclips", "drtuber",
        "nuvid", "empflix", "sunporno", "fpo.", "familyporn", "taboodude",
    )

    fun looksAdult(url: String): Boolean {
        val host = runCatching { URI(url).host?.lowercase() ?: "" }.getOrDefault("")
        return adultMarkers.any { it in host }
    }

    private fun fileStem(name: String): String {
        val cleaned = name.trim().lowercase(Locale.ROOT)
            .replace(Regex("[^a-z0-9._-]+"), "-")
            .trim('-')
        return cleaned.ifBlank { "celular" }
    }

    private fun normalize(url: String): String = url.trim().lowercase(Locale.ROOT).trimEnd('/')

    private fun isoNow(): String {
        val fmt = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss'Z'", Locale.US)
        fmt.timeZone = TimeZone.getTimeZone("UTC")
        return fmt.format(Date())
    }

    fun readForMe(context: Context, syncDirPath: String, deviceName: String): List<SyncedReco> {
        if (syncDirPath.isBlank()) return emptyList()
        val file = File(syncDirPath, RECO_FILE)
        if (!file.isFile) return emptyList()
        val dismissed = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getStringSet("urls", emptySet()) ?: emptySet()
        val ownStem = fileStem(deviceName)
        return runCatching {
            val root = JSONObject(file.readText())
            val arr = root.optJSONArray("items") ?: return emptyList()
            val out = mutableListOf<SyncedReco>()
            for (i in arr.length() - 1 downTo 0) {
                val obj = arr.optJSONObject(i) ?: continue
                val url = obj.optString("url")
                if (url.isBlank() || normalize(url) in dismissed) continue
                val target = obj.optString("target").takeIf { it.isNotBlank() && it != "null" }
                if (target != null && fileStem(target) != ownStem) continue
                out += SyncedReco(
                    id = obj.optString("id", url),
                    url = url,
                    title = obj.optString("title", url),
                    site = obj.optString("site", ""),
                    thumbUrl = obj.optString("thumbnail_url").takeIf { it.isNotBlank() && it != "null" },
                    note = obj.optString("note").takeIf { it.isNotBlank() && it != "null" },
                    target = target,
                )
            }
            out
        }.getOrDefault(emptyList())
    }

    fun dismissLocally(context: Context, syncDirPath: String, deviceName: String, url: String) {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val current = (prefs.getStringSet("urls", emptySet()) ?: emptySet()).toMutableSet()
        current.add(normalize(url))
        prefs.edit().putStringSet("urls", current).apply()
        recordStatus(syncDirPath, deviceName, url, "dismissed")
    }

    fun recordStatus(syncDirPath: String, deviceName: String, url: String, action: String) {
        if (syncDirPath.isBlank()) return
        val dir = File(syncDirPath)
        if (!dir.isDirectory) return
        val name = deviceName.trim().ifBlank { "Celular" }
        val target = File(dir, "reco-estado-${fileStem(name)}.json")
        val key = normalize(url)
        val now = isoNow()
        runCatching {
            val events = mutableListOf<JSONObject>()
            if (target.isFile) {
                val existing = JSONObject(target.readText()).optJSONArray("events")
                if (existing != null) {
                    for (i in 0 until existing.length()) {
                        val ev = existing.optJSONObject(i) ?: continue
                        if (normalize(ev.optString("url")) == key && ev.optString("action") == action) {
                            continue
                        }
                        events += ev
                    }
                }
            }
            events += JSONObject()
                .put("url", url)
                .put("action", action)
                .put("at", now)
            val kept = events.takeLast(100)
            val arr = JSONArray()
            kept.forEach { arr.put(it) }
            val body = JSONObject()
                .put("device", name)
                .put("events", arr)
                .put("updated_at", now)
            val temp = File(dir, "${target.name}.tmp")
            temp.writeText(body.toString())
            if (!temp.renameTo(target)) {
                target.writeText(body.toString())
                temp.delete()
            }
        }
    }
}
