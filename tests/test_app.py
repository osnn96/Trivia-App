import json
import os
import re
import string
import sys
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import i18n
import optimizer
import app as travel_app


SAMPLE_PLAN = {
    "sehir": "Roma",
    "gun_sayisi": 1,
    "plan": [
        {
            "gun": 1,
            "tema": "Antik Roma",
            "aktiviteler": [
                {
                    "zaman": "09:00-11:00",
                    "yer": "Colosseum",
                    "kategori": "Tarih",
                    "lat": 41.8902,
                    "lon": 12.4922,
                    "aciklama": "Sabah erken ziyaret.",
                    "secili": True,
                },
                {
                    "zaman": "11:30-13:00",
                    "yer": "Roman Forum",
                    "kategori": "Tarih",
                    "lat": 41.8925,
                    "lon": 12.4853,
                    "aciklama": "Antik kalintilar.",
                    "secili": True,
                },
            ],
        }
    ],
}


class FakeUpload(BytesIO):
    def __init__(self, payload_bytes):
        super().__init__(payload_bytes)


class TestI18n(unittest.TestCase):
    def test_language_key_parity_and_placeholders(self):
        base_keys = set(i18n.TEXTS["tr"].keys())
        formatter = string.Formatter()
        for lang in i18n.LANGUAGES:
            self.assertEqual(set(i18n.TEXTS[lang].keys()), base_keys)

        for key in base_keys:
            expected_fields = {
                fname
                for _, fname, _, _ in formatter.parse(i18n.TEXTS["tr"][key])
                if fname is not None
            }
            for lang in i18n.LANGUAGES:
                actual_fields = {
                    fname
                    for _, fname, _, _ in formatter.parse(i18n.TEXTS[lang][key])
                    if fname is not None
                }
                self.assertEqual(
                    actual_fields,
                    expected_fields,
                    f"Placeholder mismatch for key '{key}' in '{lang}'",
                )

    def test_all_app_translation_keys_exist(self):
        app_source = (ROOT / "app.py").read_text(encoding="utf-8")
        called_keys = set(re.findall(r"\bt\(\s*[\"']([^\"']+)[\"']", app_source))
        missing = called_keys - set(i18n.TEXTS["tr"].keys())
        self.assertEqual(missing, set())

    def test_helpers_cover_all_languages(self):
        for lang in i18n.LANGUAGES:
            with patch.object(i18n, "get_language", return_value=lang):
                self.assertTrue(i18n.prompt_language_name())
                self.assertEqual(i18n.language_label(lang), i18n.LANGUAGE_NAMES[lang])
                for item in travel_app.INTEREST_OPTIONS:
                    self.assertTrue(i18n.interest_label(item))
                for tempo in travel_app.TEMPO_ACTIVITIES:
                    self.assertTrue(i18n.tempo_label(tempo))
                for party in travel_app.TRAVEL_PARTY_OPTIONS:
                    self.assertTrue(i18n.party_label(party))
                for budget in i18n.BUDGET_OPTIONS:
                    self.assertTrue(i18n.budget_label(budget))
                    self.assertTrue(i18n.budget_option_label(budget))
                for style in travel_app.MAP_STYLES:
                    self.assertTrue(i18n.map_style_label(style))


class TestCoreHelpers(unittest.TestCase):
    def test_slugify_filename_multilingual(self):
        self.assertEqual(travel_app.slugify_filename("İstanbul"), "istanbul")
        self.assertEqual(travel_app.slugify_filename("München"), "munchen")
        self.assertEqual(travel_app.slugify_filename("Straßburg"), "strassburg")
        self.assertEqual(travel_app.slugify_filename("Forlì"), "forli")
        self.assertEqual(travel_app.slugify_filename(""), "gezi-plani")

    def test_parse_plan_json_with_fences_and_prose(self):
        wrapped = 'Here is JSON:\n```json\n{"sehir": "Roma", "plan": []}\n```\nDone.'
        parsed = travel_app.parse_plan_json(wrapped)
        self.assertEqual(parsed["sehir"], "Roma")

    def test_validate_plan_data_and_uploaded_plan(self):
        raw_plan = {
            "sehir": "Berlin",
            "plan": [
                {
                    "gun": "1",
                    "tema": "Mitte",
                    "aktiviteler": [
                        {"yer": "Museum Island", "secili": "nein"},
                        {"yer": "Brandenburg Gate", "secili": "true"},
                    ],
                }
            ],
        }
        payload = travel_app.build_export_payload(raw_plan, {"map_style": "Esri Sokak Haritası"})
        plan, inputs, err = travel_app.parse_uploaded_plan(
            FakeUpload(json.dumps(payload).encode("utf-8"))
        )
        self.assertIsNone(err)
        self.assertEqual(inputs["map_style"], "Esri Sokak Haritası")
        self.assertFalse(plan["plan"][0]["aktiviteler"][0]["secili"])
        self.assertTrue(plan["plan"][0]["aktiviteler"][1]["secili"])

    def test_build_plan_prompt_localizes_rules_and_examples(self):
        for lang in i18n.LANGUAGES:
            with patch.object(i18n, "get_language", return_value=lang):
                prompt = travel_app.build_plan_prompt(
                    destination="Rome",
                    duration=2,
                    interests=[],
                    budget="Ekonomik",
                    tempo="Dengeli",
                    party="Aile (çocuklu)",
                    start_day=1,
                    end_day=2,
                    excluded_places=["Colosseum"],
                )
                self.assertIn(i18n.prompt_language_name(), prompt)
                self.assertIn(i18n.t("prompt_not_specified"), prompt)
                self.assertIn(i18n.t("prompt_check_hours_note"), prompt)
                self.assertIn(i18n.party_label("Aile (çocuklu)"), prompt)
                self.assertIn(i18n.interest_label("Gece Hayatı"), prompt)
                self.assertIn(i18n.t("prompt_example_category"), prompt)
                if lang != "tr":
                    self.assertNotIn("Belirtilmedi", prompt)
                    self.assertNotIn('"Müze"', prompt)
                    self.assertNotIn('"Gece Hayatı"', prompt)

    def test_get_coordinates_uses_active_language_first(self):
        seen = []

        def fake_geocode(query, language):
            seen.append((query, language))
            if language == "de":
                return (48.1351, 11.5820), None
            return None, None

        travel_app._network_cooldown_until = 0.0
        with patch.object(travel_app, "get_language", return_value="de"), \
             patch.object(travel_app, "_geocode_with_retry", side_effect=fake_geocode):
            lat, lon, status = travel_app.get_coordinates("Marienplatz", "München")
        self.assertEqual(status, "ok")
        self.assertAlmostEqual(lat, 48.1351)
        self.assertAlmostEqual(lon, 11.5820)
        self.assertEqual(seen, [("Marienplatz, München", "de")])

    def test_build_kml_localized(self):
        locations = [
            {
                "name": "Colosseum",
                "latitude": 41.8902,
                "longitude": 12.4922,
                "gun": 1,
                "tema": "Ancient Rome",
                "time": "09:00-11:00",
                "kategori": "History",
                "aciklama": "Amphitheatre",
            },
            {
                "name": "Roman Forum",
                "latitude": 41.8925,
                "longitude": 12.4853,
                "gun": 1,
                "tema": "Ancient Rome",
                "time": "11:30-13:00",
                "kategori": "History",
                "aciklama": "Ruins",
            },
        ]
        with patch.object(i18n, "get_language", return_value="en"):
            kml = travel_app.build_kml({"sehir": "Rome"}, locations)
        self.assertIn("<name>Rome Travel Plan</name>", kml)
        self.assertIn("<name>Day 1: Ancient Rome</name>", kml)
        self.assertIn("<LineString>", kml)


class TestAppUI(unittest.TestCase):
    def test_language_switching_updates_ui(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
        at.run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["language"], "en")
        self.assertEqual(at.title[0].value, i18n.TEXTS["en"]["app_title"])

        for lang in ("tr", "de", "it", "en"):
            at.selectbox(key="language").select(lang).run()
            self.assertEqual(len(at.exception), 0)
            self.assertEqual(at.session_state["language"], lang)
            self.assertEqual(at.title[0].value, i18n.TEXTS[lang]["app_title"])
            self.assertEqual(at.header[0].value, i18n.TEXTS[lang]["form_header"])

    def test_loaded_plan_preserves_toggle_and_map_style_across_language_switch(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
        at.session_state["plan_data"] = json.loads(json.dumps(SAMPLE_PLAN))
        at.run()
        self.assertEqual(len(at.exception), 0)

        # Flip show_only_selected toggle to False and pick Esri Street Map
        toggle_widget = next(t for t in at.toggle if t.label == i18n.TEXTS["en"]["show_only_selected"])
        toggle_widget.set_value(False).run()
        self.assertFalse(at.session_state["show_only_selected_value"])

        map_select = next(s for s in at.selectbox if s.label == i18n.TEXTS["en"]["map_style_label"])
        map_select.select("Esri Sokak Haritası").run()
        self.assertEqual(at.session_state["selected_map_style"], "Esri Sokak Haritası")

        # Switch to English and German; user preferences should persist
        at.selectbox(key="language").select("en").run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["language"], "en")
        self.assertFalse(at.session_state["show_only_selected_value"])
        self.assertEqual(at.session_state["selected_map_style"], "Esri Sokak Haritası")
        en_toggle = next(t for t in at.toggle if t.label == i18n.TEXTS["en"]["show_only_selected"])
        self.assertFalse(en_toggle.value)
        en_map = next(s for s in at.selectbox if s.label == i18n.TEXTS["en"]["map_style_label"])
        self.assertEqual(en_map.value, "Esri Sokak Haritası")

        at.selectbox(key="language").select("de").run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["language"], "de")
        self.assertFalse(at.session_state["show_only_selected_value"])
        self.assertEqual(at.session_state["selected_map_style"], "Esri Sokak Haritası")

    def test_edit_selection_and_switch_language(self):
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
        at.session_state["plan_data"] = json.loads(json.dumps(SAMPLE_PLAN))
        at.run()
        self.assertEqual(len(at.exception), 0)

        at.checkbox(key="keep_1_1").uncheck()
        apply_btn = next(b for b in at.button if b.label == i18n.TEXTS["en"]["apply_selection"])
        apply_btn.click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertFalse(at.session_state["plan_data"]["plan"][0]["aktiviteler"][1]["secili"])

        at.selectbox(key="language").select("it").run()
        self.assertEqual(len(at.exception), 0)
        self.assertEqual(at.session_state["language"], "it")
        self.assertIn("1/2", at.caption[1].value)

    def test_accommodation_route_optimization_and_clear_ui(self):
        zigzag_plan = {
            "sehir": "Roma",
            "gun_sayisi": 1,
            "plan": [
                {
                    "gun": 1,
                    "tema": "Roma",
                    "aktiviteler": [
                        {
                            "zaman": "09:00-10:30",
                            "yer": "Far East Stop",
                            "kategori": "Tarih",
                            "lat": 41.9100,
                            "lon": 12.5600,
                            "aciklama": "Far stop",
                            "secili": True,
                        },
                        {
                            "zaman": "11:00-12:15",
                            "yer": "Near Hotel Stop",
                            "kategori": "Müzeler",
                            "lat": 41.8990,
                            "lon": 12.4775,
                            "aciklama": "Near stop",
                            "secili": True,
                        },
                        {
                            "zaman": "12:30-13:45",
                            "yer": "Lunch Spot",
                            "kategori": "Yemek",
                            "lat": 41.9030,
                            "lon": 12.5100,
                            "aciklama": "Öğle yemeği",
                            "secili": True,
                        },
                        {
                            "zaman": "14:00-16:00",
                            "yer": "Mid East Stop",
                            "kategori": "Sanat",
                            "lat": 41.9060,
                            "lon": 12.5400,
                            "aciklama": "Mid stop",
                            "secili": True,
                        },
                    ],
                }
            ],
        }
        at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
        at.session_state["plan_data"] = zigzag_plan
        at.run()
        self.assertEqual(len(at.exception), 0)

        # Clicking optimize with empty input shows missing-input warning without crash
        opt_btn = next(b for b in at.button if b.label == i18n.TEXTS["en"]["accommodation_optimize_btn"])
        opt_btn.click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertTrue(any("accommodation" in w.value.lower() for w in at.warning))

        # Enter direct coordinates near "Near Hotel Stop" and optimize
        acc_input = next(t for t in at.text_input if t.label == i18n.TEXTS["en"]["accommodation_input_label"])
        acc_input.set_value("41.8986, 12.4768")
        opt_btn = next(b for b in at.button if b.label == i18n.TEXTS["en"]["accommodation_optimize_btn"])
        opt_btn.click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertIn("konaklama", at.session_state["plan_data"])
        result = at.session_state["last_optimize_result"]
        self.assertEqual(result["status"], "improved")
        self.assertLess(result["after_km"], result["before_km"])
        # Lunch slot stays at 12:30, and Near Hotel Stop is anchored adjacent to the hotel (start or end)
        places = [a["yer"] for a in at.session_state["plan_data"]["plan"][0]["aktiviteler"]]
        self.assertEqual(places[2], "Lunch Spot")
        self.assertIn("Near Hotel Stop", (places[0], places[3]))

        # Clear accommodation
        clear_btn = next(b for b in at.button if b.label == i18n.TEXTS["en"]["accommodation_clear_btn"])
        clear_btn.click().run()
        self.assertEqual(len(at.exception), 0)
        self.assertNotIn("konaklama", at.session_state["plan_data"])


class TestOptimizer(unittest.TestCase):
    def test_parse_lat_lon_text(self):
        self.assertEqual(optimizer.parse_lat_lon_text("41.9028, 12.4964"), (41.9028, 12.4964))
        self.assertEqual(optimizer.parse_lat_lon_text("41.9028;12.4964"), (41.9028, 12.4964))
        self.assertIsNone(optimizer.parse_lat_lon_text("0, 0"))
        self.assertIsNone(optimizer.parse_lat_lon_text("95.0, 12.0"))
        self.assertIsNone(optimizer.parse_lat_lon_text("Hotel Artemide"))

    def test_resolve_accommodation_and_errors(self):
        acc, warn = travel_app.resolve_accommodation("41.9028, 12.4964", "Rome")
        self.assertIsNotNone(acc)
        self.assertIsNone(warn)

        with patch.object(travel_app, "get_coordinates", return_value=(None, None, "not_found")):
            acc, warn = travel_app.resolve_accommodation("Nonexistent Hotel", "Rome")
        self.assertIsNone(acc)
        self.assertIn("Nonexistent Hotel", warn)

        with patch.object(travel_app, "get_coordinates", return_value=(None, None, "error")):
            acc, warn = travel_app.resolve_accommodation("Hotel Roma", "Rome")
        self.assertIsNone(acc)
        self.assertIn("Hotel Roma", warn)

    def test_audit_replaces_far_ai_coordinate_and_fills_missing(self):
        plan = {
            "sehir": "München",
            "gun_sayisi": 1,
            "plan": [
                {
                    "gun": 1,
                    "tema": "Museen",
                    "aktiviteler": [
                        {
                            "zaman": "09:00-11:00",
                            "yer": "Deutsches Museum",
                            "kategori": "Müzeler",
                            "lat": 48.24,
                            "lon": 11.55,
                            "secili": True,
                        },
                        {
                            "zaman": "11:30-13:00",
                            "yer": "Marienplatz",
                            "kategori": "Tarih",
                            "lat": 48.1374,
                            "lon": 11.5755,
                            "secili": True,
                        },
                        {
                            "zaman": "14:00-15:00",
                            "yer": "Frauenkirche",
                            "kategori": "Mimari",
                            "lat": None,
                            "lon": None,
                            "secili": True,
                        },
                    ],
                }
            ],
        }
        calls = []

        def fake_get_coordinates(place, city):
            calls.append((place, city))
            return 48.1300409, 11.582909, "ok"

        with patch.object(
            travel_app,
            "_city_center_coordinates",
            return_value=(48.137, 11.575),
        ), patch.object(
            travel_app,
            "get_coordinates",
            side_effect=fake_get_coordinates,
        ):
            corrected = travel_app.audit_activity_coordinates(plan, "München")

        activities = plan["plan"][0]["aktiviteler"]
        self.assertEqual(corrected, 2)
        self.assertEqual(
            calls,
            [("Deutsches Museum", "München"), ("Frauenkirche", "München")],
        )
        self.assertAlmostEqual(activities[0]["lat"], 48.1300409)
        self.assertAlmostEqual(activities[0]["lon"], 11.582909)
        self.assertEqual(activities[1]["lat"], 48.1374)
        self.assertEqual(activities[1]["lon"], 11.5755)
        self.assertAlmostEqual(activities[2]["lat"], 48.1300409)

    def test_validate_plan_data_sanitizes_malformed_accommodation(self):
        bad_plan = json.loads(json.dumps(SAMPLE_PLAN))
        bad_plan["konaklama"] = {"yer": "Bad", "lat": "not-a-number", "lon": 12.0}
        self.assertIsNone(travel_app.validate_plan_data(bad_plan))
        self.assertNotIn("konaklama", bad_plan)

        good_plan = json.loads(json.dumps(SAMPLE_PLAN))
        good_plan["konaklama"] = {"yer": "Hotel Roma", "lat": "41.9", "lon": "12.5", "donus": 0}
        self.assertIsNone(travel_app.validate_plan_data(good_plan))
        self.assertEqual(good_plan["konaklama"]["lat"], 41.9)
        self.assertFalse(good_plan["konaklama"]["donus"])

    def test_optimize_preserves_roles_unselected_and_missing_coords(self):
        plan = {
            "sehir": "Roma",
            "gun_sayisi": 1,
            "plan": [
                {
                    "gun": 1,
                    "tema": "Mixed",
                    "aktiviteler": [
                        {"zaman": "09:00-10:00", "yer": "Far", "kategori": "Tarih", "lat": 41.92, "lon": 12.55, "secili": True},
                        {"zaman": "10:15-11:15", "yer": "Skipped", "kategori": "Sanat", "lat": 41.95, "lon": 12.60, "secili": False},
                        {"zaman": "11:30-12:30", "yer": "Near", "kategori": "Müzeler", "lat": 41.90, "lon": 12.48, "secili": True},
                        {"zaman": "12:45-13:45", "yer": "Lunch", "kategori": "Yemek", "lat": 41.91, "lon": 12.52, "secili": True},
                        {"zaman": "14:00-15:00", "yer": "NoCoords", "kategori": "Park", "lat": None, "lon": None, "secili": True},
                        {"zaman": "20:00-22:00", "yer": "Dinner", "kategori": "Yemek", "lat": 41.901, "lon": 12.481, "secili": True},
                    ],
                }
            ],
        }
        acc = {"yer": "Hotel", "lat": 41.899, "lon": 12.479, "donus": True}
        result = optimizer.optimize_plan_routes(plan, acc, round_trip=True)
        self.assertEqual(result["status"], "improved")
        acts = plan["plan"][0]["aktiviteler"]
        # Unselected and coordinate-less items remain in their original indices
        self.assertEqual(acts[1]["yer"], "Skipped")
        self.assertFalse(acts[1]["secili"])
        self.assertEqual(acts[4]["yer"], "NoCoords")
        # Lunch and Dinner stay in their respective slots
        self.assertEqual(acts[3]["yer"], "Lunch")
        self.assertEqual(acts[5]["yer"], "Dinner")
        # Near stop moved ahead of Far stop
        self.assertEqual(acts[0]["yer"], "Near")
        self.assertEqual(acts[2]["yer"], "Far")

    def test_large_day_uses_nearest_neighbor_and_two_opt(self):
        # 9 daytime activities (> 7! = 5040 permutations) triggers heuristic path
        activities = [
            {
                "zaman": f"{9 + i:02d}:00-{9 + i:02d}:45",
                "yer": f"Stop {i}",
                "kategori": "Tarih",
                "lat": 41.90 + (0.01 * ((i * 3) % 9)),
                "lon": 12.48 + (0.01 * ((i * 5) % 9)),
                "secili": True,
            }
            for i in range(9)
        ]
        plan = {"sehir": "Roma", "gun_sayisi": 1, "plan": [{"gun": 1, "tema": "Big", "aktiviteler": activities}]}
        acc = {"yer": "Hotel", "lat": 41.90, "lon": 12.48, "donus": True}
        result = optimizer.optimize_plan_routes(plan, acc, round_trip=True)
        self.assertIn(result["status"], ("improved", "optimal"))
        self.assertLessEqual(result["after_km"], result["before_km"])
        self.assertEqual(result["routed_places"], 9)

    def test_prompt_and_kml_include_accommodation(self):
        with patch.object(i18n, "get_language", return_value="en"):
            prompt = travel_app.build_plan_prompt(
                "Rome", 2, ["Tarih"], "Orta", "Dengeli", "Solo", 1, 2, [], accommodation="Hotel Artemide"
            )
            self.assertIn("Hotel Artemide", prompt)
            kml = travel_app.build_kml(
                {"sehir": "Rome"},
                [{"name": "Colosseum", "latitude": 41.89, "longitude": 12.49, "gun": 1, "tema": "T", "time": "09:00"}],
                accommodation={"yer": "Hotel Artemide", "lat": 41.90, "lon": 12.49},
            )
            self.assertIn("Accommodation: Hotel Artemide", kml)


if __name__ == "__main__":
    unittest.main()
