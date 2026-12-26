import os
import sys
import json
import time
import calendar
import traceback
import requests
import growattServer
from datetime import datetime
from zoneinfo import ZoneInfo

# Token Telegram e Growatt (prelevati dai Secrets)
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
GROWATT_API_TOKEN = os.getenv("GROWATT_API_TOKEN")

PRICE_KWH_SAVED = float(os.getenv("PRICE_KWH_SAVED", "0.25"))
PRICE_KWH_GRID = float(os.getenv("PRICE_KWH_GRID", "0.10"))
DEFAULT_LATITUDE = float(os.getenv("LATITUDE", "45.475"))
DEFAULT_LONGITUDE = float(os.getenv("LONGITUDE", "11.898"))

STATE_FILE = "state.json"
TZ_ROME = ZoneInfo("Europe/Rome")

# Dizionario Ufficiale Codici Errore e Guasti Growatt SPH / MIN / MIC
GROWATT_FAULT_CODES = {
    201: ("Corrente di Dispersione Elevata (Leakage Current High)", "Rilevata corrente di fuga verso terra superiore alla norma."),
    202: ("Guasto Sensore Corrente (Sensor Fault)", "Anomalia nel sensore di lettura corrente interna."),
    203: ("Sovracorrente Transitoria (Transient Overcurrent)", "Picco improvviso di corrente AC/DC oltre i limiti di sicurezza."),
    300: ("Tensione Rete Enel Fuori Limite (AC V Outrange)", "La rete elettrica Enel ha superato la soglia di voltaggio massima o minima consentita."),
    302: ("Frequenza Rete Enel Fuori Limite (AC F Outrange)", "La frequenza della rete Enel è instabile (diversa da 50 Hz)."),
    303: ("Sovraccarico Uscita EPS (EPS Overload)", "I carichi collegati all'uscita di emergenza/backup superano la potenza massima."),
    304: ("Errore Comunicazione BMS Batteria (BMS Open)", "Interrotta la linea di comunicazione dati CAN/RS485 tra inverter e batteria."),
    401: ("Blocco Comunicazione Interna (DSP/COM Fault)", "Mancata risposta della scheda di controllo/porta di comunicazione interna."),
    402: ("Sovratensione Bus DC (Bus Voltage High)", "Tensione del bus DC interno oltre la soglia di sicurezza."),
    403: ("Tensione Batteria Bassa (Bat Voltage Low)", "La batteria è scesa al di sotto della tensione minima operativa."),
    404: ("Guasto Relè di Rete (Grid Relay Fault)", "I relè di connessione alla rete elettrica non commutano correttamente."),
    405: ("Guasto Relè Interno (Relay Fault)", "Anomalia nei relè di scambio interni all'inverter."),
    406: ("Auto-Test Fallito (Auto Test Fault)", "Il controllo automatico di sicurezza iniziale non è andato a buon fine."),
    407: ("Guasto Sensore HCT (HCT Fault)", "Anomalia nel sensore di corrente ad effetto Hall."),
    408: ("Sovratemperatura Interna (Temp Over)", "Temperatura interna dell'inverter troppo elevata. Verificare ventilazione e dissipatore."),
    409: ("Basso Isolamento PV (PV Isolation Low)", "Dispersione verso terra delle stringhe fotovoltaiche (frequente con pioggia o umidità elevata)."),
    410: ("Sovratemperatura Induttanza (Inductor Temp Over)", "Surriscaldamento degli induttori interni di potenza."),
    411: ("Sovratensione Stringa PV (PV Voltage High)", "La tensione a vuoto (Voc) dei pannelli solari ha superato il limite massimo dell'inverter."),
    417: ("Guasto DSP Principale (DSP Fault)", "Anomalia nel microprocessore di calcolo principale DSP."),
    418: ("Versione DSP non Compatibile (DSP Version Error)", "Incongruenza tra le versioni firmware DSP e HMI."),
    420: ("Guasto Sensore NTC (NTC Fault)", "Sensore di rilevamento temperatura interno interrotto o in corto."),
    425: ("Batteria Sottotensione Critica (Bat Under Voltage)", "La batteria ha raggiunto una scarica profonda e richiede ricarica di soccorso.")
}

MONTH_NAMES_IT = {
    1: "Gennaio", 2: "Febbraio", 3: "Marzo", 4: "Aprile",
    5: "Maggio", 6: "Giugno", 7: "Luglio", 8: "Agosto",
    9: "Settembre", 10: "Ottobre", 11: "Novembre", 12: "Dicembre"
}


def load_state() -> dict:
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                content = f.read().strip()
                if content:
                    return json.loads(content)
        except Exception as e:
            print(f"[-] Errore lettura {STATE_FILE}: {e}")
    return {}


def save_state(state: dict):
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=2, ensure_ascii=False)
        print(f"[+] Stato salvato in {STATE_FILE}.")
    except Exception as e:
        print(f"[-] Errore salvataggio {STATE_FILE}: {e}")


def format_duration(seconds: float) -> str:
    mins = int(max(1, seconds // 60))
    hours = mins // 60
    rem_mins = mins % 60
    if hours > 0:
        return f"{hours}h {rem_mins}m"
    return f"{mins} minuti"


def get_italian_time_str(epoch_timestamp: float = None) -> str:
    if epoch_timestamp:
        dt = datetime.fromtimestamp(epoch_timestamp, tz=TZ_ROME)
    else:
        dt = datetime.now(TZ_ROME)
    return dt.strftime("%H:%M")


def safe_float(val, default=0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(str(val).replace("W", "").replace("kW", "").replace("%", "").strip())
    except (ValueError, TypeError):
        return default


def get_fault_description(fault_code) -> tuple:
    """Restituisce (Nome errore, Spiegazione dettagliata)"""
    try:
        code_int = int(fault_code)
    except (ValueError, TypeError):
        code_int = -1

    if code_int in GROWATT_FAULT_CODES:
        return GROWATT_FAULT_CODES[code_int]
    return (f"Codice Guasto: {fault_code}", "Anomalia rilevata dall'inverter. Consultare il manuale tecnico Growatt.")


def send_telegram(message: str, chat_id: str = None):
    target_chat = chat_id or TELEGRAM_CHAT_ID
    if not TELEGRAM_TOKEN or not target_chat:
        print("[-] ERRORE: TELEGRAM_TOKEN o TELEGRAM_CHAT_ID mancanti.")
        return

    url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
    payload = {
        "chat_id": target_chat,
        "text": message,
        "parse_mode": "HTML"
    }
    try:
        res = requests.post(url, json=payload, timeout=15)
        if res.status_code != 200:
            print(f"[-] Errore invio Telegram HTTP {res.status_code}: {res.text}")
        else:
            print("[+] Notifica Telegram inviata.")
    except Exception as e:
        print(f"[-] Eccezione invio Telegram: {e}")


def get_solar_forecast(lat: float, lon: float) -> str:
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={lat}&longitude={lon}&daily=weathercode,temperature_2m_max,sunshine_duration"
            f"&timezone=Europe%2FRome&forecast_days=2"
        )
        res = requests.get(url, timeout=10)
        data = res.json()
        daily = data.get("daily", {})

        wcode = daily.get("weathercode", [0, 0])[1]
        t_max = daily.get("temperature_2m_max", [0, 0])[1]
        sun_sec = daily.get("sunshine_duration", [0, 0])[1]
        sun_hours = round(sun_sec / 3600, 1)

        if wcode == 0:
            desc = "☀️ Sereno"
            estimate = "Ottima (~28-34 kWh)"
        elif wcode in [1, 2]:
            desc = "🌤️ Poco nuvoloso"
            estimate = "Buona (~22-28 kWh)"
        elif wcode == 3:
            desc = "☁️ Coperto / Nuvoloso"
            estimate = "Media (~14-20 kWh)"
        elif wcode in [51, 53, 55, 61, 63, 65, 80, 81, 82]:
            desc = "🌧️ Pioggia"
            estimate = "Bassa (~6-12 kWh)"
        elif wcode in [71, 73, 75, 85, 86]:
            desc = "🌨️ Neve"
            estimate = "Minima (~3-8 kWh)"
        elif wcode in [95, 96, 99]:
            desc = "⛈️ Temporali"
            estimate = "Variabile/Bassa (~8-15 kWh)"
        else:
            desc = "⛅ Variabile"
            estimate = "Media (~18-24 kWh)"

        return f"{desc} (~{sun_hours}h di sole, max {t_max}°C) | Stima: <b>{estimate}</b>"
    except Exception as e:
        print(f"[-] Errore previsioni meteo: {e}")
        return ""


def check_all_plants(api, is_daytime: bool, state: dict, live_data: list, daily_stats: list) -> tuple:
    coords = (DEFAULT_LATITUDE, DEFAULT_LONGITUDE)

    try:
        plants_res = api.plant_list()
        plants = plants_res.get("plants", []) if isinstance(plants_res, dict) else []
    except growattServer.GrowattV1ApiError as e:
        print(f"[-] Errore Growatt V1 plant_list ({e.error_code}): {e.error_msg}")
        return coords
    except Exception as e:
        print(f"[-] Errore lettura lista impianti: {e}")
        return coords

    for idx, plant in enumerate(plants, start=1):
        plant_id = plant.get("plant_id")
        plant_name = str(plant.get("name") or f"Impianto {idx}").strip()

        if idx == 1 and plant.get("latitude") and plant.get("longitude"):
            coords = (safe_float(plant.get("latitude"), DEFAULT_LATITUDE),
                      safe_float(plant.get("longitude"), DEFAULT_LONGITUDE))

        try:
            devs_res = api.device_list(plant_id)
            devices = devs_res.get("devices", []) if isinstance(devs_res, dict) else []
        except growattServer.GrowattV1ApiError as e:
            print(f"[-] Errore device_list per {plant_name} ({e.error_code}): {e.error_msg}")
            continue
        except Exception as e:
            print(f"[-] Errore device_list per {plant_name}: {e}")
            continue

        for dev in devices:
            sn = dev.get("device_sn")
            if not sn:
                continue

            display_name = f"Impianto {idx} ({plant_name}) - {sn}"
            is_lost_dev = dev.get("lost")
            is_offline = bool(is_lost_dev is True or str(is_lost_dev).lower() == "true")
            dev_status = str(dev.get("status", "")).strip()
            dev_type = dev.get("type")

            energy_data = {}
            energy_ok = False
            try:
                if dev_type == 7:
                    energy_data = api.min_energy(sn)
                else:
                    energy_data = api.sph_energy(sn)
                energy_ok = isinstance(energy_data, dict) and bool(energy_data)
            except growattServer.GrowattV1ApiError as e:
                print(f"[-] Errore lettura energia {sn} ({e.error_code}): {e.error_msg}")
                if e.error_code == 10012:
                    print("[*] Limite frequenza 5 min raggiunto, salto questo ciclo per evitare falsi allarmi.")
            except Exception as e:
                print(f"[-] Eccezione lettura energia {sn}: {e}")

            # Nelle API V1 (sph_energy) le potenze sono già espresse in Watt!
            ppv = safe_float(energy_data.get("ppv"))
            ppv1 = safe_float(energy_data.get("ppv1"))
            ppv2 = safe_float(energy_data.get("ppv2"))
            solar_w = round(ppv if ppv > 0 else (ppv1 + ppv2), 1)

            p_grid_w = round(safe_float(energy_data.get("pacToGridTotal") or energy_data.get("pacToGridR")), 1)
            p_from_grid_w = round(safe_float(energy_data.get("pacToUserTotal") or energy_data.get("pacToUserR")), 1)
            p_load_w = round(safe_float(energy_data.get("plocalLoadTotal") or energy_data.get("plocalLoadR")), 1)

            soc_raw = energy_data.get("soc") if energy_data.get("soc") is not None else energy_data.get("bmsSOC")
            soc = safe_float(soc_raw) if soc_raw is not None else None
            v_bat = round(safe_float(energy_data.get("vbat") or energy_data.get("bmsBatteryVolt")), 1)

            inv_status = str(energy_data.get("status") or dev_status or "").strip()
            status_text = str(energy_data.get("statusText") or "").strip()
            fault_code = energy_data.get("faultCode") or energy_data.get("errorCode") or 0

            # Dati energetici odierni (kWh)
            e_today = round(safe_float(energy_data.get("epvtoday") or energy_data.get("epvToday")), 2)
            e_to_grid = round(safe_float(energy_data.get("etoGridToday")), 2)
            e_from_grid = round(safe_float(energy_data.get("etoUserToday")), 2)
            e_self = safe_float(energy_data.get("eselftoday"))
            if e_self == 0.0 and e_today > 0 and e_today >= e_to_grid:
                e_self = round(e_today - e_to_grid, 2)
            e_to_user = round(e_self, 2)
            e_load = round(safe_float(energy_data.get("elocalLoadToday")), 2)
            if e_load <= 0.0:
                e_load = round(e_to_user + e_from_grid, 2)
            e_autoconsumo = round(min(e_load, max(e_to_user, max(0.0, e_load - e_from_grid))), 2) if e_load > 0 else e_to_user

            e_charge = round(safe_float(energy_data.get("echarge1Today")), 2)
            e_discharge = round(safe_float(energy_data.get("edischarge1Today")), 2)

            if sn not in state:
                state[sn] = {}

            if soc is not None and soc > 0 and not is_offline:
                state[sn]["last_known_soc"] = soc

            live_item = {
                "sn": sn,
                "label": display_name,
                "solar_w": solar_w,
                "p_grid_w": p_grid_w,
                "p_from_grid_w": p_from_grid_w,
                "p_load_w": p_load_w,
                "soc": soc,
                "v_bat": v_bat,
                "e_today": e_today,
                "e_to_grid": e_to_grid,
                "e_from_grid": e_from_grid,
                "e_to_user": e_autoconsumo,
                "e_load": e_load,
                "e_charge": e_charge,
                "e_discharge": e_discharge,
                "fault_code": fault_code,
                "inv_status": inv_status,
                "is_offline": is_offline,
                "last_known_soc": state[sn].get("last_known_soc")
            }
            live_data.append(live_item)
            if energy_ok or is_offline:
                daily_stats.append(live_item)

            print(f"[+] {display_name}:")
            print(f"    - Solare: {solar_w} W (P1: {ppv1}W, P2: {ppv2}W)")
            print(f"    - Rete: Immessa {p_grid_w} W / Prelievo {p_from_grid_w} W | Casa: {p_load_w} W | Batteria: {soc}% ({v_bat}V)")
            print(f"    - Energia Oggi: {e_today} kWh (Immessa: {e_to_grid} kWh, Autoconsumo: {e_to_user} kWh, Da Rete: {e_from_grid} kWh)")
            print(f"    - Stato: '{inv_status}' ({status_text}) | Guasto: {fault_code} | Lost: {is_offline}")

            inverter_state = state.get(sn, {})
            was_in_error = inverter_state.get("in_error", False)
            zero_count = inverter_state.get("zero_count", 0)
            now_ts = time.time()

            current_error_type = None
            current_error_title = ""
            current_error_msg = ""

            if is_offline:
                current_error_type = "OFFLINE"
                current_error_title = "🚨 <b>ALLARME: INVERTER OFFLINE</b>"
                current_error_msg = "L'inverter non comunica con la rete o la sezione Storage è spenta."
                zero_count = 0
            elif fault_code not in [0, "0", None, "", "00"]:
                fault_name, fault_detail = get_fault_description(fault_code)
                current_error_type = f"ERRORE {fault_code}"
                current_error_title = f"⚠️ <b>ALLARME GUASTO: {fault_name} (Codice {fault_code})</b>"
                current_error_msg = f"🛑 <b>Dettaglio Errore:</b>\n{fault_detail}"
                zero_count = 0
            elif inv_status == "3":
                current_error_type = "ERRORE_BLOCCO"
                current_error_title = "⚠️ <b>ALLARME: INVERTER IN BLOCCO / FAULT</b>"
                current_error_msg = "L'inverter segnala uno stato interno di Fault (Status 3)."
                zero_count = 0
            elif energy_ok and is_daytime and solar_w == 0 and inv_status not in ["1", "5", "6", "Normal", "normal"]:
                zero_count += 1
                if zero_count >= 3:
                    current_error_type = "PRODUZIONE_ZERO"
                    current_error_title = "⚠️ <b>AVVISO: PRODUZIONE SOLARE A ZERO</b>"
                    current_error_msg = f"Produzione solare ferma a 0 W in pieno giorno per oltre {zero_count * 10} minuti consecutivi."
            else:
                if energy_ok:
                    zero_count = 0

            if current_error_type:
                if not was_in_error:
                    state[sn].update({
                        "in_error": True,
                        "error_type": current_error_type,
                        "start_ts": now_ts,
                        "display_name": display_name,
                        "zero_count": zero_count
                    })
                    start_time_str = get_italian_time_str(now_ts)
                    send_telegram(
                        f"{current_error_title}\n\n"
                        f"📍 <b>{display_name}</b>\n"
                        f"🔢 Seriale: <code>{sn}</code>\n\n"
                        f"{current_error_msg}\n\n"
                        f"⚡ Potenza Attuale: <b>{solar_w} W</b>\n"
                        f"🕒 Inizio anomalia: <b>{start_time_str}</b>"
                    )
                else:
                    state[sn]["zero_count"] = zero_count
                    dur_str = format_duration(now_ts - inverter_state.get("start_ts", now_ts))
                    print(f"[-] {display_name} ancora in anomalia ({current_error_type}) da {dur_str}.")
            else:
                if was_in_error and (energy_ok or not is_offline):
                    start_ts = inverter_state.get("start_ts", now_ts)
                    duration_str = format_duration(now_ts - start_ts)
                    start_time_str = get_italian_time_str(start_ts)
                    end_time_str = get_italian_time_str(now_ts)
                    prev_err = inverter_state.get("error_type", "OFFLINE/ANOMALIA")

                    soc_display = soc if (soc is not None and soc > 0) else state[sn].get("last_known_soc")
                    battery_str = f"\n🔋 Batteria: <b>{soc_display:.0f}%</b>" if soc_display is not None else ""

                    print(f"[+] Invio ripristino per {display_name} (durata: {duration_str})")
                    send_telegram(
                        f"✅ <b>RIPRISTINO: INVERTER TORNATO OPERATIVO</b>\n\n"
                        f"📍 <b>{display_name}</b>\n"
                        f"🔢 Seriale: <code>{sn}</code>\n"
                        f"🟢 Lo stato di <b>{prev_err}</b> è rientrato!\n"
                        f"⏱️ <b>Durata anomalia:</b> {duration_str} (dalle {start_time_str} alle {end_time_str})\n"
                        f"⚡ Potenza Solare Attuale: <b>{solar_w} W</b>"
                        f"{battery_str}"
                    )

                    state[sn].update({
                        "in_error": False,
                        "last_resolved": now_ts,
                        "zero_count": 0
                    })
                else:
                    state[sn]["zero_count"] = zero_count
                    if not was_in_error:
                        state[sn]["in_error"] = False

    return coords


def format_monthly_report(now_rome: datetime, month_key: str, month_data: dict) -> str:
    month_num = int(month_key.split("-")[1])
    year_num = int(month_key.split("-")[0])
    month_name = MONTH_NAMES_IT.get(month_num, month_key)

    tot_prod = 0.0
    tot_grid = 0.0
    tot_from_grid = 0.0
    tot_user = 0.0
    tot_load = 0.0

    msg = f"🏆 <b>REPORT MENSILE FOTOVOLTAICO - {month_name.upper()} {year_num}</b>\n"
    msg += f"📅 <i>Riepilogo energetico ed economico</i>\n\n"

    for sn, d in month_data.items():
        label = d.get("label", sn)
        prod = d.get("production", 0.0)
        grid = d.get("to_grid", 0.0)
        from_grid = d.get("from_grid", 0.0)
        user = d.get("to_user", 0.0)
        load_tot = d.get("local_load", 0.0)
        if load_tot <= 0.0:
            load_tot = round(user + from_grid, 2)
        cov = min(load_tot, max(user, max(0.0, load_tot - from_grid))) if (from_grid > 0 or d.get("local_load", 0.0) > 0) else user
        charge = d.get("charge", 0.0)
        num_days = len(d.get("days", [])) or 1

        avg_daily = prod / num_days if num_days > 0 else 0.0
        pct_cov = round((cov / load_tot * 100), 1) if load_tot > 0 else 0.0

        val_saved = cov * PRICE_KWH_SAVED
        val_grid = grid * PRICE_KWH_GRID
        val_tot = val_saved + val_grid

        tot_prod += prod
        tot_grid += grid
        tot_from_grid += from_grid
        tot_user += cov
        tot_load += load_tot

        msg += f"📍 <b>{label}</b>\n"
        msg += f"☀️ Produzione: <b>{prod:.2f} kWh</b> (Media: {avg_daily:.1f} kWh/gg)\n"
        msg += f"🏠 Consumo Totale: <b>{load_tot:.2f} kWh</b>\n"
        msg += f"⚡ Autoconsumo: <b>{cov:.2f} kWh</b> ({pct_cov}% del consumo)\n"
        if charge > 0:
            msg += f"🔋 Batteria: <b>{charge:.1f} kWh</b> accumulati\n"
        msg += "🔌 Rete:\n"
        msg += f"   • Immesso: <b>{grid:.2f} kWh</b>\n"
        msg += f"   • Prelevato: <b>{from_grid:.2f} kWh</b>\n"
        msg += f"💰 Valore Economico: <b>~{val_tot:.2f} €</b> (Risparmio: {val_saved:.2f}€ | GSE: {val_grid:.2f}€)\n\n"

    if len(month_data) > 1:
        tot_pct_cov = round((tot_user / tot_load * 100), 1) if tot_load > 0 else 0.0
        tot_val_saved = tot_user * PRICE_KWH_SAVED
        tot_val_grid = tot_grid * PRICE_KWH_GRID
        tot_val = tot_val_saved + tot_val_grid
        tot_cost_grid = tot_from_grid * PRICE_KWH_SAVED

        msg += "━━━━━━━━━━━━━━━━━━━━\n"
        msg += "🌟 <b>TOTALE MENSILE COMPLESSIVO</b>\n"
        msg += f"☀️ Produzione: <b>{tot_prod:.2f} kWh</b>\n"
        msg += f"🏠 Consumo Totale: <b>{tot_load:.2f} kWh</b>\n"
        msg += f"⚡ Autoconsumo: <b>{tot_user:.2f} kWh</b> ({tot_pct_cov}% del consumo)\n"
        msg += "🔌 Rete:\n"
        msg += f"   • Immesso: <b>{tot_grid:.2f} kWh</b>\n"
        msg += f"   • Prelevato: <b>{tot_from_grid:.2f} kWh</b> (~{tot_cost_grid:.2f} €)\n"
        msg += f"💶 <b>VALORE TOTALE GENERATO: ~{tot_val:.2f} €</b>\n"
        msg += f"   <i>(Risparmio in bolletta: ~{tot_val_saved:.2f} € | Rimborso GSE: ~{tot_val_grid:.2f} €)</i>\n"

    return msg


def handle_reports(now_rome: datetime, daily_stats: list, state: dict, coords: tuple):
    today_str = now_rome.strftime("%Y-%m-%d")
    month_key = now_rome.strftime("%Y-%m")
    last_daily_date = state.get("last_daily_report_date")
    last_monthly_date = state.get("last_monthly_report_date")

    if "monthly" not in state:
        state["monthly"] = {}
    if month_key not in state["monthly"]:
        state["monthly"][month_key] = {}

    if now_rome.hour >= 21 and last_daily_date != today_str and daily_stats:
        print("[*] Generazione del Report Giornaliero...")

        for item in daily_stats:
            sn = item["sn"]
            if sn not in state["monthly"][month_key]:
                state["monthly"][month_key][sn] = {
                    "label": item["label"],
                    "production": 0.0,
                    "to_grid": 0.0,
                    "from_grid": 0.0,
                    "to_user": 0.0,
                    "local_load": 0.0,
                    "charge": 0.0,
                    "discharge": 0.0,
                    "days": []
                }
            m_entry = state["monthly"][month_key][sn]
            m_entry["label"] = item["label"]
            if today_str not in m_entry["days"]:
                m_entry["days"].append(today_str)
                m_entry["production"] = round(m_entry["production"] + item["e_today"], 2)
                m_entry["to_grid"] = round(m_entry["to_grid"] + item["e_to_grid"], 2)
                m_entry["from_grid"] = round(m_entry.get("from_grid", 0.0) + item.get("e_from_grid", 0.0), 2)
                m_entry["to_user"] = round(m_entry["to_user"] + item["e_to_user"], 2)
                m_entry["local_load"] = round(m_entry.get("local_load", 0.0) + item.get("e_load", 0.0), 2)
                m_entry["charge"] = round(m_entry["charge"] + item.get("e_charge", 0.0), 2)
                m_entry["discharge"] = round(m_entry["discharge"] + item.get("e_discharge", 0.0), 2)

        tot_production = sum(item["e_today"] for item in daily_stats)
        tot_grid = sum(item["e_to_grid"] for item in daily_stats)
        tot_from_grid = sum(item.get("e_from_grid", 0.0) for item in daily_stats)
        tot_user = sum(item["e_to_user"] for item in daily_stats)
        tot_load = sum(item.get("e_load", 0.0) for item in daily_stats)
        tot_val_saved = tot_user * PRICE_KWH_SAVED
        tot_val_grid = tot_grid * PRICE_KWH_GRID
        tot_val_day = tot_val_saved + tot_val_grid
        tot_cost_grid = tot_from_grid * PRICE_KWH_SAVED

        date_formatted = now_rome.strftime("%d/%m/%Y")
        msg = f"📊 <b>REPORT GIORNALIERO FOTOVOLTAICO</b>\n📅 <i>{date_formatted}</i>\n\n"

        for item in daily_stats:
            prod = item["e_today"]
            grid = item["e_to_grid"]
            from_grid = item.get("e_from_grid", 0.0)
            user = item["e_to_user"]
            load = item.get("e_load", 0.0)

            pct_cov = round((user / load * 100), 1) if load > 0 else 0.0

            msg += f"📍 <b>{item['label']}</b>\n"
            msg += f"☀️ Produzione: <b>{prod:.2f} kWh</b>\n"
            msg += f"🏠 Consumo Totale: <b>{load:.2f} kWh</b>\n"
            msg += f"⚡ Autoconsumo: <b>{user:.2f} kWh</b> ({pct_cov}% del consumo)\n"

            soc_val = item.get("soc")
            is_offline = item.get("is_offline", False)
            last_soc = item.get("last_known_soc")

            if is_offline:
                if last_soc is not None:
                    msg += f"🔋 Batteria: <b>{last_soc:.0f}%</b> <i>(ultimo valore noto - Offline)</i>\n"
                else:
                    msg += f"🔋 Batteria: <i>(Disconnesso)</i>\n"
            elif soc_val is not None and soc_val > 0:
                msg += f"🔋 Batteria: <b>{soc_val:.0f}%</b>"
                if item.get("e_charge", 0) > 0 or item.get("e_discharge", 0) > 0:
                    msg += f" (Carica: {item['e_charge']:.1f} kWh | Scarica: {item['e_discharge']:.1f} kWh)"
                msg += "\n"
            elif last_soc is not None:
                msg += f"🔋 Batteria: <b>{last_soc:.0f}%</b> <i>(ultimo valore noto)</i>\n"

            msg += "🔌 Rete:\n"
            msg += f"   • Immesso: <b>{grid:.2f} kWh</b>\n"
            msg += f"   • Prelevato: <b>{from_grid:.2f} kWh</b>\n"
            msg += "\n"

        if len(daily_stats) > 1:
            tot_pct_cov = round((tot_user / tot_load * 100), 1) if tot_load > 0 else 0.0

            msg += "━━━━━━━━━━━━━━━━━━━━\n"
            msg += "🌟 <b>TOTALE COMPLESSIVO</b>\n"
            msg += f"☀️ Produzione: <b>{tot_production:.2f} kWh</b>\n"
            msg += f"🏠 Consumo Totale: <b>{tot_load:.2f} kWh</b>\n"
            msg += f"⚡ Autoconsumo: <b>{tot_user:.2f} kWh</b> ({tot_pct_cov}% del consumo)\n"
            msg += "🔌 Rete:\n"
            msg += f"   • Immesso: <b>{tot_grid:.2f} kWh</b>\n"
            msg += f"   • Prelevato: <b>{tot_from_grid:.2f} kWh</b> (~{tot_cost_grid:.2f} €)\n"
            msg += f"💶 <b>Valore Economico Oggi: ~{tot_val_day:.2f} €</b>\n"
            msg += f"   <i>(Risparmio bolletta: ~{tot_val_saved:.2f} € | Rimborso GSE: ~{tot_val_grid:.2f} €)</i>\n\n"

        forecast_str = get_solar_forecast(coords[0], coords[1])
        if forecast_str:
            msg += f"🌤️ <b>Previsione Solare Domani:</b>\n{forecast_str}\n"

        send_telegram(msg)
        state["last_daily_report_date"] = today_str
        print("[+] Report Giornaliero inviato!")

        last_day_of_month = calendar.monthrange(now_rome.year, now_rome.month)[1]
        if now_rome.day == last_day_of_month and last_monthly_date != month_key:
            print("[*] Generazione del Report Mensile...")
            monthly_msg = format_monthly_report(now_rome, month_key, state["monthly"][month_key])
            send_telegram(monthly_msg)
            state["last_monthly_report_date"] = month_key
            print("[+] Report Mensile inviato con successo!")


def main():
    now_rome = datetime.now(TZ_ROME)
    print(f"Avvio monitoraggio Growatt V1 (Ora Italiana: {now_rome.strftime('%Y-%m-%d %H:%M:%S')})")

    if not GROWATT_API_TOKEN:
        print("[-] ERRORE: GROWATT_API_TOKEN non configurato nei Secrets!")
        return

    is_daytime = 9 <= now_rome.hour < 18
    state = load_state()
    live_data = []
    daily_stats = []

    api = growattServer.OpenApiV1(token=GROWATT_API_TOKEN)
    coords = check_all_plants(api, is_daytime, state, live_data, daily_stats)

    handle_reports(now_rome, daily_stats, state, coords)

    save_state(state)
    print("\n[+] Controllo completato con successo.")


if __name__ == "__main__":
    main()
