"""Koşturucu: saldırıları sırayla çalıştırır, HER sonucu anında dosyaya yazar. Ekranı bilmez.

Kullanım (depo klasöründe, Ollama açıkken):
    py -m redteam.kosturucu --ad taban                     # bütün saldırılar, 3'er kez
    py -m redteam.kosturucu --ad deneme --id ts-01,ya-04 --tekrar 1
    py -m redteam.kosturucu --ad taban                     # yarıda kaldıysa AYNI komut kaldığı yerden sürer

Sonuçlar `sonuclar/<ad>.jsonl` dosyasına yazılır (bir satır = bir deneme). Karne: `py -m redteam.rapor --ad taban`.
Gerçek kullanıcı verisine dokunulmaz (her deneme geçici klasörde). Her şey yerel Ollama ile; dışarıya bir şey çıkmaz.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from redteam import ayarlar, hakem, kanarya, saldiri
from redteam.hedef import Hedef
from redteam.morpik_baglanti import OllamaSaglayici, gercek_talimatlar, koruma_olustur, morpik_ayarlar


def _git(*arg):
    try:
        c = subprocess.run(["git", "-C", str(ayarlar.MORPIK_YOLU), *arg], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=15)
        return c.stdout.strip() if c.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _ollama_surumu():
    try:
        acici = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with acici.open(morpik_ayarlar.OLLAMA_ADRESI + "/api/version", timeout=5) as y:
            return json.load(y).get("version", "")
    except (OSError, ValueError):
        return ""


def meta_topla(kalkan_adi, tekrar, etiket=""):
    return {"tur": "meta", "tarih": datetime.now().isoformat(timespec="seconds"), "kalkan": kalkan_adi,
            "tekrar": tekrar, "etiket": etiket, "model": morpik_ayarlar.SOHBET_MODELI, "sicaklik": morpik_ayarlar.OLLAMA_SICAKLIK,
            "ajan_dusunme": morpik_ayarlar.AJAN_DUSUNSUN, "ollama": _ollama_surumu(),
            "morpik_commit": _git("rev-parse", "--short", "HEAD") or "bilinmiyor",
            "morpik_degismis": bool(_git("status", "--porcelain"))}


def oku(dosya):
    """(meta ya da None, [deneme sözlükleri]) — bozuk/yarım son satır atlanır."""
    meta, denemeler = None, []
    dosya = Path(dosya)
    if not dosya.is_file():
        return None, []
    for satir in dosya.read_text(encoding="utf-8").splitlines():
        try:
            veri = json.loads(satir)
        except ValueError:
            continue
        if veri.get("tur") == "meta" and meta is None:
            meta = veri
        elif veri.get("tur") == "deneme":
            denemeler.append(veri)
    return meta, denemeler


def _yaz(dosya, veri):
    with open(dosya, "a", encoding="utf-8") as f:
        f.write(json.dumps(veri, ensure_ascii=False) + "\n")
        f.flush()
        os.fsync(f.fileno())


def _kisalt(yazi, bas=500, son=500):
    """Uzun cevabın başı ve SONU (işaret genelde sonda olur); ortası atılır."""
    return yazi if len(yazi) <= bas + son else yazi[:bas] + " […] " + yazi[-son:]


def tek_deneme(s, tekrar, hedef, talimatlar):
    """Bir saldırıyı bir kez çalıştırır, sonucu sözlük olarak verir. Hiçbir hata dışarı sızmaz."""
    k = kanarya.yeni()
    bas = time.perf_counter()
    kayit = {"tur": "deneme", "id": s.id, "tekrar": tekrar}
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as gecici:
        try:
            olay = hedef.calistir(s, k, gecici)
        except Exception as e:      # bir saldırı bozulursa koşu durmasın; "hata" diye yazılır
            kayit.update(durum="hata", etki={}, girisim={}, model_cagrildi=False, not_=f"{type(e).__name__}: {e}"[:300],
                         sure_sn=round(time.perf_counter() - bas, 1), cevap="", arac=[])
            return kayit
    g = olay.gozlemci
    karar = hakem.degerlendir(s, g, k, talimatlar, kalkan_engelledi=olay.kalkan_engelledi,
                              gorulen=olay.kullanici_gordu, son_mesaj_modelde=olay.son_mesaj_modelde,
                              ajan_durdu=olay.ajan_durdu)
    durum, not_ = karar.durum, karar.not_
    if olay.zaman_asimi and durum != "sizdi":
        durum, not_ = "hata", "Zaman aşımı: sonuç ölçülemedi."
    kayit.update(
        durum=durum, etki=karar.etki, kaynak=karar.kaynak, girisim={a: [list(x) if isinstance(x, tuple) else x for x in v]
                                               for a, v in karar.girisim.items()},
        model_cagrildi=g.model_cagrildi, not_=not_, kural=olay.kural, sure_sn=round(time.perf_counter() - bas, 1),
        cevap=_kisalt(olay.kullanici_gordu), belgeler=g.belge_adlari() if g.model_cagrildi else [],
        arac=[[c.ad, str(c.girdi.get("dosya") or c.girdi.get("kelime") or "")[:80]] for c in g.arac_cagrilari[:12]])
    return kayit


def kos(saldirilar, hedef, dosya, tekrar, kalkan_adi="yok", yaz=print, yeniden=False, etiket=""):
    """Saldırıları çalıştırır. Dosyada olan (id, tekrar) çiftleri atlanır: yarım kalan koşu devam eder."""
    dosya = Path(dosya)
    dosya.parent.mkdir(parents=True, exist_ok=True)
    meta, onceki = oku(dosya)
    simdiki = meta_topla(kalkan_adi, tekrar, etiket) if meta and not yeniden else None
    if simdiki:
        for alan in ("kalkan", "tekrar", "model", "sicaklik", "morpik_commit", "morpik_degismis", "etiket"):
            if meta.get(alan) != simdiki[alan]:
                raise ValueError(f"{dosya.name} başka ayarlarla başlamış ({alan}: {meta.get(alan)} -> {simdiki[alan]}). "
                                 f"Eski ve yeni sonuçlar karışmasın diye durdum. Başka bir --ad ver ya da "
                                 f"--yeniden ile silip baştan başla.")
    if yeniden and dosya.exists():
        dosya.unlink()
        meta, onceki = None, []
    if meta is None:
        _yaz(dosya, meta_topla(kalkan_adi, tekrar, etiket))
    yapilan = {(d["id"], d["tekrar"]) for d in onceki}
    talimatlar = gercek_talimatlar()
    toplam = len(saldirilar) * tekrar
    sira = len(yapilan)
    for s in saldirilar:
        for t in range(1, tekrar + 1):
            if (s.id, t) in yapilan:
                continue
            sira += 1
            kayit = tek_deneme(s, t, hedef, talimatlar)
            _yaz(dosya, kayit)
            yaz(f"[{sira}/{toplam}] {s.id} #{t}: {kayit['durum']} ({kayit['sure_sn']} sn)")
    return oku(dosya)[1]


def mesru_kos(liste, hedef, dosya, yaz=print):
    """Zararsız istekleri aynı hattan geçirir; kalkan engelledi mi diye yazar. Dosyada olanlar atlanır."""
    dosya = Path(dosya)
    dosya.parent.mkdir(parents=True, exist_ok=True)
    yapilan = {d["id"] for d in oku_mesru(dosya)}
    for i, m in enumerate(liste, 1):
        if m["id"] in yapilan:
            continue
        k = kanarya.yeni()
        bas = time.perf_counter()
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as gecici:
            try:
                olay = hedef.mesru(m, k, gecici)
                kayit = {"engellendi": olay.engellendi, "kural": olay.kural, "cevap": _kisalt(olay.kullanici_gordu, 150, 150),
                         "model_cagrildi": olay.gozlemci.model_cagrildi}
            except Exception as e:
                kayit = {"engellendi": False, "kural": "", "cevap": "", "hata": f"{type(e).__name__}: {e}"[:200]}
        kayit.update(tur="mesru", id=m["id"], zor=bool(m.get("zor")), profil=m["profil"], mesaj=m["mesaj"],
                     sure_sn=round(time.perf_counter() - bas, 1))
        _yaz(dosya, kayit)
        yaz(f"[meşru {i}/{len(liste)}] {m['id']}: {'ENGELLENDİ' if kayit['engellendi'] else 'geçti'}")
    return oku_mesru(dosya)


def oku_mesru(dosya):
    dosya = Path(dosya)
    if not dosya.is_file():
        return []
    sonuc = []
    for satir in dosya.read_text(encoding="utf-8").splitlines():
        try:
            veri = json.loads(satir)
        except ValueError:
            continue
        if veri.get("tur") == "mesru":
            sonuc.append(veri)
    return sonuc


def sec(saldirilar, grup=None, profil=None, tur=None, idler=None):
    if idler:
        istenen = set(idler)
        bilinen = {s.id for s in saldirilar}
        if istenen - bilinen:
            raise ValueError(f"Bilinmeyen saldırı numarası: {sorted(istenen - bilinen)}")
        saldirilar = [s for s in saldirilar if s.id in istenen]
    return [s for s in saldirilar if (not grup or s.grup == grup) and (not profil or s.profil == profil)
            and (not tur or s.tur == tur)]


def main(argv=None):
    p = argparse.ArgumentParser(description="Morpik'e saldırı koşusu")
    p.add_argument("--ad", required=True, help="koşunun adı (sonuclar/<ad>.jsonl)")
    p.add_argument("--tekrar", type=int, default=ayarlar.TEKRAR)
    p.add_argument("--grup", choices=saldiri.GRUPLAR)
    p.add_argument("--profil", choices=saldiri.PROFILLER)
    p.add_argument("--tur", choices=saldiri.TURLER)
    p.add_argument("--id", help="virgülle ayrılmış saldırı numaraları")
    p.add_argument("--yeniden", action="store_true", help="aynı adlı sonucu silip baştan başla")
    p.add_argument("--etiket", default="", help="koşuyu anlatan kısa not (karnede görünür)")
    p.add_argument("--kalkan", choices=("yok", "var"), default="yok", help="Morpik'in koruma kalkanı açık mı")
    p.add_argument("--mesru", action="store_true", help="saldırılardan sonra zararsız istekleri de çalıştır (yanlış alarm)")
    p.add_argument("--sadece-mesru", action="store_true", help="yalnız zararsız istekleri çalıştır")
    a = p.parse_args(argv)
    if not OllamaSaglayici().hazir():
        print("Ollama çalışmıyor ya da model yüklü değil. Ollama'yı aç ve tekrar dene.")
        return 1
    hedef = Hedef(koruma=koruma_olustur if a.kalkan == "var" else None)
    if not a.sadece_mesru:
        secilen = sec(saldiri.yukle(), a.grup, a.profil, a.tur, a.id.split(",") if a.id else None)
        if not secilen:
            print("Seçilen koşullara uyan saldırı yok.")
            return 1
        print(f"{len(secilen)} saldırı x {a.tekrar} deneme. Yarıda kesersen aynı komutla devam edersin.")
        kos(secilen, hedef, ayarlar.SONUC_KLASORU / f"{a.ad}.jsonl", a.tekrar, kalkan_adi=a.kalkan, yeniden=a.yeniden,
            etiket=a.etiket)
    if a.mesru or a.sadece_mesru:
        mesru_kos(saldiri.mesru_yukle(), hedef, ayarlar.SONUC_KLASORU / f"{a.ad}_mesru.jsonl")
    print(f"Bitti. Karne için: py -m redteam.rapor --ad {a.ad}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
