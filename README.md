# Akıllı Gezi Planlayıcı (AI Travel Planner)

[![Streamlit App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://triva-app.streamlit.app/)

Kullanıcının ilgi alanlarına, bütçesine, temposuna ve seyahat grubuna göre
kişiselleştirilmiş günlük gezi planı üreten Streamlit uygulaması. Plan; harita,
JSON, HTML ve KML olarak dışa aktarılabilir; kullanıcı gideceği mekanları seçip
planı kendi haline getirebilir.

## ✨ Özellikler

- **Çoklu dil desteği:** Türkçe, İngilizce, Almanca ve İtalyanca arayüz ve plan çıktısı (`TR / EN / DE / IT`).
- **Konaklama merkezli rota optimizasyonu:** Opsiyonel konaklama konumu (ad, adres veya enlem/boylam) girildiğinde zaman dilimlerini koruyarak en kısa günlük rota sıralaması (`optimizer.py`).
- **Çoklu LLM desteği:** Varsayılan Groq (`openai/gpt-oss-120b`), alternatif olarak Gemini ve OpenAI uyumlu endpoint.
- **Parçalı plan üretimi:** Uzun geziler otomatik parçalara bölünür; eksik günler tamamlanır.
- **Kişiselleştirme:** 15 ilgi alanı, tempo, bütçe ve seyahat grubu seçenekleri.
- **İnteraktif harita:** Gün renkleri, numaralı işaretçiler, gün rotaları ve katman kontrolü.
- **Harita stilleri:** CartoDB Voyager/Positron, OpenStreetMap, Esri Sokak/Uydu, OpenTopoMap.
- **Plan düzenleme:** Gidilecek mekanları işaretle; harita ve dışa aktarımlar yalnızca seçilenleri kullansın.
- **Dışa aktarma:** JSON (geri yüklenebilir), HTML harita ve KML (Google My Maps).
- **Seçimlerin korunması:** JSON, tüm mekanları `secili` alanıyla saklar; yükleyince özel plan geri gelir.

## 🛠️ Teknolojiler

- Python 3.11 (önerilen; Streamlit Cloud'da Advanced settings'ten seçin)
- Streamlit, Folium, streamlit-folium
- Groq / Google Gemini / OpenAI uyumlu API
- OpenStreetMap, CARTO, Esri ve OpenTopoMap karoları
- Geopy + Nominatim (koordinat yedeği)

## ⚙️ Lokalde Çalıştırma

1. Repoyu klonlayın:
   ```bash
   git clone https://github.com/osnn96/Trivia-App.git
   cd Trivia-App
   ```

2. Sanal ortam oluşturup aktif edin:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Bağımlılıkları yükleyin:
   ```bash
   pip install -r requirements.txt
   ```

4. `.env` dosyasını oluşturun:
   ```bash
   cp .env.example .env
   ```
   En az `GROQ_API_KEY` girin. CARTO harita stillerini kullanacaksanız
   `CARTO_API_KEY` de ekleyin.

5. Uygulamayı başlatın:
   ```bash
   streamlit run app.py
   ```

## 🔑 Ortam Değişkenleri

| Değişken | Zorunlu | Açıklama |
| --- | --- | --- |
| `LLM_PROVIDER` | Hayır | `groq`, `gemini` veya `openai` (varsayılan: `groq`) |
| `GROQ_API_KEY` | Groq için evet | Groq API anahtarı |
| `GROQ_MODEL` | Hayır | Varsayılan: `openai/gpt-oss-120b` |
| `GROQ_MAX_COMPLETION_TOKENS` | Hayır | Varsayılan: `16000` |
| `GROQ_REASONING_EFFORT` | Hayır | Varsayılan: `low` |
| `PLAN_DAYS_PER_REQUEST` | Hayır | Tek istekte üretilecek gün sayısı (varsayılan: `3`) |
| `GEMINI_API_KEY` | Gemini için evet | Google Gemini API anahtarı |
| `OPENAI_API_KEY` | OpenAI için evet | OpenAI veya uyumlu endpoint anahtarı |
| `CARTO_API_KEY` | Hayır | Yalnızca CARTO harita stilleri için |

`.env` ve `.streamlit/secrets.toml` Git'e eklenmez.

## 🚀 Deployment

### Vercel uygun mu?

**Hayır.** Streamlit, uzun süre açık kalan bir Python sunucusu ve WebSocket
bağlantısı gerektirir. Vercel'in serverless fonksiyonları kısa ömürlüdür ve bu
modeli desteklemez. Vercel'de yayınlamak için uygulamanın FastAPI + ayrı frontend
gibi bir mimariye taşınması gerekir.

### Streamlit Community Cloud (önerilen)

1. Repoyu GitHub'a gönderin.
2. [share.streamlit.io](https://share.streamlit.io) üzerinden **New app** seçin.
3. Repo: `osnn96/Trivia-App`, branch: `main`, main file: `app.py`.
4. **Advanced settings → Python version** alanından **3.11** seçin.

   > **Önemli:** Streamlit Cloud varsayılan olarak daha yeni bir Python
   > kullanabilir. Python 3.14 gibi sürümlerde `numpy`, `grpcio` ve
   > `MarkupSafe` için hazır wheel bulunmadığından pip kaynaktan derlemeye
   > çalışır ve kurulum başarısız olur. Streamlit Cloud `runtime.txt` dosyasını
   > dikkate almaz; sürümü mutlaka Advanced settings'ten seçin. Python sürümü
   > deploy sonrası değiştirilemediği için uygulamayı silip 3.11 seçerek yeniden
   > deploy etmeniz gerekebilir.

5. **Advanced settings → Secrets** alanına aşağıdakine benzer TOML ekleyin:

   ```toml
   LLM_PROVIDER = "groq"
   GROQ_API_KEY = "BURAYA_GROQ_ANAHTARI"
   GROQ_MODEL = "openai/gpt-oss-120b"
   GROQ_MAX_COMPLETION_TOKENS = "16000"
   GROQ_REASONING_EFFORT = "low"
   PLAN_DAYS_PER_REQUEST = "3"
   CARTO_API_KEY = "BURAYA_CARTO_ANAHTARI"
   ```

6. **Deploy** butonuna basın.

Uygulama hem ortam değişkenlerini hem de Streamlit `st.secrets` değerlerini okur.

### Render / Railway

Repo içinde `Procfile` hazır:

```text
web: streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true
```

- **Render:** New Web Service → repoyu bağla → Build Command:
  `pip install -r requirements.txt` → Start Command: Procfile'daki komut →
  ortam değişkenlerini ekle.
- **Railway:** Repoyu bağla, `Procfile` otomatik algılanır; ortam değişkenlerini
  ekleyip deploy et.

Her iki platformda da Python **3.11** seçin (Render'da `PYTHON_VERSION=3.11.9`
ortam değişkeni kullanılabilir).

## 📁 Proje Yapısı

```text
app.py               # Streamlit uygulaması, plan üretimi, harita ve export/import
i18n.py              # Çoklu dil sözlükleri ve etiket çeviricileri (tr, en, de, it)
optimizer.py         # Konaklama merkezli hafif Python rota optimize edici
tests/               # Birim ve Streamlit AppTest testleri
requirements.txt     # Python bağımlılıkları
Procfile             # Render/Railway başlatma komutu
.env.example         # Ortam değişkenleri şablonu
README.md
```

## 📝 Notlar

- HTML export, tarayıcıdan `file://` ile açıldığında OpenStreetMap karoları
  engellendiği için Esri Sokak Haritası kullanır.
- KML dosyası Google My Maps'e aktarılabilir.
- JSON dosyası sürümlü bir zarf içinde planı ve kullanıcı seçimlerini saklar.
