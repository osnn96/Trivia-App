# Akıllı Gezi Planlayıcı

Yapay zekâ destekli, kişiselleştirilmiş günlük seyahat planları üreten Streamlit uygulaması.

[![Canlı Uygulama](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://triva-app.streamlit.app/)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.46.1-FF4B4B)

**Canlı uygulama:** [triva-app.streamlit.app](https://triva-app.streamlit.app/)

---

## Proje Nedir?

Akıllı Gezi Planlayıcı; hedef şehir, süre, ilgi alanları, bütçe, tempo ve seyahat grubu bilgilerini kullanarak gün gün uygulanabilir bir gezi planı oluşturur. Planlar interaktif haritada görüntülenebilir, kullanıcı tarafından düzenlenebilir ve JSON, HTML veya KML olarak dışa aktarılabilir.

Uygulama yalnızca bir metin planı üretmez; mekân koordinatlarını doğrular, opsiyonel konaklama noktasına göre günlük rotaları optimize eder ve seçilen mekânları harita ile dışa aktarımlara yansıtır.

## Öne Çıkan Özellikler

- **Çoklu dil desteği:** Türkçe, İngilizce, Almanca ve İtalyanca arayüz ve plan çıktısı.
- **Kişiselleştirilmiş planlama:** 15 ilgi alanı, bütçe, tempo ve seyahat grubu seçenekleri.
- **Çoklu LLM desteği:** Varsayılan Groq; alternatif olarak Google Gemini ve OpenAI uyumlu endpoint.
- **Parçalı plan üretimi:** Uzun geziler otomatik parçalara bölünür, eksik günler tamamlanır.
- **Koordinat doğrulama:** Şehir merkezinden uzak veya eksik koordinatlar Nominatim ile yeniden çözümlenir.
- **Konaklama merkezli rota optimizasyonu:** Zaman dilimlerini koruyarak en kısa günlük rota sıralaması.
- **İnteraktif harita:** Gün renkleri, numaralı işaretçiler, gün rotaları ve katman kontrolü.
- **Harita stilleri:** CartoDB Voyager/Positron, OpenStreetMap, Esri Sokak/Uydu ve OpenTopoMap.
- **Plan düzenleme:** Gidilecek mekânlar işaretlenir; harita ve dışa aktarımlar yalnızca seçilenleri kullanır.
- **Dışa aktarma:** Geri yüklenebilir JSON, HTML harita ve Google My Maps uyumlu KML.
- **Seçimlerin korunması:** JSON, tüm mekânları `secili` durumuyla saklar.

## Nasıl Çalışır?

1. **Kullanıcı girdileri alınır:** Hedef şehir, süre, ilgi alanları, bütçe, tempo, seyahat grubu ve opsiyonel konaklama.
2. **Prompt hazırlanır:** Seçilen dile ve kullanıcı profiline göre JSON çıktı isteyen yapılandırılmış prompt oluşturulur.
3. **Plan üretilir:** LLM yanıtı günlere bölünerek istenir; eksik günler ayrıca tamamlanır.
4. **Veri doğrulanır:** JSON şeması kontrol edilir, gün numaraları ve `secili` alanları normalize edilir.
5. **Koordinatlar denetlenir:** AI’dan gelen koordinatlar şehir merkezine göre kontrol edilir; şüpheli veya eksik olanlar Nominatim ile düzeltilir.
6. **Rota optimize edilir:** Konaklama verilmişse mesafe hesaplarıyla günlük sıralama iyileştirilir; öğle/akşam gibi zaman rolleri korunur.
7. **Harita ve çıktılar üretilir:** Folium haritası, JSON, HTML ve KML dosyaları oluşturulur.

Plan verisi uygulama içinde Türkçe anahtar adlarıyla tutulur (`sehir`, `plan`, `aktiviteler`, `yer`, `lat`, `lon`, `secili` vb.). Bu sayede dil değişse bile dışa aktarılan JSON şeması bozulmaz.

## Teknoloji Yığını

| Katman | Teknoloji | Kullanım |
| --- | --- | --- |
| Arayüz | Streamlit 1.46.1 | Form, harita, düzenleme ve dışa aktarma ekranları |
| Harita | Folium + streamlit-folium | İnteraktif rota ve mekân haritası |
| Harita karoları | OpenStreetMap, CARTO, Esri, OpenTopoMap | Seçilebilir harita stilleri |
| LLM | Groq, Google Gemini, OpenAI uyumlu API | Seyahat planı üretimi |
| Geocoding | geopy + Nominatim | Mekân ve konaklama koordinatları |
| Optimizasyon | Saf Python | Haversine mesafe, permütasyon, nearest-neighbor ve 2-opt |
| Çoklu dil | `i18n.py` | TR / EN / DE / IT sözlükleri ve etiketler |
| Veri | JSON | Sürümlü plan zarfı ve seçim durumları |
| Dışa aktarma | JSON, HTML, KML | Yedekleme, paylaşım ve harita aktarımı |
| Test | unittest + Streamlit AppTest | Birim ve arayüz testleri |

## Kullanım

### Canlı Uygulama

1. [triva-app.streamlit.app](https://triva-app.streamlit.app/) adresini açın.
2. Sağ üstten dili seçin.
3. Hedef şehir, süre, ilgi alanları, bütçe, tempo ve seyahat grubunu girin.
4. İsterseniz konaklama adresi veya `enlem, boylam` ekleyin.
5. **Planımı Oluştur** butonuna basın.
6. Planı düzenleyin, haritada inceleyin ve JSON/HTML/KML olarak indirin.

### Lokal Kurulum

```bash
git clone https://github.com/osnn96/Trivia-App.git
cd Trivia-App

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

`.env` dosyasına en az bir LLM sağlayıcısının API anahtarını ekleyin:

```env
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key
```

Ardından uygulamayı başlatın:

```bash
streamlit run app.py
```

Varsayılan adres: [http://localhost:8501](http://localhost:8501)

## Ortam Değişkenleri

En az bir LLM sağlayıcısı yapılandırılmalıdır. Varsayılan sağlayıcı Groq’tur.

| Değişken | Zorunlu | Açıklama |
| --- | --- | --- |
| `LLM_PROVIDER` | Hayır | `groq`, `gemini` veya `openai` (varsayılan: `groq`) |
| `GROQ_API_KEY` | Groq için evet | Groq API anahtarı |
| `GROQ_MODEL` | Hayır | Varsayılan: `openai/gpt-oss-120b` |
| `GROQ_MAX_COMPLETION_TOKENS` | Hayır | Varsayılan: `16000` |
| `GROQ_REASONING_EFFORT` | Hayır | Varsayılan: `low` |
| `PLAN_DAYS_PER_REQUEST` | Hayır | Tek istekte üretilecek gün sayısı (varsayılan: `3`) |
| `GEMINI_API_KEY` | Gemini için evet | Google Gemini API anahtarı |
| `GEMINI_MODEL` | Hayır | Varsayılan: `gemini-2.0-flash` |
| `GEMINI_MAX_OUTPUT_TOKENS` | Hayır | Varsayılan: `16000` |
| `OPENAI_API_KEY` | OpenAI için evet | OpenAI veya uyumlu endpoint anahtarı |
| `OPENAI_BASE_URL` | Hayır | Varsayılan: `https://api.openai.com/v1` |
| `OPENAI_MODEL` | Hayır | Varsayılan: `gpt-4o-mini` |
| `OPENAI_MAX_TOKENS` | Hayır | Varsayılan: `16000` |
| `CARTO_API_KEY` | Hayır | Yalnızca CARTO harita stilleri için |

`.env` ve `.streamlit/secrets.toml` dosyaları Git’e eklenmez. Streamlit Cloud’da aynı değerler **Secrets** alanına TOML olarak girilebilir.

## Deployment

### Streamlit Community Cloud (önerilen)

1. Repoyu GitHub’a gönderin.
2. [share.streamlit.io](https://share.streamlit.io) üzerinden **New app** seçin.
3. Repo: `osnn96/Trivia-App`, branch: `main`, main file: `app.py`.
4. **Advanced settings → Python version** alanından **3.11** seçin.
5. **Advanced settings → Secrets** alanına API anahtarlarını ekleyin.
6. **Deploy** butonuna basın.

Örnek `secrets.toml`:

```toml
LLM_PROVIDER = "groq"
GROQ_API_KEY = "BURAYA_GROQ_ANAHTARI"
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_MAX_COMPLETION_TOKENS = "16000"
GROQ_REASONING_EFFORT = "low"
PLAN_DAYS_PER_REQUEST = "3"
CARTO_API_KEY = "BURAYA_CARTO_ANAHTARI"
```

> **Python sürümü:** Streamlit Cloud varsayılan olarak daha yeni bir Python sürümü
> kullanabilir. Python 3.14 gibi sürümlerde `numpy`, `grpcio` ve `MarkupSafe` için
> hazır wheel bulunmadığından kurulum başarısız olabilir. Streamlit Cloud
> `runtime.txt` dosyasını dikkate almaz; Python sürümünü mutlaka Advanced
> settings’ten seçin. Sürüm deploy sonrası değiştirilemediği için gerekirse
> uygulamayı silip **3.11** ile yeniden deploy edin.

### Render / Railway

Repo içinde `Procfile` hazırdır:

```text
web: streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true
```

- **Render:** New Web Service → repoyu bağla → Build Command: `pip install -r requirements.txt` → Start Command: `Procfile` komutu → ortam değişkenlerini ekle.
- **Railway:** Repoyu bağla; `Procfile` otomatik algılanır. Ortam değişkenlerini ekleyip deploy et.

Her iki platformda da Python **3.11** seçilmelidir.

> **Vercel:** Streamlit’in uzun ömürlü Python sunucusu ve WebSocket bağlantısı
> gerektirmesi nedeniyle Vercel serverless modeli uygun değildir.

## Testler

```bash
python -m unittest discover -s tests -v
```

Test kapsamı:

- Çoklu dil anahtar tutarlılığı ve placeholder kontrolü
- JSON doğrulama ve içe/dışa aktarma
- Koordinat denetimi ve Nominatim yedeği
- Rota optimizasyonu ve zaman rolü koruma
- Streamlit AppTest ile dil değiştirme, plan düzenleme ve konaklama akışı

## Proje Yapısı

```text
.
├── app.py               # Streamlit uygulaması, LLM akışı, harita ve export/import
├── i18n.py              # TR / EN / DE / IT sözlükleri ve çeviri yardımcıları
├── optimizer.py         # Konaklama merkezli rota optimizasyonu
├── tests/
│   └── test_app.py      # Birim ve Streamlit AppTest testleri
├── requirements.txt     # Python bağımlılıkları
├── Procfile             # Render/Railway başlatma komutu
├── .env.example         # Ortam değişkenleri şablonu
└── README.md
```

## Notlar ve Sınırlamalar

- Nominatim, mekânlar için temsilî bir nokta döndürür; Google Maps’teki kapı/GPS
  hassasiyeti garanti edilmez. Şehir merkezinden uzak veya eksik koordinatlar
  uygulama tarafından otomatik olarak doğrulanır.
- LLM çıktıları her zaman doğru olmayabilir; müze kapalı günleri, açılış saatleri
  ve fiyatlar ziyaret öncesinde kontrol edilmelidir.
- HTML harita dışa aktarımı, tarayıcıdan `file://` ile açıldığında
  OpenStreetMap/CARTO karoları engellenebildiği için Esri Sokak Haritası kullanır.
- KML dosyası Google My Maps’e aktarılabilir.
- JSON dosyası sürümlü bir zarfla planı, kullanıcı girdilerini ve seçim durumlarını saklar.
