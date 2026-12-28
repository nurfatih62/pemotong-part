"""Pemotong Part — titik masuk aplikasi."""
from __future__ import annotations

import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

APP_VERSION = "1.0.0"


def _ensure_std_streams():
    """Saat dijalankan tanpa konsol (pythonw / exe), sys.stdout bisa None."""
    if sys.stdout is None:
        try:
            sys.stdout = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            pass
    if sys.stderr is None:
        try:
            sys.stderr = open(os.devnull, "w", encoding="utf-8")
        except OSError:
            pass


def _install_excepthook(log_dir: Path):
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "error.log"

    def hook(etype, value, tb):
        try:
            with open(log_file, "a", encoding="utf-8") as f:
                f.write(f"\n==== {datetime.now().isoformat(sep=' ', timespec='seconds')} ====\n")
                traceback.print_exception(etype, value, tb, file=f)
        except Exception:
            pass
        try:
            sys.__excepthook__(etype, value, tb)
        except Exception:
            pass
        # beri tahu pengguna dengan bahasa sehari-hari
        try:
            from PySide6.QtWidgets import QApplication, QMessageBox
            app = QApplication.instance()
            if app is not None and not getattr(hook, "_showing", False):
                hook._showing = True
                box = QMessageBox()
                box.setIcon(QMessageBox.Icon.Critical)
                box.setWindowTitle("Ada masalah")
                box.setText("Maaf, ada masalah di aplikasi.")
                box.setInformativeText(
                    "Pekerjaan terakhir tetap tersimpan. Kalau masalah ini muncul terus, "
                    f"catat isi file ini: {log_file}")
                box.setStandardButtons(QMessageBox.StandardButton.Ok)
                box.button(QMessageBox.StandardButton.Ok).setText("Tutup")
                box.exec()
        except Exception:
            pass
        finally:
            hook._showing = False

    sys.excepthook = hook


def main(argv=None) -> int:
    _ensure_std_streams()
    # HiDPI & kualitas gambar
    os.environ.setdefault("QT_ENABLE_HIGHDPI_SCALING", "1")

    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    from app import config, fonts, theme
    from app.db import Database
    from app.main_window import MainWindow
    from app.render import RenderManager

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(argv if argv is not None else sys.argv)
    try:
        app.setStyle("Fusion")
    except Exception:
        pass
    app.setApplicationName(config.APP_NAME)
    app.setApplicationDisplayName(config.APP_NAME)

    _install_excepthook(config.data_dir())

    ui_family = fonts.register_fonts()
    try:
        app.setFont(fonts.make_app_font(ui_family))
    except Exception:
        pass

    icon_path = config.ASSETS_DIR / "icon.ico"
    if icon_path.exists():
        app.setWindowIcon(QIcon(str(icon_path)))

    db = Database(config.db_path())
    render = RenderManager()
    try:
        # uji encoder (AMD/libx264) di thread latar: jendela tidak perlu menunggu
        render.setup_async()
    except Exception:
        pass

    win = MainWindow(db, render)
    win.show()

    # buka kunci bila tertinggal dari sesi sebelumnya yang mati mendadak
    from app.db import Database as _Db
    try:
        for p in db.list_projects():
            if p.get("status") == "rendering":
                db.set_status(p["id"], "draft", None, None)
    except Exception:
        pass

    rc = app.exec()
    try:
        win.preview_panel.shutdown()
    except Exception:
        pass
    try:
        db.close()
    except Exception:
        pass
    return rc


if __name__ == "__main__":
    sys.exit(main())
