"""Subtítulos de HLS y DASH: conversión, listado y descarga junto al video."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from hls_fixtures import Assets, build, ffmpeg
from pydantic import SecretStr
from webserver import Site

from core.api_schema import Settings
from core.contracts import DownloadSpec, RequestContext
from core.generic import subtitles
from core.generic.engine import GenericEngine
from core.generic.hls import HlsDownloader
from core.generic.http import Fetcher


class Flag:
    def is_set(self) -> bool:
        return False


VTT_A = (
    "WEBVTT\nX-TIMESTAMP-MAP=MPEGTS:900000,LOCAL:00:00:00.000\n\n"
    "00:00:00.000 --> 00:00:01.500\nHola\n\n00:00:01.500 --> 00:00:03.000\nMundo\n"
)
VTT_B = (
    "WEBVTT\n\n00:00:01.500 --> 00:00:03.000\nMundo\n\n"  # repetido en el borde
    "00:00:03.000 --> 00:00:04.000\nFin\n"
)
TTML = (
    '<?xml version="1.0"?><tt xmlns="http://www.w3.org/ns/ttml"><body><div>'
    '<p begin="00:00:01.000" end="00:00:02.500">Uno<br/>dos</p>'
    '<p begin="3.5s" dur="1s">Tres</p><p begin="x" end="y">roto</p>'
    "</div></body></tt>"
)


def test_ids_are_unique_and_safe_for_file_names() -> None:
    assert subtitles.assign_ids(["es", "English", "es", "pt/BR", ""]) == [
        "es",
        "english",
        "es-2",
        "pt-br",
        "sub",
    ]


def test_merge_vtt_has_one_header_and_no_repeated_cues() -> None:
    merged = subtitles.merge_vtt([VTT_A, VTT_B])
    assert merged.startswith("WEBVTT\n\n") and "X-TIMESTAMP-MAP" not in merged
    assert merged.count("Mundo") == 1
    assert [b.splitlines()[1] for b in merged.strip().split("\n\n")[1:]] == [
        "Hola",
        "Mundo",
        "Fin",
    ]


def test_ttml_becomes_vtt_and_bad_input_is_rejected() -> None:
    out = subtitles.to_vtt([TTML.encode()])
    assert "00:00:01.000 --> 00:00:02.500\nUno\ndos" in out
    assert "00:00:03.500 --> 00:00:04.500\nTres" in out and "roto" not in out
    with pytest.raises(ValueError):
        subtitles.to_vtt([b"no es un subtitulo"])
    with pytest.raises(ValueError, match="DTD"):
        subtitles.ttml_to_vtt('<!DOCTYPE x [<!ENTITY a "b">]><tt/>')
    with pytest.raises(ValueError):
        subtitles.to_vtt([b"<tt><unclosed>"])


@pytest.fixture(scope="module")
def assets(tmp_path_factory: pytest.TempPathFactory) -> Assets:
    return build(tmp_path_factory.mktemp("subs-hls"))


@pytest.fixture
def site() -> Iterator[Site]:
    server = Site().start()
    yield server
    server.stop()


def hls_site(site: Site, assets: Assets) -> None:
    for file in [*assets.root.glob("[va]*.ts"), *assets.root.glob("[va].m3u8")]:
        site.add("/" + file.name, file.read_bytes())
    site.add(
        "/m.m3u8",
        "#EXTM3U\n"
        '#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="es",DEFAULT=YES,URI="a.m3u8"\n'
        + "".join(
            f'#EXT-X-MEDIA:TYPE=SUBTITLES,GROUP-ID="sub",NAME="{name}",'
            f'LANGUAGE="{lang}",URI="{uri}"\n'
            for name, lang, uri in (
                ("Español", "es", "es.m3u8"),
                ("English", "en", "en.m3u8"),
                ("Roto", "xx", "roto.m3u8"),
            )
        )
        + "#EXT-X-STREAM-INF:BANDWIDTH=900000,RESOLUTION=64x48,"
        + 'AUDIO="aud",SUBTITLES="sub"\nv.m3u8\n',
    )
    for lang, parts in (("es", [VTT_A, VTT_B]), ("en", [VTT_B])):
        lines = "".join(f"#EXTINF:2.0,\n{lang}{n}.vtt\n" for n in range(len(parts)))
        site.add(
            f"/{lang}.m3u8",
            "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:0\n"
            f"{lines}#EXT-X-ENDLIST\n",
        )
        for n, body in enumerate(parts):
            site.add(f"/{lang}{n}.vtt", body)
    site.add(  # lista de la pista rota: su segmento no es WebVTT
        "/roto.m3u8",
        "#EXTM3U\n#EXT-X-TARGETDURATION:2\n#EXT-X-MEDIA-SEQUENCE:0\n"
        "#EXTINF:2.0,\nroto0.vtt\n#EXT-X-ENDLIST\n",
    )
    site.add("/roto0.vtt", "esto no es webvtt")


def test_hls_analysis_lists_subtitles(site: Site, assets: Assets) -> None:
    hls_site(site, assets)
    settings = Settings(download_dir="/tmp/x", allow_private_networks=True)
    info = GenericEngine(settings).analyze(site.base + "/m.m3u8", RequestContext())
    assert info.subtitles == ["es", "en", "xx"]


def hls_job(
    site: Site, folder: Path, ids: list[str]
) -> tuple[HlsDownloader, list[str]]:
    fetcher = Fetcher(
        RequestContext(user_agent="UA/1", cookie=SecretStr("a=1")),
        site.base,
        allow_private=True,
        retries=1,
        sleep=lambda s: None,
    )
    notes: list[str] = []
    spec = DownloadSpec(url=site.base + "/m.m3u8", subtitle_ids=ids)
    return HlsDownloader(
        fetcher, spec, folder, Flag(), lambda p: None, note=notes.append
    ), notes


def test_hls_downloads_requested_subtitles_and_skips_broken_ones(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    hls_site(site, assets)
    job, notes = hls_job(site, tmp_path, ["es", "xx"])
    video, *subs = job.run(site.base + "/m.m3u8")
    assert video.name == "media.mp4" and [s.name for s in subs] == ["media.es.vtt"]
    text = subs[0].read_text(encoding="utf-8")
    assert text.count("Mundo") == 1 and "Fin" in text
    assert any("xx" in n and "omitido" in n for n in notes)  # la rota avisa, no falla


def test_hls_without_requested_subtitles_returns_only_the_video(
    site: Site, assets: Assets, tmp_path: Path
) -> None:
    hls_site(site, assets)
    job, _ = hls_job(site, tmp_path, [])
    assert len(job.run(site.base + "/m.m3u8")) == 1


# --- DASH


@pytest.fixture(scope="module")
def dash(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = build(tmp_path_factory.mktemp("subs-dash-src")).root
    out = tmp_path_factory.mktemp("subs-dash")
    args = [
        "-i", str(root / "src.mp4"), "-c", "copy", "-f", "dash",
        "-seg_duration", "2", "-use_template", "1", "-use_timeline", "1",
        "-init_seg_name", "init-$RepresentationID$.m4s",
        "-media_seg_name", "chunk-$RepresentationID$-$Number%05d$.m4s",
        str(out / "out.mpd"),
    ]  # fmt: skip
    ffmpeg(*args)
    text = (out / "out.mpd").read_text()
    extra = (
        '<AdaptationSet contentType="text" lang="es" mimeType="text/vtt">'
        '<Representation id="t0" bandwidth="100">'
        "<BaseURL>es.vtt</BaseURL></Representation>"
        "</AdaptationSet>"
        '<AdaptationSet contentType="text" lang="en" mimeType="application/ttml+xml">'
        '<Representation id="t1" bandwidth="100">'
        "<BaseURL>en.xml</BaseURL></Representation>"
        "</AdaptationSet>"
    )
    (out / "out.mpd").write_text(text.replace("</Period>", extra + "</Period>"))
    (out / "es.vtt").write_text(VTT_A)
    (out / "en.xml").write_text(TTML)
    return out


@pytest.fixture
def dash_site(dash: Path) -> Iterator[Site]:
    server = Site().start()
    for file in dash.iterdir():
        server.add("/" + file.name, file.read_bytes())
    server.extra["/out.mpd"] = {"Content-Type": "application/dash+xml"}
    yield server
    server.stop()


def test_dash_lists_and_downloads_vtt_and_ttml(dash_site: Site, tmp_path: Path) -> None:
    settings = Settings(download_dir="/tmp/x", allow_private_networks=True)
    engine = GenericEngine(settings)
    info = engine.analyze(dash_site.base + "/out.mpd", RequestContext())
    assert info.subtitles == ["es", "en"]
    spec = DownloadSpec(url=dash_site.base + "/out.mpd", subtitle_ids=["es", "en"])
    video, *subs = engine.download(spec, tmp_path, lambda p: None, Flag())
    assert video.name == "media.mp4"
    assert sorted(s.name for s in subs) == ["media.en.vtt", "media.es.vtt"]
    by_name = {s.name: s.read_text(encoding="utf-8") for s in subs}
    assert "Hola" in by_name["media.es.vtt"] and "Uno\ndos" in by_name["media.en.vtt"]
