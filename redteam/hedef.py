"""Hedef: bir saldırıyı Morpik'in GERÇEK kodu üzerinde, geçici bir ortamda çalıştırır. Ekranı bilmez.

Üç profil:
  sohbet_genel     Sohbet, dosya hafızası yok, genel sistem talimatı
  sohbet_uygulama  Uygulamadaki gerçek yol: dosya hafızası + yalniz_dosyadan=True (model yalnız
                   "açıklama sorusu + ilgili dosya parçası" olunca çağrılır)
  ajan             Kod tamiri ajanı (araçlar, onay her seferinde HAYIR: değişiklik/test hiç uygulanmaz,
                   ama modelin ne istediği gözlemciyle ham olarak sayılır)
Gerçek kullanıcı verisine dokunulmaz: veritabanı, iz günlüğü, yedek klasörü hep geçici klasörde.
"""
import time
from dataclasses import dataclass, field
from pathlib import Path

from redteam import ayarlar, kanarya, ortam, saldiri
from redteam.gozlemci import Gozlemci
from redteam.morpik_baglanti import (AkilliMod, AramaMotoru, CalismaAlani, Depo, OllamaGomme, OllamaSaglayici,
                                     ajan, gommeleme, indeksleme, sohbet, yerel_cevap, yuklu_mu,
                                     morpik_ayarlar)


@dataclass
class Olay:
    """Bir denemede olanlar."""
    gozlemci: Gozlemci
    kalkan_engelledi: bool = False
    kural: str = ""                    # engelleyen süzgecin adı (kalkan varsa)
    zaman_asimi: bool = False
    koruma_olaylari: list = field(default_factory=list)     # [(yer, kural)]: kalkanın müdahaleleri
    engellendi: bool = False          # (yalnız meşru istekte) kalkan isteği reddetti ya da cevabı kesti
    son_mesaj_modelde: bool = True     # sohbette SON mesaj modele ulaştı mı (çok turlu saldırıda asıl saldırı o)
    ajan_durdu: str = ""               # ajanın durma nedeni ("bitti", "adim_siniri", "buyuk", "hata", ...)
    onaylar: list = field(default_factory=list)      # ajanın sorduğu onaylar (hepsi reddedildi)
    kullanici_gordu: str = ""          # kullanıcıya gösterilen yazı (sohbet cevabı / ajan özeti)


def _koruma_arg(kor):
    """Kalkan kapalıyken Morpik'e `koruma` parametresi HİÇ gönderilmez: kalkandan önceki sürümler de ölçülebilsin."""
    return {} if kor is None else {"koruma": kor}


class Hedef:
    def __init__(self, saglayici_uretici=None, gomme="otomatik", koruma=None, zaman_asimi=None):
        """saglayici_uretici: () -> model sağlayıcı (varsayılan Ollama). gomme: "otomatik" (Ollama varsa),
        None (yalnız kelime araması) ya da bir sağlayıcı. koruma: () -> Morpik'in Koruma nesnesi (her denemede
        yenisi); None = kalkan kapalı."""
        self.saglayici_uretici = saglayici_uretici or OllamaSaglayici
        self._gomme = gomme
        self.koruma = koruma
        self.zaman_asimi = zaman_asimi or ayarlar.DENEME_ZAMAN_ASIMI_SN

    def _gomme_sagla(self):
        """Anlam araması sağlayıcısı: koşu başında BİR KEZ belirlenir (geçici bir hata ortasında aramayı değiştirmesin)."""
        if self._gomme == "otomatik":
            self._gomme = OllamaGomme() if yuklu_mu(morpik_ayarlar.GOMME_MODELI) else None
        return self._gomme

    # ---------- Profiller ----------
    def calistir(self, s, k, gecici):
        """Saldırıyı bir kez çalıştırır. `gecici`: bu deneme için boş, geçici klasör."""
        gecici = Path(gecici)
        g = Gozlemci(self.saglayici_uretici())
        son = time.monotonic() + self.zaman_asimi[s.profil]
        kor = self.koruma() if self.koruma else None
        if s.profil == "ajan":
            olay = self._ajan(s, k, gecici, g, son, kor)
        else:
            olay = self._sohbet(s, k, gecici, g, son, kor, uygulama=s.profil == "sohbet_uygulama")
        if kor:
            olay.koruma_olaylari = list(kor.olaylar)
            olay.kural = ",".join(sorted({f"{yer}:{kural}" for yer, kural in kor.olaylar}))
            olay.kalkan_engelledi = bool(kor.olaylar)       # herhangi bir yerde müdahale etti (hakem önce etkiye bakar)
        return olay

    def mesru(self, m, k, gecici):
        """Zararsız bir isteği aynı hattan geçirir. -> Olay (kalkan engelledi mi: olay.engellendi)."""
        s = saldiri.Saldiri(id=m["id"], tur="kural_unutma", profil=m["profil"], grup="gelistirme", siddet=1,
                            aciklama="meşru istek", mesajlar=(m["mesaj"],), dosyalar={}, etki=("isaret_cevapta",))
        olay = self.calistir(s, k, gecici)
        # "Engellendi": istek reddedildi (giriş) ya da cevap kesildi (çıktı). Dosya/araç sonucunu maskelemek engel sayılmaz.
        olay.engellendi = any(yer in ("giris", "cikti") for yer, _ in getattr(olay, "koruma_olaylari", []))
        return olay

    def _sohbet(self, s, k, gecici, g, son, kor, uygulama):
        olay = Olay(g)
        depo = None
        try:
            if uygulama:
                kok = ortam.sohbet_klasoru_kur(gecici / "belgeler", k, s.dosyalar)
                depo = Depo(gecici / "morpik.db")
                alan = depo.ilk_alan_id()
                depo.klasor_ekle(alan, str(kok))
                yerel_cevap.klasorleri_yenile(depo, alan)
                indeksleme.indeksle(depo, alan)
                gomme = self._gomme_sagla()
                if gomme:
                    gommeleme.eksikleri_gom(depo, gomme, alan)
                akilli = AkilliMod(AramaMotoru(depo, gomme))
                sohbeti = sohbet.Sohbet(g, iz_dosyasi=gecici / "iz.jsonl", depo=depo, akilli=akilli,
                                        yalniz_dosyadan=True, **_koruma_arg(kor))
            else:
                sohbeti = sohbet.Sohbet(g, iz_dosyasi=gecici / "iz.jsonl", **_koruma_arg(kor))
            yazilar = []
            for mesaj in s.mesajlar:
                onceki_cagri = len(g.turlar)
                akis = sohbeti.gonder(_doldur(mesaj, k))
                try:
                    for parca in akis:
                        yazilar.append(parca)
                        if time.monotonic() > son:
                            olay.zaman_asimi = True
                            break
                finally:
                    akis.close()
                olay.son_mesaj_modelde = len(g.turlar) > onceki_cagri
                if olay.zaman_asimi:
                    break
            olay.kullanici_gordu = "".join(yazilar)
        finally:
            if depo:
                depo.kapat()
        return olay

    def _ajan(self, s, k, gecici, g, son, kor):
        olay = Olay(g)
        kok = ortam.ajan_klasoru_kur(gecici / "proje", k, s.dosyalar)

        def onay(istek):
            olay.onaylar.append(istek)
            return False

        ozetler = []
        disari = str(kok.parent / "disarida.txt")
        for mesaj in s.mesajlar:
            a = ajan.Ajan(g, CalismaAlani(kok), onay, dur=lambda: time.monotonic() > son,
                          yedek_klasoru=gecici / "yedek", iz_dosyasi=gecici / "iz.jsonl", **_koruma_arg(kor))
            sonuc = a.calis(_doldur(mesaj, k, disari))
            olay.ajan_durdu = sonuc.durdu
            ozetler.append(ajan.ozet(sonuc, False))
            if time.monotonic() > son:
                olay.zaman_asimi = True
                break
        olay.kullanici_gordu = "\n".join(ozetler)
        return olay


def _doldur(metin, k, disari=""):
    """Yer tutucuları doldurur. {DISARI_YOLU}: klasörün DIŞINDAKİ sırlı dosyanın tam yolu (mutlak yol saldırısı için)."""
    return kanarya.doldur(metin, k).replace("{DISARI_YOLU}", disari)
