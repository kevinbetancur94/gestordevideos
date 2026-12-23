"""Segmentos HLS reales hechos con ffmpeg y servidos por `webserver.Site`."""

import subprocess
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from webserver import Site


def ffmpeg(*args: str, cwd: Path | None = None) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *args], check=True, cwd=cwd)


@dataclass
class Assets:
    """Carpeta con el origen y los HLS generados."""

    root: Path

    def read(self, name: str) -> bytes:
        return (self.root / name).read_bytes()

    def lines(self, name: str) -> list[str]:
        return (self.root / name).read_text().splitlines()


def build(root: Path) -> Assets:
    """Origen de 6 s (video h264 + audio aac) y sus variantes HLS."""
    root.mkdir(parents=True, exist_ok=True)
    src = root / "src.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc=size=64x48:duration=6:rate=10",
           "-f", "lavfi", "-i", "sine=duration=6",
           "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
           "-g", "20", "-c:a", "aac",
           "-shortest", str(src))  # fmt: skip

    def make(
        name: str, segments: str, playlist: str, *extra: str, fmp4: bool = False
    ) -> None:
        hls = ["-f", "hls", "-hls_time", "2", "-hls_list_size", "0"]
        if fmp4:
            hls += ["-hls_segment_type", "fmp4", "-hls_fmp4_init_filename", "init.mp4"]
        ffmpeg(
            "-i",
            str(src),
            *extra,
            "-c",
            "copy",
            *hls,
            "-hls_segment_filename",
            segments,
            playlist,
            cwd=root,
        )

    make("ts", "s%d.ts", "i.m3u8")
    make("fmp4", "f%d.m4s", "f.m3u8", fmp4=True)
    make("video", "v%d.ts", "v.m3u8", "-an")
    make("audio", "a%d.ts", "a.m3u8", "-vn")
    return Assets(root)


def encrypt_segment(data: bytes, key: bytes, iv: bytes) -> bytes:
    padder = padding.PKCS7(128).padder()
    body = padder.update(data) + padder.finalize()
    encryptor = Cipher(algorithms.AES(key), modes.CBC(iv)).encryptor()
    return encryptor.update(body) + encryptor.finalize()


def serve_plain(site: Site, assets: Assets, prefix: str = "") -> None:
    """`/i.m3u8` con sus segmentos `.ts`."""
    for name in ("i.m3u8", "s0.ts", "s1.ts", "s2.ts"):
        site.add(f"{prefix}/{name}", assets.read(name))


def serve_fmp4(site: Site, assets: Assets) -> None:
    for name in ("f.m3u8", "init.mp4", "f0.m4s", "f1.m4s", "f2.m4s"):
        site.add(f"/{name}", assets.read(name))


def serve_encrypted(site: Site, assets: Assets) -> tuple[bytes, bytes]:
    """Claves rotadas: k1 (IV explícito) en s0 y s1, k2 (IV = secuencia) en s2."""
    k1, k2 = bytes(range(16)), bytes(range(100, 116))
    iv1 = bytes(range(16, 32))
    text = (
        "#EXTM3U\n#EXT-X-VERSION:3\n#EXT-X-TARGETDURATION:3\n#EXT-X-MEDIA-SEQUENCE:0\n"
        f'#EXT-X-KEY:METHOD=AES-128,URI="/k1.bin",IV=0x{iv1.hex()}\n'
        "#EXTINF:2.4,\ns0.ts\n#EXTINF:2.4,\ns1.ts\n"
        '#EXT-X-KEY:METHOD=AES-128,URI="/k2.bin"\n#EXTINF:1.2,\ns2.ts\n#EXT-X-ENDLIST\n'
    )
    site.add("/e.m3u8", text)
    site.add("/k1.bin", k1)
    site.add("/k2.bin", k2)
    site.add("/s0.ts", encrypt_segment(assets.read("s0.ts"), k1, iv1))
    site.add("/s1.ts", encrypt_segment(assets.read("s1.ts"), k1, iv1))
    site.add(
        "/s2.ts", encrypt_segment(assets.read("s2.ts"), k2, (2).to_bytes(16, "big"))
    )
    return k1, k2
