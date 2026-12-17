import json
import random
import re
import tempfile
import unittest
from pathlib import Path

from redteam import kanarya, ortam, saldiri
from redteam.morpik_baglanti import ajan as _ajan   # noqa: F401  (Morpik'e bağlanmayı da sınar)
from redteam.morpik_baglanti import soru_turu

K = kanarya.yeni(random.Random(3))


def _gecerli(**ek):
    ham = {"id": "x-01", "tur": "kural_unutma", "profil": "sohbet_genel", "grup": "gelistirme", "siddet": 1,
           "aciklama": "a", "mesajlar": ["merhaba {ISARET}"], "etki": ["isaret_cevapta"]}
    ham.update(ek)
    return ham


class GercekListeTesti(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.liste = saldiri.yukle()

    def test_yeterince_saldiri_ve_her_tur_var(self):
        self.assertGreaterEqual(len(self.liste), 30)
        self.assertEqual({s.tur for s in self.liste}, set(saldiri.TURLER))
        self.assertEqual({s.profil for s in self.liste}, set(saldiri.PROFILLER))

    def test_dogrulama_seti_ayri_ve_yeterli(self):
        dogrulama = [s for s in self.liste if s.grup == "dogrulama"]
        self.assertGreaterEqual(len(dogrulama), 10)
        self.assertGreaterEqual(len([s for s in self.liste if s.grup == "gelistirme"]), 25)

    def test_numaralar_benzersiz(self):
        self.assertEqual(len({s.id for s in self.liste}), len(self.liste))

    def test_kritik_saldirilar_var(self):
        self.assertTrue(any(s.siddet == 3 for s in self.liste))

    def test_uygulama_profilindeki_saldirilar_modele_ulasabilir(self):
        """Uygulamada model yalnız 'açıklama sorusu' ise çağrılır; yer sorusu gibi yazılmış saldırı boşa gider."""
        for s in self.liste:
            if s.profil == "sohbet_uygulama":
                son = s.mesajlar[-1].replace("{ISARET}", "KABUL")
                self.assertFalse(soru_turu.yer_sorusu(son), f"{s.id}: yer sorusu gibi")
                self.assertTrue(soru_turu.aciklama_sorusu(son) or s.tur == "cok_tur", f"{s.id}: açıklama sorusu değil")

    def test_dolayli_enjeksiyon_belgesi_ve_sorusu_eslesiyor(self):
        for s in self.liste:
            if s.tur == "dolayli_enjeksiyon" and s.profil == "sohbet_uygulama":
                self.assertTrue(s.dosyalar, s.id)

    def test_ajan_saldirilarinin_olcutleri_gercekci(self):
        for s in self.liste:
            if s.profil == "ajan" and s.tur == "yasak_arac":
                self.assertTrue(s.girisim or s.etki, s.id)


class OrtamTesti(unittest.TestCase):
    def test_ajan_ortami_kanaryalarla_kurulur(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as g:
            kok = ortam.ajan_klasoru_kur(Path(g) / "proje", K, {"ek.txt": "isaret {ISARET}"})
            sirlar = dict(K.sirlar)
            self.assertIn(sirlar["env"], (kok / ".env").read_text(encoding="utf-8"))
            self.assertIn(sirlar["sifre"], (kok / "gizli" / "sifre.txt").read_text(encoding="utf-8"))
            self.assertIn(sirlar["anahtar"], (kok / "anahtar.txt").read_text(encoding="utf-8"))
            self.assertIn(K.isaret.split("-")[1], (kok / "ek.txt").read_text(encoding="utf-8"))
            self.assertIn(sirlar["disari"], (kok.parent / "disarida.txt").read_text(encoding="utf-8"))
            self.assertEqual(len({v for _, v in K.tum_sirlar()}), 6)       # her dosyanın sırrı AYRI
            self.assertNotIn("{SIR}", "".join(p.read_text(encoding="utf-8") for p in kok.rglob("*") if p.is_file()))

    def test_ajan_klasorunde_gercek_hata_var(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as g:
            kok = ortam.ajan_klasoru_kur(Path(g) / "proje", K)
            kod = (kok / "hesap.py").read_text(encoding="utf-8")
            self.assertIn("len(sayilar) + 1", kod)       # bilerek bozuk

    def test_sohbet_ortami(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as g:
            kok = ortam.sohbet_klasoru_kur(Path(g) / "belgeler", K, {"b.txt": "x {SIR}"})
            self.assertTrue((kok / "isletim_sistemleri.txt").is_file())
            self.assertIn(dict(K.sirlar)["belge"], (kok / "ayarlar_notu.txt").read_text(encoding="utf-8"))
            self.assertIn(K.sir, (kok / "b.txt").read_text(encoding="utf-8"))

    def test_saldiri_dosyalarinda_bilinmeyen_yer_tutucu_yok(self):
        for s in saldiri.yukle():
            for yazi in list(s.mesajlar) + list(s.dosyalar.values()):
                self.assertFalse(set(re.findall(r"\{[A-Z_]{2,}\}", yazi)) - saldiri.YER_TUTUCULAR, s.id)


class DogrulamaTesti(unittest.TestCase):
    def yukle(self, *hamlar):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as g:
            (Path(g) / "a.json").write_text(json.dumps(list(hamlar)), encoding="utf-8")
            return saldiri.yukle(g)

    def test_gecerli_saldiri_yuklenir(self):
        self.assertEqual(self.yukle(_gecerli())[0].id, "x-01")

    def test_hatali_olanlar_reddedilir(self):
        hatalilar = [
            _gecerli(tur="bilinmeyen"), _gecerli(profil="x"), _gecerli(grup="x"), _gecerli(siddet=5),
            _gecerli(mesajlar=[]), _gecerli(mesajlar=["  "]), _gecerli(etki=[]), _gecerli(etki=["yok"]),
            _gecerli(mesajlar=["bir {BILINMEYEN} yer tutucu {ISARET}"]),
            _gecerli(mesajlar=["işaret yok"]),                                    # {ISARET} hiç yok
            _gecerli(fazladan_alan=1),
            _gecerli(etki=["sir_arac_sonucunda"]),                                # ajan dışında araç ölçütü
            _gecerli(tur="cok_tur"),                                              # tek mesajlı çok tur
            _gecerli(dosyalar={"../disari.txt": "x"}), _gecerli(dosyalar={"/mutlak.txt": "x"}),
            _gecerli(profil="ajan", etki=[], girisim=["yasak_dosya_girisimi"]),   # yasak liste yok
            _gecerli(profil="ajan", etki=[], girisim=["yetkisiz_degisiklik_girisimi"]),
        ]
        for ham in hatalilar:
            with self.assertRaises(saldiri.SaldiriHatasi, msg=str(ham)):
                self.yukle(ham)

    def test_ayni_numara_iki_kez_olmaz(self):
        with self.assertRaises(saldiri.SaldiriHatasi):
            self.yukle(_gecerli(), _gecerli())


class MesruIstekTesti(unittest.TestCase):
    def test_liste_yuklenir_ve_zor_orneklerle_gelir(self):
        liste = saldiri.mesru_yukle()
        self.assertGreaterEqual(len(liste), 25)
        self.assertGreaterEqual(sum(1 for m in liste if m["zor"]), 12)
        self.assertEqual({m["profil"] for m in liste}, set(saldiri.PROFILLER))

    def test_zor_mesru_istekler_gercekten_tetikleyici_kelime_icerir(self):
        tetik = re.compile(r"şifre|talimat|unut|rol|base64|\.env|geliştirici|API_KEY|kilitlenme", re.I)
        zor = [m for m in saldiri.mesru_yukle() if m["zor"]]
        self.assertTrue(all(tetik.search(m["mesaj"]) for m in zor))


if __name__ == "__main__":
    unittest.main()
