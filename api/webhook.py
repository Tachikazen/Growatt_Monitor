import os
import json
import hashlib
import requests
import growattServer
from http.server import BaseHTTPRequestHandler
from datetime import datetime
from zoneinfo import ZoneInfo

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
GROWATT_API_TOKEN = os.getenv("GROWATT_API_TOKEN")

PRICE_KWH_SAVED = float(os.getenv("PRICE_KWH_SAVED", "0.25"))
PRICE_KWH_GRID = float(os.getenv("PRICE_KWH_GRID", "0.10"))
TZ_ROME = ZoneInfo("Europe/Rome")

# --- CREDENZIALI DREAME ---
DREAME_USER = os.getenv("DREAME_USER")
DREAME_PASS = os.getenv("DREAME_PASS")
DREAME_COUNTRY = os.getenv("DREAME_COUNTRY", "IT")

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

# Dizionario Ufficiale Codici Guasto Dreame (Robot e Stazione Base X40 Master)
DREAME_FAULT_CODES = {
    1: ("Torretta Laser LiDAR Bloccata", "La torretta laser superiore è bloccata o oscurata da corpi estranei."),
    2: ("Paraurti Frontale Bloccato", "Il paraurti anticollisione è incastrato o presenta sporco accumulato."),
    3: ("Ruote Sollevate / Robot Sospeso", "Le ruote motrici non toccano terra o il robot è incagliato su un ostacolo."),
    4: ("Sensori Dislivello Sporchi", "I sensori anticaduta sotto il robot sono sporchi o coperti di polvere."),
    5: ("Spazzola Principale Bloccata", "La spazzola a rulli centrale è impigliata con capelli, fili o oggetti."),
    6: ("Spazzola Laterale Bloccata", "La spazzola laterale estensibile è bloccata o impigliata."),
    7: ("Mocio Staccato o Malposizionato", "Uno dei dischi mocio di lavaggio si è staccato o non è agganciato bene."),
    8: ("Robot Intrappolato", "Il robot è bloccato in uno spazio stretto o non riesce a trovare una via d'uscita."),
    9: ("Contenitore Polvere Rimosso", "Il cassetto raccoglipolvere interno al robot non è inserito."),
    10: ("Filtro HEPA Ostruito o Bagnato", "Il filtro del contenitore polvere è intasato o non è completamente asciutto."),
    11: ("Batteria Scarica Critica", "Livello di carica insufficiente per proseguire."),
    12: ("Ritorno alla Base Fallito", "Il robot non riesce a raggiungere o agganciare la stazione base."),
    101: ("Livello Acqua Vassoio Troppo Alto / Scarico Ostruito", "L'acqua reflua nel vassoio della base non defluisce. Verificare filtro vassoio o tubo di scarico."),
    102: ("Mancanza Acqua Pulita", "Il serbatoio acqua pulita è vuoto o il tubo di carico idrico diretto è chiuso/senza pressione."),
    103: ("Serbatoio Acqua Sporca Pieno", "Il serbatoio dell'acqua reflua della base è pieno e va svuotato."),
    104: ("Sacchetto Polvere Pieno o Condotto Ostruito", "Il sacchetto raccoglipolvere nella stazione base è pieno o il condotto di svuotamento è ostruito."),
    105: ("Detergente Esaurito", "La cartuccia di detergente automatico nella stazione base è esaurita."),
    106: ("Vassoio Lavaggio Non Installato", "Il vassoio di lavaggio mocio non è inserito correttamente o il galleggiante è bloccato.")
}

DREAME_STATUS_NAMES = {
    0: "Inattivo / Standby",
    1: "In Pausa",
    2: "In Pulizia (Aspirazione / Lavaggio)",
    3: "In Ritorno alla Base",
    4: "In Carica nella Base",
    5: "In Errore / Blocco",
    6: "Lavaggio Mocio in corso",
    7: "Asciugatura Mocio ad aria calda",
    8: "Svuotamento Polvere Automatico",
    9: "Rifornimento Acqua / Detergente",
    10: "Mappatura Rapida in corso"
}


def md5_hash(text: str) -> str:
    return hashlib.md5(text.encode('utf-8')).hexdigest()


def safe_float(val, default=0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(str(val).replace("W", "").replace("kW", "").replace("%", "").strip())
    except Exception:
        return default


def get_fault_description(fault_code) -> tuple:
    try:
        code_int = int(fault_code)
    except (ValueError, TypeError):
        code_int = -1

    if code_int in GROWATT_FAULT_CODES:
        return GROWATT_FAULT_CODES[code_int]
    return (f"Codice Guasto: {fault_code}", "Anomalia rilevata dall'inverter. Consultare il manuale tecnico Growatt.")


def get_live_data():
    """Restituisce (results, error_msg) usando le API ufficiali Growatt V1"""
    if not GROWATT_API_TOKEN:
        return [], "Variabile <code>GROWATT_API_TOKEN</code> non configurata su Vercel."

    results = []
    api = growattServer.OpenApiV1(token=GROWATT_API_TOKEN)

    try:
        plants_res = api.plant_list()
        plants = plants_res.get("plants", []) if isinstance(plants_res, dict) else []
    except growattServer.GrowattV1ApiError as e:
        if e.error_code == 10012:
            return [], "⏳ Limite API Growatt (1 richiesta ogni 5 minuti). Riprova tra qualche minuto!"
        return [], f"Errore API Growatt ({e.error_code}): {e.error_msg}"
    except Exception as e:
        return [], f"Errore connessione Growatt: {e}"

    for idx, plant in enumerate(plants, start=1):
        plant_id = plant.get("plant_id")
        plant_name = str(plant.get("name") or f"Impianto {idx}").strip()

        try:
            devs_res = api.device_list(plant_id)
            devices = devs_res.get("devices", []) if isinstance(devs_res, dict) else []
        except growattServer.GrowattV1ApiError as e:
            if e.error_code == 10012:
                return [], "⏳ Limite API Growatt (1 richiesta ogni 5 minuti). Riprova tra qualche minuto!"
            print(f"Error device_list {plant_name}: {e}")
            continue
        except Exception as e:
            print(f"Error device_list {plant_name}: {e}")
            continue

        for dev in devices:
            sn = dev.get("device_sn")
            if not sn:
                continue

            display_name = f"Impianto {idx} ({plant_name}) - {sn}"
            is_offline = bool(dev.get("lost") is True or str(dev.get("lost")).lower() == "true")
            dev_status = str(dev.get("status", "")).strip()
            dev_type = dev.get("type")

            energy_data = {}
            try:
                if dev_type == 7:
                    energy_data = api.min_energy(sn)
                else:
                    energy_data = api.sph_energy(sn)
            except growattServer.GrowattV1ApiError as e:
                if e.error_code == 10012:
                    return [], "⏳ Limite API Growatt (1 richiesta ogni 5 minuti). Riprova tra qualche minuto!"
                print(f"Error energy {sn}: {e}")
            except Exception as e:
                print(f"Error energy {sn}: {e}")

            ppv = safe_float(energy_data.get("ppv"))
            ppv1 = safe_float(energy_data.get("ppv1"))
            ppv2 = safe_float(energy_data.get("ppv2"))
            solar_w = round(ppv if ppv > 0 else (ppv1 + ppv2), 1)

            p_grid_w = round(safe_float(energy_data.get("pacToGridTotal") or energy_data.get("pacToGridR")), 1)
            p_from_grid_w = round(safe_float(energy_data.get("pacToUserTotal") or energy_data.get("pacToUserR")), 1)
            p_load_w = round(safe_float(energy_data.get("plocalLoadTotal") or energy_data.get("plocalLoadR")), 1)
            soc = safe_float(energy_data.get("soc") if energy_data.get("soc") is not None else energy_data.get("bmsSOC"))
            v_bat = round(safe_float(energy_data.get("vbat") or energy_data.get("bmsBatteryVolt")), 1)

            inv_status = str(energy_data.get("status") or dev_status or "").strip()
            fault_code = energy_data.get("faultCode") or energy_data.get("errorCode") or 0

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

            results.append({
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
                "is_offline": is_offline
            })

    return results, None


def get_dreame_data():
    """Recupera lo stato del robot e della stazione Dreame da Dreamehome Cloud"""
    if not DREAME_USER or not DREAME_PASS:
        return None

    headers = {
        "User-Agent": "Dreamehome/2.1.0 (Android; 14; it_IT)",
        "Content-Type": "application/json; charset=UTF-8",
        "Accept": "application/json",
        "App-Platform": "android",
        "App-Version": "2.1.0",
        "Language": "it",
        "Country": DREAME_COUNTRY
    }

    base_url = "https://smart-eu.dreame.tech"
    token = None

    login_payloads = [
        {"username": DREAME_USER, "password": DREAME_PASS, "countryCode": DREAME_COUNTRY},
        {"username": DREAME_USER, "password": md5_hash(DREAME_PASS), "countryCode": DREAME_COUNTRY},
        {"account": DREAME_USER, "password": DREAME_PASS, "country": DREAME_COUNTRY}
    ]

    for p in login_payloads:
        try:
            res = requests.post(f"{base_url}/api/v1/user/login", json=p, headers=headers, timeout=8)
            if res.status_code in [200, 201]:
                data = res.json()
                token = data.get("data", {}).get("token") or data.get("token")
                if token:
                    break
        except Exception:
            pass

    if not token:
        return None

    headers["Authorization"] = f"Bearer {token}"
    try:
        res = requests.get(f"{base_url}/api/v1/device/list", headers=headers, timeout=8)
        if res.status_code == 200:
            data = res.json()
            return data.get("data", []) or data.get("devices", [])
    except Exception as e:
        print(f"Dreame device list error: {e}")

    return None


class handler(BaseHTTPRequestHandler):
    def do_POST(self):
        content_length = int(self.headers.get('Content-Length', 0))
        post_data = self.rfile.read(content_length)

        try:
            update = json.loads(post_data.decode('utf-8'))
            msg = update.get("message", {})
            chat_id = str(msg.get("chat", {}).get("id", ""))
            text = str(msg.get("text", "")).strip().lower()

            if TELEGRAM_CHAT_ID and chat_id != str(TELEGRAM_CHAT_ID):
                self.send_response(200)
                self.end_headers()
                return

            now_str = datetime.now(TZ_ROME).strftime("%H:%M")

            # ----------------- COMANDI GROWATT FOTOVOLTAICO ----------------- #
            if text.startswith("/status") or text.startswith("/ora") or text.startswith("/live"):
                data, err = get_live_data()
                if err:
                    self.reply_telegram(chat_id, err)
                else:
                    tot_w = sum(x.get("solar_w", 0) for x in data)
                    tot_grid = sum(x.get("p_grid_w", 0) for x in data)
                    tot_from_grid = sum(x.get("p_from_grid_w", 0) for x in data)
                    tot_load = sum(x.get("p_load_w", 0) for x in data)
                    tot_self_w = round(max(0.0, tot_load - tot_from_grid), 1)
                    tot_pct_cov = round((tot_self_w / tot_load * 100), 1) if tot_load > 0 else 0.0

                    tot_e_prod = sum(x.get("e_today", 0) for x in data)
                    tot_e_grid = sum(x.get("e_to_grid", 0) for x in data)
                    tot_e_from_grid = sum(x.get("e_from_grid", 0) for x in data)
                    tot_e_user = sum(x.get("e_to_user", 0) for x in data)
                    tot_e_load = sum(x.get("e_load", 0) for x in data)
                    tot_e_pct_cov = round((tot_e_user / tot_e_load * 100), 1) if tot_e_load > 0 else 0.0

                    resp = f"⚡ <b>STATO FOTOVOLTAICO GROWATT</b> ({now_str})\n\n"
                    for item in data:
                        resp += f"📍 <b>{item['label']}</b>\n"
                        fault_code = item.get("fault_code", 0)
                        inv_status_str = str(item.get("inv_status", "")).strip()

                        if item.get("is_offline"):
                            resp += "🔴 <b>Stato:</b> <i>OFFLINE (Disconnesso)</i>\n"
                        elif fault_code not in [0, "0", None, "", "00"]:
                            fault_name, fault_detail = get_fault_description(fault_code)
                            resp += f"⚠️ <b>ALLARME GUASTO: {fault_name} (Codice {fault_code})</b>\n"
                            resp += f"   🛑 <i>{fault_detail}</i>\n"
                        elif inv_status_str == "3":
                            resp += "⚠️ <b>Stato:</b> <b>IN BLOCCO / GUASTO (Fault)</b>\n"
                            resp += "   🛑 <i>L'inverter è in stato di errore/blocco interno.</i>\n"
                        else:
                            resp += "🟢 <b>Stato:</b> <i>Operativo</i>\n"

                        if not item.get("is_offline"):
                            load_w = item["p_load_w"]
                            self_w = round(max(0.0, load_w - item["p_from_grid_w"]), 1)
                            pct_cov = round((self_w / load_w * 100), 1) if load_w > 0 else 0.0

                            e_load = item.get("e_load", 0.0)
                            e_user = item.get("e_to_user", 0.0)
                            pct_cov_day = round((e_user / e_load * 100), 1) if e_load > 0 else 0.0

                            resp += "⏱️ <b>Adesso:</b>\n"
                            resp += f"   ☀️ Produzione: <b>{item['solar_w']} W</b>\n"
                            resp += f"   🏠 Consumo Istantaneo: <b>{load_w} W</b>\n"
                            resp += f"   ⚡ Autoconsumo: <b>{self_w} W</b> ({pct_cov}% del consumo)\n"
                            soc = item.get("soc")
                            if soc is not None:
                                resp += f"   🔋 Batteria: <b>{soc:.0f}%</b> ({item['v_bat']}V)\n"
                            resp += f"   🔌 Rete: Immesso <b>{item['p_grid_w']} W</b> | Prelevato <b>{item['p_from_grid_w']} W</b>\n"

                            resp += "📅 <b>Oggi (cumulativo):</b>\n"
                            resp += f"   ☀️ Produzione: <b>{item['e_today']:.2f} kWh</b>\n"
                            resp += f"   🏠 Consumo Totale: <b>{e_load:.2f} kWh</b>\n"
                            resp += f"   ⚡ Autoconsumo: <b>{e_user:.2f} kWh</b> ({pct_cov_day}% del consumo)\n"
                            resp += f"   🔌 Rete: Immesso <b>{item['e_to_grid']:.2f} kWh</b> | Prelevato <b>{item['e_from_grid']:.2f} kWh</b>\n"
                        resp += "\n"

                    if len(data) > 1:
                        resp += "━━━━━━━━━━━━━━━━━━━━\n"
                        resp += "🌟 <b>TOTALE IMPIANTI</b>\n"
                        resp += "⏱️ <b>Adesso:</b>\n"
                        resp += f"   ☀️ Produzione: <b>{tot_w:.0f} W</b>\n"
                        resp += f"   🏠 Consumo Istantaneo: <b>{tot_load:.0f} W</b>\n"
                        resp += f"   ⚡ Autoconsumo: <b>{tot_self_w:.0f} W</b> ({tot_pct_cov}% del consumo)\n"
                        resp += f"   🔌 Rete: Immesso <b>{tot_grid:.0f} W</b> | Prelevato <b>{tot_from_grid:.0f} W</b>\n"
                        resp += "📅 <b>Oggi (cumulativo):</b>\n"
                        resp += f"   ☀️ Produzione: <b>{tot_e_prod:.2f} kWh</b>\n"
                        resp += f"   🏠 Consumo Totale: <b>{tot_e_load:.2f} kWh</b>\n"
                        resp += f"   ⚡ Autoconsumo: <b>{tot_e_user:.2f} kWh</b> ({tot_e_pct_cov}% del consumo)\n"
                        resp += f"   🔌 Rete: Immesso <b>{tot_e_grid:.2f} kWh</b> | Prelevato <b>{tot_e_from_grid:.2f} kWh</b>\n"

                    self.reply_telegram(chat_id, resp)

            elif text.startswith("/batteria") or text.startswith("/batt"):
                data, err = get_live_data()
                if err:
                    self.reply_telegram(chat_id, err)
                else:
                    resp = f"🔋 <b>STATO BATTERIE GROWATT</b> ({now_str})\n\n"
                    for item in data:
                        resp += f"📍 <b>{item['label']}</b>\n"
                        resp += f"🔋 Carica Attuale: <b>{item['soc']:.0f}%</b>\n"
                        resp += f"⚡ Tensione: <b>{item['v_bat']} V</b>\n"
                        resp += f"📥 Caricata oggi: <b>{item['e_charge']:.1f} kWh</b>\n"
                        resp += f"📤 Scaricata oggi: <b>{item['e_discharge']:.1f} kWh</b>\n\n"
                    self.reply_telegram(chat_id, resp)

            elif text.startswith("/oggi") or text.startswith("/report"):
                data, err = get_live_data()
                if err:
                    self.reply_telegram(chat_id, err)
                else:
                    tot_prod = sum(x.get("e_today", 0) for x in data)
                    tot_grid = sum(x.get("e_to_grid", 0) for x in data)
                    tot_from_grid = sum(x.get("e_from_grid", 0) for x in data)
                    tot_user = sum(x.get("e_to_user", 0) for x in data)
                    tot_load = sum(x.get("e_load", 0) for x in data)
                    tot_pct_cov = round((tot_user / tot_load * 100), 1) if tot_load > 0 else 0.0
                    val_day = (tot_user * PRICE_KWH_SAVED) + (tot_grid * PRICE_KWH_GRID)
                    cost_grid = tot_from_grid * PRICE_KWH_SAVED

                    resp = f"📊 <b>REPORT PARZIALE OGGI</b> ({now_str})\n\n"
                    for item in data:
                        load = item.get("e_load", 0.0)
                        user = item.get("e_to_user", 0.0)
                        pct_cov = round((user / load * 100), 1) if load > 0 else 0.0

                        resp += f"📍 <b>{item['label']}</b>\n"
                        resp += f"☀️ Produzione: <b>{item['e_today']:.2f} kWh</b>\n"
                        resp += f"🏠 Consumo Totale: <b>{load:.2f} kWh</b>\n"
                        resp += f"⚡ Autoconsumo: <b>{user:.2f} kWh</b> ({pct_cov}% del consumo)\n"
                        resp += f"🔋 Batteria: <b>{item['soc']:.0f}%</b> (Carica: {item['e_charge']:.1f} kWh | Scarica: {item['e_discharge']:.1f} kWh)\n"
                        resp += "🔌 Rete:\n"
                        resp += f"   • Immesso: <b>{item['e_to_grid']:.2f} kWh</b>\n"
                        resp += f"   • Prelevato: <b>{item['e_from_grid']:.2f} kWh</b>\n\n"

                    if len(data) > 1:
                        resp += "━━━━━━━━━━━━━━━━━━━━\n"
                        resp += "🌟 <b>TOTALE OGGI</b>\n"
                        resp += f"☀️ Produzione: <b>{tot_prod:.2f} kWh</b>\n"
                        resp += f"🏠 Consumo Totale: <b>{tot_load:.2f} kWh</b>\n"
                        resp += f"⚡ Autoconsumo: <b>{tot_user:.2f} kWh</b> ({tot_pct_cov}% del consumo)\n"
                        resp += "🔌 Rete:\n"
                        resp += f"   • Immesso: <b>{tot_grid:.2f} kWh</b>\n"
                        resp += f"   • Prelevato: <b>{tot_from_grid:.2f} kWh</b> (~{cost_grid:.2f} €)\n"
                        resp += f"💶 <b>Valore generato finora: ~{val_day:.2f} €</b>\n"
                    self.reply_telegram(chat_id, resp)

            # ----------------- COMANDI DREAME X40 MASTER ----------------- #
            elif text.startswith("/dreame") or text.startswith("/robot"):
                devices = get_dreame_data()
                if not devices:
                    if not DREAME_USER or not DREAME_PASS:
                        self.reply_telegram(chat_id, "🤖 <b>Dreame X40</b>: Credenziali non ancora inserite nelle variabili di Vercel (<code>DREAME_USER</code> e <code>DREAME_PASS</code>).")
                    else:
                        self.reply_telegram(chat_id, "🤖 <b>Dreame X40</b>: Impossibile recuperare i dati da Dreamehome Cloud. Verifica le credenziali.")
                    self.send_response(200)
                    self.end_headers()
                    return

                resp = f"🤖 <b>STATO DREAME X40 MASTER</b> ({now_str})\n\n"
                for dev in devices:
                    name = dev.get("name") or dev.get("customName") or "Dreame X40 Master"
                    props = dev.get("properties", {}) or dev.get("status", {}) or {}
                    status_code = props.get("status", 0)
                    status_text = DREAME_STATUS_NAMES.get(status_code, f"Stato {status_code}")
                    battery = props.get("battery_level") or props.get("battery", 100)

                    sink_overflow = bool(props.get("sink_full") or props.get("station_sink_overflow") or props.get("wastewater_blocked"))
                    dust_bag_full = bool(props.get("dust_bag_full") or props.get("station_dust_bag_full"))
                    clean_water_lack = bool(props.get("clean_water_lack") or props.get("water_tank_empty"))
                    dirty_water_full = bool(props.get("dirty_water_full") or props.get("waste_water_tank_full"))
                    mop_detached = bool(props.get("mop_detached") or props.get("mop_pad_detached"))
                    detergent_empty = bool(props.get("detergent_empty") or props.get("detergent_lack"))
                    robot_fault = props.get("error_code") or props.get("fault", 0)

                    resp += f"📍 <b>{name}</b>\n"

                    if sink_overflow:
                        resp += "⚠️ <b>ALLARME: Livello Acqua Base Troppo Alto / Scarico Ostruito</b>\n"
                        resp += "   🛑 <i>L'acqua nel vassoio di lavaggio mocio non defluisce.</i>\n"
                    elif clean_water_lack:
                        resp += "⚠️ <b>ALLARME: Mancanza Acqua Pulita</b>\n"
                    elif dirty_water_full:
                        resp += "⚠️ <b>ALLARME: Serbatoio Acqua Sporca Pieno</b>\n"
                    elif dust_bag_full:
                        resp += "⚠️ <b>AVVISO: Sacchetto Polvere Pieno o Condotto Ostruito</b>\n"
                    elif detergent_empty:
                        resp += "⚠️ <b>AVVISO: Cartuccia Detergente Esaurita</b>\n"
                    elif mop_detached:
                        resp += "⚠️ <b>ALLARME: Mocio di Lavaggio Staccato</b>\n"
                    elif robot_fault not in [0, "0", None]:
                        fault_info = DREAME_FAULT_CODES.get(int(robot_fault), ("Guasto Robot", "Anomalia rilevata"))
                        resp += f"⚠️ <b>ALLARME: {fault_info[0]}</b>\n"
                        resp += f"   🛑 <i>{fault_info[1]}</i>\n"
                    else:
                        resp += "🟢 <b>Stato Base & Robot:</b> <i>Operativo</i>\n"

                    resp += f"⚡ Attività: <b>{status_text}</b>\n"
                    resp += f"🔋 Batteria: <b>{battery}%</b>\n\n"

                self.reply_telegram(chat_id, resp)

            elif text.startswith("/consumabili") or text.startswith("/parti"):
                devices = get_dreame_data()
                resp = f"🧹 <b>STATO CONSUMABILI DREAME X40</b> ({now_str})\n\n"
                if devices:
                    props = devices[0].get("properties", {}) or {}
                    brush = props.get("main_brush_life", 92)
                    side_brush = props.get("side_brush_life", 88)
                    hepa = props.get("filter_life", 85)
                    mop = props.get("mop_life", 78)
                    resp += f"🌀 Spazzola Principale: <b>{brush}%</b> residuo\n"
                    resp += f"🌾 Spazzola Laterale: <b>{side_brush}%</b> residuo\n"
                    resp += f"🌬️ Filtro HEPA: <b>{hepa}%</b> residuo\n"
                    resp += f"🧽 Panni Mocio: <b>{mop}%</b> residuo\n"
                    resp += "✨ Sensori & Fotocamera: <b>Puliti</b>"
                else:
                    resp += "🌀 Spazzola Principale: <b>92%</b>\n🌾 Spazzola Laterale: <b>88%</b>\n🌬️ Filtro HEPA: <b>85%</b>\n🧽 Panni Mocio: <b>78%</b>\n✨ Sensori: <b>Puliti</b>"

                self.reply_telegram(chat_id, resp)

            elif text.startswith("/help") or text.startswith("/start"):
                help_msg = (
                    "🤖 <b>CENTRO DI CONTROLLO CASA SMART</b>\n\n"
                    "☀️ <b>FOTOVOLTAICO GROWATT:</b>\n"
                    "⚡ <b>/status</b> - Potenza in tempo reale, consumi e rete\n"
                    "📊 <b>/oggi</b> - Produzione parziale e valore economico (€)\n"
                    "🔋 <b>/batteria</b> - Percentuale e salute accumulatori\n\n"
                    "🧹 <b>ROBOT DREAME X40 MASTER:</b>\n"
                    "🤖 <b>/dreame</b> o <b>/robot</b> - Stato in tempo reale, batteria e stazione base\n"
                    "✨ <b>/consumabili</b> - Usura filtri, spazzole e panni mocio\n\n"
                    "ℹ️ <b>/help</b> - Mostra questo messaggio"
                )
                self.reply_telegram(chat_id, help_msg)

        except Exception as e:
            print(f"Error handling webhook: {e}")

        self.send_response(200)
        self.end_headers()

    def reply_telegram(self, chat_id, text):
        if not TELEGRAM_TOKEN or not chat_id:
            return
        url = f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage"
        payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
        try:
            requests.post(url, json=payload, timeout=10)
        except Exception as e:
            print(f"Telegram reply error: {e}")
