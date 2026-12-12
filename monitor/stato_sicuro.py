# Lettura/scrittura sicura dei file JSON di stato (usato dagli script locali in C:\TAR).
# - Scrittura "atomica": prima su file temporaneo, verificato, poi rinominato. Un file non resta mai a meta'.
# - Prima di sostituire un file valido ne tiene una copia di riserva (<file>.bak).
# - In lettura, se il file e' illeggibile (vuoto, azzerato, corrotto) usa la copia di riserva.
import json
import os
import shutil


def _leggi(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def esiste(path):
    return os.path.exists(path) or os.path.exists(path + ".bak")


def carica(path):
    errori = []
    for p in (path, path + ".bak"):
        if os.path.exists(p):
            try:
                dati = _leggi(p)
                if p != path:
                    print("[WARN] " + os.path.basename(path) + " illeggibile, uso la copia di riserva (.bak)")
                return dati
            except Exception as e:
                errori.append(os.path.basename(p) + ": " + str(e))
    raise RuntimeError("File di stato illeggibile e senza copia valida: " + path +
                       " (" + "; ".join(errori) + "). Ripristinarlo da GitHub.")


def salva(path, dati):
    cartella = os.path.dirname(path)
    if cartella:
        os.makedirs(cartella, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(dati, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    _leggi(tmp)  # se non e' JSON valido solleva errore e il file buono resta intatto
    if os.path.exists(path):
        try:
            _leggi(path)
            shutil.copy2(path, path + ".bak")
        except Exception:
            pass
    os.replace(tmp, path)
