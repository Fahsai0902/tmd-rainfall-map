import os
import time
import json
import random
import webbrowser
import requests
import pandas as pd
import folium
from branca.colormap import linear

# =====================================================
# CONFIG (เปลี่ยนตรงนี้ได้)
# =====================================================
UID = "api"
UKEY = "api12345"

ENDPOINT = "Rainfall24Hours/V1/"   # API name 7
OUT_CSV = "tmd_api7_rainfall24h_allstations.csv"
OUT_HTML = "tmd_api7_rainfall24h_allstations_map.html"
RAW_RESPONSE = "tmd_raw_response.txt"

BASES = [
    ("https://data.tmd.go.th/api", True),
    ("https://data.tmd.go.th/api", False),
    ("http://data.tmd.go.th/api", True),
    ("http://data.tmd.go.th/api", False),
]

# =====================================================
# DEMO fallback (ถ้า API ใช้ไม่ได้)
# =====================================================
DEMO_STATIONS = [
    ("Bangkok Station (demo)", "Bangkok Metropolitan", 13.7563, 100.5018),
    ("Chiang Mai Station (demo)", "Chiang Mai", 18.7883, 98.9853),
    ("Chiang Rai Station (demo)", "Chiang Rai", 19.9105, 99.8406),
    ("Khon Kaen Station (demo)", "Khon Kaen", 16.4419, 102.8350),
    ("Nakhon Ratchasima Station (demo)", "Nakhon Ratchasima", 14.9799, 102.0977),
    ("Songkhla Station (demo)", "Songkhla", 7.1756, 100.6140),
    ("Phuket Station (demo)", "Phuket", 7.8804, 98.3923),
    ("Surat Thani Station (demo)", "Surat Thani", 9.1401, 99.3331),
    ("Ubon Station (demo)", "Ubon Ratchathani", 15.2287, 104.8564),
    ("Pattani Station (demo)", "Pattani", 6.8695, 101.2505),
]

# =====================================================
# Utilities
# =====================================================
def save_raw(text: str):
    with open(RAW_RESPONSE, "w", encoding="utf-8") as f:
        f.write(text or "")

def to_float(x):
    try:
        return float(x)
    except Exception:
        return None

def find_station_list(obj):
    # หา list Station แบบยืดหยุ่น
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict):
        if "Station" in obj and isinstance(obj["Station"], list):
            return obj["Station"]
        for v in obj.values():
            found = find_station_list(v)
            if found is not None:
                return found
    return None

# =====================================================
# Fetch API name 7 (robust)
# =====================================================
def fetch_api7_json():
    params = {"uid": UID.strip(), "ukey": UKEY.strip(), "format": "json"}
    last_error = None

    for base, verify_ssl in BASES:
        url = f"{base}/{ENDPOINT}"
        for attempt in range(1, 4):
            try:
                print(f"\nTrying: {url} | verify_ssl={verify_ssl} | attempt={attempt}")
                r = requests.get(
                    url,
                    params=params,
                    timeout=(10, 90),
                    verify=verify_ssl,
                    allow_redirects=True
                )

                print("Status:", r.status_code)
                print("Content-Type:", r.headers.get("Content-Type"))
                print("First 120 chars:", (r.text or "")[:120].replace("\n", " "))

                save_raw(r.text)

                if (r.text or "").strip().lower().startswith("authentication fail"):
                    last_error = "Authentication fail"
                    return None

                if r.status_code >= 400:
                    last_error = f"HTTP {r.status_code}"
                    time.sleep(1.0)
                    continue

                try:
                    return r.json()
                except Exception:
                    last_error = "Not JSON"
                    time.sleep(1.0)
                    continue

            except requests.exceptions.RequestException as e:
                last_error = str(e)
                time.sleep(1.0)
                continue

    print("\n❌ API fetch failed:", last_error)
    return None

# =====================================================
# Parse API7 JSON -> DataFrame (ALL STATIONS)
# =====================================================
def api7_to_df(data):
    stations = find_station_list(data)
    if stations is None:
        with open("tmd_api7_json_dump.json", "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        raise RuntimeError("❌ หา Station list ไม่เจอ (เซฟไว้ที่ tmd_api7_json_dump.json)")

    rows = []
    for s in stations:
        rainfall = (
            s.get("Rainfall24Hours")
            or s.get("Rainfall")
            or s.get("Rain24Hr")
        )

        rows.append({
            "station": s.get("StationNameEnglish") or s.get("StationNameTh") or s.get("StationName") or "",
            "province": s.get("Province") or s.get("ProvinceNameEnglish") or s.get("ProvinceNameTh") or "",
            "lat": to_float(s.get("Latitude") or s.get("Lat")),
            "lon": to_float(s.get("Longitude") or s.get("Lon")),
            "rainfall_mm": to_float(rainfall),
            "observe_time": s.get("ObserveTime") or s.get("Time") or s.get("DateTime") or "",
            "source": "TMD_API_7_Rainfall24Hours"
        })

    return pd.DataFrame(rows)

# =====================================================
# DEMO DF (fallback)
# =====================================================
def demo_df():
    random.seed(42)
    rows = []
    for st, prov, lat, lon in DEMO_STATIONS:
        rows.append({
            "station": st,
            "province": prov,
            "lat": float(lat),
            "lon": float(lon),
            "rainfall_mm": round(random.uniform(0, 150), 1),
            "observe_time": "DEMO",
            "source": "DEMO_FALLBACK"
        })
    return pd.DataFrame(rows)

# =====================================================
# Map: ALL stations (rainfall as color)  ✅ วิธีที่ 1 ใส่แล้ว
# =====================================================
def make_allstations_map(df):
    d = df.dropna(subset=["lat", "lon", "rainfall_mm"]).copy()
    if d.empty:
        raise RuntimeError("❌ ไม่มีข้อมูลพิกัด/ฝนพอสำหรับทำแผนที่ (lat/lon/rainfall_mm ว่าง)")

    m = folium.Map(location=[13.5, 100.5], zoom_start=6, tiles="CartoDB positron")

    vmin = float(d["rainfall_mm"].min())
    vmax = float(d["rainfall_mm"].max())
    cmap = linear.Blues_09.scale(vmin, vmax)
    cmap.caption = f"Rainfall 24 Hours (mm) | Range: {vmin:.1f} - {vmax:.1f}"
    cmap.add_to(m)

    for _, r in d.iterrows():
        fill_color = cmap(float(r["rainfall_mm"]))

        popup_html = f"""
        <b>Station:</b> {r['station']}<br>
        <b>Province:</b> {r['province']}<br>
        <b>Rainfall (24h):</b> {r['rainfall_mm']} mm<br>
        <b>Observed:</b> {r['observe_time']}<br>
        <b>Source:</b> {r['source']}
        """

        # ✅ วิธีที่ 1: ขอบดำ + ด้านในตาม colormap (ไม่มีจุดขาว)
        folium.CircleMarker(
            location=[float(r["lat"]), float(r["lon"])],
            radius=6,
            color="black",           # ขอบดำ
            weight=1.2,
            fill=True,
            fill_color=fill_color,   # สีฝน
            fill_opacity=0.9,        # เข้มขึ้น
            tooltip=f"{r['station']} | {r['rainfall_mm']} mm",
            popup=folium.Popup(popup_html, max_width=350),
        ).add_to(m)

    m.save(OUT_HTML)
    print(f"✅ Saved MAP -> {OUT_HTML}")
    webbrowser.open("file://" + os.path.abspath(OUT_HTML))

# =====================================================
# MAIN
# =====================================================
def main():
    print("=== TMD API name 7: Rainfall24Hours (ALL stations map) ===")

    data = fetch_api7_json()

    if data is None:
        print("⚠️ API ใช้ไม่ได้ (timeout/auth/not JSON) -> ใช้ DEMO fallback เพื่อให้แผนที่ขึ้นแน่นอน")
        df = demo_df()
    else:
        df = api7_to_df(data)

    df.to_csv(OUT_CSV, index=False, encoding="utf-8-sig")
    print(f"✅ Saved CSV -> {OUT_CSV}")
    print(df.head(10))

    make_allstations_map(df)

    print("Done.")
    print(f"Note: raw response saved to {RAW_RESPONSE} (ถ้า API มีปัญหา เปิดดูได้)")

if __name__ == "__main__":
    main()


