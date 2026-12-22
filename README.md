# Nitro Max Kayıt Stüdyosu

**Alesis Nitro Max** (USB-B MIDI) + **BFD Player** için özel olarak tasarlanmış, hafif, sade ve koyu temalı Windows davul kayıt, zaman çizelgesi (timeline) düzenleme ve MP3 miksaj uygulaması.

## Öne Çıkan Özellikler

- **İzole Saf Davul Kaydı (Zero Bleed):** `capture-system-or-process-audio` (Windows Per-Process WASAPI Loopback) ile **yalnızca BFD Player**'ın sesini kaydeder. Kayıt sırasında arka planda davulsuz şarkı çalsa bile saf davul kaydına karışmaz.
- **Bağımsız Kaydırma & Kırpma (Timeline Editor):**
  - Hem **Şarkı (Davulsuz Parça)** hem **Saf Davul** klibini fareyle sürükleyerek sağa/sola kaydırın (`-100 / -10 / +10 / +100 ms` ince ayar dahil).
  - Sol/sağ kenar tutamaçlarını sürükleyerek ya da imleçten **`Başı Kırp` / `Sonu Kırp`** butonlarıyla kırpın.
  - Fare tekerleği veya **`− / +`** ile **`1× – 16×`** yakınlaştırıp ritme tam oturtun.
- **MP3 Dışa Aktarma:** **`Birleştir & MP3 Kaydet`** ve **`Saf Davul MP3`** ile yüksek kaliteli `.mp3` çıktısı *(isteğe bağlı WAV / FLAC desteklenir)*.
- **Otomatik Gecikmesiz MIDI Yönetimi:** Windows'ta USB MIDI sürücüsü aynı anda tek programa izin verdiği için varsayılan olarak MIDI **`Kapalı`** gelir ve BFD Player için serbest kalır.
- **BFD Player Hızlı Erişim:** Üst bardaki **`BFD Player`** butonuyla uygulamayı tek tıkla öne getirip kit seçebilirsiniz.
- **Tek Dosya `.exe` Oluşturma:** `exe_yap.bat` ile Python gerektirmeyen bağımsız `NitroMaxKayitStudyosu.exe` üretilebilir.

## Kurulum ve Kullanım

1. **Python 3.10+** kurulu olmalıdır.
2. **`baslat.bat`** dosyasına çift tıklayın *(ilk açılışta `.venv` oluşturur ve paketleri kurar)*.
3. Bağımsız `.exe` oluşturmak isterseniz **`exe_yap.bat`** dosyasına çift tıklayın.

### Önerilen BFD Player Ayarları

1. **BFD Player** → **Ayarlar > Audio**: **Audio Device Type** = **`Windows Audio`** *(Shared Mode — Exclusive Mode ve ASIO izole oturum listesinde görünmez)*.
2. Birkaç kez davula vurup ses geldiğinden emin olun.
3. Uygulamada **`↻`** butonuna basın → **`[İzole] BFD Player ★ Önerilen`** otomatik seçilir.
4. **`Test`** butonuyla seviye çubuğunu doğrulayın, şarkınızı yükleyin ve **`● KAYIT`** butonuna basın.

### Kısayollar

- **`Space`** — Oynat / Durdur
- **Fare tekerleği** — Zaman çizelgesinde yakınlaştır / uzaklaştır
- **Klip gövdesini sürükle** — Sağa / sola kaydır
- **Klip kenarını sürükle** — Baştan / sondan kırp

## Dosya Yapısı

- `baslat.bat` — Windows `PATH` sorunlarına dayanıklı başlatıcı & Python bulucu
- `exe_yap.bat` — PyInstaller ile tek dosya `.exe` derleyici
- `main.py` — DPI destekli uygulama giriş noktası
- `config.py` — Alesis Nitro Max MIDI notaları, sabitler ve tema renkleri
- `midi_engine.py` — İsteğe bağlı USB-B MIDI dinleyici ve `.mid` kaydedici
- `audio_capture.py` — İzole BFD Player / Ses Girişi / Sistem Loopback motoru ve BFD Player odaklayıcı
- `mixer_engine.py` — Kaydırma, kırpma, Peak Limiter, canlı oynatma ve MP3 dışa aktarma motoru
- `app_ui.py` — Koyu temalı çift kanallı zaman çizelgesi arayüzü

## Lisans

Bu proje kişisel kullanım ve paylaşım için hazırlanmıştır.
