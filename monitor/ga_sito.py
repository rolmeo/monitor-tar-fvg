# Richieste al sito giustizia-amministrativa.it (nuovo sito, dicembre 2026).
# Non servono cookie ne' token: bastano richieste POST semplici.
import json
import re
import time

import requests
import urllib3

import ga_config as cfg
import ga_parsing

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

_sessione = requests.Session()
_sessione.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:147.0) Gecko/20100101 Firefox/147.0",
    "Accept-Language": "it-IT,it;q=0.8,en-US;q=0.7",
})


class ErroreSito(Exception):
    """Il sito non risponde o risponde in modo non riconosciuto."""


def _post(url, tentativi=2, **kwargs):
    ultimo = None
    for i in range(tentativi):
        try:
            r = _sessione.post(url, timeout=40, verify=False, **kwargs)
            r.raise_for_status()
            return r
        except Exception as e:
            ultimo = e
            time.sleep(3 * (i + 1))
    raise ErroreSito(str(ultimo))


def nrg_breve(anno, numero):
    """NRG come lo usa l'endpoint dei provvedimenti: 2026 + 00080 -> '202600080'."""
    return str(anno) + str(numero).zfill(5)


def url_testo(sede, nrg, nome_file):
    return cfg.URL_TESTO.format(schema=cfg.SEDI[sede][2], nrg=nrg, file=nome_file)


# ------------------------------------------------------------
# Provvedimenti (endpoint JSON)
# ------------------------------------------------------------
def provvedimenti(sede, tipo=None, dal=None, al=None, nrg=None):
    """Elenco dei provvedimenti. dal/al: 'AAAA-MM-GG'. tipo: 'COLLEGIALE'/'MONOCRATICO'/None.
    Solleva ErroreSito se la risposta non e' quella attesa."""
    percorso, schema, _ = cfg.SEDI[sede]
    url = (cfg.SITO + "/web/" + percorso + "/provvedimenti?p_p_id=" + cfg.PORTLET_PROVVEDIMENTI +
           "&p_p_lifecycle=2&p_p_state=normal&p_p_mode=view"
           "&p_p_resource_id=%2Fadministrative-acts%2Fsearch%2Fresults&p_p_cacheability=cacheLevelPage")
    info = {
        "schema": schema, "type": tipo, "year": "", "number": "",
        "hearingDateFrom": None, "hearingDateTo": None,
        "publishDateFrom": dal, "publishDateTo": al,
        "hearingType": None, "nrg": nrg, "section": "", "provisionSpecification": "",
        "president": "", "draftingJudge": "", "subjectMatter": None,
        "page": None, "size": None, "orderBy": None, "orderStrategy": None, "queryString": None,
    }
    tutti, inizio, blocco = [], 0, 500
    while True:
        corpo = {"draw": 1, "start": inizio, "length": blocco, "columns": [],
                 "order": [{"column": 6, "dir": "desc"}],
                 "search": {"value": "", "regex": False},
                 "additionalInfo": json.dumps(info)}
        r = _post(url, json=corpo, headers={"Accept": "application/json",
                                             "X-Requested-With": "XMLHttpRequest"})
        try:
            dati = r.json()
        except ValueError:
            raise ErroreSito("risposta non JSON dai provvedimenti " + sede + ": " + r.text[:150])
        if not isinstance(dati, dict) or "data" not in dati:
            raise ErroreSito("risposta inattesa dai provvedimenti " + sede + ": " + str(dati)[:150])
        if dati.get("error"):
            raise ErroreSito("errore dal sito (provvedimenti " + sede + "): " + str(dati["error"])[:150])
        pagina = dati.get("data") or []
        tutti.extend(pagina)
        totale = dati.get("recordsFiltered") or 0
        inizio += blocco
        if not pagina or inizio >= totale:
            break
    return tutti   # record lasciati come arrivano (stesso formato salvato finora)


# ------------------------------------------------------------
# Dettaglio ricorso (pagina HTML)
# ------------------------------------------------------------
def dettaglio_ricorso(sede, anno, numero):
    """Restituisce i dettagli (dict) del ricorso, None se il ricorso non esiste.
    Solleva ErroreSito se il sito non risponde o la pagina non e' riconosciuta."""
    percorso = cfg.SEDI[sede][0]
    pid = cfg.PORTLET_RICORSI
    url = (cfg.SITO + "/web/" + percorso + "/ricorsi?p_p_id=" + pid +
           "&p_p_lifecycle=1&p_p_state=normal&p_p_mode=view"
           "&_" + pid + "_jakarta.portlet.action=%2Fappeals%2Fdetail")
    dati = {"_" + pid + "_year": str(anno), "_" + pid + "_number": str(numero),
            "_" + pid + "_search": "true"}
    pagina = _post(url, data=dati).text
    if ga_parsing.ricorso_inesistente(pagina):
        return None
    if not ga_parsing.pagina_valida(pagina):
        raise ErroreSito("pagina del ricorso %s %s/%s non riconosciuta" % (sede, numero, anno))
    try:
        return ga_parsing.estrai_dettaglio(pagina, anno, numero, "CdS" if sede == "CdS" else None)
    except ValueError as e:
        raise ErroreSito("ricorso %s %s/%s: %s" % (sede, numero, anno, e))


# ------------------------------------------------------------
# Testo integrale del provvedimento
# ------------------------------------------------------------
class TestoNonDisponibile(ErroreSito):
    """Il provvedimento e' elencato ma il testo non e' ancora pubblicato (succede per
    qualche minuto, a volte mezz'ora, dopo la pubblicazione)."""


def testo_completo(pagina):
    """Vero solo se la pagina contiene davvero il provvedimento (non un avviso)."""
    if "404 - Pagina non trovata" in pagina[:800]:
        return False
    corpo = re.sub(r"<(style|script)[^>]*>.*?</\1>|<[^>]+>", " ", pagina, flags=re.DOTALL | re.IGNORECASE)
    return len(corpo.split()) > 150 and bool(re.search(r"REG\.?\s*RIC|REPUBBLICA\s+ITALIANA", corpo, re.IGNORECASE))


def testo_provvedimento(sede, nrg, nome_file):
    r = _sessione.get(url_testo(sede, nrg, nome_file), timeout=40, verify=False)
    r.raise_for_status()
    r.encoding = "utf-8"
    if not testo_completo(r.text):
        raise TestoNonDisponibile("testo non ancora disponibile: " + nome_file)
    return r.text
