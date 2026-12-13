"""Newsletter hebdomadaire « La semaine mobile », envoyée avec Brevo.

    python -m pipeline.newsletter            envoi réel à la liste (une seule fois par semaine)
    NL_MODE=test NL_EMAIL=moi@x.fr python -m pipeline.newsletter    envoi d'essai à une adresse
    NL_MODE=modele python -m pipeline.newsletter                     crée le modèle de confirmation d'inscription en français

Clé API : variable d'environnement BREVO_API_KEY (secret GitHub).
"""
import html
import json
import os
import sys
from datetime import datetime, timedelta

import requests

from . import redaction
from .util import ETAT, charger_config, ecrire_json, heure_locale, lire_json, maintenant, tous_les_articles

API = "https://api.brevo.com/v3"
SITE_NOM = charger_config()["site"]["nom"]
SITE_NOM_MAJ = SITE_NOM.upper()
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
e = html.escape


class ErreurBrevo(Exception):
    pass


def brevo(methode, chemin, corps=None):
    cle = os.environ.get("BREVO_API_KEY", "").strip()
    if not cle:
        raise ErreurBrevo("clé BREVO_API_KEY absente")
    r = requests.request(methode, API + chemin, json=corps, timeout=60,
                         headers={"api-key": cle, "accept": "application/json", "content-type": "application/json"})
    if r.status_code >= 400:
        raise ErreurBrevo(f"{methode} {chemin} → HTTP {r.status_code} : {r.text[:400]}")
    return r.json() if r.text.strip() else {}


def absolu(url, domaine):
    return url if url.startswith("http") else f"https://{domaine}{url}"


# ── Choix des articles de la semaine ─────────────────────────────────────

def articles_de_la_semaine(cfg, n):
    limite = maintenant() - timedelta(days=7)
    semaine = [a for a in tous_les_articles() if datetime.fromisoformat(a["publie_le"]) >= limite]
    # d'abord un article par rubrique (variété), puis les plus récents
    choisis, vus = [], set()
    for a in semaine:
        if a["rubrique"] not in vus:
            choisis.append(a)
            vus.add(a["rubrique"])
    for a in semaine:
        if len(choisis) >= n:
            break
        if a not in choisis:
            choisis.append(a)
    choisis = choisis[:n]
    # l'article de tête : le plus récent avec photo
    choisis.sort(key=lambda a: (not a.get("photo"), a["publie_le"]), reverse=False)
    tete = next((a for a in sorted(choisis, key=lambda a: a["publie_le"], reverse=True) if a.get("photo")), None)
    reste = sorted([a for a in choisis if a is not tete], key=lambda a: a["publie_le"], reverse=True)
    return ([tete] if tete else []) + reste, len(semaine)


def introduction(cfg, articles):
    """2 à 3 phrases d'introduction, rédigées par l'IA à partir des titres (repli : texte fixe)."""
    defaut = ("Voici l'essentiel de l'actualité du mobile de ces derniers jours : "
              "mises à jour, arnaques, forfaits et téléphones, en quelques minutes de lecture.")
    if os.environ.get("LEFIL_SIMULATION") == "1":
        return defaut
    titres = "\n".join(f"- {a['titre']} ({a['chapeau']})" for a in articles)
    messages = [
        {"role": "system", "content": (
            "Tu écris l'introduction d'une newsletter hebdomadaire française sur le téléphone mobile, lue par des particuliers. "
            "2 ou 3 phrases, 60 mots maximum, ton sobre et professionnel, sans emphase ni point d'exclamation. "
            "Ne cite que des faits présents dans les titres et résumés fournis. N'invente rien. "
            "Réponds UNIQUEMENT en JSON : {\"intro\": \"...\"}")},
        {"role": "user", "content": "Articles de la semaine :\n" + titres},
    ]
    for f in cfg["ia"]["fournisseurs"]:
        try:
            t = str(redaction._extraire_json(redaction._appeler(f, messages)).get("intro", "")).strip()
            if 20 < len(t.split()) <= 90:
                return t
        except Exception as exc:
            print(f"  intro : {f['nom']} a échoué ({exc})")
    return defaut


# ── Mise en page de l'e-mail (tableaux et styles en ligne : lu correctement par toutes les messageries) ──

BLEU, BLEU_FONCE, TURQUOISE, GRIS = "#b3261e", "#7a1712", "#f2a900", "#556677"


def html_newsletter(cfg, articles, intro, date_txt):
    site, nl = cfg["site"], cfg["newsletter"]
    dom = site["domaine"]
    rubs = {r["slug"]: r["nom"] for r in cfg["rubriques"]}
    utm = "?utm_source=newsletter&utm_medium=email&utm_campaign=semaine-mobile"

    def lien(a):
        return f"https://{dom}/actualite/{a['slug']}{utm}"

    blocs = []
    for i, a in enumerate(articles):
        rub = e(rubs.get(a["rubrique"], "")).upper()
        if i == 0 and a.get("photo"):
            img = absolu(a["photo"]["url"], dom)
            blocs.append(f"""<tr><td style="padding:0 0 26px">
<a href="{lien(a)}"><img src="{e(img)}" width="560" alt="" style="display:block;width:100%;max-width:560px;height:auto;border-radius:10px;border:0"></a>
<p style="margin:14px 0 4px;font:700 11px Arial,sans-serif;letter-spacing:1px;color:{BLEU}">{rub}</p>
<h2 style="margin:0 0 8px;font:700 24px/1.25 Georgia,serif"><a href="{lien(a)}" style="color:#0f2233;text-decoration:none">{e(a['titre'])}</a></h2>
<p style="margin:0 0 10px;font:16px/1.5 Arial,sans-serif;color:#334455">{e(a['chapeau'])}</p>
<a href="{lien(a)}" style="font:700 14px Arial,sans-serif;color:{BLEU}">Lire l'article →</a></td></tr>""")
        else:
            blocs.append(f"""<tr><td style="padding:16px 0;border-top:1px solid #dde6ee">
<p style="margin:0 0 4px;font:700 11px Arial,sans-serif;letter-spacing:1px;color:{BLEU}">{rub}</p>
<h3 style="margin:0 0 6px;font:700 18px/1.3 Georgia,serif"><a href="{lien(a)}" style="color:#0f2233;text-decoration:none">{e(a['titre'])}</a></h3>
<p style="margin:0;font:15px/1.5 Arial,sans-serif;color:#334455">{e(a['chapeau'])} <a href="{lien(a)}" style="color:{BLEU}">Lire →</a></p></td></tr>""")
    return f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{e(nl['nom'])}</title></head>
<body style="margin:0;padding:0;background:#f3f7fb">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:#f3f7fb"><tr><td align="center" style="padding:24px 12px">
<table role="presentation" width="600" cellpadding="0" cellspacing="0" style="max-width:600px;width:100%;background:#ffffff;border-radius:12px">
<tr><td style="padding:22px 20px;background:{BLEU_FONCE};border-radius:12px 12px 0 0">
<a href="https://{dom}{utm}" style="font:800 24px Arial,sans-serif;letter-spacing:1px;color:#ffffff;text-decoration:none">{e(SITE_NOM_MAJ)}</a>
<p style="margin:6px 0 0;font:14px Arial,sans-serif;color:{TURQUOISE}">{e(nl['nom'])} · {e(date_txt)}</p></td></tr>
<tr><td style="padding:24px 20px 6px"><p style="margin:0 0 22px;font:16px/1.6 Arial,sans-serif;color:#24364a">{e(intro)}</p>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0">{''.join(blocs)}</table></td></tr>
<tr><td style="padding:10px 20px 26px" align="center">
<a href="https://{dom}/le-fil{utm}" style="display:inline-block;padding:12px 20px;background:{TURQUOISE};color:{BLEU_FONCE};border-radius:8px;font:700 15px Arial,sans-serif;text-decoration:none">Toute l'actualité en continu sur le fil</a></td></tr>
<tr><td style="padding:18px 20px;background:#f3f7fb;border-radius:0 0 12px 12px;font:12px/1.6 Arial,sans-serif;color:{GRIS}" align="center">
Vous recevez cet e-mail car vous êtes inscrit à {e(nl['nom'])} sur <a href="https://{dom}" style="color:{GRIS}">{e(dom)}</a>.<br>
Articles rédigés avec l'aide d'une intelligence artificielle à partir de sources publiques citées sur le site.<br>
<a href="{{{{ unsubscribe }}}}" style="color:{GRIS}">Se désinscrire</a> · <a href="https://{dom}/politique-de-confidentialite" style="color:{GRIS}">Confidentialité</a>
</td></tr></table></td></tr></table></body></html>"""


def envoyer(cfg, test_email=None):
    nl = cfg["newsletter"]
    articles, total = articles_de_la_semaine(cfg, nl.get("nb_articles", 8))
    if len(articles) < 3:
        print(f"Seulement {len(articles)} article(s) cette semaine : pas d'envoi.")
        return 0
    h = heure_locale(cfg)
    semaine = f"{h.isocalendar().year}-S{h.isocalendar().week:02d}"
    etat = lire_json(ETAT / "newsletter.json", {})
    if not test_email and etat.get("derniere_semaine") == semaine:
        print(f"Newsletter de la semaine {semaine} déjà envoyée : rien à faire.")
        return 0
    date_txt = f"{h.day} {MOIS[h.month - 1]} {h.year}"
    intro = introduction(cfg, articles)
    sujet = f"{nl['nom']} : {articles[0]['titre']}"[:150]
    corps = {
        "name": f"{nl['nom']} {semaine}" + (" (test)" if test_email else ""),
        "subject": sujet,
        "previewText": intro[:140],
        "sender": {"name": nl["expediteur_nom"], "email": nl["expediteur_email"]},
        "replyTo": nl["expediteur_email"],
        "htmlContent": html_newsletter(cfg, articles, intro, date_txt),
        "recipients": {"listIds": [int(nl["liste_brevo"])]},
        "inlineImageActivation": False,
    }
    c = brevo("POST", "/emailCampaigns", corps)
    cid = c.get("id")
    print(f"Campagne créée (n° {cid}) : « {sujet} », {len(articles)} articles sur {total} de la semaine.")
    if test_email:
        brevo("POST", f"/emailCampaigns/{cid}/sendTest", {"emailTo": [test_email]})
        print(f"Envoi d'essai à {test_email}.")
        return 1
    brevo("POST", f"/emailCampaigns/{cid}/sendNow")
    ecrire_json(ETAT / "newsletter.json", {"derniere_semaine": semaine, "campagne": cid,
                                           "envoyee_le": maintenant().isoformat(timespec="seconds")})
    print(f"Newsletter envoyée à la liste n° {nl['liste_brevo']}.")
    return 1


def creer_modele_confirmation(cfg):
    """Modèle d'e-mail de double confirmation, en français, envoyé par le site (à choisir ensuite dans le formulaire Brevo)."""
    nl, dom = cfg["newsletter"], cfg["site"]["domaine"]
    contenu = f"""<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"></head><body style="margin:0;background:#f3f7fb">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:30px 12px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="max-width:560px;width:100%;background:#fff;border-radius:12px">
<tr><td style="padding:20px;background:{BLEU_FONCE};border-radius:12px 12px 0 0;font:800 22px Arial,sans-serif;letter-spacing:1px;color:#fff">{e(SITE_NOM_MAJ)}</td></tr>
<tr><td style="padding:28px 24px;font:16px/1.6 Arial,sans-serif;color:#24364a">
<h1 style="margin:0 0 14px;font:700 24px Georgia,serif;color:#0f2233">Confirmez votre inscription</h1>
<p style="margin:0 0 22px">Merci de votre intérêt pour <strong>{e(nl['nom'])}</strong> : chaque lundi, l'essentiel de l'actualité du mobile dans votre boîte mail.</p>
<p style="margin:0 0 26px" align="center"><a href="{{{{ doubleoptin }}}}" style="display:inline-block;padding:14px 24px;background:{TURQUOISE};color:{BLEU_FONCE};border-radius:8px;font:700 16px Arial,sans-serif;text-decoration:none">Je confirme mon inscription</a></p>
<p style="margin:0;font-size:13px;color:{GRIS}">Si vous n'avez pas demandé cette inscription, ignorez simplement cet e-mail : vous ne serez pas inscrit.</p>
</td></tr><tr><td style="padding:16px;background:#f3f7fb;border-radius:0 0 12px 12px;font:12px Arial,sans-serif;color:{GRIS}" align="center">
<a href="https://{dom}" style="color:{GRIS}">{e(dom)}</a></td></tr></table></td></tr></table></body></html>"""
    r = brevo("POST", "/smtp/templates", {
        "tag": "optin",
        "templateName": f"{SITE_NOM} - confirmation d'inscription (FR)",
        "subject": f"Confirmez votre inscription à {nl['nom']}",
        "sender": {"name": nl["expediteur_nom"], "email": nl["expediteur_email"]},
        "replyTo": nl["expediteur_email"],
        "htmlContent": contenu,
        "isActive": True,
    })
    print(f"Modèle de confirmation créé (n° {r.get('id')}) : « {SITE_NOM} - confirmation d'inscription (FR) ».")
    return 1


def main():
    cfg = charger_config()
    mode = os.environ.get("NL_MODE", "").strip() or "envoi"
    try:
        if mode == "modele":
            creer_modele_confirmation(cfg)
        elif mode == "test":
            email = os.environ.get("NL_EMAIL", "").strip()
            if "@" not in email:
                print("Mode test : indiquez l'adresse d'essai (champ « email »).")
                return 1
            envoyer(cfg, test_email=email)
        elif mode == "apercu":
            articles, _ = articles_de_la_semaine(cfg, cfg["newsletter"].get("nb_articles", 8))
            h = heure_locale(cfg)
            print(html_newsletter(cfg, articles, introduction(cfg, articles), f"{h.day} {MOIS[h.month - 1]} {h.year}"))
        else:
            envoyer(cfg)
    except ErreurBrevo as exc:
        print(f"ERREUR Brevo : {exc}")
        if "unauthorized" in str(exc).lower() and "ip" in str(exc).lower():
            print("→ Brevo bloque l'adresse IP de GitHub : désactivez le blocage des IP non autorisées "
                  "dans Brevo (Settings → Security → Authorized IPs).")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
