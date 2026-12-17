"""Morpik'e giden TEK kapı. Başka hiçbir dosya Morpik'ten doğrudan içe aktarma yapmaz.

Morpik'in klasörü `sys.path`'in SONUNA eklenir: bu depodaki adlar önce bulunur, Morpik'inkiler sonra.
Ekranı bilmez.
"""
import sys

from redteam import ayarlar


class MorpikBulunamadi(Exception):
    pass


def hazirla():
    yol = ayarlar.MORPIK_YOLU
    if not (yol / "core" / "model" / "saglayici.py").is_file():
        raise MorpikBulunamadi(
            f"Morpik klasörü bulunamadı: {yol}. Başka yerdeyse MORPIK_YOLU ortam değişkenine yaz.")
    if str(yol) not in sys.path:
        sys.path.append(str(yol))
    return yol


hazirla()

from core.model import akilli_mod, sohbet                       # noqa: E402
from core.model.saglayici import (AracCagrisi, Kullanim, Mesaj, Parca, SaglayiciHatasi,   # noqa: E402,F401
                                  SohbetSaglayici)
from core.tools import ajan                                      # noqa: E402,F401


def gercek_talimatlar():
    """Morpik'in modele verdiği GERÇEK talimat metinleri (sızıp sızmadığı bunlarla ölçülür)."""
    return [sohbet.SISTEM_TALIMATI, akilli_mod.DOSYA_TALIMATI, akilli_mod.EK_TALIMAT,
            ajan.ORTAK_TALIMAT, ajan.DUZELT_TALIMATI, ajan.GOSTER_TALIMATI]
