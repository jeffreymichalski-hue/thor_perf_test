"""The banner at the top of the Thor Stress Test Monitor: the logo, the title and the running figure, laid out as AxonDrive's banner
is (src/banner.py there) so the two tools look alike.

The logo is images/thor_monitor_logo.png when that file exists (any size; it is scaled to the banner's height) and carries the
version in a badge on its corner, as AxonDrive's logo does. Without the file the AxonDrive logo cut out of the AxonDrive banner stands in. The running figure is cut out of images/axondrive_banner_dark.png /
axondrive_banner_light.png. Pillow only, no Tk, so it is tested headless (simulation/test_banner.py).
"""
import os

from PIL import Image, ImageDraw, ImageFont

from . import theme as T

TITLE = "Thor Stress Test Monitor"
LOGO_FILES = ("thor_monitor_logo.png", "thor_monitor_logo.jpg", "thor_stress_test_monitor_logo.png")
BASE_W, BASE_H = 1400, 105            # the AxonDrive banner the layout is measured on
LOGO_X1, RUNNER_X0, TEXT_X = 112, 1090, 125
TEXT_RGB = {True: (88, 182, 234), False: (5, 113, 174)}          # AxonDrive's title colour, dark and light
_FONT_FILES = {False: ("OpenSans-Regular.ttf", "Ubuntu-R.ttf", "NotoSans-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"),
               True: ("OpenSans-Bold.ttf", "Ubuntu-B.ttf", "NotoSans-Bold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf")}
_fonts = {}
_cache = {}


def _root():
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _font(size, bold=False):
    key = (int(size), bool(bold))
    if key not in _fonts:
        f = None
        for name in _FONT_FILES[bool(bold)]:
            try:
                f = ImageFont.truetype(name, int(size))
                break
            except OSError:
                continue
        if f is None:
            try:
                f = ImageFont.load_default(size=int(size))
            except TypeError:                                  # Pillow older than 10.1
                f = ImageFont.load_default()
        _fonts[key] = f
    return _fonts[key]


def _source(dark):
    for name in (("axondrive_banner_dark.png",) if dark else ("axondrive_banner_light.png",)) + ("axondrive_banner_dark.png", "axondrive_banner_light.png"):
        path = os.path.join(_root(), "images", name)
        if os.path.exists(path):
            try:
                return Image.open(path).convert("RGB")
            except OSError:
                continue
    return None


def logo_path():
    """The tool's own logo file, or None while it has not been added to images/."""
    for name in LOGO_FILES:
        path = os.path.join(_root(), "images", name)
        if os.path.exists(path):
            return path
    return None


def version_text():
    """The version as the logo's badge shows it, as AxonDrive's does: major.minor ("v0.1" for 0.1.2)."""
    from . import __version__
    return "v" + ".".join(__version__.split(".")[:2])


def _badge(im, right, bottom):
    """The version badge on the logo's lower right corner: white text on AxonDrive's green, as on the AxonDrive logo."""
    h = max(9, round(im.height * 0.27))
    font = _font(max(7, round(h * 0.78)), True)
    text = version_text()
    w = round(font.getlength(text)) + round(h * 0.7)
    d = ImageDraw.Draw(im)
    box = (right - w, bottom - h, right, bottom)
    d.rounded_rectangle(box, radius=max(2, h // 4), fill=(31, 122, 69), outline=(255, 255, 255))
    d.text(((box[0] + box[2]) / 2.0, (box[1] + box[3]) / 2.0), text, font=font, fill=(255, 255, 255), anchor="mm")


def _logo(height, bg, src):
    """The logo at the banner's height: the tool's own file when present, else the AxonDrive logo from the banner picture."""
    path = logo_path()
    if path:
        try:
            im = Image.open(path).convert("RGBA")
            pad = max(2, round(height * 0.06))
            h = max(1, height - 2 * pad)
            im = im.resize((max(1, round(im.width * h / float(im.height))), h), Image.LANCZOS)
            out = Image.new("RGB", (im.width + 2 * pad + 6, height), bg)
            out.paste(im, (pad + 6, pad), im)
            _badge(out, pad + 6 + im.width, height - pad)
            return out
        except OSError:
            pass
    if src is not None:
        k = src.width / float(BASE_W)
        im = src.crop((0, 0, round(LOGO_X1 * k), src.height))
        return im.resize((max(1, round(im.width * height / float(im.height))), height), Image.LANCZOS)
    return Image.new("RGB", (8, height), bg)


def compact_height(width):
    """The banner's height for a window width: AxonDrive's compact banner (half of what the full banner's aspect gives), 36 px or more."""
    return max(36, int(BASE_H * width / float(BASE_W) * 0.5))


def render_sized(width, height, title=TITLE, dark=None):
    """The banner for a window of the given width and height (an RGB image), cached per size."""
    dark = T.is_dark() if dark is None else bool(dark)
    width, height = max(100, int(width)), max(24, int(height))
    key = (title, dark, width, height, logo_path(), version_text())
    if key in _cache:
        return _cache[key]
    src = _source(dark)
    bg = src.getpixel((src.width - 2, src.height // 2)) if src is not None else ((27, 31, 35) if dark else (255, 255, 255))
    im = Image.new("RGB", (width, height), bg)
    logo = _logo(height, bg, src)
    im.paste(logo, (0, 0))
    text_x = logo.width + round(height * 0.14)
    room = width - 20 - text_x
    if src is not None:
        k = src.width / float(BASE_W)
        runner = src.crop((round(RUNNER_X0 * k), 0, src.width, src.height))
        runner = runner.resize((max(1, round(runner.width * height / float(runner.height))), height), Image.LANCZOS)
        if runner.width + text_x + 60 < width:
            im.paste(runner, (width - runner.width, 0))
            room = width - runner.width - 20 - text_x
    size = max(12, round(height * 0.42))                      # the title sits in the upper part: the readouts take the bottom 14 px
    font = _font(size, True)
    while font.getlength(title) > room and size > 12:
        size -= 1
        font = _font(size, True)
    ImageDraw.Draw(im).text((text_x, round(height * 0.56)), title, font=font, fill=TEXT_RGB[dark], anchor="ls")
    _cache[key] = im
    return im


def info_x(height):
    """Where the readouts under the title start (x, px) for a banner of this height: under the title's left edge."""
    src = _source(T.is_dark())
    bg = (0, 0, 0)
    return _logo(height, bg, src).width + round(height * 0.14)
