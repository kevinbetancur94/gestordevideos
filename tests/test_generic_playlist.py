"""Parser de playlists HLS: claves rotadas, IV, mapas, byteranges y URIs."""

import pytest

from core.contracts import EngineError, ErrorCode
from core.generic.playlist import (
    ByteRange,
    Key,
    MasterPlaylist,
    MediaPlaylist,
    iv_for,
    parse,
)

BASE = "https://cdn.test/a/b/list.m3u8?token=abc"

MEDIA = """#EXTM3U
#EXT-X-TARGETDURATION:6
#EXT-X-MEDIA-SEQUENCE:100
#EXT-X-KEY:METHOD=AES-128,URI="../keys/k1.bin",IV=0x000102030405060708090A0B0C0D0E0F
#EXT-X-MAP:URI="init.mp4",BYTERANGE="720@0"
#EXTINF:6.0,
seg1.m4s
#EXT-X-KEY:METHOD=AES-128,URI="https://other.test/k2.bin"
#EXTINF:5.5,
seg2.m4s
#EXT-X-DISCONTINUITY
#EXT-X-KEY:METHOD=NONE
#EXTINF:4,
/abs/seg3.m4s?x=1
#EXT-X-ENDLIST
"""


def media(text: str = MEDIA) -> MediaPlaylist:
    result = parse(text, BASE)
    assert isinstance(result, MediaPlaylist)
    return result


def test_sequence_endlist_and_relative_uris() -> None:
    playlist = media()
    assert [s.sequence for s in playlist.segments] == [100, 101, 102]
    assert playlist.endlist and playlist.target_duration == 6
    assert playlist.segments[0].uri == "https://cdn.test/a/b/seg1.m4s"
    assert playlist.segments[2].uri == "https://cdn.test/abs/seg3.m4s?x=1"
    assert playlist.duration == pytest.approx(15.5)


def test_keys_are_per_segment_and_rotate() -> None:
    first, second, third = media().segments
    assert first.key == Key("https://cdn.test/a/keys/k1.bin", bytes(range(16)))
    assert second.key == Key("https://other.test/k2.bin", None)
    assert third.key is None  # METHOD=NONE apaga el cifrado


def test_iv_defaults_to_the_sequence_number() -> None:
    key = Key("https://k", None)
    assert iv_for(key, 258) == (258).to_bytes(16, "big")
    assert iv_for(Key("https://k", b"\x01" * 16), 5) == b"\x01" * 16


def test_map_is_attached_with_its_byterange_and_discontinuity_is_kept() -> None:
    segments = media().segments
    assert segments[0].init and segments[0].init.uri.endswith("/init.mp4")
    assert segments[0].init.byterange == ByteRange(720, 0)
    assert segments[2].discontinuity and not segments[1].discontinuity


def test_byterange_continues_from_the_previous_one() -> None:
    text = """#EXTM3U
#EXT-X-TARGETDURATION:4
#EXTINF:4,
#EXT-X-BYTERANGE:1000@0
big.ts
#EXTINF:4,
#EXT-X-BYTERANGE:500
big.ts
#EXTINF:4,
#EXT-X-BYTERANGE:200@5000
other.ts
"""
    spans = [s.byterange for s in media(text).segments]
    assert spans == [ByteRange(1000, 0), ByteRange(500, 1000), ByteRange(200, 5000)]


def test_byterange_without_start_and_no_previous_is_rejected() -> None:
    text = "#EXTM3U\n#EXTINF:4,\n#EXT-X-BYTERANGE:10\na.ts\n"
    with pytest.raises(EngineError):
        parse(text, BASE)


def test_master_variants_and_renditions() -> None:
    text = """#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Español",LANGUAGE="es",DEFAULT=YES,URI="audio/es.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=800000,RESOLUTION=640x360,AUDIO="aud"
low/index.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=3000000,RESOLUTION=1920x1080,CODECS="avc1.64001f,mp4a.40.2"
high/index.m3u8
"""
    result = parse(text, BASE)
    assert isinstance(result, MasterPlaylist)
    assert [v.height for v in result.variants] == [360, 1080]
    assert result.variants[1].uri == "https://cdn.test/a/b/high/index.m3u8"
    assert result.variants[0].audio_group == "aud"
    assert result.renditions[0].uri == "https://cdn.test/a/b/audio/es.m3u8"
    assert result.renditions[0].default


def test_drm_and_unsupported_encryption_are_distinguished() -> None:
    drm = (
        '#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,URI="x",'
        'KEYFORMAT="com.apple.streamingkeydelivery"\n#EXTINF:1,\na.ts\n'
    )
    with pytest.raises(EngineError) as raised:
        parse(drm, BASE)
    assert raised.value.code is ErrorCode.DRM
    sample = '#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="x"\n#EXTINF:1,\na.ts\n'
    with pytest.raises(EngineError) as other:
        parse(sample, BASE)
    assert other.value.code is ErrorCode.UNSUPPORTED_URL


def test_not_a_playlist() -> None:
    with pytest.raises(EngineError):
        parse("<html>", BASE)
