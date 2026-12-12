# Lettura delle pagine del sito giustizia-amministrativa.it (nuovo sito, dicembre 2026).
# Nessuna richiesta di rete qui: solo trasformazione dell'HTML in dati.
import html as _html
import re

# ------------------------------------------------------------
# Dettaglio ricorso
# ------------------------------------------------------------
TABELLE = {
    "parti": "appealPartiesTbl",
    "atti": "appealDocumentsTbl",
    "discussioni": "appealDiscussionsTbl",
    "provvedimenti_collegiali": "appealCollegialActTbl",
    "provvedimenti_monocratici": "appealMonocraticActTbl",
}
CAMPI = {
    "sezione": "valoreSezione",
    "data_deposito": "valoreDataDeposito",
    "tipo_ricorso": "valoreTipologiaRicorso",
    "oggetto": "valoreOggetto",
}


def pulisci(testo):
    testo = re.sub(r"<[^>]+>", "", testo)
    testo = _html.unescape(testo).replace("\xa0", " ")
    return re.sub(r"\s+", " ", testo).strip()


def ricorso_inesistente(pagina):
    """Il sito risponde cosi' quando il numero di ricorso non esiste."""
    return "[ERROR - detailException]" in pagina


def pagina_valida(pagina):
    return "Elenco parti del fascicolo" in pagina and not ricorso_inesistente(pagina)


def righe_tabella(pagina, id_tabella):
    """Righe della tabella con quell'id, nel formato storico 'cella | cella | ...'.

    La prima colonna del nuovo sito e' vuota (serve al layout per smartphone) e viene
    scartata, cosi' le righe restano identiche a quelle salvate con il vecchio sito.
    """
    m = re.search(r'<table[^>]*id="' + re.escape(id_tabella) + r'"[^>]*>(.*?)</table>',
                  pagina, re.DOTALL | re.IGNORECASE)
    if not m:
        return None
    corpo = re.search(r"<tbody[^>]*>(.*?)</tbody>", m.group(1), re.DOTALL | re.IGNORECASE)
    if not corpo:
        return []
    righe = []
    for riga in re.findall(r"<tr[^>]*>(.*?)</tr>", corpo.group(1), re.DOTALL | re.IGNORECASE):
        celle = [pulisci(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", riga, re.DOTALL | re.IGNORECASE)]
        if len(celle) > 1 and celle[0] == "":
            celle = celle[1:]
        if any(celle):
            righe.append(" | ".join(celle))
    return righe


def estrai_dettaglio(pagina, anno, numero, fonte=None):
    d = {"nrg": str(anno) + str(numero).zfill(6), "anno": anno, "numero": numero}
    if fonte:
        d["fonte"] = fonte
    for campo, id_html in CAMPI.items():
        m = re.search(r'id="' + id_html + r'"[^>]*>(.*?)<', pagina, re.DOTALL)
        d[campo] = pulisci(m.group(1)) if m else ""
    d["oggetto"] = d["oggetto"][:200]
    mancanti = []
    for sezione, id_tabella in TABELLE.items():
        righe = righe_tabella(pagina, id_tabella)
        if righe is None:
            mancanti.append(sezione)
            righe = []
        d[sezione] = righe
    if mancanti:
        # Struttura della pagina cambiata: meglio fermarsi che segnalare "rimossi" falsi
        raise ValueError("tabelle non trovate nella pagina: " + ", ".join(mancanti))
    return d


# ------------------------------------------------------------
# Intestazione del provvedimento: parti e avvocati
# ------------------------------------------------------------
# Fine dell'elenco delle parti: "per l'annullamento", "per la riforma", ... ovunque nella riga
_FINE_PARTI = re.compile(
    r"\bper\s+(?:l[’']\s*(?:annullamento|accertamento|ottemperanza|esecuzione|ottenimento)|"
    r"la\s+(?:riforma|declaratoria|revocazione|condanna|correzione|dichiarazione|sospensione)|"
    r"il\s+risarcimento|ottenere|quanto\s+riguarda)",
    re.IGNORECASE)
# Rete di sicurezza: frasi tipiche del corpo del provvedimento
_CORPO = re.compile(
    r"^(?:vist[oaie]\b|relatore\b|relatrice\b|udit[oaie]\b|considerat[oaie]\b|ritenut[oaie]\b|"
    r"rilevat[oaie]\b|premess[oaie]\b|osservat[oaie]\b|fatto\b|diritto\b|p\.\s*q\.\s*m|"
    r"per\s+questi\s+motivi|il\s+tribunale|il\s+consiglio\s+di\s+stato|ha\s+pronunciato|"
    r"\d+(?:\.\d+)*\.\s)", re.IGNORECASE)
_INTERVENTO = re.compile(r"^e\s+con\s+l[’']\s*intervento\s+(?:di|del(?:la|lo|l[’']|i|gli|le)?)?\s*"
                         r"(?:ad\s+(?:adiuvandum|opponendum)\s*:?\s*)?(?:di\s+|del(?:la|lo|i|gli|le)?\s+)?", re.IGNORECASE)
_PARTE_PLAUSIBILE = re.compile(r"in\s+persona|rappresentat|difes|costituit|s\.?\s?r\.?\s?l|s\.?\s?p\.?\s?a|"
                               r"s\.?\s?n\.?\s?c|s\.?\s?a\.?\s?s|comune|regione|ministero|signor|ente\b",
                               re.IGNORECASE)
_TESTATE = {
    "contro": "resistenti",
    "nei confronti": "controinteressati",
    "nei confronti di": "controinteressati",
}
_INIZIO = re.compile(r"\bpropost[oaie]\b\s*(?:(?:da(?:lla|llo|ll[’']|l|i|gli|lle)?)\b\s*:?)?\s*(.*)$", re.IGNORECASE | re.DOTALL)
_ARTICOLO = re.compile(
    r"^(?:(?:da(?:lla|llo|l|i|gli|lle)?|del(?:la|lo|i|gli|le)?|la|il|lo|i|gli|le)\s+|(?:dall|dell|l)[’']\s*)?"
    r"(?:(?:signor[ae]?|sig\.(?:ra)?|dott\.(?:ssa)?|societ[aà])\s+)?", re.IGNORECASE)
_FINE_NOME = re.compile(
    r",\s+(?=[a-zàèéìòù])|\s+titolare\b|\s+in\s+persona\b|,\s*(?:in\s+persona|rappresentat|non\s+costituit|con\s+domicilio|difes|in\s+proprio|"
    r"con\s+sede|corrente\s+in|c\.\s*f\.|p\.\s*iva|nella\s+qualit|quale\s|in\s+qualit)"
    r"|\s+\(|\s+non\s+costituit", re.IGNORECASE)
_AVVOCATI = re.compile(
    r"difes[oaie]\s+(?:anche\s+)?(?:in\s+proprio\s+e\s+)?"
    r"(?:da(?:ll[’']\s*|lla\s+|llo\s+|l\s+|i\s+|gli\s+|lle\s+)?)\s*"
    r"(?:avv(?:ocat[oaie]|\.)\s+)?"
    r"(.*?)(?=,\s*(?:con\s+domicili|domicili|elettivamente|presso)|\s+con\s+domicili|;|$)",
    re.IGNORECASE)


def testo_da_html(pagina):
    """Testo del provvedimento, una riga per paragrafo."""
    t = re.sub(r"<(style|script)[^>]*>.*?</\1>", " ", pagina, flags=re.DOTALL | re.IGNORECASE)
    t = re.sub(r"<br\s*/?>|</p>|</div>|</h\d>|</tr>|</li>", "\n", t, flags=re.IGNORECASE)
    t = re.sub(r"<[^>]+>", "", t)
    t = _html.unescape(t).replace("\xa0", " ")
    righe = [re.sub(r"[ \t\r\f\v]+", " ", r).strip() for r in t.split("\n")]
    return [r for r in righe if r]


def _avvocati(entita):
    m = _AVVOCATI.search(entita)
    if not m:
        return []
    elenco = m.group(1)
    elenco = re.sub(r"\s+(?:dell[’']\s*|della\s+)Avvocatura\s+regionale.*$", "", elenco, flags=re.IGNORECASE)
    if re.match(r"avvocatura", elenco, re.IGNORECASE):
        return [elenco.strip(" ,.")]
    nomi = re.split(r",\s*|\s+e\s+|\s+ed\s+", elenco)
    nomi = [re.sub(r"^avv(?:ocat[oaie]|\.)\s+", "", n.strip(" ,."), flags=re.IGNORECASE) for n in nomi]
    return [n for n in nomi if n and len(n) > 2]


def _entita(testo):
    testo = testo.strip(" ;,.")
    if not testo:
        return None
    intervento = None
    m = re.match(r"ad\s+(adiuvandum|opponendum)\s*:?\s*", testo, re.IGNORECASE)
    if m:
        intervento = "ad " + m.group(1).lower()
        testo = testo[m.end():]
    m = _FINE_NOME.search(testo)
    nome = testo[:m.start()] if m else testo
    nome = _ARTICOLO.sub("", nome).strip(" ,;")
    if re.search(r"omissis", nome, re.IGNORECASE):
        nome = "Omissis"
    if not nome:
        return None
    e = {"nome": nome[:160], "avvocati": _avvocati(testo)}
    if re.search(r"non\s+costituit", testo, re.IGNORECASE):
        e["non_costituito"] = True
    if intervento:
        e["intervento"] = intervento
    return e


VERSIONE_PARTI = 2


def estrai_parti(pagina):
    """Dall'HTML di un provvedimento restituisce
    {"ricorrenti": [...], "resistenti": [...], "controinteressati": [...]},
    ogni elemento {"nome": ..., "avvocati": [...], ("non_costituito": True)}.
    Restituisce None se l'intestazione non e' riconosciuta."""
    righe = testo_da_html(pagina)
    sezioni = {"ricorrenti": [], "resistenti": [], "controinteressati": [], "intervenienti": []}
    corrente = None
    for n, riga in enumerate(righe):
        if corrente is None:
            # L'inizio e' solo nella riga "sul ricorso numero di registro generale ..."
            if not re.search(r"registro\s+generale", riga, re.IGNORECASE):
                continue
            m = _INIZIO.search(riga)
            if not m:
                continue
            corrente = "ricorrenti"
            riga = m.group(1)
            if not riga.strip():
                continue
        else:
            chiave = riga.lower().strip(" :;,")
            if chiave in _TESTATE:
                corrente = _TESTATE[chiave]
                continue
            if _CORPO.match(riga):
                break
            m = _INTERVENTO.match(riga)
            if m:
                corrente = "intervenienti"
                riga = riga[m.end():]
        fine = _FINE_PARTI.search(riga)
        if fine:
            resto = riga[:fine.start()]
            # Es. "Ricorso in data 30/5/2025 e motivi aggiunti ... per l'annullamento": non e' una parte
            if resto.strip() and _PARTE_PLAUSIBILE.search(resto):
                sezioni[corrente].append(resto)
            break
        sezioni[corrente].append(riga)
    if corrente is None:
        return None
    risultato = {}
    for ruolo, pezzi in sezioni.items():
        testo = " ".join(pezzi)
        risultato[ruolo] = [e for e in (_entita(x) for x in testo.split(";")) if e]
    if not risultato["ricorrenti"]:
        return None
    if not risultato["intervenienti"]:
        del risultato["intervenienti"]
    # Controllo di plausibilita': un nome di parte non e' una frase lunga
    for ruolo in risultato:
        if any(len(e["nome"]) > 140 for e in risultato[ruolo]):
            return None
    risultato["versione"] = VERSIONE_PARTI
    return risultato


# ------------------------------------------------------------
# Copia leggibile del provvedimento (salvata su GitHub e sul PC)
# ------------------------------------------------------------
_STILE_COPIA = """
body{font-family:Georgia,'Times New Roman',serif;font-size:17px;line-height:1.55;color:#1c1c1e;
max-width:760px;margin:0 auto;padding:18px 18px 60px;background:#fff;}
@media (prefers-color-scheme:dark){body{background:#1c1c1e;color:#f2f2f7;}a{color:#64a8ff;}}
p{margin:0 0 .7em;} p.c{text-align:center;font-weight:600;} h1,h2,h3{font-size:1.05em;text-align:center;margin:1em 0 .5em;}
table{border-collapse:collapse;margin:.6em 0;} td{padding:2px 8px;vertical-align:top;}
.fonte{font-family:-apple-system,system-ui,sans-serif;font-size:13px;color:#8e8e93;border-bottom:1px solid #d1d1d6;
padding-bottom:10px;margin-bottom:18px;}
"""


def copia_pulita(pagina, titolo, url_ufficiale, scaricato_il):
    """HTML autonomo e leggero: senza stili originali, immagini e script."""
    m = re.search(r"<body[^>]*>(.*)</body>", pagina, re.DOTALL | re.IGNORECASE)
    corpo = m.group(1) if m else pagina
    corpo = re.sub(r"<(style|script|noscript)[^>]*>.*?</\1>", "", corpo, flags=re.DOTALL | re.IGNORECASE)
    corpo = re.sub(r"<figure[^>]*>.*?</figure>|<img[^>]*>|<link[^>]*>|<meta[^>]*>", "", corpo,
                   flags=re.DOTALL | re.IGNORECASE)
    # Titoli e intestazioni centrate (contro, nei confronti, ...) restano centrati
    corpo = re.sub(r"<p\s+class=\"(?:contro|center|repubblica|intestazione|sezione|sezioneGrande|innome|"
                   r"court|republic|pronouncement|popolo-centro)\"", "<p data-c", corpo, flags=re.IGNORECASE)
    corpo = re.sub(r"\s(?:class|style|id|lang|align|width|height)=(\"[^\"]*\"|'[^']*')", "", corpo,
                   flags=re.IGNORECASE)
    corpo = corpo.replace("<p data-c", "<p class=\"c\"")
    corpo = re.sub(r"<(/?)(?:main|article|section|span|font|div)[^>]*>", "", corpo, flags=re.IGNORECASE)
    corpo = re.sub(r"\n\s*\n+", "\n", corpo)
    return ("<!DOCTYPE html>\n<html lang=\"it\"><head><meta charset=\"utf-8\">"
            "<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">"
            "<title>" + _html.escape(titolo) + "</title><style>" + _STILE_COPIA + "</style></head><body>\n"
            "<div class=\"fonte\">" + _html.escape(titolo) + " · copia del " + _html.escape(scaricato_il) +
            " dal <a href=\"" + _html.escape(url_ufficiale) + "\">sito della Giustizia amministrativa</a></div>\n"
            + corpo.strip() + "\n</body></html>\n")
