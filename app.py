import streamlit as st
import google.generativeai as genai
import os
from dotenv import load_dotenv
import json
import pandas as pd
from geopy.geocoders import Nominatim
import time
import folium
from streamlit_folium import st_folium


load_dotenv()

try:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        st.error("API Anahtarı bulunamadı! Lütfen .env dosyanızı kontrol edin.")
    else:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel('gemini-1.5-flash')
except Exception as e:
    st.error(f"API konfigürasyonunda bir hata oluştu: {e}")


@st.cache_data
def get_coordinates(place_name, city):
    """Bir yer ismini ve şehri alıp enlem-boylam koordinatlarını döndürür.
    - Parantez içlerini ve açıklamaları temizler.
    - '&' ile ayrılmış çoklu yer adlarını dener.
    - 'Yemek', 'Kafe', 'Restoran' gibi genel ifadeler için şehir merkezini döndürür.
    - 'Bahçeleri' gibi ekleri kaldırıp ana yapıyı arar.
    - 'Saray' için 'Palace' ve 'Château' varyasyonlarını da dener.
    - Hem Türkçe hem İngilizce ve şehirli/şehirsiz arama dener.
    - İlk bulduğu koordinatı döndürür."""
    import re
    try:
        geolocator = Nominatim(user_agent="ai_travel_planner_by_osnn96", timeout=10)
        clean_name = re.sub(r"\(.*?\)", "", place_name).strip()
        candidates = [n.strip() for n in clean_name.split('&')]
        genel_ifadeler = ["yemek", "kafe", "restoran", "akşam yemeği", "öğle yemeği", "bistro"]
        for candidate in candidates:
            if not candidate:
                continue
            lower_cand = candidate.lower()
            if any(genel in lower_cand for genel in genel_ifadeler):
                location = geolocator.geocode(city, language='tr')
                time.sleep(1)
                if location:
                    return location.latitude, location.longitude
                continue
            # 'Bahçeleri' veya 'Gardens' ile bitiyorsa ana yapıyı dene
            if lower_cand.endswith("bahçeleri") or lower_cand.endswith("gardens"):
                ana_yapi = candidate.split()[0]
                location = geolocator.geocode(f"{ana_yapi}, {city}", language='tr')
                time.sleep(1)
                if location:
                    return location.latitude, location.longitude
            # 'Saray' için Palace ve Château varyasyonları
            if "saray" in lower_cand:
                ana_yapi = candidate.replace("Saray", "Palace")
                location = geolocator.geocode(f"{ana_yapi}, {city}", language='tr')
                time.sleep(1)
                if location:
                    return location.latitude, location.longitude
                ana_yapi_fr = candidate.replace("Saray", "Château")
                location = geolocator.geocode(f"{ana_yapi_fr}, {city}", language='tr')
                time.sleep(1)
                if location:
                    return location.latitude, location.longitude
            # 1. Türkçe şehirli arama
            location = geolocator.geocode(f"{candidate}, {city}", language='tr')
            time.sleep(1)
            if location:
                return location.latitude, location.longitude
            # 2. Türkçe şehirsiz arama
            location = geolocator.geocode(candidate, language='tr')
            time.sleep(1)
            if location:
                return location.latitude, location.longitude
            # 3. İngilizce şehirli arama
            location = geolocator.geocode(f"{candidate}, {city}", language='en')
            time.sleep(1)
            if location:
                return location.latitude, location.longitude
            # 4. İngilizce şehirsiz arama
            location = geolocator.geocode(candidate, language='en')
            time.sleep(1)
            if location:
                return location.latitude, location.longitude
    except Exception as e:
        st.warning(f"'{place_name}' için koordinat bulunamadı: {e}")
    return None, None


def generate_travel_plan(destination, duration, interests, budget):
    prompt = f"""
    Sen, {destination} şehrinde yaşayan ve şehri çok iyi tanıyan deneyimli bir yerel seyahat rehberisin.
    Çıktıyı MUTLAKA ve SADECE JSON formatında ver. Başka hiçbir açıklama ekleme.
    
    Planı oluştururken şu detayları ekle:
    - Yerler arası ulaşım bilgileri (yürüme süresi, metro/otobüs hatları, taksi süresi)
    - Yerel ipuçları ve öneriler (en iyi ziyaret saatleri, kaçırılmaması gerekenler)
    - Pratik bilgiler (ortalama giriş ücretleri, önerilen ziyaret süreleri)
    - Yemek önerileri için ortalama fiyat aralıkları
    - Alternatif öneriler veya yakındaki bonus yerler
    
    ÖNEMLİ ZAMAN KURALLARI:
    - Her aktiviteye göre harcanacak süreleri tahmin edip ona göre belirli bir zaman aralığı ver
    - Gün içinde 6-8 farklı yer/aktivite olsun
    - Yemek molaları 30-60 dakika olsun
    - Gün boyunca kompakt ve hızlı tempolu bir program yap
    - Büyük müzeler için bile maksimum 2.5 saat ayır
    - Günlük programlar sabah 09:00'da başlayıp akşam 21:00-22:00 arasında bitsin
    - Akşam saatlerini de planla: aperitif, akşam yemeği, gece hayatı vb.
    - Eğer kullanıcı "Gece Hayatı" seçtiyse mutlaka gece aktiviteleri ekle lokasyona göre
    
    JSON yapısı şu şekilde olmalı:
    {{
      "sehir": "{destination}",
      "gun_sayisi": {duration},
      "plan": [
        {{
          "gun": 1,
          "tema": "Günün kısa başlığı",
          "aktiviteler": [
            {{
              "zaman": "09:00-10:30", 
              "yer": "Aktivite Adı", 
              "aciklama": "Detaylı açıklama, ulaşım bilgisi, yerel ipuçları ve pratik bilgiler içeren açıklama"
            }}
          ]
        }}
      ]
    }}
    
    Kullanıcı Bilgileri: {destination}, {duration} gün, {', '.join(interests)}, {budget} bütçe.
    
    Lütfen yukarıdaki JSON formatında, yerel bir rehber gibi detaylı ve pratik bilgiler içeren bir plan oluştur.
    Her gün için 6-8 aktivite olsun, günler 21:00-22:00'a kadar devam etsin ve akşam saatleri de planla.
    """
    try:
        with st.spinner("Seyahat planınız yapay zeka tarafından oluşturuluyor... Bu işlem biraz zaman alabilir."):
            response = model.generate_content(prompt)
            return response.text
    except Exception as e:
        st.error(f"Plan oluşturulurken bir hata meydana geldi: {e}")
        return None


# --- Streamlit Arayüzü ---
st.set_page_config(page_title="Akıllı Gezi Planlayıcı", page_icon="🌍")
st.title("🌍 Akıllı Gezi Planlayıcı")
st.write("Yapay zeka destekli kişisel seyahat asistanınız.")

# --- YENİ YAPI: Session State'i başlatma ---
# Eğer hafızada 'plan_data' yoksa, onu None olarak oluştur.
if 'plan_data' not in st.session_state:
    st.session_state.plan_data = None

# --- Formun Yeni Görevi: Sadece Veriyi Alıp Hafızaya Yazmak ---
with st.form("travel_form"):
    st.header("Seyahat Detaylarınızı Girin")
    col1, col2 = st.columns(2)
    with col1:
        destination = st.text_input("Nereye gitmek istersiniz?", placeholder="Örn: Roma, İtalya")
    with col2:
        duration = st.number_input("Kaç gün kalacaksınız?", min_value=1, max_value=30, value=3)
    interests = st.multiselect("İlgi alanlarınız neler?",
                               ["Tarih", "Sanat", "Doğa", "Macera", "Yemek", "Gece Hayatı", "Alışveriş"],
                               default=["Tarih", "Yemek"])
    budget = st.select_slider("Bütçeniz nasıl?", options=["Ekonomik 💸", "Orta 💰", "Lüks 💎"], value="Orta 💰")
    submitted = st.form_submit_button("Planımı Oluştur!")

    if submitted:
        if not destination:
            st.warning("Lütfen bir destinasyon girin.")
        else:
            plan_json_text = generate_travel_plan(destination, duration, interests, budget)
            if plan_json_text:
                clean_json_text = plan_json_text.replace("```json", "").replace("```", "").strip()
                try:
                    # Gelen veriyi hafızaya (session_state) kaydet
                    st.session_state.plan_data = json.loads(clean_json_text)
                except json.JSONDecodeError:
                    st.error("Yapay zekadan gelen yanıt geçerli bir JSON formatında değil. Lütfen tekrar deneyin.")
                    st.session_state.plan_data = None  # Hata durumunda hafızayı temizle

# --- YENİ YAPI: Görüntüleme Bloğu (Formun Dışında) ---
# Eğer hafızada (session_state) bir plan varsa, onu ekrana çiz.
if st.session_state.plan_data:
    plan_data = st.session_state.plan_data
    st.header(f"✨ {plan_data['sehir']} için Harika Bir Gezi Planı ✨")

    locations = []
    for day in plan_data['plan']:
        with st.expander(f"🗓️ **Gün {day['gun']}: {day['tema']}**"):
            for aktivite in day['aktiviteler']:
                lat, lon = get_coordinates(aktivite['yer'], plan_data['sehir'])
                if lat and lon:
                    locations.append({'name': aktivite['yer'], 'latitude': lat, 'longitude': lon, 'gun': day['gun'], 'tema': day['tema']})
                    st.markdown(f"- **⏰ {aktivite['zaman']}**: **{aktivite['yer']}**\n  - *{aktivite['aciklama']}*")
                else:
                    st.markdown(f"- **⏰ {aktivite['zaman']}**: **{aktivite['yer']}** _(Koordinat bulunamadı)_\n  - *{aktivite['aciklama']}*")

    if locations:
        st.markdown("---")
        st.subheader("📍 Plandaki Mekanlar Haritası")
        map_center = [locations[0]['latitude'], locations[0]['longitude']]
        # Daha şık bir folium haritası için farklı bir tile ve özel marker ikonları kullanalım
        m = folium.Map(location=map_center, zoom_start=13, tiles='CartoDB positron')
        for loc in locations:
            popup_text = f"<b>{loc['name']}</b><br>Gün {loc['gun']}: {loc['tema']}"
            folium.Marker(
                [loc['latitude'], loc['longitude']],
                popup=folium.Popup(popup_text, max_width=250),
                icon=folium.Icon(color='red', icon='info-sign')
            ).add_to(m)
        st_folium(m, width=725, key="map1")
    else:
        st.info("Haritada gösterilecek geçerli bir mekan bulunamadı. Lütfen planı kontrol edin veya tekrar deneyin.")
