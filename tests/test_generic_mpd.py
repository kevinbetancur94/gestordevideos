"""Plan de descarga de MPD: plantillas, líneas de tiempo, BaseURL y periodos."""

# ruff: noqa: E501  (los MPD de prueba son literales XML largos)

import pytest

from core.contracts import EngineError, ErrorCode
from core.generic.mpd import Selection, plan_mpd
from core.generic.mpd_text import MpdError, expand, parse_duration

URL = "https://cdn.test/vod/show/manifest.mpd"
NS = 'xmlns="urn:mpeg:dash:schema:mpd:2011"'


def mpd(body: str, attrs: str = 'mediaPresentationDuration="PT20S"') -> str:
    return f'<?xml version="1.0"?><MPD {NS} {attrs}>{body}</MPD>'


def one_period(inner: str, extra: str = "") -> str:
    return mpd(f"<Period {extra}>{inner}</Period>")


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("PT30S", 30.0),
        ("PT1H2M3.5S", 3723.5),
        ("PT5M", 300.0),
        ("P1DT2H", 93600.0),
        ("PT0S", 0.0),
        ("", None),
        (None, None),
        ("30 segundos", None),
    ],
)
def test_durations(text: str | None, seconds: float | None) -> None:
    assert parse_duration(text) == seconds


def test_templates_expand_every_identifier_padding_and_dollar_escape() -> None:
    values: dict[str, int | str] = {
        "RepresentationID": "v1",
        "Number": 7,
        "Bandwidth": 900,
        "Time": 120,
    }
    assert (
        expand("$RepresentationID$/seg-$Number%05d$.m4s", **values)
        == "v1/seg-00007.m4s"
    )
    assert expand("t$Time$-b$Bandwidth$", **values) == "t120-b900"
    assert expand("precio$$5", **values) == "precio$5"
    with pytest.raises(MpdError, match="Time"):
        expand("x-$Time$", Number=1)


def test_template_with_fixed_duration_counts_segments_and_shortens_the_last() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1000" duration="6000" '
        'startNumber="3" initialization="$RepresentationID$/init.mp4" '
        'media="$RepresentationID$/seg-$Number%03d$.m4s"/>'
        '<Representation id="v1" bandwidth="900000" height="720" codecs="avc1.4d401f"/></AdaptationSet>'
    )
    plan = plan_mpd(one_period(video), URL)
    track = plan.periods[0].video
    assert track is not None and track.init is not None
    assert track.init.url == "https://cdn.test/vod/show/v1/init.mp4"
    assert [s.url.rsplit("/", 1)[1] for s in track.segments] == [
        "seg-003.m4s", "seg-004.m4s", "seg-005.m4s", "seg-006.m4s",
    ]  # fmt: skip
    assert [s.duration for s in track.segments] == [6.0, 6.0, 6.0, 2.0]
    assert sum(s.duration for s in track.segments) == 20.0


def test_timeline_with_time_numbers_repeats_and_open_repeat() -> None:
    audio = (
        '<AdaptationSet contentType="audio" lang="es"><SegmentTemplate timescale="48000" '
        'media="a-$Time$.m4s" initialization="a-init.mp4"><SegmentTimeline>'
        '<S t="0" d="96000" r="1"/><S d="48000"/><S d="96000" r="-1"/></SegmentTimeline>'
        '</SegmentTemplate><Representation id="a1" bandwidth="128000" codecs="mp4a.40.2"/>'
        "</AdaptationSet>"
    )
    track = plan_mpd(one_period(audio), URL).periods[0].audio
    assert track is not None
    times = [int(s.url.split("a-")[1].split(".")[0]) for s in track.segments]
    assert times[:4] == [0, 96000, 192000, 240000]
    assert [s.duration for s in track.segments[:3]] == [2.0, 2.0, 1.0]
    # r=-1 repite hasta el final del periodo: el último segmento puede pasarse (21 s de 20 s).
    assert sum(s.duration for s in track.segments) == pytest.approx(21.0)


def test_timeline_with_number_template() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" media="s$Number$.m4s">'
        '<SegmentTimeline><S t="0" d="4" r="2"/></SegmentTimeline></SegmentTemplate>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    track = plan_mpd(one_period(video), URL).periods[0].video
    assert track is not None
    assert [s.url.rsplit("/", 1)[1] for s in track.segments] == [
        "s1.m4s",
        "s2.m4s",
        "s3.m4s",
    ]


def test_a_representation_level_template_overrides_the_adaptation_set() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" duration="10" '
        'media="aqui-$Number$.m4s"/><Representation id="v" bandwidth="1" height="480">'
        '<SegmentTemplate media="alla-$Number$.m4s"/></Representation></AdaptationSet>'
    )
    track = plan_mpd(one_period(video), URL).periods[0].video
    assert track is not None
    assert [s.url.rsplit("/", 1)[1] for s in track.segments] == [
        "alla-1.m4s",
        "alla-2.m4s",
    ]


def test_base_urls_nest_from_mpd_to_representation_and_absolute_ones_replace() -> None:
    def rep(base: str) -> str:
        return (
            '<AdaptationSet contentType="video"><BaseURL>set/</BaseURL>'
            f'<Representation id="v" bandwidth="1" height="480"><BaseURL>{base}</BaseURL>'
            "</Representation></AdaptationSet>"
        )

    xml = mpd(
        f"<BaseURL>raiz/</BaseURL><Period><BaseURL>per/</BaseURL>{rep('r/video.mp4')}</Period>"
    )
    track = plan_mpd(xml, URL).periods[0].video
    assert track is not None
    assert track.segments[0].url == "https://cdn.test/vod/show/raiz/per/set/r/video.mp4"
    absolute = plan_mpd(
        mpd(f"<Period>{rep('https://otro.test/x/video.mp4')}</Period>"), URL
    )
    assert absolute.periods[0].video is not None
    assert absolute.periods[0].video.segments[0].url == "https://otro.test/x/video.mp4"


def test_segment_base_is_one_file() -> None:
    video = (
        '<AdaptationSet contentType="video"><Representation id="v" bandwidth="1" height="480">'
        '<BaseURL>todo.mp4</BaseURL><SegmentBase indexRange="800-1500">'
        '<Initialization range="0-799"/></SegmentBase></Representation></AdaptationSet>'
    )
    track = plan_mpd(one_period(video), URL).periods[0].video
    assert track is not None and track.init is None and len(track.segments) == 1
    assert track.segments[0].url == "https://cdn.test/vod/show/todo.mp4"


def test_segment_list_keeps_media_ranges_and_init_range() -> None:
    video = (
        '<AdaptationSet contentType="video"><Representation id="v" bandwidth="1" height="480">'
        '<BaseURL>file.mp4</BaseURL><SegmentList timescale="1" duration="5">'
        '<Initialization sourceURL="file.mp4" range="0-99"/>'
        '<SegmentURL media="file.mp4" mediaRange="100-499"/>'
        '<SegmentURL media="file.mp4" mediaRange="500-899"/></SegmentList>'
        "</Representation></AdaptationSet>"
    )
    track = plan_mpd(one_period(video), URL).periods[0].video
    assert track is not None and track.init is not None
    assert track.init.byte_range == (0, 99)
    assert [s.byte_range for s in track.segments] == [(100, 499), (500, 899)]
    assert track.segments[0].duration == 5.0


def sets() -> str:
    def video(id: str, height: int, bandwidth: int) -> str:
        return f'<Representation id="{id}" bandwidth="{bandwidth}" height="{height}" codecs="avc1.64"/>'

    return (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" duration="10" media="$RepresentationID$-$Number$.m4s"/>'
        + video("v360", 360, 500_000)
        + video("v720", 720, 2_500_000)
        + video("v1080", 1080, 5_000_000)
        + "</AdaptationSet>"
        '<AdaptationSet contentType="audio" lang="en"><SegmentTemplate timescale="1" duration="10" media="$RepresentationID$-$Number$.m4s"/>'
        '<Representation id="en-lo" bandwidth="64000" codecs="mp4a.40.2"/>'
        '<Representation id="en-hi" bandwidth="192000" codecs="mp4a.40.2"/></AdaptationSet>'
        '<AdaptationSet contentType="audio" lang="es"><SegmentTemplate timescale="1" duration="10" media="$RepresentationID$-$Number$.m4s"/>'
        '<Representation id="es" bandwidth="96000" codecs="mp4a.40.2"/></AdaptationSet>'
        '<AdaptationSet contentType="text" lang="es"><Representation id="sub-es" bandwidth="1">'
        "<BaseURL>sub.vtt</BaseURL></Representation></AdaptationSet>"
    )


def test_video_and_audio_are_separate_tracks_and_the_best_is_chosen() -> None:
    period = plan_mpd(one_period(sets()), URL).periods[0]
    assert period.video is not None and period.video.id == "v1080"
    assert period.audio is not None and period.audio.id == "en-hi"
    assert [t.id for t in period.text] == ["sub-es"] and period.text[0].language == "es"


def test_selection_by_height_and_audio_language() -> None:
    chosen = plan_mpd(
        one_period(sets()), URL, Selection(max_height=720, audio_language="ES")
    )
    period = chosen.periods[0]
    assert period.video is not None and period.video.id == "v720"
    assert period.audio is not None and period.audio.id == "es"
    tiny = plan_mpd(one_period(sets()), URL, Selection(max_height=100))
    assert tiny.periods[0].video is not None and tiny.periods[0].video.id == "v360"
    missing = plan_mpd(one_period(sets()), URL, Selection(audio_language="fr"))
    assert (
        missing.periods[0].audio is not None and missing.periods[0].audio.id == "en-hi"
    )


def test_several_periods_are_kept_in_order_with_inferred_spans() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" duration="5" media="$Number$.m4s"/>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    xml = mpd(
        f'<Period id="a" duration="PT10S">{video}</Period>'
        f'<Period id="b">{video}</Period>',
        'mediaPresentationDuration="PT25S"',
    )
    plan = plan_mpd(xml, URL)
    assert [(p.start, p.duration) for p in plan.periods] == [(0.0, 10.0), (10.0, 15.0)]
    assert [len(p.video.segments) for p in plan.periods if p.video] == [2, 3]
    assert plan.duration == 25.0 and not plan.live


def test_dynamic_is_flagged_live() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" media="$Time$.m4s">'
        '<SegmentTimeline><S t="100" d="4" r="1"/></SegmentTimeline></SegmentTemplate>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    plan = plan_mpd(mpd(f"<Period>{video}</Period>", 'type="dynamic"'), URL)
    assert plan.live and plan.periods[0].video is not None
    assert len(plan.periods[0].video.segments) == 2


def test_the_query_of_the_mpd_is_not_inherited_by_relative_segments() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" duration="10" media="s$Number$.m4s"/>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    plan = plan_mpd(one_period(video), URL + "?token=abc&exp=1790000000")
    track = plan.periods[0].video
    assert track is not None and "token" not in track.segments[0].url


def test_drm_is_rejected_before_planning() -> None:
    protected = (
        '<AdaptationSet contentType="video"><ContentProtection schemeIdUri="urn:uuid:edef8ba9-79d6-4ace-a3c8-27dcd51d21ed"/>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    with pytest.raises(EngineError) as caught:
        plan_mpd(one_period(protected), URL)
    assert caught.value.code is ErrorCode.DRM


@pytest.mark.parametrize(
    ("xml", "message"),
    [
        ('<!DOCTYPE x [<!ENTITY a "b">]><MPD/>', "DTD"),
        ("<MPD><Period></MPD>", "ilegible"),
        ("<html/>", "no es MPD"),
        (mpd(""), "Period"),
    ],
)
def test_unusable_manifests_raise_mpd_error(xml: str, message: str) -> None:
    with pytest.raises(MpdError, match=message):
        plan_mpd(xml, URL)


def test_an_oversized_mpd_is_rejected() -> None:
    # Se arma aquí y no como parámetro: pytest pone el id del caso en una variable de
    # entorno, y en Windows no puede pasar de 32767 caracteres (falló ahí con 2 MB).
    with pytest.raises(MpdError, match="grande"):
        plan_mpd("<MPD>" + "x" * 2_100_000 + "</MPD>", URL)


def test_a_template_without_timeline_or_known_duration_is_an_error() -> None:
    video = (
        '<AdaptationSet contentType="video"><SegmentTemplate timescale="1" duration="10" media="s$Number$.m4s"/>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    with pytest.raises(MpdError, match="duración"):
        plan_mpd(mpd(f"<Period>{video}</Period>", ""), URL)
    bad = (
        '<AdaptationSet contentType="video"><SegmentTemplate initialization="i.mp4"/>'
        '<Representation id="v" bandwidth="1" height="480"/></AdaptationSet>'
    )
    with pytest.raises(MpdError, match="media"):
        plan_mpd(one_period(bad), URL)
