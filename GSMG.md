# GSMG Puzzle — araç haritası ve iş akışı

Bu araç kutusunun GSMG bulmacasında kullanılan yapıları **tüm kombinasyonlarıyla**
denemek üzere nasıl kullanılacağını özetler. (Puzzle'da görülen yapılar: spiral
kodlama, sunucu-sha256 geçidi, iç içe AES-256-CBC zarfları `parola=sha256hex(cevap)`,
Beaufort + straddling checkerboard, SHA-256 sayfa adresleme, Bifid + matrixsumlist.)

## Doğrulanmış bulgular (araçla reprodüklendi)

- **Beaufort + DBBI çalışan-anahtarı:**
  `Beaufort(VOZIJBDTIQBRG…, anahtar = dbbibfbhccbeg…abe)` →
  `IN CASE YOU MANAGE TO CRACK THIS THE PRIVATE KEYS BELONG TO HALF AND BETTER HALF AND THEY ALSO NEED FUNDS TO LIVE`.
  (DBBI = 91 karakterlik matrixsumlist harfleri; Beaufort involutif → encode=decode.)
- **İç içe AES-256-CBC zarfları:** `openssl enc -aes-256-cbc -md sha256 -pass pass:sha256hex(cevap)`.
  "OpenSSL AES (enc -pass)" aracı openssl 3.2.3 ile **birebir** uyumludur (Salted__ + EVP_BytesToKey).

## İşleve göre araçlar (bu uygulamada mevcut)

1. **Hash & simetrik şifreleme (zarflar, parola türetme):** SHA-256/MD5/SHA-1/SHA-512
   (+ iterasyon), HMAC, AES (ECB/CBC/… ham+hash anahtar), **OpenSSL AES (enc -pass)**.
2. **Klasik şifreler (ara aşamalar):** Vigenère, Beaufort, Caesar, Bifid, Hill,
   **Straddling checkerboard**, Playfair, Four-square, ADFGVX, Columnar, Scytale…
3. **Kodlama/çözme:** Base64/32/16/58/45/85, A1Z26, **hex↔bayt**, ikili↔ASCII,
   **Taban/hex çevirici** (metin↔hex/ikili/sekizli/ondalık + sayı↔sayı), **Spiral kodlama**,
   harf→rakam→bignum, a/b-ikili.
4. **Metin & kriptanaliz:** frekans, Index of Coincidence, Shannon entropisi,
   İngilizce χ² skoru, **Otomatik analiz (Magic)**.

## Dış araçlar (bu uygulamada yok — ayrı ortamda)

- Bitcoin: secp256k1 priv→adres, hash160+base58check, WIF, BIP39; blockchain explorer/API.
- QR decode (opencv/pyzbar), görsel/piksel analizi (Pillow), spektrogram (scipy).
- Satranç motoru (python-chess/Stockfish). Kitap şifresi metni (Cosmic Duality).

## Tam Brute-Force iş akışı (asıl iş atı)

1. Şifreli metni **Girdi**'ye yaz (ör. bir zarf, VOZIJ bloğu, FAED).
2. Bilinen anahtar/cevap adaylarını **Pano**'ya ekle (ör. `causality`, `matrixsumlist`,
   91-karakter DBBI). "↦ Gen.anahtar" ile genel anahtar da yapabilirsin.
3. **🔨 Tam Brute-Force** → açılan pencerede **denenecek algoritmaları seç** (onay kutuları;
   ör. yalnız "OpenSSL AES" ile zarf kır, ya da yalnız "Anahtarlı klasik" ile Beaufort/Vigenère).
4. Mantık (genişlik-önce BFS, 4 safha): her turda tüm seçili algoritmalar × havuzdaki tüm
   anahtarlar; çıkan her sonuç bir sonraki turun girdisi; her çıktı sonraki turda **anahtar adayı**
   olur; anahtarlı denemelerde **parola=sha256hex(anahtar)** da türetilir (zarf kuralı).
5. **Canlı döküm**'ü izle, istediğinde **⏹ Durdur** (o ana kadar bulunanlar kalır).
6. **Filtre** kutusuna beklenen parçayı yaz (`btc`, `seed`, `HALF`, `PRIVATE`…) — binlerce
   aday içinde anında bul. Bir adaya **tıkla** → tüm akış penceresi (adım adım).

> Not: Keyed brute (Vigenère/Beaufort/…) doğası gereği tesadüfi okunur-benzeri çok aday üretir;
> doğru cevabı filtreyle ya da bilinen bir fragmentle ayıklayın. Eksik olan araç değil, çoğu
> zaman eksik olan tek doğru "okuma kuralı"dır.
