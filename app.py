import streamlit as st
import requests
import plotly.graph_objects as go
import pandas as pd
from difflib import SequenceMatcher

# ==========================================
# APP-KONFIGURATION & DAUERHAFTER SPEICHER
# ==========================================
st.set_page_config(page_title="Overlyzer x Marnitz Pro", page_icon="🔥", layout="centered")
st.title("🔥 Overlyzer x Marnitz Pro")
st.caption("Delta-Momentum (Letzte Minuten), Spielstand-Filter & Langzeit-Tracker")

if "spiel_historie" not in st.session_state:
    st.session_state.spiel_historie = {}

if "letzte_rohdaten" not in st.session_state:
    st.session_state.letzte_rohdaten = {}

if "alarm_log" not in st.session_state:
    st.session_state.alarm_log = {}

# ==========================================
# 1. PROFI-EINSTELLUNGEN
# ==========================================
with st.expander("⚙️ API-Keys, Profi-Filter & Bankroll", expanded=True):
    col_k1, col_k2 = st.columns(2)
    football_key = col_k1.text_input("API-Football Key", value=st.secrets.get("FOOTBALL_API_KEY", ""), type="password")
    odds_key = col_k2.text_input("The Odds API Key", value=st.secrets.get("ODDS_API_KEY", ""), type="password")

    col_s1, col_s2, col_s3 = st.columns(3)
    alarm_schwelle = col_s1.slider("Tor-Alarm-Linie (%)", min_value=40, max_value=95, value=65)
    bankroll = col_s2.number_input("Bankroll (€)", min_value=10.0, value=1000.0, step=50.0)
    min_ev = col_s3.number_input("Min. Value (EV)", min_value=1.00, max_value=1.15, value=1.02, step=0.01)

    col_f1, col_f2 = st.columns(2)
    nur_schlussphase = col_f1.checkbox("⏱ Nur 60.–83. Minute (Beste Tor-Phase)", value=True)
    nur_knapp = col_f2.checkbox("⚖️ Nur knappe Spiele (Max. 1 Tor Diff.)", value=True)

    meine_buchmacher = st.multiselect(
        "Deine Buchmacher:",
        options=["Tipico", "Bet365", "Bwin", "Interwetten", "Betway", "Unibet"],
        default=["Tipico", "Bet365", "Bwin", "Interwetten"]
    )
    steuerfreie_anbieter = st.multiselect(
        "Steuerfreie Anbieter:",
        options=["Tipico", "Bet365", "Bwin"],
        default=["Tipico"]
    )

# ==========================================
# 2. DELTA-MOMENTUM & API-FUNKTIONEN
# ==========================================
def berechne_delta_druck(fid, stats_liste, minute):
    if not minute or minute <= 0:
        return 0, 0

    aktuelle_roh = [0, 0]
    for idx in range(min(2, len(stats_liste))):
        s_dict = {item["type"]: (item["value"] or 0) for item in stats_liste[idx].get("statistics", [])}
        sot = int(s_dict.get("Shots on Goal", 0))
        soff = int(s_dict.get("Shots off Goal", 0))
        corners = int(s_dict.get("Corner Kicks", 0))
        attacks = int(s_dict.get("Dangerous Attacks", 0))
        aktuelle_roh[idx] = (sot * 14) + (soff * 5) + (corners * 6) + (attacks * 0.8)

    basis_h = min(98, int((aktuelle_roh[0] / max(15, minute)) * 26))
    basis_g = min(98, int((aktuelle_roh[1] / max(15, minute)) * 26))

    if fid in st.session_state.letzte_rohdaten:
        vorher_min, vorher_h, vorher_g = st.session_state.letzte_rohdaten[fid]
        vergangene_min = max(1, minute - vorher_min)
        if minute > vorher_min:
            delta_h = ((aktuelle_roh[0] - vorher_h) / vergangene_min) * 18
            delta_g = ((aktuelle_roh[1] - vorher_g) / vergangene_min) * 18
            basis_h = min(98, int(basis_h * 0.4 + delta_h * 0.6))
            basis_g = min(98, int(basis_g * 0.4 + delta_g * 0.6))

    st.session_state.letzte_rohdaten[fid] = (minute, aktuelle_roh[0], aktuelle_roh[1])
    return basis_h, basis_g

def hole_live_spiele(api_key):
    url = "https://api-sports.io"
    headers = {"x-apisports-key": api_key}
    resp = requests.get(url, headers=headers, params={"live": "all"})
    return resp.json().get("response", []) if resp.status_code == 200 else []

def hole_spiel_details(fixture_id, api_key):
    headers = {"x-apisports-key": api_key}
    stats = requests.get("https://api-sports.io", headers=headers, params={"fixture": fixture_id}).json().get("response", [])
    events = requests.get("https://api-sports.io", headers=headers, params={"fixture": fixture_id}).json().get("response", [])
    return stats, events

def pruefe_pinnacle_tor_value(heim, gast, naechste_linie, odds_api_key):
    if not odds_api_key:
        return None
    url = "https://the-odds-api.com"
    params = {"apiKey": odds_api_key, "regions": "eu,uk", "markets": "totals", "oddsFormat": "decimal"}
    resp = requests.get(url, params=params)
    if resp.status_code != 200:
        return None

    bestes_match = None
    best_score = 0.0
    for s in resp.json():
        sc = (SequenceMatcher(None, heim.lower(), s["home_team"].lower()).ratio() +
              SequenceMatcher(None, gast.lower(), s["away_team"].lower()).ratio()) / 2
        if sc > best_score and sc > 0.55:
            best_score = sc
            bestes_match = s

    if not bestes_match:
        return None

    pinnacle_linie = {}
    beste_quote = 0.0
    bester_bookie = None
    ist_steuerfrei = False

    for bookie in bestes_match["bookmakers"]:
        b_title = bookie["title"]
        is_pin = (bookie["key"] == "pinnacle")
        if not is_pin and meine_buchmacher:
            if not any(m.lower() in b_title.lower() for m in meine_buchmacher):
                continue

        for m in bookie["markets"]:
            if m["key"] == "totals":
                for o in m["outcomes"]:
                    if o.get("point") == naechste_linie:
                        seite = o["name"]
                        if is_pin:
                            pinnacle_linie[seite] = o["price"]
                        elif seite == "Over":
                            sf = any(s.lower() in b_title.lower() for s in steuerfreie_anbieter)
                            eff = o["price"] if sf else o["price"] * (1 - 0.053)
                            aktuell_best_eff = beste_quote if ist_steuerfrei else beste_quote * (1 - 0.053)
                            if eff > aktuell_best_eff:
                                beste_quote = o["price"]
                                bester_bookie = b_title
                                ist_steuerfrei = sf

    if "Over" not in pinnacle_linie or "Under" not in pinnacle_linie or not bester_bookie:
        return None

    summe = (1 / pinnacle_linie["Over"]) + (1 / pinnacle_linie["Under"])
    faire_p = (1 / pinnacle_linie["Over"]) / summe
    eff_q = beste_quote if ist_steuerfrei else beste_quote * (1 - 0.053)
    ev = faire_p * eff_q

    return {
        "bookie": bester_bookie,
        "quote": beste_quote,
        "eff_quote": round(eff_q, 2),
        "steuerfrei": ist_steuerfrei,
        "faire_quote": round(1 / faire_p, 2),
        "ev": round(ev, 3)
    }

# ==========================================
# 3. LIVE-SPIELE LADEN & FILTER ANWENDEN
# ==========================================
if st.button("🔄 Live-Spiele & Delta-Druck aktualisieren", use_container_width=True, type="primary"):
    if not football_key:
        st.error("Bitte trage oben deinen API-Football Key ein!")
    else:
        with st.spinner("Lade Live-Spiele & aktualisiere Alarm-Auswertung..."):
            live_daten = hole_live_spiele(football_key)
            st.session_state.live_liste = live_daten
            
            laufende_ids = {s["fixture"]["id"]: s for s in live_daten}
            for fid_log, eintrag in st.session_state.alarm_log.items():
                if eintrag["Status"] == "⏳ Läuft":
                    if fid_log in laufende_ids:
                        s_akt = laufende_ids[fid_log]
                        akt_tore = (s_akt["goals"]["home"] or 0) + (s_akt["goals"]["away"] or 0)
                        eintrag["Aktuell"] = f"{s_akt['goals']['home'] or 0}:{s_akt['goals']['away'] or 0} ({s_akt['fixture']['status']['elapsed']}')"
                        if akt_tore > eintrag["Tore_bei_Alarm"]:
                            eintrag["Status"] = "✅ TOR GEFALLEN"
                    else:
                        fin_resp = requests.get(
                            "https://api-sports.io",
                            headers={"x-apisports-key": football_key},
                            params={"id": fid_log}
                        ).json().get("response", [])
                        if fin_resp:
                            end_tore = (fin_resp[0]["goals"]["home"] or 0) + (fin_resp[0]["goals"]["away"] or 0)
                            eintrag["Aktuell"] = f"{fin_resp[0]['goals']['home'] or 0}:{fin_resp[0]['goals']['away'] or 0} (Ende)"
                            eintrag["Status"] = "✅ TOR GEFALLEN" if end_tore > eintrag["Tore_bei_Alarm"] else "❌ KEIN TOR"

# ==========================================
# 4. OVERLYZER-CHART FÜR AUSGEWÄHLTES SPIEL
# ==========================================
if "live_liste" in st.session_state and st.session_state.live_liste:
    gefilterte_spiele = []
    for s in st.session_state.live_liste:
        m = s["fixture"]["status"]["elapsed"] or 0
        th = s["goals"]["home"] or 0
        tg = s["goals"]["away"] or 0
        if nur_schlussphase and not (60 <= m <= 83):
            continue
        if nur_knapp and abs(th - tg) > 1:
            continue
        gefilterte_spiele.append(s)

    if not gefilterte_spiele:
        st.info("Aktuell passt kein laufendes Spiel zu deinen Filterregeln (60.–83. Min & knapper Spielstand). Deaktiviere oben bei Bedarf einen Filter.")
    else:
        spiele_map = {
            f"[{s['league']['country']}] {s['teams']['home']['name']} {s['goals']['home'] or 0}:{s['goals']['away'] or 0} {s['teams']['away']['name']} ({s['fixture']['status']['elapsed']}')": s
            for s in gefilterte_spiele
        }
        
        auswahl = st.selectbox(f"Gefilterte Top-Spiele ({len(spiele_map)}):", list(spiele_map.keys()))
        spiel = spiele_map[auswahl]
        
