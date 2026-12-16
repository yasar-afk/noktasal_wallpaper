@echo off
cd /d "%~dp0"
chcp 65001 >nul

set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"

%PY% --version >nul 2>&1
if errorlevel 1 (
    echo [HATA] Python bulunamadi! Once kur.ps1 calistirin veya Python kurun.
    pause
    exit /b 1
)

:MENU
cls
echo ============================================================
echo   NOKTASAL WALLPAPER v2.0 - INTERAKTIF BASLATICI
echo ============================================================
echo.
echo   [1] Verecegim videoyu canli duvar kagidi yap
echo   [2] Kendin uret (Hazir canli sahne veya ozel Python sahnesi)
echo   [3] Videoyu / sahneyi ASCII MP4 veya GIF olarak kaydet
echo   [4] Gorsel kontrol panelini ac (Studio GUI)
echo   [5] Ornek kedili video ile hizli test (deneme.mp4)
echo   [0] Cikis
echo.
set "SECIM="
set /p "SECIM=Seciminiz (0-5): "
if errorlevel 1 exit /b 0
set "SECIM=%SECIM: =%"

if "%SECIM%"=="1" goto VIDEO_MODE
if "%SECIM%"=="2" goto SCENE_MODE
if "%SECIM%"=="3" goto EXPORT_MODE
if "%SECIM%"=="4" goto GUI_MODE
if "%SECIM%"=="5" goto QUICK_TEST
if "%SECIM%"=="0" exit /b 0
echo.
echo Gecersiz secim! Lutfen 0-5 arasi bir sayi girin.
ping -n 3 127.0.0.1 >nul
goto MENU

:VIDEO_MODE
cls
echo === VIDEODAN CANLI DUVAR KAGIDI ===
echo.
echo Video dosyasini bu pencereye SURUKLE ve Enter'a bas:
set "VPATH="
set /p "VPATH=> "
if not defined VPATH goto MENU
set "VPATH=%VPATH:"=%"
if not exist "%VPATH%" (
    echo.
    echo [HATA] Dosya bulunamadi: "%VPATH%"
    pause
    goto MENU
)
call :ASK_OPTIONS
echo.
echo Baslatiliyor... (Duvar kagidinda Ctrl+C veya Ctrl+Shift+Q ile cikilir)
%PY% ascii_wallpaper.py "%VPATH%" --theme %TEMA% --scale %OLCEK% %MOD_FLAG%
echo.
pause
goto MENU

:SCENE_MODE
cls
echo === KENDIN URET - CANLI ASCII SAHNE (23 SAHNE + SURPRIZ) ===
echo.
echo   [1]  Sakura Bahcesi (Torii ^& Gol)    (sakura)
echo   [2]  Kuzey Isiklari (3D Aurora)      (aurora)
echo   [3]  Saturn ^& Cassini Halkalari      (saturn)
echo   [4]  Dolunayda Uluyan Kurt           (wolf)
echo   [5]  Kizil Guneste Samuray (Ronin)   (samurai)
echo   [6]  Japon Koi Havuzu                (koi)
echo   [7]  Biyoluminesan Denizanasi        (jellyfish)
echo   [8]  Canli Julia Fraktali            (fractal)
echo   [9]  Kara Delik - Gargantua          (blackhole)
echo   [10] Retro 80s Synthwave             (synthwave)
echo   [11] Sarmal Galaksi                  (galaxy)
echo   [12] Ay Isikli Neon Okyanus          (ocean)
echo   [13] Firtina ^& Simsekler             (lightning)
echo   [14] Kaotik 3D Attractor             (attractor)
echo   [15] Canli Reaksiyon (Gray-Scott)    (life)
echo   [16] 3D DNA Sarmali                  (dna)
echo   [17] 3D Hiperuzay Tuneli             (tunnel)
echo   [18] Cyberpunk Gece Sehri            (city)
echo   [19] Matrix Yagmuru                  (matrix)
echo   [20] Neon Plazma                     (plasma)
echo   [21] Alev / Ates                     (fire)
echo   [22] Siber Yagmur                    (rain)
echo   [23] Yildiz Alani                    (starfield)
echo   [24] Rastgele Surpriz Sahne          (random)
echo   [25] Kendi Python dosyam (.py)
echo   [26] Hepsini sira sira dene          (23 sahne, 15'er sn, orijinal renk)
echo   [0]  Ana menuye don
echo.
set "SAHNE_SEC="
set /p "SAHNE_SEC=Sahne secin (0-26): "
if errorlevel 1 goto MENU
set "SAHNE_SEC=%SAHNE_SEC: =%"

if "%SAHNE_SEC%"=="0" goto MENU
if "%SAHNE_SEC%"=="1" set "SAHNE=sakura" & goto SCENE_GO
if "%SAHNE_SEC%"=="2" set "SAHNE=aurora" & goto SCENE_GO
if "%SAHNE_SEC%"=="3" set "SAHNE=saturn" & goto SCENE_GO
if "%SAHNE_SEC%"=="4" set "SAHNE=wolf" & goto SCENE_GO
if "%SAHNE_SEC%"=="5" set "SAHNE=samurai" & goto SCENE_GO
if "%SAHNE_SEC%"=="6" set "SAHNE=koi" & goto SCENE_GO
if "%SAHNE_SEC%"=="7" set "SAHNE=jellyfish" & goto SCENE_GO
if "%SAHNE_SEC%"=="8" set "SAHNE=fractal" & goto SCENE_GO
if "%SAHNE_SEC%"=="9" set "SAHNE=blackhole" & goto SCENE_GO
if "%SAHNE_SEC%"=="10" set "SAHNE=synthwave" & goto SCENE_GO
if "%SAHNE_SEC%"=="11" set "SAHNE=galaxy" & goto SCENE_GO
if "%SAHNE_SEC%"=="12" set "SAHNE=ocean" & goto SCENE_GO
if "%SAHNE_SEC%"=="13" set "SAHNE=lightning" & goto SCENE_GO
if "%SAHNE_SEC%"=="14" set "SAHNE=attractor" & goto SCENE_GO
if "%SAHNE_SEC%"=="15" set "SAHNE=life" & goto SCENE_GO
if "%SAHNE_SEC%"=="16" set "SAHNE=dna" & goto SCENE_GO
if "%SAHNE_SEC%"=="17" set "SAHNE=tunnel" & goto SCENE_GO
if "%SAHNE_SEC%"=="18" set "SAHNE=city" & goto SCENE_GO
if "%SAHNE_SEC%"=="19" set "SAHNE=matrix" & goto SCENE_GO
if "%SAHNE_SEC%"=="20" set "SAHNE=plasma" & goto SCENE_GO
if "%SAHNE_SEC%"=="21" set "SAHNE=fire" & goto SCENE_GO
if "%SAHNE_SEC%"=="22" set "SAHNE=rain" & goto SCENE_GO
if "%SAHNE_SEC%"=="23" set "SAHNE=starfield" & goto SCENE_GO
if "%SAHNE_SEC%"=="24" set "SAHNE=random" & goto SCENE_GO
if "%SAHNE_SEC%"=="25" goto CUSTOM_SCENE
if "%SAHNE_SEC%"=="26" goto SCENE_ALL_TOUR
echo Gecersiz secim!
ping -n 3 127.0.0.1 >nul
goto SCENE_MODE

:CUSTOM_SCENE
echo.
echo .py sahne dosyasini surukle-birak yap (bos Enter = custom_scene_ornek.py):
set "CPATH="
set /p "CPATH=> "
if not defined CPATH (
    set "SAHNE=custom_scene_ornek.py"
) else (
    set "CPATH=%CPATH:"=%"
    set "SAHNE=%CPATH%"
)

:SCENE_GO
call :ASK_OPTIONS
echo.
echo Sahne baslatiliyor: %SAHNE%
%PY% ascii_wallpaper.py --scene "%SAHNE%" --theme %TEMA% --scale %OLCEK% %MOD_FLAG%
echo.
pause
goto MENU

:SCENE_ALL_TOUR
cls
echo === TUM SAHNELERI SIRA ILE IZLE (23 SAHNE x 15 SN - ORIJINAL RENK) ===
echo.
echo Butun secenekler orijinal renkte ve sectigin ayni kalitede 15'er saniye izletilir.
echo.
echo Kalite secin (hepsi bu kalitede gosterilir):
echo   [1] Ultra Yuksek Kalite / Cok Ince Detay (scale 0.75)
echo   [2] Yuksek Kalite / Varsayilan           (scale 1.0)
echo   [3] Orta Kalite / Dengeli                (scale 1.25)
echo   [4] Hizli / Buyuk Nokta                  (scale 1.5)
set "KSEC="
set /p "KSEC=Kalite [2]: "
if errorlevel 1 goto SCENE_MODE
set "KSEC=%KSEC: =%"
set "OLCEK=1.0"
if "%KSEC%"=="1" set "OLCEK=0.75"
if "%KSEC%"=="3" set "OLCEK=1.25"
if "%KSEC%"=="4" set "OLCEK=1.5"
echo.
echo Nerede gosterilsin?
echo   [1] Masaustu Duvar Kagidi (varsayilan)
echo   [2] Normal Pencerede Onizle (ESC ile cik)
set "MSEC="
set /p "MSEC=Secim [1]: "
if errorlevel 1 goto SCENE_MODE
set "MSEC=%MSEC: =%"
set "MOD_FLAG="
if "%MSEC%"=="2" set "MOD_FLAG=--window"
echo.
echo [1/23] sakura'dan baslanarak tum sahneler 15'er sn orijinal renkte oynatiliyor...
echo (Kalite olcegi: %OLCEK% | Tema: original | Cikmak icin Ctrl+C / Ctrl+Shift+Q / ESC)
echo.
%PY% ascii_wallpaper.py --scene all --theme original --scale %OLCEK% --seconds 15 %MOD_FLAG%
echo.
pause
goto MENU

:EXPORT_MODE
cls
echo === ASCII MP4 / GIF DISA AKTAR ===
echo.
echo   [1] Video dosyasini ASCII MP4 / GIF yap
echo   [2] Hazir sahneyi ASCII MP4 / GIF yap
echo   [0] Ana menuye don
echo.
set "EX_SEC="
set /p "EX_SEC=Secim (0-2): "
if errorlevel 1 goto MENU
set "EX_SEC=%EX_SEC: =%"
if "%EX_SEC%"=="0" goto MENU
if "%EX_SEC%"=="1" goto EXPORT_VIDEO
if "%EX_SEC%"=="2" goto EXPORT_SCENE
goto EXPORT_MODE

:EXPORT_VIDEO
echo.
echo Video dosyasini surukle ve Enter'a bas:
set "VPATH="
set /p "VPATH=> "
if not defined VPATH goto MENU
set "VPATH=%VPATH:"=%"
if not exist "%VPATH%" (
    echo [HATA] Dosya bulunamadi!
    pause
    goto MENU
)
set "OUTPATH="
set /p "OUTPATH=Cikti dosya adi (orn. cikti.mp4 veya cikti.gif) [cikti.mp4]: "
if not defined OUTPATH set "OUTPATH=cikti.mp4"
call :ASK_THEME
%PY% ascii_wallpaper.py "%VPATH%" --theme %TEMA% --export "%OUTPATH%"
echo.
pause
goto MENU

:EXPORT_SCENE
echo.
set "SAHNE="
set /p "SAHNE=Sahne adi (sakura/koi/jellyfish/aurora/fractal/blackhole/synthwave/galaxy/ocean/lightning/attractor/life/dna/city/random) [sakura]: "
if not defined SAHNE set "SAHNE=sakura"
set "SURE="
set /p "SURE=Kac saniye kaydedilsin? [8]: "
if not defined SURE set "SURE=8"
set "OUTPATH="
set /p "OUTPATH=Cikti dosya adi (orn. sahne.mp4 veya sahne.gif) [sahne.mp4]: "
if not defined OUTPATH set "OUTPATH=sahne.mp4"
call :ASK_THEME
%PY% ascii_wallpaper.py --scene "%SAHNE%" --theme %TEMA% --seconds %SURE% --export "%OUTPATH%"
echo.
pause
goto MENU

:GUI_MODE
echo.
echo Studio GUI aciliyor...
%PY% ascii_wallpaper.py --gui
goto MENU

:QUICK_TEST
echo.
if not exist "deneme.mp4" (
    echo [HATA] deneme.mp4 bulunamadi!
    pause
    goto MENU
)
echo Kedili ornek video baslatiliyor... (Cikmak icin Ctrl+C veya Ctrl+Shift+Q)
%PY% ascii_wallpaper.py deneme.mp4
echo.
pause
goto MENU

:ASK_OPTIONS
call :ASK_THEME
echo.
echo Karakter boyutu secin:
echo   [1] Ince / detayli (varsayilan 1.0)
echo   [2] Orta (1.25)
echo   [3] Buyuk / okunakli (1.5)
set "OSC="
set /p "OSC=Secim [1]: "
set "OSC=%OSC: =%"
set "OLCEK=1.0"
if "%OSC%"=="2" set "OLCEK=1.25"
if "%OSC%"=="3" set "OLCEK=1.5"
echo.
echo Nerede gosterilsin?
echo   [1] Masaustu Duvar Kagidi (varsayilan)
echo   [2] Normal Pencerede Onizle (ESC ile cik)
set "MSEC="
set /p "MSEC=Secim [1]: "
set "MSEC=%MSEC: =%"
set "MOD_FLAG="
if "%MSEC%"=="2" set "MOD_FLAG=--window"
goto :eof

:ASK_THEME
echo.
echo Renk temasi secin:
echo   [1] Orijinal renkler (varsayilan)
echo   [2] Matrix yesili
echo   [3] Cyberpunk (mor/camgobegi)
echo   [4] Amber (retro terminal)
echo   [5] Buz mavisi (ice)
echo   [6] Ates (fire)
echo   [7] Tek renk beyaz (mono)
set "TSEC="
set /p "TSEC=Tema [1]: "
set "TSEC=%TSEC: =%"
set "TEMA=original"
if "%TSEC%"=="2" set "TEMA=matrix"
if "%TSEC%"=="3" set "TEMA=cyberpunk"
if "%TSEC%"=="4" set "TEMA=amber"
if "%TSEC%"=="5" set "TEMA=ice"
if "%TSEC%"=="6" set "TEMA=fire"
if "%TSEC%"=="7" set "TEMA=mono"
goto :eof
