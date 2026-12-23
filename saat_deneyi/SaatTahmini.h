#pragma once
// ESP32 C++11. Aynı açılışa ait ham mikrosaniye sayaçları kullanılır.
// radyo, kesme, dosya ve dinamik bellek işlemi içermez.
#include <stdint.h>
#include <stddef.h>
#include <math.h>

namespace saat {
struct Eslesme {
    int64_t yerel_us, ref_us;
};

enum class Yontem { Ham, Sabit, Dogrusal, Kayan, Kalman };

struct Model {
    int64_t yerel0_us = 0;
    double referans0_us = 0;
    double duzeltme_ppm = 0;
    bool hazir = false;

    // Çıkış değişkeni yalnızca başarılı hesapta güncellenir.
    bool tahmin(int64_t yerel_us, int64_t& sonuc_us) const {
        if (!hazir || yerel_us < yerel0_us) return false;
        const double dt = double(yerel_us - yerel0_us);
        sonuc_us = llround(referans0_us + dt + dt * duzeltme_ppm / 1e6);
        return true;
    }
};

inline bool ikiYon(int64_t t1, int64_t t2, int64_t t3, int64_t t4, Eslesme& cift) {
    if (t1 < 0 || t2 < 0 || t4 <= t1 || t3 < t2 || t4-t1 < t3-t2) return false;
    cift = {t1 + (t4-t1)/2, t2 + (t3-t2)/2};
    return true;
}

// Bağlantı kesilirken bir kez çağırın. Dizi eskiden yeniye sıralı olmalı.
// Başarısızsa eski modelin yanlış kullanılmaması için hazir=false kalır.
inline bool modelKur(const Eslesme* v, size_t n, int dakika, Yontem y, Model& m,
                     size_t pencere=12, double sigma_us=400, double walk_ppm=0.2) {
    m.hazir = false;
    if (!v || n < 2 || pencere < 2 || dakika < 1 || sigma_us <= 0 || walk_ppm < 0 ||
        !isfinite(sigma_us) || !isfinite(walk_ppm)) return false;
    if (v[0].yerel_us < 0 || v[0].ref_us < 0) return false;
    for (size_t i=1; i<n; ++i)
        if (v[i].yerel_us <= v[i-1].yerel_us || v[i].ref_us <= v[i-1].ref_us) return false;
    const Eslesme son = v[n-1];
    const double sure = dakika*60e6;
    if (son.yerel_us-v[0].yerel_us < sure*0.9998) return false;
    size_t ilk = 0;
    while (son.yerel_us-v[ilk].yerel_us > sure*1.0002) ++ilk;
    if (n-ilk < 2) return false;
    if (y == Yontem::Kayan && n-ilk > pencere) ilk = n-pencere;

    auto x = [&](size_t i) { return (v[i].yerel_us-son.yerel_us)/1e6; };
    auto fark = [&](size_t i) {
        return double((v[i].ref_us-son.ref_us) - (v[i].yerel_us-son.yerel_us));
    };

    double ofset=0, hiz=0;
    if (y == Yontem::Sabit) {
        hiz = fark(ilk) / x(ilk);
    } else if (y == Yontem::Dogrusal || y == Yontem::Kayan) {
        double mx=0, my=0, sxx=0, sxy=0;
        for (size_t i=ilk; i<n; ++i) {
            mx += x(i);
            my += fark(i);
        }
        mx /= n-ilk;
        my /= n-ilk;
        for (size_t i=ilk; i<n; ++i) {
            const double dx = x(i)-mx;
            sxx += dx*dx;
            sxy += dx*(fark(i)-my);
        }
        hiz = sxy / sxx;
        ofset = my - mx*hiz;
    } else if (y == Yontem::Kalman) {
        const double r=sigma_us*sigma_us, q=walk_ppm*walk_ppm/60;
        double a=r, b=0, c=10000;
        ofset = fark(ilk);
        for (size_t i=ilk+1; i<n; ++i) {
            const double dt=x(i)-x(i-1);
            ofset += dt*hiz;
            a += 2*dt*b + dt*dt*c + q*dt*dt*dt/3;
            b += dt*c + q*dt*dt/2;
            c += q*dt;
            const double k0=a/(a+r), k1=b/(a+r), hata=fark(i)-ofset;
            ofset += k0*hata;
            hiz += k1*hata;
            c -= k1*b;
            b = k1*r;
            a = k0*r;
        }
    } else if (y != Yontem::Ham) return false;
    m.yerel0_us = son.yerel_us;
    m.referans0_us = son.ref_us + ofset;
    m.duzeltme_ppm = hiz;
    m.hazir = isfinite(hiz) && isfinite(ofset) && hiz > -1e6;
    return m.hazir;
}
}  // namespace saat
