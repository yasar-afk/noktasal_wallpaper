# Noktasal Wallpaper

[![Windows](https://img.shields.io/badge/Platform-Windows%2010%20%2F%2011%20(24H2%2B)-0078D6?style=flat-square&logo=windows)](https://github.com/yasar-afk/noktasal_wallpaper)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-Required-007808?style=flat-square&logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)

Herhangi bir videoyu gerçek zamanlı, renkli **ASCII / noktasal karakter mozaiği** hâline getirip doğrudan Windows masaüstü duvar kağıdına dönüştüren araç.

![Noktasal Wallpaper Önizleme](assets/preview.png)

---

## Özellikler

- **Canlı Masaüstü Duvar Kağıdı:** `Windows 10` ve `Windows 11 24H2 / 25H2+` masaüstü katmanına (`Progman -> WorkerW`) simgelerin arkasına gömülür.
- **Sürükle-Bırak Seçim (`--pick`):** Videoyu terminale sürükleyip Enter'a basmanız yeterli.
- **Akıcı & Düşük Gecikmeli:** 32-bpp `DIBSection` + `BitBlt` ve `OpenCV` SIMD hızlandırmasıyla Full HD ekranda akıcı kare hızı (`24+ FPS`).
- **Gerçek Karakter Oranı:** `4×8` (1:2) monospace glif oranları, kenar duyarlı karakter seçimi ve oran bozmadan ekrana sığdırma (`cover` / `contain` / `stretch`).
- **Hazır Test Videosu:** Repo içinde doğrudan deneyebilmeniz için örnek `deneme.mp4` (kedili video) dahildir.

---

## Tek Komutla Kurulum (Başka Bilgisayar İçin)

### Seçenek A — Bilgisayarda Git varsa (PowerShell)
```powershell
git clone https://github.com/yasar-afk/noktasal_wallpaper.git; cd noktasal_wallpaper; powershell -ExecutionPolicy Bypass -File .\kur.ps1
```

### Seçenek B — Sıfır bilgisayarda (Git / Python / FFmpeg yoksa)
PowerShell'i açıp aşağıdaki tek satırı yapıştırın:
```powershell
winget install -e --id Git.Git; $env:Path = [System.Environment]::GetEnvironmentVariable("Path","Machine") + ";" + [System.Environment]::GetEnvironmentVariable("Path","User"); git clone https://github.com/yasar-afk/noktasal_wallpaper.git "$env:USERPROFILE\Desktop\noktasal_wallpaper"; cd "$env:USERPROFILE\Desktop\noktasal_wallpaper"; powershell -ExecutionPolicy Bypass -File .\kur.ps1
```

> `kur.ps1` eksikse **Python** ve **FFmpeg**'i `winget` ile kurar, `.venv` oluşturur ve `requirements.txt` paketlerini yükler.

---

## Hızlı Test (Örnek Kedili Video İle)

Kurulum bittikten hemen sonra repo içindeki `deneme.mp4` ile test edebilirsiniz:

```powershell
# Canli masaustu duvar kagidi olarak baslat:
.\.venv\Scripts\python.exe ascii_wallpaper.py deneme.mp4

# Veya sadece pencerede onizlemek icin:
.\.venv\Scripts\python.exe ascii_wallpaper.py deneme.mp4 --window
```

Kendi videonuzu sürükle-bırak ile seçmek için:
```powershell
.\.venv\Scripts\python.exe ascii_wallpaper.py --pick
```

---

## Parametreler & Kısayollar

| Parametre | Varsayılan | Açıklama |
|---|---|---|
| `video.mp4` | — | Doğrudan oynatılacak video dosyası |
| `--pick` | Kapalı | Sürükle-bırak ile video yolu ister |
| `--window` | Kapalı | Duvar kağıdı yerine normal pencerede açar |
| `--scale 1.5` | `1.0` | Karakter boyutunu ölçekler (`1.0` = 4×8 px, `1.5` = 6×12 px) |
| `--fit cover\|contain\|stretch` | `cover` | Videoyu ekrana sığdırma modu |
| `--fps 15` | Video FPS | Hedef kare hızını sınırlar |

**Durdurma Tuşları:**
- **Duvar kağıdı modunda:** Terminalde `Ctrl+C` veya klavyede `Ctrl+Shift+Q`
- **Pencere modunda (`--window`):** `ESC`

---

## Ek Araç: Videoyu MP4 / Terminal Çıktısına Çevirme (`video2ascii.py`)

Videoyu masaüstü duvar kağıdı yapmak yerine ASCII `.mp4` dosyasına dönüştürmek veya terminal içinde izlemek isterseniz:
```powershell
.\.venv\Scripts\python.exe video2ascii.py deneme.mp4
.\.venv\Scripts\python.exe video2ascii.py --pick
```

---

## Manuel Kurulum

```powershell
git clone https://github.com/yasar-afk/noktasal_wallpaper.git
cd noktasal_wallpaper
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```
*(Sistemde `ffmpeg` ve `ffprobe` kurulu değilse: `winget install Gyan.FFmpeg`)*
