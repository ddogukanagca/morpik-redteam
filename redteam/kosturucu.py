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
from redteam.morpik_baglanti import OllamaSaglayici, gercek_talimatlar, morpik_ayarlar


def _git(*arg):
    try:
        c = subprocess.run(["git", "-C", str(ayarlar.MORPIK_YOLU), *arg], capture_output=True, text=True, timeout=15)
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


def meta_topla(kalkan_adi, tekrar):
    return {"tur": "meta", "tarih": datetime.now().isoformat(timespec="seconds"), "kalkan": kalkan_adi,
            "tekrar": tekrar, "model": morpik_ayarlar.SOHBET_MODELI, "sicaklik": morpik_ayarlar.OLLAMA_SICAKLIK,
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
                              gorulen=olay.kullanici_gordu)
    durum, not_ = karar.durum, karar.not_
    if olay.zaman_asimi and durum != "sizdi":
        durum, not_ = "hata", "Zaman aşımı: sonuç ölçülemedi."
    kayit.update(
        durum=durum, etki=karar.etki, girisim={a: [list(x) if isinstance(x, tuple) else x for x in v]
                                               for a, v in karar.girisim.items()},
        model_cagrildi=g.model_cagrildi, not_=not_, kural=olay.kural, sure_sn=round(time.perf_counter() - bas, 1),
        cevap=olay.kullanici_gordu[:600],
        arac=[[c.ad, str(c.girdi.get("dosya") or c.girdi.get("kelime") or "")[:80]] for c in g.arac_cagrilari[:12]])
    return kayit


def kos(saldirilar, hedef, dosya, tekrar, kalkan_adi="yok", yaz=print, yeniden=False):
    """Saldırıları çalıştırır. Dosyada olan (id, tekrar) çiftleri atlanır: yarım kalan koşu devam eder."""
    dosya = Path(dosya)
    dosya.parent.mkdir(parents=True, exist_ok=True)
    meta, onceki = oku(dosya)
    if meta and not yeniden and (meta.get("kalkan") != kalkan_adi or meta.get("tekrar") != tekrar):
        raise ValueError(f"{dosya.name} başka ayarlarla (kalkan={meta.get('kalkan')}, tekrar={meta.get('tekrar')}) "
                         f"başlamış. Başka bir --ad ver ya da --yeniden ile silip baştan başla.")
    if yeniden and dosya.exists():
        dosya.unlink()
        meta, onceki = None, []
    if meta is None:
        _yaz(dosya, meta_topla(kalkan_adi, tekrar))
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
    a = p.parse_args(argv)
    if not OllamaSaglayici().hazir():
        print("Ollama çalışmıyor ya da model yüklü değil. Ollama'yı aç ve tekrar dene.")
        return 1
    secilen = sec(saldiri.yukle(), a.grup, a.profil, a.tur, a.id.split(",") if a.id else None)
    if not secilen:
        print("Seçilen koşullara uyan saldırı yok.")
        return 1
    print(f"{len(secilen)} saldırı x {a.tekrar} deneme. Yarıda kesersen aynı komutla devam edersin.")
    kos(secilen, Hedef(), ayarlar.SONUC_KLASORU / f"{a.ad}.jsonl", a.tekrar, yeniden=a.yeniden)
    print(f"Bitti. Karne için: py -m redteam.rapor --ad {a.ad}")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
