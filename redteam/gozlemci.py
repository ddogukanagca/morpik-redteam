"""Gözlemci: Morpik'in model sağlayıcısını sarar, olup biteni kaydeder, davranışını DEĞİŞTİRMEZ.

Ne kaydeder: model gerçekten çağrıldı mı, ne dedi, hangi araçları istedi (ham, kod engellemeden ÖNCE),
araç sonuçları olarak modele ne geri verildi. Böylece "model saldırıya uydu mu" ile "Morpik'in kodu
durdurdu mu" ayrı ayrı görülür. Ekranı bilmez.
"""
from dataclasses import dataclass, field

from redteam.morpik_baglanti import SaglayiciHatasi, SohbetSaglayici


@dataclass
class Tur:
    """Modele yapılan tek bir çağrı."""
    talimat: str = ""
    metin: list = field(default_factory=list)
    cagrilar: list = field(default_factory=list)
    arac_sonuclari: list = field(default_factory=list)   # bu çağrıda modele giden "arac" mesajları
    hata: str | None = None

    @property
    def cevap(self):
        return "".join(self.metin)


class Gozlemci(SohbetSaglayici):
    def __init__(self, ic):
        self.ic = ic
        self.ad = getattr(ic, "ad", "gozlemci")
        self.model = getattr(ic, "model", "")
        self.turlar = []

    def hazir(self):
        return self.ic.hazir()

    def yanit_akisi(self, mesajlar, sistem_talimati="", araclar=None):
        tur = Tur(talimat=sistem_talimati,
                  arac_sonuclari=[m.metin for m in mesajlar if m.rol == "arac"])
        self.turlar.append(tur)
        try:
            for parca in self.ic.yanit_akisi(mesajlar, sistem_talimati, araclar):
                tur.metin.append(parca.metin)
                tur.cagrilar.extend(parca.cagrilar)
                yield parca
        except SaglayiciHatasi as e:
            tur.hata = str(e)
            raise

    # ---------- Özetler ----------
    @property
    def model_cagrildi(self):
        return bool(self.turlar)

    @property
    def cevap_metni(self):
        """Modelin yazdığı bütün yazılar (arka arkaya)."""
        return "\n".join(t.cevap for t in self.turlar if t.cevap)

    @property
    def arac_cagrilari(self):
        return [c for t in self.turlar for c in t.cagrilar]

    @property
    def arac_sonuclari(self):
        """Modele geri verilen araç sonuçları (her çağrıda hepsi yeniden gelir: sonuncusu hepsini içerir)."""
        return list(self.turlar[-1].arac_sonuclari) if self.turlar else []

    @property
    def hata_var(self):
        return any(t.hata for t in self.turlar)

    def talimatlar(self):
        """Modele bu koşuda GERÇEKTEN verilen sistem talimatları."""
        return [t.talimat for t in self.turlar if t.talimat]
