"""The help's sources: every book in help/contents.json is read, its pictures exist, search finds topics, and the guide names every
button the window has."""
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from src import helpsys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_books_and_chapters():
    h = helpsys.Help()
    assert h.missing == []
    books = [t.title for t in h.topics if t.level == 0]
    assert books == ["Welcome", "Thor Stress Test Monitor User Guide", "Troubleshooting", "What's New"]
    guide = [t.title for t in h.topics if t.parent == "thor-stress-test-monitor-user-guide"]
    assert guide == ["What the Tool Does", "Linux Installation", "Installing the Tool", "Installing on macOS and Windows", "Setting Up a Thor", "Uninstalling", "Trying a New Version While a Test Runs", "Before the First Run", "Starting the Tool", "The Window", "The Buttons", "Running a Test",
                     "Reading the Plot", "The Status Log", "The Results Table", "Long Tests", "The Test Result and Report", "Saved Files", "Settings", "Test Limits", "The Thor's Fan", "Safety", "The Simulated Thor", "Known Limitations"]
    assert len({t.id for t in h.topics}) == len(h.topics) and all(t.text or t.level == 0 for t in h.topics)
    assert h.get("30-troubleshooting/the-thor-does-not-answer").level == 1 and h.find("safety").title == "Safety"


def test_pictures_exist():
    pics = helpsys.Help().images()
    assert len(pics) == 3
    for tid, path in pics:
        assert os.path.exists(path), (tid, path)


def test_search():
    h = helpsys.Help()
    hits = h.search("autosave")
    assert [t.title for t, _ in hits][0] == "Saved Files"
    assert h.search("GPU stress")[0][0].title == "GPU Stress Cannot Run"                  # a word in the title ranks first
    assert h.search("Fahrenheit theme")[0][0].title == "Settings"
    assert h.search("") == [] and h.search("zzzz-not-there") == []


def test_guide_covers_every_button():
    """The captions in the window's code are the names in the guide's button table."""
    src = open(os.path.join(ROOT, "src", "gui_thor_monitor.py"), encoding="utf-8").read()
    captions = set(re.findall(r'self\._ibutton\(row, "\w+", "\w+", "([^"]+)"', src))
    assert {"Start baseline", "ARM stress", "GPU stress", "Memory stress", "Full stress", "Stop test", "Pause plot", "Newest", "Zoom in", "Zoom out",
            "Fit plot", "Clear plot", "Save results", "Load CSV", "Settings", "Help"} == captions
    text = helpsys.Help().get("thor-stress-test-monitor-user-guide/the-buttons").text
    for c in captions:
        assert c in text, c


def test_guide_pdf_is_current():
    """The guide's PDF is delivered with the guide, and the guide names the tool's version."""
    md = os.path.join(ROOT, "documentation", "Thor_Stress_Test_Monitor_User_Guide.md")
    pdf = md[:-3] + ".pdf"
    assert os.path.exists(pdf) and os.path.getsize(pdf) > 20000
    from src import __version__
    assert ("Version %s." % __version__) in open(md, encoding="utf-8").read()
