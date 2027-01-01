"""favicon과 공유 미리보기 이미지를 원본(SVG, HTML)에서 다시 만든다. 그림을 고쳤을 때만 손으로 실행한다.

    python3 tools/make_images.py <chrome 또는 chrome-headless-shell 경로>

결과: engine/sites/<site>_root/ 의 favicon.ico, apple-touch-icon.png 와 engine/sites/<site>_assets/og.png
"""
import pathlib
import struct
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITES = ROOT / "engine" / "sites"
OG = {"camping_kr": "og_image.html", "us_recalls": "og_image_recalls.html"}


def shot(chrome, page, png, w, h):
    subprocess.run([chrome, "--no-sandbox", "--hide-scrollbars", "--default-background-color=00000000",
                    "--virtual-time-budget=8000", f"--window-size={w},{h}", f"--screenshot={png}", page.as_uri()],
                   check=True, capture_output=True, timeout=60)
    return png.read_bytes()


def icon(chrome, svg, size, tmp, square=False):
    src = svg.read_text("utf-8")
    if square:  # 아이폰이 모서리를 직접 둥글게 자르므로 바탕을 꽉 채운다
        src = src.replace(' rx="10"', "")
    page = tmp / f"{size}.html"
    page.write_text(f'<style>body{{margin:0}}svg{{display:block;width:{size}px;height:{size}px}}</style>{src}', "utf-8")
    return shot(chrome, page, tmp / f"{size}.png", size, size)


def ico(pngs):
    """PNG 여러 장을 .ico 하나로 묶는다. pngs: [(크기, 바이트)]"""
    head, body, off = struct.pack("<HHH", 0, 1, len(pngs)), b"", 6 + 16 * len(pngs)
    for size, png in pngs:
        head += struct.pack("<BBBBHHII", size, size, 0, 0, 1, 32, len(png), off + len(body))
        body += png
    return head + body


def main(chrome):
    for site, og in OG.items():
        root = SITES / f"{site}_root"
        with tempfile.TemporaryDirectory() as d:
            tmp = pathlib.Path(d)
            svg = root / "favicon.svg"
            (root / "favicon.ico").write_bytes(ico([(n, icon(chrome, svg, n, tmp)) for n in (16, 32, 48)]))
            (root / "apple-touch-icon.png").write_bytes(icon(chrome, svg, 180, tmp, square=True))
            shot(chrome, ROOT / "tools" / og, SITES / f"{site}_assets" / "og.png", 1200, 630)


if __name__ == "__main__":
    main(sys.argv[1])
