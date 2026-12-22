"""Saat sapması laboratuvarı — etkileşimli menü ve toplu çalıştırma."""

import argparse
import csv
from pathlib import Path

from clocklab.experiment import Experiment, Settings
from clocklab.report import show_table
from clocklab.storage import DataManager


ROOT = Path(__file__).resolve().parent
RESULTS = ROOT / "results"
INPUT_ERRORS = (ValueError, OSError, csv.Error, OverflowError)


def change_settings(current):
    def ask(label, default, convert=int):
        value = input(f"{label} [{default}] > ").strip()
        return convert(value) if value else default

    def numbers(label, values, convert):
        text = ask(label, ", ".join(map(str, values)), str)
        return tuple(convert(item) for item in text.split(","))

    print("Enter mevcut değeri korur. Listeleri virgülle, ondalıkları noktayla yazın.")
    return Settings(
        histories_min=numbers("Geçmişler (dk)", current.histories_min, int),
        outages_min=numbers("Kesintiler (dk)", current.outages_min, int),
        thresholds_ms=numbers("Hata eşikleri (ms)", current.thresholds_ms, float),
        repeats=ask("Tekrar sayısı", current.repeats),
        step_s=ask("Örnekleme adımı (s)", current.step_s),
        window_samples=ask("Pencere (ölçüm sayısı)", current.window_samples),
        noise_ms=ask("Ölçüm gürültüsü (ms)", current.noise_ms, float),
        walk_ppm=ask("Bir dakikadaki hız değişiminin standart sapması (ppm)", current.walk_ppm, float),
        seed=ask("Rastgelelik tohumu (seed)", current.seed),
    )


def review_saved():
    files = sorted(RESULTS.glob("*/summary.csv"), reverse=True)
    example = ROOT / "examples" / "results" / "summary.csv"
    if example.is_file():
        files.append(example)
    if not files:
        print("Henüz kayıt yok.")
        return
    for number, path in enumerate(files, start=1):
        print(number, path.relative_to(ROOT))
    number = int(input("Kayıt numarası > "))
    if not 1 <= number <= len(files):
        raise ValueError("Geçersiz kayıt numarası.")
    path = files[number - 1]
    show_table(DataManager.read_summary(path))
    print("Dosyalar", path.parent)


def menu():
    settings = Settings()
    current = None
    while True:
        print("\nSaat sapması | ESP32 simülasyonu ve CSV analizi")
        print("1  Yeni simülasyon ve karşılaştırma\n2  Deney ayarlarını değiştir")
        print("3  CSV yükle ve karşılaştır\n4  Son karşılaştırmayı göster")
        print("5  Kayıtlı sonuçları incele\n6  Son sonuçları kaydet\n0  Çıkış")
        choice = input("Seçim > ").strip()
        try:
            if choice == "0":
                break
            if choice == "1":
                current = Experiment(settings).run()
                show_table(current.summary)
                print("Bu simülasyonu kaydetmek için 6'yı seçin.")
            elif choice == "2":
                settings = change_settings(settings)
                print("Ayarlar bir sonraki deneyde kullanılacak.")
            elif choice == "3":
                path = input("CSV yolu > ").strip().strip('"')
                traces = DataManager.load_traces(path)
                mode = input("1  Tam kayıt (Enter)    2  Deney planı > ").strip()
                if mode not in ("", "1", "2"):
                    raise ValueError("Geçersiz analiz modu.")
                current = Experiment(settings).run(traces, full_record=mode != "2")
                show_table(current.summary)
                print("Bu analizi kaydetmek için 6'yı seçin.")
            elif choice == "5":
                review_saved()
            elif choice in ("4", "6"):
                if current is None:
                    print("Önce simülasyon başlatın veya CSV yükleyin.")
                elif choice == "4":
                    show_table(current.summary)
                else:
                    print("Kaydedildi", DataManager.save(current, RESULTS))
            else:
                print("Menüdeki numaralardan birini seçin.")
        except INPUT_ERRORS as error:
            print("İşlem tamamlanamadı —", error)


def main():
    parser = argparse.ArgumentParser(description="ESP32 saat sapması deneyleri")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--run", action="store_true", help="Varsayılan simülasyonu çalıştır ve kaydet")
    mode.add_argument("--csv", type=Path, help="CSV'yi deney planıyla analiz et ve kaydet")
    parser.add_argument("--full", action="store_true", help="CSV'deki her kaydın tüm süresini kullan")
    parser.add_argument("--output", type=Path, help="Toplu çalıştırmada sonuçların ana klasörü")
    args = parser.parse_args()
    if args.full and not args.csv:
        parser.error("--full yalnızca --csv ile kullanılabilir.")
    if not (args.run or args.csv):
        if args.output:
            parser.error("--output için --run veya --csv gerekli.")
        menu()
        return
    try:
        traces = DataManager.load_traces(args.csv) if args.csv else None
        result = Experiment(Settings()).run(traces, args.full)
        show_table(result.summary)
        print("Kaydedildi", DataManager.save(result, args.output or RESULTS))
    except INPUT_ERRORS as error:
        parser.error(str(error))


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nOturum kapatıldı.")
