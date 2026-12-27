package com.gestordevideos.descargador.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

enum class Atmosphere(
    val key: String,
    val label: String,
    val bgBase: Color,
    val bgSurface: Color,
    val accent: Color,
    val onAccent: Color,
) {
    ROSA(
        "rosa", "Terciopelo (Rosa)",
        Color(0xFF0E0B12), Color(0xFF1A1423), Color(0xFFE85D8A), Color(0xFF140910)
    ),
    VINO(
        "vino", "Vino Nocturno",
        Color(0xFF12090D), Color(0xFF211118), Color(0xFFE05263), Color(0xFF16080B)
    ),
    INDIGO(
        "indigo", "Medianoche (Índigo)",
        Color(0xFF0A0D16), Color(0xFF131929), Color(0xFF7C8CFF), Color(0xFF080B14)
    ),
    AMBAR(
        "ambar", "Oro & Obsidiana",
        Color(0xFF0F0D0A), Color(0xFF1D1812), Color(0xFFE5A435), Color(0xFF140F06)
    ),
    ESMERALDA(
        "esmeralda", "Esmeralda Nocturna",
        Color(0xFF09110E), Color(0xFF12211B), Color(0xFF34C78A), Color(0xFF06140E)
    );

    companion object {
        fun fromKey(key: String?): Atmosphere = entries.firstOrNull { it.key == key } ?: ROSA
    }
}

@Composable
fun DescargadorTheme(
    atmosphere: Atmosphere,
    content: @Composable () -> Unit,
) {
    val colors = darkColorScheme(
        primary = atmosphere.accent,
        onPrimary = atmosphere.onAccent,
        background = atmosphere.bgBase,
        onBackground = Color(0xFFF3EFF7),
        surface = atmosphere.bgSurface,
        onSurface = Color(0xFFF3EFF7),
        surfaceVariant = atmosphere.bgSurface,
        onSurfaceVariant = Color(0xFFB5AEC0),
        error = Color(0xFFFF6B6B),
    )
    MaterialTheme(colorScheme = colors, content = content)
}
