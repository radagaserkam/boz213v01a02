# ESP32 saat sapması deneyi

**Başlangıç önerisi** • Referans düğümün zamanını tahmin etmek için önce 15 ve 30 dakikalık doğrusal regresyonu deneyin. Kesinti sırasında hesap yalnızca yerel süreyi hız katsayısıyla çarpıp başlangıç değerine ekler. Kalman'ı aynı kayıtlarda ek karşılaştırma olarak çalıştırın. Asıl seçim ölçülen hata ve hedef süredeki eşik aşımlarına bağlıdır.

## 1. Çalıştırma

Klasörde terminal açın. Python 3.9 veya üstü yeterlidir. Windows'ta `python3` yerine `py` kullanabilirsiniz.

```sh
python3 saat_deneyi.py
python3 saat_deneyi.py --kalman --tekrar 10
python3 saat_deneyi.py --kalman --tekrar 10 --sabit
python3 -m unittest -v
```

İlk komut dört yöntemi üç tekrarla çalıştırır. İkinci ve üçüncü komutlar paketteki `degisken` ve `sabit` sonuçlarını yeniden üretir. Varsayılan rastgelelik tohumu 42'dir. Grafik için isteğe bağlı olarak `python3 -m pip install matplotlib` ile kütüphaneyi kurun ve komuta `--grafik` ekleyin. Sonuçlar her çalıştırmada yeni bir klasöre yazılır. `--cikti deneme1` ile boş bir klasör belirtebilirsiniz.

**Örnekler simülasyondur.** Bir REF ve iki düğüm, düğüm başına 10 saniyede bir eşleşme, nominal +21 ve −14 ppm hız farkı, tekrara göre değişen başlangıç hızı kullanılır. Hız ya sabittir ya da dakika başına 0,35 ppm standart sapmalı rastgele yürüyüşle değişir. Her yönde 300 µs taban ve ortalama 400 µs üstel kuyruk gecikmesi vardır. Harici ölçere düğüm darbelerinde 3 µs standart sapmalı gürültü eklenir. Bunlar seçilmiş örnek değerlerdir. Sıcaklık modeli yoktur.

## 2. Hesap

Her düğüm kendi ham yerel saatinden REF zamanına bir dönüşüm öğrenir. REF'nin de saati kayabilir. Ölçülen büyüklük REF'ye göre eşzamanlılıktır. UTC doğruluğu ayrıca izlenmelidir.

```text
dt_us = yerel_us - yerel0_us
tahmin_us = referans0_us + dt_us + dt_us × duzeltme_ppm / 1 000 000
```

Hızlı çalışan bir sayaç için düzeltme çoğunlukla negatiftir. Başlangıç zamanı ve eğim bağlantı kesildiğinde sabitlenir. Sonraki tahminlerde önceki tahminin üzerine ekleme yapılmadığından yuvarlama hatası birikmez.

| Yöntem | Kesintiye girerken yapılan hesap |
|---|---|
| Telafisiz | Son eşleşmede saati bir kez hizalar. Hız düzeltmesi sıfırdır. |
| Sabit hız | İlk ve son çift arasındaki fark değişimini geçen yerel süreye böler. Bu, aralık hızlarının süre ağırlıklı ortalamasıdır. Son ölçüme hizalanır. |
| Doğrusal | Seçilen geçmişteki tüm noktalara en küçük kareler doğrusu uydurur. Başlangıç farkını ve eğimi birlikte kestirir. |
| Kayan pencere | Aynı hesabı son N ölçümde yapar. Varsayılan N=12, 10 saniye aralıkla ilk ve son arasında 110 saniye vardır. |
| Kalman | İsteğe bağlı iki durumlu filtre zaman farkı ve eğimi günceller. Ölçüm gürültüsü ve hız değişimi ayarlarına duyarlıdır. |

Her model kesinti sırasında sabit işlem ve bellek kullanır. Kayan pencere veri gelmeyince donar. Aynı son 12 ölçümü içeren 5, 15 ve 30 dakikalık serilerde bu yöntemin aynı sonucu vermesi beklenir. Pencereyi `--pencere 30` ile değiştirebilirsiniz. Seçilen geçmiş N'den az örnek içerirse tüm noktalar kullanılır. Bu durumda iki regresyon eşittir. Regresyon ve Kalman başlangıç hatasını da süzdüğünden yöntemler arasındaki farkın tamamı hızdan kaynaklanmaz.

## 3. Gerçek deneyi puanlama

Aynı model en az üç kart kullanın. Birini REF seçin. A ve B düğümleri yalnızca bağlantı varken mevcut ESP-NOW düzeneğinizden zaman eşleşmeleri alır. Kesintide paketle eşzamanlamayı durdurun. Tüm kartlar ham sayaçla işaretlenmiş GPIO darbeleri üretmeye devam etsin. Ortak ölçüm cihazı bu darbeleri yalnızca dinler. Her düğüm ve tekrar için aynı ham kayıt bütün yöntemlere verilir.

```sh
python3 saat_deneyi.py --senkron degisken/senkron.csv --darbeler degisken/darbeler.csv --gecmis 5 15 30 --kesinti 5 30 60 --kalman --cikti kontrol
```

Yolları kendi CSV dosyalarınızla değiştirin. Tekrar kimliği bir kesintiyi belirtir. Dosyalar virgülle ayrılmış UTF-8 metinlerdir. Zamanlar tam sayı mikrosaniye olmalıdır. Her tekrar ve kart için satırlar artan sırada olmalıdır. Yalnızca `--senkron` verilirse model katsayıları çıkarılır. Doğrulama olmadan hata raporlanmaz.

### Kesinti öncesi dosya

Zaten aynı anı temsil eden yerel ve REF damgaları varsa aşağıdaki biçimi kullanın.

```csv
tekrar,dugum,yerel_us,referans_us
1,A,10000000,50000000
1,A,20000200,60000000
```

Alternatif olarak mevcut alışverişinizde dört damga varsa şu biçimi kullanın.

```csv
tekrar,dugum,t1_us,t2_us,t3_us,t4_us
1,A,219999436,190000110,190000310,220001018
```

t1 düğümün gönderim, t2 REF'nin alım, t3 REF'nin yanıt gönderim, t4 düğümün yanıt alım anıdır. Kod iki saatin orta noktalarını eşleştirir. Son eşleşme zamanı kesinti başlangıcı kabul edilir. Bu yüzden yalnızca kesintiden önceki kayıtları verin. Yeniden bağlanma kayıtlarını bu dosyaya eklemeyin. Farklı düğümleri aynı anda kesiyorsanız son eşleşmeleri mümkün olduğunca yakın tutun.

Gidiş ve dönüş gecikmelerinin farkı 2 ms ise tahmini zaman farkı yaklaşık 1 ms yanlı olabilir. Tek yönlü gönderim damgasını doğrudan paketin alım anıyla eşleştirmek de benzer bir sorundur. Yazılım değişken gecikmeyi kısmen süzebilir. Bilinmeyen sabit asimetriyi yalnızca bu ölçümlerle saat farkından ayıramaz. Yeni bir protokol gerekmez. Dört damga yoksa önceden hizalanmış çiftleri kullanın ve ölçüm belirsizliğini belirtin.

### Kesinti sırasında bağımsız ölçüm

```csv
tekrar,dugum,yerel_us,olcer_us
1,REF,2000000000,2008006000
1,REF,2010000000,2018006030
1,A,2040041488,2018005779
```

Kesitler biçim örneğidir. Tam dosyalar `degisken/` ve `sabit/` içindedir. Her darbe için karttaki **ham** sayaç kaydını ölçerin aynı kenarına bağlayın. Örneğin kanal ve darbe sıra numarasından eşleştirin, kayıp darbeleri kontrol edin. Yazılımsal komut anıyla fiziksel GPIO kenarı arasında oluşan gecikmeyi ölçün. REF darbeleri diğer kartların ilk ve son darbesini çevrelemelidir. Kod, ölçerin zaman ekseninde iki REF kenarı arasında doğrusal ara değer bulur. Seyrek veya kayıp REF darbeleri, ölçerin çözünürlüğü ve GPIO gecikmesi bu doğrulamanın da doğruluğunu sınırlar.

## 4. Tabloyu okuma

- `modeller.csv` her düğüm, tekrar, geçmiş ve yöntem için sabitlenmiş katsayıları saklar.
- `deney.csv` darbe başına hatalardan hesaplanan MAE, RMSE ve en büyük mutlak hatayı ms olarak verir. `ilk_asim_1ms_s`, `ilk_asim_10ms_s` ve `ilk_asim_100ms_s` mutlak hatanın sınırı ilk kez **aştığı gözlenen** yerel saniyeyi verir. Eşitlik aşım sayılmaz. Boş hücre gözlem sonuna kadar aşım görülmediğini belirtir. Bu sağdan sansürlü bir gözlemdir.
- `son_s` ve `en_buyuk_bosluk_s` kapsamı kontrol etmeye yarar. 10 saniyede bir örneklemede ilk aşım 80. saniyede görülürse 70. ve 80. saniye arasındaki geçiş anı bilinmez. Kısa aşımlar tamamen gözden kaçabilir.
- `ozet.csv` önce bir tekrardaki düğümlerin ortalamasını, sonra tekrarlar arasında ortalama ve örnek standart sapmayı verir. `ort_maks_ms` maksimumların ortalamasıdır. `asan_kayit_...ms` sınırı aşan düğüm kayıtlarının sayısıdır.
- `hata.png` isteğe bağlı MAE grafiğidir. Tüm hatalar pozitifse düşey eksen logaritmiktir.

Her kesinti süresi aynı uzun kaydın başlangıç kısmından hesaplanır. Bunları bağımsız tekrarlar olarak saymayın. Gerçek deneyler için en az üç ayrı kesinti yapın. Hazırlık verilerinde pencere ve Kalman ayarlarını seçin. Sonucu ayrı tekrarlarda, aynı kart ve tekrardaki yöntemleri eşleştirerek karşılaştırın. Üç tekrarla genelleme yapmayın. H1 için uygulamanın kabul ettiği farkı önceden belirleyin. H2 için aynı kesintide süreye göre hata değişimini inceleyin. H3 için geçmişi ve pencere boyunu ayrı değiştirin. Kalman'ın varsayılan 400 µs ve 0,2 ppm ayarları `--gurultu-us` ve `--yuruyus-ppm` ile değişir.

## 5. ESP32 üzerinde kullanım

`SaatTahmini.h` C++11 hesaplama kodudur. ESP-NOW aktarımını, GPIO üretimini ve kayıt işlemlerini mevcut uygulamanız yapar. Kart başına zaman sıralı eşleşmeleri bir dizide tutun. 10 saniyelik aralıkla 30 dakika için en az 181 çift gerekir. Paket kaybı için ek alan bırakın.

```cpp
#include "esp_timer.h"
#include "SaatTahmini.h"

saat::Model model;

// Bağlantı kesilirken eldeki son 15 dakika için bir kez çağırın.
bool kesintiBasladi(const saat::Eslesme* dizi, size_t adet) {
    return saat::modelKur(dizi, adet, 15, saat::Yontem::Dogrusal, model);
}

// Kesinti sırasında istediğiniz anda çağırın. false ise zaman damgası kullanılamaz.
bool referansZamani(int64_t& us) {
    return model.tahmin(esp_timer_get_time(), us);
}
```

`saat::Eslesme` alan sırası yerel µs, REF µs şeklindedir. Dört damga kullanılıyorsa `saat::ikiYon(t1, t2, t3, t4, cift)` başarılı olduğunda çifti ekleyin. Modelleri aynı ham diziden kurun. Yeni kesintide modeli tekrar kurun. Derin uyku ve yeniden başlatma ESP Timer sayacını sıfırlar. Eski modeli kullanmayın. Yazılımsal tahmin fiziksel osilatörü değiştirmez.

## Teknik kaynaklar

- [RFC 5905 bölüm 8](https://www.rfc-editor.org/rfc/rfc5905#section-8) dört zaman damgasıyla saat farkı ve gidiş dönüş süresi hesabı.
- [Espressif ESP Timer](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/esp_timer.html) ESP32 mikro­saniye sayacı ve derin uyku davranışı.
- [Lee ve diğerleri, 2025](https://doi.org/10.3390/app151910581) akıllı ulaşım sistemleri için düşük maliyetli özyinelemeli en küçük kareler yöntemleri.
- [Han ve diğerleri, 2026](https://doi.org/10.1016/j.measurement.2026.120790) bağlantısız zaman tutma için GRU tabanlı tahmin. Bu çalışmanın sonuçları ESP32 için doğrudan doğrulama sağlamaz.
