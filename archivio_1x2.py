from datetime import date, timedelta
import os
import pandas as pd
import requests
import streamlit as st

st.set_page_config(
    page_title="Archivio Quote 1X2 → Over",
    page_icon="📊",
    layout="wide",
)

BASE_URL = "https://v3.football.api-sports.io"
BET365_ID = 8
DB_FILE = "archivio_1x2.csv"


def api_get(endpoint: str, api_key: str, params: dict) -> dict:
  headers = {"x-apisports-key": api_key}
  r = requests.get(
      f"{BASE_URL}/{endpoint}", headers=headers, params=params, timeout=25
  )
  if r.status_code != 200:
    st.error(f"Errore API-Football ({r.status_code}): {r.text}")
    return {}
  return r.json()


def load_db() -> pd.DataFrame:
  if os.path.exists(DB_FILE):
    try:
      return pd.read_csv(DB_FILE)
    except Exception:
      pass
  return pd.DataFrame(columns=[
      "date",
      "fixture_id",
      "paese",
      "lega",
      "home",
      "away",
      "ht_h",
      "ht_a",
      "ft_h",
      "ft_a",
      "q1",
      "qx",
      "q2",
  ])


def save_db(df: pd.DataFrame):
  df.to_csv(DB_FILE, index=False)


def parse_1x2(bookmakers: list):
  if not bookmakers:
    return None, None, None
  for bet in bookmakers[0].get("bets", []):
    if bet.get("name") == "Match Winner":
      vals = {
          v["value"]: float(v["odd"])
          for v in bet.get("values", [])
          if v.get("odd")
      }
      q1, qx, q2 = vals.get("Home"), vals.get("Draw"), vals.get("Away")
      if None not in (q1, qx, q2):
        return q1, qx, q2
  return None, None, None


def fetch_day_finished_with_1x2(api_key: str, target_date: str) -> list:
  # 1. Scarica le partite finite del giorno
  fx_data = api_get("fixtures", api_key, {"date": target_date, "status": "FT"})
  fixtures = {}
  for item in fx_data.get("response", []):
    ht_h = item["score"]["halftime"]["home"]
    ht_a = item["score"]["halftime"]["away"]
    ft_h = item["score"]["fulltime"]["home"]
    ft_a = item["score"]["fulltime"]["away"]
    if None in (ht_h, ht_a, ft_h, ft_a):
      continue
    fid = item["fixture"]["id"]
    fixtures[fid] = {
        "date": target_date,
        "fixture_id": fid,
        "paese": item["league"]["country"],
        "lega": item["league"]["name"],
        "home": item["teams"]["home"]["name"],
        "away": item["teams"]["away"]["name"],
        "ht_h": int(ht_h),
        "ht_a": int(ht_a),
        "ft_h": int(ft_h),
        "ft_a": int(ft_a),
    }

  if not fixtures:
    return []

  # 2. Scarica tutte le quote Bet365 del giorno (paginato)
  first = api_get(
      "odds", api_key, {"date": target_date, "bookmaker": BET365_ID, "page": 1}
  )
  all_odds = list(first.get("response", []))
  total_pages = first.get("paging", {}).get("total", 1)
  for p in range(2, total_pages + 1):
    data = api_get(
        "odds",
        api_key,
        {"date": target_date, "bookmaker": BET365_ID, "page": p},
    )
    all_odds.extend(data.get("response", []))

  rows = []
  for item in all_odds:
    fid = item["fixture"]["id"]
    if fid not in fixtures:
      continue
    q1, qx, q2 = parse_1x2(item.get("bookmakers", []))
    if q1 is None:
      continue
    row = dict(fixtures[fid])
    row["q1"] = q1
    row["qx"] = qx
    row["q2"] = q2
    rows.append(row)
  return rows


def main():
  st.title("📊 Archivio Quote 1X2 → Esito Over")
  st.caption(
      "Scarica automaticamente le partite finite (FT) con quote Bet365"
      " nell'intervallo 1-X-2 scelto e calcola la frequenza di Over/Goal."
  )

  df = load_db()

  with st.expander(
      "1️⃣ Scarica & Aggiorna Archivio da API-Football", expanded=True
  ):
    c1, c2, c3 = st.columns(3)
    giorni_indietro = c1.number_input(
        "Quanti giorni passati scaricare",
        min_value=1,
        max_value=7,
        value=3,
        step=1,
    )
    api_key = c2.text_input(
        "API-Football Key",
        value=(
            st.secrets.get("API_FOOTBALL_KEY", "")
            if hasattr(st, "secrets")
            else ""
        ),
        type="password",
    )
    c3.metric("Partite in archivio", len(df))

    b1, b2, b3 = st.columns([2, 1, 1])
    if b1.button(
        "⬇️ Scarica Partite Finite (FT) + Quote Bet365",
        type="primary",
        use_container_width=True,
    ):
      if not api_key:
        st.warning("Inserisci prima la chiave API-Football.")
      else:
        existing_ids = set(df["fixture_id"].astype(int).tolist())
        new_rows = []
        prog = st.progress(0)
        for i in range(1, int(giorni_indietro) + 1):
          d_str = str(date.today() - timedelta(days=i))
          with st.spinner(f"Scarico partite e quote del {d_str}..."):
            day_rows = fetch_day_finished_with_1x2(api_key, d_str)
            for r in day_rows:
              if int(r["fixture_id"]) not in existing_ids:
                new_rows.append(r)
                existing_ids.add(int(r["fixture_id"]))
          prog.progress(i / int(giorni_indietro))

        if new_rows:
          df = pd.concat([df, pd.DataFrame(new_rows)], ignore_index=True)
          save_db(df)
          st.success(
              f"Aggiunte **{len(new_rows)}** nuove partite all'archivio!"
              f" Totale: **{len(df)}**."
          )
        else:
          st.info(
              "Nessuna nuova partita trovata (forse già tutte in archivio)."
          )

    if not df.empty:
      csv_bytes = df.to_csv(index=False).encode("utf-8")
      b2.download_button(
          "💾 Scarica CSV",
          csv_bytes,
          file_name="archivio_1x2.csv",
          mime="text/csv",
          use_container_width=True,
      )
    if b3.button("🗑️ Svuota Archivio", use_container_width=True):
      if os.path.exists(DB_FILE):
        os.remove(DB_FILE)
      st.rerun()

  st.divider()
  st.subheader("2️⃣ Filtra per Quote 1 - X - 2")

  fc1, fc2, fc3 = st.columns(3)
  with fc1:
    use_q1 = st.checkbox("Filtra quota 1", value=True)
    q1_min = st.number_input("1 Min", value=2.00, step=0.05)
    q1_max = st.number_input("1 Max", value=2.25, step=0.05)
  with fc2:
    use_qx = st.checkbox("Filtra quota X", value=True)
    qx_min = st.number_input("X Min", value=3.10, step=0.05)
    qx_max = st.number_input("X Max", value=3.40, step=0.05)
  with fc3:
    use_q2 = st.checkbox("Filtra quota 2", value=True)
    q2_min = st.number_input("2 Min", value=3.10, step=0.05)
    q2_max = st.number_input("2 Max", value=3.60, step=0.05)

  if df.empty:
    st.info(
        "L'archivio è ancora vuoto. Premi **Scarica Partite Finite** qui sopra"
        " per popolarlo."
    )
    return

  filtered = df.copy()
  if use_q1:
    filtered = filtered[(filtered["q1"] >= q1_min) & (filtered["q1"] <= q1_max)]
  if use_qx:
    filtered = filtered[(filtered["qx"] >= qx_min) & (filtered["qx"] <= qx_max)]
  if use_q2:
    filtered = filtered[(filtered["q2"] >= q2_min) & (filtered["q2"] <= q2_max)]

  n = len(filtered)
  if n == 0:
    st.warning("Nessuna partita nell'archivio rientra in queste fasce di quota.")
    return

  filtered["tot_ft"] = filtered["ft_h"] + filtered["ft_a"]
  filtered["tot_ht"] = filtered["ht_h"] + filtered["ht_a"]
  filtered["btts"] = (filtered["ft_h"] > 0) & (filtered["ft_a"] > 0)

  o15 = (filtered["tot_ft"] >= 2).sum()
  o25 = (filtered["tot_ft"] >= 3).sum()
  u25 = (filtered["tot_ft"] <= 2).sum()
  o35 = (filtered["tot_ft"] >= 4).sum()
  gg = filtered["btts"].sum()
  o05_ht = (filtered["tot_ht"] >= 1).sum()

  st.markdown(f"### Risultati su **{n}** partite trovate")
  m1, m2, m3, m4, m5, m6 = st.columns(6)
  m1.metric("Over 1.5", f"{o15/n*100:.1f}%", f"{o15}/{n}")
  m2.metric("Over 2.5", f"{o25/n*100:.1f}%", f"{o25}/{n}")
  m3.metric("Under 2.5", f"{u25/n*100:.1f}%", f"{u25}/{n}")
  m4.metric("Over 3.5", f"{o35/n*100:.1f}%", f"{o35}/{n}")
  m5.metric("Goal (BTTS)", f"{gg/n*100:.1f}%", f"{gg}/{n}")
  m6.metric("Over 0.5 HT", f"{o05_ht/n*100:.1f}%", f"{o05_ht}/{n}")

  view = filtered[
      ["date", "paese", "lega", "home", "away", "q1", "qx", "q2", "ft_h", "ft_a"]
  ].copy()
  view["Risultato"] = view["ft_h"].astype(str) + " - " + view["ft_a"].astype(str)
  view["Over 2.5"] = (view["ft_h"] + view["ft_a"] >= 3).map(
      {True: "✅", False: "❌"}
  )
  view = view.drop(columns=["ft_h", "ft_a"]).sort_values("date", ascending=False)
  st.dataframe(view, use_container_width=True, hide_index=True)


if __name__ == "__main__":
  main()
