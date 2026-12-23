"""Descargador HLS con segmentos reales: TS, fMP4, AES-128, audio aparte, reanudar."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from hls_fixtures import Assets, build, serve_encrypted, serve_fmp4, serve_plain
from pydantic import SecretStr
from webserver import Reply, Site

from core.contracts import DownloadSpec, EngineError, ErrorCode, Preset, RequestContext
from core.engine.download import DownloadCanceled
from core.generic.hls import HlsDownloader, IsLive, choose_audio, choose_variant
from core.generic.http import Fetcher
from core.generic.playlist import MasterPlaylist, parse
from core.postprocess.verify import probe


class Flag:
    def __init__(self) -> None:
        self.value = False

    def is_set(self) -> bool:
        return self.value


@pytest.fixture(scope="module")
def assets(tmp_path_factory: pytest.TempPathFactory) -> Assets:
    return build(tmp_path_factory.mktemp("hls"))


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def downloader(
    site: Site, folder: Path, spec: DownloadSpec | None = None, **kwargs: object
) -> tuple[HlsDownloader, Flag, list[str]]:
    context = RequestContext(
        referer="https://pagina.test/ver", user_agent="UA/1", cookie=SecretStr("a=1")
    )
    fetcher = Fetcher(context, site.base, allow_private=True, retries=2,
                      sleep=lambda s: None)  # fmt: skip
    cancel, notes = Flag(), list[str]()
    job = HlsDownloader(
        fetcher,
        spec or DownloadSpec(url=site.base + "/i.m3u8"),
        folder,
        cancel,
        lambda progress: None,
        note=notes.append,
        **kwargs,  # type: ignore[arg-type]
    )
    return job, cancel, notes


def check(path: Path, audio: bool = True) -> None:
    result = probe(path)
    assert result.duration_s == pytest.approx(6.0, rel=0.1)
    assert result.has_video
    assert result.has_audio is audio


def test_plain_ts_playlist_becomes_a_playable_mp4(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    serve_plain(site, assets)
    job, _, _ = downloader(site, tmp_path)
    [output] = job.run(site.base + "/i.m3u8")
    assert output.name == "media.mp4"
    check(output)


def test_fmp4_with_map_is_joined(site: Site, assets: Assets, tmp_path: Path) -> None:
    serve_fmp4(site, assets)
    job, _, _ = downloader(site, tmp_path)
    [output] = job.run(site.base + "/f.m3u8")
    check(output)
    assert len(site.hits("/init.mp4")) == 1


def test_aes128_with_rotated_keys_decrypts_every_segment(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    serve_encrypted(site, assets)
    job, _, _ = downloader(site, tmp_path)
    [output] = job.run(site.base + "/e.m3u8")
    check(output)
    for key in ("/k1.bin", "/k2.bin"):  # la clave lleva las mismas cabeceras
        assert site.hits(key)[0].headers["Referer"] == "https://pagina.test/ver"
        assert len(site.hits(key)) == 1


def test_master_with_separate_audio_is_muxed(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    for file in [*assets.root.glob("[va]*.ts"), *assets.root.glob("[va].m3u8")]:
        site.add("/" + file.name, file.read_bytes())
    site.add(
        "/m.m3u8",
        '#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="es",DEFAULT=YES,'
        'URI="a.m3u8"\n#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=64x48,AUDIO="aud"'
        "\nv.m3u8\n",
    )
    job, _, _ = downloader(site, tmp_path)
    [output] = job.run(site.base + "/m.m3u8")
    check(output)


def test_resume_downloads_only_the_missing_segments(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    serve_plain(site, assets)
    healthy = site.routes["/s2.ts"]
    site.add("/s2.ts", lambda r: Reply(403))
    job, _, _ = downloader(site, tmp_path)
    with pytest.raises(EngineError) as raised:
        job.run(site.base + "/i.m3u8")
    assert raised.value.code is ErrorCode.FORBIDDEN_REFERER
    site.add("/s2.ts", healthy)
    again, _, _ = downloader(site, tmp_path)
    [output] = again.run(site.base + "/i.m3u8")
    check(output)
    assert len(site.hits("/s0.ts")) == 1 and len(site.hits("/s1.ts")) == 1


def test_changed_playlist_reuses_what_still_matches_and_warns(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    serve_plain(site, assets)
    job, _, _ = downloader(site, tmp_path)
    job.run(site.base + "/i.m3u8")
    changed = assets.read("i.m3u8").decode() + "#EXT-X-NOTE:cambio\n"
    site.add("/i.m3u8", changed)
    again, _, notes = downloader(site, tmp_path)
    again.run(site.base + "/i.m3u8")
    assert any("cambió" in note for note in notes)
    assert len(site.hits("/s0.ts")) == 1  # se reutilizó


def test_cancel_stops_the_download(site: Site, assets: Assets, tmp_path: Path) -> None:
    serve_plain(site, assets)
    job, cancel, _ = downloader(site, tmp_path)
    cancel.value = True
    with pytest.raises(DownloadCanceled):
        job.run(site.base + "/i.m3u8")


def test_live_playlist_is_handed_to_the_recorder(site: Site, tmp_path: Path) -> None:
    site.add("/l.m3u8", "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXTINF:2,\nx.ts\n")
    job, _, _ = downloader(site, tmp_path)
    with pytest.raises(IsLive):
        job.run(site.base + "/l.m3u8")


def test_variant_choice_by_preset_and_audio_group() -> None:
    text = (
        '#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="x",DEFAULT=YES,URI="a.m3u8"\n'
        '#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=640x360,AUDIO="a"\nlow.m3u8\n'
        "#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1280x720\nmid.m3u8\n"
        "#EXT-X-STREAM-INF:BANDWIDTH=6000000,RESOLUTION=1920x1080\nhigh.m3u8\n"
    )
    master = parse(text, "https://c.test/m.m3u8")
    assert isinstance(master, MasterPlaylist)
    url = "https://c.test/x"

    def pick(**kw: object) -> str:
        return choose_variant(master, DownloadSpec(url=url, **kw)).uri.rsplit("/")[-1]

    assert pick() == "high.m3u8"
    assert pick(preset=Preset.P720) == "mid.m3u8"
    assert pick(preset=Preset.AUDIO) == "low.m3u8"
    assert pick(variant_id="v0") == "low.m3u8"
    assert choose_audio(master, master.variants[0]) is not None
    assert choose_audio(master, master.variants[1]) is None


def test_decrypt_rejects_empty_and_bad_pkcs7_padding() -> None:
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    from core.generic.pieces import decrypt

    key, iv = b"\x01" * 16, b"\x02" * 16
    with pytest.raises(EngineError) as empty_err:
        decrypt(b"", key, iv)
    assert empty_err.value.code is ErrorCode.INTEGRITY_FAILED
    bad_plain = b"0123456789abcd\x01\x02"  # relleno PKCS#7 inválido
    enc = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    cipher = enc.update(bad_plain) + enc.finalize()
    with pytest.raises(EngineError) as pad_err:
        decrypt(cipher, key, iv)
    assert pad_err.value.code is ErrorCode.INTEGRITY_FAILED
