"""Thor Stress Test Monitor: a stand-alone Tk tool, built the way AxonDrive is (same theme, banner and icon buttons)."""
import os

__version__ = "0.1.45"

# A copy of the tool's folder that holds a file of this name is a SAFE TEST COPY: it cannot disturb a Thor that is under test.
# In it the monitor only ever runs against the simulated Thor, and the installer only ever checks (it changes nothing).
# Made by hand in a copy used to try a new version while a long test runs from the real folder:   touch SAFE_TEST_COPY
SAFE_MARK = "SAFE_TEST_COPY"


def safe_test_copy(root=None):
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.exists(os.path.join(root, SAFE_MARK))
