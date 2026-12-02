"""Sniffer sin Qt: clasificación, caducidad y manifiestos (HLS, DASH, DRM)."""

from datetime import UTC, datetime, timedelta

import pytest

from core.sniffer.classify import Verdict, classify, dedupe_key
from core.sniffer.content import (
    looks_like_hls,
    looks_like_mpd,
    parse_hls,
    parse_mpd,
)
from core.sniffer.expiry import expiry_of, is_expired


@pytest.mark.parametrize(
    ("url", "resource", "verdict", "kind"),
    [
        ("https://cdn.test/a/master.m3u8", None, Verdict.CANDIDATE, "hls"),
        ("https://cdn.test/a/MASTER.M3U8?t=1", "xhr", Verdict.CANDIDATE, "hls"),
        ("https://cdn.test/a/manifest.mpd", "xhr", Verdict.CANDIDATE, "dash"),
        ("https://cdn.test/v/video.mp4", "media", Verdict.CANDIDATE, "mp4"),
        ("https://cdn.test/v/clip.webm", "media", Verdict.CANDIDATE, "webm"),
        ("https://cdn.test/v/seg-0012.ts", "media", Verdict.SEGMENT, None),
        ("https://cdn.test/v/chunk_5.m4s", "media", Verdict.SEGMENT, None),
        ("https://cdn.test/v/init.mp4", "media", Verdict.SEGMENT, None),
        ("https://cdn.test/v/segment-3.mp4", "media", Verdict.SEGMENT, None),
        ("https://cdn.test/v/000123.mp4", "media", Verdict.SEGMENT, None),
        ("https://cdn.test/v/frame_0001.mp4", "media", Verdict.SEGMENT, None),
        ("https://cdn.test/a/subs.vtt", "xhr", Verdict.IGNORE, None),
        ("https://cdn.test/a/logo.png", "image", Verdict.IGNORE, None),
        ("https://cdn.test/app.js", "script", Verdict.IGNORE, None),
        ("https://cdn.test/api/playlist?id=7", "xhr", Verdict.PROBE, None),
        ("https://cdn.test/get?type=m3u8&id=7", "fetch", Verdict.PROBE, None),
        ("https://cdn.test/api/playlist?id=7", "script", Verdict.IGNORE, None),
        ("https://cdn.test/api/users?id=7", "xhr", Verdict.IGNORE, None),
        ("blob:https://site.test/1234", None, Verdict.IGNORE, None),
        ("data:video/mp4;base64,AAAA", None, Verdict.IGNORE, None),
        ("ftp://cdn.test/a.m3u8", None, Verdict.IGNORE, None),
        ("https:///sin-host.m3u8", None, Verdict.IGNORE, None),
    ],
)
def test_classify(
    url: str, resource: str | None, verdict: Verdict, kind: str | None
) -> None:
    got = classify(url, resource)
    assert (got.verdict, got.kind) == (verdict, kind)


def test_dedupe_ignores_tokens_and_expiry_but_not_real_parameters() -> None:
    one = "https://CDN.test/a/master.m3u8?token=abc&exp=1790000000&id=7"
    two = "https://cdn.test/a/master.m3u8?id=7&exp=1790000999&token=zzz"
    other = "https://cdn.test/a/master.m3u8?id=8&token=abc"
    assert dedupe_key(one) == dedupe_key(two) != dedupe_key(other)
    assert dedupe_key("https://cdn.test/a.m3u8") == dedupe_key(
        "https://cdn.test/a.m3u8#x"
    )
    assert dedupe_key("http://cdn.test:8080/a.m3u8") != dedupe_key(
        "http://cdn.test/a.m3u8"
    )


def test_expiry_reads_epoch_seconds_milliseconds_and_aws_dates() -> None:
    seconds = expiry_of("https://c.test/a.m3u8?exp=1790000000")
    assert seconds == datetime.fromtimestamp(1790000000, UTC)
    assert expiry_of("https://c.test/a.m3u8?expires=1790000000000") == seconds
    assert expiry_of("https://c.test/a.m3u8?e=1790000000") == seconds
    aws = expiry_of("https://c.test/a?X-Amz-Date=20261202T100000Z&X-Amz-Expires=600")
    assert aws == datetime(2026, 12, 2, 10, 10, tzinfo=UTC)


@pytest.mark.parametrize(
    "url",
    [
        "https://c.test/a.m3u8",
        "https://c.test/a.m3u8?exp=soon",
        "https://c.test/a.m3u8?exp=12345",
        "https://c.test/a.m3u8?e=99999999999",
        "https://c.test/a?X-Amz-Date=ayer&X-Amz-Expires=600",
    ],
)
def test_expiry_ignores_what_is_not_a_timestamp(url: str) -> None:
    assert expiry_of(url) is None
    assert not is_expired(url)


def test_is_expired_compares_with_now() -> None:
    url = "https://c.test/a.m3u8?exp=1790000000"
    when = datetime.fromtimestamp(1790000000, UTC)
    assert is_expired(url, when + timedelta(seconds=1))
    assert not is_expired(url, when - timedelta(seconds=1))


MASTER = """#EXTM3U
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360
low.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2800000,RESOLUTION=1280x720,CODECS="avc1.4d401f,mp4a.40.2"
mid.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080
high.m3u8
#EXT-X-I-FRAME-STREAM-INF:BANDWIDTH=90000,URI="iframes.m3u8"
"""


def test_hls_master_reports_variants_best_bandwidth_and_height() -> None:
    manifest = parse_hls(MASTER)
    assert (manifest.kind, manifest.master, manifest.variants) == ("hls", True, 3)
    assert manifest.max_bandwidth == 5_000_000 and manifest.max_height == 1080
    assert not manifest.live and not manifest.drm


def media(*tags: str, end: bool = True) -> str:
    body = ["#EXTM3U", "#EXT-X-TARGETDURATION:6", *tags, "#EXTINF:6.0,", "seg1.ts"]
    return "\n".join(body + (["#EXT-X-ENDLIST"] if end else []))


def test_hls_media_playlist_is_live_only_without_endlist_or_vod() -> None:
    assert not parse_hls(media()).master and parse_hls(media()).variants == 1
    assert not parse_hls(media()).live
    assert parse_hls(media(end=False)).live
    assert not parse_hls(media("#EXT-X-PLAYLIST-TYPE:VOD", end=False)).live


def test_aes_128_with_a_normal_key_is_not_drm() -> None:
    plain = media('#EXT-X-KEY:METHOD=AES-128,URI="https://k.test/key.bin",IV=0x01')
    explicit = media('#EXT-X-KEY:METHOD=AES-128,URI="k.bin",KEYFORMAT="identity"')
    assert not parse_hls(plain).drm and not parse_hls(explicit).drm


@pytest.mark.parametrize(
    "tag",
    [
        '#EXT-X-KEY:METHOD=SAMPLE-AES,URI="skd://k",KEYFORMAT="com.apple.streamingkeydelivery"',
        '#EXT-X-SESSION-KEY:METHOD=SAMPLE-AES,URI="skd://k",KEYFORMAT="com.apple.streamingkeydelivery"',
        '#EXT-X-KEY:METHOD=SAMPLE-AES-CTR,URI="data:text/plain;base64,AA==",KEYFORMAT="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"',
    ],
)
def test_a_drm_keyformat_is_drm_even_in_a_session_key(tag: str) -> None:
    text = MASTER + tag if "SESSION" in tag else media(tag)
    manifest = parse_hls(text)
    assert manifest.drm and manifest.drm_reason


def test_keyformat_without_encryption_is_not_drm() -> None:
    assert not parse_hls(media('#EXT-X-KEY:METHOD=NONE,KEYFORMAT="algo"')).drm


def test_hls_tolerates_bom_and_rejects_other_text() -> None:
    assert looks_like_hls("\ufeff\n#EXTM3U\n#EXTINF:1,\na.ts")
    assert not looks_like_hls("<html>no soy una lista</html>")
    with pytest.raises(ValueError, match="EXTM3U"):
        parse_hls("<html></html>")


def mpd(inner: str, extra: str = "") -> str:
    return (
        '<?xml version="1.0"?>'
        f'<MPD xmlns="urn:mpeg:dash:schema:mpd:2011" {extra}>'
        f"<Period>{inner}</Period></MPD>"
    )


VIDEO = (
    '<AdaptationSet contentType="video" mimeType="video/mp4">'
    '<Representation id="a" bandwidth="1000000" height="480"/>'
    '<Representation id="b" bandwidth="4000000" height="1080"/></AdaptationSet>'
    '<AdaptationSet contentType="audio">'
    '<Representation id="c" bandwidth="128000"/></AdaptationSet>'
)


def test_dash_counts_only_video_representations() -> None:
    manifest = parse_mpd(mpd(VIDEO))
    assert (manifest.kind, manifest.master, manifest.variants) == ("dash", True, 2)
    assert manifest.max_bandwidth == 4_000_000 and manifest.max_height == 1080
    assert not manifest.live and not manifest.drm


def test_dash_dynamic_is_live() -> None:
    assert parse_mpd(mpd(VIDEO, 'type="dynamic"')).live


@pytest.mark.parametrize(
    ("scheme", "name"),
    [
        ("urn:uuid:EDEF8BA9-79D6-4ACE-A3C8-27DCD51D21ED", "Widevine"),
        ("urn:uuid:9a04f079-9840-4286-ab92-e65be0885f95", "PlayReady"),
        ("urn:mpeg:dash:mp4protection:2011", "cenc"),
    ],
)
def test_dash_content_protection_is_drm(scheme: str, name: str) -> None:
    protected = (
        f'<AdaptationSet><ContentProtection schemeIdUri="{scheme}"/>'
        '<Representation id="a" bandwidth="1" height="720"/></AdaptationSet>'
    )
    manifest = parse_mpd(mpd(protected))
    assert manifest.drm and manifest.drm_reason == name


def test_dash_rejects_dtd_oversize_and_broken_xml() -> None:
    assert looks_like_mpd('<?xml version="1.0"?><MPD type="static"/>')
    assert not looks_like_mpd("#EXTM3U")
    with pytest.raises(ValueError, match="DTD"):
        parse_mpd('<!DOCTYPE x [<!ENTITY a "b">]><MPD/>')
    with pytest.raises(ValueError, match="grande"):
        parse_mpd("<MPD>" + "x" * 2_100_000 + "</MPD>")
    with pytest.raises(ValueError, match="ilegible"):
        parse_mpd("<MPD><Period></MPD>")
    with pytest.raises(ValueError, match="MPD"):
        parse_mpd("<html/>")
