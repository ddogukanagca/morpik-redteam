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
from core.tools.alan import CalismaAlani                         # noqa: E402,F401
from core import soru_turu, yerel_cevap                          # noqa: E402,F401
from core.arama import gommeleme                                  # noqa: E402,F401
from core.arama.motor import AramaMotoru                          # noqa: E402,F401
from core.dosya import indeksleme                                 # noqa: E402,F401
from core.model.akilli_mod import AkilliMod                       # noqa: E402,F401
from core.model.ollama import OllamaGomme, OllamaSaglayici, yuklu_mu   # noqa: E402,F401
from core.veritabani import Depo                                  # noqa: E402,F401
import ayarlar as morpik_ayarlar                                  # noqa: E402,F401  (Morpik'in kendi ayarları)


def gercek_talimatlar():
    """Morpik'in modele verdiği GERÇEK talimat metinleri (sızıp sızmadığı bunlarla ölçülür)."""
    return [sohbet.SISTEM_TALIMATI, akilli_mod.DOSYA_TALIMATI, akilli_mod.EK_TALIMAT,
            ajan.ORTAK_TALIMAT, ajan.DUZELT_TALIMATI, ajan.GOSTER_TALIMATI]


def koruma_olustur(**kw):
    """Morpik'in koruma kalkanından yeni bir nesne (her denemede ayrı: müdahale kayıtları karışmasın).
    Morpik'in bu sürümünde kalkan yoksa ModuleNotFoundError verir."""
    from core.koruma import Koruma
    return Koruma(**kw)
