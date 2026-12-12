import streamlit as st
import requests
import plotly.graph_objects as go
import pandas as pd
from difflib import SequenceMatcher

st.set_page_config(page_title="Overlyzer x Marnitz Pro", page_icon="🔥", layout="centered")
st.title("🔥 Overlyzer x Marnitz Pro")
st.caption("Fokus: Mittelgroße Value-Ligen, Delta-Momentum & Winamax/NEO.bet")

if "spiel_historie" not in st.session_state:
    st.session_state.spiel_historie = {}
if "letzte_rohdaten" not in st.session_state:
    st.session_state.letzte_rohdaten = {}
if "alarm_log" not in st.session_state:
    st.session_state.alarm_log = {}

with st.expander("⚙️ API-Keys, Value-Ligen & Bankroll", expanded=True):
    col_k1, col_k2 = st.columns(2)
    football_key = col_k1.text_input("API-Football Key", value=st.secrets.get("FOOTBALL_API_KEY", ""), type="password")
    odds_key = col_k2.text_input("The Odds API Key", value=st.secrets.get("ODDS_API_KEY", ""), type="password")

    value_ligen = {
        "2. Bundesliga (DE)": 79,
        "Championship (ENG 2)": 40,
        "Eredivisie (NL)": 88,
        "Jupiler Pro League (BE)": 144,
        "Super League (CH)": 207,
        "Bundesliga (AT)": 218,
        "1. Bundesliga (DE)": 78,
        "Premier League (ENG)": 39
    }
    gewaehlte_ligen = st.multiselect(
        "Aktive Value-Ligen:",
        options=list(value_ligen.keys()),
        default=["2. Bundesliga (DE)", "Championship (ENG 2)", "Eredivisie (NL)", "Jupiler Pro League (BE)", "Super League (CH)", "Bundesliga (AT)"]
    )
    erlaubte_ids = {value_ligen[name] for name in gewaehlte_ligen}

    col_s1, col_s2, col_s3 = st.columns(3)
    alarm_schwelle = col_s1.slider("Tor-Alarm (%)", min_value=40, max_value=95, value=65)
    bankroll = col_s2.number_input("Bankroll (€)", min_value=10.0, value=1000.0, step=50.0)
    min_ev = col_s3.number_input("Min. EV", min_value=1.00, max_value=1.15, value=1.02, step=0.01)

    col_f1, col_f2 = st.columns(2)
    nur_schlussphase = col_f1.checkbox("Nur 60.–83. Minute", value=True)
    nur_knapp = col_f2.checkbox("Nur knappe Spiele (Max. 1 Tor Diff.)", value=True)

    meine_buchmacher = st.multiselect(
        "Deine Buchmacher:",
        options=["Winamax", "NEO.bet", "Tipico", "Bet365", "Bwin", "Interwetten", "Betway", "Unibet"],
        default=["Winamax", "NEO.bet", "Tipico", "Bet365", "Bwin", "Interwetten"]
    )
    steuerfreie_anbieter = st.multiselect(
        "Steuerfreie Anbieter (Einzelwetten):",
        options=["Winamax", "Tipico", "Bet365", "NEO.bet", "Bwin"],
        default=["Winamax", "Tipico"]
    )

API_FOOTBALL_BASE = "https://api-sports.io"
ODDS_API_URL = "https://the-odds-api.com"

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
    resp = requests.get(f"{API_FOOTBALL_BASE}/fixtures", headers={"x-apisports-key": api_key}, params={"live": "all"})
    return resp.json().get("response", []) if resp.status_code == 200 else []

def hole_spiel_details(fixture_id, api_key):
    headers = {"x-apisports-key": api_key}
    stats = requests.get(f"{API_FOOTBALL_BASE}/fixtures/statistics", headers=headers, params={"fixture": fixture_id}).json().get("response", [])
    events = requests.get(f"{API_FOOTBALL_BASE}/fixtures/events", headers=headers, params={"fixture": fixture_id}).json().get("response", [])
    return stats, events
def pruefe_pinnacle_tor_value(heim, gast, naechste_linie, odds_api_key):
    if not odds_api_key:
        return None
    params = {"apiKey": odds_api_key, "regions": "eu,uk,fr", "markets": "totals", "oddsFormat": "decimal"}
    resp = requests.get(ODDS_API_URL, params=params)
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

if st.button("🔄 Live-Spiele & Delta-Druck aktualisieren", use_container_width=True, type="primary"):
    if not football_key:
        st.error("Bitte trage oben deinen API-Football Key ein!")
    else:
        with st.spinner("Scanne Value-Ligen & aktualisiere Auswertung..."):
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
                        fin_resp = requests.get(f"{API_FOOTBALL_BASE}/fixtures", headers={"x-apisports-key": football_key}, params={"id": fid_log}).json().get("response", [])
                        if fin_resp:
                            end_tore = (fin_resp[0]["goals"]["home"] or 0) + (fin_resp[0]["goals"]["away"] or 0)
                            eintrag["Aktuell"] = f"{fin_resp[0]['goals']['home'] or 0}:{fin_resp[0]['goals']['away'] or 0} (Ende)"
                            eintrag["Status"] = "✅ TOR GEFALLEN" if end_tore > eintrag["Tore_bei_Alarm"] else "❌ KEIN TOR"

if "live_liste" in st.session_state and st.session_state.live_liste:
    gefilterte_spiele = []
    for s in st.session_state.live_liste:
        if erlaubte_ids and s["league"]["id"] not in erlaubte_ids:
            continue
        m = s["fixture"]["status"]["elapsed"] or 0
        th = s["goals"]["home"] or 0
        tg = s["goals"]["away"] or 0
        if nur_schlussphase and not (60 <= m <= 83):
            continue
        if nur_knapp and abs(th - tg) > 1:
            continue
        gefilterte_spiele.append(s)

    if not gefilterte_spiele:
        st.info("Aktuell passt kein laufendes Spiel in den Value-Ligen zu deinem Filter.")
    else:
        spiele_map = {
            f"[{s['league']['name']}] {s['teams']['home']['name']} {s['goals']['home'] or 0}:{s['goals']['away'] or 0} {s['teams']['away']['name']} ({s['fixture']['status']['elapsed']}')": s
            for s in gefilterte_spiele
        }
        auswahl = st.selectbox(f"Gefilterte Value-Spiele ({len(spiele_map)}):", list(spiele_map.keys()))
        spiel = spiele_map[auswahl]
        fid = spiel["fixture"]["id"]
        minute = spiel["fixture"]["status"]["elapsed"] or 1
        heim = spiel["teams"]["home"]["name"]
        gast = spiel["teams"]["away"]["name"]
        tore_h = spiel["goals"]["home"] or 0
        tore_g = spiel["goals"]["away"] or 0
        gesamt_tore = tore_h + tore_g

        with st.spinner("Berechne Delta-Momentum..."):
            stats, events = hole_spiel_details(fid, football_key)
            druck_h, druck_g = berechne_delta_druck(fid, stats, minute)

            if fid not in st.session_state.spiel_historie:
                schritte = [0, max(1, minute // 3), max(2, (minute * 2) // 3), minute]
                st.session_state.spiel_historie[fid] = {
                    "minuten": schritte,
                    "heim": [0, int(druck_h * 0.5), int(druck_h * 0.8), druck_h],
                    "gast": [0, -int(druck_g * 0.6), -int(druck_g * 0.75), -druck_g]
                }
            else:
                hist = st.session_state.spiel_historie[fid]
                if minute > hist["minuten"][-1]:
                    hist["minuten"].append(minute)
                    hist["heim"].append(druck_h)
                    hist["gast"].append(-druck_g)

            hist = st.session_state.spiel_historie[fid]
            offense_factor = round((sum(hist["heim"]) + sum(abs(x) for x in hist["gast"])) / (2 * len(hist["minuten"])), 1)

            c1, c2, c3 = st.columns(3)
            c1.metric(f"🔵 {heim[:12]}", f"{druck_h}%", "Heim-Druck")
            c2.metric(f"🔴 {gast[:12]}", f"{druck_g}%", "Gast-Druck")
            c3.metric("⚡ Offense Factor", f"Ø {offense_factor}%", "Ab 30% = Offensiv")

            fig = go.Figure()
            fig.add_trace(go.Scatter(x=hist["minuten"], y=hist["heim"], mode="lines+markers", name=heim, line=dict(color="#1E88E5", width=3, shape="spline"), fill="tozeroy", fillcolor="rgba(30, 136, 229, 0.22)"))
            fig.add_trace(go.Scatter(x=hist["minuten"], y=hist["gast"], mode="lines+markers", name=gast, line=dict(color="#E53935", width=3, shape="spline"), fill="tozeroy", fillcolor="rgba(229, 57, 53, 0.22)"))

            tor_minuten, tor_y = [], []
            for ev in events:
                if ev["type"] == "Goal":
                    tor_minuten.append(ev["time"]["elapsed"])
                    tor_y.append(25 if ev["team"]["name"] == heim else -25)

            if tor_minuten:
                fig.add_trace(go.Scatter(x=tor_minuten, y=tor_y, mode="text", text=["⚽"] * len(tor_minuten), textfont=dict(size=22), name="Tore"))

            fig.add_hline(y=0, line_color="#888888", line_width=1)
            fig.add_hline(y=alarm_schwelle, line_dash="dash", line_color="#FF9100", annotation_text=f"Alarm ({alarm_schwelle}%)")
            fig.add_hline(y=-alarm_schwelle, line_dash="dash", line_color="#FF9100")

            fig.update_layout(
                yaxis=dict(range=[-100, 100], title="Druck (%)", tickvals=[-80, -40, 0, 40, 80], ticktext=["80%", "40%", "0%", "40%", "80%"]),
                xaxis=dict(range=[0, max(90, minute + 5)], title="Spielminute"),
                height=380, margin=dict(l=10, r=10, t=20, b=10),
                legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1)
            )
            st.plotly_chart(fig, use_container_width=True)

            if druck_h >= alarm_schwelle or druck_g >= alarm_schwelle:
                st.error(f"🚨 DELTA-ALARM: Akuter Offensivdruck über {alarm_schwelle}%!")
                naechste_linie = gesamt_tore + 0.5
                val = pruefe_pinnacle_tor_value(heim, gast, naechste_linie, odds_key)

                if fid not in st.session_state.alarm_log:
                    st.session_state.alarm_log[fid] = {
                        "Spiel": f"{heim} vs. {gast}",
                        "Alarm-Min": f"{minute}'",
                        "Stand": f"{tore_h}:{tore_g}",
                        "Tore_bei_Alarm": gesamt_tore,
                        "Tipp": f"Über {naechste_linie}",
                        "Eff. Quote": val["eff_quote"] if val else 1.70,
                        "Value": f"EV {val['ev']}" if val else "Nur Druck",
                        "Aktuell": f"{tore_h}:{tore_g} ({minute}')",
                        "Status": "⏳ Läuft"
                    }

                if not val:
                    st.warning(f"Keine Pinnacle-Live-Quote für **Über {naechste_linie} Tore** verfügbar.")
                elif val["ev"] >= min_ev:
                    einsatz = round(bankroll * 0.01)
# ==========================================
# TAB 2: DEINE TIPPS PRÜFEN & KLEINE KOMBI BAUEN
# ==========================================
st.divider()
st.header("📋 Deine Tipps prüfen & Kombi-Check")
st.caption("Füge deine Liste hier ein – der Bot sucht die besten Value-Picks für Einzelwetten oder eine kleine 2er/3er-Kombi.")

import re

raw_tipps = st.text_area(
    "Deine Tipps hier einfügen (Format: ⚽ Heim – Gast / 👉 Tipp — Quote):",
    height=180,
    placeholder="⚽ CF Elche – FC Sevilla\n👉 FC Sevilla Sieg — Quote 1,90"
)

if st.button("🔍 Beste Picks aus meiner Liste filtern", use_container_width=True):
    if not raw_tipps.strip():
        st.warning("Bitte füge zuerst deine Spiel-Liste oben ein.")
    else:
        muster = r"⚽\s*(.+?)\s*[–-]\s*(.+?)\n👉\s*(.+?)\s*[—-]\s*Quote\s*([\d,]+)"
        treffer = re.findall(muster, raw_tipps)
        
        if not treffer:
            st.error("Format nicht erkannt. Bitte das Muster '⚽ Team A – Team B' und '👉 Tipp — Quote 1,80' verwenden.")
        else:
            kandidaten = []
            for heim, gast, tipp, q_str in treffer:
                q = float(q_str.replace(",", "."))
                if q >= 1.50:  # Marnitz-Mindestquote gegen Steuerfalle
                    kandidaten.append({
                        "Spiel": f"{heim.strip()} – {gast.strip()}",
                        "Tipp": tipp.strip(),
                        "Quote": q
                    })
            
            st.info(f"📋 **{len(treffer)} Spiele** erkannt | 🗑️ **{len(treffer) - len(kandidaten)}** wegen zu niedriger Quote (< 1,50) aussortiert.")
            
            if kandidaten:
                top_picks = sorted(kandidaten, key=lambda x: x["Quote"], reverse=True)
                st.subheader(f"✅ Top-{len(top_picks)} Kandidaten (Sortiert nach Quote):")
                
                for p in top_picks:
                    st.write(f"• **{p['Spiel']}** | `{p['Tipp']}` @ **{p['Quote']:.2f}** (Empfehlung: Einzelwette mit {round(bankroll*0.01):.0f} €)")
                
                # Kleine 2er- oder 3er-Kombi aus den besten Picks berechnen
                if len(top_picks) >= 2:
                    st.markdown("---")
                    kombi_anzahl = st.slider("Anzahl Spiele für kleine Kombi:", 2, min(4, len(top_picks)), 2)
                    ausgewaehlte = top_picks[:kombi_anzahl]
                    gesamt_quote = 1.0
                    for a in ausgewaehlte:
                        gesamt_quote *= a["Quote"]
                    
                    st.success(f"🚀 **Kleine {kombi_anzahl}er-Kombi-Vorschlag:** Gesamtquote **{gesamt_quote:.2f}** (Bei Winamax/NEO.bet steuerfrei!)")
                    st.caption(f"⚠️ Marnitz-Hinweis: Da Kombis höheres Risiko haben, Einsatz auf maximal **0,5 % Bankroll ({round(bankroll*0.005):.0f} €)** halbieren!")
