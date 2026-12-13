"""Signale les nouvelles pages aux moteurs IndexNow (Bing, Yandex, Seznam, Naver…), juste après la mise en ligne.

    python -m pipeline.indexnow

Google ne participe pas à IndexNow : pour lui, ce sont le sitemap et le sitemap d'actualités qui comptent.
La clé est le nom du fichier <clé>.txt placé à la racine du site (dossier legacy/).
"""
import json
import sys

import requests

from .util import ETAT, RACINE, charger_config, ecrire_json, lire_json, tous_les_articles


def cle_indexnow():
    for f in (RACINE / "legacy").glob("*.txt"):
        contenu = f.read_text().strip()
        if contenu == f.stem and len(contenu) >= 16:
            return contenu
    return None


def main():
    cfg = charger_config()
    dom = cfg["site"]["domaine"]
    cle = cle_indexnow()
    if not cle:
        print("Pas de clé IndexNow : rien à signaler.")
        return 0
    deja = set(lire_json(ETAT / "indexnow.json", []))
    nouvelles = [f"https://{dom}/actualite/{a['slug']}" for a in tous_les_articles()]
    nouvelles = [u for u in nouvelles if u not in deja][:500]
    if not nouvelles:
        print("IndexNow : aucune nouvelle page.")
        return 0
    # pages qui changent à chaque nouvel article
    urls = nouvelles + [f"https://{dom}/", f"https://{dom}/actualite", f"https://{dom}/le-fil"]
    corps = {"host": dom, "key": cle, "keyLocation": f"https://{dom}/{cle}.txt", "urlList": urls}
    try:
        r = requests.post("https://api.indexnow.org/indexnow", json=corps, timeout=30,
                          headers={"Content-Type": "application/json; charset=utf-8"})
    except Exception as exc:
        print(f"IndexNow : envoi impossible ({exc}), nouvel essai au prochain passage.")
        return 0
    if r.status_code in (200, 202):
        ecrire_json(ETAT / "indexnow.json", sorted(deja | set(nouvelles))[-5000:])
        print(f"IndexNow : {len(nouvelles)} nouvelle(s) page(s) signalée(s) (HTTP {r.status_code}).")
    else:
        print(f"IndexNow : refusé (HTTP {r.status_code}) {r.text[:200]} ; nouvel essai au prochain passage.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
