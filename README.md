# Kripto Araç Kutusu (Crypto Toolbox)

Literatürdeki klasik ve modern kriptolama/çözme araçlarını tek bir masaüstü
arayüzde toplayan, PySide6 (Qt) tabanlı bir uygulama. Her aracın parametreleri
birbirinden bağımsızdır ve arayüz, seçilen araca göre giriş alanlarını
**otomatik** olarak üretir.

> GSMG puzzle'a özel araç haritası ve iş akışı için: [GSMG.md](GSMG.md)

## Özellikler

- **106 araç, 9 kategori** (Metin düzenleme, Dönüşüm, Analiz, Kodlama, Klasik,
  Bit işlemleri, Modern şifreler, Özet / Hash, Kripto para (Bitcoin)); soldan seç-çalıştır.
- **Araç arama:** Türkçe harf ve aksan duyarsız (`ikili` = `İKİLİ`, `vigenere` =
  `Vigenère`, `kirp` = `Kırp`); en az 3 harflik kelime başı sorgu kategori adında da
  arar (`ozet`, `klasik` → o kategorinin tüm araçları).
- **Favoriler | Tümü:** araç listesinin üstündeki anahtar iki görünüm arasında geçer
  (sayaçlarıyla); kategoriler açılıp kapanır ve durumu kalıcıdır. Araca sağ tıklayıp
  "★ GSMG favorilerine ekle / ☆ … çıkar"; listeyi yeniden kurmaz, kaydırma yerinde kalır.
  Arama kutusunda Enter ilk aracı açar, Shift+Enter reçeteye ekler, Aşağı ok listeye
  geçer; listede Enter açar, Insert reçeteye ekler. Liste daraltılmışken (F7) Ctrl+K
  **Hızlı ekle** kutusunu açar.
- **🧪 Reçete / işlem ağacı:** araçları zincirleyip dallandırın. "+ Kök" yeni kök adım,
  "⤷ Alt dal" seçili düğüme çocuk ekler (bir düğüme 2+ çocuk = dal); araç listesindeki
  **+** ve reçetedeki araç seçici (Türkçe duyarsız tamamlama; Enter hedefe alt adım ekler)
  da ekler. Açık aracı eklerken ekrandaki parametreler, başka aracı eklerken o aracın son
  kullanılan parametreleri gelir. Çocuk düğümün girdisi ebeveyninin çıktısıdır.
  - Ağaç iki sütunludur: **Adım** (yön, anahtar ve varsayılandan farklı ayarlar; uzun
    değerin tamamı ipucunda) ve **Çıktı** (eş aralıklı; 4 096 karaktere kadar, fazlası
    için toplam uzunluk notu — tamamı ortadaki Çıktı'dadır). "…" ile kısaltma yoktur.
  - Düzenleme: **Çoğalt** (Ctrl+D; dalıyla çoğaltma menüde), **Üste ekle** (Ins),
    **Sil** yalnız adımı siler (Del; alt adımlar yukarı bağlanır), **Dalıyla sil**
    (Shift+Del), **Devre dışı bırak** (adım atlanır, üstü çizili görünür), Alt+↑ / Alt+↓
    taşır. Reçete panelinde **Ctrl+Z / Ctrl+Y** her düzenlemeyi geri alır / yineler
    (50 adım; parametre yazımı tek kayıt). "Reçeteyi boşalt…" da geri alınabilir.
  - **Anahtar adaylarıyla dallandır…:** anahtarlı bir adımı, Pano'daki anahtar
    adaylarından listede seçtiklerinizin her biriyle kardeş dal olarak çoğaltır (en çok 20;
    isteğe bağlı alt dalıyla). **Kardeşleri
    karşılaştır / Bu dalın yapraklarını karşılaştır** sonuçları tek tabloda gösterir.
  - Magic raporunun altına adım eklenmez: bir adayı seçip **Reçete olarak aç** ile o
    adayın adımları reçeteye kurulur (Tam Brute-Force adaylarında da aynı eylem vardır).
    İkili dizi otomatik adaylarında **Uygula** o ayarı araca yazar.
  - Hata veren düğümün alt dalı çalışmaz: hatalı adım ⚠ ile, çalışmayan alt adımlar
    soluk "(üst adım hatalı — çalışmadı)" notuyla görünür; hata metni ve ipucu Çıktı'nın
    altındaki **hata bandında** çıkar ("Hatayı kopyala").
  - **Görünüm > Reçete konumu:** Altta / Yanda / Ayrı pencere. Reçete kalıcıdır.
- **Girdi/çıktı istatistik satırı:** her kutunun altında karakter / harf / rakam /
  boşluk / satır / benzersiz karakter sayısı ve en sık karakter.
- **★ Otomatik analiz (Magic):** hızlı ve etkileşimli ilk analiz; Tam Brute-Force'un hafif
  kardeşidir. Arka planda çalışır: yazarken pencere donmaz, çıktının üstündeki şerit
  ilerlemeyi gösterir (**Durdur** o ana kadar bulunanları bırakır).
  - **Zincirler:** girdi kodlama çözücülerinden (Base64/32/16/58/45/85, ikili, sekizli,
    ondalık, Mors, A1Z26, a/b-ikili, harf→rakam→bayt…) ve ek adımlardan (URL, HTML
    varlıkları, Quoted-Printable, **Sıkıştırma aç**, **Base36**, **Base62**, ters çevrilmiş
    Base64) geçirilir; her dal bir sonraki katmanda genişletilir. Zincir derinliği 1–20
    (varsayılan 3). Her katmanda umut verici ara sonuçlar önce açılır.
  - **Uç adımlar:** kaydırmalı şifreler (ROT13/Atbash/Caesar) ile Ters çevir, Affine, tek
    bayt XOR, Rail Fence, Scytale, Spiral ve İkili dizi en umut verici düğümlerde denenir;
    her aileden yalnız en iyi k varyant (varsayılan 2) tutulur.
  - **Anahtarlı katman:** anahtar alanı genel anahtara bağlıdır. Anahtar (ve seçiliyse
    Pano'da "anahtar adayı" işaretli maddeler) Vigenère, Beaufort, Autokey, Playfair, Bifid,
    Gronsfeld, XOR, AES ve OpenSSL ile girdiye ve en iyi birkaç ara sonuca hafifçe denenir.
    Genel anahtar ya da işaretli Pano maddesi değişince Magic yazım durunca yeniden çalışır.
    Pano anahtarları geçicidir: hiçbir kayda yazılmaz. Tam arama Tam Brute-Force'tadır.
  - **Puan:** anlam puanı İngilizce, Türkçe ya da bilinen biçimden (64 haneli hex, Bitcoin
    adresi/WIF, bech32, URL, JSON, kod) en yükseğini alır. Eşiği geçenler **ADAYLAR**'da,
    okunur ama eşiğin altında kalanlar **DİĞER OKUNUR ÇIKTILAR**'da listelenir; hiçbiri
    silinmez. Puanın ipucunda dökümü, anahtarlı adayda `[anahtar: K · kaynak]` görünür.
  - **Bütçe:** süre sınırı (varsayılan 3 sn) ve düğüm bütçesi ayrı sınırlardır; hangisi
    önce dolarsa profil nedenini yazar ve şeritte **Bütçeyi 2× artır** çıkar. Bütçe, uç adım
    ve anahtarlı katman ayarları parametre panelinin katlanmış **Gelişmiş** bölümündedir.
  - **Adaydan sonraki adım:** bir aday seçilince Girdiye taşı / Pano'ya / Kopyala o adaya
    uygulanır; puanına ya da «akış ›» işaretine tıklayınca **Çözüm akışı** açılır. Sağ tık
    menüsünde ayrıca: **Bu adaydan Magic'e devam et** (sonuç yeni girdi olur; önceki zincir
    çıktının üstünde görünür ve "Reçete olarak aç"ta birleşir), **Genel anahtar yap**,
    **Pano'ya anahtar adayı olarak ekle**, **Bu adayı araca gönder** (zincir reçete olur,
    seçilen araç son adımın altına eklenir).
  - **Reçetede:** Magic düğümü düğüm bütçesiyle çalışır (sonuç makine yükünden bağımsız) ve
    aynı girdi + ayar için önbellekten döner.
- **Bilinen biçim imzaları (v1.31):** girdi ya da bir ara çıktı literatürde imzası bilinen bir
  biçimse (ör. `U2FsdGVkX1…` = OpenSSL/CryptoJS `Salted__`, PGP/age armor, Fernet, JWT/JWE,
  Ansible Vault, BIP38 `6P…`, Electrum `BIE1`, ZIP/7z/RAR, gzip/zlib/bzip2/xz, bcrypt/Argon2
  özetleri) Magic profili adını, ima ettiği şifre/KDF'yi ve gerekeni yazar ("Biçim: …").
  - **Sonraki aşama:** çözülen bir adayın içinde başka bir şifreli blok, sıkıştırılmış veri ya da
    ödül (WIF, xprv, 64 hex) varsa aday "⤷ sonraki aşama: …" satırını alır; şifreli blok için
    puana küçük bir katkı eklenir (zincirin sonu bulunduysa katkı kalkar).
  - **Blok çıkar:** gömülü blok yeni **Blok çıkar (bilinen biçim)** aracıyla ayrı bir ara sonuç
    olur. Magic, çözdüğü bir katmanın içindeki şifreli bloğu çıkarıp anahtar havuzuyla (anahtar
    alanı + işaretli Pano maddeleri) bir kez daha dener; Tam Brute-Force'ta "Gömülü bloklar"
    ailesi aynı işi her derinlikte yapar.
  - **Bu biçimi çöz:** adayın sağ tık menüsünde bilinen biçim için çözen araç parametreleri
    dolu olarak açılır; bu uygulamada çözücüsü olmayan biçimler (PGP, age, BIP38…) için dış
    araç önerilir.
  - **OpenSSL:** "OpenSSL AES (enc -pass)" aracı artık `-pbkdf2 [-iter N]` ile üretilmiş veriyi
    de açar; Magic ve Brute `Salted__` gördüklerinde EVP_BytesToKey(md5 — CryptoJS), (sha256) ve
    PBKDF2-SHA256-10000 türetmelerini dener.
  - **v1.31.1:** iç içe katmanlarda anahtar rozeti zincirdeki bütün anahtarları sırasıyla
    gösterir (`ilk · anahtar alanı → ikinci · Pano: not`); OpenSSL dolgu hatası PBKDF2
    seçeneğini önerir.
  - **v1.31.2:** Tam Brute-Force'ta anahtar havuzundaki bir anahtarın yankısı olan çıktı
    (ör. iki XOR adımıyla anahtarın kendi tekrarı `keykeykey…`) artık aday sayılmaz.
  - **v1.32.0 — ipucu birleştirme:** anahtar havuzundaki her iki anahtarın ayraçsız eki de
    (iki sırayla) anahtar olarak denenir: Pano'da `harbor` ve `lantern` işaretliyse
    `harborlantern` ve `lanternharbor` da denenir. Magic'te anahtar alanı + işaretli Pano,
    Tam Brute-Force'ta başlangıç anahtarları birleşir. Önce bütün hedefler tek anahtarlarla,
    sonra birleşiklerle denenir; rozet kaynağı `birleşik: Pano: ilk + Pano: ikinci` gösterir.
  - **v1.33.0 — çoklu parça birleştirme:** birleştirme artık iki parçayla sınırlı değil;
    havuzdaki anahtarların **her sıralı altkümesi** (2'den havuz boyuna kadar, her dizilişte)
    birleştirilip denenir. Böylece Pano'daki ipucu parçaları sırası bilinmeden kurulur
    (`jacque`,`fresco`,`give`,`it`,`…` → `jacquefrescogiveit…` ve tüm diğer dizilişler). Sıralı
    altküme sayısı parça sayısıyla faktöriyel büyüdüğü için üretim bir tavanla sınırlanır
    (Magic 20.000, Tam Brute-Force 200.000); tavan aşılırsa girdi profili/akış bunu bildirir.
- **v1.35.0 — kayıpsız ham baytlar:** şifre çözme ve Base64/Hex/Base58… çözücülerin çıktısında
  UTF-8 olmayan baytlar artık `�` olmaz: her bayt kendi değeriyle korunur, ekranda **Latin-1 harfi
  olarak ayrı renkte** görünür (0xCE → Î; üzerine gelince `ham bayt 0xCE`). Farklı baytlar farklı
  harf olduğu için yerine koyma alfabesi gibi yapılar gözle görülür. Sonraki araçlara (Hex, Base64,
  XOR, AES…) baytlar birebir gider; kopyalama, "Girdiye taşı" ve Pano korur. Çıktı sağ tık menüsünde
  **Hex olarak kopyala** ve **Hex dökümü…** (konum | hex | metin); istatistik satırında ham bayt
  sayısı. Magic/Brute puanlaması eskisiyle aynıdır. Gösterim için metin değiştirilmez: program
  yalnız ham bayt karakterlerini çizen küçük bir yazı tipiyle gelir (`assets/ctb-raw-bytes.ttf`,
  DejaVu Sans Mono'dan türetilmiş; lisansı `assets/ctb-raw-bytes-LICENSE.txt`; üretici
  `tools/make_raw_font.py`) — girdi, çıktı, tablolar ve Pano aynı biçimde gösterir; görünmez
  baytlar (0x80–0xA0, 0xAD) içinde hex değeri yazan küçük kutu olarak çizilir.
- **v1.36.0 — kod sayfası (EBCDIC) ve işaret blokları:** yeni araç **Kod sayfası dönüştür
  (EBCDIC…)**: baytları bir kod sayfasıyla (Windows-1252, Latin-1, …) okuyup başka biriyle
  (EBCDIC 1141/273/037/1140/500/1026/875, IBM 437/850, …) yazar; EBCDIC 1141 (Almanca, €) dahil.
  Harfleri Á/Â/Ç/… gibi işaretlere dönmüş bir blok böylece yeniden harf olur. **Blok çıkar**
  artık metnin içindeki **işaret / ham bayt bloğunu** da (harf, rakam, boşluk içermeyen; ASCII
  dışı payı yüksek) ayırır. Magic böyle bir bloğu görünce çıkarır, yaygın EBCDIC kod
  sayfalarından YALNIZ harf veren olanı seçer, harfleri aday yapar ve anahtar havuzuyla
  (Beaufort, Vigenère…) bir kez daha dener.
- **v1.36.1:** Straddling checkerboard'ın boş sütunları bilinmediği için Magic ve Tam Brute-Force
  artık 0–9 arasındaki **bütün sıralı ikilileri** (90; ör. 1-4 ile 4-1 ayrı tablodur) dener;
  eskiden yalnız 2-6, 0-9, 3-7 deneniyordu. Magic'in anahtarlı katmanına Straddling checkerboard
  eklendi (yalnız rakam girdide çalışır).
- **v1.36.2:** Tam Brute-Force penceresindeki **Anahtar adayları** listesi düzenlenebilir: her satır
  bir anahtar; anahtar ekleyip silip **▶ Başlat / Yeniden çalıştır**'a basınca arama bu listeyle
  yapılır (Pano'yu ve genel anahtarı değiştirmez). Arama sürerken liste kilitlidir.
- **v1.36.3:** Tam Brute-Force penceresinin **Algoritmalar** bölümüne iki ayar: **Anahtarları
  birleştir (ard arda ekle)** — Pano ve anahtar listesindeki anahtarların sıralı birleşimlerini
  denemeyi açar/kapatır — ve **Zincir derinliği** (1–9). İkisi de kalıcıdır ve Başlat'ta okunur.
- **v1.36.4:** Pano'ya **arabellekten yapıştırma**: başka bir yerde kopyaladığınız metni Pano
  odaktayken **Ctrl+V** ile ya da Pano'nun altındaki **Yapıştır** düğmesiyle yeni madde olarak
  ekleyin (notu "Arabellek"). Not kutusunun içindeyken Ctrl+V nota yapıştırır.
- **v1.37.0:** Yeni araç **Metin düzenleme → Konum seç (asal, Fibonacci…)**: sırası asal
  (2, 3, 5, 7, 11…), Fibonacci, kare ya da üçgen sayı olan karakterleri alır veya çıkarır
  (gerisi kalır). Sayım 1'den ya da 0'dan başlatılabilir; boşluklar istenirse sayılmaz.
- **v1.38.0 — Tam Brute-Force kapsamı:** pencere artık açılınca kendiliğinden başlamaz
  (ayarları gözden geçirip **▶ Başlat**'a basın). Algoritmalar 9'dan **13 aileye** çıktı ve
  101 aracın Brute'a uygun olanlarının neredeyse hepsi denenir:
  - **Kodlama çözücüleri:** URL, HTML varlıkları, Quoted-Printable, sıkıştırma açma,
    Base36/62, Z85, ayraçsız sekizli, anahtarsız Polybius, Bacon (her iki sembol eşlemesi),
    iki sembollü ikili (8/7/5 bit), EBCDIC harf blokları, önekli taban (0x/0b/0o), büyük
    tamsayı (10/8 taban, iki bayt sırası), harf→rakam alfabeleri; Base32 dolgusuz, Base85
    `<~ ~>`, `;` ayraçlı ondalık; metindeki **bütün** gömülü bloklar.
  - **Kaydırmalı:** ROT47, Affine, Caesar'ın Base64/Hex veren diğer kaydırmaları.
  - **Yeni — Transpozisyon:** Rail Fence, Scytale, ters çevirme, Süzme, Konum seç.
  - **Yeni — Bayt işlemleri:** tek bayt XOR, ±mod 256, ROL/ROR, NOT.
  - **Anahtarlı klasik:** Vigenère ters yönü (Variant Beaufort), harf dışı ayraçlı Gronsfeld,
    anahtar kelimeden alfabe (yerine koyma), Bifid 5/7/10 periyotları ve anahtarsız Bifid,
    Trifid, Hill, ADFGVX anahtarlı kare, Four-square anahtar ikilileri, her metinde sütun
    transpozisyonu.
  - **AES / OpenSSL / XOR:** CFB/OFB/CTR kipleri, "IV girdinin başında" (artık reçete olarak
    da açılır), hex anahtar; OpenSSL aes-128/192 ve sha1/sha512; hex bayt XOR anahtarı.
  - **İsteğe bağlı (varsayılan kapalı):** eski blok şifreler (DES/3DES/Blowfish/CAST5) ve
    akış şifreleri (RC4/ChaCha20/Salsa20).

  Taramalı adımlar yalnız en iyi 2 sonucu, ağır varyantlar yalnız sizin anahtarlarınızla
  denenir; tarama tahminleri anahtar havuzuna girmez. Ölçümde tek-iki adımlı zincirler yine
  anında, üç adımlı bir zincir 7 yerine 10 saniyede bulundu. Yeni araç seçenekleri: **Bacon** sembolleri,
  blok/akış şifrelerinde **IV/nonce girdinin başında**. Magic (otomatik analiz) değişmedi.
- **v1.41.0 — adres bakiyesi sorgulama:** **Araç → ₿ Adres bakiyesi** penceresi ve adres
  araçlarının çıktısındaki **₿ Bakiye sorgula** düğmesi: adres (ya da WIF / 64 hane özel
  anahtardan türetilen adresler) yapıştırılır, bakiye (BTC), toplam alınan ve işlem sayısı bir
  blok gezgininden alınır — mempool.space, olmazsa blockstream.info. Programın ağa çıkan ilk
  özelliği (otomatik güncelleme dışında); çevrimdışı kullanım etkilenmez. Sorgu adresi dış
  servise gönderir (o servis adrese baktığınızı görebilir); istekte kişisel bilgi yoktur.
  Yalnız mainnet. Yeni bağımlılık yok.
- **v1.40.0 — Bitcoin cüzdan araçları + özel (vanity) adres:** yeni **Kripto para (Bitcoin)**
  kategorisi: **WIF özel anahtar** (WIF ↔ hex), **Özel anahtar → adres** ve **Genel anahtar →
  adres** (P2PKH `1…`, P2SH `3…`, yerel SegWit `bc1…`), **BIP39 tohum / mnemonic** (mnemonic ↔
  512-bit tohum (parola destekli), mnemonic ↔ entropi, doğrulama), **BIP32 HD türetme** (tohum
  ya da xprv'den `m/44'/0'/0'/0/0` gibi yolla alt anahtar; xprv/xpub, adres). secp256k1 saf
  Python (coincurve varsa hızlandırır); yeni bağımlılık yok. **Araç → ₿ Özel adres üret
  (vanity):** belirli bir önekle (ör. `1GSMG…`) başlayan adres arar — ayrı pencerede, zorluk/süre
  tahmini, ilerleme ve Durdur ile; bulunan özel anahtar yalnız ekranda tutulur (güvenlik uyarısı).
  Çözme Doğrulama satırı, çıktı bir özel anahtarsa (WIF/hex) adresini de yazar.
- **v1.39.0 — şifre çözme doğrulaması:** OpenSSL AES, AES, DES, 3DES, Blowfish, CAST5, RC4,
  ChaCha20 ve Salsa20 ile **çözme** yapıldığında Çıktı'nın altında bir **Doğrulama** satırı
  çıkar; Magic ve Tam Brute-Force adaylarının ayrıntısında da çözme adımları için aynı satır
  yazar. Bu şifrelerde doğrulama etiketi (MAC) yoktur, yanlış parola hata vermez; satır,
  gözlenen özelliklerin yanlış anahtarla **tesadüfen** çıkma ihtimalini yaklaşık hesaplar:
  geçerli dolgu uzunluğu (1 bayt = 1/256, tek başına kanıt değil), yazdırılabilir oran,
  entropi, tek alfabeye oturan içerik (hex/Base64/rakam), tanınan imza ya da sağlama
  (WIF, iç içe `Salted__`, dosya başlığı…). Hüküm: kesin sayılır / güçlü / zayıf / tesadüf
  olabilir. AES-GCM'de etiket doğrulandığı için doğrudan kesindir.
- **🔨 Tam Brute-Force:** girdiyi seçilen algoritma ailelerinden (kodlama çözücüleri,
  kaydırmalı, spiral, anahtarlı klasik, straddling checkerboard, XOR, AES, OpenSSL AES)
  genişlik-önce, 4 derinlik boyunca geçirir. Anahtar adayları: Pano'da "anahtar adayı"
  işaretli maddeler + (kutu işaretliyse) genel anahtar; her derinliğin kısa okunur
  çıktıları da sonraki derinlikte anahtar
  adayı olur, anahtardan md5/sha256 türetilmiş anahtarlar ve `parola = sha256hex(anahtar)`
  da denenir. Araç çubuğundan (Ctrl+B) açılan ayrı pencerede arama **hemen başlar**;
  aileleri değiştirip **▶ Başlat** ile yeniden başlatabilirsiniz. Ana pencere çalışmaya
  devam eder. Canlı döküm akar, **⏹ Durdur** o ana kadar bulunanları gösterir.
  Sonuçlar iki bölümdedir: **ADAYLAR** (İngilizce-benzeri) ve **DİĞER OKUNUR
  ÇIKTILAR** (İngilizce olmayan ama okunur: anahtar, hex, kısa belirteç, Türkçe…).
  **Filtre** kutusu iki bölümde de arar. Aday metni hiçbir yerde "…" ile kısaltılmaz;
  uzun listeler sayfalanır ("sonrakiler ▸ / ◂ öncekiler"). "Sonuçları kopyala" filtreye
  uyan TÜM adayları düz metin olarak kopyalar. Bir aday Girdiye, Pano'ya ya da
  **Reçete olarak aç** ile reçeteye gönderilebilir.
- **🌀 Spiral görünüm:** "Spiral kodlama" seçiliyken ayrı pencerede açılır; ızgarayı, spiral okuma yolunu
  (renk sırası, ⟳ / ⟲) ve iki okunuşu gösterir.
- **İkili dizi → metin (çok yönlü):** "Otomatik tespit" modu sembol eşlemesi, bit sayısı,
  bit sırası ve matris okuma (satır / sütun / spiral ⟳ ⟲) seçeneklerinin hepsini deneyip
  en okunur adayları sıralar (tüm adaylar tabloda; **Uygula** o adayın ayarlarını
  parametre paneline yazar); "Manuel" mod tek ayarı uygular.
- **Genel anahtar:** kutu işaretli ve metin boş değilse anahtar/parola alanı olan her
  araca ve reçete adımına **bağ** ile gider: bağlı alan salt okunur olur ve genel anahtarı
  gösterir, alanın yanındaki 🔗 düğmesi bağı çözer (o araç / adım kendi anahtarını kullanır;
  araç seçimi kalıcıdır). Genel anahtar adımın kayıtlı anahtarının üzerine YAZILMAZ: bağ
  çözülünce ya da kutu kapatılınca adım kendi değerine döner. Araç çubuğundaki not bu
  aracın hangi alanına gittiğini söyler; genel anahtarı kullanan reçete adımları
  "(genel)" ile işaretlenir. Gittiği alanlar: klasik anahtarlı şifreler (Vigenère,
  Beaufort, Autokey, Gronsfeld, Bifid, Trifid, Playfair, Polybius, ADFGVX, Sütun
  transpozisyonu, Basit yerine koyma, Straddling checkerboard, **Four-square Anahtar 1**),
  XOR ve AND/OR, HMAC, AES/DES/3DES/Blowfish/CAST5/RC4/ChaCha20/Salsa20 anahtarı ve
  OpenSSL AES parolası. **Gitmediği alanlar:** Four-square Anahtar 2, Hill (anahtar
  matris) ve RSA (PEM anahtar) — bunlar elle girilir.
- **Parametre paneli:** seçime göre etkisiz kalan alanlar gizlenir ("8 ayar bu seçimde
  etkisiz olduğu için gizli — Mod: Manuel ile açılır"); hatalı alan işaretlenir.
- **Çıktıda arama ve seçim:** Ctrl+F arama çubuğunu açar (F3 / Shift+F3 sonraki /
  önceki); **Satır kaydır** (Görünüm) kalıcıdır. Çıktıda metin seçiliyken Kopyala,
  Pano'ya ve Girdiye taşı yalnız seçimle çalışır ("Seçimi kopyala"…).
- **📌 Pano:** girdiden/çıktıdan seçili metni "Pano'ya" düğmesiyle ya da sürükle-bırak ile
  biriktirin. "Pano'ya" düğmesiyle ya da bir adaydan eklenen madde nereden geldiğini (araç
  ve ayarları ya da reçete yolu) not olarak taşır; aynı metin ikinci kez eklenmez (kart
  vurgulanır). Kartlardan **Girdiye**,
  **Anahtar yap** ve "•••" menüsünden açık aracın bir alanına gönderilir. "anahtar adayı"
  işareti Tam Brute-Force ve dallandırmada kullanılır. Silinen madde durum çubuğundaki
  **Geri al** ile döner. Başlık madde ve anahtar adayı sayısını gösterir. Diske kaydolur.
- **Sabit metin** aracı: girdiden bağımsız, yazılan metni döndürür (reçetede bir ara
  sonucu sabitlemek için).
- **Görünüm:** **Tema** (Sistem / Açık / Koyu), girdi ve çıktı yazı boyutu (Ctrl+tekerlek,
  Ctrl++ / Ctrl+- / Ctrl+0); ikisi de kalıcıdır.
- Girdi kısayolları (BÜYÜK/küçük harf, boşluk sil; Ctrl+Z ile geri alınır), parametre
  sıfırlama, pencere/oturum durumunun kalıcılığı (bkz. *Gizlilik / kalıcı veri*) ve
  GitHub'dan **güncelleme denetimi**.
- Yakalanmamış bir hata olursa "Beklenmeyen hata" uyarısı çıkar ve ayrıntı `error.log`
  dosyasına yazılır.

## Kurulum (kaynaktan)

```powershell
git clone https://github.com/ahmetsuslu/crypto-toolbox.git
cd crypto-toolbox
python -m pip install -r requirements.txt
python app.py
```

## Hazır çalıştırılabilir (Windows)

[Releases](https://github.com/ahmetsuslu/crypto-toolbox/releases) sayfasında iki dosya var:

- **`CryptoToolbox-Setup.exe` (önerilen):** kurulum sihirbazı. Yönetici izni istemez, programı
  kendi hesabınıza kurar, Başlat menüsüne "Kripto Araç Kutusu" kısayolunu ekler (masaüstü
  simgesi isteğe bağlı). Ayarlar → Uygulamalar'dan kaldırılabilir; yeni sürümün kurulumu
  eskisinin üzerine kurulur. Ayarlar ve Pano kullanıcı profilinde durduğu için güncelleme ve
  kaldırma bunlara dokunmaz.
- **`CryptoToolbox.exe`:** taşınabilir sürüm; indirip çift tıklayın (kurulum gerektirmez).

Dosyalar kod imzalı olmadığından Windows SmartScreen ilk açılışta "Windows bilgisayarınızı
korudu" diyebilir: **Ek bilgi → Yine de çalıştır**.

### Otomatik güncelleme (v1.34.0+)

**Yardım → Güncellemeleri denetle** (ya da açılıştaki denetimden sonra durum çubuğundaki
"🔔 Yeni sürüm — güncelle" bağlantısı) yeni sürüm varsa "Şimdi güncelle" önerir:

- Kurulu sürüm kurulum dosyasını indirir, sessizce eskisinin üzerine kurar ve programı yeniden
  açar; taşınabilir exe yeni exe'yi indirip kendi yerine koyar ve yeniden açılır (eski dosya
  `CryptoToolbox.exe.old` olarak kalır, sonraki açılışta silinir).
- Dosya bilgisi yalnız bu deponun GitHub sürüm kaydından alınır; indirilen dosyanın boyutu ve
  **SHA-256 özeti** sürüm kaydındaki özetle eşleşmezse dosya silinir ve hiçbir şey çalıştırılmaz.
- Ayarlar ve Pano kullanıcı profilinde durduğu için güncellemeden etkilenmez. Kaynaktan
  (`python app.py`) çalışırken otomatik güncelleme yoktur, sürüm sayfası açılır.
  `CRYPTO_TOOLBOX_NO_UPDATE=1` denetimi tamamen kapatır.
- Güncelleyici v1.34.0 ile geldi: daha eski sürümler bir kez elle güncellenmelidir.
- **v1.34.1:** kurulum, programın kendi süreçleri tamamen kapandıktan sonra başlar (açık kalan
  bir süreç kurulumu iptal ettirmesin); kurulum yine de iptal olursa eski program yeniden açılır
  ve "Güncelleme kurulamadı" bildirir.
- **v1.34.2:** yeni sürüm, GitHub'daki **en son yayın** kaydından okunur (depodaki `VERSION`
  dosyası önbellek yüzünden birkaç dakika eski kalabiliyordu ve sürüm dosyaları yüklenmeden
  önce değişiyordu). Kurulum dosyası, açık programı (tek dosyalık exe'nin iki süreciyle birlikte)
  kendisi kapatır — elle kurulumda önce sorar; "uygulamalar kapatılamadı" hatası çıkmaz. Başka
  klasördeki taşınabilir kopyalara dokunulmaz.

### Kendiniz derlemek

Derleme tarifi depodaki `CryptoToolbox.spec` dosyasıdır (tek dosya, pencereli exe;
`assets/icon.ico` simgesi dahil):

```powershell
python -m pip install pyinstaller
python -m PyInstaller --noconfirm CryptoToolbox.spec
```

Kurulum dosyası [Inno Setup 6](https://jrsoftware.org/isinfo.php) ile `installer/CryptoToolbox.iss`
betiğinden üretilir (önce exe derlenmiş olmalı; çıktı `dist/CryptoToolbox-Setup.exe`):

```powershell
& "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe" installer\CryptoToolbox.iss
```

Sonuç `dist/CryptoToolbox.exe`. (Komut satırı bayraklarıyla `app.py`'yi doğrudan
derlemeyin: spec dosyası yeniden üretilir ve simge pakete girmez.)

## Testler

Testler standart `unittest` ile yazılmıştır (ek paket gerekmez). Proje kökünden:

```powershell
python -m unittest discover -s tests -t .
```

Testler yalıtılmış çalışır: geçici bir veri klasörü (`CRYPTO_TOOLBOX_HOME`), ekransız Qt
ve kapalı güncelleme denetimi kullanır; gerçek ayarlarınıza ve panonuza dokunmaz. Gerçek
`openssl` ile karşılaştırma yapan testler, `openssl` PATH'te yoksa atlanır.

## Kullanım

1. Soldaki ağaçtan (ya da arama kutusundan) bir araç seçin. Üstteki araç çubuğunda Çalıştır (Ctrl+Enter), Yazarken çalıştır, genel anahtar, Tam Brute-Force ve Pano durur. Menüler: **Araç, Düzen, Reçete, Görünüm, Yardım**; **Görünüm** menüsünden Pano (F9) gizlenir, araç listesi (F7) daraltılır, satır kaydırma açılır/kapanır, yerleşim sıfırlanır.
2. Üstteki **Girdi** kutusuna metni yazın.
3. Ortadaki **Parametreler** paneli o araca özel alanları gösterir.
4. **▶ Çalıştır** (veya Ctrl+Enter) ile sonucu **Çıktı** kutusunda görün.
5. **⇅ Çıktıyı girdiye taşı** ile araçları elle zincirleyebilir ya da kalıcı bir zincir
   için **Reçete / işlem ağacı**'nı kullanabilirsiniz.
6. Araç seçimi ve parametre değişimi her zaman yeniden çalıştırır; **Yazarken çalıştır**
   (Ctrl+L) açıksa girdi metni değiştikçe de çalışır. Kapalıyken girdi değişince Çıktı
   başlığında "güncel değil — Ctrl+Enter" rozeti çıkar; durum çubuğu iki modu da gösterir.
7. Hata olunca çıktı boş kalır, hata metni ve ipucu Çıktı'nın altındaki bantta görünür.

**Klavye kısayolları:** Ctrl+Enter çalıştır · Ctrl+Shift+Enter aracı reçeteye ekle ·
Ctrl+L Yazarken çalıştır · Ctrl+B Tam Brute-Force · Ctrl+K araç ara · Ctrl+G genel anahtar ·
Ctrl+F çıktıda ara · Ctrl+Shift+G çıktıyı girdiye taşı · Ctrl+Shift+P Pano'ya ·
Ctrl+Shift+C çıktıyı kopyala · F7 araç listesi · F9 Pano · Ctrl++ / Ctrl+- / Ctrl+0 yazı
boyutu · Esc aramayı temizle / adım modundan çık. Reçete ağacında: Ctrl+D çoğalt, Ins
üste ekle, Del adımı sil, Shift+Del dalıyla sil, Alt+↑ / Alt+↓ taşı; reçete panelinde
Ctrl+Z / Ctrl+Y geri al / yinele.

## Kapsanan araçlar

- **Metin düzenleme:** boşluk sil, fazla boşlukları birleştir, kırp, büyük/küçük harf
  (Türkçe I↔ı / İ↔i seçeneğiyle), bul-değiştir (regex), karakter silme/tutma, satır
  işlemleri, satırları filtrele (içeren / içermeyen / regex), gruplara böl,
  süzme / ayrıştırma (her N'inci karakter, iç içe akışları ayırma), Unicode normalleştir.
- **Dönüşüm:** Harf↔rakam eşlemesi, Büyük tamsayı↔bayt, Harf→rakam→büyük
  tamsayı→bayt (tek adım), iki sembollü ikili (a/b → metin), İkili dizi → metin
  (çok yönlü; otomatik tespit), Spiral kodlama (⟳ / ⟲), Taban / hex çevirici
  (metin↔hex/ikili/sekizli/ondalık ve sayı↔sayı; `0x`/`0b`/`0o` önekleri).
- **Analiz:** Otomatik analiz (Magic), frekans, Index of Coincidence,
  Shannon entropisi, Caesar brute-force, İngilizce χ² skoru.
- **Kodlama:** Base64/32/16/58/45, Base36, Base62, ASCII85/Base85/Z85, İkili, Sekizli,
  Ondalık, URL, HTML, Quoted-Printable, Sıkıştırma aç (gzip/zlib/bz2/xz/deflate), ROT13/47,
  Mors, Bacon, A1Z26.
- **Dönüşüm (ek):** Blok çıkar (bilinen biçim) — metnin içindeki imzası bilinen bloğu çıkarır.
- **Klasik:** Caesar, Atbash, Affine, Vigenère, Beaufort, Autokey, Gronsfeld,
  basit yerine koyma, Rail Fence, sütun transpozisyonu, Scytale, Polybius,
  Bifid, Trifid, ADFGVX, Playfair, Four-square, Hill, Straddling checkerboard.
  - **Straddling checkerboard:** tahta ya anahtar + iki boş sütunla kurulur ya da
    **Tablo** alanına satır satır yazılır: üst satırda 10 hücre (boş sütunlar `.`, `-` ya
    da `—` ile; hücreler bitişik ya da boşlukla ayrılmış yazılabilir), her boş sütun rakamı
    için bir satır (`1: …` gibi önek isteğe bağlı; `0123456789`
    başlık satırı atlanır). Kompakt anahtarda `.` ve `/` kullanılmayan hücreyi tutar
    (`ETAONRISBCDFGHJKLMPQUVWXYZ./` gibi, boş sütunlar 2 ve 6). Kullanılmayan hücre çıktıda hiç görünmez; Decode
    bilinmeyen kod için `?` yazar, Encode tahtada olmayan karakteri atar.
- **Bit işlemleri:** XOR (anahtarlı + tek bayt brute-force), NOT, AND/OR, döndürme,
  mod-256 toplama/çıkarma, ters çevirme.
- **Modern:** AES (ECB/CBC/CFB/CFB8/OFB/CTR/GCM), DES, 3DES, Blowfish, CAST5
  (ECB/CBC/CFB/CFB8/OFB/CTR), RC4, ChaCha20, Salsa20, RSA (PKCS1-OAEP),
  **OpenSSL AES (enc -pass)**.
  - **CFB** tam blok geri beslemedir (OpenSSL `-cfb` ile uyumlu); 8 bitlik CFB
    **CFB8** seçeneğindedir. **CTR**'de IV'nin tamamı başlangıç sayacıdır (OpenSSL `-iv`
    ile aynı; IV blok boyunda olmalı).
  - **Giriş/Çıkış formatı** varsayılanı **Oto (yöne göre)**: Encrypt'te UTF-8 → Base64;
    Decrypt'te girdi tümüyle geçerli Hex ise Hex, değilse Base64 okunur, çıktı UTF-8
    (geçerli UTF-8 değilse Hex). Bilinen sınır: yalnız 0-9/a-f hanelerinden oluşan (ya
    da `0x` ile başlayıp hex haneleriyle süren) kısa bir Base64 şifreli metin Oto'da Hex
    sayılır; böyle bir girdide formatı elle Base64 seçin.
  - **Dolgu geçersizse hata ver** (blok şifreler ve OpenSSL AES): yanlış
    anahtar/parola/IV ile çözmede çöp çıktı yerine "Dolgu geçersiz…" hatası verir;
    ham çıktıyı görmek için kapatın.
  - **OpenSSL AES (enc -pass):** `openssl enc -aes-256-cbc -md sha256 -pass pass:…`
    ile uyumlu (`Salted__` + EVP_BytesToKey). Yalnız EVP_BytesToKey desteklenir;
    `-pbkdf2` / `-iter` ile üretilmiş veri çözülemez.
- **Özet/Hash:** MD5, SHA-1/224/256/384/512, SHA3-256/512, BLAKE2b/2s, RIPEMD-160,
  SM3, CRC32, Adler-32, HMAC; "Hash (tüm algoritmalar)" ile SHAKE ve diğerleri.

## Gizlilik / kalıcı veri

Uygulama oturumu geri yükleyebilmek için aşağıdakileri **şifrelemeden, düz metin olarak**
saklar. Anahtar/parola alanları maskelenmez ve kalıcılıktan hariç tutulmaz; gerçek bir
özel anahtar ya da parola ile çalıştıysanız bunu göz önünde bulundurun.

| Ne | Nerede |
|---|---|
| Pencere/bölme durumu, reçete konumu, araç listesi görünümü ve kapalı kategoriler, tema, yazı boyutu, Yazarken çalıştır ve genel anahtar kutusu, genel anahtar bağı çözülmüş araçlar, satır kaydırma, **genel anahtar metni**, son araç ve **son aracın parametreleri** ve **her aracın son kullanılan parametreleri** (anahtar/parola dahil), ayrı reçete penceresinin konumu, seçili reçete düğümü, **girdi ve çıktı metni**, **reçete ağacı** (her düğümün tüm parametreleri: AES/HMAC anahtarı, OpenSSL parolası, RSA PEM dahil), GSMG favorileri | Windows kayıt defteri: `HKCU\Software\CryptoToolbox\CryptoToolbox` |
| Pano maddeleri ve notları | `%USERPROFILE%\.crypto_toolbox\pinboard.json` (bozuk dosya bulunursa aynı klasörde `pinboard.json.bak` / zaman damgalı `.bak` yedeği bırakılır; "Panoyu boşalt…" da silmeden önce aynı yedeği alır) |
| İlk açılışta (v1.27.0 ve sonrası) bir kez alınan ayar yedeği — yukarıdaki kayıt defteri değerlerinin kopyası, anahtar/parola içerebilir | `%USERPROFILE%\.crypto_toolbox\settings_backup.json` (taşınabilir kipte o klasörde; silinmesi güvenlidir) |
| Beklenmeyen hata dökümleri (girdi/anahtar parçaları içerebilir) | `%USERPROFILE%\.crypto_toolbox\error.log` (1 MB'ı aşınca `error.log.old`) |

Girdi, çıktı ve reçete kaynağı metni 500 000 karakteri aşarsa kaydedilmez.

**Taşınabilir kip:** `CRYPTO_TOOLBOX_HOME` ortam değişkeni bir klasörü gösteriyorsa
tüm kalıcı veri o klasöre yazılır (`settings.ini`, `pinboard.json`, `error.log`);
kayıt defteri kullanılmaz.

**Güncelleme denetimini kapatmak:** `CRYPTO_TOOLBOX_NO_UPDATE=1` ortam değişkeni
açılıştaki ve menüdeki GitHub denetimini (tek ağ çağrısı) devre dışı bırakır.

**Temizlemek** (önce uygulamayı kapatın; kapanışta durum yeniden yazılır):

```powershell
Remove-Item -Recurse -Force "HKCU:\Software\CryptoToolbox"
Remove-Item -Recurse -Force "$env:USERPROFILE\.crypto_toolbox"
```

Taşınabilir kipte yalnız `CRYPTO_TOOLBOX_HOME` klasöründeki dosyaları silmeniz yeterlidir.


Otomatik analizin anahtarlı katmanına giren Pano anahtarları geçicidir: toolParams'a ya da reçete kaydına yazılmaz; Magic'in diğer ayarları (derinlik, anahtar kaynağı, bütçe ve Gelişmiş ayarlar) son aracın parametreleriyle birlikte saklanır.
## Önceki sürümlerden farklar (kayıtlı reçeteleri etkileyebilir)

- **AES/DES/3DES/Blowfish/CAST5 — CFB:** artık tam blok CFB. Eski "CFB" çıktısı için modu
  **CFB8** yapın.
- **CTR:** IV'nin tamamı sayaçtır; eski sürümle (IV'nin ikinci yarısı sıfır değilken)
  üretilmiş CTR verisi farklı çözülür. IV blok boyunda değilse hata verilir.
- **Dolgu geçersizse hata ver:** yeni eklenen düğümde ve yeni seçilen araçta açık; bu
  seçenek yokken kaydedilmiş reçete düğümleri ve son araç parametreleri açılışta
  **kapalı** yüklenir, yani eski çıktılarını verir.
- **Modern şifrelerde format varsayılanı** "Oto (yöne göre)" oldu; formatı açıkça seçilmiş
  kayıtlı düğümler etkilenmez.
- **ASCII85 / Base85 — Z85:** artık gerçek Z85 (eskiden ASCII85 üretiyordu).
- **Sütun transpozisyonu / ADFGVX:** anahtar büyük/küçük harf duyarsız, boşluk ve
  noktalama sütun sayılmaz; uzunluğu anahtarın katı olmayan metin standart düzensiz sütun
  kuralıyla çözülür; ADFGVX Encode dolgusuz; boş dolgu karakteri = dolgusuz.
- **Polybius / Bifid / Playfair / Four-square:** anahtardaki J artık I sayılır (J içeren
  anahtarlarda kare değişir; DBBI gibi J içermeyen anahtarlar etkilenmez).
- **Klasik şifreler:** ASCII dışı harfler (ş, İ, ç…) değişmeden geçer; harf/rakam içermeyen
  anahtar artık girdiyi aynen döndürmek yerine hata verir.
- **XOR / AND-OR:** varsayılan anahtar boş (anahtar girilene ya da genel anahtar gelene
  kadar hata). Kayıtlı anahtarlar etkilenmez.
- **Base64 formatı:** URL-güvenli alfabe (`-` `_`) her zaman kabul edilir, alfabe dışı
  karakter sessizce atılmak yerine hata verir.
- **Taban / hex çevirici:** sekizli → Metin gerçekten sekizli okur; açık tabanda yalnız o
  tabanın öneki kabul edilir; → Metin'de ondalık/sekizli belirteç 0–255 dışında hata verir;
  önekli hex/ikili belirteç hanelerine göre birden çok bayta açılır.
- **Büyük tamsayı ↔ bayt (Decode):** taban dışı karakterler (eksi, nokta, harf…) sessizce
  atılmak yerine hata verir.
- **İkili dizi → metin:** hatalar sonuç metni değil hatadır; reçetede alt düğümler
  çalışmaz.
- **Mors / A1Z26 / Süzme / Büyük-küçük harf:** Mors Encode kelimeler arasına ` / `
  koyar; A1Z26 Encode yalnız A–Z kodlar; Süzme'de offset ≥ N artık mod alınmaz; "Cümle"
  her cümlenin ilk harfini büyütür.
- **Genel anahtar (v1.28.0):** artık adımların kayıtlı anahtarına yazılmaz, bağla
  uygulanır. v1.28.0'da genel anahtara bağlı eklenen adımlar eski bir sürümde açılırsa
  kendi kayıtlı (varsayılan) anahtarlarıyla çalışır. v1.27.0 ve öncesinde kaydedilmiş
  adımlar bağsız açılır, yani eski sonuçlarını verir. Four-square'in Anahtar 1 alanı
  artık genel anahtarı alır.
- **Hata çıktısı:** hata artık "[HATA] …" metni olarak Çıktı'ya yazılmaz; çıktı boş kalır,
  hata bantta görünür.
- **Devre dışı adım (v1.29.0):** devre dışı bırakılan adım reçetede kayıtlıdır. Reçete
  v1.28.0'da açılırsa adım yine atlanır ama bunu gösteren bir işaret yoktur; v1.27.0 ve
  öncesi bu adımı çalıştırır.
- **Magic raporunun altı (v1.29.0):** arayüzden adım eklenmez; eski reçetelerdeki böyle
  adımlar çalışmaya devam eder.
- **Otomatik analiz (v1.30.0):**
  - Tek-araç modunda Magic artık genel anahtara bağlıdır: genel anahtar açıksa anahtarlı
    adaylar da görünür. Anahtar kaynağı parametre panelinden kapatılabilir.
  - Anlamlı olmayan okunur çıktılar artık **DİĞER OKUNUR ÇIKTILAR** bölümünde listelenir;
    daha önce aday listesinde görünen bazı satırlar oraya geçer.
  - Eski reçetelerdeki Magic düğümleri bağsız kalır ve Pano anahtarlarını kullanmaz; yeni
    eklenen Magic düğümü de varsayılan olarak yalnız kendi anahtar alanını kullanır.
  - Reçetedeki Magic düğümleri düğüm bütçesiyle çalışır; çok uzun girdilerde rapor eski
    sürümdekinden kısa olabilir.
  - **Yeni araçlar** (Sıkıştırma aç, Base36, Base62) kullanan bir reçete v1.29.0 ya da daha
    eski bir sürümde açılırsa bu adımlar **alt dallarıyla birlikte düşer**; böyle reçeteleri
    eski sürümde açmayın.
  - **v1.30.1:** bozuk karakter (U+FFFD) içeren Pano maddeleri Magic'te anahtar olarak denenmez
    (profil sayısını yazar); uç adımlar zaten anlamlı sonuçlara ve kodlanmış ara çıktılara
    uygulanmaz, bu yüzden "Diğer okunur çıktılar" listesi kısalır.
  - **v1.30.2:** bir şifre katmanı çözülünce düz metin mesaj + ikili blok + sonraki şifreli
    blok gibi karışık olabilir; okunur oranı düşük olsa da okunur parçası anlamlıysa çıktı
    artık aday sayılır (Magic ve Tam Brute-Force). Tam Brute-Force'ta bu tür ek adaylar
    görünebilir.
- Kayıtlı parametreler açılışta parametre türüne zorlanır ve alan aralığına kırpılır;
  artık var olmayan araçların düğümleri atlanır.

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
