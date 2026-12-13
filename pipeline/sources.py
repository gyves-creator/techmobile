"""Veille : lecture des flux RSS et regroupement des dépêches en « événements »."""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import feedparser
import requests

from .util import USER_AGENT, maintenant, meme_sujet, mots_cles, nettoyer_html


def _date(entree):
    for cle in ("published_parsed", "updated_parsed"):
        t = entree.get(cle)
        if t:
            return datetime(*t[:6], tzinfo=timezone.utc)
    return None


_CACHE_FLUX = {}


def lire_flux(url, timeout=20):
    """Renvoie la liste des dépêches d'un flux (une seule lecture par passage, même si plusieurs rubriques l'utilisent)."""
    if url not in _CACHE_FLUX:
        _CACHE_FLUX[url] = _lire_flux(url, timeout)
    return [dict(d) for d in _CACHE_FLUX[url]]


def _lire_flux(url, timeout=20):
    if url.startswith("file://"):
        flux = feedparser.parse(url[7:])
    else:
        r = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=timeout)
        r.raise_for_status()
        flux = feedparser.parse(r.content)
    media = (flux.feed.get("title") or urlparse(url).netloc).strip()
    google = "news.google." in url
    bing = "bing.com/news" in url
    depeches = []
    for e in flux.entries:
        titre = nettoyer_html(e.get("title"))
        if not titre:
            continue
        media_dep = media
        if google:
            # Google Actualités : « Titre - Nom du média » ; le résumé ne contient que des liens
            if " - " in titre:
                titre, media_dep = titre.rsplit(" - ", 1)
            src = e.get("source", {})
            media_dep = (src.get("title") if hasattr(src, "get") else None) or media_dep
            e["summary"] = ""
        lien = e.get("link", "")
        if bing or "bing.com/news/apiclick" in lien:
            # Bing Actualités : lien de redirection → adresse réelle ; nom du média dans <News:Source>
            from urllib.parse import parse_qs, urlparse as _up
            vrai = parse_qs(_up(lien).query).get("url", [""])[0]
            lien = vrai or lien
            media_dep = (e.get("news_source") or _up(lien).netloc.replace("www.", "")).strip()
        depeches.append(
            {
                "titre": titre,
                "resume": nettoyer_html(e.get("summary"))[:600],
                "lien": lien,
                "date": _date(e),
                "media": media_dep,
            }
        )
    return depeches


def collecter(rubrique, fenetre_heures, journal=print):
    import re
    limite = maintenant() - timedelta(hours=fenetre_heures)
    from .util import charger_config
    bloques = {m.lower() for m in charger_config().get("publication", {}).get("medias_exclus", [])}
    filtre = re.compile(rubrique["filtre"], re.I) if rubrique.get("filtre") else None
    exclure = re.compile(rubrique["exclure"], re.I) if rubrique.get("exclure") else None
    # filtre commun à toutes les rubriques : bons plans, tests, rumeurs, bourse, sport, people, jeux vidéo
    commun = charger_config().get("publication", {}).get("exclure_partout")
    commun = re.compile(commun, re.I) if commun else None
    toutes = []
    for url in rubrique["flux"]:
        try:
            deps = lire_flux(url)
            journal(f"  ✓ {url} : {len(deps)} dépêches")
        except Exception as exc:  # un flux en panne ne bloque pas les autres
            journal(f"  ✗ {url} : {exc}")
            continue
        deps = [d for d in deps if d["date"] is None or d["date"] >= limite]
        if bloques:   # blogs personnels, forums : pas des sources journalistiques
            deps = [d for d in deps if d["media"].strip().lower() not in bloques
                    and not any(b in urlparse(d["lien"]).netloc.lower() for b in bloques if "." in b)]
        if filtre:
            deps = [d for d in deps if filtre.search(d["titre"] + " " + d["resume"])]
        if exclure:
            deps = [d for d in deps if not exclure.search(d["titre"] + " " + d["resume"])]
        if commun:
            deps = [d for d in deps if not commun.search(d["titre"] + " " + d["resume"])]
        toutes += deps
    return toutes


def regrouper(depeches):
    """Regroupe les dépêches qui parlent du même événement.
    Plus un événement est repris par des médias différents, plus il est important."""
    evenements = []
    for d in sorted(depeches, key=lambda x: x["date"] or maintenant(), reverse=True):
        mc = mots_cles(d["titre"] + " " + d["resume"][:200])
        cible = next(
            (
                ev for ev in evenements
                if any(meme_sujet(d["titre"], x["titre"], d["resume"][:200], x["resume"][:200]) for x in ev["depeches"])
            ),
            None,
        )
        if cible:
            cible["depeches"].append(d)
            cible["mots"] |= mc
        else:
            evenements.append({"depeches": [d], "mots": set(mc)})

    for ev in evenements:
        medias = {d["media"] for d in ev["depeches"]}
        plus_recente = max((d["date"] for d in ev["depeches"] if d["date"]), default=None)
        age_h = (maintenant() - plus_recente).total_seconds() / 3600 if plus_recente else 6
        ev["nb_medias"] = len(medias)
        ev["score"] = len(medias) * 3 + len(ev["depeches"]) - age_h * 0.5
        ev["titre"] = ev["depeches"][0]["titre"]
    evenements.sort(key=lambda e: e["score"], reverse=True)
    return evenements


def _vraie_adresse(lien):
    """Les liens Google Actualités sont des redirections : on retrouve l'adresse de l'article d'origine."""
    if "news.google." not in lien:
        return lien
    try:
        from googlenewsdecoder import gnewsdecoder
        r = gnewsdecoder(lien, interval=1)
        if r.get("status") and r.get("decoded_url"):
            return r["decoded_url"]
    except Exception:
        pass
    return None


def _texte_page(url):
    from bs4 import BeautifulSoup
    r = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; " + USER_AGENT + ")",
                                   "Accept-Language": "fr-FR,fr;q=0.9"}, timeout=12)
    r.raise_for_status()
    soup = BeautifulSoup(r.content, "html.parser")
    resume = ""
    for attrs in ({"property": "og:description"}, {"name": "description"}, {"name": "twitter:description"}):
        m = soup.find("meta", attrs=attrs)
        if m and len(m.get("content", "")) > len(resume):
            resume = nettoyer_html(m["content"])
    for n in soup(["script", "style", "nav", "header", "footer", "aside", "form", "noscript"]):
        n.decompose()
    zone = soup.find("article") or soup.find("main") or soup.body or soup
    paras = [nettoyer_html(str(p)) for p in zone.find_all("p")]
    texte = " ".join(p for p in paras if len(p) > 60)
    if len(texte) < 200 and len(resume) > 80:
        texte = (resume + " " + texte).strip()
    return texte


def enrichir(evenement, journal=print, max_pages=3):
    """Ajoute à chaque dépêche le texte de la page d'origine (début de l'article), pour que la rédaction
    s'appuie sur des faits et non sur un simple titre."""
    faits = 0
    # liens directs d'abord (Bing, flux des médias), liens Google Actualités ensuite
    for d in sorted(evenement["depeches"], key=lambda x: "news.google." in (x.get("lien") or "")):
        if faits >= max_pages or d.get("texte") or not d.get("lien"):
            continue
        url = _vraie_adresse(d["lien"])
        if not url:
            journal("   (lien Google Actualités non décodé)")
            continue
        try:
            texte = _texte_page(url)
            if len(texte) > 150:
                d["texte"] = texte[:3000]
                faits += 1
            else:
                journal(f"   (page lue mais presque vide : {url[:70]})")
        except Exception as exc:
            journal(f"   (page non lue : {exc.__class__.__name__} {url[:70]})")
    return evenement


def matiere(evenement):
    """Quantité d'information disponible (en caractères) : résumés + textes des pages."""
    return sum(len(d.get("resume", "")) + len(d.get("texte", "")) for d in evenement["depeches"])
