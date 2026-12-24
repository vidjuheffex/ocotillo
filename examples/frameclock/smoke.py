"""Run against the installed wheel. Pass --desktop to exercise Qt too."""

import sys
from wsgiref.util import setup_testing_defaults

from ocotillo_frameclock import timecode
from server import application


def request(path, method="GET"):
    environ = {"PATH_INFO": path, "REQUEST_METHOD": method}
    setup_testing_defaults(environ)
    responses = []
    body = b"".join(
        application(environ, lambda status, headers: responses.append(status))
    )
    return responses[0], body


assert timecode(0) == "00:00:00:00"
assert timecode(23) == "00:00:00:23"
assert timecode(24) == "00:00:01:00"
assert timecode(24 * 3600) == "01:00:00:00"
assert request("/timecode/1500") == ("200 OK", b"00:01:02:12\n")
assert request("/timecode/-1")[0] == "400 Bad Request"
assert request("/")[0] == "404 Not Found"
assert request("/timecode/0", "POST")[0] == "405 Method Not Allowed"

if "--desktop" in sys.argv:
    from PySide6.QtWidgets import QApplication, QLabel, QSpinBox

    from desktop import build_window

    app = QApplication([])
    window = build_window()
    window.findChild(QSpinBox).setValue(1500)
    assert any(label.text() == "00:01:02:12" for label in window.findChildren(QLabel))
    window.close()

print("Frame clock checks passed")
