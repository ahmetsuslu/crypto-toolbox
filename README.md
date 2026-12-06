# Kripto Araç Kutusu (Crypto Toolbox)

Literatürdeki klasik ve modern kriptolama/çözme araçlarını tek bir masaüstü
arayüzde toplayan, PySide6 (Qt) tabanlı bir uygulama. Her aracın parametreleri
birbirinden bağımsızdır ve arayüz, seçilen araca göre giriş alanlarını
**otomatik** olarak üretir.

> GSMG puzzle'a özel araç haritası ve iş akışı için: [GSMG.md](GSMG.md)

## Özellikler

- 80+ araç, 8 kategori; soldan seç-çalıştır.
- **Otomatik analiz (Magic):** girdiyi inceler ve tüm çözücüleri (2 adımlı
  zincirler dahil) deneyip en anlamlı sonuçları sıralar; anahtar verilirse
  anahtarlı şifreleri de brute-force eder.
- **Genel anahtar:** anahtar isteyen tüm araçlara tek anahtarı otomatik besler.
- **Pano:** seçili metni sürükle-bırak ile biriktir, yanına not al; diske kaydolur.
- Girdi kısayolları (BÜYÜK/küçük harf, boşluk sil), parametre sıfırlama,
  pencere/oturum durumunun kalıcılığı ve GitHub'dan **güncelleme denetimi**.

## Kurulum (kaynaktan)

```powershell
git clone https://github.com/ahmetsuslu/crypto-toolbox.git
cd crypto-toolbox
python -m pip install -r requirements.txt
python app.py
```

## Hazır çalıştırılabilir (Windows)

[Releases](https://github.com/ahmetsuslu/crypto-toolbox/releases) sayfasından
`CryptoToolbox.exe` dosyasını indirip çift tıklayın (kurulum gerektirmez).

### Kendiniz derlemek

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm --onefile --windowed --name CryptoToolbox --collect-submodules core --collect-submodules gui --paths . app.py
```

Sonuç `dist/CryptoToolbox.exe`.

## Kullanım

1. Soldaki ağaçtan (ya da arama kutusundan) bir araç seçin.
2. Üstteki **Girdi** kutusuna metni yazın.
3. Ortadaki **Parametreler** paneli o araca özel alanları gösterir.
4. **▶ Çalıştır** (veya Ctrl+Enter) ile sonucu **Çıktı** kutusunda görün.
5. **⇅ Çıktıyı girdiye taşı** ile araçları elle zincirleyebilirsiniz.
6. **Canlı** kutusu işaretliyse her değişimde otomatik çalışır.

## Kapsanan araçlar

- **Metin düzenleme:** boşluk sil, kırp, büyük/küçük harf, bul-değiştir (regex),
  karakter filtreleme, satır işlemleri, gruplara böl, Unicode normalleştir.
- **Dönüşüm:** Harf↔rakam eşlemesi, Büyük tamsayı↔bayt, Harf→rakam→büyük
  tamsayı→bayt, iki sembollü ikili (a/b → metin).
- **Analiz:** Otomatik analiz (Magic), frekans, Index of Coincidence,
  Shannon entropisi, Caesar brute-force, İngilizce χ² skoru.
- **Kodlama:** Base64/32/16/58/45/85, İkili, Sekizli, Ondalık, URL, HTML,
  Quoted-Printable, ROT13/47, Mors, Bacon, A1Z26.
- **Klasik:** Caesar, Atbash, Affine, Vigenère, Beaufort, Autokey, Gronsfeld,
  basit yerine koyma, Rail Fence, sütun transpozisyonu, Scytale, Polybius,
  Bifid, Trifid, ADFGVX, Playfair, Four-square, Hill.
- **Bit işlemleri:** XOR (anahtarlı + brute-force), NOT, AND/OR, döndürme,
  mod-256 toplama/çıkarma, ters çevirme.
- **Modern:** AES (ECB/CBC/CFB/OFB/CTR/GCM), DES, 3DES, Blowfish, CAST5,
  RC4, ChaCha20, Salsa20, RSA (PKCS1-OAEP).
- **Özet/Hash:** MD5, SHA-1/224/256/384/512, SHA3, BLAKE2, RIPEMD-160,
  CRC32, Adler-32, SHAKE, HMAC.

## Yeni araç ekleme

`core/ops/` altındaki bir modülde `Operation` alt sınıfı yazıp o modülün
`OPERATIONS` listesine ekleyin. Arayüz, `params()` bildiriminize bakarak
giriş alanlarını kendisi çizer — GUI'ye dokunmanız gerekmez.

```python
class Ornek(Operation):
    name = "Örnek"
    category = "Klasik"
    def params(self):
        return [Param("shift", "Kaydırma", "int", default=1)]
    def run(self, data, p):
        return data  # ...
```

## Lisans

MIT
