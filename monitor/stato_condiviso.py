# Memoria condivisa tra giro locale (PC) e giro cloud (GitHub Actions).
# Introdotta il 01/12/2026, resa identica per PC e cloud il 12/12/2026.
#
# Ogni file di stato esiste in due copie: quella locale (C:\TAR sul PC, il checkout del
# repository nel cloud) e quella nel repository GitHub. A ogni giro:
#   - si legge la copia locale e quella su GitHub e si usa la piu' recente
#     (campo "_salvato", ora UTC dell'ultima modifica del contenuto);
#   - alla fine si salva in locale (con stato_sicuro) e, se diversa, si ricarica su GitHub.
# Cosi' chi arriva secondo (PC o cloud) trova la novita' gia' registrata e non la rinotifica.
# Se GitHub non risponde si lavora solo in locale.
import base64
import copy
import json
import os
from datetime import datetime, timezone

import requests

import ga_config as cfg
import stato_sicuro

PROVA = False      # True: nessuna scrittura (ne' locale ne' GitHub)
_caricati = {}     # path locale -> {"firma", "remoto", "sha"}


def _senza_meta(d):
    if isinstance(d, dict):
        return {k: v for k, v in d.items() if k != "_salvato"}
    return d


def _firma(d):
    return json.dumps(_senza_meta(d), sort_keys=True, ensure_ascii=False)


def _url(nome_gh):
    return "https://api.github.com/repos/" + cfg.GH_REPO + "/contents/" + nome_gh


def _headers():
    return {"Authorization": "token " + cfg.GH_TOKEN, "Accept": "application/vnd.github.v3+json"}


def leggi_github(nome_gh):
    """Restituisce (dati, sha) oppure (None, None) se il file manca o GitHub non risponde."""
    if not cfg.GH_TOKEN or not cfg.GH_REPO:
        return None, None
    try:
        r = requests.get(_url(nome_gh), headers=_headers(), timeout=20)
        if r.status_code == 200:
            j = r.json()
            if j.get("content"):
                testo = base64.b64decode(j["content"]).decode("utf-8")
            else:   # file oltre 1 MB: l'API non include il contenuto
                testo = requests.get(j["download_url"], timeout=20).text
            return json.loads(testo), j.get("sha")
        if r.status_code != 404:
            print("[WARN] Lettura " + nome_gh + " da GitHub: " + str(r.status_code))
    except Exception as e:
        print("[WARN] Lettura " + nome_gh + " da GitHub: " + str(e))
    return None, None


def scrivi_github(nome_gh, dati, sha=None, messaggio=None):
    """Crea/aggiorna un file JSON su GitHub. Restituisce True, False, oppure None se
    il file e' cambiato nel frattempo (conflitto: rileggere e riprovare)."""
    if PROVA:
        print("[PROVA] non scrivo " + nome_gh + " su GitHub")
        return True
    if not cfg.GH_TOKEN or not cfg.GH_REPO:
        return False
    testo = json.dumps(dati, ensure_ascii=False, indent=2)
    payload = {"message": messaggio or ("Aggiorna " + nome_gh + " (" + cfg.ORIGINE + ")"),
               "content": base64.b64encode(testo.encode("utf-8")).decode("utf-8")}
    if sha:
        payload["sha"] = sha
    try:
        r = requests.put(_url(nome_gh), headers=_headers(), json=payload, timeout=30)
        if r.status_code in (200, 201):
            print("[OK] " + nome_gh + " pubblicato su GitHub")
            return True
        if r.status_code in (409, 422):
            return None
        print("[WARN] Pubblicazione " + nome_gh + ": " + str(r.status_code) + " " + r.text[:150])
    except Exception as e:
        print("[WARN] Pubblicazione " + nome_gh + ": " + str(e))
    return False


def carica(path, default):
    nome_gh = os.path.basename(path)
    locale, errore_locale = None, None
    if stato_sicuro.esiste(path):
        try:
            locale = stato_sicuro.carica(path)
        except RuntimeError as e:
            errore_locale = e
    remoto, sha = leggi_github(nome_gh)

    scelto = locale
    if remoto is not None and (locale is None or
                               str(remoto.get("_salvato", "")) > str(locale.get("_salvato", ""))):
        scelto = remoto
        print("[INFO] " + nome_gh + ": uso la copia su GitHub (salvata " +
              str(remoto.get("_salvato", "?")) + ")")
    if scelto is None:
        if errore_locale is not None:
            raise errore_locale          # meglio fermarsi che ripartire da zero
        scelto = copy.deepcopy(default)

    _caricati[path] = {"firma": _firma(scelto), "remoto": remoto, "sha": sha}
    return scelto


def salva(path, dati):
    nome_gh = os.path.basename(path)
    info = _caricati.get(path, {})
    if _firma(dati) != info.get("firma") or not dati.get("_salvato"):
        dati["_salvato"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if PROVA:
        print("[PROVA] non salvo " + nome_gh)
        return
    stato_sicuro.salva(path, dati)

    remoto = info.get("remoto")
    if remoto is not None and json.dumps(remoto, sort_keys=True, ensure_ascii=False) == \
            json.dumps(dati, sort_keys=True, ensure_ascii=False):
        return                          # GitHub ha gia' questa versione
    esito = scrivi_github(nome_gh, dati, info.get("sha"))
    if esito is None:                   # cambiato nel frattempo: riprova con lo sha nuovo
        _, sha = leggi_github(nome_gh)
        scrivi_github(nome_gh, dati, sha)


def scrivi_testo_github(percorso_rel, contenuto):
    """Crea un file di testo nel repository (copie dei provvedimenti). Se esiste gia'
    (salvato dall'altro giro) va bene cosi'."""
    if PROVA:
        return True
    if not cfg.GH_TOKEN or not cfg.GH_REPO:
        return False
    payload = {"message": "Copia " + percorso_rel.rsplit("/", 1)[-1] + " (" + cfg.ORIGINE + ")",
               "content": base64.b64encode(contenuto.encode("utf-8")).decode("utf-8")}
    try:
        r = requests.put(_url(percorso_rel), headers=_headers(), json=payload, timeout=30)
        if r.status_code in (200, 201):
            return True
        if r.status_code == 422:      # esiste gia'
            return True
        print("[WARN] Copia " + percorso_rel + ": " + str(r.status_code) + " " + r.text[:150])
    except Exception as e:
        print("[WARN] Copia " + percorso_rel + ": " + str(e))
    return False
