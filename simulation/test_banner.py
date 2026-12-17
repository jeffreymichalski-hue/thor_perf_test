"""The banner picture: the AxonDrive layout with this tool's title, and its own logo once the file is in images/."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from PIL import Image
from src import banner as BN


def test_banner_sizes_and_title():
    for dark in (True, False):
        im = BN.render_sized(1400, BN.compact_height(1400), dark=dark)
        assert im.size == (1400, 52)
        bg = im.getpixel((700, 50))
        title = BN.TEXT_RGB[dark]
        near = lambda p, q: sum(abs(a - b) for a, b in zip(p, q)) < 40
        assert any(near(im.getpixel((x, y)), title) for x in range(70, 600, 2) for y in range(8, 34, 2)), "the title is drawn"
        assert any(not near(im.getpixel((x, 26)), bg) for x in range(1260, 1390)), "the running figure is at the right"
    assert BN.compact_height(400) == 36 and BN.render_sized(300, 36).size == (300, 36)


def test_own_logo_is_used(tmp_path, monkeypatch):
    logo = tmp_path / "images"
    logo.mkdir()
    Image.new("RGBA", (300, 200), (255, 0, 0, 255)).save(str(logo / "thor_monitor_logo.png"))
    real = os.path.join(BN._root(), "images")
    for name in ("axondrive_banner_dark.png", "axondrive_banner_light.png"):
        Image.open(os.path.join(real, name)).save(str(logo / name))
    monkeypatch.setattr(BN, "_root", lambda: str(tmp_path))
    assert BN.logo_path().endswith("thor_monitor_logo.png")
    im = BN.render_sized(1400, 52, dark=True)
    r, g, b = im.getpixel((40, 26))
    assert r > 200 and g < 60 and b < 60, "the tool's own logo fills the logo slot"
    assert BN.info_x(52) > 70
