# Deney mimarisi ve hesaplar

[Önerideki deney düzeni](https://github.com/radagaserkam/boz213v01a02/blob/main/README.md) bağlantı öncesi ölçüm ile kesinti sırasındaki doğrulamayı ayırır. Aşağıdaki başlangıç profilleri, gürültü düzeyi, rastgele hız modeli ve pencere boyutu bu simülasyon için seçilmiştir. Gerçek cihazlardan kalibre edilmemiştir.

## 1. Veri akışı

1. [Settings ve Experiment](clocklab/experiment.py) süreleri ve diğer parametreleri denetler. Her tekrarda yeni bir ağ kurulur. CSV analizi seçilirse [DataManager](clocklab/storage.py) hazır kayıtları okur.
2. [SensorNetwork](clocklab/network.py) bağlıyken her düğümden birer `Measurement` alır. Son ölçümün zamanı `elapsed_s = 0` olur. Ardından `disconnect()` ağın referans ölçümü almasını engeller.
3. Düğüm saatleri ilerler. Simülasyondaki dış kaydedici `ValidationPoint` üretir. Her `Trace` bir düğümün bir tekrarındaki geçmiş ve doğrulama listelerini ayrı tutar.
4. `Experiment._segments` aynı geçmiş ve doğrulama aralıklarını dört yöntem için bir kez seçer. [build_methods](clocklab/methods.py) yalnız geçmişi ve pencere boyutunu alır. Kesintide katsayılar sabit kalır.
5. [PerformanceEvaluator](clocklab/evaluation.py) her doğrulama örneğinde önce `model.predict(point.local_s)` çağırır. Gerçek saat farkını bundan sonra hatayı bulmak için kullanır. Kesintinin referansa göre süresi, değerlendirme aralığını ve aşım zamanını belirler. Tahminin tek girdisi düğümün ham yerel saatidir.
6. `summarize` eş koşullardaki kayıtları gruplar. [Rapor modülü](clocklab/report.py) aynı özetten tablo ve SVG üretir. `DataManager.save` ölçümleri, sonuçları ve ayarları birlikte saklar.

**Bileşim (composition)** — Bir `SensorNode` kendi `Clock` nesnesini oluşturur. Bir düğümün saati değiştiğinde diğer düğümlerin saatleri etkilenmez. Benzer biçimde bir `Experiment` kendi `PerformanceEvaluator` nesnesine sahiptir.

**Kalıtım (inheritance)** — Dört yöntem de `CompensationMethod` sınıfından türer. Üst sınıf geçmişi kontrol eder, son ölçümü saklar ve düzeltilmiş saati hesaplar. Alt sınıflar `predict` metodunu kendi tahminleriyle uygular. Böylece değerlendiricinin içinde yöntem adına göre koşul yazmak gerekmez. İki regresyon sınıfı aynı `fit_line` fonksiyonunu farklı geçmişlerle kullanır.

## 2. Saat, fark ve hız

| Sembol | Birim | Tanım |
| --- | --- | --- |
| R | s | Ortak referans saati |
| L | s | Düğümün ham yerel saati |
| t | s | Kesinti anına göre referans zamanı |
| d | ms | Saat farkı, `1000 × (L − R)` |
| p | ppm | Osilatörün göreli hız hatası |
| y | ms | Bağlı ölçüm, `d + ölçüm gürültüsü` |
| x | yerel s | Son bağlı yerel okumadan geçen süre, `L − L₀` |

Simülasyonda R, kaydın en başında sıfırdır. Ölçüm geçmişinin başında t negatiftir. L başlangıç farkı nedeniyle R'den ileri veya geri olabilir. 1 ppm, bir referans saniyesinde 1 mikrosaniye, yani 0,001 ms fark oluşturur.

| Düğüm | Başlangıç farkı (ms) | Başlangıç hızı (ppm) |
| --- | ---: | ---: |
| ESP32-A | +2,0 | +18 |
| ESP32-B | −3,5 | −12 |
| ESP32-C | +0,8 | +27 |

`SensorNode.advance` her Δ saniyelik adımda sapma hızına sıfır ortalamalı normal bir değişim ekler. Değişimin standart sapması `walk_ppm × √(Δ / 60)` olur. `Clock.advance` bu adım boyunca hızın doğrusal değiştiğini varsayar.

```text
p_yeni = p_eski + rastgele_değişim
d_yeni = d_eski + (p_eski + p_yeni) / 2 × Δ / 1000
L_yeni = R_yeni + d_yeni / 1000
```

Örneğin +20 ppm hızla 1000 saniyede fark 20 ms artar. −20 ppm hızla aynı sürede 20 ms azalır. Ölçüm gürültüsü yalnızca bağlıyken y değerine eklenir. Hız ve ölçüm için ayrı rastgele sayı üreteçleri kullanılır. Bu sayede gürültü ayarını değiştirmek gerçek saat izini değiştirmez. Simülasyon ideal bir dış doğrulama cihazı varsayar. Sıcaklık, paket gecikmesi ve harici cihaz belirsizliği ayrı modellenmez.

## 3. Dört tahmin yöntemi

Son bağlı ölçümün yerel saati L₀, ölçülen farkı y₀ olsun. Eğitim verisinde `xᵢ = Lᵢ − L₀ ≤ 0`. Kesintide `x = L − L₀ > 0`. Böylece regresyon büyük zaman damgalarının farkını kullanır. Modelin eğimi yerel saniye başına ms cinsindendir.

### Telafisiz çalışma · Baseline

Tüm düğümlerde son başarılı eşzamanlamanın korunduğu varsayılır. Bu yöntem kesintide ek hız düzeltmesi yapmaz. İlk saat farkının etkisini ortak bir başlangıçla ayırmak için son ölçülen fark sabit tutulur.

```text
d̂(x) = y₀
```

Bu seçimde son ölçüm hatalıysa o hata kesintiye taşınır. Ham saatin referanstan toplam farkı da doğrulama kayıtlarındaki `true_offset_ms` sütununda saklıdır.

### Sabit saat sapması düzeltmesi · Constant

Ardışık fark değişimlerini süreleriyle ağırlıklandırarak ortalama hız alınır. Toplam fark değişimi uç ölçümlerin farkına eşittir. Bu tanım düzensiz örneklemeye de uygulanır.

```text
b = (y₀ − y_ilk) / (L₀ − L_ilk)
d̂(x) = y₀ + b × x
```

Son ölçüm ve ilk ölçüm gürültüsü doğrudan b'yi etkiler.

### Doğrusal regresyon · Linear

Tüm bağlı geçmişte kareli hataların toplamını en aza indiren doğru bulunur. `fit_line` ortalamaları ve toplamları doğrudan Python ile hesaplar.

```text
b = Σ[(xᵢ − x̄) × (yᵢ − ȳ)] / Σ[(xᵢ − x̄)²]
a = ȳ − b × x̄
d̂(x) = a + b × x
```

Yerel saatler kesin arttığı ve en az iki ölçüm bulunduğu için payda pozitiftir. Kesim noktası a, son anda doğrunun verdiği tahmindir. Tek bir gürültülü ölçüm olan y₀ ile aynı olmak zorunda değildir.

### Kayan pencere regresyonu · Sliding

Aynı doğru yalnızca son k ölçüme uygulanır. Geçmiş k'dan kısaysa tüm geçmiş kullanılır. Bağlantı varken her yeni örnek pencerenin sonuna eklenmiş gibi, kesinti anındaki son pencere doğrudan `history[-k:]` ile alınır. Kesintide pencereye yeni örnek girmez. Varsayılan 13 ölçüm arasında 12 aralık bulunduğundan pencere 120 saniyeyi kapsar. Bu pencere üç geçmişin de sonuna sığdığı için aynı kayıtta üçü de aynı tahmini verir.

## 4. Düzeltme işareti ve performans

```text
Düzeltilmiş saat (s)   = L − d̂ / 1000
İşaretli hata e (ms)   = 1000 × (düzeltilmiş saat − R) = d − d̂
MAE (ms)               = Σ|eᵢ| / n
RMSE (ms)              = √(Σ eᵢ² / n)
Maksimum mutlak hata   = max |eᵢ|
İlk aşım süresi (s)    = min { tᵢ > 0 | |eᵢ| > eşik }
```

Örneğin R = 100 s ve L = 100,012 s ise d = +12 ms'dir. +10 ms tahminini çıkarmak 100,002 s ve +2 ms hata verir. L = 99,988 s ve tahmin −10 ms ise saat 99,998 s olur. Hata −2 ms'dir. `corrected_time_s` düzeltilmiş saati döndürür. Değerlendirici, büyük saat değerlerini tekrar birbirinden çıkarmaktan kaçınmak için cebirsel olarak eşdeğer `d − d̂` hesabını kullanır.

Eşitlik aşım sayılmaz. 1 ms sınırında 10, 20, 30. saniyelerde mutlak hatalar 0,7, 1,0 ve 1,2 ms ise ilk gözlenen aşım 30. saniyededir. İki gözlem arasındaki kesin aşım anı bilinmez. Eşik hiç aşılmadıysa `not_exceeded` yazılır. Bu kayıtların gözlem süresinden sonraki davranışı bilinmez.

**Özetler** — MAE ve RMSE önce kayıt içinde, sonra kayıtlar arasında eşit ağırlıkla hesaplanır. Düzensiz CSV'de her örnek eşit ağırlıktadır. `mean_max_abs_ms` kayıt maksimumlarının ortalaması, `worst_abs_ms` bu değerlerin en büyüğüdür. `sd_max_abs_ms` örnek standart sapmasıdır ve tek kayıtta boş bırakılır. Ortanca ilk aşım süresi, yalnızca aşım görülen kayıtları içerdiğinden her zaman aşım sayısıyla birlikte okunmalıdır. Yöntemler arasında eşleştirme anahtarı `trial, node_id, history_min, outage_min` alanlarıdır.
