package com.gestordevideos.descargador.ui

import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Download
import androidx.compose.material.icons.filled.OpenInBrowser
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import coil.compose.AsyncImage
import coil.request.ImageRequest
import com.gestordevideos.descargador.engine.Category
import com.gestordevideos.descargador.engine.DownloadManager
import com.gestordevideos.descargador.engine.QualityPreset
import com.gestordevideos.descargador.engine.RecoSync
import com.gestordevideos.descargador.engine.SourceSearcher
import com.gestordevideos.descargador.engine.SyncedReco
import com.gestordevideos.descargador.engine.VideoResult
import com.gestordevideos.descargador.model.DefaultSources
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@OptIn(ExperimentalLayoutApi::class)
@Composable
fun ForYouScreen(
    manager: DownloadManager,
    adultConfirmed: Boolean,
    syncDir: String,
    deviceName: String,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var query by remember { mutableStateOf("") }
    var adultMode by remember { mutableStateOf(false) }
    var selectedSource by remember { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }
    var statusLine by remember { mutableStateOf("Elige una categoría o busca lo que quieras.") }
    var results by remember { mutableStateOf<List<VideoResult>>(emptyList()) }
    var activeCategory by remember { mutableStateOf<Category?>(null) }
    var seenUrls by remember { mutableStateOf<Set<String>>(emptySet()) }

    var recos by remember { mutableStateOf<List<SyncedReco>>(emptyList()) }
    var recosRevealed by remember { mutableStateOf(false) }

    LaunchedEffect(syncDir, deviceName) {
        recos = withContext(Dispatchers.IO) {
            RecoSync.readForMe(context, syncDir, deviceName)
        }
    }

    if (!adultConfirmed && adultMode) {
        adultMode = false
    }

    fun runSearch(text: String, adult: Boolean, source: String? = selectedSource) {
        val clean = text.trim()
        if (clean.isBlank()) return
        activeCategory = null
        seenUrls = emptySet()
        busy = true
        statusLine = "Buscando «$clean»…"
        scope.launch {
            val found = SourceSearcher.search(
                clean,
                adult = adult && adultConfirmed,
                onlySource = source,
            )
            results = found
            busy = false
            statusLine = if (found.isEmpty()) "Sin resultados para «$clean»." else "${found.size} videos encontrados"
        }
    }

    fun runCategory(cat: Category, exclude: Set<String> = emptySet()) {
        activeCategory = cat
        val nextAdult = cat.isAdult && adultConfirmed
        if (adultMode != nextAdult) {
            adultMode = nextAdult
            selectedSource = null
        }
        busy = true
        statusLine = "Buscando ${cat.label}…"
        scope.launch {
            val found = SourceSearcher.searchCategory(cat, excludeUrls = exclude)
            results = found
            seenUrls = (exclude.toList() + found.map { it.url }).takeLast(60).toSet()
            busy = false
            statusLine = if (found.isEmpty()) "Sin más resultados en ${cat.label}." else "${cat.icon} ${cat.label} · ${found.size} videos"
        }
    }

    LazyColumn(
        modifier = Modifier
            .fillMaxSize()
            .padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text(
                text = "Para ti",
                style = MaterialTheme.typography.headlineSmall,
                fontWeight = FontWeight.Bold,
            )
        }

        if (recos.isNotEmpty()) {
            item {
                Card(
                    modifier = Modifier.fillMaxWidth(),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
                    border = BorderStroke(1.5.dp, MaterialTheme.colorScheme.primary),
                ) {
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(14.dp),
                        verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = if (adultConfirmed) "🔥 SELECCIÓN VIP · SOLO PARA TI" else "✨ SELECCIÓN PARA TI",
                                style = MaterialTheme.typography.labelMedium,
                                fontWeight = FontWeight.Bold,
                                color = MaterialTheme.colorScheme.primary,
                            )
                            Text(
                                text = if (recosRevealed) {
                                    "${recos.size} recomendación(es) destapada(s)"
                                } else {
                                    "Tienes ${recos.size} video(s) esperando… ¿los destapas?"
                                },
                                style = MaterialTheme.typography.bodyMedium,
                            )
                        }
                        Spacer(Modifier.width(8.dp))
                        Button(onClick = {
                            recosRevealed = !recosRevealed
                            if (recosRevealed) {
                                scope.launch(Dispatchers.IO) {
                                    recos.forEach {
                                        RecoSync.recordStatus(syncDir, deviceName, it.url, "revealed")
                                    }
                                }
                            }
                        }) {
                            Text(if (recosRevealed) "Tapar" else "🔥 Destápame")
                        }
                    }
                }
            }
        }

        if (recosRevealed && recos.isNotEmpty()) {
            items(recos, key = { "reco:${it.id}" }) { reco ->
                val isHot = adultConfirmed && RecoSync.looksAdult(reco.url)
                VideoCard(
                    title = reco.title,
                    subtitle = reco.note?.ifBlank { null } ?: reco.site.ifBlank { "Recomendado" },
                    thumbUrl = reco.thumbUrl,
                    badge = if (isHot) "🔥 Hot · Para ti" else "✨ Para ti",
                    highlighted = true,
                    onDownload = {
                        manager.enqueue(reco.url, QualityPreset.BEST)
                        Toast.makeText(context, "Descargando…", Toast.LENGTH_SHORT).show()
                        scope.launch(Dispatchers.IO) {
                            RecoSync.recordStatus(syncDir, deviceName, reco.url, "downloaded")
                        }
                    },
                    onWatch = {
                        runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(reco.url))) }
                        scope.launch(Dispatchers.IO) {
                            RecoSync.recordStatus(syncDir, deviceName, reco.url, "opened")
                        }
                    },
                    onDismiss = {
                        recos = recos.filterNot { it.id == reco.id }
                        scope.launch(Dispatchers.IO) {
                            RecoSync.dismissLocally(context, syncDir, deviceName, reco.url)
                        }
                    },
                )
            }
        }

        item {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                singleLine = true,
                label = {
                    Text(if (adultMode) "Buscar en sitios +18…" else "Buscar en YouTube y generales…")
                },
                trailingIcon = {
                    IconButton(
                        onClick = { runSearch(query, adultMode) },
                        enabled = !busy && query.isNotBlank(),
                    ) {
                        Icon(Icons.Default.Search, contentDescription = "Buscar")
                    }
                },
            )
        }

        if (adultConfirmed) {
            item {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    FilterChip(
                        selected = !adultMode,
                        onClick = {
                            adultMode = false
                            selectedSource = null
                        },
                        label = { Text("🌐 General") },
                    )
                    FilterChip(
                        selected = adultMode,
                        onClick = {
                            adultMode = true
                            selectedSource = null
                        },
                        label = { Text("🔞 Sitios +18") },
                    )
                }
            }
        }

        item {
            val sourceOptions: List<Pair<String?, String>> = if (adultMode && adultConfirmed) {
                listOf(null to "Todos (+18)") + DefaultSources.ADULT_SOURCES.map { it.name to it.name }
            } else {
                listOf(null to "Todos", "youtube" to "YouTube") +
                    DefaultSources.GENERAL_SOURCES.map { it.name to it.name }
            }
            LazyRow(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                items(sourceOptions, key = { it.first ?: "all:$adultMode" }) { (key, label) ->
                    FilterChip(
                        selected = selectedSource == key,
                        onClick = { selectedSource = key },
                        label = { Text(label) },
                    )
                }
            }
        }

        item {
            val visibleCats = SourceSearcher.CATEGORIES.filter { !it.isAdult || adultConfirmed }
            FlowRow(
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalArrangement = Arrangement.spacedBy(6.dp),
            ) {
                visibleCats.forEach { cat ->
                    FilterChip(
                        selected = activeCategory?.key == cat.key,
                        onClick = { runCategory(cat) },
                        enabled = !busy,
                        label = { Text("${cat.icon} ${cat.label}") },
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
                Text(
                    text = statusLine,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.weight(1f),
                )
                if (busy) {
                    CircularProgressIndicator(modifier = Modifier.height(20.dp).width(20.dp), strokeWidth = 2.dp)
                } else if (activeCategory != null) {
                    OutlinedButton(onClick = { activeCategory?.let { runCategory(it, seenUrls) } }) {
                        Icon(Icons.Default.Refresh, contentDescription = null)
                        Spacer(Modifier.width(4.dp))
                        Text("Otra ronda")
                    }
                }
            }
        }

        items(results, key = { it.url }) { item ->
            val sub = listOf(item.site, item.duration).filter { it.isNotBlank() }.joinToString(" · ")
            VideoCard(
                title = item.title,
                subtitle = sub,
                thumbUrl = item.thumbUrl,
                badge = if (item.duration.isNotBlank()) item.duration else null,
                highlighted = false,
                onDownload = {
                    manager.enqueue(item.url, QualityPreset.BEST)
                    Toast.makeText(context, "Añadido a Descargas", Toast.LENGTH_SHORT).show()
                },
                onWatch = {
                    runCatching { context.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(item.url))) }
                },
                onDismiss = null,
            )
        }
    }
}

@Composable
private fun VideoCard(
    title: String,
    subtitle: String,
    thumbUrl: String?,
    badge: String?,
    highlighted: Boolean,
    onDownload: () -> Unit,
    onWatch: () -> Unit,
    onDismiss: (() -> Unit)?,
) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface),
        border = if (highlighted) BorderStroke(1.5.dp, MaterialTheme.colorScheme.primary) else null,
    ) {
        Column(modifier = Modifier.padding(12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(
                modifier = Modifier
                    .fillMaxWidth()
                    .aspectRatio(16f / 9f)
                    .clip(RoundedCornerShape(10.dp))
                    .background(Color(0xFF121016)),
            ) {
                if (!thumbUrl.isNullOrBlank()) {
                    val context = LocalContext.current
                    val req = remember(thumbUrl) {
                        val origin = runCatching {
                            val u = Uri.parse(thumbUrl)
                            "${u.scheme}://${u.host}/"
                        }.getOrNull()
                        ImageRequest.Builder(context)
                            .data(thumbUrl)
                            .addHeader(
                                "User-Agent",
                                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
                            )
                            .addHeader("Accept", "image/jpeg,image/png,image/webp;q=0.9,*/*;q=0.5")
                            .apply { if (origin != null) addHeader("Referer", origin) }
                            .crossfade(true)
                            .build()
                    }
                    AsyncImage(
                        model = req,
                        contentDescription = title,
                        contentScale = ContentScale.Crop,
                        modifier = Modifier.fillMaxSize(),
                    )
                }
                if (!badge.isNullOrBlank()) {
                    Text(
                        text = badge,
                        style = MaterialTheme.typography.labelSmall,
                        fontWeight = FontWeight.Bold,
                        color = if (highlighted) MaterialTheme.colorScheme.onPrimary else Color.White,
                        modifier = Modifier
                            .align(if (highlighted) Alignment.TopStart else Alignment.BottomEnd)
                            .padding(8.dp)
                            .clip(RoundedCornerShape(6.dp))
                            .background(
                                if (highlighted) MaterialTheme.colorScheme.primary else Color(0xCC000000)
                            )
                            .padding(horizontal = 8.dp, vertical = 3.dp),
                    )
                }
            }
            Text(
                text = title,
                style = MaterialTheme.typography.titleSmall,
                fontWeight = FontWeight.SemiBold,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
            if (subtitle.isNotBlank()) {
                Text(
                    text = subtitle,
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    maxLines = 2,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = onDownload, modifier = Modifier.weight(1f)) {
                    Icon(Icons.Default.Download, contentDescription = null)
                    Spacer(Modifier.width(4.dp))
                    Text("Descargar")
                }
                OutlinedButton(onClick = onWatch) {
                    Icon(Icons.Default.OpenInBrowser, contentDescription = null)
                    Spacer(Modifier.width(4.dp))
                    Text("Ver")
                }
                if (onDismiss != null) {
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Default.Close, contentDescription = "Quitar")
                    }
                }
            }
        }
    }
}
