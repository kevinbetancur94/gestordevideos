package com.gestordevideos.descargador.ui

import android.annotation.SuppressLint
import android.webkit.CookieManager
import android.webkit.WebChromeClient
import android.webkit.WebView
import android.webkit.WebViewClient
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Button
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties

enum class SocialSite(
    val label: String,
    val loginUrl: String,
    val cookieUrls: List<Pair<String, String>>,
) {
    X(
        label = "𝕏 X / Twitter",
        loginUrl = "https://x.com/i/flow/login",
        cookieUrls = listOf(
            "https://x.com" to ".x.com",
            "https://twitter.com" to ".twitter.com",
        ),
    ),
    INSTAGRAM(
        label = "📷 Instagram",
        loginUrl = "https://www.instagram.com/accounts/login/",
        cookieUrls = listOf(
            "https://www.instagram.com" to ".instagram.com",
        ),
    ),
    TIKTOK(
        label = "🎵 TikTok",
        loginUrl = "https://www.tiktok.com/login",
        cookieUrls = listOf(
            "https://www.tiktok.com" to ".tiktok.com",
        ),
    ),
    FACEBOOK(
        label = "📘 Facebook",
        loginUrl = "https://m.facebook.com/login/",
        cookieUrls = listOf(
            "https://www.facebook.com" to ".facebook.com",
            "https://m.facebook.com" to ".facebook.com",
        ),
    ),
}

private const val MOBILE_CHROME_UA =
    "Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"

@SuppressLint("SetJavaScriptEnabled")
@Composable
fun SocialLoginDialog(
    site: SocialSite,
    onDismiss: () -> Unit,
    onSaveCookies: (Map<String, String>) -> Unit,
) {
    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
    ) {
        Surface(
            modifier = Modifier.fillMaxSize(),
            color = MaterialTheme.colorScheme.background,
        ) {
            Column(modifier = Modifier.fillMaxSize()) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 12.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                    horizontalArrangement = Arrangement.SpaceBetween,
                ) {
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = onDismiss) {
                            Icon(Icons.Default.Close, contentDescription = "Cerrar")
                        }
                        Text(
                            text = site.label,
                            style = MaterialTheme.typography.titleMedium,
                            fontWeight = FontWeight.Bold,
                        )
                    }
                    Button(
                        onClick = {
                            val cm = CookieManager.getInstance()
                            cm.flush()
                            val collected = linkedMapOf<String, String>()
                            for ((url, domain) in site.cookieUrls) {
                                val raw = cm.getCookie(url)
                                if (!raw.isNullOrBlank()) {
                                    val prev = collected[domain]
                                    collected[domain] = if (prev.isNullOrBlank()) raw else "$prev; $raw"
                                }
                            }
                            if (site == SocialSite.X) {
                                val xRaw = collected[".x.com"]
                                if (!xRaw.isNullOrBlank() && collected[".twitter.com"].isNullOrBlank()) {
                                    collected[".twitter.com"] = xRaw
                                }
                            }
                            onSaveCookies(collected)
                        },
                    ) {
                        Text("Guardar cookies")
                    }
                }
                Text(
                    text = "Inicia sesión normalmente y luego pulsa «Guardar cookies» arriba.",
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                )
                AndroidView(
                    modifier = Modifier
                        .fillMaxWidth()
                        .weight(1f),
                    factory = { ctx ->
                        WebView(ctx).apply {
                            val cm = CookieManager.getInstance()
                            cm.setAcceptCookie(true)
                            cm.setAcceptThirdPartyCookies(this, true)
                            settings.javaScriptEnabled = true
                            settings.domStorageEnabled = true
                            settings.databaseEnabled = true
                            settings.userAgentString = MOBILE_CHROME_UA
                            webViewClient = WebViewClient()
                            webChromeClient = WebChromeClient()
                            loadUrl(site.loginUrl)
                        }
                    },
                )
            }
        }
    }
}
