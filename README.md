# Smart Travel Planner

An AI-powered Streamlit app that generates personalized day-by-day travel itineraries.

[![Live App](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://triva-app.streamlit.app/)
![Python](https://img.shields.io/badge/Python-3.11-blue)
![Streamlit](https://img.shields.io/badge/Streamlit-1.46.1-FF4B4B)

**Live app:** [triva-app.streamlit.app](https://triva-app.streamlit.app/)

---

## What Is This Project?

Smart Travel Planner uses a destination, trip length, interests, budget, pace, and travel party to build a practical day-by-day itinerary. Plans can be viewed on an interactive map, edited by the user, and exported as JSON, HTML, or KML.

The app does more than generate text. It verifies place coordinates, optionally optimizes each day's route around an accommodation, and makes sure the map and exports include only the places the user plans to visit.

## Highlights

- **Multilingual UI:** English by default, with Turkish, German, and Italian available from the language selector.
- **Personalized planning:** 15 interest categories, budget, pace, and travel-party options.
- **Multiple LLM providers:** Groq by default; Google Gemini and OpenAI-compatible endpoints are also supported.
- **Chunked generation:** Long trips are generated in smaller day ranges, and missing days are completed automatically.
- **Coordinate verification:** Missing coordinates or places far outside the city center are re-resolved with Nominatim.
- **Accommodation-based route optimization:** Each day is reordered for the shortest route while preserving time-of-day roles.
- **Interactive map:** Day colors, numbered markers, daily routes, and layer controls.
- **Map styles:** CartoDB Voyager/Positron, OpenStreetMap, Esri Street/Satellite, and OpenTopoMap.
- **Plan editing:** Mark the places you plan to visit; the map and exports use only the selected places.
- **Export options:** Reloadable JSON, standalone HTML map, and Google My Maps-compatible KML.
- **Selection persistence:** JSON keeps every place together with its `secili` (selected) state.

## How It Works

1. **Collect user input:** Destination, duration, interests, budget, pace, travel party, and optional accommodation.
2. **Build the prompt:** A structured prompt requests JSON output in the selected language and reflects the user's profile.
3. **Generate the plan:** The LLM response is requested in day ranges; any missing days are generated separately.
4. **Validate the data:** The JSON schema is checked, and day numbers and `secili` flags are normalized.
5. **Audit coordinates:** AI-provided coordinates are checked against the city center; suspicious or missing values are corrected with Nominatim.
6. **Optimize routes:** If accommodation is provided, daily stop order is improved using distance calculations while keeping lunch and evening roles intact.
7. **Build outputs:** A Folium map plus JSON, HTML, and KML exports are generated.

Plan data keeps Turkish canonical keys internally (`sehir`, `plan`, `aktiviteler`, `yer`, `lat`, `lon`, `secili`, etc.). This keeps the exported JSON schema stable when the UI language changes.

## Tech Stack

| Layer | Technology | Purpose |
| --- | --- | --- |
| UI | Streamlit 1.46.1 | Forms, map, editing, and export screens |
| Maps | Folium + streamlit-folium | Interactive route and place map |
| Map tiles | OpenStreetMap, CARTO, Esri, OpenTopoMap | Selectable map styles |
| LLM | Groq, Google Gemini, OpenAI-compatible API | Travel plan generation |
| Geocoding | geopy + Nominatim | Place and accommodation coordinates |
| Optimization | Pure Python | Haversine distance, permutations, nearest-neighbor, and 2-opt |
| Internationalization | `i18n.py` | TR / EN / DE / IT dictionaries and labels |
| Data | JSON | Versioned plan envelope and selection state |
| Exports | JSON, HTML, KML | Backup, sharing, and map import |
| Tests | unittest + Streamlit AppTest | Unit and UI tests |

## Usage

### Live App

1. Open [triva-app.streamlit.app](https://triva-app.streamlit.app/).
2. Choose a language from the top-right selector if needed.
3. Enter your destination, trip length, interests, budget, pace, and travel party.
4. Optionally add an accommodation address or `latitude, longitude`.
5. Click **Create My Plan**.
6. Edit the plan, inspect it on the map, and download it as JSON, HTML, or KML.

### Local Setup

```bash
git clone https://github.com/osnn96/Trivia-App.git
cd Trivia-App

python3 -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Add at least one LLM provider key to `.env`:

```env
LLM_PROVIDER=groq
GROQ_API_KEY=your_groq_api_key
```

Then start the app:

```bash
streamlit run app.py
```

Default URL: [http://localhost:8501](http://localhost:8501)

## Environment Variables

At least one LLM provider must be configured. Groq is the default.

| Variable | Required | Description |
| --- | --- | --- |
| `LLM_PROVIDER` | No | `groq`, `gemini`, or `openai` (default: `groq`) |
| `GROQ_API_KEY` | Yes for Groq | Groq API key |
| `GROQ_MODEL` | No | Default: `openai/gpt-oss-120b` |
| `GROQ_MAX_COMPLETION_TOKENS` | No | Default: `16000` |
| `GROQ_REASONING_EFFORT` | No | Default: `low` |
| `PLAN_DAYS_PER_REQUEST` | No | Days generated per request (default: `3`) |
| `GEMINI_API_KEY` | Yes for Gemini | Google Gemini API key |
| `GEMINI_MODEL` | No | Default: `gemini-2.0-flash` |
| `GEMINI_MAX_OUTPUT_TOKENS` | No | Default: `16000` |
| `OPENAI_API_KEY` | Yes for OpenAI | OpenAI or compatible endpoint key |
| `OPENAI_BASE_URL` | No | Default: `https://api.openai.com/v1` |
| `OPENAI_MODEL` | No | Default: `gpt-4o-mini` |
| `OPENAI_MAX_TOKENS` | No | Default: `16000` |
| `CARTO_API_KEY` | No | Only needed for CARTO map styles |

`.env` and `.streamlit/secrets.toml` are not committed. On Streamlit Cloud, enter the same values as TOML in the **Secrets** section.

## Deployment

### Streamlit Community Cloud (recommended)

1. Push the repository to GitHub.
2. Open [share.streamlit.io](https://share.streamlit.io) and choose **New app**.
3. Repository: `osnn96/Trivia-App`, branch: `main`, main file: `app.py`.
4. In **Advanced settings → Python version**, select **3.11**.
5. Add API keys in **Advanced settings → Secrets**.
6. Click **Deploy**.

Example `secrets.toml`:

```toml
LLM_PROVIDER = "groq"
GROQ_API_KEY = "YOUR_GROQ_API_KEY"
GROQ_MODEL = "openai/gpt-oss-120b"
GROQ_MAX_COMPLETION_TOKENS = "16000"
GROQ_REASONING_EFFORT = "low"
PLAN_DAYS_PER_REQUEST = "3"
CARTO_API_KEY = "YOUR_CARTO_API_KEY"
```

> **Python version:** Streamlit Cloud may default to a newer Python release. On
> versions such as Python 3.14, prebuilt wheels for `numpy`, `grpcio`, and
> `MarkupSafe` may be unavailable, causing installation to fail. Streamlit Cloud
> does not honor `runtime.txt`; select the Python version in Advanced settings.
> Because the version cannot be changed after deployment, you may need to delete
> the app and redeploy it with **3.11**.

### Render / Railway

The repository includes a `Procfile`:

```text
web: streamlit run app.py --server.port $PORT --server.address 0.0.0.0 --server.headless true
```

- **Render:** New Web Service → connect the repo → Build Command: `pip install -r requirements.txt` → Start Command: the `Procfile` command → add environment variables.
- **Railway:** Connect the repo; the `Procfile` is detected automatically. Add environment variables and deploy.

Select Python **3.11** on both platforms.

> **Vercel:** Not suitable. Streamlit requires a long-running Python server and
> WebSocket connections, which do not fit Vercel's serverless model.

## Tests

```bash
python -m unittest discover -s tests -v
```

Test coverage includes:

- Translation key parity and placeholder consistency
- JSON validation and import/export
- Coordinate auditing and Nominatim fallback
- Route optimization and time-role preservation
- Streamlit AppTest flows for language switching, plan editing, and accommodation

## Project Structure

```text
.
├── app.py               # Streamlit app, LLM flow, map, and export/import
├── i18n.py              # TR / EN / DE / IT dictionaries and translation helpers
├── optimizer.py         # Accommodation-based route optimizer
├── tests/
│   └── test_app.py      # Unit and Streamlit AppTest tests
├── requirements.txt     # Python dependencies
├── Procfile             # Render/Railway start command
├── .env.example         # Environment variable template
└── README.md
```

## Notes and Limitations

- Nominatim returns a representative point for a place; it does not guarantee
  Google Maps-level entrance or GPS precision. Places far outside the city center
  or with missing coordinates are automatically re-checked by the app.
- LLM output is not always perfect. Verify museum closure days, opening hours,
  and prices before visiting.
- Exported HTML maps use Esri Street Map because OpenStreetMap/CARTO tiles may be
  blocked when the file is opened via `file://`.
- KML files can be imported into Google My Maps.
- JSON exports use a versioned envelope and preserve the plan, user inputs, and
  selection states.
