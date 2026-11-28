import streamlit as st

st.set_page_config(page_title="Akıllı Gezi Planlayıcı", page_icon="🌍")

import os
import re
import json
import time
import html
import requests
import folium
from datetime import datetime, timezone
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape
from dotenv import load_dotenv
from geopy.geocoders import Nominatim
from streamlit_folium import st_folium

load_dotenv()


def load_streamlit_secrets():
    try:
        secrets = st.secrets
    except Exception:
        return
    keys = (
        "LLM_PROVIDER",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "GROQ_MAX_COMPLETION_TOKENS",
        "GROQ_REASONING_EFFORT",
        "PLAN_DAYS_PER_REQUEST",
        "GEMINI_API_KEY",
        "GEMINI_MODEL",
        "GEMINI_MAX_OUTPUT_TOKENS",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "OPENAI_MODEL",
        "OPENAI_MAX_TOKENS",
        "CARTO_API_KEY",
    )
    for key in keys:
        try:
            value = secrets[key]
        except Exception:
            continue
        if value is not None and not os.getenv(key):
            os.environ[key] = str(value)


load_streamlit_secrets()

PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
CARTO_API_KEY = os.getenv("CARTO_API_KEY", "").strip()

PROVIDER_CONFIG = {
    "groq": ("GROQ_API_KEY", "GROQ_MODEL", "openai/gpt-oss-120b"),
    "gemini": ("GEMINI_API_KEY", "GEMINI_MODEL", "gemini-2.0-flash"),
    "openai": ("OPENAI_API_KEY", "OPENAI_MODEL", "gpt-4o-mini"),
}

INTEREST_OPTIONS = [
    "Tarih",
    "Müzeler",
    "Sanat",
    "Mimari",
    "Doğa",
    "Macera",
    "Yemek",
    "Gece Hayatı",
    "Alışveriş",
    "Otomobil & Teknoloji",
    "Müzik & Sahne",
    "Spor",
    "Fotoğraf",
    "Yerel Yaşam",
    "Aile & Çocuk",
]

TEMPO_ACTIVITIES = {"Rahat": "4-5", "Dengeli": "6-7", "Yoğun": "8-9"}
TEMPO_END_TIMES = {"Rahat": "20:00", "Dengeli": "21:30", "Yoğun": "22:30"}
TRAVEL_PARTY_OPTIONS = [
    "Solo",
    "Çift (sevgili/eş)",
    "Arkadaş grubu (2-4 kişi)",
    "Yoğun arkadaş grubu (4+ kişi)",
    "Aile (çocuklu)",
]


def provider_status():
    if PROVIDER not in PROVIDER_CONFIG:
        return False, f"Bilinmeyen LLM_PROVIDER: '{PROVIDER}'. 'groq', 'gemini' veya 'openai' seçin."
    key_env, _, _ = PROVIDER_CONFIG[PROVIDER]
    if not os.getenv(key_env):
        return False, f"{key_env} bulunamadı. Lütfen .env dosyanızı kontrol edin."
    return True, f"Sağlayıcı: {PROVIDER}"


def _generate_groq(prompt):
    from groq import Groq

    _, model_env, default_model = PROVIDER_CONFIG["groq"]
    model_name = os.getenv(model_env, default_model)
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    max_tokens = int(os.getenv("GROQ_MAX_COMPLETION_TOKENS", "16000"))
    messages = [
        {"role": "system", "content": "Sadece geçerli JSON döndür. Açıklama veya markdown ekleme."},
        {"role": "user", "content": prompt},
    ]

    def request(limit):
        params = {
            "model": model_name,
            "messages": messages,
            "temperature": 0.6,
            "response_format": {"type": "json_object"},
            "max_completion_tokens": limit,
        }
        if "gpt-oss" in model_name:
            params["reasoning_effort"] = os.getenv("GROQ_REASONING_EFFORT", "low")
        return client.chat.completions.create(**params)

    response = request(max_tokens)
    if response.choices[0].finish_reason == "length":
        response = request(min(max_tokens * 2, 32000))
    if response.choices[0].finish_reason == "length":
        raise RuntimeError(
            "Model yanıtı token limitine takıldı. PLAN_DAYS_PER_REQUEST değerini düşürün "
            "veya GROQ_MAX_COMPLETION_TOKENS değerini artırın."
        )
    return response.choices[0].message.content


def _generate_gemini(prompt):
    from google import genai
    from google.genai import types

    _, model_env, default_model = PROVIDER_CONFIG["gemini"]
    client = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
    response = client.models.generate_content(
        model=os.getenv(model_env, default_model),
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            max_output_tokens=int(os.getenv("GEMINI_MAX_OUTPUT_TOKENS", "16000")),
        ),
    )
    return response.text


def _generate_openai(prompt):
    _, model_env, default_model = PROVIDER_CONFIG["openai"]
    base_url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
    response = requests.post(
        f"{base_url}/chat/completions",
        headers={
            "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY')}",
            "Content-Type": "application/json",
        },
        json={
            "model": os.getenv(model_env, default_model),
            "messages": [
                {"role": "system", "content": "Sadece geçerli JSON döndür. Açıklama veya markdown ekleme."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.7,
            "response_format": {"type": "json_object"},
            "max_tokens": int(os.getenv("OPENAI_MAX_TOKENS", "16000")),
        },
        timeout=180,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def generate_json(prompt):
    if PROVIDER == "groq":
        return _generate_groq(prompt)
    if PROVIDER == "gemini":
        return _generate_gemini(prompt)
    if PROVIDER == "openai":
        return _generate_openai(prompt)
    raise ValueError(f"Desteklenmeyen sağlayıcı: {PROVIDER}")


def parse_plan_json(text):
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start != -1 and end > start:
            return json.loads(cleaned[start:end + 1])
        raise


def slugify_filename(text):
    text = (text or "gezi-plani").strip().lower()
    replacements = {
        "ı": "i", "ş": "s", "ğ": "g", "ü": "u", "ö": "o", "ç": "c",
        "â": "a", "î": "i", "û": "u",
    }
    for source, target in replacements.items():
        text = text.replace(source, target)
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "gezi-plani"


def validate_plan_data(plan):
    if not isinstance(plan, dict):
        return "Plan verisi bir JSON nesnesi olmalı."
    if not isinstance(plan.get("sehir"), str) or not plan["sehir"].strip():
        return "'sehir' alanı eksik veya geçersiz."
    days = plan.get("plan")
    if not isinstance(days, list) or not days:
        return "'plan' listesi eksik veya boş."

    for index, day in enumerate(days, start=1):
        if not isinstance(day, dict):
            return "Gün verisi geçersiz."
        try:
            day["gun"] = int(day.get("gun", index))
        except (TypeError, ValueError):
            day["gun"] = index
        if not isinstance(day.get("aktiviteler"), list):
            return f"Gün {day['gun']} için 'aktiviteler' listesi eksik."
        for activity in day["aktiviteler"]:
            if not isinstance(activity, dict):
                return f"Gün {day['gun']} içinde geçersiz aktivite verisi var."
            selected = activity.get("secili", True)
            if isinstance(selected, str):
                selected = selected.strip().lower() not in (
                    "", "0", "false", "hayir", "hayır", "no",
                )
            activity["secili"] = bool(selected)

    try:
        plan["gun_sayisi"] = int(plan.get("gun_sayisi", len(days)))
    except (TypeError, ValueError):
        plan["gun_sayisi"] = len(days)
    return None


def clear_selection_widget_state():
    for key in list(st.session_state.keys()):
        if key.startswith("keep_"):
            del st.session_state[key]


def parse_uploaded_plan(uploaded_file):
    try:
        raw = uploaded_file.getvalue()
    except Exception as error:
        return None, {}, f"Dosya okunamadı: {error}"
    if len(raw) > 2 * 1024 * 1024:
        return None, {}, "Dosya çok büyük (maksimum 2 MB)."
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as error:
        return None, {}, f"Geçerli bir JSON dosyası değil: {error}"

    inputs = {}
    plan = data
    if isinstance(data, dict) and isinstance(data.get("plan"), dict):
        plan = data["plan"]
        if isinstance(data.get("inputs"), dict):
            inputs = data["inputs"]

    error = validate_plan_data(plan)
    if error:
        return None, inputs, error
    return plan, inputs, None


def build_export_payload(plan_data, inputs):
    return {
        "app": "akilli-gezi-planlayici",
        "version": 1,
        "exported_at": datetime.now(timezone.utc).isoformat(),
        "inputs": inputs,
        "plan": plan_data,
    }


def build_kml(plan_data, locations):
    city = str(plan_data.get("sehir", "Gezi Planı"))
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2">',
        "<Document>",
        f"<name>{xml_escape(city)} Gezi Planı</name>",
    ]
    days = sorted({loc["gun"] for loc in locations})
    for day in days:
        day_locations = [loc for loc in locations if loc["gun"] == day]
        theme = str(day_locations[0].get("tema", ""))
        parts.append("<Folder>")
        parts.append(f"<name>Gün {xml_escape(str(day))}: {xml_escape(theme)}</name>")
        for loc in day_locations:
            name = xml_escape(str(loc.get("name", "")))
            description_parts = []
            if loc.get("time"):
                description_parts.append(f"Saat: {loc['time']}")
            if loc.get("kategori"):
                description_parts.append(f"Kategori: {loc['kategori']}")
            if loc.get("aciklama"):
                description_parts.append(str(loc["aciklama"]))
            description = xml_escape("\n".join(description_parts))
            parts.extend([
                "<Placemark>",
                f"<name>{name}</name>",
                f"<description>{description}</description>",
                "<Point><coordinates>",
                f"{loc['longitude']},{loc['latitude']},0",
                "</coordinates></Point>",
                "</Placemark>",
            ])
        if len(day_locations) > 1:
            coordinates = " ".join(
                f"{loc['longitude']},{loc['latitude']},0" for loc in day_locations
            )
            parts.extend([
                "<Placemark>",
                f"<name>Gün {xml_escape(str(day))} rotası</name>",
                "<LineString><tessellate>1</tessellate><coordinates>",
                coordinates,
                "</coordinates></LineString>",
                "</Placemark>",
            ])
        parts.append("</Folder>")
    parts.extend(["</Document>", "</kml>"])
    return "\n".join(parts)


_last_geocode_at = 0.0
_network_cooldown_until = 0.0


def _to_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def valid_coordinates(lat, lon):
    lat, lon = _to_float(lat), _to_float(lon)
    if lat is None or lon is None:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    if lat == 0 and lon == 0:
        return None
    return lat, lon


@st.cache_data(show_spinner=False, ttl=60 * 60 * 24)
def _geocode(query, language):
    global _last_geocode_at
    wait = 1.0 - (time.time() - _last_geocode_at)
    if wait > 0:
        time.sleep(wait)
    try:
        geolocator = Nominatim(user_agent="ai_travel_planner_by_osnn96", timeout=6)
        location = geolocator.geocode(query, language=language)
    finally:
        _last_geocode_at = time.time()
    if location:
        return location.latitude, location.longitude
    return None


def _geocode_with_retry(query, language):
    last_error = None
    for attempt in range(2):
        try:
            return _geocode(query, language), None
        except Exception as error:
            last_error = error
            if attempt == 0:
                time.sleep(1.5)
    return None, last_error


def get_coordinates(place_name, city):
    global _network_cooldown_until
    clean_name = re.sub(r"\(.*?\)", "", place_name or "").strip()
    if not clean_name:
        return None, None, "not_found"
    if time.time() < _network_cooldown_until:
        return None, None, "error"

    candidates = [part.strip() for part in clean_name.split("&") if part.strip()]
    for candidate in candidates:
        queries = [
            (f"{candidate}, {city}", "tr"),
            (f"{candidate}, {city}", "en"),
            (candidate, "en"),
        ]
        if "saray" in candidate.lower():
            queries.insert(0, (f"{candidate.replace('Saray', 'Palace')}, {city}", "en"))
        for query, language in queries:
            coords, error = _geocode_with_retry(query, language)
            if coords:
                return coords[0], coords[1], "ok"
            if error is not None:
                _network_cooldown_until = time.time() + 60
                return None, None, "error"
    return None, None, "not_found"


def build_plan_prompt(destination, duration, interests, budget, tempo, party, start_day, end_day, excluded_places):
    budget_label = budget.split(" ")[0]
    activity_range = TEMPO_ACTIVITIES.get(tempo, TEMPO_ACTIVITIES["Dengeli"])
    end_time = TEMPO_END_TIMES.get(tempo, TEMPO_END_TIMES["Dengeli"])
    interests_text = ", ".join(interests) if interests else "Belirtilmedi"
    if start_day == end_day:
        scope_text = f"SADECE {start_day}. günü üret."
    else:
        scope_text = f"SADECE {start_day}. günden {end_day}. güne kadar olan günleri üret."
    excluded_text = ""
    if excluded_places:
        excluded_text = (
            "    DAHA ÖNCE PLANLANAN YERLER (bunları tekrar etme):\n    - "
            + "\n    - ".join(excluded_places)
        )
    prompt = f"""
    Sen, {destination} şehrini çok iyi tanıyan, deneyimli ve profesyonel bir yerel seyahat planlamacısısın.
    Görevin; kullanıcının profiline göre gerçekten uygulanabilir, dengeli, yüksek kaliteli ve yerel bir gezi planı hazırlamak.
    Çıktıyı MUTLAKA ve SADECE geçerli JSON formatında ver. JSON dışında hiçbir açıklama, markdown veya kod bloğu ekleme.

    KULLANICI PROFİLİ:
    - Şehir: {destination}
    - Süre: {duration} gün
    - İlgi alanları: {interests_text}
    - Bütçe: {budget_label}
    - Tempo: {tempo} (günde {activity_range} aktivite)
    - Seyahat grubu: {party}

    BU İSTEĞİN KAPSAMI:
    - Toplam plan {duration} gün sürecek.
    - {scope_text}
    - Plan dizisinde yalnızca {start_day}-{end_day} aralığındaki günler yer alsın; başka gün ekleme.
    - Her gün için {activity_range} aktivite olsun; hiçbir günü eksik bırakma.
    {excluded_text}

    SEÇİM İLKELERİ (çok önemli):
    1. Her gün en az 1, mümkünse 2 ikonik "mutlaka görülmesi gereken" durak ekle. Kullanıcı ilgi alanında olmasa bile şehrin kimliğini temsil eden yerleri değerlendir.
    2. Şehrin dünyaca bilinen niş kimlik öğelerini (ünlü müze, otomobil/teknoloji merkezi, stadyum, ikonik yapı, ünlü park gibi) ilgi alanı seçilmemiş olsa bile en az bir kez değerlendir.
    3. Kullanıcının ilgi alanlarına uygun aktivitelere ağırlık ver; ancak planı tek kategoriye boğma. Her gün farklı kategorilerden dengeli bir karışım kur.
    4. Turistik tuzaklardan, zincir restoranlardan ve düşük değerli dolgu aktivitelerden kaçın. Yerel halkın gerçekten tercih ettiği yerleri öner.
    5. Aynı gün içindeki yerleri coğrafi olarak yakın seç; gereksiz çapraz geçiş yapma. Günler arasında aynı yeri tekrar etme.
    6. Müzelerin kapalı günlerini (örn. Pazartesi) ve açılış saatlerini dikkate al. Emin değilsen açıklamada "ziyaret öncesi güncel saatleri kontrol edin" notu ekle.
    7. Bütçe "Ekonomik" ise ücretsiz/ucuz aktivitelere, sokak lezzetlerine, toplu taşımaya ve ücretsiz yürüyüş turlarına öncelik ver; pahalı girişleri sadece ikonikse ekle. "Lüks" ise özel ve konforlu deneyimler ekle.
    8. Yemek önerilerinde genel ifadeler yerine spesifik mekan/işletme adı ve semt ver; ortalama fiyat aralığı belirt.
    9. Her aktivite için aşağıdaki etiketlerden birine uygun "kategori" alanı ekle:
       Tarih, Müze, Sanat, Mimari, Doğa, Macera, Yemek, Gece Hayatı, Alışveriş, Otomobil & Teknoloji, Müzik & Sahne, Spor, Fotoğraf, Yerel Yaşam, Aile & Çocuk.
    10. Uydurma mekan, isim veya koordinat verme. Koordinattan emin değilsen lat ve lon alanlarına null yaz.
    11. Seyahat grubuna göre seçim yap: "Aile (çocuklu)" ise çocuk dostu, yorucu olmayan ve kısa mesafeli aktiviteleri; "Solo" ise sosyal/yerel deneyimleri; "Çift (sevgili/eş)" ise atmosferik ve romantik yerleri öne çıkar. "Arkadaş grubu (2-4 kişi)" ise sosyal, eğlenceli ve paylaşımlı deneyimlere; "Yoğun arkadaş grubu (4+ kişi)" ise grup rezervasyonuna uygun, geniş mekânlı, ulaşımı kolay ve birlikte yapılabilir aktivitelere ağırlık ver.

    ZAMAN VE ROTA KURALLARI:
    - Günlük program 09:00'da başlasın, {end_time} civarında bitsin.
    - Aktiviteler arasında gerçekçi ulaşım süresi bırak (yürüme/metro/taksi).
    - Yemek molaları 45-75 dakika olsun.
    - Büyük müzeler için bile maksimum 2.5 saat ayır.
    - Akşam saatlerini de planla: aperitif, akşam yemeği, gece hayatı vb.
    - "Gece Hayatı" seçildiyse mutlaka gece aktivitesi ekle.
    - Gün içinde {activity_range} aktivite olsun; tempoya göre gerçekçi kal.

    Her aktivitenin açıklamasında şu bilgiler olsun:
    - Neden seçildiği / öne çıkan özelliği
    - Ulaşım bilgisi (önceki duraktan nasıl gidilir)
    - Yerel ipucu ve en iyi ziyaret zamanı
    - Tahmini giriş ücreti ve önerilen ziyaret süresi
    - Yakındaki bonus bir yer veya alternatif

    JSON yapısı tam olarak şu şekilde olmalı:
    {{
      "sehir": "{destination}",
      "gun_sayisi": {duration},
      "plan": [
        {{
          "gun": {start_day},
          "tema": "Günün kısa ve çekici başlığı",
          "aktiviteler": [
            {{
              "zaman": "09:00-10:30",
              "yer": "Aktivite Adı",
              "kategori": "Müze",
              "lat": 41.9028,
              "lon": 12.4964,
              "aciklama": "Neden seçildiği, ulaşım, yerel ipucu, tahmini ücret ve süre bilgisini içeren detaylı açıklama"
            }}
          ]
        }}
      ]
    }}

    Lütfen yukarıdaki formata tam uyan, gerçek yerel bilgiye dayanan ve kullanıcı profilini gerçekten yansıtan bir plan oluştur.
    """
    return prompt


def generate_travel_plan(destination, duration, interests, budget, tempo, party):
    chunk_size = max(1, int(os.getenv("PLAN_DAYS_PER_REQUEST", "3")))
    ranges = [
        (start, min(start + chunk_size - 1, duration))
        for start in range(1, duration + 1, chunk_size)
    ]
    all_days = []
    planned_places = []
    errors = []
    progress = st.progress(0.0, text="Seyahat planı hazırlanıyor...")

    def add_days(chunk_data, start, end):
        added = False
        for day in chunk_data.get("plan", []):
            try:
                day_number = int(day.get("gun"))
            except (TypeError, ValueError):
                continue
            if not (start <= day_number <= end):
                continue
            day["gun"] = day_number
            all_days.append(day)
            added = True
            for aktivite in day.get("aktiviteler", []):
                place = aktivite.get("yer")
                if place:
                    planned_places.append(place)
        return added

    def request_range(start, end):
        prompt = build_plan_prompt(
            destination, duration, interests, budget, tempo, party,
            start, end, planned_places,
        )
        return parse_plan_json(generate_json(prompt))

    try:
        for index, (start, end) in enumerate(ranges):
            progress.progress(index / max(len(ranges), 1), text=f"Gün {start}-{end} planlanıyor...")
            chunk_data = None
            last_error = None
            for _ in range(2):
                try:
                    chunk_data = request_range(start, end)
                    break
                except Exception as e:
                    last_error = e
            if chunk_data is None:
                errors.append(f"Gün {start}-{end}: {last_error}")
            else:
                add_days(chunk_data, start, end)
            progress.progress((index + 1) / max(len(ranges), 1), text=f"Gün {start}-{end} tamamlandı")

        present = {day.get("gun") for day in all_days}
        missing_days = [day for day in range(1, duration + 1) if day not in present]
        for day_number in missing_days:
            progress.progress(0.95, text=f"Gün {day_number} tamamlanıyor...")
            try:
                chunk_data = request_range(day_number, day_number)
                add_days(chunk_data, day_number, day_number)
            except Exception as e:
                errors.append(f"Gün {day_number}: {e}")

        all_days.sort(key=lambda day: day.get("gun", 0))
        if not all_days:
            st.error("Plan oluşturulamadı. " + ("; ".join(errors) if errors else "Lütfen tekrar deneyin."))
            return None
        if len(all_days) < duration:
            st.warning(f"{len(all_days)}/{duration} gün oluşturulabildi. Eksik günler için tekrar deneyebilirsiniz.")
        return json.dumps(
            {"sehir": destination, "gun_sayisi": duration, "plan": all_days},
            ensure_ascii=False,
        )
    except Exception as e:
        st.error(f"Plan oluşturulurken bir hata meydana geldi: {e}")
        return None
    finally:
        progress.empty()


DAY_COLORS = ["#e63946", "#1d3557", "#2a9d8f", "#f4a261", "#6a4c93", "#e9c46a", "#264653", "#457b9d"]

MAP_STYLES = {
    "CartoDB Voyager (renkli)": {
        "tiles": "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}.png",
        "attr": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
        "max_zoom": 20,
        "subdomains": "abcd",
        "key_env": "CARTO_API_KEY",
    },
    "CartoDB Positron (sade)": {
        "tiles": "https://{s}.basemaps.cartocdn.com/light_all/{z}/{x}/{y}.png",
        "attr": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>',
        "max_zoom": 20,
        "subdomains": "abcd",
        "key_env": "CARTO_API_KEY",
    },
    "OpenStreetMap (standart)": {
        "tiles": "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "attr": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
        "max_zoom": 19,
    },
    "Esri Sokak Haritası": {
        "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}",
        "attr": "Tiles &copy; Esri",
        "max_zoom": 19,
    },
    "Esri Uydu Görüntüsü": {
        "tiles": "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        "attr": "Tiles &copy; Esri",
        "max_zoom": 19,
    },
    "OpenTopoMap (topografik)": {
        "tiles": "https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png",
        "attr": '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, SRTM | style &copy; <a href="https://opentopomap.org">OpenTopoMap</a>',
        "max_zoom": 17,
        "subdomains": "abc",
    },
}

DEFAULT_MAP_STYLE = "OpenStreetMap (standart)"
HTML_EXPORT_FALLBACK_STYLE = "Esri Sokak Haritası"


def export_style_for_html(style_name):
    if style_name.startswith("CartoDB") or style_name == "OpenStreetMap (standart)":
        return HTML_EXPORT_FALLBACK_STYLE
    return style_name


@st.cache_data(ttl=300, show_spinner=False)
def carto_key_status():
    key = os.getenv("CARTO_API_KEY", "").strip()
    if not key:
        return "missing"
    try:
        response = requests.get(
            "https://a.basemaps.cartocdn.com/rastertiles/voyager/13/4359/2843.png",
            params={"key": key},
            timeout=10,
        )
    except requests.RequestException:
        return "unknown"
    if response.status_code == 403:
        return "restricted"
    if response.status_code != 200 or len(response.content) < 5000:
        return "invalid"
    return "ok"


def create_base_map(location, zoom_start, style_name):
    style = MAP_STYLES.get(style_name, MAP_STYLES[DEFAULT_MAP_STYLE])
    tiles_url = style["tiles"]
    key_env = style.get("key_env")
    if key_env:
        key = os.getenv(key_env, "").strip()
        if key:
            separator = "&" if "?" in tiles_url else "?"
            tiles_url = f"{tiles_url}{separator}key={quote(key, safe='')}"

    base_map = folium.Map(
        location=location,
        zoom_start=zoom_start,
        tiles=None,
        control_scale=True,
    )
    folium.TileLayer(
        tiles=tiles_url,
        name=style_name,
        attr=style["attr"],
        max_zoom=style["max_zoom"],
        subdomains=style.get("subdomains", "abc"),
        control=False,
    ).add_to(base_map)
    return base_map


def build_travel_map(locations, style_name):
    latitudes = [loc["latitude"] for loc in locations]
    longitudes = [loc["longitude"] for loc in locations]
    center = [sum(latitudes) / len(latitudes), sum(longitudes) / len(longitudes)]
    lat_span = max(latitudes) - min(latitudes)
    lon_span = max(longitudes) - min(longitudes)
    tight = lat_span < 0.005 and lon_span < 0.005

    travel_map = create_base_map(center, 15 if tight else 12, style_name)

    days = sorted({loc["gun"] for loc in locations})
    for index, day in enumerate(days):
        color = DAY_COLORS[index % len(DAY_COLORS)]
        feature_group = folium.FeatureGroup(name=f"Gün {day}")
        day_locations = [loc for loc in locations if loc["gun"] == day]
        points = []
        for order, loc in enumerate(day_locations, start=1):
            points.append([loc["latitude"], loc["longitude"]])
            kategori = loc.get("kategori", "")
            kategori_html = f"<br>🏷️ {html.escape(str(kategori))}" if kategori else ""
            popup = folium.Popup(
                f"<b>{order}. {html.escape(str(loc['name']))}</b><br>"
                f"Gün {loc['gun']}: {html.escape(str(loc['tema']))}<br>"
                f"⏰ {html.escape(str(loc['time']))}{kategori_html}",
                max_width=280,
            )
            folium.Marker(
                [loc["latitude"], loc["longitude"]],
                popup=popup,
                tooltip=f"{order}. {loc['name']}",
                icon=folium.DivIcon(
                    html=(
                        f'<div style="background:{color};color:#fff;border-radius:50%;'
                        f"width:28px;height:28px;display:flex;align-items:center;justify-content:center;"
                        f'font-weight:700;font-size:13px;border:2px solid #fff;'
                        f'box-shadow:0 1px 4px rgba(0,0,0,.45)">{order}</div>'
                    ),
                    icon_size=(28, 28),
                    icon_anchor=(14, 14),
                ),
            ).add_to(feature_group)
        if len(points) > 1:
            folium.PolyLine(
                points,
                color=color,
                weight=3,
                opacity=0.7,
                dash_array="6 8",
            ).add_to(feature_group)
        feature_group.add_to(travel_map)

    folium.LayerControl(collapsed=False).add_to(travel_map)
    if not tight:
        travel_map.fit_bounds(
            [[min(latitudes), min(longitudes)], [max(latitudes), max(longitudes)]],
            padding=(40, 40),
        )
    return travel_map


st.title("🌍 Akıllı Gezi Planlayıcı")
st.write("Yapay zeka destekli kişisel seyahat asistanınız.")

ready, status_message = provider_status()
if not ready:
    st.warning(status_message)
else:
    st.caption(status_message)

if 'plan_data' not in st.session_state:
    st.session_state.plan_data = None

with st.expander("📂 Kayıtlı Plan Yükle", expanded=False):
    uploaded_plan = st.file_uploader("Daha önce indirdiğiniz plan JSON dosyası", type=["json"])
    if st.button("Yükle", disabled=uploaded_plan is None):
        loaded_plan, loaded_inputs, load_error = parse_uploaded_plan(uploaded_plan)
        if load_error:
            st.error(load_error)
        else:
            st.session_state.plan_data = loaded_plan
            st.session_state.plan_inputs = loaded_inputs
            clear_selection_widget_state()
            st.success("Plan yüklendi.")
            st.rerun()

with st.form("travel_form"):
    st.header("Seyahat Detaylarınızı Girin")
    col1, col2 = st.columns(2)
    with col1:
        destination = st.text_input("Nereye gitmek istersiniz?", placeholder="Örn: Roma, İtalya")
    with col2:
        duration = st.number_input("Kaç gün kalacaksınız?", min_value=1, max_value=30, value=3)
    interests = st.multiselect("İlgi alanlarınız neler?",
                               INTEREST_OPTIONS,
                               default=["Tarih", "Müzeler", "Yemek"])
    col3, col4 = st.columns(2)
    with col3:
        tempo = st.select_slider("Tempo", options=list(TEMPO_ACTIVITIES), value="Dengeli")
    with col4:
        party = st.selectbox("Kiminle seyahat ediyorsunuz?", TRAVEL_PARTY_OPTIONS, index=0)
    budget = st.select_slider("Bütçeniz nasıl?", options=["Ekonomik 💸", "Orta 💰", "Lüks 💎"], value="Orta 💰")
    submitted = st.form_submit_button("Planımı Oluştur!")

    if submitted:
        if not destination:
            st.warning("Lütfen bir destinasyon girin.")
        elif not ready:
            st.error(status_message)
        else:
            plan_json_text = generate_travel_plan(destination, duration, interests, budget, tempo, party)
            if plan_json_text:
                try:
                    st.session_state.plan_data = parse_plan_json(plan_json_text)
                    st.session_state.plan_inputs = {
                        "destination": destination,
                        "duration": int(duration),
                        "interests": list(interests),
                        "budget": budget,
                        "tempo": tempo,
                        "party": party,
                    }
                    clear_selection_widget_state()
                except json.JSONDecodeError:
                    st.error("Yapay zekadan gelen yanıt geçerli bir JSON formatında değil. Lütfen tekrar deneyin.")
                    st.session_state.plan_data = None

if st.session_state.plan_data:
    plan_data = st.session_state.plan_data
    city_name = plan_data.get('sehir', 'Gezi')
    st.header(f"✨ {city_name} için Harika Bir Gezi Planı ✨")

    expected_days = plan_data.get('gun_sayisi')
    if isinstance(expected_days, int):
        actual_days = {day.get('gun') for day in plan_data.get('plan', [])}
        missing_days = [day for day in range(1, expected_days + 1) if day not in actual_days]
        if missing_days:
            st.warning("Plan eksik gün içeriyor: " + ", ".join(map(str, missing_days)))

    all_days = plan_data.get('plan', [])
    total_activities = sum(len(day.get('aktiviteler', [])) for day in all_days)
    selected_activities = sum(
        1
        for day in all_days
        for activity in day.get('aktiviteler', [])
        if activity.get('secili', True)
    )
    st.caption(f"Gidecek olarak işaretlenen mekan: {selected_activities}/{total_activities}")

    with st.expander("✏️ Planı Düzenle: Gideceklerini Seç", expanded=False):
        st.caption(
            "Gitmeyeceğin mekanların işaretini kaldır ve 'Seçimi Uygula'ya bas. "
            "JSON kaydı tüm mekanları seçim durumlarıyla birlikte saklar."
        )
        with st.form("edit_plan_form"):
            for day_index, day in enumerate(all_days, start=1):
                day_number = day.get('gun', day_index)
                day_theme = day.get('tema', '')
                st.markdown(f"**Gün {day_number}: {day_theme}**")
                for activity_index, activity in enumerate(day.get('aktiviteler', [])):
                    label_parts = []
                    if activity.get('zaman'):
                        label_parts.append(str(activity['zaman']))
                    label_parts.append(str(activity.get('yer', 'Bilinmeyen yer')))
                    if activity.get('kategori'):
                        label_parts.append(f"({activity['kategori']})")
                    st.checkbox(
                        " · ".join(label_parts),
                        value=bool(activity.get('secili', True)),
                        key=f"keep_{day_index}_{activity_index}",
                    )
            apply_selection = st.form_submit_button("Seçimi Uygula")

        if apply_selection:
            for day_index, day in enumerate(all_days, start=1):
                for activity_index, activity in enumerate(day.get('aktiviteler', [])):
                    activity['secili'] = bool(
                        st.session_state.get(f"keep_{day_index}_{activity_index}", True)
                    )
            st.rerun()

    show_only_selected = st.toggle(
        "Sadece gidecekleri göster",
        value=True,
        key="show_only_selected",
        help="Kapatırsan gitmeyecek olarak işaretlediğin mekanlar üstü çizili görünür.",
    )

    locations = []
    missing = []
    failed_lookups = 0

    for day in all_days:
        day_number = day.get('gun', '?')
        day_theme = day.get('tema', '')
        activities = day.get('aktiviteler', [])
        selected_in_day = sum(1 for activity in activities if activity.get('secili', True))
        with st.expander(
            f"🗓️ **Gün {day_number}: {day_theme}** "
            f"({selected_in_day}/{len(activities)} gidecek)"
        ):
            visible_activities = [
                activity
                for activity in activities
                if activity.get('secili', True) or not show_only_selected
            ]
            if not visible_activities:
                st.caption("Bu gün için gidecek mekan seçilmedi.")
            for aktivite in visible_activities:
                is_selected = bool(aktivite.get('secili', True))
                place = aktivite.get('yer', 'Bilinmeyen yer')
                description = aktivite.get('aciklama', '')
                zaman = aktivite.get('zaman', '')
                kategori = aktivite.get('kategori', '')
                kategori_text = f" · _{kategori}_" if kategori else ""

                if is_selected:
                    coords = valid_coordinates(aktivite.get('lat'), aktivite.get('lon'))
                    if coords:
                        lat, lon = coords
                    else:
                        lat, lon, status = get_coordinates(place, city_name)
                        if status == "error":
                            failed_lookups += 1

                    if lat is not None and lon is not None:
                        locations.append({
                            'name': place,
                            'latitude': lat,
                            'longitude': lon,
                            'gun': day_number,
                            'tema': day_theme,
                            'time': zaman,
                            'kategori': kategori,
                            'aciklama': description,
                        })
                        st.markdown(f"- **⏰ {zaman}**: **{place}**{kategori_text}\n  - *{description}*")
                    else:
                        missing.append(place)
                        st.markdown(f"- **⏰ {zaman}**: **{place}**{kategori_text} _(Koordinat bulunamadı)_\n  - *{description}*")
                else:
                    st.markdown(
                        f"- ~~**⏰ {zaman}**: **{place}**~~{kategori_text} "
                        f"_(Gitmeyecek)_\n  - *{description}*"
                    )

    if failed_lookups:
        st.warning(
            f"{failed_lookups} mekan için konum servisine ulaşılamadı (ağ/DNS hatası). "
            "Yapay zekanın sağladığı koordinatlar varsa haritada gösterildi."
        )
    if missing:
        st.info("Haritada gösterilemeyen mekan(lar): " + ", ".join(dict.fromkeys(missing)))

    st.markdown("---")
    st.subheader("📍 Plandaki Mekanlar Haritası")
    default_style = DEFAULT_MAP_STYLE
    if carto_key_status() == "ok":
        default_style = "CartoDB Voyager (renkli)"
    style_name = st.selectbox(
        "Harita stili",
        options=list(MAP_STYLES),
        index=list(MAP_STYLES).index(default_style),
        key="map_style",
        help="CARTO stilleri ücretsiz bir Basemaps anahtarı ister; diğer stiller anahtarsız çalışır.",
    )
    if style_name.startswith("CartoDB"):
        carto_status = carto_key_status()
        if carto_status == "ok":
            st.caption("CARTO anahtarı doğrulandı.")
        elif carto_status == "missing":
            st.warning("Bu stil için CARTO_API_KEY gerekli. Anahtarsız bir stil seçin veya .env'e ekleyin.")
        elif carto_status in ("invalid", "restricted"):
            st.warning(
                "CARTO_API_KEY kabul edilmedi; haritada 'API KEY REQUIRED' filigranı görünebilir. "
                "Doğru ücretsiz Basemaps anahtarını https://carto.com/basemaps/apikey/ adresinden alıp .env'deki değeri güncelleyin."
            )
        else:
            st.caption("CARTO anahtarı doğrulanamadı (ağ hatası).")
    if locations:
        travel_map = build_travel_map(locations, style_name)
        st_folium(
            travel_map,
            use_container_width=True,
            height=540,
            returned_objects=[],
            key="travel_map",
        )
        st.caption("İşaretçiler günlere göre renklidir; aynı günün rotası kesik çizgiyle bağlanmıştır.")
    elif selected_activities == 0:
        st.info("Haritada göstermek için en az bir mekanı 'gidecek' olarak işaretleyin.")
    else:
        city_coords, _ = _geocode_with_retry(plan_data['sehir'], "tr")
        if city_coords:
            city_map = create_base_map(list(city_coords), 12, style_name)
            folium.Marker(
                list(city_coords),
                popup=plan_data['sehir'],
                tooltip=plan_data['sehir'],
                icon=folium.Icon(color="blue", icon="info-sign"),
            ).add_to(city_map)
            st_folium(
                city_map,
                use_container_width=True,
                height=460,
                returned_objects=[],
                key="city_map",
            )
            st.info("Mekan koordinatları bulunamadığı için şehir merkezi gösteriliyor.")
        else:
            st.info("Haritada gösterilecek geçerli bir mekan bulunamadı. Lütfen planı kontrol edin veya tekrar deneyin.")

    st.markdown("---")
    with st.expander("💾 Planı Dışa Aktar", expanded=False):
        export_inputs = dict(st.session_state.get("plan_inputs", {}))
        export_inputs["map_style"] = st.session_state.get("map_style", style_name)
        payload = build_export_payload(plan_data, export_inputs)
        filename_base = f"{slugify_filename(city_name)}-{datetime.now().strftime('%Y%m%d')}"
        json_data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

        col_json, col_html, col_kml = st.columns(3)
        with col_json:
            st.download_button(
                "📄 Planı JSON indir",
                data=json_data,
                file_name=f"{filename_base}.json",
                mime="application/json",
                use_container_width=True,
            )
        with col_html:
            if locations:
                export_style = export_style_for_html(style_name)
                export_map = build_travel_map(locations, export_style)
                st.download_button(
                    "🗺️ Haritayı HTML indir",
                    data=export_map.get_root().render(),
                    file_name=f"{filename_base}-harita.html",
                    mime="text/html",
                    use_container_width=True,
                )
                if export_style != style_name:
                    st.caption(
                        "OpenStreetMap/CARTO karoları tarayıcıdan açılan HTML "
                        "dosyalarında engellenebildiği için harita Esri Sokak "
                        "Haritası ile oluşturuldu."
                    )
            else:
                st.button("🗺️ Haritayı HTML indir", disabled=True, use_container_width=True)
        with col_kml:
            if locations:
                st.download_button(
                    "📍 KML indir",
                    data=build_kml(plan_data, locations),
                    file_name=f"{filename_base}.kml",
                    mime="application/vnd.google-earth.kml+xml",
                    use_container_width=True,
                )
            else:
                st.button("📍 KML indir", disabled=True, use_container_width=True)

        st.caption(
            "JSON dosyası seçim durumlarını da saklar; 'Kayıtlı Plan Yükle' bölümünden "
            "geri yükleyebilirsiniz. KML ve HTML yalnızca gidecek olarak işaretlenen "
            "mekanları içerir."
        )
