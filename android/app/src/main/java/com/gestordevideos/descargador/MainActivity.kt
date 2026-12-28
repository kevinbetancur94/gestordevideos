package com.gestordevideos.descargador

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.core.app.ActivityCompat
import androidx.core.content.ContextCompat
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.Explore
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material.icons.filled.VideoLibrary
import androidx.compose.material3.Icon
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import com.gestordevideos.descargador.engine.DownloadManager
import com.gestordevideos.descargador.ui.Atmosphere
import com.gestordevideos.descargador.ui.DescargadorTheme
import com.gestordevideos.descargador.ui.DownloadsScreen
import com.gestordevideos.descargador.ui.ForYouScreen
import com.gestordevideos.descargador.ui.LibraryScreen
import com.gestordevideos.descargador.ui.LibraryViewMode
import com.gestordevideos.descargador.ui.SettingsScreen

class MainActivity : ComponentActivity() {
    private lateinit var manager: DownloadManager
    private val sharedUrlState = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val app = application as DescargadorApp
        manager = app.downloadManager
        handleShareIntent(intent)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(this, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            ActivityCompat.requestPermissions(this, arrayOf(Manifest.permission.POST_NOTIFICATIONS), 101)
        }

        val prefs = getSharedPreferences("descargador_prefs", MODE_PRIVATE)

        setContent {
            var tab by remember { mutableIntStateOf(0) }
            var atmosphere by remember {
                mutableStateOf(Atmosphere.fromKey(prefs.getString("atmosphere", "rosa")))
            }
            var adultConfirmed by remember {
                mutableStateOf(prefs.getBoolean("adult_confirmed", false))
            }
            var deviceName by remember {
                mutableStateOf(prefs.getString("device_name", "Celular") ?: "Celular")
            }
            var syncDir by remember {
                mutableStateOf(prefs.getString("sync_dir", "") ?: "")
            }
            var libraryView by remember {
                mutableStateOf(LibraryViewMode.fromKey(prefs.getString("library_view", "grid")))
            }
            val engineReady by app.engineReady.collectAsState()
            val initError by app.initError.collectAsState()
            val tasks by manager.tasks.collectAsState()
            val files by manager.library.collectAsState()
            val shared by sharedUrlState

            if (!shared.isNullOrBlank() && tab != 0) {
                tab = 0
            }

            DescargadorTheme(atmosphere = atmosphere) {
                Scaffold(
                    bottomBar = {
                        NavigationBar {
                            NavigationBarItem(
                                selected = tab == 0,
                                onClick = { tab = 0 },
                                icon = { Icon(Icons.Default.Download, null) },
                                label = { Text("Descargas") },
                            )
                            NavigationBarItem(
                                selected = tab == 1,
                                onClick = { tab = 1 },
                                icon = { Icon(Icons.Default.Explore, null) },
                                label = { Text("Para ti") },
                            )
                            NavigationBarItem(
                                selected = tab == 2,
                                onClick = {
                                    tab = 2
                                    manager.refreshLibrary()
                                },
                                icon = { Icon(Icons.Default.VideoLibrary, null) },
                                label = { Text("Biblioteca") },
                            )
                            NavigationBarItem(
                                selected = tab == 3,
                                onClick = { tab = 3 },
                                icon = { Icon(Icons.Default.Settings, null) },
                                label = { Text("Ajustes") },
                            )
                        }
                    },
                ) { padding ->
                    Box(modifier = Modifier.padding(padding)) {
                        when (tab) {
                            0 -> DownloadsScreen(
                                manager = manager,
                                tasks = tasks,
                                engineReady = engineReady,
                                initError = initError,
                                sharedUrl = shared,
                                onSharedUrlConsumed = { sharedUrlState.value = null },
                            )
                            1 -> ForYouScreen(
                                manager = manager,
                                adultConfirmed = adultConfirmed,
                                syncDir = syncDir,
                                deviceName = deviceName,
                            )
                            2 -> LibraryScreen(
                                manager = manager,
                                files = files,
                                viewMode = libraryView,
                                onViewModeChange = {
                                    libraryView = it
                                    prefs.edit().putString("library_view", it.key).apply()
                                },
                            )
                            else -> SettingsScreen(
                                manager = manager,
                                atmosphere = atmosphere,
                                onAtmosphereChange = {
                                    atmosphere = it
                                    prefs.edit().putString("atmosphere", it.key).apply()
                                },
                                adultConfirmed = adultConfirmed,
                                onAdultChange = {
                                    adultConfirmed = it
                                    prefs.edit().putBoolean("adult_confirmed", it).apply()
                                },
                                deviceName = deviceName,
                                onDeviceNameChange = {
                                    deviceName = it
                                    prefs.edit().putString("device_name", it).apply()
                                },
                                syncDir = syncDir,
                                onSyncDirChange = {
                                    syncDir = it
                                    prefs.edit().putString("sync_dir", it).apply()
                                },
                            )
                        }
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShareIntent(intent)
    }

    private fun handleShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND && intent.type == "text/plain") {
            val text = intent.getStringExtra(Intent.EXTRA_TEXT)
            if (!text.isNullOrBlank()) {
                sharedUrlState.value = text
            }
        }
    }
}
