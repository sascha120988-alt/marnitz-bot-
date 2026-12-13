import streamlit as st
import requests
import plotly.graph_objects as go
import pandas as pd
import re
from difflib import SequenceMatcher

st.set_page_config(page_title="Overlyzer x Marnitz Pro", page_icon="🔥", layout="centered")
st.title("🔥 Overlyzer x Marnitz Pro")
st.caption("Auto-Live-Radar (60s), Pinnacle-Value-Check & Tipps-Kombi-Filter")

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

API_FOOTBALL_BASE = "https://v3.football." + "api-sports.io"
ODDS_API_URL = "https://api." + "the-odds-api.com" + "/v4/sports/soccer/odds/"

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

col_b1, col_b2 = st.columns([2, 1])
col_b1.button("🔄 Sofort aktualisieren", use_container_width=True, type="primary")
auto_live = col_b2.toggle("⏱ Auto (60s)", value=True)
intervall = 60 if auto_live else None

@st.fragment(run_every=intervall)
def live_radar_bereich():
    if not football_key:
        st.warning("Bitte trage oben deinen API-Football Key ein!")
        return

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

    gefilterte_spiele = []
    for s in live_daten:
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
        st.info("Aktuell läuft kein Spiel in den gewählten Value-Ligen, das zu deinem Filter passt.")
        return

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
            st.success(f"✅ **MARNITZ-FREIGABE:** Spiele **Über {naechste_linie}** bei **{val['bookie']}** @ **{val['quote']:.2f}** (Fair: {val['faire_quote']:.2f} | EV: {val['ev']}) -> Einsatz: **{einsatz:.2f} €**")
        else:
            st.info(f"❌ **Kein Value:** Beste Quote bei {val['bookie']} ({val['quote']:.2f}) unter fairem Wert ({val['faire_quote']:.2f}).")

live_radar_bereich()
st.divider()
st.subheader("📈 Langzeit-Statistik & Trefferquote")

upload_csv = st.file_uploader("📂 Vorheriges Logbuch hochladen:", type=["csv"])
if upload_csv is not None and not st.session_state.alarm_log:
    alte_df = pd.read_csv(upload_csv)
    for idx, r in alte_df.iterrows():
        st.session_state.alarm_log[f"alt_{idx}"] = r.to_dict()
    st.success("Alte Statistik geladen!")

if not st.session_state.alarm_log:
    st.caption("Noch keine Alarme erfasst.")
else:
    df_log = pd.DataFrame(list(st.session_state.alarm_log.values()))
    abgeschlossen = df_log[df_log["Status"] != "⏳ Läuft"]
    treffer = df_log[df_log["Status"] == "✅ TOR GEFALLEN"]

    anzahl_fertig = len(abgeschlossen)
    anzahl_treffer = len(treffer)
    trefferquote = (anzahl_treffer / anzahl_fertig * 100) if anzahl_fertig > 0 else 0.0

    einsatz_pro_wette = round(bankroll * 0.01)
    gewinn_summe = sum((row["Eff. Quote"] - 1) * einsatz_pro_wette for _, row in treffer.iterrows())
    verlust_summe = (anzahl_fertig - anzahl_treffer) * einsatz_pro_wette
    netto_bilanz = gewinn_summe - verlust_summe

    m1, m2, m3 = st.columns(3)
    m1.metric("Treffer / Fertig", f"{anzahl_treffer} / {anzahl_fertig}", f"{len(df_log) - anzahl_fertig} laufen")
    m2.metric("Trefferquote", f"{trefferquote:.1f}%", "Marnitz-Benchmark")
    m3.metric("Netto-Bilanz (1%)", f"{netto_bilanz:+.2f} €")

    anzeige_df = df_log.drop(columns=["Tore_bei_Alarm"], errors="ignore")
    st.dataframe(anzeige_df, use_container_width=True)

    csv_export = df_log.to_csv(index=False).encode("utf-8")
    st.download_button(label="💾 Statistik sichern (CSV)", data=csv_export, file_name="overlyzer_marnitz_langzeit.csv", mime="text/csv", use_container_width=True)

st.divider()
st.header("📋 Deine Tipps prüfen & Kombi-Check")
raw_tipps = st.text_area("Deine Tipps hier einfügen (Format: ⚽ Heim – Gast / 👉 Tipp — Quote):", height=160)

if st.button("🔍 Beste Picks aus meiner Liste filtern", use_container_width=True):
    if not raw_tipps.strip():
        st.warning("Bitte füge zuerst deine Spiel-Liste oben ein.")
    else:
        muster = r"⚽\s*(.+?)\s*[–-]\s*(.+?)\n👉\s*(.+?)\s*[—-]\s*Quote\s*([\d,]+)"
        treffer = re.findall(muster, raw_tipps)
        if not treffer:
            st.error("Format nicht erkannt. Bitte '⚽ Team A – Team B' und '👉 Tipp — Quote 1,80' verwenden.")
        else:
            kandidaten = [{"Spiel": f"{h.strip()} – {g.strip()}", "Tipp": t.strip(), "Quote": float(q.replace(",", "."))} for h, g, t, q in treffer if float(q.replace(",", ".")) >= 1.50]
            st.info(f"📋 **{len(treffer)} Spiele** erkannt | 🗑️ **{len(treffer) - len(kandidaten)}** unter 1,50 aussortiert.")
            if kandidaten:
                top_picks = sorted(kandidaten, key=lambda x: x["Quote"], reverse=True)
                for p in top_picks:
                    st.write(f"• **{p['Spiel']}** | `{p['Tipp']}` @ **{p['Quote']:.2f}** (Einzelwette: {round(bankroll*0.01):.0f} €)")
                if len(top_picks) >= 2:
                    kombi_anzahl = st.slider("Spiele für kleine Kombi:", 2, min(4, len(top_picks)), 2)
                    gesamt_q = 1.0
                    for a in top_picks[:kombi_anzahl]:
                        gesamt_q *= a["Quote"]
                    st.success(f"🚀 **Kleine {kombi_anzahl}er-Kombi:** Gesamtquote **{gesamt_q:.2f}** (Bei Winamax/NEO.bet steuerfrei! Einsatz max. 0,5% = {round(bankroll*0.005):.0f} €)")
