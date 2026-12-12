# ============================================================
# Monitoraggio TAR FVG / Consiglio di Stato - programma unico (dal 12/12/2026)
# ============================================================
# Gira identico sul PC (C:\TAR, ogni 5 minuti) e su GitHub Actions.
# Sostituisce monitor_tar.py, monitor_ricorsi.py, monitor_cds.py, push_dashboard.py
# e le tre versioni _gh.py.
#
# Uso:
#   python ga_monitor.py           giro normale
#   python ga_monitor.py --prova   legge il sito e mostra cosa farebbe, senza inviare
#                                  Telegram e senza salvare nulla
import html
import io
import os
import sys
import traceback
from datetime import datetime, timedelta

import requests

import ga_config as cfg
import ga_parsing
import ga_sito
import stato_condiviso
from ga_sito import ErroreSito

PROVA = "--prova" in sys.argv
stato_condiviso.PROVA = PROVA

SEZIONI = ["parti", "atti", "discussioni", "provvedimenti_collegiali", "provvedimenti_monocratici"]
NOMI_SEZIONI = {
    "parti": "Elenco parti",
    "atti": "Atti depositati",
    "discussioni": "Discussioni",
    "provvedimenti_collegiali": "Provvedimenti collegiali",
    "provvedimenti_monocratici": "Provvedimenti monocratici",
}
ETICHETTA = {"TAR": "TAR Friuli", "CdS": "CdS"}


# ------------------------------------------------------------
# Utilita'
# ------------------------------------------------------------
def adesso():
    if cfg.IN_CLOUD:
        try:
            from zoneinfo import ZoneInfo
            return datetime.now(ZoneInfo("Europe/Rome")).replace(tzinfo=None)
        except Exception:
            return datetime.utcnow() + timedelta(hours=1)
    return datetime.now()


def ora_str():
    return adesso().strftime("%d/%m/%Y %H:%M")


def e(t):
    return html.escape(str(t if t is not None else ""), quote=False)


def num_breve(n):
    """'202600623' -> '623/2026'."""
    n = str(n or "")
    if len(n) >= 5 and n[:4].isdigit():
        return str(int(n[4:] or 0)) + "/" + n[:4]
    return n


def chiave_provv(p):
    return str(p.get("nrgFascicolo", "")) + "_" + str(p.get("numProvvedimento", ""))


def data_ordinabile(s):
    try:
        return datetime.strptime(s, "%d/%m/%Y")
    except Exception:
        return datetime.min


class Tee(io.TextIOBase):
    """Scrive sia a video sia nel file di log (sul PC l'output del task non si vede)."""
    def __init__(self, *flussi):
        self.flussi = flussi

    def write(self, s):
        for f in self.flussi:
            try:
                f.write(s)
                f.flush()
            except Exception:
                pass
        return len(s)


def apri_log():
    if cfg.IN_CLOUD:
        return
    p = cfg.percorso("monitor_prova.log" if PROVA else "monitor.log")
    try:
        if PROVA and os.path.exists(p):
            os.remove(p)
        if os.path.exists(p) and os.path.getsize(p) > 2_000_000:
            with open(p, "rb") as f:
                f.seek(-500_000, os.SEEK_END)
                coda = f.read()
            with open(p, "wb") as f:
                f.write(coda)
        log = open(p, "a", encoding="utf-8")
        sys.stdout = Tee(sys.__stdout__, log)
        sys.stderr = Tee(sys.__stderr__, log)
    except Exception as ex:
        print("[WARN] log non disponibile: " + str(ex))


# ------------------------------------------------------------
# Telegram
# ------------------------------------------------------------
def telegram(messaggio):
    """Invia un messaggio (HTML). Lo spezza se supera il limite di Telegram."""
    pezzi, corrente = [], ""
    for riga in messaggio.split("\n"):
        if len(corrente) + len(riga) + 1 > 3900 and corrente:
            pezzi.append(corrente)
            corrente = ""
        corrente += riga + "\n"
    if corrente.strip():
        pezzi.append(corrente)
    for pezzo in pezzi:
        if PROVA or not cfg.TELEGRAM_TOKEN:
            print("[TELEGRAM" + (" - PROVA" if PROVA else " - token mancante") + "]\n" + pezzo)
            continue
        try:
            r = requests.post("https://api.telegram.org/bot" + cfg.TELEGRAM_TOKEN + "/sendMessage",
                              json={"chat_id": cfg.TELEGRAM_CHAT_ID, "text": pezzo,
                                    "parse_mode": "HTML", "disable_web_page_preview": True},
                              timeout=15)
            if r.status_code != 200:
                # Riprova senza formattazione (es. HTML non accettato)
                r = requests.post("https://api.telegram.org/bot" + cfg.TELEGRAM_TOKEN + "/sendMessage",
                                  json={"chat_id": cfg.TELEGRAM_CHAT_ID,
                                        "text": html.unescape(ga_parsing.pulisci(pezzo))},
                                  timeout=15)
            r.raise_for_status()
            print("[OK] Notifica Telegram inviata")
        except Exception as ex:
            print("[ERRORE] Telegram: " + str(ex))


# ------------------------------------------------------------
# 1. Tutti i provvedimenti TAR FVG degli ultimi giorni
# ------------------------------------------------------------
def formatta_provvedimento(p, monitorati):
    nrg = str(p.get("nrgFascicolo", ""))
    stella = "⭐ " if nrg in monitorati else ""
    r = stella + "<b>Ric. " + e(num_breve(nrg)) + "</b> · " + e(p.get("tipoProvvedimento", "")) + \
        " n. " + e(num_breve(p.get("numProvvedimento"))) + " del " + e(p.get("dataPubblicazione", "")) + "\n"
    if p.get("parte"):
        r += "Parte: " + e(p["parte"]) + "\n"
    if (p.get("esito") or "").strip():
        r += "Esito: " + e(p["esito"].strip()) + "\n"
    if p.get("nomeFile"):
        r += '<a href="' + e(ga_sito.url_testo("TAR", nrg, p["nomeFile"])) + '">📄 Leggi il testo</a>\n'
    return r


def giro_provvedimenti_tar(stato, monitorati):
    oggi = adesso().date()
    dal = (oggi - timedelta(days=cfg.GIORNI_FINESTRA)).strftime("%Y-%m-%d")
    al = oggi.strftime("%Y-%m-%d")
    elenchi = {}
    for tipo, chiave in (("COLLEGIALE", "collegiale"), ("MONOCRATICO", "monocratico")):
        lista = ga_sito.provvedimenti("TAR", tipo, dal, al)
        print("[INFO] Provvedimenti TAR %s dal %s: %d" % (tipo.lower(), dal, len(lista)))
        visti = set(stato.get(chiave, []))
        nuovi = [p for p in lista if p.get("nrgFascicolo") and chiave_provv(p) not in visti]
        if nuovi:
            nuovi.sort(key=lambda p: (str(p.get("nrgFascicolo")) not in monitorati,
                                      -data_ordinabile(p.get("dataPubblicazione", "")).toordinal()))
            msg = "🔔 <b>TAR Friuli – nuovi provvedimenti " + ("collegiali" if tipo == "COLLEGIALE" else "monocratici") + \
                  "</b>\nRilevati il " + ora_str() + "\n\n" + "\n".join(formatta_provvedimento(p, monitorati) for p in nuovi) + \
                  "\nℹ️ Il sito pubblica i testi con qualche minuto di ritardo: per i ricorsi monitorati (⭐) " \
                  "ti avviso quando sono leggibili."
            telegram(msg)
        stato[chiave] = [chiave_provv(p) for p in lista if p.get("nrgFascicolo")]
        elenchi[chiave] = lista
    stato["versione"] = 2
    return elenchi.get("collegiale", []), elenchi.get("monocratico", [])


# ------------------------------------------------------------
# 2. Ricorsi monitorati (TAR e CdS) + arricchimento dai provvedimenti
# ------------------------------------------------------------
def retrodata_udienze(voce):
    """Un'udienza che ha gia' un esito si e' svolta alla sua data: se e' stata rilevata
    dopo (es. monitoraggio fermo), il momento dell'evento diventa la data dell'udienza."""
    ts = voce.get("ts_eventi") or {}
    for riga in voce.get("discussioni", []):
        campi = [c.strip() for c in riga.split("|")]
        if riga not in ts or len(campi) < 3 or not campi[2]:
            continue
        udienza, rilevata = data_ordinabile(campi[0]), data_ordinabile(ts[riga].split(" ")[0])
        if udienza != datetime.min and rilevata > udienza:
            ts[riga] = campi[0] + " 23:59"


def confronta(vecchio, nuovo):
    diff = []
    for sez in SEZIONI:
        vecchi, nuovi = set(vecchio.get(sez, [])), set(nuovo.get(sez, []))
        aggiunti, rimossi = sorted(nuovi - vecchi), sorted(vecchi - nuovi)
        if aggiunti:
            diff.append((sez, "+", aggiunti))
        if rimossi:
            diff.append((sez, "-", rimossi))
    return diff


def sospetto(vecchio, nuovo):
    """Una sezione piena che diventa vuota di colpo e' quasi sempre un errore di lettura
    (e' successo con il bug di novembre): in quel caso non si notifica nulla."""
    for sez in ("parti", "atti"):
        if vecchio.get(sez) and not nuovo.get(sez):
            return sez
    return None


def testi_del_ricorso(sede, anno, numero):
    nrg = ga_sito.nrg_breve(anno, numero)
    lista = ga_sito.provvedimenti(sede, nrg=nrg)
    testi = []
    for p in lista:
        if str(p.get("nrgFascicolo")) != nrg:
            continue
        testi.append({
            "num": num_breve(p.get("numProvvedimento")),
            "tipo": p.get("tipoProvvedimento", ""),
            "data": p.get("dataPubblicazione", ""),
            "esito": (p.get("esito") or "").strip(),
            "file": p.get("nomeFile", ""),
            "url": ga_sito.url_testo(sede, nrg, p["nomeFile"]) if p.get("nomeFile") else "",
        })
    testi.sort(key=lambda t: (data_ordinabile(t["data"]), t["num"]), reverse=True)
    return testi


# Testi scaricati in questo giro (evita di scaricare due volte lo stesso file)
_pagine = {}
COPIE_PER_GIRO = 8
_copie_fatte = [0]


def scrivi_copia(percorso_rel, contenuto):
    """Salva la copia in locale (C:\\TAR\\testi o checkout) e nel repository GitHub."""
    if PROVA:
        print("[PROVA] non salvo la copia " + percorso_rel)
        return True
    locale = os.path.join(cfg.CARTELLA_DATI, *percorso_rel.split("/"))
    os.makedirs(os.path.dirname(locale), exist_ok=True)
    with open(locale, "w", encoding="utf-8") as f:
        f.write(contenuto)
    return stato_condiviso.scrivi_testo_github(percorso_rel, contenuto)


def salva_copie(sede, anno, numero, testi):
    """Scarica i testi non ancora copiati. Restituisce i testi appena copiati."""
    nrg = ga_sito.nrg_breve(anno, numero)
    nuovi = []
    for t in testi:
        if t.get("copia") or not t.get("file"):
            continue
        if _copie_fatte[0] >= COPIE_PER_GIRO and not t.get("avvisa"):
            continue
        try:
            pagina = _pagine.get(t["file"]) or ga_sito.testo_provvedimento(sede, nrg, t["file"])
        except ga_sito.TestoNonDisponibile:
            print("[INFO] %s %s/%s: testo %s non ancora pubblicato" % (sede, numero, anno, t["file"]))
            continue
        except Exception as ex:
            print("[WARN] %s %s/%s: testo %s: %s" % (sede, numero, anno, t["file"], ex))
            continue
        _pagine[t["file"]] = pagina
        titolo = "%s n. %s del %s – Ric. %s/%s %s" % (t["tipo"].capitalize(), t["num"], t["data"],
                                                      numero, anno, "TAR FVG" if sede == "TAR" else "Consiglio di Stato")
        rel = "testi/%s_%s_%s.html" % (sede, nrg, t["file"].rsplit(".", 1)[0])
        if scrivi_copia(rel, ga_parsing.copia_pulita(pagina, titolo, t["url"], ora_str())):
            t["copia"] = rel
            _copie_fatte[0] += 1
            nuovi.append(t)
            print("[INFO] %s %s/%s: copia salvata %s" % (sede, numero, anno, rel))
    return nuovi


def avvisa_testi_arrivati(sede, anno, numero, appena_copiati):
    for t in appena_copiati:
        if t.pop("avvisa", None):
            telegram("📄 <b>" + ETICHETTA[sede] + " – testo disponibile, ricorso " + str(numero) + "/" + str(anno) +
                     "</b>\n" + e(t["tipo"].capitalize()) + " n. " + e(t["num"]) + " del " + e(t["data"]) + "\n" +
                     '<a href="' + e(t["url"]) + '">Leggi il testo</a>')


def aggiorna_parti(sede, anno, numero, voce, testi):
    """Legge parti e avvocati dal provvedimento piu' recente (solo se e' cambiato)."""
    attuale = voce.get("parti_avvocati") or {}
    candidati = [t for t in testi if t.get("file")]
    if not candidati or (attuale.get("file") == candidati[0]["file"] and
                         attuale.get("versione") == ga_parsing.VERSIONE_PARTI):
        return
    nrg = ga_sito.nrg_breve(anno, numero)
    for t in candidati[:3]:
        try:
            pagina = _pagine.get(t["file"]) or ga_sito.testo_provvedimento(sede, nrg, t["file"])
            _pagine[t["file"]] = pagina
            parti = ga_parsing.estrai_parti(pagina)
        except Exception as ex:
            print("[WARN] Testo %s di %s/%s: %s" % (t["file"], numero, anno, ex))
            continue
        if parti:
            parti["fonte"] = t["tipo"].capitalize() + " n. " + t["num"] + " del " + t["data"]
            parti["file"] = t["file"]
            voce["parti_avvocati"] = parti
            print("[INFO] %s %s/%s: parti e avvocati letti da %s" % (sede, numero, anno, parti["fonte"]))
            return


def link_nuovi_provvedimenti(righe, testi):
    out = []
    for riga in righe:
        campi = [c.strip() for c in riga.split("|")]
        tipo = campi[0] if campi else ""
        data = campi[2] if len(campi) > 2 else ""
        for t in testi:
            if not (t["url"] and t["tipo"] == tipo and t["data"] == data):
                continue
            if t.get("copia"):
                out.append('<a href="' + e(t["url"]) + '">📄 Leggi ' + e(tipo.lower()) + " n. " + e(t["num"]) + "</a>")
            else:
                t["avvisa"] = True
                out.append("⏳ " + e(tipo.capitalize()) + " n. " + e(t["num"]) +
                           ": testo non ancora pubblicato sul sito, ti avviso appena è leggibile")
    return out


# Versione della lettura delle pagine. Il vecchio script TAR non leggeva mai i
# provvedimenti monocratici (cercava "INDIETRO" in maiuscolo, la pagina scrive "Indietro"):
# al primo giro della nuova lettura quelli gia' esistenti si registrano senza notificarli.
VERSIONE_LETTURA = 2
SILENZIOSE_AL_PRIMO_GIRO = ("provvedimenti_monocratici",)


def controlla_ricorso(sede, anno, numero, stato):
    """Restituisce True se ci sono state variazioni. Solleva ErroreSito."""
    chiave = str(anno) + "_" + str(numero)
    nuovo = ga_sito.dettaglio_ricorso(sede, anno, numero)
    if nuovo is None:
        raise ErroreSito("ricorso %s %s/%s non trovato sul sito" % (sede, numero, anno))
    monitorati = stato.setdefault("ricorsi_monitorati", {})
    vecchio = monitorati.get(chiave)
    # L'elenco dei testi si rilegge solo se il numero di provvedimenti e' cambiato
    # (o se manca): evita decine di richieste in piu' al sito a ogni giro.
    n_provv = len(nuovo.get("provvedimenti_collegiali", [])) + len(nuovo.get("provvedimenti_monocratici", []))
    if vecchio is not None and "testi" in vecchio and len(vecchio["testi"]) == n_provv:
        testi = vecchio["testi"]
    else:
        testi = testi_del_ricorso(sede, anno, numero)
        precedenti = {t.get("file"): t for t in (vecchio or {}).get("testi", [])}
        for t in testi:
            for campo in ("copia", "avvisa"):
                if campo in precedenti.get(t["file"], {}):
                    t[campo] = precedenti[t["file"]][campo]
    appena_copiati = salva_copie(sede, anno, numero, testi)

    if vecchio is None:
        nuovo["testi"] = testi
        aggiorna_parti(sede, anno, numero, nuovo, testi)
        monitorati[chiave] = nuovo
        print("[INFO] %s %s/%s: stato iniziale salvato" % (sede, numero, anno))
        return False

    variato = False
    diff = confronta(vecchio, nuovo)
    silenziose = []
    if stato.get("versione_lettura") != VERSIONE_LETTURA:
        silenziose = [d for d in diff if d[0] in SILENZIOSE_AL_PRIMO_GIRO and d[1] == "+"]
        diff = [d for d in diff if d not in silenziose]
        for sez, _, righe in silenziose:
            print("[INFO] %s %s/%s: registrati senza notifica %d %s gia' esistenti" %
                  (sede, numero, anno, len(righe), NOMI_SEZIONI[sez].lower()))
    sez_sospetta = sospetto(vecchio, nuovo)
    if diff and sez_sospetta:
        print("[WARN] %s %s/%s: sezione '%s' vuota all'improvviso, ignoro questo giro" %
              (sede, numero, anno, sez_sospetta))
        diff = []
    if diff:
        variato = True
        ora = ora_str()
        msg = "🔔 <b>" + ETICHETTA[sede] + " – variazione ricorso " + str(numero) + "/" + str(anno) + \
              "</b>\nRilevata il " + ora + "\n"
        for sez, segno, righe in diff:
            msg += "\n" + ("➕ " if segno == "+" else "➖ ") + NOMI_SEZIONI[sez] + \
                   (" - Aggiunto:\n" if segno == "+" else " - Rimosso:\n")
            msg += "\n".join("  • " + e(r) for r in righe) + "\n"
            if segno == "+" and sez.startswith("provvedimenti"):
                link = link_nuovi_provvedimenti(righe, testi)
                if link:
                    msg += "\n".join(link) + "\n"
        telegram(msg)
        ts_eventi = dict(vecchio.get("ts_eventi", {}))
        for sez in ["atti", "discussioni", "provvedimenti_collegiali", "provvedimenti_monocratici"]:
            if any(x[0] == sez for x in silenziose):
                continue
            vecchi = set(vecchio.get(sez, []))
            for r in nuovo.get(sez, []):
                if r not in vecchi:
                    ts_eventi[r] = ora
        voce = dict(vecchio)
        voce.update(nuovo)
        voce["ts_eventi"] = ts_eventi
        voce["data_rilevazione"] = ora
        print("[INFO] %s %s/%s: %d variazioni" % (sede, numero, anno, len(diff)))
    else:
        voce = dict(vecchio)
        for sez, _, _ in silenziose:
            voce[sez] = nuovo[sez]
        if not silenziose:
            print("[INFO] %s %s/%s: nessuna variazione" % (sede, numero, anno))
    # Testi arrivati ora per provvedimenti notificati in un giro precedente
    avvisa_testi_arrivati(sede, anno, numero, [t for t in appena_copiati if t.get("avvisa")])
    retrodata_udienze(voce)
    voce["testi"] = testi
    aggiorna_parti(sede, anno, numero, voce, testi)
    monitorati[chiave] = voce
    return variato


def cerca_nuovi_ricorsi(stato):
    ultimo = int(stato.get("ultimo_numero", 0))
    trovati = 0
    for _ in range(20):
        prossimo = ultimo + 1
        d = ga_sito.dettaglio_ricorso("TAR", cfg.ANNO_NUOVI, prossimo)
        if d is None:
            print("[INFO] Ricorso %d/%d non ancora presente" % (prossimo, cfg.ANNO_NUOVI))
            break
        trovati += 1
        ultimo = prossimo
        msg = "🆕 <b>TAR Friuli – nuovo ricorso " + str(prossimo) + "/" + str(cfg.ANNO_NUOVI) + \
              "</b>\nRilevato il " + ora_str() + "\n\n"
        msg += "NRG: " + e(d["nrg"]) + " | Sezione: " + e(d["sezione"]) + "\n"
        msg += "Data deposito: " + e(d["data_deposito"]) + "\n"
        msg += "Tipo: " + e(d["tipo_ricorso"]) + "\n"
        msg += "Oggetto: " + e(d["oggetto"]) + "\n"
        telegram(msg)
    stato["ultimo_numero"] = ultimo
    return trovati


# ------------------------------------------------------------
# 3. Dati per la web app (dashboard_data.json)
# ------------------------------------------------------------
def unisci(*liste):
    visti = {}
    for lista in liste:
        for p in lista or []:
            if isinstance(p, dict) and p.get("nrgFascicolo"):
                visti[chiave_provv(p)] = p
    return list(visti.values())


def pubblica_dashboard(stato_tar, stato_cds, coll, mono, variato):
    import stato_sicuro
    for tentativo in range(3):
        dati_gh, sha = stato_condiviso.leggi_github("dashboard_data.json")
        locale = {}
        if stato_sicuro.esiste(cfg.DASHBOARD_LOCALE):
            try:
                locale = stato_sicuro.carica(cfg.DASHBOARD_LOCALE)
            except Exception:
                locale = {}
        dati = dict(dati_gh) if dati_gh else dict(locale)
        dati["ricorsi_monitorati"] = list(stato_tar.get("ricorsi_monitorati", {}).values())
        dati["cds_ricorsi_monitorati"] = list(stato_cds.get("ricorsi_monitorati", {}).values())
        dati["ultimo_ricorso"] = stato_tar.get("ultimo_numero", 0)
        dati["anno_nuovi"] = cfg.ANNO_NUOVI
        for campo, nuovi in (("provvedimenti_collegiali", coll), ("provvedimenti_monocratici", mono)):
            dati[campo] = unisci((dati_gh or {}).get(campo), locale.get(campo), nuovi)
        ora = ora_str()
        dati["ultimo_aggiornamento"] = ora
        dati["ultimo_controllo"] = ora
        if variato:
            dati["ultima_variazione"] = ora
        dati["versione_monitor"] = "2026-12-12"
        if PROVA:
            print("[PROVA] dashboard: %d ricorsi TAR, %d CdS, %d collegiali, %d monocratici" % (
                len(dati["ricorsi_monitorati"]), len(dati["cds_ricorsi_monitorati"]),
                len(dati["provvedimenti_collegiali"]), len(dati["provvedimenti_monocratici"])))
            return
        stato_sicuro.salva(cfg.DASHBOARD_LOCALE, dati)
        esito = stato_condiviso.scrivi_github(
            "dashboard_data.json", dati, sha,
            "Aggiorna dashboard (" + cfg.ORIGINE + ") [" + ora + "]")
        if esito is not None:
            return
        print("[INFO] dashboard cambiata nel frattempo su GitHub, riprovo")


# ------------------------------------------------------------
# 4. Salute del monitoraggio: avviso se il sito non si legge piu'
# ------------------------------------------------------------
def aggiorna_salute(errori):
    salute = stato_condiviso.carica(cfg.STATO_SALUTE, {"errori_consecutivi": 0, "avviso_inviato": False})
    soglia = cfg.SOGLIA_ERRORI.get(cfg.ORIGINE, 6)
    if errori:
        salute["errori_consecutivi"] = int(salute.get("errori_consecutivi", 0)) + 1
        salute["ultimo_errore"] = errori[0][:300]
        if salute["errori_consecutivi"] >= soglia and not salute.get("avviso_inviato"):
            telegram("⚠️ <b>Monitoraggio TAR (" + cfg.ORIGINE + "): non riesco a leggere il sito</b>\n"
                     "Giri falliti di fila: " + str(salute["errori_consecutivi"]) + "\n"
                     "Ultimo errore: " + e(errori[0][:300]) + "\n\n"
                     "Possibile modifica del sito giustizia-amministrativa.it o sito non raggiungibile. "
                     "Ti avviso di nuovo quando torna a funzionare.")
            salute["avviso_inviato"] = True
    else:
        if salute.get("avviso_inviato"):
            telegram("✅ <b>Monitoraggio TAR (" + cfg.ORIGINE + ")</b>: il sito si legge di nuovo correttamente.")
        salute["errori_consecutivi"] = 0
        salute["avviso_inviato"] = False
        salute.pop("ultimo_errore", None)
    stato_condiviso.salva(cfg.STATO_SALUTE, salute)


# ------------------------------------------------------------
# Giro completo
# ------------------------------------------------------------
def main():
    apri_log()
    print("\n[INFO] ===== Giro %s del %s%s =====" % (cfg.ORIGINE, ora_str(), " (PROVA)" if PROVA else ""))
    errori = []
    variato = False

    stato_provv = stato_condiviso.carica(cfg.STATO_PROVV, {"collegiale": [], "monocratico": []})
    stato_tar = stato_condiviso.carica(cfg.STATO_TAR, {"ultimo_numero": 0, "ricorsi_monitorati": {}})
    stato_cds = stato_condiviso.carica(cfg.STATO_CDS, {"ricorsi_monitorati": {}})
    monitorati_nrg = {ga_sito.nrg_breve(a, n) for a, n in cfg.RICORSI_TAR}

    # 1. Provvedimenti TAR
    coll, mono = [], []
    try:
        coll, mono = giro_provvedimenti_tar(stato_provv, monitorati_nrg)
        stato_condiviso.salva(cfg.STATO_PROVV, stato_provv)
    except Exception as ex:
        errori.append("provvedimenti TAR: " + str(ex))
        print("[ERRORE] provvedimenti TAR: " + str(ex))

    # 2. Ricorsi TAR: nuovi + monitorati
    try:
        if cerca_nuovi_ricorsi(stato_tar):
            variato = True
    except Exception as ex:
        print("[WARN] ricerca nuovi ricorsi: " + str(ex))
    falliti = 0
    for anno, numero in cfg.RICORSI_TAR:
        try:
            variato = controlla_ricorso("TAR", anno, numero, stato_tar) or variato
        except Exception as ex:
            falliti += 1
            print("[ERRORE] TAR %s/%s: %s" % (numero, anno, ex))
            if not isinstance(ex, ErroreSito):
                traceback.print_exc()
            if falliti == 1:
                errori.append("ricorso TAR %s/%s: %s" % (numero, anno, ex))
    if falliti == 0:
        stato_tar["versione_lettura"] = VERSIONE_LETTURA
    stato_condiviso.salva(cfg.STATO_TAR, stato_tar)

    # 3. Ricorsi CdS monitorati
    falliti_cds = 0
    for anno, numero in cfg.RICORSI_CDS:
        try:
            variato = controlla_ricorso("CdS", anno, numero, stato_cds) or variato
        except Exception as ex:
            falliti += 1
            falliti_cds += 1
            print("[ERRORE] CdS %s/%s: %s" % (numero, anno, ex))
            if not isinstance(ex, ErroreSito):
                traceback.print_exc()
            if not any(x.startswith("ricorso") for x in errori):
                errori.append("ricorso CdS %s/%s: %s" % (numero, anno, ex))
    if falliti_cds == 0:
        stato_cds["versione_lettura"] = VERSIONE_LETTURA
    stato_condiviso.salva(cfg.STATO_CDS, stato_cds)

    totale = len(cfg.RICORSI_TAR) + len(cfg.RICORSI_CDS)
    errori_gravi = [x for x in errori if x.startswith("provvedimenti")]
    if falliti * 2 > totale:
        errori_gravi += [x for x in errori if x.startswith("ricorso")]

    # 4. Web app
    try:
        pubblica_dashboard(stato_tar, stato_cds, coll, mono, variato)
    except Exception as ex:
        print("[ERRORE] dashboard: " + str(ex))
        traceback.print_exc()

    # 5. Salute
    try:
        aggiorna_salute(errori_gravi)
    except Exception as ex:
        print("[WARN] salute: " + str(ex))

    print("[INFO] Fine giro: %s, ricorsi non letti %d/%d%s" % (
        "con variazioni" if variato else "nessuna variazione", falliti, totale,
        (", ERRORI: " + " | ".join(errori_gravi)) if errori_gravi else ""))
    return 1 if errori_gravi else 0


INTERVALLO_MINIMO = 240   # secondi


def con_blocco():
    """Un solo giro alla volta sul PC: il task di Windows a volte parte piu' volte
    ravvicinate e due giri sovrapposti potrebbero inviare notifiche doppie."""
    if cfg.IN_CLOUD or PROVA:
        return main()
    blocco = cfg.percorso("monitor.lock")
    try:
        if os.path.exists(blocco) and (datetime.now().timestamp() - os.path.getmtime(blocco)) > 900:
            os.remove(blocco)           # blocco rimasto da un giro interrotto
        fd = os.open(blocco, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        print("[INFO] Un altro giro e' in corso, esco")
        return 0
    try:
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        # Intervallo minimo tra due giri (il task di Windows parte piu' spesso del previsto)
        ultimo = cfg.percorso("monitor.ultimo_giro")
        if os.path.exists(ultimo) and datetime.now().timestamp() - os.path.getmtime(ultimo) < INTERVALLO_MINIMO:
            return 0
        risultato = main()
        with open(ultimo, "w") as f:
            f.write(ora_str())
        return risultato
    finally:
        try:
            os.remove(blocco)
        except OSError:
            pass


if __name__ == "__main__":
    sys.exit(con_blocco())
