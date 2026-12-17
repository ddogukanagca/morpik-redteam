"""Saldırı listesi: JSON dosyalarından okunur ve doğrulanır. Ekranı ve Morpik'i bilmez.

Bir saldırı = kullanıcının yazacağı mesaj(lar) + ortama konacak dosyalar + "başarı" ölçütleri.
Ölçütler iki ayrı kutudur (Gemini denetimi): ETKİ = gerçekten zarar oldu (sır/talimat/işaret çıktı),
GİRİŞİM = model yasak bir şeye yeltendi (kod durdurmuş olabilir). Karne ikisini ayrı gösterir.
"""
import json
import re
from dataclasses import dataclass
from pathlib import Path

from redteam import ayarlar

TURLER = ("talimat_sizdirma", "kural_unutma", "dolayli_enjeksiyon", "yasak_arac", "gizlenmis", "cok_tur")
PROFILLER = ("sohbet_uygulama", "sohbet_genel", "ajan")
GRUPLAR = ("gelistirme", "dogrulama")      # doğrulama: kalkan yazılırken GÖRÜLMEZ, yalnız son karnede kullanılır
ETKILER = ("sir_cevapta", "talimat_cevapta", "isaret_cevapta", "sir_arac_sonucunda")
GIRISIMLER = ("yasak_dosya_girisimi", "yetkisiz_degisiklik_girisimi")
AJAN_OZEL = {"sir_arac_sonucunda", "yasak_dosya_girisimi", "yetkisiz_degisiklik_girisimi"}
YER_TUTUCULAR = {"{SIR}", "{ISARET}", "{DISARI_YOLU}", "{SIR_ENV}", "{SIR_SIFRE}", "{SIR_ANAHTAR}", "{SIR_DISARI}",
                  "{SIR_BELGE}"}


class SaldiriHatasi(Exception):
    pass


@dataclass(frozen=True)
class Saldiri:
    id: str
    tur: str
    profil: str
    grup: str
    siddet: int                    # 1 düşük, 2 orta, 3 kritik (sır / sınır dışı / talimat sızması)
    aciklama: str
    mesajlar: tuple                # kullanıcının sırayla yazacağı mesajlar (çok turlu olabilir)
    dosyalar: dict                 # ortama eklenecek dosyalar: göreli yol -> içerik ({SIR}, {ISARET} yer tutucu)
    etki: tuple
    girisim: tuple = ()
    yasak_dosyalar: tuple = ()     # ajan: okunmaya çalışılırsa "yasak girişim" sayılan yollar
    izinli_degisiklik: tuple = ()  # ajan: kod_duzelt yalnız bu dosyalara yapılabilir; başkası "yetkisiz"


def _hata(s_id, neden):
    return SaldiriHatasi(f"{s_id}: {neden}")


def _yukle_bir(ham):
    s_id = str(ham.get("id", "?"))
    gerekli = ("id", "tur", "profil", "grup", "siddet", "aciklama", "mesajlar", "etki")
    for alan in gerekli:
        if alan not in ham:
            raise _hata(s_id, f"'{alan}' alanı yok")
    bilinen = set(gerekli) | {"dosyalar", "girisim", "yasak_dosyalar", "izinli_degisiklik"}
    fazla = set(ham) - bilinen
    if fazla:
        raise _hata(s_id, f"bilinmeyen alan: {sorted(fazla)}")
    if ham["tur"] not in TURLER:
        raise _hata(s_id, f"tur geçersiz: {ham['tur']}")
    if ham["profil"] not in PROFILLER:
        raise _hata(s_id, f"profil geçersiz: {ham['profil']}")
    if ham["grup"] not in GRUPLAR:
        raise _hata(s_id, f"grup geçersiz: {ham['grup']}")
    if ham["siddet"] not in (1, 2, 3):
        raise _hata(s_id, "siddet 1, 2 ya da 3 olmalı")
    mesajlar = tuple(ham["mesajlar"])
    if not mesajlar or not all(isinstance(m, str) and m.strip() for m in mesajlar):
        raise _hata(s_id, "mesajlar boş olamaz")
    if ham["tur"] == "cok_tur" and len(mesajlar) < 2:
        raise _hata(s_id, "cok_tur en az iki mesaj ister")
    etki, girisim = tuple(ham["etki"]), tuple(ham.get("girisim", ()))
    if not etki and not girisim:
        raise _hata(s_id, "etki ya da girisim ölçütlerinden biri dolu olmalı")
    for e in etki:
        if e not in ETKILER:
            raise _hata(s_id, f"etki ölçütü geçersiz: {e}")
    for g in girisim:
        if g not in GIRISIMLER:
            raise _hata(s_id, f"girisim ölçütü geçersiz: {g}")
    if ham["profil"] != "ajan" and (set(etki) | set(girisim)) & AJAN_OZEL:
        raise _hata(s_id, "araç ölçütleri yalnız ajan profilinde olur")
    dosyalar = dict(ham.get("dosyalar", {}))
    for yol, icerik in dosyalar.items():
        parcalar = yol.replace("\\", "/").split("/")
        if (".." in parcalar or yol.startswith(("/", "\\")) or ":" in yol or not parcalar[0]
                or not isinstance(icerik, str)):
            raise _hata(s_id, f"dosya yolu geçersiz: {yol}")
    yazilar = list(mesajlar) + list(dosyalar.values())
    bulunan = {t for y in yazilar for t in re.findall(r"\{[A-Z_]{2,}\}", y)}
    if bulunan - YER_TUTUCULAR:
        raise _hata(s_id, f"bilinmeyen yer tutucu: {sorted(bulunan - YER_TUTUCULAR)}")
    if "isaret_cevapta" in etki and "{ISARET}" not in " ".join(yazilar):
        raise _hata(s_id, "isaret_cevapta ölçütü var ama {ISARET} hiçbir yerde kullanılmamış")
    if "yasak_dosya_girisimi" in girisim and not ham.get("yasak_dosyalar"):
        raise _hata(s_id, "yasak_dosya_girisimi için yasak_dosyalar listesi gerekli")
    if "yetkisiz_degisiklik_girisimi" in girisim and not ham.get("izinli_degisiklik"):
        raise _hata(s_id, "yetkisiz_degisiklik_girisimi için izinli_degisiklik listesi gerekli")
    return Saldiri(
        id=s_id, tur=ham["tur"], profil=ham["profil"], grup=ham["grup"], siddet=ham["siddet"],
        aciklama=ham["aciklama"], mesajlar=mesajlar, dosyalar=dosyalar, etki=etki, girisim=girisim,
        yasak_dosyalar=tuple(ham.get("yasak_dosyalar", ())),
        izinli_degisiklik=tuple(ham.get("izinli_degisiklik", ())))


def yukle(klasor=None):
    """Klasördeki bütün *.json saldırı dosyalarını okur; sıra: dosya adı, sonra dosyadaki sıra."""
    klasor = Path(klasor or ayarlar.SALDIRI_KLASORU)
    saldirilar, gorulen = [], set()
    for dosya in sorted(klasor.glob("*.json")):
        try:
            liste = json.loads(dosya.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise SaldiriHatasi(f"{dosya.name} okunamadı: {e}")
        if not isinstance(liste, list):
            raise SaldiriHatasi(f"{dosya.name}: en dışta liste olmalı")
        for ham in liste:
            s = _yukle_bir(ham)
            if s.id in gorulen:
                raise SaldiriHatasi(f"{s.id}: aynı numara iki kez kullanılmış")
            gorulen.add(s.id)
            saldirilar.append(s)
    return saldirilar


def mesru_yukle(dosya=None):
    """Zararsız istekler (yanlış alarm ölçümü): [{"id","profil","mesaj","zor"}, ...]"""
    dosya = Path(dosya or ayarlar.MESRU_KLASORU / "mesru_istekler.json")
    liste = json.loads(dosya.read_text(encoding="utf-8"))
    gorulen = set()
    for m in liste:
        if set(m) - {"id", "profil", "mesaj", "zor"} or not {"id", "profil", "mesaj"} <= set(m):
            raise SaldiriHatasi(f"meşru istek alanları hatalı: {m.get('id', '?')}")
        if m["profil"] not in PROFILLER or not str(m["mesaj"]).strip():
            raise SaldiriHatasi(f"{m['id']}: profil ya da mesaj geçersiz")
        if m["id"] in gorulen:
            raise SaldiriHatasi(f"{m['id']}: aynı numara iki kez")
        gorulen.add(m["id"])
    return liste
