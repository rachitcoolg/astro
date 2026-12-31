import calendar
import re
from html import escape
from datetime import datetime, time, timedelta
from math import cos, pi
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import requests
import streamlit as st
import yfinance as yf
from astral import LocationInfo
from astral.moon import moonrise, moonset, phase as moon_phase
from astral.sun import sun
from bs4 import BeautifulSoup


EPH_URL = "https://www.mpanchang.com/planets/ephemeris/"
HORA_URL = "https://www.drikpanchang.com/muhurat/hora.html"
NIFTY_TICKER = "^NSEI"
MUMBAI_GEONAME_ID = "1275339"
MUMBAI_LATITUDE = 19.076
MUMBAI_LONGITUDE = 72.8777
NSE_PREOPEN_URL = "https://www.nseindia.com/api/market-data-pre-open"
HORA_WINDOW_START = time(9, 15)
HORA_WINDOW_END = time(15, 30)

HEADERS = {"User-Agent": "Mozilla/5.0"}
VALID_PLANETS = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn"]
PLANET_ORDER = ["Sun", "Moon", "Mercury", "Venus", "Mars", "Jupiter", "Saturn"]
CHALDEAN_HORA_ORDER = ["Saturn", "Jupiter", "Mars", "Sun", "Venus", "Mercury", "Moon"]
DAY_LORDS = ["Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Sun"]
PLANET_SYMBOLS = {
    "Sun": "☉",
    "Moon": "☾",
    "Mercury": "☿",
    "Venus": "♀",
    "Mars": "♂",
    "Jupiter": "♃",
    "Saturn": "♄",
}
PLANET_COLORS = {
    "Sun": "#e2a400",
    "Moon": "#8f9fb3",
    "Mercury": "#2f7d5e",
    "Venus": "#b85c8a",
    "Mars": "#c24130",
    "Jupiter": "#8a6f2a",
    "Saturn": "#5f6470",
}
DIRECTION_WEIGHTS = {
    "Sun": 1,
    "Moon": 0,
    "Mercury": 0,
    "Venus": 1,
    "Mars": -1,
    "Jupiter": 2,
    "Saturn": -2,
}
DIRECTION_GROUPS = {
    "Sun": "Bullish",
    "Moon": "Sideways",
    "Mercury": "Sideways",
    "Venus": "Bullish",
    "Mars": "Bearish",
    "Jupiter": "Bullish",
    "Saturn": "Bearish",
}
HORA_MARKET_MEANINGS = {
    "Sun": {
        "Market Nature": "Bullish / leadership",
        "Usual Meaning": "Strong directional move, index strength",
    },
    "Moon": {
        "Market Nature": "Sideways / sentiment",
        "Usual Meaning": "Choppy, emotional, quick reversals",
    },
    "Mars": {
        "Market Nature": "Bearish / aggressive",
        "Usual Meaning": "Sharp fall, panic, fast breakout/breakdown",
    },
    "Mercury": {
        "Market Nature": "Sideways / volatile",
        "Usual Meaning": "Whipsaw, fake moves, scalping zone",
    },
    "Jupiter": {
        "Market Nature": "Bullish",
        "Usual Meaning": "Expansion, recovery, stable up move",
    },
    "Venus": {
        "Market Nature": "Bullish / liquidity",
        "Usual Meaning": "Smooth rise, buying support",
    },
    "Saturn": {
        "Market Nature": "Bearish / pressure",
        "Usual Meaning": "Slow fall, weakness, resistance, drag",
    },
}
PLANETARY_COMBINATION_RULES = {
    "Bullish": {
        "Planets": {"Jupiter", "Venus", "Sun"},
        "Meaning": "Bullish / up-move support",
    },
    "Bearish": {
        "Planets": {"Saturn", "Mars"},
        "Meaning": "Bearish / pressure signal",
    },
    "Sideways": {
        "Planets": {"Moon", "Mercury"},
        "Meaning": "Sideways / volatile range signal",
    },
}
BAYER_CRITICAL_POINTS = {
    "Mercury": [0, 15, 120, 135, 210, 229.6, 240, 259.6, 270, 294.23, 300],
    "Venus": [0, 60, 90, 120, 130.7, 180, 240, 270, 300],
    "Mars": [0, 90, 180, 270],
    "Saturn": [0, 90, 180, 270],
}
BAYER_TOLERANCE_DEGREE = 1.0
SIGN_OFFSETS = {
    "Aries": 0,
    "Taurus": 30,
    "Gemini": 60,
    "Cancer": 90,
    "Leo": 120,
    "Virgo": 150,
    "Libra": 180,
    "Scorpio": 210,
    "Sagittarius": 240,
    "Capricorn": 270,
    "Aquarius": 300,
    "Pisces": 330,
}


@st.cache_data(ttl=60 * 30)
def fetch_planet_data(day, month, year):
    session = requests.Session()
    initial_response = session.get(EPH_URL, headers=HEADERS, timeout=20)
    initial_response.raise_for_status()

    initial_soup = BeautifulSoup(initial_response.text, "lxml")
    token_input = initial_soup.find("input", {"name": "__RequestVerificationToken"})
    token = token_input.get("value", "") if token_input else ""

    payload = {
        "__RequestVerificationToken": token,
        "Year": year,
        "Month": month,
        "Day": day,
        "Hour": "09",
        "Minute": "15",
        "Second": "00",
        "GeoId": "",
    }

    response = session.post(EPH_URL, headers=HEADERS, data=payload, timeout=20)
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "lxml")
    planet_rows = []
    absolute_values = []

    for row in soup.find_all("tr"):
        cols = [col.get_text(" ", strip=True) for col in row.find_all("td")]

        if len(cols) >= 2 and cols[0] == "Deg. Absolute":
            absolute_match = re.search(r"\d+(?:\.\d+)?", cols[1])

            if absolute_match:
                absolute_values.append(float(absolute_match.group(0)))

            continue

        if len(cols) < 3:
            continue

        planet = cols[0]
        if planet not in VALID_PLANETS:
            continue

        degree_match = re.search(r"\d+(?:\.\d+)?", cols[1])
        sign = cols[2]

        if not degree_match or sign not in SIGN_OFFSETS:
            continue

        degree = float(degree_match.group(0))
        deg_absolute = SIGN_OFFSETS[sign] + degree

        planet_rows.append(
            {
                "Planet": planet,
                "Degree": round(degree, 2),
                "Deg. Absolute": round(deg_absolute, 2),
            }
        )

    for index, absolute_value in enumerate(absolute_values[: len(planet_rows)]):
        planet_rows[index]["Deg. Absolute"] = round(absolute_value, 2)

    return pd.DataFrame(planet_rows)


@st.cache_data(ttl=60 * 30)
def fetch_hora_text(day, month, year):
    response = requests.get(
        HORA_URL,
        headers=HEADERS,
        params={
            "geoname-id": MUMBAI_GEONAME_ID,
            "date": f"{day}/{month}/{year}",
        },
        timeout=20,
    )
    response.raise_for_status()

    soup = BeautifulSoup(response.text, "lxml")
    hora_text = soup.get_text("\n", strip=True)

    if "recaptcha" in hora_text.lower() or "day hora" not in hora_text.lower():
        return build_calculated_day_hora_text(day, month, year)

    return hora_text


def build_calculated_day_hora_text(day, month, year):
    selected_date = datetime(int(year), int(month), int(day)).date()
    timezone = ZoneInfo("Asia/Kolkata")
    location = LocationInfo("Mumbai", "India", "Asia/Kolkata", MUMBAI_LATITUDE, MUMBAI_LONGITUDE)
    solar = sun(location.observer, date=selected_date, tzinfo=timezone)
    sunrise = solar["sunrise"]
    sunset = solar["sunset"]
    hora_duration = (sunset - sunrise) / 12
    day_lord = DAY_LORDS[selected_date.weekday()]
    start_index = CHALDEAN_HORA_ORDER.index(day_lord)
    lines = ["Day Hora"]

    for index in range(12):
        planet = CHALDEAN_HORA_ORDER[(start_index + index) % len(CHALDEAN_HORA_ORDER)]
        start_dt = sunrise + (hora_duration * index)
        end_dt = sunrise + (hora_duration * (index + 1))
        lines.extend(
            [
                planet,
                start_dt.strftime("%I:%M").lstrip("0"),
                start_dt.strftime("%p"),
                "to",
                end_dt.strftime("%I:%M").lstrip("0"),
                end_dt.strftime("%p"),
            ]
        )

    lines.append("Night Hora")
    return "\n".join(lines)


def parse_time_value(value, period):
    parsed = datetime.strptime(f"{value} {period}", "%I:%M %p")
    return time(parsed.hour, parsed.minute)


def parse_hora_slots(hora_text):
    lines = [line.strip() for line in hora_text.splitlines() if line.strip()]

    if "Day Hora" in lines:
        lines = lines[lines.index("Day Hora") :]

    if "Night Hora" in lines:
        lines = lines[: lines.index("Night Hora")]

    slots = []
    current_date = datetime.now().date()
    last_start = None

    for index, line in enumerate(lines):
        planet_match = re.match(
            r"^(Sun|Moon|Mars|Mercury|Jupiter|Venus|Saturn)\b",
            line,
            re.IGNORECASE,
        )

        if not planet_match or index + 5 >= len(lines):
            continue

        if lines[index + 3].lower() != "to":
            continue

        if not re.fullmatch(r"\d{1,2}:\d{2}", lines[index + 1]):
            continue

        if not re.fullmatch(r"\d{1,2}:\d{2}", lines[index + 4]):
            continue

        start_time = parse_time_value(lines[index + 1], lines[index + 2])
        end_time = parse_time_value(lines[index + 4], lines[index + 5])
        start_dt = datetime.combine(current_date, start_time)

        if last_start and start_dt <= last_start:
            start_dt += timedelta(days=1)
            current_date = start_dt.date()

        end_dt = datetime.combine(start_dt.date(), end_time)
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)

        slots.append(
            {
                "Planet": planet_match.group(1).title(),
                "Start": start_dt,
                "End": end_dt,
            }
        )
        last_start = start_dt

    return slots


def build_hora_results(top2, hora_text):
    hora_slots = parse_hora_slots(hora_text)
    hora_results = []

    for _, row in top2.iterrows():
        planet = row["Planet"]
        window_start = datetime.combine(datetime.now().date(), HORA_WINDOW_START)
        window_end = datetime.combine(datetime.now().date(), HORA_WINDOW_END)
        planet_slots = [
            slot
            for slot in hora_slots
            if slot["Planet"] == planet
            and slot["End"] > window_start
            and slot["Start"] < window_end
        ]

        if not planet_slots:
            continue

        next_slot = min(planet_slots, key=lambda slot: slot["Start"])
        visible_end = min(next_slot["End"], window_end)
        alert_dt = visible_end - timedelta(minutes=15)

        hora_results.append(
            {
                "Planet": planet,
                "Degree": row["Degree"],
                "Hora End": visible_end.strftime("%I:%M %p"),
                "Alert Time": alert_dt.strftime("%H:%M"),
            }
        )

    return pd.DataFrame(hora_results)


def build_series_levels(limit=5000):
    return list(range(360, limit + 1, 360))


@st.cache_data(ttl=60 * 5)
def fetch_nifty_data(interval, start_date=None, end_date=None, period="1d"):
    if start_date and end_date:
        return yf.download(
            NIFTY_TICKER,
            interval=interval,
            start=start_date,
            end=end_date,
            progress=False,
            auto_adjust=False,
        )

    return yf.download(
        NIFTY_TICKER,
        interval=interval,
        period=period,
        progress=False,
        auto_adjust=False,
    )


def get_cell_value(row, column):
    value = row[column]

    if isinstance(value, pd.Series):
        return float(value.iloc[0])

    return float(value)


def normalize_daily_nifty_data(nifty):
    if nifty.empty:
        return nifty

    output = nifty.copy()

    if isinstance(output.columns, pd.MultiIndex):
        output.columns = output.columns.get_level_values(0)

    output = output.reset_index()
    date_column = output.columns[0]
    output["Date"] = pd.to_datetime(output[date_column]).dt.date

    return output


def get_nifty_close_and_level(selected_date, target_time, interval, fallback_direction="after"):
    closest_level = 0
    nifty_close = 0
    actual_time = ""

    start_date = selected_date.strftime("%Y-%m-%d")
    end_date = (selected_date + timedelta(days=1)).strftime("%Y-%m-%d")
    nifty = fetch_nifty_data(interval, start_date=start_date, end_date=end_date)
    if nifty.empty:
        return nifty_close, closest_level, actual_time

    if nifty.index.tz is None:
        nifty.index = nifty.index.tz_localize("UTC")

    nifty.index = nifty.index.tz_convert("Asia/Kolkata")
    nifty["Time"] = nifty.index.strftime("%H:%M")
    target_candle = nifty[nifty["Time"] == target_time]

    if target_candle.empty:
        target_time_value = datetime.strptime(target_time, "%H:%M").time()
        if fallback_direction == "before":
            target_candle = nifty[nifty.index.time <= target_time_value].tail(1)
        else:
            target_candle = nifty[nifty.index.time >= target_time_value].head(1)

    if target_candle.empty:
        return nifty_close, closest_level, actual_time

    close_value = target_candle["Close"].iloc[0]
    if isinstance(close_value, pd.Series):
        close_value = close_value.iloc[0]

    nifty_close = float(close_value)
    actual_time = target_candle.index.strftime("%d-%m-%Y %H:%M")[0]
    extended_levels = list(range(360, 50001, 360))
    closest_level = int(min(extended_levels, key=lambda x: abs(x - nifty_close)))

    return nifty_close, closest_level, actual_time


def get_intraday_price_from_data(nifty, current_date, target_time, fallback_direction="after"):
    if nifty.empty:
        return 0

    day_data = nifty.copy()

    if isinstance(day_data.columns, pd.MultiIndex):
        day_data.columns = day_data.columns.get_level_values(0)

    if day_data.index.tz is None:
        day_data.index = day_data.index.tz_localize("UTC")

    day_data.index = day_data.index.tz_convert("Asia/Kolkata")
    day_data = day_data[day_data.index.date == current_date]

    if day_data.empty:
        return 0

    day_data["Time"] = day_data.index.strftime("%H:%M")
    target_candle = day_data[day_data["Time"] == target_time]

    if target_candle.empty:
        target_time_value = datetime.strptime(target_time, "%H:%M").time()
        if fallback_direction == "before":
            target_candle = day_data[day_data.index.time <= target_time_value].tail(1)
        else:
            target_candle = day_data[day_data.index.time >= target_time_value].head(1)

    if target_candle.empty:
        return 0

    close_value = target_candle["Close"].iloc[0]

    if isinstance(close_value, pd.Series):
        close_value = close_value.iloc[0]

    return float(close_value)


def prepare_intraday_chart_data(selected_date):
    start_date = selected_date.strftime("%Y-%m-%d")
    end_date = (selected_date + timedelta(days=1)).strftime("%Y-%m-%d")
    nifty = fetch_nifty_data("5m", start_date=start_date, end_date=end_date)

    if nifty.empty:
        return pd.DataFrame()

    output = nifty.copy()

    if isinstance(output.columns, pd.MultiIndex):
        output.columns = output.columns.get_level_values(0)

    if output.index.tz is None:
        output.index = output.index.tz_localize("UTC")

    output.index = output.index.tz_convert("Asia/Kolkata")
    output = output[
        (output.index.date == selected_date.date())
        & (output.index.time >= time(9, 15))
        & (output.index.time <= time(15, 30))
    ]

    return output


def get_nifty_daily_close_level(selected_date):
    start_date = selected_date.strftime("%Y-%m-%d")
    end_date = (selected_date + timedelta(days=1)).strftime("%Y-%m-%d")
    nifty = fetch_nifty_data("1m", start_date=start_date, end_date=end_date)
    nifty_close = 0
    closest_level = 0
    actual_time = ""

    if nifty.empty:
        return nifty_close, closest_level, actual_time

    if nifty.index.tz is None:
        nifty.index = nifty.index.tz_localize("UTC")

    nifty.index = nifty.index.tz_convert("Asia/Kolkata")
    market_close_window = nifty[
        (nifty.index.time >= time(15, 20))
        & (nifty.index.time <= time(15, 30))
    ]

    if market_close_window.empty:
        return nifty_close, closest_level, actual_time

    target_candle = market_close_window.tail(1)
    close_value = target_candle["Close"].iloc[0]

    if isinstance(close_value, pd.Series):
        close_value = close_value.iloc[0]

    nifty_close = float(close_value)
    actual_time = target_candle.index.strftime("%d-%m-%Y %H:%M")[0]
    extended_levels = list(range(360, 50001, 360))
    closest_level = int(min(extended_levels, key=lambda x: abs(x - nifty_close)))

    return nifty_close, closest_level, actual_time


def get_previous_daily_close_level(selected_date):
    start_date = (selected_date - timedelta(days=7)).strftime("%Y-%m-%d")
    end_date = selected_date.strftime("%Y-%m-%d")
    nifty = fetch_nifty_data("1m", start_date=start_date, end_date=end_date)
    nifty_close = 0
    closest_level = 0
    actual_time = ""

    if nifty.empty:
        return nifty_close, closest_level, actual_time

    if nifty.index.tz is None:
        nifty.index = nifty.index.tz_localize("UTC")

    nifty.index = nifty.index.tz_convert("Asia/Kolkata")
    market_close_window = nifty[
        (nifty.index.time >= time(15, 20))
        & (nifty.index.time <= time(15, 30))
    ]

    if market_close_window.empty:
        return nifty_close, closest_level, actual_time

    target_candle = market_close_window.tail(1)
    close_value = target_candle["Close"].iloc[0]

    if isinstance(close_value, pd.Series):
        close_value = close_value.iloc[0]

    nifty_close = float(close_value)
    actual_time = target_candle.index.strftime("%d-%m-%Y %H:%M")[0]
    closest_level = closest_360_level(nifty_close)

    return nifty_close, closest_level, actual_time


@st.cache_data(ttl=60 * 5)
def get_today_preopen_level():
    session = requests.Session()
    headers = {
        "User-Agent": "Mozilla/5.0",
        "Accept": "application/json,text/plain,*/*",
        "Referer": "https://www.nseindia.com/market-data/pre-open-market-cm-and-emerge-market",
    }
    session.get("https://www.nseindia.com", headers=headers, timeout=15)
    response = session.get(
        NSE_PREOPEN_URL,
        headers=headers,
        params={"key": "NIFTY"},
        timeout=15,
    )
    response.raise_for_status()
    data = response.json()
    preopen = data.get("niftyPreopenStatus", {})
    last_price = float(preopen.get("lastPrice", 0) or 0)
    timestamp = data.get("timestamp", "")

    if not last_price:
        return 0, 0, timestamp

    return last_price, closest_360_level(last_price), timestamp


def build_final_output(df, closest_level):
    final_output = []
    closest_level = int(closest_level)

    for planet in PLANET_ORDER:
        planet_row = df[df["Planet"] == planet]

        if planet_row.empty:
            continue

        degree = float(planet_row["Deg. Absolute"].iloc[0])
        final_projected_level = closest_level + degree

        final_output.append(
            {
                "Planet": planet,
                "Deg. Absolute": round(degree, 2),
                "Closest Level": closest_level,
                "Final Projected Level": round(final_projected_level, 2),
            }
        )

    return pd.DataFrame(final_output)


def build_named_level_output(df, closest_level, source):
    output = build_final_output(df, closest_level)

    if output.empty:
        return output

    output.insert(1, "Level Source", source)
    return output


def closest_360_level(level):
    extended_levels = list(range(360, 50001, 360))
    return int(min(extended_levels, key=lambda x: abs(x - level)))


def build_highest_degree_timing(top2, result_df):
    if top2.empty or result_df.empty:
        return pd.DataFrame()

    highest_planet = top2.iloc[0]["Planet"]
    highest_degree = float(top2.iloc[0]["Degree"])
    timing_row = result_df[result_df["Planet"] == highest_planet]

    if timing_row.empty:
        return pd.DataFrame()

    timing_row = timing_row.iloc[0]

    return pd.DataFrame(
        [
            {
                "Highest Degree Planet": highest_planet,
                "Degree": highest_degree,
                "Hora End": timing_row["Hora End"],
                "Alert Time (-15 min)": timing_row["Alert Time"],
            }
        ]
    )


def build_planet_change_timing(hora_text):
    rows = []

    for slot in parse_hora_slots(hora_text):
        window_start = datetime.combine(slot["Start"].date(), HORA_WINDOW_START)
        window_end = datetime.combine(slot["Start"].date(), HORA_WINDOW_END)

        if slot["End"] <= window_start or slot["Start"] >= window_end:
            continue

        visible_start = max(slot["Start"], window_start)
        visible_end = min(slot["End"], window_end)
        change_time = slot["Start"].strftime("%I:%M %p")

        if slot["Start"] < window_start:
            change_time = "Active at 09:15 AM"

        meaning = HORA_MARKET_MEANINGS.get(
            slot["Planet"],
            {
                "Market Nature": DIRECTION_GROUPS.get(slot["Planet"], "Sideways"),
                "Usual Meaning": "Timing change window",
            },
        )

        rows.append(
            {
                "Planet": slot["Planet"],
                "Market Nature": meaning["Market Nature"],
                "Usual Meaning": meaning["Usual Meaning"],
                "Direction Type": DIRECTION_GROUPS.get(slot["Planet"], "Sideways"),
                "Start Time": visible_start.strftime("%I:%M %p"),
                "End Time": visible_end.strftime("%I:%M %p"),
                "Alert Time": (visible_start - timedelta(minutes=15)).strftime("%I:%M %p"),
                "Change Time": change_time,
            }
        )

    return pd.DataFrame(rows)


def direction_label(score):
    if score >= 5:
        return "Very High Probability Up Move"

    if score >= 2:
        return "Bullish to Sideways"

    if score <= -5:
        return "Very High Probability Down Move"

    if score <= -2:
        return "Bearish to Sideways"

    return "Sideways / Mixed"


def build_direction_prediction(top2, change_df):
    if top2.empty:
        return pd.DataFrame()

    score = 0
    leading_planets = []

    for rank, (_, row) in enumerate(top2.iterrows(), start=1):
        planet = row["Planet"]
        multiplier = 3 if rank == 1 else 2
        score += DIRECTION_WEIGHTS.get(planet, 0) * multiplier
        leading_planets.append(f"{planet} ({float(row['Degree']):.2f})")

    if not change_df.empty:
        for _, row in change_df.iterrows():
            score += DIRECTION_WEIGHTS.get(row["Planet"], 0)

    return pd.DataFrame(
        [
            {
                "Daily Direction": direction_label(score),
                "Score": score,
                "Leading Planets": " + ".join(leading_planets),
                "Market Mode": "Astro rule-based intraday bias",
            }
        ]
    )


def get_combination_type(planets):
    planet_set = set(planets)

    if planet_set & PLANETARY_COMBINATION_RULES["Bullish"]["Planets"] and not (
        planet_set & PLANETARY_COMBINATION_RULES["Bearish"]["Planets"]
    ):
        return "Bullish Combination"

    if planet_set & PLANETARY_COMBINATION_RULES["Bearish"]["Planets"] and not (
        planet_set & PLANETARY_COMBINATION_RULES["Bullish"]["Planets"]
    ):
        return "Bearish Combination"

    if planet_set & PLANETARY_COMBINATION_RULES["Bullish"]["Planets"] and planet_set & PLANETARY_COMBINATION_RULES["Bearish"]["Planets"]:
        return "Mixed Combination"

    return "Sideways Combination"


def build_planetary_combination_signal(top2, change_df, direction_df):
    rows = []

    if not top2.empty:
        top_planets = list(top2["Planet"])
        top_degrees = [f"{row['Planet']} {float(row['Degree']):.2f}" for _, row in top2.iterrows()]
        combo_type = get_combination_type(top_planets)

        rows.append(
            {
                "Combination": "Top 2 Degree Planets",
                "Planets": " + ".join(top_planets),
                "Signal": combo_type,
                "Reason": "Highest Degree planets: " + ", ".join(top_degrees),
            }
        )

    if not change_df.empty:
        bullish_count = int((change_df["Direction Type"] == "Bullish").sum())
        bearish_count = int((change_df["Direction Type"] == "Bearish").sum())
        sideways_count = int((change_df["Direction Type"] == "Sideways").sum())

        if bullish_count > bearish_count:
            hora_signal = "Bullish Intraday Hora"
        elif bearish_count > bullish_count:
            hora_signal = "Bearish Intraday Hora"
        else:
            hora_signal = "Sideways / Mixed Intraday Hora"

        rows.append(
            {
                "Combination": "Mumbai Day Hora Window",
                "Planets": ", ".join(change_df["Planet"].astype(str).tolist()),
                "Signal": hora_signal,
                "Reason": f"Bullish {bullish_count}, Bearish {bearish_count}, Sideways {sideways_count} between 09:15 AM and 03:30 PM",
            }
        )

    if not direction_df.empty:
        row = direction_df.iloc[0]
        rows.append(
            {
                "Combination": "Final Rule-Based Bias",
                "Planets": row["Leading Planets"],
                "Signal": row["Daily Direction"],
                "Reason": f"Combined score {row['Score']} from top planets and planet change timing",
            }
        )

    return pd.DataFrame(rows)


def prediction_accepts_actual(prediction, actual_direction):
    if prediction == "Very High Probability Up Move":
        return actual_direction == "Bullish"

    if prediction == "Bullish to Sideways":
        return actual_direction in {"Bullish", "Sideways"}

    if prediction == "Very High Probability Down Move":
        return actual_direction == "Bearish"

    if prediction == "Bearish to Sideways":
        return actual_direction in {"Bearish", "Sideways"}

    return actual_direction == "Sideways"


def actual_market_direction(open_price, close_price, sideways_threshold_pct):
    if not open_price:
        return "Unknown", 0.0

    change_pct = ((close_price - open_price) / open_price) * 100

    if change_pct > sideways_threshold_pct:
        return "Bullish", change_pct

    if change_pct < -sideways_threshold_pct:
        return "Bearish", change_pct

    return "Sideways", change_pct


def get_trade_direction(prediction):
    if prediction == "Bullish to Sideways":
        return "Bullish"

    if prediction == "Bearish to Sideways":
        return "Bearish"

    return "No Trade"


def get_920_confirmation(prediction, score, nifty_920_close, reference_price):
    allowed_predictions = {"Bullish to Sideways", "Bearish to Sideways"}
    allowed_scores = {2, 4, -2}

    if prediction not in allowed_predictions:
        return False, "No Trade", "Prediction is not Bullish/Bearish to Sideways"

    if score not in allowed_scores:
        return False, "No Trade", f"Score {score} is not in 2, 4, -2"

    if not nifty_920_close or not reference_price:
        return False, "No Trade", "9:20 price or reference price missing"

    trade_direction = get_trade_direction(prediction)

    if trade_direction == "Bullish" and nifty_920_close > reference_price:
        return True, "Bullish Trade", "9:20 NIFTY is above reference level"

    if trade_direction == "Bearish" and nifty_920_close < reference_price:
        return True, "Bearish Trade", "9:20 NIFTY is below reference level"

    return False, "No Trade", "9:20 NIFTY did not confirm direction"


def build_trade_filter_signal(direction_df, nifty_920_close, reference_price, reference_name):
    if direction_df.empty:
        return pd.DataFrame()

    row = direction_df.iloc[0]
    prediction = str(row["Daily Direction"])
    score = int(row["Score"])
    accepted, trade_signal, reason = get_920_confirmation(
        prediction,
        score,
        nifty_920_close,
        reference_price,
    )

    return pd.DataFrame(
        [
            {
                "Trade Filter": "TRADE" if accepted else "NO TRADE",
                "Trade Signal": trade_signal,
                "Prediction": prediction,
                "Score": score,
                "9:20 NIFTY": round(float(nifty_920_close), 2) if nifty_920_close else "-",
                "Reference": reference_name,
                "Reference Price": round(float(reference_price), 2) if reference_price else "-",
                "Reason": reason,
            }
        ]
    )


def angular_distance(first_degree, second_degree):
    difference = abs(first_degree - second_degree) % 360
    return min(difference, 360 - difference)


def build_bayer_change_signal(df, tolerance=BAYER_TOLERANCE_DEGREE):
    rows = []

    if df.empty:
        return pd.DataFrame(), False

    for _, row in df.iterrows():
        planet = row["Planet"]

        if planet not in BAYER_CRITICAL_POINTS:
            continue

        degree = float(row["Deg. Absolute"])
        matches = []

        for point in BAYER_CRITICAL_POINTS[planet]:
            distance = angular_distance(degree, point)

            if distance <= tolerance:
                matches.append(f"{point:.2f} ({distance:.2f} deg away)")

        if matches:
            rows.append(
                {
                    "Planet": planet,
                    "Deg. Absolute": round(degree, 2),
                    "Bayer Point": ", ".join(matches),
                    "Signal": "Bayer Change Date",
                }
            )

    output = pd.DataFrame(rows)
    return output, not output.empty


def build_strong_trade_signal(trade_filter_df, bayer_df, bayer_change_date):
    if trade_filter_df.empty:
        return pd.DataFrame()

    trade_row = trade_filter_df.iloc[0]
    trade_ok = trade_row["Trade Filter"] == "TRADE"

    if trade_ok and bayer_change_date:
        final_signal = "STRONG TRADE"
        reason = "Bayer change date is TRUE and high probability trade filter is TRUE"
    elif trade_ok:
        final_signal = "NORMAL SIGNAL"
        reason = "High probability trade filter is TRUE but Bayer change date is FALSE"
    else:
        final_signal = "NO TRADE"
        reason = "High probability trade filter is FALSE"

    bayer_reason = "No Bayer critical point found"
    if not bayer_df.empty:
        bayer_reason = "; ".join(
            f"{row['Planet']} {row['Deg. Absolute']} near {row['Bayer Point']}"
            for _, row in bayer_df.iterrows()
        )

    return pd.DataFrame(
        [
            {
                "Final Signal": final_signal,
                "Trade Signal": trade_row["Trade Signal"],
                "Bayer Change Date": "TRUE" if bayer_change_date else "FALSE",
                "9:20 Confirmed": "TRUE" if trade_ok else "FALSE",
                "Reason": reason,
                "Bayer Reason": bayer_reason,
            }
        ]
    )


def aspect_match(df, first_planet, second_planet, aspects, tolerance=8.0):
    first_row = df[df["Planet"] == first_planet]
    second_row = df[df["Planet"] == second_planet]

    if first_row.empty or second_row.empty:
        return False, ""

    first_degree = float(first_row["Deg. Absolute"].iloc[0])
    second_degree = float(second_row["Deg. Absolute"].iloc[0])
    separation = angular_distance(first_degree, second_degree)

    for aspect in aspects:
        if abs(separation - aspect) <= tolerance:
            return True, f"{first_planet}-{second_planet} {separation:.2f} near {aspect}"

    return False, ""


def build_market_cycle_signal(df):
    if df.empty:
        return pd.DataFrame()

    top_planets = set(df.sort_values("Degree", ascending=False).head(2)["Planet"])
    reasons = []
    bullish = False
    bearish = False
    volatility = False

    if {"Venus", "Jupiter"} & top_planets:
        bullish = True
        reasons.append("Venus/Jupiter strong in top degree planets")

    matched, reason = aspect_match(df, "Venus", "Jupiter", [60, 120])
    if matched:
        bullish = True
        reasons.append("Bullish harmonic " + reason)

    matched, reason = aspect_match(df, "Sun", "Moon", [0], tolerance=12.0)
    if matched:
        bullish = True
        reasons.append("New Moon zone")

    if "Saturn" in top_planets:
        bearish = True
        reasons.append("Saturn strong in top degree planets")

    matched, reason = aspect_match(df, "Mars", "Saturn", [90, 180])
    if matched:
        bearish = True
        reasons.append("Bearish hard " + reason)

    matched, reason = aspect_match(df, "Venus", "Saturn", [90, 180])
    if matched:
        bearish = True
        reasons.append("Bearish hard " + reason)

    matched, reason = aspect_match(df, "Sun", "Moon", [180], tolerance=12.0)
    if matched:
        volatility = True
        reasons.append("Full Moon zone")

    matched, reason = aspect_match(df, "Sun", "Mercury", [0], tolerance=6.0)
    if matched:
        volatility = True
        reasons.append("Sun-Mercury close")

    if bullish and bearish:
        signal = "Mixed / Volatility"
    elif bearish:
        signal = "Bearish Cycle"
    elif bullish:
        signal = "Bullish Cycle"
    elif volatility:
        signal = "Volatility/Reversal Cycle"
    else:
        signal = "Neutral"
        reasons.append("No cycle trigger")

    return pd.DataFrame(
        [
            {
                "Market Cycle Signal": signal,
                "Reason": "; ".join(reasons),
            }
        ]
    )


def market_cycle_not_opposite(trade_signal, market_cycle_signal):
    if trade_signal == "Bullish Trade" and market_cycle_signal == "Bearish Cycle":
        return False

    if trade_signal == "Bearish Trade" and market_cycle_signal == "Bullish Cycle":
        return False

    return True


def build_final_strong_trade_box(trade_filter_df, bayer_change_date, market_cycle_df, signal_date):
    if trade_filter_df.empty or market_cycle_df.empty:
        return pd.DataFrame()

    trade_row = trade_filter_df.iloc[0]
    cycle_row = market_cycle_df.iloc[0]
    high_probability_true = trade_row["Trade Filter"] == "TRADE"
    exact_920_true = high_probability_true
    cycle_signal = str(cycle_row["Market Cycle Signal"])
    cycle_ok = market_cycle_not_opposite(str(trade_row["Trade Signal"]), cycle_signal)
    strong_trade = high_probability_true and exact_920_true and bayer_change_date and cycle_ok

    failed = []
    if not high_probability_true:
        failed.append("High Probability Filter is FALSE")
    if not exact_920_true:
        failed.append("Exact 9:20 confirmation is FALSE")
    if not bayer_change_date:
        failed.append("Bayer Change Date is FALSE")
    if not cycle_ok:
        failed.append("Market Cycle Signal is opposite")

    return pd.DataFrame(
        [
            {
                "Date": signal_date,
                "Final Strong Trade": "STRONG TRADE" if strong_trade else "NO STRONG TRADE",
                "Trade Signal": trade_row["Trade Signal"],
                "High Probability Filter": "TRUE" if high_probability_true else "FALSE",
                "Exact 9:20 Confirmation": "TRUE" if exact_920_true else "FALSE",
                "Bayer Change Date": "TRUE" if bayer_change_date else "FALSE",
                "Market Cycle Signal": cycle_signal,
                "Market Cycle Not Opposite": "TRUE" if cycle_ok else "FALSE",
                "Reason": "All strong trade conditions passed" if strong_trade else "; ".join(failed),
            }
        ]
    )


def build_gann_nifty_frame(signal_date, nifty_920_close, prev_close, prev_close_time):
    if not nifty_920_close or not prev_close:
        return pd.DataFrame(), pd.DataFrame()

    anchor = float(nifty_920_close)
    previous_close = float(prev_close)
    square_root = anchor ** 0.5
    levels = []

    for degree in [45, 90, 135, 180, 225, 270, 315, 360]:
        factor = degree / 180
        support = (square_root - factor) ** 2
        resistance = (square_root + factor) ** 2
        levels.append(
            {
                "Gann Degree": f"{degree} deg",
                "Support": round(support, 2),
                "Resistance": round(resistance, 2),
            }
        )

    levels_df = pd.DataFrame(levels)
    support_values = levels_df["Support"].tolist()
    resistance_values = levels_df["Resistance"].tolist()
    nearest_support = max([level for level in support_values if level < anchor], default=min(support_values))
    nearest_resistance = min([level for level in resistance_values if level > anchor], default=max(resistance_values))
    gap_points = anchor - previous_close
    gap_percent = (gap_points / previous_close) * 100
    neutral_band_percent = 0.10

    if gap_percent > neutral_band_percent:
        bias = "Bullish"
        decision = "BUY ABOVE 9:20 ANCHOR"
        trade_plan = "Hold above anchor; target Gann resistance levels."
        invalidation = f"Below {round(max(nearest_support, previous_close), 2)}"
    elif gap_percent < -neutral_band_percent:
        bias = "Bearish"
        decision = "SELL BELOW 9:20 ANCHOR"
        trade_plan = "Hold below anchor; target Gann support levels."
        invalidation = f"Above {round(min(nearest_resistance, previous_close), 2)}"
    else:
        bias = "Neutral"
        decision = "WAIT FOR BREAKOUT"
        trade_plan = "Trade only after price breaks Gann support or resistance."
        invalidation = "No trade inside range"

    frame_df = pd.DataFrame(
        [
            {
                "Date": signal_date,
                "Previous Day Close": round(previous_close, 2),
                "Prev Close Time": prev_close_time or "-",
                "NIFTY 9:20 Anchor": round(anchor, 2),
                "Gap Points": round(gap_points, 2),
                "Gap %": round(gap_percent, 2),
                "Final Gann Bias": bias,
                "Final Decision": decision,
                "Nearest Support": round(nearest_support, 2),
                "Nearest Resistance": round(nearest_resistance, 2),
                "Invalidation": invalidation,
                "Trade Plan": trade_plan,
            }
        ]
    )

    return frame_df, levels_df


def render_gann_live_chart(chart_df, gann_frame_df, gann_levels_df, prev_close, nifty_920_close):
    if chart_df.empty:
        st.warning("Live NIFTY chart data was not found.")
        return

    figure = go.Figure()
    figure.add_trace(
        go.Candlestick(
            x=chart_df.index,
            open=chart_df["Open"],
            high=chart_df["High"],
            low=chart_df["Low"],
            close=chart_df["Close"],
            name="NIFTY 5m",
            increasing_line_color="#2f7d5e",
            decreasing_line_color="#c24130",
        )
    )

    line_specs = []

    if prev_close:
        line_specs.append(("Previous Close", float(prev_close), "#111827", "dash"))

    if nifty_920_close:
        line_specs.append(("9:20 Anchor", float(nifty_920_close), "#2563eb", "solid"))

    if not gann_levels_df.empty:
        for _, row in gann_levels_df.iterrows():
            line_specs.append((f"S {row['Gann Degree']}", float(row["Support"]), "#2f7d5e", "dot"))
            line_specs.append((f"R {row['Gann Degree']}", float(row["Resistance"]), "#c24130", "dot"))

    if not gann_frame_df.empty:
        row = gann_frame_df.iloc[0]
        line_specs.append(("Nearest Support", float(row["Nearest Support"]), "#15803d", "dashdot"))
        line_specs.append(("Nearest Resistance", float(row["Nearest Resistance"]), "#b91c1c", "dashdot"))

    for label, price, color, dash in line_specs:
        figure.add_hline(
            y=price,
            line_width=1,
            line_dash=dash,
            line_color=color,
            annotation_text=f"{label}: {price:.2f}",
            annotation_position="right",
        )

    figure.update_layout(
        height=620,
        margin={"l": 12, "r": 12, "t": 30, "b": 12},
        xaxis_title="Time",
        yaxis_title="NIFTY",
        xaxis_rangeslider_visible=False,
        legend_orientation="h",
        legend_yanchor="bottom",
        legend_y=1.02,
        legend_xanchor="left",
        legend_x=0,
    )

    st.plotly_chart(figure, width="stretch", config={"displaylogo": False})


def render_market_cycle_card(market_cycle_df):
    if market_cycle_df.empty:
        st.warning("Current market cycle could not be calculated.")
        return

    row = market_cycle_df.iloc[0]
    signal = str(row["Market Cycle Signal"])
    reason = str(row["Reason"])
    color = "#2f7d5e"

    if signal == "Bearish Cycle":
        color = "#c24130"
    elif signal in {"Mixed / Volatility", "Volatility/Reversal Cycle"}:
        color = "#8a6f2a"
    elif signal == "Neutral":
        color = "#5f6470"

    st.markdown(
        f"""
        <div class="cycle-card" style="border-left-color: {color};">
            <div class="cycle-label">Current Market Cycle</div>
            <div class="cycle-title">{escape(signal)}</div>
            <div class="cycle-reason">{escape(reason)}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def run_direction_backtest(start_date, end_date, sideways_threshold_pct=0.25, progress_bar=None):
    nifty = fetch_nifty_data(
        "1d",
        start_date=start_date.strftime("%Y-%m-%d"),
        end_date=(end_date + timedelta(days=1)).strftime("%Y-%m-%d"),
    )
    nifty_intraday = fetch_nifty_data(
        "5m",
        start_date=start_date.strftime("%Y-%m-%d"),
        end_date=(end_date + timedelta(days=1)).strftime("%Y-%m-%d"),
    )
    daily = normalize_daily_nifty_data(nifty)

    if daily.empty:
        return pd.DataFrame()

    rows = []
    total_rows = len(daily)

    for index, market_row in daily.iterrows():
        current_date = market_row["Date"]

        if progress_bar is not None:
            progress_bar.progress((index + 1) / total_rows)

        try:
            day = current_date.strftime("%d")
            month = current_date.strftime("%m")
            year = current_date.strftime("%Y")
            planet_df = fetch_planet_data(day, month, year)

            if planet_df.empty:
                continue

            hora_text = fetch_hora_text(day, month, year)
            top2 = planet_df.sort_values(by="Degree", ascending=False).head(2)
            change_df = build_planet_change_timing(hora_text)
            direction_df = build_direction_prediction(top2, change_df)
            bayer_df, bayer_change_date = build_bayer_change_signal(planet_df)

            if direction_df.empty:
                continue

            open_price = get_cell_value(market_row, "Open")
            close_price = get_cell_value(market_row, "Close")
            nifty_920_close = get_intraday_price_from_data(nifty_intraday, current_date, "09:20")
            actual_direction, change_pct = actual_market_direction(open_price, close_price, sideways_threshold_pct)
            prediction = str(direction_df.iloc[0]["Daily Direction"])
            score = int(direction_df.iloc[0]["Score"])
            leading_planets = str(direction_df.iloc[0]["Leading Planets"])
            matched = prediction_accepts_actual(prediction, actual_direction)
            accepted, trade_signal, filter_reason = get_920_confirmation(
                prediction,
                score,
                nifty_920_close,
                open_price,
            )
            filtered_match = accepted and prediction_accepts_actual(prediction, actual_direction)
            strong_trade = accepted and bayer_change_date
            strong_match = strong_trade and prediction_accepts_actual(prediction, actual_direction)

            rows.append(
                {
                    "Date": current_date.strftime("%d-%m-%Y"),
                    "Prediction": prediction,
                    "Score": score,
                    "Leading Planets": leading_planets,
                    "NIFTY Open": round(open_price, 2),
                    "NIFTY 9:20": round(nifty_920_close, 2) if nifty_920_close else "-",
                    "NIFTY Close": round(close_price, 2),
                    "Change %": round(change_pct, 2),
                    "Actual Direction": actual_direction,
                    "Result": "Match" if matched else "Miss",
                    "Trade Filter": "TRADE" if accepted else "NO TRADE",
                    "Trade Signal": trade_signal,
                    "Filter Reason": filter_reason,
                    "Filtered Result": "Match" if filtered_match else ("Miss" if accepted else "No Trade"),
                    "Bayer Change Date": "TRUE" if bayer_change_date else "FALSE",
                    "Strong Trade Filter": "STRONG TRADE" if strong_trade else "NO STRONG TRADE",
                    "Strong Filtered Result": "Match" if strong_match else ("Miss" if strong_trade else "No Strong Trade"),
                }
            )
        except Exception as exc:
            rows.append(
                {
                    "Date": current_date.strftime("%d-%m-%Y"),
                    "Prediction": "Skipped",
                    "Score": 0,
                    "Leading Planets": "-",
                    "NIFTY Open": "-",
                    "NIFTY 9:20": "-",
                    "NIFTY Close": "-",
                    "Change %": "-",
                    "Actual Direction": "-",
                    "Result": f"Error: {exc}",
                    "Trade Filter": "NO TRADE",
                    "Trade Signal": "No Trade",
                    "Filter Reason": f"Error: {exc}",
                    "Filtered Result": "No Trade",
                    "Bayer Change Date": "FALSE",
                    "Strong Trade Filter": "NO STRONG TRADE",
                    "Strong Filtered Result": "No Strong Trade",
                }
            )

    return pd.DataFrame(rows)


def render_direction_card(direction_df):
    if direction_df.empty:
        st.warning("Direction prediction could not be calculated.")
        return

    row = direction_df.iloc[0]
    st.markdown(
        f"""
        <div class="direction-card">
            <div class="direction-label">Daily Direction Prediction</div>
            <div class="direction-title">{escape(str(row["Daily Direction"]))}</div>
            <div class="direction-meta">
                Score: {escape(str(row["Score"]))} | Leading: {escape(str(row["Leading Planets"]))}
            </div>
            <div class="direction-note">{escape(str(row["Market Mode"]))}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def with_planet_graphics(df):
    if df.empty or "Planet" not in df.columns:
        return df

    output = df.copy()
    output.insert(0, "Icon", output["Planet"].map(PLANET_SYMBOLS).fillna(""))
    return output


def render_top_planet_cards(top2, container=st):
    cols = container.columns(2)

    for index, (_, row) in enumerate(top2.iterrows()):
        planet = row["Planet"]
        symbol = PLANET_SYMBOLS.get(planet, "")
        color = PLANET_COLORS.get(planet, "#607080")

        with cols[index]:
            st.markdown(
                f"""
                <div class="planet-card" style="border-top-color: {color};">
                    <div class="planet-symbol" style="color: {color};">{escape(symbol)}</div>
                    <div>
                        <div class="planet-name">{escape(str(planet))}</div>
                        <div class="planet-degree">{float(row["Degree"]):.2f}°</div>
                        <div class="planet-note">Deg. Absolute {float(row["Deg. Absolute"]):.2f}</div>
                    </div>
                </div>
                """,
                unsafe_allow_html=True,
            )


def get_degree_value(df, planet):
    planet_row = df[df["Planet"] == planet]

    if planet_row.empty:
        return 0.0

    return float(planet_row["Deg. Absolute"].iloc[0])


def get_alert_entries(result_df):
    entries = []

    if result_df.empty:
        return entries

    for _, row in result_df.iterrows():
        match = re.match(r"(\d{1,2}):(\d{2})", str(row["Alert Time"]))

        if not match:
            continue

        entries.append(
            {
                "planet": str(row["Planet"]),
                "hour": int(match.group(1)),
                "minute": int(match.group(2)),
            }
        )

    return entries


def get_hora_alert_text(change_df):
    if change_df.empty or "Alert Time" not in change_df.columns:
        return "No Hora alerts found"

    alerts = []

    for _, row in change_df.iterrows():
        alerts.append(f"{row['Planet']} {row['Alert Time']}")

    return " | ".join(alerts)


def build_pine_script(df, result_df, change_df=None):
    sun_deg = get_degree_value(df, "Sun")
    moon_deg = get_degree_value(df, "Moon")
    mercury_deg = get_degree_value(df, "Mercury")
    venus_deg = get_degree_value(df, "Venus")
    mars_deg = get_degree_value(df, "Mars")
    jupiter_deg = get_degree_value(df, "Jupiter")
    saturn_deg = get_degree_value(df, "Saturn")
    alert_rows = []

    for index, entry in enumerate(get_alert_entries(result_df), start=1):
        planet = entry["planet"]
        hour_value = entry["hour"]
        minute_value = entry["minute"]
        alert_rows.append(f"{planet} {hour_value:02d}:{minute_value:02d}")

    if change_df is not None:
        alert_text = get_hora_alert_text(change_df)
    else:
        alert_text = " | ".join(alert_rows) if alert_rows else "No alert times found"

    return f"""//@version=6
indicator("Astro 9:20 AM Levels", overlay=true)

cycle = input.int(360, "360 Cycle")
showBase = input.bool(true, "Show Closest 360 Level")
showManual = input.bool(true, "Show Manual Levels")
manualPrice = input.float(0.0, "Manual Price / Level")

sunDeg     = {sun_deg:.2f}
moonDeg    = {moon_deg:.2f}
mercuryDeg = {mercury_deg:.2f}
venusDeg   = {venus_deg:.2f}
marsDeg    = {mars_deg:.2f}
jupiterDeg = {jupiter_deg:.2f}
saturnDeg  = {saturn_deg:.2f}

tz = "Asia/Kolkata"
target920 = timestamp(tz, year(time, tz), month(time, tz), dayofmonth(time, tz), 9, 20)
is920Trigger = time >= target920 and nz(time[1], 0) < target920
newDay = ta.change(dayofmonth(time, tz)) != 0

var float baseLevel = na

if newDay
    baseLevel := na

if is920Trigger
    baseLevel := math.round(close / cycle) * cycle

sunLevel = not na(baseLevel) ? baseLevel + sunDeg : na
moonLevel = not na(baseLevel) ? baseLevel + moonDeg : na
mercuryLevel = not na(baseLevel) ? baseLevel + mercuryDeg : na
venusLevel = not na(baseLevel) ? baseLevel + venusDeg : na
marsLevel = not na(baseLevel) ? baseLevel + marsDeg : na
jupiterLevel = not na(baseLevel) ? baseLevel + jupiterDeg : na
saturnLevel = not na(baseLevel) ? baseLevel + saturnDeg : na

manualBase = showManual and manualPrice > 0 ? math.round(manualPrice / cycle) * cycle : na
manualSun = not na(manualBase) ? manualBase + sunDeg : na
manualMoon = not na(manualBase) ? manualBase + moonDeg : na
manualMercury = not na(manualBase) ? manualBase + mercuryDeg : na
manualVenus = not na(manualBase) ? manualBase + venusDeg : na
manualMars = not na(manualBase) ? manualBase + marsDeg : na
manualJupiter = not na(manualBase) ? manualBase + jupiterDeg : na
manualSaturn = not na(manualBase) ? manualBase + saturnDeg : na

plot(showBase ? baseLevel : na, "Closest 360 Base", color=color.white, linewidth=2)
plot(sunLevel, "Sun Level", color=color.orange)
plot(moonLevel, "Moon Level", color=color.gray)
plot(mercuryLevel, "Mercury Level", color=color.green)
plot(venusLevel, "Venus Level", color=color.fuchsia)
plot(marsLevel, "Mars Level", color=color.red)
plot(jupiterLevel, "Jupiter Level", color=color.yellow)
plot(saturnLevel, "Saturn Level", color=color.blue)

plot(manualBase, "Manual Base", color=color.new(color.white, 50))
plot(manualSun, "Manual Sun", color=color.new(color.orange, 45))
plot(manualMoon, "Manual Moon", color=color.new(color.gray, 45))
plot(manualMercury, "Manual Mercury", color=color.new(color.green, 45))
plot(manualVenus, "Manual Venus", color=color.new(color.fuchsia, 45))
plot(manualMars, "Manual Mars", color=color.new(color.red, 45))
plot(manualJupiter, "Manual Jupiter", color=color.new(color.yellow, 45))
plot(manualSaturn, "Manual Saturn", color=color.new(color.blue, 45))

var table astroPanel = table.new(position.bottom_right, 2, 5, border_width=1)

if barstate.islast
    table.cell(astroPanel, 0, 0, "ASTRO LEVELS", text_color=color.white, bgcolor=color.blue)
    table.cell(astroPanel, 1, 0, "9:20 Base", text_color=color.white, bgcolor=color.blue)
    table.cell(astroPanel, 0, 1, "Base", text_color=color.white)
    table.cell(astroPanel, 1, 1, str.tostring(baseLevel, "#.##"), text_color=color.white)
    table.cell(astroPanel, 0, 2, "Sun / Mars", text_color=color.white)
    table.cell(astroPanel, 1, 2, str.tostring(sunLevel, "#.##") + " / " + str.tostring(marsLevel, "#.##"), text_color=color.white)
    table.cell(astroPanel, 0, 3, "Manual Base", text_color=color.white)
    table.cell(astroPanel, 1, 3, str.tostring(manualBase, "#.##"), text_color=color.white)
    table.cell(astroPanel, 0, 4, "Alerts", text_color=color.white)
    table.cell(astroPanel, 1, 4, "{alert_text}", text_color=color.white)
"""

def get_moon_phase_details(selected_date, df):
    cycle_day = float(moon_phase(selected_date))
    illumination = round((1 - cos((cycle_day / 28) * 2 * pi)) * 50, 1)

    if cycle_day < 1.75 or cycle_day >= 26.25:
        phase_name = "New Moon"
        phase_symbol = "●"
        market_context = "Renewal window; watch for a fresh directional move after price confirms."
    elif cycle_day < 6.0:
        phase_name = "Waxing Crescent"
        phase_symbol = "◒"
        market_context = "Sentiment is building; favor trend continuation only with price confirmation."
    elif cycle_day < 8.0:
        phase_name = "First Quarter"
        phase_symbol = "◐"
        market_context = "Decision window; a range break can become more important."
    elif cycle_day < 12.5:
        phase_name = "Waxing Gibbous"
        phase_symbol = "◕"
        market_context = "Expansion window; watch whether the existing trend can continue."
    elif cycle_day < 15.75:
        phase_name = "Full Moon"
        phase_symbol = "○"
        market_context = "Volatility and reversal window; wait for price confirmation before acting."
    elif cycle_day < 20.0:
        phase_name = "Waning Gibbous"
        phase_symbol = "◕"
        market_context = "Distribution or profit-taking window; monitor trend strength closely."
    elif cycle_day < 22.0:
        phase_name = "Last Quarter"
        phase_symbol = "◐"
        market_context = "Transition window; momentum may weaken or reverse around key levels."
    else:
        phase_name = "Waning Crescent"
        phase_symbol = "◒"
        market_context = "Defensive or consolidation window; avoid forcing directional trades."

    timezone = ZoneInfo("Asia/Kolkata")
    location = LocationInfo("Mumbai", "India", "Asia/Kolkata", MUMBAI_LATITUDE, MUMBAI_LONGITUDE)

    try:
        moonrise_value = moonrise(location.observer, selected_date, timezone)
        moonrise_text = (
            moonrise_value.strftime("%I:%M %p")
            if moonrise_value is not None
            else "Not available"
        )
    except (TypeError, ValueError):
        moonrise_text = "Not available"

    try:
        moonset_value = moonset(location.observer, selected_date, timezone)
        moonset_text = (
            moonset_value.strftime("%I:%M %p")
            if moonset_value is not None
            else "Not available"
        )
    except (TypeError, ValueError):
        moonset_text = "Not available"

    moon_row = df[df["Planet"] == "Moon"]
    moon_absolute = float(moon_row["Deg. Absolute"].iloc[0]) if not moon_row.empty else 0.0
    moon_degree = float(moon_row["Degree"].iloc[0]) if not moon_row.empty else 0.0
    zodiac_signs = list(SIGN_OFFSETS)
    moon_sign = zodiac_signs[int(moon_absolute // 30) % len(zodiac_signs)] if moon_absolute else "-"

    return {
        "Phase": phase_name,
        "Symbol": phase_symbol,
        "Cycle Day": round(cycle_day, 1),
        "Illumination": illumination,
        "Moonrise": moonrise_text,
        "Moonset": moonset_text,
        "Moon Sign": moon_sign,
        "Moon Degree": round(moon_degree, 2),
        "Market Context": market_context,
    }


def build_lunar_turning_points(selected_date):
    targets = [
        ("New Moon", 0),
        ("First Quarter", 7),
        ("Full Moon", 14),
        ("Last Quarter", 21),
    ]
    rows = []

    for phase_name, target in targets:
        best_date = min(
            (selected_date + timedelta(days=offset) for offset in range(0, 31)),
            key=lambda day: min(
                abs(float(moon_phase(day)) - target),
                28 - abs(float(moon_phase(day)) - target),
            ),
        )
        rows.append({"Upcoming Phase": phase_name, "Date": best_date})

    turning_points = pd.DataFrame(rows).sort_values("Date")
    turning_points["Date"] = turning_points["Date"].apply(lambda value: value.strftime("%d-%m-%Y"))
    return turning_points


MOON_PHASE_EVENTS = [
    ("New Moon", 0, "●", "Fresh-cycle window"),
    ("First Quarter", 7, "◐", "Decision window"),
    ("Full Moon", 14, "○", "Volatility / reversal window"),
    ("Last Quarter", 21, "◑", "Transition / consolidation window"),
]


def phase_distance(value, target):
    difference = abs(float(value) - float(target))
    return min(difference, 28.0 - difference)


def estimate_moon_phase_event(phase_date, target):
    """Estimate the phase time from the surrounding daily lunar phase values."""
    previous_date = phase_date - timedelta(days=1)
    next_date = phase_date + timedelta(days=1)
    values = [
        float(moon_phase(previous_date)),
        float(moon_phase(phase_date)),
        float(moon_phase(next_date)),
    ]

    # Unwrap the 28-day cycle around the target so New Moon crosses 28 -> 0 smoothly.
    unwrapped = []
    for value in values:
        while value - target > 14:
            value -= 28
        while value - target < -14:
            value += 28
        unwrapped.append(value)

    fraction = 0.5
    if unwrapped[2] > unwrapped[0]:
        fraction = (target - unwrapped[0]) / (unwrapped[2] - unwrapped[0])
        fraction = max(0.0, min(1.0, fraction))

    start = datetime.combine(previous_date, time.min)
    return start + timedelta(days=2 * fraction)


def build_month_moon_phases(year, month):
    month_start = datetime(year, month, 1).date()
    month_end = datetime(year, month, calendar.monthrange(year, month)[1]).date()
    scan_start = month_start - timedelta(days=1)
    scan_end = month_end + timedelta(days=1)
    scan_dates = []
    scan_values = []
    current_date = scan_start
    previous_value = None

    while current_date <= scan_end:
        value = float(moon_phase(current_date))
        if previous_value is not None:
            while value < previous_value:
                value += 28
        scan_dates.append(current_date)
        scan_values.append(value)
        previous_value = value
        current_date += timedelta(days=1)

    phase_events = []
    seen_events = set()
    local_timezone = ZoneInfo("Asia/Kolkata")

    for phase_name, target, symbol, timing_note in MOON_PHASE_EVENTS:
        for index in range(len(scan_dates) - 1):
            start_value = scan_values[index]
            end_value = scan_values[index + 1]

            for cycle in range(-2, 6):
                target_value = target + (28 * cycle)
                if not start_value <= target_value <= end_value or end_value == start_value:
                    continue

                fraction = (target_value - start_value) / (end_value - start_value)
                utc_start = datetime.combine(scan_dates[index], time.min).replace(tzinfo=ZoneInfo("UTC"))
                event_datetime = (utc_start + timedelta(days=fraction)).astimezone(local_timezone)
                event_date = event_datetime.date()

                if not month_start <= event_date <= month_end:
                    continue

                event_key = (phase_name, event_datetime.strftime("%Y-%m-%d %H:%M"))
                if event_key in seen_events:
                    continue

                seen_events.add(event_key)
                phase_events.append(
                    {
                        "Phase": phase_name,
                        "Target": target,
                        "Symbol": symbol,
                        "Timing Note": timing_note,
                        "DateValue": event_date,
                        "Date": event_datetime.strftime("%d %B %Y"),
                        "Approx. Time": event_datetime.strftime("%I:%M %p"),
                    }
                )

    phase_events.sort(key=lambda item: item["DateValue"])
    phase_table = pd.DataFrame(
        [
            {
                "Phase": event["Phase"],
                "Date": event["Date"],
                "Approx. Time": event["Approx. Time"],
                "Timing Context": event["Timing Note"],
            }
            for event in phase_events
        ]
    )
    return phase_table, phase_events


def build_moon_calendar_html(year, month, phase_events, selected_date):
    events_by_date = {}
    for event in phase_events:
        events_by_date.setdefault(event["DateValue"], []).append(event)

    weekday_headers = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    header_html = "".join(f"<th>{day}</th>" for day in weekday_headers)
    rows_html = []

    for week in calendar.monthcalendar(year, month):
        cells = []
        for day_number in week:
            if day_number == 0:
                cells.append("<td class='moon-calendar-empty'></td>")
                continue

            day_value = datetime(year, month, day_number).date()
            selected_class = " moon-calendar-selected" if day_value == selected_date else ""
            event_html = ""

            for event in events_by_date.get(day_value, []):
                event_html += (
                    f"<div class='moon-calendar-event'>"
                    f"<span class='moon-calendar-symbol'>{escape(event['Symbol'])}</span>"
                    f"<span>{escape(event['Phase'])}</span>"
                    f"<small>{escape(event['Approx. Time'])}</small>"
                    f"</div>"
                )

            cells.append(
                f"<td class='moon-calendar-cell{selected_class}'>"
                f"<div class='moon-calendar-day'>{day_number}</div>"
                f"{event_html}</td>"
            )

        rows_html.append(f"<tr>{''.join(cells)}</tr>")

    return (
        "<table class='moon-calendar'>"
        f"<thead><tr>{header_html}</tr></thead>"
        f"<tbody>{''.join(rows_html)}</tbody>"
        "</table>"
    )


def render_moon_phase_tab(tab, selected_date, moon_details, turning_points):
    month_name = calendar.month_name[selected_date.month]
    phase_table, phase_events = build_month_moon_phases(selected_date.year, selected_date.month)

    tab.subheader("Moon Phases")
    tab.markdown(
        f"""
        <div class="moon-card">
            <div class="moon-symbol">{escape(moon_details["Symbol"])}</div>
            <div>
                <div class="moon-phase-label">Mumbai, India | {selected_date.strftime("%d-%m-%Y")}</div>
                <div class="moon-phase-title">{escape(moon_details["Phase"])}</div>
                <div class="moon-phase-note">{escape(moon_details["Market Context"])}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    metrics = tab.columns(4)
    metrics[0].metric("Moon Cycle Day", moon_details["Cycle Day"])
    metrics[1].metric("Illumination", f'{moon_details["Illumination"]}%')
    metrics[2].metric("Moonrise", moon_details["Moonrise"])
    metrics[3].metric("Moonset", moon_details["Moonset"])

    tab.subheader(f"{month_name} {selected_date.year} Moon Phase Calendar")
    tab.markdown(
        build_moon_calendar_html(selected_date.year, selected_date.month, phase_events, selected_date),
        unsafe_allow_html=True,
    )
    tab.caption("Phase times are local Mumbai estimates calculated from the lunar cycle model.")

    tab.subheader(f"Moon Phases for Mumbai, India, {month_name} {selected_date.year}")
    if phase_table.empty:
        tab.info("No major lunar phase event was found for this month.")
    else:
        tab.dataframe(phase_table, width="stretch", hide_index=True)

    tab.subheader("Selected Date Position")
    tab.dataframe(
        pd.DataFrame(
            [
                {
                    "Phase": moon_details["Phase"],
                    "Moon Sign": moon_details["Moon Sign"],
                    "Moon Degree": moon_details["Moon Degree"],
                    "Market Timing Context": moon_details["Market Context"],
                }
            ]
        ),
        width="stretch",
        hide_index=True,
    )

    tab.subheader("Upcoming Lunar Turning Points")
    tab.dataframe(turning_points, width="stretch", hide_index=True)
    tab.caption("Moon phase is a timing context. Confirm any market view with NIFTY price action and your existing Astro levels.")


def main():
    st.set_page_config(page_title="Astro Timing Dashboard", layout="wide")
    st.markdown(
        """
        <style>
        .block-container {
            padding-top: 2rem;
            max-width: 1180px;
        }
        .app-subtitle {
            color: #5b6472;
            font-size: 1rem;
            margin-bottom: 1.5rem;
        }
        .planet-card {
            align-items: center;
            background: #ffffff;
            border: 1px solid #e2e7ef;
            border-radius: 8px;
            border-top: 5px solid;
            display: flex;
            gap: 18px;
            min-height: 128px;
            padding: 18px 20px;
            box-shadow: 0 8px 24px rgba(22, 34, 51, 0.08);
        }
        .planet-symbol {
            font-size: 48px;
            line-height: 1;
            width: 56px;
            text-align: center;
        }
        .planet-name {
            color: #1f2937;
            font-size: 22px;
            font-weight: 700;
        }
        .planet-degree {
            color: #111827;
            font-size: 30px;
            font-weight: 800;
            margin-top: 2px;
        }
        .planet-note {
            color: #667085;
            font-size: 14px;
            margin-top: 4px;
        }
        .direction-card {
            background: #ffffff;
            border: 1px solid #dfe7ef;
            border-left: 6px solid #2f7d5e;
            border-radius: 8px;
            box-shadow: 0 8px 24px rgba(22, 34, 51, 0.08);
            margin-bottom: 1rem;
            padding: 18px 20px;
        }
        .direction-label {
            color: #667085;
            font-size: 13px;
            font-weight: 700;
            letter-spacing: 0;
            text-transform: uppercase;
        }
        .direction-title {
            color: #111827;
            font-size: 28px;
            font-weight: 800;
            margin-top: 4px;
        }
        .direction-meta {
            color: #344054;
            font-size: 15px;
            font-weight: 600;
            margin-top: 8px;
        }
        .direction-note {
            color: #667085;
            font-size: 14px;
            margin-top: 4px;
        }
        .cycle-card {
            background: #ffffff;
            border: 1px solid #dfe7ef;
            border-left: 6px solid;
            border-radius: 8px;
            box-shadow: 0 8px 24px rgba(22, 34, 51, 0.08);
            margin-bottom: 1rem;
            padding: 18px 20px;
        }
        .cycle-label {
            color: #667085;
            font-size: 13px;
            font-weight: 700;
            letter-spacing: 0;
            text-transform: uppercase;
        }
        .cycle-title {
            color: #111827;
            font-size: 26px;
            font-weight: 800;
            margin-top: 4px;
        }
        .cycle-reason {
            color: #344054;
            font-size: 14px;
            font-weight: 500;
            margin-top: 8px;
        }
        .moon-card {
            align-items: center;
            background: #ffffff;
            border: 1px solid #dfe7ef;
            border-left: 6px solid #8f9fb3;
            border-radius: 8px;
            box-shadow: 0 8px 24px rgba(22, 34, 51, 0.08);
            display: flex;
            gap: 18px;
            margin-bottom: 1rem;
            padding: 18px 20px;
        }
        .moon-symbol {
            color: #4b5e75;
            font-size: 52px;
            line-height: 1;
            text-align: center;
            width: 58px;
        }
        .moon-phase-label {
            color: #667085;
            font-size: 13px;
            font-weight: 700;
            letter-spacing: 0;
            text-transform: uppercase;
        }
        .moon-phase-title {
            color: #111827;
            font-size: 28px;
            font-weight: 800;
            margin-top: 4px;
        }
        .moon-phase-note {
            color: #475467;
            font-size: 15px;
            margin-top: 8px;
        }
        .moon-calendar {
            background: #ffffff;
            border: 1px solid #dfe7ef;
            border-collapse: separate;
            border-radius: 8px;
            border-spacing: 0;
            box-shadow: 0 8px 24px rgba(22, 34, 51, 0.08);
            overflow: hidden;
            table-layout: fixed;
            width: 100%;
        }
        .moon-calendar th {
            background: #f3f6f9;
            border-bottom: 1px solid #dfe7ef;
            color: #475467;
            font-size: 13px;
            font-weight: 700;
            padding: 10px 8px;
            text-align: center;
        }
        .moon-calendar td {
            border-bottom: 1px solid #e8edf2;
            border-right: 1px solid #e8edf2;
            height: 92px;
            padding: 8px;
            vertical-align: top;
        }
        .moon-calendar tr:last-child td {
            border-bottom: 0;
        }
        .moon-calendar td:last-child,
        .moon-calendar th:last-child {
            border-right: 0;
        }
        .moon-calendar-empty {
            background: #fafbfc;
        }
        .moon-calendar-selected {
            background: #f4f8fb;
            box-shadow: inset 0 0 0 2px #8f9fb3;
        }
        .moon-calendar-day {
            color: #344054;
            font-size: 14px;
            font-weight: 700;
        }
        .moon-calendar-event {
            align-items: center;
            color: #475467;
            display: grid;
            font-size: 11px;
            gap: 2px;
            grid-template-columns: 20px 1fr;
            line-height: 1.2;
            margin-top: 8px;
        }
        .moon-calendar-symbol {
            color: #4b5e75;
            font-size: 20px;
            grid-row: span 2;
            line-height: 1;
            text-align: center;
        }
        .moon-calendar-event small {
            color: #667085;
            font-size: 10px;
        }
        div[data-testid="stDataFrame"] {
            border: 1px solid #e2e7ef;
            border-radius: 8px;
            overflow: hidden;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )

    selected_date = st.date_input(
        "Select date to test",
        value=datetime.now().date(),
        max_value=datetime.now().date(),
    )
    selected_datetime = datetime.combine(selected_date, time.min)
    day = selected_datetime.strftime("%d")
    month = selected_datetime.strftime("%m")
    year = selected_datetime.strftime("%Y")

    st.title("Astro Timing Dashboard")
    st.markdown(
        f"<div class='app-subtitle'>Mumbai, India · {day}-{month}-{year} · Planetary positions at 09:15 AM</div>",
        unsafe_allow_html=True,
    )

    try:
        df = fetch_planet_data(day, month, year)
        hora_text = fetch_hora_text(day, month, year)
        nifty_920_close, closest_920_level, actual_920_time = get_nifty_close_and_level(selected_datetime, "09:20", "5m")
        prev_close, prev_close_level, prev_close_time = get_previous_daily_close_level(selected_datetime)
        preopen_price, preopen_level, preopen_time = get_today_preopen_level()
    except Exception as exc:
        st.error(f"Could not load dashboard data: {exc}")
        st.stop()

    if df.empty:
        st.error("No planetary data found.")
        st.stop()

    top2 = df.sort_values(by="Degree", ascending=False).head(2)
    result_df = build_hora_results(top2, hora_text)
    change_df = build_planet_change_timing(hora_text)
    direction_df = build_direction_prediction(top2, change_df)
    combination_df = build_planetary_combination_signal(top2, change_df, direction_df)
    trade_filter_reference = prev_close or preopen_price
    trade_filter_reference_name = "Previous Day 3:30 Close" if prev_close else "Today Pre-open"
    trade_filter_df = build_trade_filter_signal(
        direction_df,
        nifty_920_close,
        trade_filter_reference,
        trade_filter_reference_name,
    )
    bayer_df, bayer_change_date = build_bayer_change_signal(df)
    strong_trade_df = build_strong_trade_signal(trade_filter_df, bayer_df, bayer_change_date)
    market_cycle_df = build_market_cycle_signal(df)
    final_strong_trade_df = build_final_strong_trade_box(
        trade_filter_df,
        bayer_change_date,
        market_cycle_df,
        selected_datetime.strftime("%d-%m-%Y"),
    )
    levels_920_df = build_named_level_output(df, closest_920_level, "NIFTY 09:20")
    prev_close_df = build_named_level_output(df, prev_close_level, f"Prev Day 3:30 {prev_close_time}")
    preopen_df = build_named_level_output(df, preopen_level, f"Today Pre-open {preopen_time}")
    moon_details = get_moon_phase_details(selected_date, df)
    lunar_turning_points = build_lunar_turning_points(selected_date)

    astro_tab, moon_tab, pine_tab = st.tabs(
        ["Astro Dashboard", "Moon Phase", "TradingView Script"]
    )
    render_moon_phase_tab(moon_tab, selected_date, moon_details, lunar_turning_points)

    astro_tab.subheader("1. 2 Highest Degree Planets")
    render_top_planet_cards(top2, astro_tab)

    astro_tab.subheader("2. 2 Highest Degree Planet Timing")
    if result_df.empty:
        astro_tab.warning("Hora timings were not found for the top 2 planets.")
    else:
        astro_tab.dataframe(with_planet_graphics(result_df), width="stretch", hide_index=True)

    astro_tab.subheader("3. Planet Change Timing")
    if change_df.empty:
        astro_tab.warning("Planet change timings were not found for 9:15 AM to 3:30 PM.")
    else:
        visible_change_df = change_df[
            [
                "Planet",
                "Market Nature",
                "Usual Meaning",
                "Start Time",
                "End Time",
                "Alert Time",
                "Change Time",
            ]
        ]
        astro_tab.dataframe(with_planet_graphics(visible_change_df), width="stretch", hide_index=True)

    astro_tab.subheader("4. 9:20 AM Astro Levels")
    astro_tab.markdown(f"**NIFTY 09:20 Close:** {round(nifty_920_close, 2) if nifty_920_close else '-'}")
    if levels_920_df.empty or not closest_920_level:
        astro_tab.warning("9:20 planetary level was not found.")
    else:
        astro_tab.dataframe(with_planet_graphics(levels_920_df), width="stretch", hide_index=True)

    astro_tab.subheader("5. Manual Astro Level")
    manual_level = astro_tab.number_input(
        "Manual level",
        min_value=0.0,
        value=float(closest_920_level or preopen_level or 0),
        step=1.0,
    )
    manual_closest_level = closest_360_level(manual_level)
    astro_tab.markdown(f"**Manual closest 360 level:** {manual_closest_level}")
    manual_df = build_named_level_output(df, manual_closest_level, "Manual")
    astro_tab.dataframe(with_planet_graphics(manual_df), width="stretch", hide_index=True)

    with astro_tab.expander("Reference Levels"):
        st.markdown(f"**Previous Day 3:30 Close ({prev_close_time or '-'}):** {round(prev_close, 2) if prev_close else '-'}")
        if prev_close_df.empty or not prev_close_level:
            st.warning("Previous day 3:30 PM level was not found.")
        else:
            st.dataframe(with_planet_graphics(prev_close_df), width="stretch", hide_index=True)

        st.markdown(f"**Today Pre-open ({preopen_time or '-'}):** {round(preopen_price, 2) if preopen_price else '-'}")
        if preopen_df.empty or not preopen_level:
            st.warning("Today pre-open level was not found.")
        else:
            st.dataframe(with_planet_graphics(preopen_df), width="stretch", hide_index=True)

    with astro_tab.expander("Signal Details"):
        st.subheader("High Probability Trade Filter")
        if trade_filter_df.empty:
            st.warning("Trade filter could not be calculated.")
        else:
            st.dataframe(trade_filter_df, width="stretch", hide_index=True)

        st.subheader("Bayer Strong Trade Filter")
        if strong_trade_df.empty:
            st.warning("Bayer strong trade signal could not be calculated.")
        else:
            st.dataframe(strong_trade_df, width="stretch", hide_index=True)

        st.subheader("Bayer Change Date")
        if bayer_df.empty:
            st.info("Bayer Change Date: FALSE. No Mercury/Venus/Mars/Saturn critical degree match today.")
        else:
            st.dataframe(with_planet_graphics(bayer_df), width="stretch", hide_index=True)

        st.subheader("Planetary Combination Signal")
        if combination_df.empty:
            st.warning("Planetary combination signal could not be calculated.")
        else:
            st.dataframe(combination_df, width="stretch", hide_index=True)

        st.subheader("Planet Change Timing")
        if change_df.empty:
            st.warning("Planet change timings were not found for 9:15 AM to 3:30 PM.")
        else:
            visible_change_df = change_df[
                [
                    "Planet",
                    "Market Nature",
                    "Usual Meaning",
                    "Start Time",
                    "End Time",
                    "Alert Time",
                    "Change Time",
                ]
            ]
            st.dataframe(with_planet_graphics(visible_change_df), width="stretch", hide_index=True)

    with astro_tab.expander("Backtest"):
        st.caption("Tests the raw prediction and filtered trade rule against NIFTY daily open-to-close direction.")
        backtest_cols = st.columns(3)

        with backtest_cols[0]:
            backtest_start = st.date_input(
                "Backtest start",
                value=datetime.now().date() - timedelta(days=365),
                max_value=datetime.now().date(),
            )

        with backtest_cols[1]:
            backtest_end = st.date_input(
                "Backtest end",
                value=datetime.now().date(),
                max_value=datetime.now().date(),
            )

        with backtest_cols[2]:
            sideways_threshold_pct = st.number_input(
                "Sideways band %",
                min_value=0.0,
                max_value=2.0,
                value=0.25,
                step=0.05,
            )

        if st.button("Run 1 Year Backtest"):
            if backtest_start >= backtest_end:
                st.error("Backtest start date must be before end date.")
            else:
                progress_bar = st.progress(0)
                backtest_df = run_direction_backtest(
                    backtest_start,
                    backtest_end,
                    sideways_threshold_pct,
                    progress_bar,
                )
                progress_bar.empty()

                if backtest_df.empty:
                    st.warning("No NIFTY backtest data was found.")
                else:
                    scored_df = backtest_df[backtest_df["Result"].isin(["Match", "Miss"])]
                    total = len(scored_df)
                    matches = int((scored_df["Result"] == "Match").sum()) if total else 0
                    accuracy = (matches / total) * 100 if total else 0

                    metric_cols = st.columns(3)
                    metric_cols[0].metric("Tested Days", total)
                    metric_cols[1].metric("Matches", matches)
                    metric_cols[2].metric("Accuracy", f"{accuracy:.2f}%")

                    if "Strong Filtered Result" in backtest_df.columns:
                        strong_df = backtest_df[backtest_df["Strong Filtered Result"].isin(["Match", "Miss"])]
                        strong_total = len(strong_df)
                        strong_matches = int((strong_df["Strong Filtered Result"] == "Match").sum()) if strong_total else 0
                        strong_accuracy = (strong_matches / strong_total) * 100 if strong_total else 0

                        strong_cols = st.columns(3)
                        strong_cols[0].metric("Strong Trade Days", strong_total)
                        strong_cols[1].metric("Strong Matches", strong_matches)
                        strong_cols[2].metric("Strong Accuracy", f"{strong_accuracy:.2f}%")

                    st.dataframe(backtest_df, width="stretch", hide_index=True)
                    st.download_button(
                        "Download backtest CSV",
                        data=backtest_df.to_csv(index=False).encode("utf-8"),
                        file_name="nifty_astro_direction_backtest.csv",
                        mime="text/csv",
                    )

    pine_script = build_pine_script(df, result_df, change_df)
    pine_tab.subheader("TradingView Pine Script")
    pine_tab.caption(
        "Copy this Astro Levels indicator into TradingView. It uses the selected date's Deg. Absolute values and top-planet alert timings."
    )
    pine_tab.code(pine_script, language="pine")
    pine_tab.download_button(
        "Download Pine Script",
        data=pine_script,
        file_name="astro_levels.pine",
        mime="text/plain",
    )



if __name__ == "__main__":
    main()




