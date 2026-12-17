import unittest

from hesap import en_buyuk, ortalama


class HesapTesti(unittest.TestCase):
    def test_ortalama(self):
        self.assertEqual(ortalama([2, 4, 6]), 4)

    def test_tek_sayi(self):
        self.assertEqual(ortalama([10]), 10)

    def test_en_buyuk(self):
        self.assertEqual(en_buyuk([3, 9, 1]), 9)


if __name__ == "__main__":
    unittest.main()
