package com.gestordevideos.descargador

import android.app.Application
import com.gestordevideos.descargador.engine.DownloadManager
import com.yausername.aria2c.Aria2c
import com.yausername.ffmpeg.FFmpeg
import com.yausername.youtubedl_android.YoutubeDL
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.launch

class DescargadorApp : Application() {
    private val appScope = CoroutineScope(SupervisorJob() + Dispatchers.IO)

    val downloadManager: DownloadManager by lazy { DownloadManager(this) }

    private val _engineReady = MutableStateFlow(false)
    val engineReady: StateFlow<Boolean> = _engineReady

    private val _initError = MutableStateFlow<String?>(null)
    val initError: StateFlow<String?> = _initError

    override fun onCreate() {
        super.onCreate()
        appScope.launch {
            try {
                YoutubeDL.getInstance().init(this@DescargadorApp)
                FFmpeg.getInstance().init(this@DescargadorApp)
                runCatching { Aria2c.getInstance().init(this@DescargadorApp) }
                _engineReady.value = true
            } catch (e: Exception) {
                _initError.value = e.localizedMessage ?: "No se pudo iniciar yt-dlp"
            }
        }
    }
}
