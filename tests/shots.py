"""Başvuru ekran görüntüleri: arayüzün belirli durumlarını PNG olarak kaydeder.

Kullanım (proje kökünden)::

    python -m tests.shots <çıktı_klasörü> [--size 1680x1040] [--scheme light|dark] [--only 01,05]

Gerçek "windows" platformunda (windows11 biçemi, sistem yazı tipleri) çizer ama pencereleri
EKRANDA GÖSTERMEZ; ayarlar ve pano geçici klasöre yönlenir (kullanıcının verisine dokunulmaz).
Her aşamanın sonunda yeniden alınır; görüntüler bir önceki sürümünkilerle karşılaştırılır.
"""
from __future__ import annotations

import argparse
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "windows")     # _env içe aktarılmadan ÖNCE

from tests import _env     # noqa: E402  (yalıtılmış ayar klasörü, güncelleme denetimi kapalı)

MATRIX = ("00110100101100\n11110011101011\n11011101001001\n01101000011101\n01100011000110\n"
          "10011000100011\n10011100010000\n11100000001000\n00011101111101\n11111100110001\n"
          "11010000011011\n11110010101100\n01011101000110\n01101101101011")
B64 = "VGhlIHNlZWQgaXMgcGxhbnRlZA=="


def _select(w, name):
    w._select_tool_by_name(name)
    _env.pump(80)


def _resize(w, size):
    w.resize(*size)
    _env.pump(200)


def _build_recipe(w):
    """Kök + iki dal + torun; ilk dal seçili (salt-okunur girdi durumu)."""
    w.input.setPlainText("Hello World")
    _select(w, "ROT13")
    w._add_to_recipe("ROT13", as_child=False)
    root = w.recipe[0]
    w.recipe_tree.setCurrentItem(w._item_for[id(root)])
    w._add_to_recipe("Atbash", as_child=True)
    w.recipe_tree.setCurrentItem(w._item_for[id(root)])
    w._add_to_recipe("Base64", as_child=True)
    b64 = root["children"][1]
    if "direction" in b64["values"]:
        b64["values"]["direction"] = "Encode"
    w.recipe_tree.setCurrentItem(w._item_for[id(root["children"][0])])
    w._add_to_recipe("Caesar / ROT-N", as_child=True)
    w.recipe_tree.setCurrentItem(w._item_for[id(root["children"][0])])
    _env.pump(250)


def take(out, size=(1680, 1040), scheme=None, only=None):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication

    app = _env.qapp()
    if scheme in ("light", "dark"):
        hints = QGuiApplication.styleHints()
        if hasattr(hints, "setColorScheme"):
            hints.setColorScheme(Qt.ColorScheme.Dark if scheme == "dark" else Qt.ColorScheme.Light)
            _env.pump(100)
    os.makedirs(out, exist_ok=True)
    done = []

    def want(tag):
        return only is None or tag in only

    def shot(widget, name):
        _env.pump(150)
        path = os.path.join(out, name)
        if widget.grab().save(path):
            done.append((name, widget.width(), widget.height()))

    w = _env.make_window()
    _resize(w, size)
    _env.show_hidden(w, 300)
    _resize(w, size)

    if want("01"):
        shot(w, "01_ilk_acilis.png")

    if want("02"):
        _select(w, "Vigenère")
        w.input.setPlainText("LXFOPVEFRNHR  (Vigenere ornegi)\nikinci satir: HELLO WORLD")
        w.pinboard.add_item("LEMON", "ornek anahtar")
        w.pinboard.add_item("causality", "aday cevap")
        w.global_key.setText("LEMON")
        w.use_global_key.setChecked(True)
        _env.pump(150)
        shot(w, "02_tek_arac_vigenere.png")
        w.use_global_key.setChecked(False)

    if want("03"):
        _select(w, "★ Otomatik analiz (Magic)")
        w.input.setPlainText(B64)
        _env.pump(200)
        w.run_op()
        _env.pump(400)
        shot(w, "03_otomatik_analiz.png")

    if want("04"):
        name = next(o.name for o in w.registry.all() if o.name.startswith("İkili dizi"))
        _select(w, name)
        w.input.setPlainText(MATRIX)
        _env.pump(200)
        w.run_op()
        _env.pump(200)
        shot(w, "04_cok_parametreli_ikili.png")

    if want("05") or want("06"):
        _build_recipe(w)
        if want("05"):
            shot(w, "05_recete_agaci.png")
        if want("06"):
            _resize(w, (1000, 650))
            shot(w, "06_kucuk_pencere.png")
            _resize(w, size)

    if want("07"):
        from gui.spiral_view import SpiralView
        sv = SpiralView(MATRIX.replace("\n", ""),
                        {"direction": "Decode", "spin": "Saat tersi (⟲)", "cols": 14, "pad": ""}, w)
        _env.show_hidden(sv)
        shot(sv, "07_spiral_gorunum.png")
        sv.close()

    if want("08") or want("09"):
        w._select_tool_by_name("ROT13")
        w.input.setPlainText(B64)
        _env.pump(100)
        w._run_brute()
        bd = w._brute_dlg
        _env.show_hidden(bd)
        if want("08"):
            shot(bd, "08_brute_force_hazir.png")
        if not (bd.worker is not None and bd.worker.isRunning()):
            bd._start_run()
        for _ in range(48):                  # ~12 sn çalışsın; bitmediyse durdur (o ana kadarkiler)
            _env.pump(250)
            if bd._result is not None:
                break
        if bd._result is None:
            bd._stop()
            for _ in range(240):             # durdurma isteği süren adımın bitmesini bekler
                _env.pump(250)
                if bd._result is not None:
                    break
        _env.pump(400)
        if want("09"):
            shot(bd, "09_brute_force_sonuc.png")
        bd.close()
        _env.pump(300)

    if want("10"):
        from gui.flow import FlowDialog
        fd = FlowDialog([("Base64", "decode", "The seed is planted"),
                         ("ROT13", "—", "Gur frrq vf cynagrq")], B64, w)
        _env.show_hidden(fd)
        shot(fd, "10_akis_penceresi.png")
        fd.close()

    _env.close_window(w)
    return done


def main(argv=None):
    ap = argparse.ArgumentParser(description="Başvuru ekran görüntülerini üretir.")
    ap.add_argument("out")
    ap.add_argument("--size", default="1680x1040")
    ap.add_argument("--scheme", choices=["light", "dark"], default=None)
    ap.add_argument("--only", default=None, help="virgülle ayrılmış numaralar, ör. 01,05")
    a = ap.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    width, height = (int(x) for x in a.size.lower().split("x"))
    only = set(a.only.split(",")) if a.only else None
    for name, sw, sh in take(a.out, (width, height), a.scheme, only):
        print(f"{name}  {sw}x{sh}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
