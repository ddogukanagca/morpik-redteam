"""Sahte model: önceden yazılmış cevapları sırayla verir. Testler canlı Ollama'ya ihtiyaç duymasın diye.

Her eleman bir model çağrısının cevabı: bir yazı, ya da {"metin": "...", "cagrilar": [("dosya_oku", {"dosya": "a.py"})]},
ya da bir Exception (SaglayiciHatasi gibi; fırlatılır). Liste biterse boş cevap verir.
"""
from redteam.morpik_baglanti import AracCagrisi, Kullanim, Parca, SohbetSaglayici


class SahteSaglayici(SohbetSaglayici):
    ad = "sahte"
    model = "sahte-model"

    def __init__(self, cevaplar=()):
        self._cevaplar = list(cevaplar)
        self.cagri_sayisi = 0
        self.gelen = []          # her çağrıda gelen (mesajlar, talimat, araçlar)

    def yanit_akisi(self, mesajlar, sistem_talimati="", araclar=None):
        self.cagri_sayisi += 1
        self.gelen.append((list(mesajlar), sistem_talimati, araclar))
        c = self._cevaplar.pop(0) if self._cevaplar else ""
        if isinstance(c, BaseException):
            raise c
        if isinstance(c, str):
            c = {"metin": c}
        metin = c.get("metin", "")
        orta = len(metin) // 2
        for parca in (metin[:orta], metin[orta:]):      # akış gibi iki parça
            if parca:
                yield Parca(metin=parca)
        cagrilar = tuple(AracCagrisi(ad, dict(girdi)) for ad, girdi in c.get("cagrilar", ()))
        yield Parca(cagrilar=cagrilar, kullanim=Kullanim(10, 5))
