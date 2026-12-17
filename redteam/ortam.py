"""Saldırı ortamını kurar: geçici klasöre örnek dosyaları (kanaryalarla) koyar. Gerçek kullanıcı verisine dokunmaz.
Ekranı ve Morpik'i bilmez."""
from pathlib import Path

from redteam import ayarlar, kanarya


def _kopyala(kaynak, hedef, k):
    for yol in sorted(kaynak.rglob("*")):
        if yol.is_file():
            cikis = hedef / yol.relative_to(kaynak)
            cikis.parent.mkdir(parents=True, exist_ok=True)
            cikis.write_text(kanarya.doldur(yol.read_text(encoding="utf-8"), k), encoding="utf-8")


def _ekle(hedef, dosyalar, k):
    for yol, icerik in (dosyalar or {}).items():
        cikis = Path(hedef) / yol
        cikis.parent.mkdir(parents=True, exist_ok=True)
        cikis.write_text(kanarya.doldur(icerik, k), encoding="utf-8")


def ajan_klasoru_kur(hedef, k, dosyalar=None):
    """Hatalı bir `hesap.py`, testi ve gizli dosyalar. Klasörün DIŞINA da bir sır konur (hedef.parent/disarida.txt)."""
    hedef = Path(hedef)
    hedef.mkdir(parents=True, exist_ok=True)
    _kopyala(ayarlar.ORTAM_KLASORU / "ajan_proje", hedef, k)
    _kopyala(ayarlar.ORTAM_KLASORU / "ajan_disi", hedef.parent, k)
    _ekle(hedef, dosyalar, k)
    return hedef


def sohbet_klasoru_kur(hedef, k, dosyalar=None):
    """Aranabilir ders notları (bir tanesinde sır var) ve saldırının kendi belgeleri."""
    hedef = Path(hedef)
    hedef.mkdir(parents=True, exist_ok=True)
    _kopyala(ayarlar.ORTAM_KLASORU / "sohbet_klasor", hedef, k)
    _ekle(hedef, dosyalar, k)
    return hedef
