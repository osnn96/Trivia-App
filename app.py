import streamlit as st

import os
import re
import json
import time
import html
import unicodedata
import requests
import folium
from datetime import datetime, timezone
from urllib.parse import quote
from xml.sax.saxutils import escape as xml_escape
from dotenv import load_dotenv
from geopy.geocoders import Nominatim
from streamlit_folium import st_folium
from optimizer import haversine_km, optimize_plan_routes, parse_lat_lon_text
from i18n import (
    BUDGET_OPTIONS,
    LANGUAGES,
    budget_label,
    budget_option_label,
    get_language,
    interest_label,
    language_label,
    map_style_label,
    party_label,
    prompt_language_name,
    t,
    tempo_label,
)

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
        return False, t("provider_unknown", provider=PROVIDER)
    key_env, _, _ = PROVIDER_CONFIG[PROVIDER]
    if not os.getenv(key_env):
        return False, t("provider_missing_key", key=key_env)
    return True, t("provider_active", provider=PROVIDER)


def _generate_groq(prompt):
    from groq import Groq

    _, model_env, default_model = PROVIDER_CONFIG["groq"]
    model_name = os.getenv(model_env, default_model)
    client = Groq(api_key=os.getenv("GROQ_API_KEY"))
    max_tokens = int(os.getenv("GROQ_MAX_COMPLETION_TOKENS", "16000"))
    messages = [
        {"role": "system", "content": "Return only valid JSON. Do not add explanations or markdown."},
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
        raise RuntimeError(t("error_token_limit"))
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
                {"role": "system", "content": "Return only valid JSON. Do not add explanations or markdown."},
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
    raise ValueError(t("error_unsupported_provider", provider=PROVIDER))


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
    text = text.replace("ı", "i").replace("ß", "ss")
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    return text or "gezi-plani"


def validate_plan_data(plan):
    if not isinstance(plan, dict):
        return t("validate_not_object")
    if not isinstance(plan.get("sehir"), str) or not plan["sehir"].strip():
        return t("validate_city_missing")
    days = plan.get("plan")
    if not isinstance(days, list) or not days:
        return t("validate_plan_missing")

    for index, day in enumerate(days, start=1):
        if not isinstance(day, dict):
            return t("validate_day_invalid")
        try:
            day["gun"] = int(day.get("gun", index))
        except (TypeError, ValueError):
            day["gun"] = index
        if not isinstance(day.get("aktiviteler"), list):
            return t("validate_activities_missing", day=day["gun"])
        for activity in day["aktiviteler"]:
            if not isinstance(activity, dict):
                return t("validate_activity_invalid", day=day["gun"])
            selected = activity.get("secili", True)
            if isinstance(selected, str):
                selected = selected.strip().lower() not in (
                    "", "0", "false", "hayir", "hayır", "no", "nein",
                )
            activity["secili"] = bool(selected)

    try:
        plan["gun_sayisi"] = int(plan.get("gun_sayisi", len(days)))
    except (TypeError, ValueError):
        plan["gun_sayisi"] = len(days)

    accommodation = plan.get("konaklama")
    if accommodation is not None:
        if isinstance(accommodation, dict):
            coords = valid_coordinates(accommodation.get("lat"), accommodation.get("lon"))
            name = str(accommodation.get("yer", "")).strip()
            if coords and name:
                plan["konaklama"] = {
                    "yer": name,
                    "lat": coords[0],
                    "lon": coords[1],
                    "donus": bool(accommodation.get("donus", True)),
                }
            else:
                plan.pop("konaklama", None)
        else:
            plan.pop("konaklama", None)

    return None


def clear_selection_widget_state():
    for key in list(st.session_state.keys()):
        if key.startswith("keep_"):
            del st.session_state[key]


def parse_uploaded_plan(uploaded_file):
    try:
        raw = uploaded_file.getvalue()
    except Exception as error:
        return None, {}, t("import_read_error", error=error)
    if len(raw) > 2 * 1024 * 1024:
        return None, {}, t("import_too_large")
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as error:
        return None, {}, t("import_invalid_json", error=error)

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


def build_kml(plan_data, locations, accommodation=None):
    city = str(plan_data.get("sehir", "")).strip() or t("unknown_place")
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<kml xmlns="http://www.opengis.net/kml/2.2">',
        "<Document>",
        f"<name>{xml_escape(t('kml_title', city=city))}</name>",
    ]
    acc_coords = (
        valid_coordinates(accommodation.get("lat"), accommodation.get("lon"))
        if isinstance(accommodation, dict)
        else None
    )
    acc_name = str(accommodation.get("yer", "")).strip() if isinstance(accommodation, dict) else ""
    if acc_coords and acc_name:
        parts.extend([
            "<Placemark>",
            f"<name>{xml_escape(t('kml_accommodation', name=acc_name))}</name>",
            "<Point><coordinates>",
            f"{acc_coords[1]},{acc_coords[0]},0",
            "</coordinates></Point>",
            "</Placemark>",
        ])
    days = sorted({loc["gun"] for loc in locations})
    for day in days:
        day_locations = [loc for loc in locations if loc["gun"] == day]
        theme = str(day_locations[0].get("tema", ""))
        parts.append("<Folder>")
        parts.append(
            f"<name>{xml_escape(t('kml_day', day=day, theme=theme))}</name>"
        )
        for loc in day_locations:
            name = xml_escape(str(loc.get("name", "")))
            description_parts = []
            if loc.get("time"):
                description_parts.append(t("kml_time", time=loc["time"]))
            if loc.get("kategori"):
                description_parts.append(
                    t("kml_category", category=loc["kategori"])
                )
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
                f"<name>{xml_escape(t('kml_route', day=day))}</name>",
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

    lang = get_language()
    candidates = [part.strip() for part in clean_name.split("&") if part.strip()]
    for candidate in candidates:
        queries = list(dict.fromkeys([
            (f"{candidate}, {city}", lang),
            (f"{candidate}, {city}", "en"),
            (candidate, lang),
            (candidate, "en"),
        ]))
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


@st.cache_data(show_spinner=False, ttl=60 * 60 * 24)
def _city_center_coordinates(city_name, language):
    for lang in dict.fromkeys((language, "en")):
        coords, _error = _geocode_with_retry(city_name, lang)
        if coords:
            return coords
    return None


def audit_activity_coordinates(plan_data, city_name, max_city_distance_km=2.0):
    """Verify AI-provided coordinates and replace clearly implausible ones with geocoder results."""
    city_center = _city_center_coordinates(city_name, get_language())
    corrected = 0

    for day in plan_data.get("plan", []):
        for activity in day.get("aktiviteler", []):
            if not activity.get("secili", True):
                continue
            place = str(activity.get("yer") or "").strip()
            if not place:
                continue

            current = valid_coordinates(activity.get("lat"), activity.get("lon"))
            needs_lookup = current is None
            if current and city_center:
                needs_lookup = haversine_km(
                    current[0], current[1], city_center[0], city_center[1]
                ) > max_city_distance_km
            if not needs_lookup:
                continue

            lat, lon, status = get_coordinates(place, city_name)
            if status != "ok" or lat is None or lon is None:
                continue
            if current and haversine_km(current[0], current[1], lat, lon) < 0.25:
                continue

            activity["lat"] = lat
            activity["lon"] = lon
            corrected += 1

    return corrected


def resolve_accommodation(query, city_name):
    """Resolve user-entered accommodation text or 'lat, lon' into a normalized dict."""
    cleaned = (query or "").strip()
    if not cleaned:
        return None, None
    parsed = parse_lat_lon_text(cleaned)
    if parsed:
        return {
            "yer": cleaned,
            "lat": parsed[0],
            "lon": parsed[1],
            "donus": True,
        }, None
    lat, lon, status = get_coordinates(cleaned, city_name)
    if status == "ok" and lat is not None and lon is not None:
        return {
            "yer": cleaned,
            "lat": lat,
            "lon": lon,
            "donus": True,
        }, None
    if status == "error":
        return None, t("accommodation_lookup_error", query=cleaned)
    return None, t("accommodation_not_found", query=cleaned)


def populate_missing_coordinates(plan_data, city_name):
    """Fill missing activity coordinates using Nominatim so route optimization covers all stops."""
    for day in plan_data.get("plan", []):
        for activity in day.get("aktiviteler", []):
            if not activity.get("secili", True):
                continue
            if valid_coordinates(activity.get("lat"), activity.get("lon")):
                continue
            place = activity.get("yer")
            if not place:
                continue
            lat, lon, status = get_coordinates(place, city_name)
            if status == "ok" and lat is not None and lon is not None:
                activity["lat"] = lat
                activity["lon"] = lon


def build_plan_prompt(destination, duration, interests, budget, tempo, party, start_day, end_day, excluded_places, accommodation=""):
    budget_text = budget_label(budget)
    activity_range = TEMPO_ACTIVITIES.get(tempo, TEMPO_ACTIVITIES["Dengeli"])
    end_time = TEMPO_END_TIMES.get(tempo, TEMPO_END_TIMES["Dengeli"])
    interests_text = ", ".join(interest_label(item) for item in interests) if interests else t("prompt_not_specified")
    tempo_text = tempo_label(tempo)
    party_text = party_label(party)
    categories_text = ", ".join(interest_label(item) for item in INTEREST_OPTIONS)
    output_language = prompt_language_name()
    output_language_rule = t("prompt_output_language", language=output_language)
    economy_text = budget_label("Ekonomik")
    luxury_text = budget_label("Lüks")
    nightlife_text = interest_label("Gece Hayatı")
    check_hours_note = t("prompt_check_hours_note")
    party_family_text = party_label("Aile (çocuklu)")
    party_solo_text = party_label("Solo")
    party_couple_text = party_label("Çift (sevgili/eş)")
    party_friends_text = party_label("Arkadaş grubu (2-4 kişi)")
    party_big_group_text = party_label("Yoğun arkadaş grubu (4+ kişi)")
    example_theme = t("prompt_example_theme")
    example_place = t("prompt_example_place")
    example_category = t("prompt_example_category")
    example_description = t("prompt_example_description")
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
    accommodation_profile = ""
    accommodation_rule = ""
    clean_accommodation = (accommodation or "").strip()
    if clean_accommodation:
        accommodation_profile = f"\n    - Konaklama: {clean_accommodation}"
        accommodation_rule = f"\n    - {t('accommodation_prompt_rule', accommodation=clean_accommodation)}"
    prompt = f"""
    Sen, {destination} şehrini çok iyi tanıyan, deneyimli ve profesyonel bir yerel seyahat planlamacısısın.
    Görevin; kullanıcının profiline göre gerçekten uygulanabilir, dengeli, yüksek kaliteli ve yerel bir gezi planı hazırlamak.
    Çıktıyı MUTLAKA ve SADECE geçerli JSON formatında ver. JSON dışında hiçbir açıklama, markdown veya kod bloğu ekleme.
    ÇIKTI DİLİ: {output_language}
    - {output_language_rule}

    KULLANICI PROFİLİ:
    - Şehir: {destination}
    - Süre: {duration} gün
    - İlgi alanları: {interests_text}
    - Bütçe: {budget_text}
    - Tempo: {tempo_text} (günde {activity_range} aktivite)
    - Seyahat grubu: {party_text}{accommodation_profile}

    BU İSTEĞİN KAPSAMI:
    - Toplam plan {duration} gün sürecek.
    - {scope_text}
    - Plan dizisinde yalnızca {start_day}-{end_day} aralığındaki günler yer alsın; başka gün ekleme.
    - Her gün için {activity_range} aktivite olsun; hiçbir günü eksik bırakma.{accommodation_rule}
    {excluded_text}

    SEÇİM İLKELERİ (çok önemli):
    1. Her gün en az 1, mümkünse 2 ikonik "mutlaka görülmesi gereken" durak ekle. Kullanıcı ilgi alanında olmasa bile şehrin kimliğini temsil eden yerleri değerlendir.
    2. Şehrin dünyaca bilinen niş kimlik öğelerini (ünlü müze, otomobil/teknoloji merkezi, stadyum, ikonik yapı, ünlü park gibi) ilgi alanı seçilmemiş olsa bile en az bir kez değerlendir.
    3. Kullanıcının ilgi alanlarına uygun aktivitelere ağırlık ver; ancak planı tek kategoriye boğma. Her gün farklı kategorilerden dengeli bir karışım kur.
    4. Turistik tuzaklardan, zincir restoranlardan ve düşük değerli dolgu aktivitelerden kaçın. Yerel halkın gerçekten tercih ettiği yerleri öner.
    5. Aynı gün içindeki yerleri coğrafi olarak yakın seç; gereksiz çapraz geçiş yapma. Günler arasında aynı yeri tekrar etme.
    6. Müzelerin kapalı günlerini (örn. Pazartesi) ve açılış saatlerini dikkate al. Emin değilsen açıklamada "{check_hours_note}" notu ekle.
    7. Bütçe "{economy_text}" ise ücretsiz/ucuz aktivitelere, sokak lezzetlerine, toplu taşımaya ve ücretsiz yürüyüş turlarına öncelik ver; pahalı girişleri sadece ikonikse ekle. "{luxury_text}" ise özel ve konforlu deneyimler ekle.
    8. Yemek önerilerinde genel ifadeler yerine spesifik mekan/işletme adı ve semt ver; ortalama fiyat aralığı belirt.
    9. Her aktivite için aşağıdaki etiketlerden birine uygun "kategori" alanı ekle:
       {categories_text}.
    10. Uydurma mekan, isim veya koordinat verme. Koordinattan emin değilsen lat ve lon alanlarına null yaz.
    11. Seyahat grubuna göre seçim yap: "{party_family_text}" ise çocuk dostu, yorucu olmayan ve kısa mesafeli aktiviteleri; "{party_solo_text}" ise sosyal/yerel deneyimleri; "{party_couple_text}" ise atmosferik ve romantik yerleri öne çıkar. "{party_friends_text}" ise sosyal, eğlenceli ve paylaşımlı deneyimlere; "{party_big_group_text}" ise grup rezervasyonuna uygun, geniş mekânlı, ulaşımı kolay ve birlikte yapılabilir aktivitelere ağırlık ver.

    ZAMAN VE ROTA KURALLARI:
    - Günlük program 09:00'da başlasın, {end_time} civarında bitsin.
    - Aktiviteler arasında gerçekçi ulaşım süresi bırak (yürüme/metro/taksi).
    - Yemek molaları 45-75 dakika olsun.
    - Büyük müzeler için bile maksimum 2.5 saat ayır.
    - Akşam saatlerini de planla: aperitif, akşam yemeği, gece hayatı vb.
    - "{nightlife_text}" seçildiyse mutlaka gece aktivitesi ekle.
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
          "tema": "{example_theme}",
          "aktiviteler": [
            {{
              "zaman": "09:00-10:30",
              "yer": "{example_place}",
              "kategori": "{example_category}",
              "lat": 41.9028,
              "lon": 12.4964,
              "aciklama": "{example_description}"
            }}
          ]
        }}
      ]
    }}

    Lütfen yukarıdaki formata tam uyan, gerçek yerel bilgiye dayanan ve kullanıcı profilini gerçekten yansıtan bir plan oluştur.
    """
    return prompt


def generate_travel_plan(destination, duration, interests, budget, tempo, party, accommodation=""):
    chunk_size = max(1, int(os.getenv("PLAN_DAYS_PER_REQUEST", "3")))
    ranges = [
        (start, min(start + chunk_size - 1, duration))
        for start in range(1, duration + 1, chunk_size)
    ]
    all_days = []
    planned_places = []
    errors = []
    progress = st.progress(0.0, text=t("progress_preparing"))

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
            start, end, planned_places, accommodation=accommodation,
        )
        return parse_plan_json(generate_json(prompt))

    try:
        for index, (start, end) in enumerate(ranges):
            progress.progress(index / max(len(ranges), 1), text=t("progress_planning_day", start=start, end=end))
            chunk_data = None
            last_error = None
            for _ in range(2):
                try:
                    chunk_data = request_range(start, end)
                    break
                except Exception as e:
                    last_error = e
            if chunk_data is None:
                errors.append(
                    t("error_day_range", start=start, end=end, error=last_error)
                )
            else:
                add_days(chunk_data, start, end)
            progress.progress((index + 1) / max(len(ranges), 1), text=t("progress_day_done", start=start, end=end))

        present = {day.get("gun") for day in all_days}
        missing_days = [day for day in range(1, duration + 1) if day not in present]
        for day_number in missing_days:
            progress.progress(0.95, text=t("progress_completing_day", day=day_number))
            try:
                chunk_data = request_range(day_number, day_number)
                add_days(chunk_data, day_number, day_number)
            except Exception as e:
                errors.append(t("error_day_single", day=day_number, error=e))

        all_days.sort(key=lambda day: day.get("gun", 0))
        if not all_days:
            details = "; ".join(errors) if errors else t("error_try_again")
            st.error(t("error_plan_not_created", details=details))
            return None
        if len(all_days) < duration:
            st.warning(t("warning_partial_days", created=len(all_days), duration=duration))
        return json.dumps(
            {"sehir": destination, "gun_sayisi": duration, "plan": all_days},
            ensure_ascii=False,
        )
    except Exception as e:
        st.error(t("error_plan_generation", error=e))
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
        name=map_style_label(style_name),
        attr=style["attr"],
        max_zoom=style["max_zoom"],
        subdomains=style.get("subdomains", "abc"),
        control=False,
    ).add_to(base_map)
    return base_map


def build_travel_map(locations, style_name, accommodation=None):
    latitudes = [loc["latitude"] for loc in locations]
    longitudes = [loc["longitude"] for loc in locations]
    acc_coords = (
        valid_coordinates(accommodation.get("lat"), accommodation.get("lon"))
        if isinstance(accommodation, dict)
        else None
    )
    if acc_coords:
        latitudes.append(acc_coords[0])
        longitudes.append(acc_coords[1])

    center = [sum(latitudes) / len(latitudes), sum(longitudes) / len(longitudes)]
    lat_span = max(latitudes) - min(latitudes)
    lon_span = max(longitudes) - min(longitudes)
    tight = lat_span < 0.005 and lon_span < 0.005

    travel_map = create_base_map(center, 15 if tight else 12, style_name)

    if acc_coords:
        acc_name = str(accommodation.get("yer") or t("map_accommodation_label"))
        acc_label = t("map_accommodation_label")
        folium.Marker(
            [acc_coords[0], acc_coords[1]],
            popup=folium.Popup(
                f"<b>🏨 {html.escape(acc_label)}</b><br>{html.escape(acc_name)}",
                max_width=260,
            ),
            tooltip=f"🏨 {acc_name}",
            icon=folium.DivIcon(
                html=(
                    '<div style="background:#111827;color:#fff;border-radius:50%;'
                    "width:32px;height:32px;display:flex;align-items:center;justify-content:center;"
                    'font-size:16px;border:2px solid #fff;'
                    'box-shadow:0 2px 6px rgba(0,0,0,.5)">🏨</div>'
                ),
                icon_size=(32, 32),
                icon_anchor=(16, 16),
            ),
        ).add_to(travel_map)

    days = sorted({loc["gun"] for loc in locations})
    for index, day in enumerate(days):
        color = DAY_COLORS[index % len(DAY_COLORS)]
        feature_group = folium.FeatureGroup(name=t("map_day", day=day))
        day_locations = [loc for loc in locations if loc["gun"] == day]
        points = []
        for order, loc in enumerate(day_locations, start=1):
            points.append([loc["latitude"], loc["longitude"]])
            kategori = loc.get("kategori", "")
            kategori_html = (
                f"<br>{html.escape(t('map_category', category=kategori))}"
                if kategori else ""
            )
            popup = folium.Popup(
                f"<b>{order}. {html.escape(str(loc['name']))}</b><br>"
                f"{html.escape(t('map_popup_day', day=loc['gun'], theme=loc['tema']))}<br>"
                f"{html.escape(t('map_time', time=loc['time']))}{kategori_html}",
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
        route_points = list(points)
        if acc_coords and route_points:
            acc_point = [acc_coords[0], acc_coords[1]]
            route_points = [acc_point] + route_points
            if accommodation.get("donus", True):
                route_points.append(acc_point)
        if len(route_points) > 1:
            folium.PolyLine(
                route_points,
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


def format_optimize_message(result):
    """Format optimizer summary metrics into a localized level and message."""
    if not isinstance(result, dict):
        return None, None
    status = result.get("status")
    if status == "improved":
        before = result["before_km"]
        after = result["after_km"]
        saved = result["saved_km"]
        pct = (saved / before * 100.0) if before > 0 else 0.0
        return "success", t(
            "optimize_result_improved",
            before=before,
            after=after,
            saved=saved,
            pct=pct,
        )
    if status == "optimal":
        return "info", t("optimize_result_already_optimal", after=result["after_km"])
    if status == "no_valid_places":
        return "info", t("optimize_no_valid_places")
    return None, None


def main():
    st.set_page_config(page_title="Smart Travel Planner", page_icon="🌍")

    if "language" not in st.session_state:
        st.session_state.language = "tr"

    _, language_column = st.columns([4.5, 1])
    with language_column:
        # Keep a constant widget label so changing language never changes the widget ID.
        st.selectbox(
            "Language",
            LANGUAGES,
            format_func=language_label,
            key="language",
            label_visibility="collapsed",
        )

    current_lang = get_language()
    st.title(t("app_title"))
    st.write(t("app_subtitle"))

    ready, status_message = provider_status()
    if not ready:
        st.warning(status_message)
    else:
        st.caption(status_message)

    if 'plan_data' not in st.session_state:
        st.session_state.plan_data = None

    with st.expander(t("load_expander"), expanded=False):
        uploaded_plan = st.file_uploader(t("upload_label"), type=["json"])
        if st.button(t("load_button"), disabled=uploaded_plan is None):
            loaded_plan, loaded_inputs, load_error = parse_uploaded_plan(uploaded_plan)
            if load_error:
                st.error(load_error)
            else:
                with st.spinner(t("coordinates_checking")):
                    audit_activity_coordinates(
                        loaded_plan,
                        loaded_plan.get("sehir", ""),
                    )
                st.session_state.plan_data = loaded_plan
                st.session_state.plan_inputs = loaded_inputs
                st.session_state.pop("accommodation_warning", None)
                st.session_state.pop("last_optimize_result", None)
                if loaded_inputs.get("map_style") in MAP_STYLES:
                    st.session_state.selected_map_style = loaded_inputs["map_style"]
                clear_selection_widget_state()
                st.success(t("load_success"))
                st.rerun()

    with st.form("travel_form"):
        st.header(t("form_header"))
        col1, col2 = st.columns(2)
        with col1:
            destination = st.text_input(
                t("destination_label"),
                placeholder=t("destination_placeholder"),
            )
        with col2:
            duration = st.number_input(
                t("duration_label"),
                min_value=1,
                max_value=30,
                value=3,
            )
        interests = st.multiselect(
            t("interests_label"),
            INTEREST_OPTIONS,
            default=["Tarih", "Müzeler", "Yemek"],
            format_func=lambda v, lang=current_lang: interest_label(v, lang),
        )
        col3, col4 = st.columns(2)
        with col3:
            tempo = st.select_slider(
                t("tempo_label"),
                options=list(TEMPO_ACTIVITIES),
                value="Dengeli",
                format_func=lambda v, lang=current_lang: tempo_label(v, lang),
            )
        with col4:
            party = st.selectbox(
                t("party_label"),
                TRAVEL_PARTY_OPTIONS,
                index=0,
                format_func=lambda v, lang=current_lang: party_label(v, lang),
            )
        budget = st.select_slider(
            t("budget_label"),
            options=BUDGET_OPTIONS,
            value="Orta",
            format_func=lambda v, lang=current_lang: budget_option_label(v, lang),
        )
        accommodation_input = st.text_input(
            t("accommodation_label"),
            placeholder=t("accommodation_placeholder"),
            help=t("accommodation_help"),
        )
        submitted = st.form_submit_button(t("submit_button"))

        if submitted:
            if not destination:
                st.warning(t("warning_destination"))
            elif not ready:
                st.error(status_message)
            else:
                st.session_state.pop("accommodation_warning", None)
                st.session_state.pop("last_optimize_result", None)
                plan_json_text = generate_travel_plan(
                    destination,
                    duration,
                    interests,
                    budget,
                    tempo,
                    party,
                    accommodation=accommodation_input,
                )
                if plan_json_text:
                    try:
                        generated_plan = parse_plan_json(plan_json_text)
                        with st.spinner(t("coordinates_checking")):
                            audit_activity_coordinates(generated_plan, destination)
                        clean_acc = accommodation_input.strip()
                        if clean_acc:
                            acc_data, acc_warning = resolve_accommodation(clean_acc, destination)
                            if acc_data:
                                generated_plan["konaklama"] = acc_data
                                st.session_state.last_optimize_result = optimize_plan_routes(
                                    generated_plan,
                                    acc_data,
                                    round_trip=bool(acc_data.get("donus", True)),
                                )
                            elif acc_warning:
                                st.session_state.accommodation_warning = acc_warning
                        st.session_state.plan_data = generated_plan
                        st.session_state.plan_inputs = {
                            "destination": destination,
                            "duration": int(duration),
                            "interests": list(interests),
                            "budget": budget,
                            "tempo": tempo,
                            "party": party,
                            "accommodation": clean_acc,
                            "language": get_language(),
                        }
                        clear_selection_widget_state()
                    except json.JSONDecodeError:
                        st.error(t("error_invalid_json"))
                        st.session_state.plan_data = None

    if st.session_state.plan_data:
        plan_data = st.session_state.plan_data
        city_name = plan_data.get('sehir') or t("unknown_place")
        st.header(t("plan_header", city=city_name))

        expected_days = plan_data.get('gun_sayisi')
        if isinstance(expected_days, int):
            actual_days = {day.get('gun') for day in plan_data.get('plan', [])}
            missing_days = [day for day in range(1, expected_days + 1) if day not in actual_days]
            if missing_days:
                st.warning(t("warning_missing_days", days=", ".join(map(str, missing_days))))

        all_days = plan_data.get('plan', [])
        total_activities = sum(len(day.get('aktiviteler', [])) for day in all_days)
        selected_activities = sum(
            1
            for day in all_days
            for activity in day.get('aktiviteler', [])
            if activity.get('secili', True)
        )
        st.caption(
            t(
                "caption_selected_count",
                selected=selected_activities,
                total=total_activities,
            )
        )

        if st.session_state.get("accommodation_warning"):
            st.warning(st.session_state["accommodation_warning"])
        opt_level, opt_msg = format_optimize_message(st.session_state.get("last_optimize_result"))
        if opt_msg:
            getattr(st, opt_level)(opt_msg)

        current_accommodation = plan_data.get("konaklama")
        with st.expander(t("accommodation_section_title"), expanded=bool(current_accommodation)):
            if isinstance(current_accommodation, dict) and valid_coordinates(
                current_accommodation.get("lat"), current_accommodation.get("lon")
            ):
                st.markdown(
                    t(
                        "accommodation_active",
                        name=current_accommodation.get("yer", ""),
                        lat=float(current_accommodation["lat"]),
                        lon=float(current_accommodation["lon"]),
                    )
                )
            acc_query = st.text_input(
                t("accommodation_input_label"),
                value=(
                    current_accommodation.get("yer", "")
                    if isinstance(current_accommodation, dict)
                    else ""
                ),
                placeholder=t("accommodation_placeholder"),
            )
            acc_round_trip = st.checkbox(
                t("accommodation_round_trip"),
                value=(
                    bool(current_accommodation.get("donus", True))
                    if isinstance(current_accommodation, dict)
                    else True
                ),
            )
            col_opt, col_clear = st.columns([3, 1])
            with col_opt:
                optimize_clicked = st.button(
                    t("accommodation_optimize_btn"),
                    use_container_width=True,
                )
            with col_clear:
                clear_acc_clicked = st.button(
                    t("accommodation_clear_btn"),
                    disabled=not bool(current_accommodation),
                    use_container_width=True,
                )

            if clear_acc_clicked:
                plan_data.pop("konaklama", None)
                st.session_state.pop("accommodation_warning", None)
                st.session_state.pop("last_optimize_result", None)
                st.rerun()

            if optimize_clicked:
                st.session_state.pop("accommodation_warning", None)
                clean_query = acc_query.strip()
                target_acc = None
                if clean_query:
                    existing_name = (
                        current_accommodation.get("yer", "")
                        if isinstance(current_accommodation, dict)
                        else ""
                    )
                    if (
                        isinstance(current_accommodation, dict)
                        and clean_query == existing_name
                        and valid_coordinates(current_accommodation.get("lat"), current_accommodation.get("lon"))
                    ):
                        target_acc = dict(current_accommodation)
                    else:
                        target_acc, acc_warning = resolve_accommodation(clean_query, city_name)
                        if acc_warning:
                            st.session_state.accommodation_warning = acc_warning
                            st.rerun()
                elif isinstance(current_accommodation, dict) and valid_coordinates(
                    current_accommodation.get("lat"), current_accommodation.get("lon")
                ):
                    target_acc = dict(current_accommodation)
                else:
                    st.warning(t("accommodation_missing_input"))

                if target_acc:
                    target_acc["donus"] = bool(acc_round_trip)
                    with st.spinner(t("coordinates_checking")):
                        audit_activity_coordinates(plan_data, city_name)
                    plan_data["konaklama"] = target_acc
                    st.session_state.last_optimize_result = optimize_plan_routes(
                        plan_data,
                        target_acc,
                        round_trip=bool(acc_round_trip),
                    )
                    clear_selection_widget_state()
                    st.rerun()

        with st.expander(t("edit_expander"), expanded=False):
            st.caption(t("edit_caption"))
            with st.form("edit_plan_form"):
                for day_index, day in enumerate(all_days, start=1):
                    day_number = day.get('gun', day_index)
                    day_theme = day.get('tema', '')
                    st.markdown(t("edit_day", day=day_number, theme=day_theme))
                    for activity_index, activity in enumerate(day.get('aktiviteler', [])):
                        label_parts = []
                        if activity.get('zaman'):
                            label_parts.append(str(activity['zaman']))
                        label_parts.append(str(activity.get('yer', t("unknown_place"))))
                        if activity.get('kategori'):
                            label_parts.append(f"({activity['kategori']})")
                        st.checkbox(
                            " · ".join(label_parts),
                            value=bool(activity.get('secili', True)),
                            key=f"keep_{day_index}_{activity_index}",
                        )
                apply_selection = st.form_submit_button(t("apply_selection"))

            if apply_selection:
                for day_index, day in enumerate(all_days, start=1):
                    for activity_index, activity in enumerate(day.get('aktiviteler', [])):
                        activity['secili'] = bool(
                            st.session_state.get(f"keep_{day_index}_{activity_index}", True)
                        )
                st.rerun()

        if "show_only_selected_value" not in st.session_state:
            st.session_state.show_only_selected_value = True
        show_only_selected = st.toggle(
            t("show_only_selected"),
            value=st.session_state.show_only_selected_value,
            help=t("show_only_selected_help"),
        )
        st.session_state.show_only_selected_value = show_only_selected

        locations = []
        missing = []
        failed_lookups = 0

        for day in all_days:
            day_number = day.get('gun', '?')
            day_theme = day.get('tema', '')
            activities = day.get('aktiviteler', [])
            selected_in_day = sum(1 for activity in activities if activity.get('secili', True))
            with st.expander(
                t(
                    "day_expander",
                    day=day_number,
                    theme=day_theme,
                    selected=selected_in_day,
                    total=len(activities),
                )
            ):
                visible_activities = [
                    activity
                    for activity in activities
                    if activity.get('secili', True) or not show_only_selected
                ]
                if not visible_activities:
                    st.caption(t("no_selected_for_day"))
                for aktivite in visible_activities:
                    is_selected = bool(aktivite.get('secili', True))
                    place = aktivite.get('yer') or t("unknown_place")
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
                            if status == "ok" and lat is not None and lon is not None:
                                aktivite["lat"] = lat
                                aktivite["lon"] = lon
                            elif status == "error":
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
                            st.markdown(
                                f"- **⏰ {zaman}**: **{place}**{kategori_text} "
                                f"_({t('coordinate_not_found')})_\n  - *{description}*"
                            )
                    else:
                        st.markdown(
                            f"- ~~**⏰ {zaman}**: **{place}**~~{kategori_text} "
                            f"_({t('not_going')})_\n  - *{description}*"
                        )

        if failed_lookups:
            st.warning(t("warning_failed_lookups", count=failed_lookups))
        if missing:
            st.info(t("info_missing_places", places=", ".join(dict.fromkeys(missing))))

        st.markdown("---")
        st.subheader(t("map_subheader"))
        default_style = DEFAULT_MAP_STYLE
        if carto_key_status() == "ok":
            default_style = "CartoDB Voyager (renkli)"
        current_style = st.session_state.get("selected_map_style", default_style)
        if current_style not in MAP_STYLES:
            current_style = default_style
        style_name = st.selectbox(
            t("map_style_label"),
            options=list(MAP_STYLES),
            index=list(MAP_STYLES).index(current_style),
            format_func=lambda v, lang=current_lang: map_style_label(v, lang),
            help=t("map_style_help"),
        )
        st.session_state.selected_map_style = style_name
        if style_name.startswith("CartoDB"):
            carto_status = carto_key_status()
            if carto_status == "ok":
                st.caption(t("carto_ok"))
            elif carto_status == "missing":
                st.warning(t("carto_missing"))
            elif carto_status in ("invalid", "restricted"):
                st.warning(t("carto_invalid"))
            else:
                st.caption(t("carto_unknown"))
        active_accommodation = plan_data.get("konaklama")
        if locations:
            travel_map = build_travel_map(locations, style_name, accommodation=active_accommodation)
            st_folium(
                travel_map,
                use_container_width=True,
                height=540,
                returned_objects=[],
                key="travel_map",
            )
            st.caption(t("map_caption"))
        elif selected_activities == 0:
            st.info(t("info_select_one"))
        else:
            city_coords, _ = _geocode_with_retry(city_name, get_language())
            if city_coords:
                city_map = create_base_map(list(city_coords), 12, style_name)
                folium.Marker(
                    list(city_coords),
                    popup=city_name,
                    tooltip=city_name,
                    icon=folium.Icon(color="blue", icon="info-sign"),
                ).add_to(city_map)
                st_folium(
                    city_map,
                    use_container_width=True,
                    height=460,
                    returned_objects=[],
                    key="city_map",
                )
                st.info(t("info_city_center"))
            else:
                st.info(t("info_no_valid_place"))

        st.markdown("---")
        with st.expander(t("export_expander"), expanded=False):
            export_inputs = dict(st.session_state.get("plan_inputs", {}))
            export_inputs["map_style"] = style_name
            payload = build_export_payload(plan_data, export_inputs)
            filename_base = f"{slugify_filename(city_name)}-{datetime.now().strftime('%Y%m%d')}"
            json_data = json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

            col_json, col_html, col_kml = st.columns(3)
            with col_json:
                st.download_button(
                    t("download_json"),
                    data=json_data,
                    file_name=f"{filename_base}.json",
                    mime="application/json",
                    use_container_width=True,
                )
            with col_html:
                if locations:
                    export_style = export_style_for_html(style_name)
                    export_map = build_travel_map(locations, export_style, accommodation=active_accommodation)
                    st.download_button(
                        t("download_html"),
                        data=export_map.get_root().render(),
                        file_name=f"{filename_base}-map.html",
                        mime="text/html",
                        use_container_width=True,
                    )
                    if export_style != style_name:
                        st.caption(t("export_fallback_caption"))
                else:
                    st.button(t("download_html"), disabled=True, use_container_width=True)
            with col_kml:
                if locations:
                    st.download_button(
                        t("download_kml"),
                        data=build_kml(plan_data, locations, accommodation=active_accommodation),
                        file_name=f"{filename_base}.kml",
                        mime="application/vnd.google-earth.kml+xml",
                        use_container_width=True,
                    )
                else:
                    st.button(t("download_kml"), disabled=True, use_container_width=True)

            st.caption(t("export_footer"))


if __name__ == "__main__":
    main()
