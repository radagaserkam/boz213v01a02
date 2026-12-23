"""Çalıştırma: python -m unittest -v"""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
import saat_deneyi as sd

U = 1_000_000


class SaatTesti(unittest.TestCase):
    def test_iki_yon(self):
        # 50 µs gidiş, 100 µs işlem, 50 µs dönüş ve 500 µs fark
        self.assertEqual(sd.iki_yon(1000,1550,1650,1200), (1100,1600))
        with self.assertRaises(ValueError):
            sd.iki_yon(1000,1550,2250,1200)

    def test_farkli_baslangic_ve_hizlar(self):
        for ppm in (-57, 0, 25):
            def yerel(t):
                return (U + ppm)*t + 50*U
            def ref(t):
                return U*t + 92*U
            gecmis = [(yerel(t),ref(t)) for t in range(0,1801,10)]
            grup = sd.modeller(gecmis, 30, ek_kalman=True)
            for ad in ["dogrusal","sabit","kayan","kalman"]:
                self.assertAlmostEqual(grup[ad].tahmin(yerel(5400)), ref(5400), delta=5)
            self.assertEqual(grup["ham"].tahmin(yerel(5400))-ref(5400), 3600*ppm)

    def test_pencere(self):
        seri = [(t*U, t*U+(0 if t>=200 else 2000)) for t in range(0,301,10)]
        grup = sd.modeller(seri,5,pencere=5)
        self.assertEqual(grup["kayan"].duzeltme_ppm, 0)
        self.assertNotEqual(grup["dogrusal"].duzeltme_ppm, 0)
        self.assertEqual(sd.modeller(seri,5,pencere=100)["kayan"],grup["dogrusal"])

    def test_sayac_ve_gecmis_koruma(self):
        for dizi in [[(1,2)], [(0,1),(100,2)], [(0,1),(0,2),(300*U,300*U)]]:
            with self.assertRaises(ValueError):
                sd.modeller(dizi,5)

    def test_olcer_ve_esikler(self):
        kayit = {("1","REF"):[(15,5000),(4015,13000)], ("1","A"):[(12,7000)]}
        self.assertEqual(sd.dogrula(kayit, ("1","A")),[(12,1015)])
        kayit["1","A"] = [(12,3500)]
        with self.assertRaises(ValueError):
            sd.dogrula(kayit, ("1","A"))
        m = sd.Model(0,0,0)
        sonuc = sd.puanla(m,[(U,U+1000),(2*U,2*U-2000),(61*U,62*U)],1)
        self.assertEqual(sonuc["ilk_asim_1ms_s"],2)
        self.assertEqual(sonuc["ilk_asim_10ms_s"],"")
        self.assertEqual(sonuc["mae_ms"],1.5)
        self.assertAlmostEqual(sonuc["rmse_ms"],2.5**0.5)
        self.assertEqual(sonuc["maks_ms"],2)

    def test_dogrulama_tahmini_degistirmez(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            sd.benzetim(p, 5, 5, 3, 42, False)
            g = sd.oku(p/"senkron.csv")
            darbeler = sd.oku(p/"darbeler.csv",True)
            self.assertEqual(len(g),6)
            key = ("1","A")
            m = sd.modeller(g[key],5)["dogrusal"]
            once = m.tahmin(m.yerel0_us+300*U)
            hata1 = sd.puanla(m,sd.dogrula(darbeler,key),5)
            darbeler["1","REF"] = [(r+U,q) for r,q in darbeler["1","REF"]]
            hata2 = sd.puanla(m,sd.dogrula(darbeler,key),5)
            self.assertGreater(hata2["mae_ms"]-hata1["mae_ms"],990)
            self.assertEqual(once,m.tahmin(m.yerel0_us+300*U))

    @unittest.skipUnless(shutil.which("g++"), "C++ karşılaştırması g++ gerektiriyor")
    def test_cpp_ile_uyum(self):
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p/"kontrol.cpp").write_text(r"""
#include <iostream>
#include "SaatTahmini.h"
int main() {
    using namespace saat;
    const Yontem tum[] = {Yontem::Ham,Yontem::Sabit,Yontem::Dogrusal,
                          Yontem::Kayan,Yontem::Kalman};
    size_t n;
    Eslesme e[256];
    while (std::cin >> n && n<=256) {
        for(size_t i=0; i<n; ++i) std::cin >> e[i].yerel_us >> e[i].ref_us;
        for(int dk : {5,15,30}) for(auto ad : tum) {
            Model m;
            if (!modelKur(e,n,dk,ad,m)) return 1;
            for (int s : {1,300,1800,3600}) {
                int64_t r;
                if (!m.tahmin(e[n-1].yerel_us+int64_t(s)*1000000,r)) return 2;
                std::cout << r << "\n";
            }
        }
    }
}
""", encoding="utf-8")
            subprocess.run(["g++","-std=c++11","-Wall","-Wextra","-Werror",
                            "-I",str(Path(__file__).resolve().parent),str(p/"kontrol.cpp"),
                            "-o",str(p/"kontrol")],check=True)
            sd.benzetim(p,30,60,3,42,False)
            girdi, beklenen = [], []
            for seri in sd.oku(p/"senkron.csv").values():
                girdi.append(str(len(seri)))
                girdi.extend(f"{x} {y}" for x,y in seri)
                for dakika in [5,15,30]:
                    for m in sd.modeller(seri,dakika,ek_kalman=True).values():
                        beklenen.extend(m.tahmin(m.yerel0_us+s*U) for s in (1,300,1800,3600))
            gercek = subprocess.check_output([str(p/"kontrol")],input="\n".join(girdi),
                                             text=True).splitlines()
            self.assertEqual(len(gercek),len(beklenen))
            for cpp,py in zip(gercek,beklenen):
                self.assertAlmostEqual(int(cpp),py,delta=0.501)


if __name__ == "__main__":
    unittest.main()
