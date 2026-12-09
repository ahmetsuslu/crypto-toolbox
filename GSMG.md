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

## Arayüzde GSMG için kısayollar

- **★ GSMG favorileri:** araç ağacının en üstündeki grup; bu belgede geçen araçların
  çoğu varsayılan olarak buradadır. Araca sağ tıklayıp ekle / çıkar (seçim kalıcıdır).
- **🧪 Reçete / işlem ağacı:** çok adımlı bir çözümü (ör. ikili → metin → Base64 → AES)
  kalıcı bir zincir olarak kurun. "+ Kök" yeni kök, "⤷ Alt dal" seçili düğüme çocuk ekler;
  aynı düğüme 2+ çocuk eklemek aynı ara sonucu farklı yollarla denemeyi (dallanma) sağlar.
  Düğüme tıklayınca o adımın girdisi/parametreleri/çıktısı ortada yüklenir.
- **İkili dizi → metin (çok yönlü):** bit matrisini metne çevirir. "Otomatik tespit"
  sembol eşlemesi, bit sayısı/sırası ve matris okuma (satır / sütun / spiral ⟳ ⟲)
  seçeneklerini deneyip en okunur adayları sıralar; bulunan ayar "Manuel" modda tek
  başına uygulanabilir.
- **Spiral kodlama + 🌀 Spiral görünüm:** metin spirali için ızgarayı, okuma yolunu ve
  iki okunuşu gösterir (⟳ / ⟲ arasında geçilebilir).
- **Genel anahtar:** bir aday cevabı/anahtarı tüm anahtarlı araçlara ve reçete
  adımlarına tek seferde bağlar; adımların kendi anahtarı korunur, 🔗 ile tek tek
  çözülebilir (Four-square Anahtar 2, Hill ve RSA alanları hariç).

## İşleve göre araçlar (bu uygulamada mevcut)

1. **Hash & simetrik şifreleme (zarflar, parola türetme):** SHA-256/MD5/SHA-1/SHA-512
   (+ iterasyon), HMAC, AES (ECB/CBC/CFB/CFB8/OFB/CTR/GCM; ham anahtar UTF-8/Hex/Base64 —
   hash-türetilmiş anahtar denemeleri Tam Brute-Force içindedir), **OpenSSL AES (enc -pass)**
   ("Parolayı sha256hex'e çevir" seçeneğiyle zarf kuralı tek tıkla).
2. **Klasik şifreler (ara aşamalar):** Vigenère, Beaufort, Caesar, Bifid, Hill,
   **Straddling checkerboard**, Playfair, Four-square, ADFGVX, Columnar, Scytale…
3. **Kodlama/çözme:** Base64/32/16/58/45/85, A1Z26, **hex↔bayt**, ikili↔ASCII,
   **İkili dizi → metin** (bit matrisi, spiral okuma), **Taban/hex çevirici**
   (metin↔hex/ikili/sekizli/ondalık + sayı↔sayı), **Spiral kodlama**,
   harf→rakam→bignum, a/b-ikili, **Süzme / ayrıştırma** (her N'inci karakter; iç içe
   geçmiş dizileri ayırma).
4. **Metin & kriptanaliz:** frekans, Index of Coincidence, Shannon entropisi,
   İngilizce χ² skoru, **Otomatik analiz (Magic)** (yalnız anahtarsız çözücü zincirleri;
   anahtarlı denemeler Tam Brute-Force'tadır).

## Dış araçlar (bu uygulamada yok — ayrı ortamda)

- Bitcoin: secp256k1 priv→adres, hash160+base58check, WIF, BIP39; blockchain explorer/API.
- QR decode (opencv/pyzbar), görsel/piksel analizi (Pillow), spektrogram (scipy).
- Satranç motoru (python-chess/Stockfish). Kitap şifresi metni (Cosmic Duality).

## Tam Brute-Force iş akışı (asıl iş atı)

1. Şifreli metni **Girdi**'ye yaz (ör. bir zarf, VOZIJ bloğu, FAED).
2. Bilinen anahtar/cevap adaylarını **Pano**'ya ekle (ör. `causality`, `matrixsumlist`,
   91-karakter DBBI). "↦ Gen.anahtar" ile genel anahtar da yapabilirsin (kutu işaretliyse
   o da aday olur).
3. **🔨 Tam Brute-Force** → açılan pencerede **denenecek algoritma ailelerini seç** (onay
   kutuları; ör. yalnız "OpenSSL AES" ile zarf kır, ya da yalnız "Anahtarlı klasik" ile
   Beaufort/Vigenère) ve **▶ Başlat**'a bas. Pencere aramayı kendiliğinden başlatmaz;
   aile seçimi arama sürerken kilitlidir, aynı oturumdaki sonraki pencerede hatırlanır.
4. Mantık (genişlik-önce BFS, 4 safha): her turda tüm seçili algoritmalar × havuzdaki tüm
   anahtarlar; çıkan her sonuç bir sonraki turun girdisi; her turun kısa okunur çıktıları
   sonraki turda **anahtar adayı** olur; anahtarlı denemelerde md5/sha256-türetilmiş
   anahtarlar ve **parola=sha256hex(anahtar)** da denenir (zarf kuralı).
5. **Canlı döküm**'ü izle, istediğinde **⏹ Durdur** (o ana kadar bulunanlar kalır).
   Durum satırı bitiş nedenini söyler (tam tarandı / kullanıcı durdurdu / güvenlik sınırı).
6. Sonuçlar iki bölümdedir: **OLASI ÇÖZÜMLER** (İngilizce-benzeri) ve **DİĞER OKUNUR
   ÇIKTILAR** (İngilizce olmayan ama okunur: anahtar, hex, kısa belirteç…; sıra okunurluğa
   ve adım sayısına göredir, yüzde bir olasılık değildir).
7. **Filtre** kutusuna beklenen parçayı yaz (`btc`, `seed`, `HALF`, `PRIVATE`…) — iki
   bölümde de arar, binlerce aday içinde anında bulur. Uzun listeler sayfalanır
   ("sonrakiler ▸ / ◂ öncekiler"); aday metni hiçbir zaman kısaltılmaz. Bir adayın puanına ya da
   satır sonundaki «akış ›» işaretine **tıkla** → tüm akış penceresi (adım adım). "Sonuçları kopyala" filtreye uyan tüm adayları düz
   metin olarak kopyalar.

> Not: Keyed brute (Vigenère/Beaufort/…) doğası gereği tesadüfi okunur-benzeri çok aday üretir;
> doğru cevabı filtreyle ya da bilinen bir fragmentle ayıklayın. Eksik olan araç değil, çoğu
> zaman eksik olan tek doğru "okuma kuralı"dır.
