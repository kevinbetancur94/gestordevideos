package com.gestordevideos.descargador.model

data class MediaSource(
    val name: String,
    val template: String,
    val adult: Boolean = false,
    val social: Boolean = false,
    val enabled: Boolean = true,
)

object DefaultSources {
    val SOCIAL_PLATFORMS: List<MediaSource> = listOf(
        MediaSource("YouTube", "https://www.youtube.com/results?search_query={q}", social = true),
        MediaSource("TikTok", "https://www.tiktok.com/search?q={q}", social = true),
        MediaSource("Instagram", "https://www.instagram.com/", social = true),
        MediaSource("Facebook", "https://www.facebook.com/watch/search/?q={q}", social = true),
        MediaSource("X (Twitter)", "https://x.com/search?q={q}&f=video", social = true),
        MediaSource("Reddit", "https://www.reddit.com/search/?q={q}", social = true),
        MediaSource("Threads", "https://www.threads.net/", social = true),
        MediaSource("Pinterest", "https://www.pinterest.com/search/videos/?q={q}", social = true),
        MediaSource("Twitch", "https://www.twitch.tv/search?term={q}", social = true),
    )

    val GENERAL_SOURCES: List<MediaSource> = listOf(
        MediaSource("MyAnimeList", "https://myanimelist.net/anime.php?q={q}"),
        MediaSource("Bilibili", "https://www.bilibili.tv/en/search-result?q={q}"),
    )

    val ADULT_SOURCES: List<MediaSource> = listOf(
        MediaSource("XVideos", "https://www.xvideos.com/?k={q}", adult = true),
        MediaSource("XNXX", "https://www.xnxx.com/search/{q}", adult = true),
        MediaSource("Pornhub", "https://www.pornhub.com/video/search?search={q}", adult = true),
        MediaSource("Eporner", "https://www.eporner.com/search/{q}/", adult = true),
        MediaSource("YouPorn", "https://www.youporn.com/search/?query={q}", adult = true),
        MediaSource("TNAFlix", "https://www.tnaflix.com/search.php?what={q}", adult = true),
        MediaSource("Nuvid", "https://www.nuvid.com/search/videos/{q}", adult = true),
        MediaSource("PornTrex", "https://www.porntrex.com/search/{q}/", adult = true),
        MediaSource("FPO", "https://www.fpo.xxx/search/{q}/", adult = true),
        MediaSource("PornOne", "https://pornone.com/search?q={q}", adult = true),
        MediaSource("4Tube", "https://www.4tube.com/search?q={q}", adult = true),
        MediaSource("FamilyPornTV", "https://familyporn.tv/search/{q}/", adult = true),
        MediaSource("TabooDude", "https://taboodude.com/?s={q}", adult = true),
    )

    val ALL: List<MediaSource> = SOCIAL_PLATFORMS + GENERAL_SOURCES + ADULT_SOURCES
}
