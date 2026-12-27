package com.gestordevideos.descargador.ui

import android.content.Context
import android.content.Intent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.ContentPaste
import androidx.compose.material.icons.filled.Delete
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Share
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import coil.ImageLoader
import coil.compose.AsyncImage
import coil.decode.VideoFrameDecoder
import coil.request.ImageRequest
import com.gestordevideos.descargador.engine.DownloadManager
import com.gestordevideos.descargador.engine.DownloadTask
import com.gestordevideos.descargador.engine.QualityPreset
import com.gestordevideos.descargador.engine.TaskStatus
import com.gestordevideos.descargador.model.DefaultSources
import kotlinx.coroutines.launch
import java.io.File

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun DownloadsScreen(
    manager: DownloadManager,
    tasks: List<DownloadTask>,
    engineReady: Boolean,
    initError: String?,
    sharedUrl: String?,
    onSharedUrlConsumed: () -> Unit,
) {
    var input by remember { mutableStateOf("") }
    var preset by remember { mutableStateOf(QualityPreset.BEST) }
    val clipboard = LocalClipboardManager.current

    if (!sharedUrl.isNullOrBlank() && input != sharedUrl) {
        input = manager.extractUrl(sharedUrl) ?: sharedUrl
        onSharedUrlConsumed()
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(
            text = "Descargas",
            style = MaterialTheme.typography.headlineSmall,
            fontWeight = FontWeight.Bold,
        )

        if (!engineReady) {
            Text(
                text = initError ?: "Preparando motor yt-dlp y ffmpeg…",
                color = if (initError != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                style = MaterialTheme.typography.bodyMedium,
            )
        }

        OutlinedTextField(
            value = input,
            onValueChange = { input = it },
            modifier = Modifier.fillMaxWidth(),
            label = { Text("Pega un enlace (redes sociales, YouTube o sitios +18)") },
            singleLine = true,
            trailingIcon = {
                IconButton(onClick = {
                    val clip = clipboard.getText()?.text.orEmpty()
                    input = manager.extractUrl(clip) ?: clip
                }) {
                    Icon(Icons.Default.ContentPaste, contentDescription = "Pegar")
                }
            },
        )

        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            QualityPreset.entries.forEach { option ->
                FilterChip(
                    selected = preset == option,
                    onClick = { preset = option },
                    label = { Text(option.label) },
                )
            }
        }

        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            Button(
                onClick = {
                    if (input.isNotBlank()) {
                        manager.enqueue(input, preset)
                        input = ""
                    }
                },
                enabled = engineReady && manager.extractUrl(input) != null,
                modifier = Modifier.weight(1f),
            ) {
                Icon(Icons.Default.Download, contentDescription = null)
                Spacer(Modifier.padding(4.dp))
                Text("Descargar")
            }
            if (tasks.any { it.status != TaskStatus.RUNNING }) {
                OutlinedButton(onClick = { manager.clearFinished() }) {
                    Text("Limpiar")
                }
            }
        }

        LazyColumn(
            modifier = Modifier.weight(1f),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            items(tasks, key = { it.id }) { task ->
                TaskCard(task)
            }
        }
    }
}

@Composable
private fun TaskCard(task: DownloadTask) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            Text(
                text = task.title,
                style = MaterialTheme.typography.titleSmall,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (task.status == TaskStatus.RUNNING) {
                LinearProgressIndicator(
                    progress = { task.progress },
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            Text(
                text = "${task.preset.label} · ${task.message}",
                style = MaterialTheme.typography.bodySmall,
                color = if (task.status == TaskStatus.ERROR) {
                    MaterialTheme.colorScheme.error
                } else {
                    MaterialTheme.colorScheme.onSurfaceVariant
                },
            )
        }
    }
}

@Composable
fun LibraryScreen(
    manager: DownloadManager,
    files: List<File>,
) {
    val context = LocalContext.current
    val videoLoader = remember(context) {
        ImageLoader.Builder(context)
            .components { add(VideoFrameDecoder.Factory()) }
            .build()
    }
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Text(
                text = "Biblioteca (${files.size})",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
            IconButton(onClick = { manager.refreshLibrary() }) {
                Icon(Icons.Default.Refresh, contentDescription = "Actualizar")
            }
        }

        if (files.isEmpty()) {
            Text(
                text = "Aún no tienes videos descargados aquí. Comparte un enlace desde TikTok, Instagram, X o YouTube para empezar.",
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        } else {
            LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                items(files, key = { it.absolutePath }) { file ->
                    Card(
                        modifier = Modifier.fillMaxWidth(),
                        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    ) {
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .padding(12.dp),
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            AsyncImage(
                                model = ImageRequest.Builder(context).data(file).build(),
                                imageLoader = videoLoader,
                                contentDescription = file.nameWithoutExtension,
                                contentScale = ContentScale.Crop,
                                modifier = Modifier
                                    .size(width = 88.dp, height = 52.dp)
                                    .clip(RoundedCornerShape(8.dp)),
                            )
                            Spacer(Modifier.width(10.dp))
                            Column(modifier = Modifier.weight(1f)) {
                                Text(
                                    text = file.nameWithoutExtension,
                                    style = MaterialTheme.typography.titleSmall,
                                    maxLines = 2,
                                    overflow = TextOverflow.Ellipsis,
                                )
                                val mb = String.format("%.1f MB", file.length() / 1_048_576.0)
                                Text(
                                    text = "${file.extension.uppercase()} · $mb",
                                    style = MaterialTheme.typography.bodySmall,
                                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                                )
                            }
                            IconButton(onClick = { openMedia(context, file) }) {
                                Icon(Icons.Default.PlayArrow, contentDescription = "Reproducir")
                            }
                            IconButton(onClick = { shareMedia(context, file) }) {
                                Icon(Icons.Default.Share, contentDescription = "Compartir")
                            }
                            IconButton(onClick = { manager.deleteFile(file) }) {
                                Icon(Icons.Default.Delete, contentDescription = "Eliminar")
                            }
                        }
                    }
                }
            }
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun SettingsScreen(
    manager: DownloadManager,
    atmosphere: Atmosphere,
    onAtmosphereChange: (Atmosphere) -> Unit,
    adultConfirmed: Boolean,
    onAdultChange: (Boolean) -> Unit,
    deviceName: String,
    onDeviceNameChange: (String) -> Unit,
    syncDir: String,
    onSyncDirChange: (String) -> Unit,
) {
    val scope = rememberCoroutineScope()
    var updateNote by remember { mutableStateOf<String?>(null) }
    var updating by remember { mutableStateOf(false) }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            Text(
                text = "Ajustes",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
        }
        item {
            Text("Atmósfera y color", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(6.dp))
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Atmosphere.entries.forEach { item ->
                    FilterChip(
                        selected = atmosphere == item,
                        onClick = { onAtmosphereChange(item) },
                        label = { Text(item.label) },
                    )
                }
            }
        }
        item {
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.SpaceBetween,
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    Text("Contenido +18 (Tentación)", style = MaterialTheme.typography.titleMedium)
                    Text(
                        "Confirma mayoría de edad para habilitar «🔥 Tentación» y sitios +18 en Para ti.",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                Switch(checked = adultConfirmed, onCheckedChange = onAdultChange)
            }
        }
        item {
            Text("Sincronización con tu PC", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(6.dp))
            OutlinedTextField(
                value = deviceName,
                onValueChange = onDeviceNameChange,
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                label = { Text("Nombre de este celular (ej. Celular)") },
            )
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = syncDir,
                onValueChange = onSyncDirChange,
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                label = { Text("Carpeta sincronizada (Syncthing / Drive)") },
                placeholder = { Text("/storage/emulated/0/Sync/Descargador") },
            )
        }
        item {
            Text("Motor yt-dlp", style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(6.dp))
            Button(
                onClick = {
                    updating = true
                    scope.launch {
                        updateNote = manager.updateYtDlp()
                        updating = false
                    }
                },
                enabled = !updating,
            ) {
                Text(if (updating) "Actualizando…" else "Actualizar yt-dlp")
            }
            updateNote?.let {
                Spacer(Modifier.height(4.dp))
                Text(it, style = MaterialTheme.typography.bodySmall)
            }
        }
        item {
            Text(
                text = "Fuentes precargadas (${DefaultSources.ALL.size})",
                style = MaterialTheme.typography.titleMedium,
            )
            Text(
                text = "Incluye redes sociales (YouTube, TikTok, Instagram, Facebook, X, Reddit, Threads, Pinterest, Twitch) y las fuentes verificadas de tu PC principal.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        items(DefaultSources.ALL) { src ->
            val tag = when {
                src.adult -> "+18"
                src.social -> "Red social"
                else -> "General"
            }
            Text(
                text = "• ${src.name} ($tag)",
                style = MaterialTheme.typography.bodyMedium,
            )
        }
    }
}

private fun openMedia(context: Context, file: File) {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.provider", file)
    val mime = if (file.extension.lowercase() in setOf("mp3", "m4a", "opus")) "audio/*" else "video/*"
    val intent = Intent(Intent.ACTION_VIEW).apply {
        setDataAndType(uri, mime)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    runCatching { context.startActivity(intent) }
}

private fun shareMedia(context: Context, file: File) {
    val uri = FileProvider.getUriForFile(context, "${context.packageName}.provider", file)
    val intent = Intent(Intent.ACTION_SEND).apply {
        type = "*/*"
        putExtra(Intent.EXTRA_STREAM, uri)
        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    }
    runCatching { context.startActivity(Intent.createChooser(intent, "Compartir video")) }
}
