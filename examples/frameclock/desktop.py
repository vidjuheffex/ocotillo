from PySide6.QtWidgets import QApplication, QFormLayout, QLabel, QSpinBox, QWidget

from ocotillo_frameclock import timecode


def build_window():
    window = QWidget()
    window.setWindowTitle("Frame clock")
    layout = QFormLayout(window)
    frames = QSpinBox()
    frames.setRange(0, 2_147_483_647)
    result = QLabel(timecode(0))
    frames.valueChanged.connect(lambda value: result.setText(timecode(value)))
    layout.addRow("Frame at 24 fps", frames)
    layout.addRow("Timecode", result)
    return window


if __name__ == "__main__":
    app = QApplication([])
    window = build_window()
    window.show()
    raise SystemExit(app.exec())
