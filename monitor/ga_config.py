# ============================================================
# CONFIGURAZIONE UNICA del monitoraggio TAR FVG / Consiglio di Stato
# ============================================================
# Questo file e' identico sul PC (C:\TAR) e su GitHub (cartella monitor/).
# Per aggiungere un ricorso da monitorare basta modificare gli elenchi qui
# sotto, in tutte e due le copie (e aggiungere la riga in RICORSI_DB di index.html).
import os

# ------------------------------------------------------------
# Ricorsi monitorati (anno, numero)
# ------------------------------------------------------------
RICORSI_TAR = [
    (2024, 406),
    (2025, 257), (2025, 267), (2025, 268), (2025, 270), (2025, 399),
    (2025, 403), (2025, 404), (2025, 405), (2025, 479), (2025, 686),
    (2025, 689),
    (2026, 51), (2026, 74), (2026, 80), (2026, 99), (2026, 100),
    (2026, 120), (2026, 121), (2026, 123), (2026, 125), (2026, 126),
    (2026, 257), (2026, 479),
]

RICORSI_CDS = [
    (2025, 1750),
    (2026, 1897), (2026, 2039), (2026, 2696),
    (2026, 3098),   # Lido City - SAST Eredi Sapienza & Pasquin
    (2026, 4334),   # Gabbiano - Gigante Giancarlo
    (2026, 5945),   # Gabbiano - Gigante Giancarlo
    (2026, 7225),   # Getur - Tiliaventum ASD
]

# Anno in cui si cercano i NUOVI ricorsi TAR (in sequenza dall'ultimo numero noto)
ANNO_NUOVI = 2026

# Giorni di pubblicazione interrogati a ogni giro per "tutti i provvedimenti TAR FVG"
GIORNI_FINESTRA = 7

# Avviso Telegram "il monitoraggio non riesce a leggere il sito" dopo N giri falliti
# di fila (PC: un giro ogni 5 minuti -> 6 giri = 30 minuti; cloud: giri irregolari).
SOGLIA_ERRORI = {"PC": 6, "cloud": 3}

# ------------------------------------------------------------
# Sito giustizia-amministrativa.it (verificato il 12/12/2026)
# ------------------------------------------------------------
SITO = "https://www.giustizia-amministrativa.it"
SEDI = {
    # chiave: (percorso, schema per l'endpoint JSON, schema per il visualizzatore dei testi)
    "TAR": ("tar-friuli-venezia-giulia", "TAR_TRIESTE", "tar_ts"),
    "CdS": ("consiglio-di-stato", "CDS", "cds"),
}
PORTLET_PROVVEDIMENTI = "it_indra_ga_institutional_area_JurisdictionalActivityAdministrativeActsWebPortlet_INSTANCE_bvja"
PORTLET_RICORSI = "it_indra_ga_institutional_area_JurisdictionalActivityAppealsWebPortlet_INSTANCE_wzqy"
URL_TESTO = ("https://mdp.giustizia-amministrativa.it/visualizza/?nodeRef=&schema={schema}"
             "&nrg={nrg}&nomeFile={file}&subDir=Provvedimenti")

# ------------------------------------------------------------
# Dove si trovano i file (PC oppure GitHub Actions)
# ------------------------------------------------------------
IN_CLOUD = os.environ.get("GITHUB_ACTIONS") == "true"
ORIGINE = "cloud" if IN_CLOUD else "PC"
CARTELLA_SCRIPT = os.path.dirname(os.path.abspath(__file__))
# Sul PC script e dati stanno insieme in C:\TAR; su GitHub gli script stanno in monitor/
# e i dati nella radice del repository.
CARTELLA_DATI = os.path.dirname(CARTELLA_SCRIPT) if IN_CLOUD else CARTELLA_SCRIPT


def percorso(nome):
    return os.path.join(CARTELLA_DATI, nome)


STATO_PROVV = percorso("tar_stato.json")
STATO_TAR = percorso("tar_ricorsi_stato.json")
STATO_CDS = percorso("cds_ricorsi_stato.json")
STATO_SALUTE = percorso("salute_" + ORIGINE.lower() + ".json")
DASHBOARD_LOCALE = (percorso("dashboard_data.json") if IN_CLOUD
                    else os.path.join(CARTELLA_DATI, "GitHub files", "dashboard_data.json"))


# ------------------------------------------------------------
# Credenziali: variabili d'ambiente (GitHub Secrets) oppure C:\TAR\.env
# ------------------------------------------------------------
def _carica_env():
    p = percorso(".env")
    if os.path.exists(p):
        with open(p, "r", encoding="utf-8") as f:
            for riga in f:
                riga = riga.strip()
                if riga and not riga.startswith("#") and "=" in riga:
                    k, v = riga.split("=", 1)
                    os.environ.setdefault(k.strip(), v.strip())


_carica_env()
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")
GH_TOKEN = os.environ.get("GH_TOKEN", "")
GH_REPO = os.environ.get("GH_REPO", "") or "rolmeo/monitor-tar-fvg"
if not GH_TOKEN and not IN_CLOUD:
    # Sul PC il token e' storicamente in push_dashboard.py
    try:
        from push_dashboard import GH_TOKEN  # noqa: F811
    except Exception:
        GH_TOKEN = ""
