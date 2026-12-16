# Noktasal Wallpaper `v2.0`

[![Windows](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20(24H2%2B)-0078D6?style=flat-square&logo=windows)](https://github.com/yasar-afk/noktasal_wallpaper)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-Required-007808?style=flat-square&logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![Release](https://img.shields.io/badge/Snapshot-v1.0%20kayitli-6e7681?style=flat-square)](https://github.com/yasar-afk/noktasal_wallpaper/releases/tag/v1.0)

Videoları ve **kendi yazdığınız Python sahnelerini** gerçek zamanlı, renkli **ASCII / noktasal mozaik** masaüstü duvar kağıdına dönüştüren Windows stüdyosu.

![Noktasal Wallpaper Önizleme](assets/preview.png)

---

## v2.0 ile Gelen Yenilikler

- **Windows 11 24H2 / 25H2+ DWM Katman Motoru:** `Progman` içine `WS_EX_LAYERED` + `UpdateLayeredWindow` ile doğrudan `SHELLDLL_DefView` (masaüstü simgeleri) altına ve sistem duvar kağıdının üstüne gömülür.
- **Hazır Canlı ASCII Sahneler (`--scene`):** Video dosyası olmadan sonsuz döngüde çalışan **23 dahili sahne** + **`random` (sürpriz mod)** — her açılışta fiziksel/matematiksel sınırlar içinde yeni bir varyasyon üretir:
  - `sakura` (Cyber-Zen Japon bahçesi: rüzgarda sallanan fraktal sakura ağacı, Torii kapısı, taş fener, sisli dağlar, dolunay & göl yansıması)
  - `aurora` (Nimitz 3D ışın-düzlem perspektifli Kuzey Işıkları, karlı dağ silüeti & buzul gölü)
  - `saturn` (3D ışıklandırmalı Satürn, Cassini boşluklu eğimli halkalar & gezegen gölgesi)
  - `wolf` (Dev dolunay önünde uçurumda uluyan kurt silüeti & düşen kar)
  - `samurai` (Kızıl güneş önünde dalgalanan pelerinli Ronin samuray silüeti & kıvılcımlar)
  - `koi` (Japon Koi havuzu: kıvrılarak yüzen Koi balıkları, nilüfer yaprakları, lotus çiçekleri & su halkaları)
  - `jellyfish` (Biyolüminesan derin deniz denizanası sürüsü & dalgalanan dokunaçlar)
  - `fractal` (Mandelbrot sınırında dönerek şekil değiştiren canlı Julia kümesi fraktalı)
  - `blackhole` (Gargantua tarzı dönen kara delik, foton halkası & göreli Doppler ışıması)
  - `synthwave` (80'ler retro neon güneş, dağlar & akan 3D ızgara)
  - `galaxy` (Düz dönüş eğrili & yörüngeli 2–5 kollu sarmal galaksi)
  - `ocean` (Ay ışıklı dalgalı okyanus & aurora gökyüzü)
  - `lightning` (Fırtına bulutları, çatallanan fraktal şimşekler & yağmur)
  - `attractor` (3D kaotik Lorenz / Thomas / Halvorsen garip çekici yörüngeleri)
  - `life` (Canlı Gray-Scott reaksiyon-difüzyon: mercan, mitoz hücre bölünmesi & Turing dalgaları)
  - `dna` (3D dönen biyolüminesan çift sarmal DNA)
  - `tunnel` (3D hiperuzay siber tüneli)
  - `city` (Her seferinde farklı binalar, ay fazı, neon çatılar, trafik, su yansıması & havai fişekler)
  - `matrix`, `plasma`, `fire`, `rain`, `starfield`
  - `random` (Her başlatmada rastgele bir sahne + rastgele tohum seçer)
- **Kendi Duvar Kağıdını Kodla (`custom_scene_ornek.py`):** 15-20 satırlık Python `render(t, cols, rows)` fonksiyonu ile kendi canlı duvar kağıdınızı üretin.
- **Studio Kontrol Paneli (`--gui`):** Video/sahne seçme, tema/karakter seti ayarlama, canlı başlatma/durdurma ve MP4/GIF dışa aktarma arayüzü.
- **Renk Temaları & Karakter Setleri:** `original`, `matrix`, `cyberpunk`, `amber`, `ice`, `fire`, `mono` temaları ve `full`, `matrix`, `blocks`, `minimal` karakter setleri.

---

## Tek Komutla Kurulum (Başka Bilgisayar İçin)

### Seçenek A — Bilgisayarda Git varsa (PowerShell)
```powershell
git clone https://github.com/yasar-afk/noktasal_wallpaper.git; cd noktasal_wallpaper; powershell -ExecutionPolicy Bypass -File .\kur.ps1
```

### Seçenek B — Sıfır bilgisayarda (Git / Python / FFmpeg yoksa)
```powershell
winget install -e --id Git.Git; $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User"); git clone https://github.com/yasar-afk/noktasal_wallpaper.git "$env:USERPROFILE\Desktop\noktasal_wallpaper"; cd "$env:USERPROFILE\Desktop\noktasal_wallpaper"; powershell -ExecutionPolicy Bypass -File .\kur.ps1
```

---

## Kullanım

### 1. İnteraktif Başlatıcı (`baslat.bat`) — En Pratik Yol
Klasördeki **`baslat.bat`** dosyasına çift tıkladığınızda terminalde seçim menüsü açılır:
- `[1]` Vereceğiniz videoyu canlı duvar kağıdı yapma (sürükle-bırak + tema/boyut seçimi)
- `[2]` Kendin üret — 23 hazır canlı sahne (`sakura`, `aurora`, `saturn`, `wolf`, `samurai`, `koi`, `jellyfish`, `fractal`, `blackhole`, `galaxy`, `city` vb.), `random` sürpriz mod veya kendi `.py` dosyan
- `[3]` Video veya sahneyi ASCII `.mp4` / `.gif` olarak kaydetme
- `[4]` Görsel Studio kontrol paneli (`--gui`)
- `[5]` Örnek kedili video (`deneme.mp4`) ile hızlı test

### 2. Studio Arayüzü (Komutla)
```powershell
.\.venv\Scripts\python.exe ascii_wallpaper.py
```

### 2. Hazır Sahne veya Örnek Kedili Video ile Test
```powershell
# Kedili ornek videoyu canli duvar kagidi yap:
.\.venv\Scripts\python.exe ascii_wallpaper.py deneme.mp4

# Hazir sahnelerden birini baslat (matrix, city, plasma, fire, rain, starfield):
.\.venv\Scripts\python.exe ascii_wallpaper.py --scene matrix
.\.venv\Scripts\python.exe ascii_wallpaper.py --scene city

# Videoyu surukle-birak ile sec:
.\.venv\Scripts\python.exe ascii_wallpaper.py --pick
```

### 3. Kendi Duvar Kağıdını Oluşturma
[custom_scene_ornek.py](custom_scene_ornek.py) dosyasını kopyalayıp `render(t, cols, rows)` fonksiyonunu düzenleyin (`(rows, cols, 3)` boyutunda `0..1` RGB NumPy dizisi döndürmesi yeterlidir):

```python
import numpy as np

def render(t, cols, rows):
    y, x = np.mgrid[0:rows, 0:cols]
    # Kendi renk/dalga hesabinizi yazin
    ...
    return rgb  # float32 (rows, cols, 3)
```

Ardından doğrudan çalıştırın veya MP4/GIF olarak kaydedin:
```powershell
.\.venv\Scripts\python.exe ascii_wallpaper.py --scene custom_scene_ornek.py
.\.venv\Scripts\python.exe ascii_wallpaper.py --scene custom_scene_ornek.py --export benim_wallpaper.gif --seconds 6
```

---

## Parametreler & Kısayollar

| Parametre | Varsayılan | Açıklama |
|---|---|---|
| `video.mp4` | — | Doğrudan oynatılacak video dosyası |
| `--pick` | Kapalı | Sürükle-bırak ile video yolu ister |
| `--gui` | Argümansız varsayılan | Görsel Studio kontrol panelini açar |
| `--scene <ad\|dosya.py>` | — | Dahili sahne (`sakura`, `aurora`, `saturn`, `wolf`, `samurai`, `koi`, `jellyfish`, `fractal`, `blackhole`, `synthwave`, `galaxy`, `ocean`, `lightning`, `attractor`, `life`, `dna`, `tunnel`, `city`, `matrix`, `plasma`, `fire`, `rain`, `starfield`, `random`) veya `.py` dosyası |
| `--theme <tema>` | `original` | `original`, `matrix`, `cyberpunk`, `amber`, `ice`, `fire`, `mono` |
| `--charset <set>` | `full` | `full`, `matrix`, `blocks`, `minimal` |
| `--window` | Kapalı | Duvar kağıdı yerine normal pencerede açar |
| `--scale 1.5` | `1.0` | Karakter boyutunu ölçekler (`1.0` = 4×8 px) |
| `--fit cover\|contain\|stretch` | `cover` | Videoyu ekrana sığdırma modu |
| `--fps 24` | Video FPS / `24` | Hedef kare hızını ayarlar |
| `--seed 12345` | Rastgele | Belirli bir prosedürel sahne tohumunu tekrar üretir |
| `--export cikti.mp4\|.gif` | — | Sahneyi veya videoyu ASCII MP4/GIF olarak kaydeder |

**Durdurma Tuşları:**
- **Duvar kağıdı modunda:** Terminalde `Ctrl+C` veya klavyede `Ctrl+Shift+Q`
- **Pencere modunda (`--window`):** `ESC`
