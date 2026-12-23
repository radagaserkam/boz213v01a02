"""ESP32 saat sapması deneyi. Python 3.9+. Ayrıntılar için KILAVUZ.md.

python saat_deneyi.py --kalman
python saat_deneyi.py --senkron senkron.csv --darbeler darbeler.csv --kalman

Süreler ve damgalar ölçüm dosyalarında mikrosaniyedir. Her kesinti için
önce tüm modeller kurulur. Bağımsız doğrulama dosyası bundan sonra okunur.
"""
import argparse
import csv
import math
import random
import statistics as st
from bisect import bisect_left
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

US = 1_000_000
ESIKLER = (1, 10, 100)
ISIM = {"ham": "Telafisiz", "sabit": "Sabit hız", "dogrusal": "Doğrusal",
        "kayan": "Kayan pencere", "kalman": "Kalman"}


@dataclass(frozen=True)
class Model:
    yerel0_us: int
    referans0_us: float
    duzeltme_ppm: float  # Hızlı çalışan bir düğümde genellikle negatiftir.

    def tahmin(self, yerel_us):
        """Bağlantı kesikken tek girdi düğümün kendi ham sayacıdır."""
        dt = yerel_us - self.yerel0_us
        if dt < 0:
            raise ValueError("Sayaç geriye gitti. Yeni bir kayıt başlatın.")
        return self.referans0_us + dt + dt * self.duzeltme_ppm / US


def iki_yon(t1, t2, t3, t4):
    """Düğüm gönderir, REF alır, REF yanıtlar, düğüm alır (RFC 5905 §8)."""
    if t4 <= t1 or t3 < t2 or (t4 - t1) < (t3 - t2):
        raise ValueError("Tutarsız dört zaman damgası veya negatif ağ gecikmesi.")
    # Gidiş ile dönüş benzer süreliyse iki orta nokta yaklaşık eşzamanlıdır.
    return (t1 + t4) // 2, (t2 + t3) // 2


def regresyon(xy):
    """x saniye, y mikrosaniye. Eğim birimi µs/s, yani ppm."""
    x = st.fmean(p[0] for p in xy)
    y = st.fmean(p[1] for p in xy)
    egim = math.fsum((u-x)*(v-y) for u, v in xy) / math.fsum((u-x)**2 for u, _ in xy)
    return y - x * egim, egim


def kalman(xy, gurultu_us, yuruyus_ppm):
    """İki durumlu filtre. Bağlantı varken zaman farkını ve eğimini kestir."""
    r, q = gurultu_us**2, yuruyus_ppm**2 / 60
    once, fark = xy[0]
    hiz = 0.0
    a, b, c = r, 0.0, 100.0**2  # Başlangıç hız belirsizliği 100 ppm.
    for x, y in xy[1:]:
        dt = x - once
        once = x
        fark += dt * hiz
        a, b, c = (a + 2*dt*b + dt**2*c + q*dt**3/3,
                   b + dt*c + q*dt**2/2, c + q*dt)
        k0, k1 = a / (a+r), b / (a+r)
        hata = y - fark
        fark += k0 * hata
        hiz += k1 * hata
        a, b, c = k0*r, k1*r, c-k1*b
    return fark, hiz


def modeller(gecmis, dakika, pencere=12, ek_kalman=False,
             gurultu_us=400.0, yuruyus_ppm=0.2):
    """Yalnızca kesinti öncesi (yerel_us, referans_us) çiftlerini alır."""
    if dakika <= 0 or pencere < 2 or len(gecmis) < 2:
        raise ValueError("Geçmiş, pencere veya örnek sayısı yetersiz.")
    if not (0 < gurultu_us < math.inf and 0 <= yuruyus_ppm < math.inf):
        raise ValueError("Geçersiz Kalman ayarı.")
    sirali_mi(gecmis)
    l0, r0 = gecmis[-1]
    # Sınırdaki bir örneğin saat hız farkından dolayı düşmemesi için 200 ppm pay.
    sure = dakika * 60 * US
    if l0 - gecmis[0][0] < sure * 0.9998:
        raise ValueError(f"{dakika} dk geçmiş yok. --gecmis değerini küçültün.")
    # Büyük saat başlangıçlarını önce tam sayıyla çıkar. x=0 son eşleşmedir.
    xy = [((l-l0)/US, (r-r0)-(l-l0)) for l, r in gecmis if l0-l <= sure * 1.0002]
    if len(xy) < 2:
        raise ValueError("Seçilen sürede en az iki eşleşme gerekli.")
    # Sabit hız = aralık hızlarının süre ağırlıklı ortalaması (uç noktalar).
    param = {"ham": (0.0, 0.0), "sabit": (0.0, xy[0][1] / xy[0][0]),
             "dogrusal": regresyon(xy), "kayan": regresyon(xy[-pencere:])}
    if ek_kalman:
        param["kalman"] = kalman(xy, gurultu_us, yuruyus_ppm)
    if any(not math.isfinite(hiz) or hiz <= -US for _, hiz in param.values()):
        raise ValueError("Geçersiz hız. Ölçüm ve sayaçları kontrol edin.")
    return {ad: Model(l0, r0 + ofset, hiz) for ad, (ofset, hiz) in param.items()}


def sirali_mi(ciftler):
    if any(a >= c or b >= d for (a, b), (c, d) in zip(ciftler, ciftler[1:])):
        raise ValueError("Sayaçlar artmalı. Tekrar, sıralama ve yeniden başlatmayı kontrol edin.")


def csv_yaz(yol, kayitlar):
    with open(yol, "w", newline="", encoding="utf-8") as f:
        yazici = csv.DictWriter(f, fieldnames=list(kayitlar[0]))
        yazici.writeheader()
        yazici.writerows(kayitlar)


def oku(yol, darbe=False):
    """Bir tekrar ve düğüm bir kesinti oluşturur. Dosyalar ayrı tutulur."""
    gruplar = defaultdict(list)
    with open(yol, newline="", encoding="utf-8-sig") as f:
        okuyucu = csv.DictReader(f)
        alanlar = set(okuyucu.fieldnames or [])
        dort = not darbe and {"t1_us", "t2_us", "t3_us", "t4_us"} <= alanlar
        for s in okuyucu:
            try:
                anahtar = (s["tekrar"].strip(), s["dugum"].strip())
                if not all(anahtar) or (not darbe and anahtar[1] == "REF"):
                    raise ValueError("Geçersiz tekrar veya düğüm.")
                if dort:
                    cift = iki_yon(*(int(s[f"t{i}_us"]) for i in range(1, 5)))
                else:
                    cift = int(s["yerel_us"]), int(s["olcer_us" if darbe else "referans_us"])
                if min(cift) < 0:
                    raise ValueError("Negatif zaman damgası.")
                gruplar[anahtar].append(cift)
            except (KeyError, ValueError, AttributeError, TypeError) as hata:
                raise ValueError(f"{yol} satır {okuyucu.line_num} geçersiz. {hata}") from hata
    if not gruplar:
        raise ValueError(f"{yol} boş.")
    for anahtar, satirlar in gruplar.items():
        try:
            sirali_mi(satirlar)
        except ValueError as hata:
            raise ValueError(f"{anahtar} için {hata}") from hata
    return gruplar


def dogrula(darbeler, anahtar):
    """Ölçerin ortak ekseninde iki REF darbesi arasındaki karşılığı bul."""
    ref = darbeler.get((anahtar[0], "REF"), [])
    if len(ref) < 2 or anahtar not in darbeler:
        raise ValueError(f"{anahtar} için REF veya düğüm darbeleri eksik.")
    eksen = [u for _, u in ref]
    sonuc = []
    for yerel, u in darbeler[anahtar]:
        if not eksen[0] <= u <= eksen[-1]:
            raise ValueError(f"{anahtar} ölçümünü çevreleyen REF darbeleri eksik.")
        j = max(1, bisect_left(eksen, u))
        r1, t1 = ref[j-1]
        r2, t2 = ref[j]
        sonuc.append((yerel, r1 + (r2-r1) * (u-t1)/(t2-t1)))
    return sonuc


def puanla(model, dogru, dakika):
    """Doğrulama yalnızca tahminler ile karşılaştırılır. Eşikler kesin '>'."""
    seri = []
    for yerel, ref in dogru:
        saniye = (yerel - model.yerel0_us) / US
        if 0 < saniye <= dakika * 60:
            seri.append((saniye, abs(model.tahmin(yerel) - ref)/1000))
    if not seri:
        raise ValueError(f"{dakika} dk kesinti aralığında darbe yok.")
    zaman, mutlak = zip(*seri)
    aralik = max(t - s for s, t in zip((0,) + zaman, zaman + (dakika*60,)))
    sonuc = dict(n=len(seri), son_s=zaman[-1], en_buyuk_bosluk_s=aralik,
                 mae_ms=st.fmean(mutlak), rmse_ms=math.sqrt(st.fmean(v*v for v in mutlak)),
                 maks_ms=max(mutlak))
    for esik in ESIKLER:
        sonuc[f"ilk_asim_{esik}ms_s"] = next((t for t, h in seri if h > esik), "")
    return sonuc


def ozetle(kayitlar):
    # Önce aynı tekrardaki düğümleri ortala. Aynı REF'yi paylaşan düğümler
    # bağımsız deney tekrarı sayılmaz. Örnek std yalnızca tekrarlar arasındadır.
    gruplar = defaultdict(list)
    for k in kayitlar:
        gruplar[k["gecmis_dk"], k["kesinti_dk"], k["yontem"]].append(k)
    for (g, d, ad), grup in gruplar.items():
        tekrarlar = sorted({k["tekrar"] for k in grup})
        satir = dict(gecmis_dk=g, kesinti_dk=d, yontem=ad, tekrar_sayisi=len(tekrarlar),
                     dugum_kaydi=len(grup))
        for metrik in ("mae_ms", "rmse_ms", "maks_ms"):
            deger = [st.fmean(k[metrik] for k in grup if k["tekrar"] == t) for t in tekrarlar]
            satir["ort_"+metrik] = st.fmean(deger)
            satir["ss_"+metrik] = st.stdev(deger) if len(deger) > 1 else ""
        for esik in ESIKLER:
            satir[f"asan_kayit_{esik}ms"] = sum(k[f"ilk_asim_{esik}ms_s"] != "" for k in grup)
        yield satir


def benzetim(klasor, dk_once, dk_sonra, tekrarlar, tohum, sabit):
    """Bir REF, iki düğüm, 10 s aralık. Veriler ESP32 ölçümü değildir."""
    senkron, darbeler = [], []
    adim = 10 * US
    for tekrar in range(1, tekrarlar+1):
        ref0 = (dk_once*60 + 200) * US
        # Ölçerin saati REF ile aynı başlangıç ve hıza sahip olmak zorunda değil.
        def olcer(t):
            return round(8*US + t*1.000003)

        for k in range(dk_sonra*6 + 2):
            ref = ref0 + k*adim
            darbeler.append(dict(tekrar=tekrar, dugum="REF", yerel_us=ref, olcer_us=olcer(ref)))
        for j, (dugum, nominal) in enumerate([("A", 21), ("B", -14)]):
            rng = random.Random(f"{tohum}/{tekrar}/{j}")
            ppm = nominal + rng.gauss(0, 2)
            # İki profilde de aynı kablosuz gecikme örnekleri kullanılır.
            def hiz_degistir():
                degisim = rng.gauss(0, 0.35 / math.sqrt(6))
                return 0 if sabit else degisim

            yerel = (210 + j*30)*US
            for k in range(-dk_once*6-1, 1):
                ref = ref0 + k*adim
                yerel += adim*(1 + ppm/US)
                ppm += hiz_degistir()
                # İki yönde ayrı kuyruk gecikmeleri. İşlem süresi 200 µs.
                gidis, donus = (300 + int(rng.expovariate(1/400)) for _ in range(2))
                yari = (gidis + donus + 200)/2
                t1 = round(yerel - yari*(1 + ppm/US))
                t4 = round(yerel + yari*(1 + ppm/US))
                t2 = round(ref - yari + gidis)
                senkron.append(dict(tekrar=tekrar, dugum=dugum, t1_us=t1, t2_us=t2,
                                    t3_us=t2+200, t4_us=t4))
            # Yerel sayaca göre periyodik ham darbeler. Kesintide paket yok.
            yerel0 = (t1+t4)//2
            ref = ref0 + (yerel0-yerel)/(1+ppm/US)
            for k in range(1, dk_sonra*6+1):
                ref += adim/(1 + ppm/US)
                ppm += hiz_degistir()
                darbeler.append(dict(tekrar=tekrar, dugum=dugum, yerel_us=yerel0+k*adim,
                                     olcer_us=olcer(ref)+round(rng.gauss(0, 3))))
    csv_yaz(klasor/"senkron.csv", senkron)
    csv_yaz(klasor/"darbeler.csv", darbeler)


def grafik(ozet, klasor, baslik):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("Grafik için matplotlib gerekli. CSV tabloları hazır.")
        return
    sureler = sorted({k["kesinti_dk"] for k in ozet})
    gecmisler = sorted({k["gecmis_dk"] for k in ozet})
    renk = ["#64748b", "#c35a16", "#006e64", "#7956af", "#1663bd"]
    fig, axes = plt.subplots(1, len(sureler), figsize=(4.7*len(sureler)+1.3, 5.8),
                             sharey=True, squeeze=False)
    for ax, sure in zip(axes[0], sureler):
        for (ad, isim), c in zip(ISIM.items(), renk):
            tablo = {k["gecmis_dk"]: k["ort_mae_ms"] for k in ozet
                     if k["kesinti_dk"] == sure and k["yontem"] == ad}
            if tablo:
                ax.plot(gecmisler, [tablo[g] for g in gecmisler], "o-", color=c, label=isim, lw=2)
        ax.set_title(f"{sure} dakika kesinti", pad=13)
        ax.set_xticks(gecmisler)
        ax.set_xlabel("Ölçüm geçmişi (dk)", labelpad=10)
        if min(k["ort_mae_ms"] for k in ozet) > 0:
            ax.set_yscale("log")
        ax.grid(axis="y", color="#dce4eb", which="both", alpha=0.7)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0, 0].set_ylabel("Ortalama mutlak hata (ms)", labelpad=10)
    fig.suptitle(baslik, fontsize=15, fontweight="bold", color="#19334e", y=.96)
    handles, labels = axes[0, 0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="lower center", ncol=min(len(labels), 4 if len(sureler)>1 else 2),
               frameon=False, bbox_to_anchor=(0.5, 0.015))
    fig.tight_layout(rect=(0, 0.18, 1, .92))
    fig.savefig(klasor/"hata.png", dpi=155)
    plt.close(fig)


def calistir(a):
    klasor = a.cikti
    klasor.mkdir(parents=True, exist_ok=True)
    etiket = "Kayıt analizi"
    if a.senkron is None:
        etiket = "Simülasyon · " + ("sabit" if a.sabit else "değişken") + " saat hızı"
        benzetim(klasor, max(a.gecmis), max(a.kesinti), a.tekrar, a.tohum, a.sabit)
        a.senkron, a.darbeler = klasor/"senkron.csv", klasor/"darbeler.csv"
    gecmis = oku(a.senkron)
    modellerim, katsayilar = {}, []
    for (t, d), seri in gecmis.items():
        for g in a.gecmis:
            try:
                grup = modeller(seri, g, a.pencere, a.kalman, a.gurultu_us, a.yuruyus_ppm)
            except ValueError as hata:
                raise ValueError(f"{t}/{d} için {hata}") from hata
            for ad, model in grup.items():
                modellerim[t, d, g, ad] = model
                katsayilar.append(dict(tekrar=t, dugum=d, gecmis_dk=g, yontem=ad, **vars(model)))
    csv_yaz(klasor/"modeller.csv", katsayilar)
    if not a.darbeler:
        print(f"Doğrulama verisi verilmedi. Yalnızca {klasor/'modeller.csv'} üretildi.")
        return

    # Tüm modeller bu satıra gelmeden önce sabitlenmiştir.
    darbeler = oku(a.darbeler, darbe=True)
    dogru = {key: dogrula(darbeler, key) for key in gecmis}
    for key, seri in dogru.items():
        # Kısa bir deneyi uzun bir kesintiymiş gibi etiketleme.
        baslangic = gecmis[key][-1][0]
        mevcut = (seri[-1][0] - baslangic) / US
        adimlar = [b[0]-a[0] for a,b in zip(seri, seri[1:])]
        pay = min(st.median(adimlar)/US if adimlar else 0, max(a.kesinti)*6)
        if mevcut + pay < max(a.kesinti)*60:
            raise ValueError(f"{key} için yalnızca {mevcut:.1f} s doğrulama var. "
                             "Daha kısa bir --kesinti seçin veya eksik darbeleri ekleyin.")
    kayitlar = []
    for (t, d, g, ad), model in modellerim.items():
        for sure in a.kesinti:
            puan = puanla(model, dogru[t, d], sure)
            kayitlar.append(dict(tekrar=t, dugum=d, gecmis_dk=g, kesinti_dk=sure, yontem=ad, **puan))
    ozet = list(ozetle(kayitlar))
    csv_yaz(klasor/"deney.csv", kayitlar)
    csv_yaz(klasor/"ozet.csv", ozet)
    if any(k["en_buyuk_bosluk_s"] > 0.1*k["kesinti_dk"]*60 for k in kayitlar):
        print("Uyarı! Bazı kayıtlarda darbe boşluğu sürenin %10'undan büyük. Kapsamı kontrol edin.")
    if len({t for t, _ in gecmis}) < 3:
        print("Uyarı! Üçten az bağımsız tekrar var.")
    print(etiket + " | Düğümler ve tekrarlar üzerinden ortalama MAE (ms)")
    adlar = list(dict.fromkeys(k["yontem"] for k in ozet))
    print("Geçmiş  Kesinti " + "".join(f"{ISIM[ad]:>15}" for ad in adlar))
    tablo = {(k["gecmis_dk"], k["kesinti_dk"], k["yontem"]): k["ort_mae_ms"] for k in ozet}
    for g in a.gecmis:
        for sure in a.kesinti:
            print(f"{g:4} dk {sure:4} dk " + "".join(f"{tablo[g, sure, ad]:15.4f}" for ad in adlar))
    print(f"Sonuç klasörü: {klasor}")
    if a.grafik:
        grafik(ozet, klasor, etiket)


def main():
    p = argparse.ArgumentParser(description="Kesinti süresince ESP32 yazılımsal saat tahmini")
    p.add_argument("--senkron", type=Path, help="Kesinti öncesi eşleşmeler. Yoksa simülasyon çalışır.")
    p.add_argument("--darbeler", type=Path, help="Bağımsız ölçümler. Yalnızca puanlama içindir.")
    p.add_argument("--gecmis", type=int, nargs="+", default=[5, 15, 30], help="Dakika")
    p.add_argument("--kesinti", type=int, nargs="+", default=[5, 30, 60], help="Dakika")
    p.add_argument("--pencere", type=int, default=12, help="Kayan regresyondaki son örnek sayısı")
    p.add_argument("--kalman", action="store_true", help="Ek karşılaştırma yöntemini etkinleştir")
    p.add_argument("--gurultu-us", type=float, default=400, help="Kalman ölçüm hatası standart sapması")
    p.add_argument("--yuruyus-ppm", type=float, default=0.2, help="Kalman hız değişimi std. (bir dakika)")
    p.add_argument("--tekrar", type=int, default=3, help="Simülasyon tekrarı")
    p.add_argument("--tohum", type=int, default=42)
    p.add_argument("--sabit", action="store_true", help="Simülasyonda frekans sabit kalsın")
    p.add_argument("--grafik", action="store_true", help="Matplotlib ile PNG üret")
    p.add_argument("--cikti", type=Path, help="Yeni veya boş bir klasör")
    a = p.parse_args()
    if a.darbeler and not a.senkron:
        p.error("--darbeler için --senkron gerekli.")
    if a.sabit and a.senkron:
        p.error("--sabit yalnızca simülasyonda kullanılır.")
    if min(*a.gecmis, *a.kesinti, a.tekrar) < 1 or a.pencere < 2:
        p.error("Süre ve tekrar pozitif, pencere en az 2 olmalı.")
    if not (0 < a.gurultu_us < math.inf and 0 <= a.yuruyus_ppm < math.inf):
        p.error("Geçersiz Kalman ayarı.")
    a.gecmis, a.kesinti = sorted(set(a.gecmis)), sorted(set(a.kesinti))
    if a.cikti is None:
        a.cikti = Path("sonuclar")
        n = 1
        while a.cikti.exists():
            n += 1
            a.cikti = Path(f"sonuclar_{n}")
    try:
        if a.cikti.exists() and any(a.cikti.iterdir()):
            p.error("Çıktı klasörü boş olmalı. Başka bir --cikti seçin.")
        calistir(a)
    except (OSError, ValueError, csv.Error) as hata:
        p.error(str(hata))


if __name__ == "__main__":
    main()
