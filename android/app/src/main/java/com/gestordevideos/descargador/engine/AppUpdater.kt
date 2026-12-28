package com.gestordevideos.descargador.engine

import android.content.Context
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

data class AppUpdateCheck(
    val message: String,
    val downloadUrl: String? = null,
)

object AppUpdater {
    private const val RELEASE_API =
        "https://api.github.com/repos/kevinbetancur94/gestordevideos/releases/tags/android-ultima"

    suspend fun check(context: Context): AppUpdateCheck = withContext(Dispatchers.IO) {
        val current = runCatching {
            context.packageManager.getPackageInfo(context.packageName, 0).versionName ?: "1.0.0"
        }.getOrDefault("1.0.0")

        runCatching {
            val conn = (URL(RELEASE_API).openConnection() as HttpURLConnection).apply {
                connectTimeout = 8_000
                readTimeout = 8_000
                setRequestProperty("Accept", "application/vnd.github+json")
                setRequestProperty("User-Agent", "Descargador-Android")
            }
            val body = try {
                if (conn.responseCode != 200) {
                    return@withContext AppUpdateCheck("No se pudo comprobar (HTTP ${conn.responseCode})")
                }
                conn.inputStream.bufferedReader().use { it.readText() }
            } finally {
                conn.disconnect()
            }
            val json = JSONObject(body)
            val title = json.optString("name", "")
            val assets = json.optJSONArray("assets")
            var apkUrl: String? = null
            if (assets != null) {
                for (i in 0 until assets.length()) {
                    val asset = assets.optJSONObject(i) ?: continue
                    if (asset.optString("name").endsWith(".apk", ignoreCase = true)) {
                        apkUrl = asset.optString("browser_download_url")
                        break
                    }
                }
            }
            if (apkUrl.isNullOrBlank()) {
                return@withContext AppUpdateCheck("No se encontró el APK en GitHub.")
            }
            if (title.contains(current)) {
                AppUpdateCheck("Ya tienes la última versión ($current).")
            } else {
                AppUpdateCheck("Nueva versión disponible: $title (tienes $current)", apkUrl)
            }
        }.getOrElse {
            AppUpdateCheck("Sin conexión para comprobar actualizaciones.")
        }
    }
}
