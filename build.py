"""Génère le site statique techmobile.fr dans public/.

    python build.py

Sources :
  content/articles/*.json   actualités (robot)
  content/guides/*.md       guides (repris de l'ancien WordPress ou nouveaux), adresse dans « url »
  content/pages/*.md        pages fixes (à propos, contact, confidentialité…)
  legacy/                   fichiers copiés tels quels (images de l'ancien site, ads.txt, photos du robot)
  state/redirections.json   redirections 301 / suppressions 410 → .htaccess
"""
import hashlib
import html
import json
import re
import shutil
from collections import defaultdict
from datetime import datetime, timedelta
from email.utils import format_datetime

import markdown
import yaml

from pipeline.util import RACINE, charger_config, heure_locale, lire_json, maintenant, tous_les_articles

SORTIE = RACINE / "public"
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
MOIS_ABR = "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split()

cfg = charger_config()
SITE = cfg["site"]
ACTU = {r["slug"]: r for r in cfg["rubriques"]}
SECTIONS = {s["slug"]: s for s in cfg.get("sections", [])}
DOMAINE = SITE["domaine"].strip("/")
URL_SITE = f"https://{DOMAINE}"
e = html.escape


def absolu(chemin):
    return URL_SITE + chemin


def dt(iso):
    return datetime.fromisoformat(iso)


def date_courte(iso):
    d = heure_locale(cfg, dt(iso))
    return f"{d.day} {MOIS_ABR[d.month - 1]} {d.year}"


def date_longue(iso, heure=True):
    d = heure_locale(cfg, dt(iso))
    s = f"{d.day} {MOIS[d.month - 1]} {d.year}"
    return s + (f" à {d:%Hh%M}" if heure else "")


def nom_rub(slug):
    return (ACTU.get(slug) or SECTIONS.get(slug) or {"nom": slug})["nom"]


def lien_rub(slug):
    return f"/rubrique/{slug}" if slug in ACTU else f"/conseils/{slug}"


# ── Chargement ───────────────────────────────────────────────────────────

def lire_md(f):
    brut = f.read_text(encoding="utf-8")
    _, entete, corps = brut.split("---", 2)
    meta = yaml.safe_load(entete) or {}
    if meta.get("format") == "html":   # pages reprises de l'ancien WordPress : texte d'origine, tel quel
        meta["corps_html"] = corps.strip()
    else:
        meta["corps_html"] = markdown.markdown(corps.strip(), extensions=["sane_lists", "tables"])
    meta["fichier"] = f.name
    return meta


def charger_guides():
    guides = []
    for f in sorted((RACINE / "content" / "guides").glob("*.md")):
        g = lire_md(f)
        g["type"] = "guide"
        g.setdefault("date", "2026-11-10T09:00:00+01:00")
        g["date"] = str(g["date"])
        if g.get("maj"):
            g["maj"] = str(g["maj"])
        guides.append(g)
    guides.sort(key=lambda g: (-(g.get("poids") or 0), g["titre"].lower()))
    return guides


def charger_pages():
    d = RACINE / "content" / "pages"
    return [lire_md(f) for f in sorted(d.glob("*.md"))] if d.exists() else []


# ── Briques ──────────────────────────────────────────────────────────────

def url_de(x):
    return f"/actualite/{x['slug']}" if x.get("type", "actu") == "actu" else x["url"]


def image_de(x):
    if x.get("type", "actu") == "actu":
        return (x.get("photo") or {}).get("url")
    return x.get("photo_url") or x.get("image")


def visuel(x):
    src = image_de(x)
    if src:
        return f'<div class="visuel"><img src="{e(src)}" alt="" loading="lazy" decoding="async"></div>'
    return f'<div class="visuel visuel-vide"><span>{e(nom_rub(x["rubrique"]))}</span></div>'


def carte(x, variante=""):
    rub = x["rubrique"]
    if x.get("type", "actu") == "actu":
        quand = f'<time datetime="{x["publie_le"]}">{date_courte(x["publie_le"])}</time>'
    else:
        quand = '<span class="badge">Guide</span>'
    chapeau = f'<p class="chapeau">{e(x["chapeau"])}</p>' if variante in ("une", "large") and x.get("chapeau") else ""
    return (f'<article class="carte {variante}"><a href="{e(url_de(x))}" class="carte-lien">{visuel(x)}'
            f'<div class="carte-texte"><span class="etiquette">{e(nom_rub(rub))}</span>'
            f'<h3>{e(x["titre"])}</h3>{chapeau}{quand}</div></a></article>')


def pub(nom):
    """Bloc d'annonce AdSense manuel, seulement si son numéro d'emplacement est renseigné dans config.yaml."""
    slot = str((SITE.get("adsense_emplacements") or {}).get(nom) or "").strip()
    if not (SITE.get("adsense_client") and slot):
        return ""
    return (f'<div class="pub"><ins class="adsbygoogle" style="display:block" data-ad-client="{e(SITE["adsense_client"])}" '
            f'data-ad-slot="{e(slot)}" data-ad-format="auto" data-full-width-responsive="true"></ins>'
            f'<script>(adsbygoogle=window.adsbygoogle||[]).push({{}});</script></div>')


def tete_pub():
    s = ""
    if SITE.get("adsense_client"):
        s += (f'<script async src="https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client='
              f'{e(SITE["adsense_client"])}" crossorigin="anonymous"></script>\n')
    if str(SITE.get("ga4", "")).startswith("GTM-"):
        # balise Google « conteneur » fournie par Analytics (code recommandé par Google, tel quel)
        s += (f'<script async src="https://www.googletagmanager.com/gtm.js?id={e(SITE["ga4"])}"></script>'
              f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}"
              f"gtag('js',new Date());</script>\n")
    elif SITE.get("ga4"):
        s += (f'<script async src="https://www.googletagmanager.com/gtag/js?id={e(SITE["ga4"])}"></script>'
              f"<script>window.dataLayer=window.dataLayer||[];function gtag(){{dataLayer.push(arguments)}}"
              f"gtag('js',new Date());gtag('config','{e(SITE['ga4'])}');</script>\n")
    return s


LOGO_SVG = ('<svg class="oeil" viewBox="0 0 64 40" aria-hidden="true">'
            '<rect x="20" y="2" width="22" height="36" rx="4.5" fill="none" stroke="currentColor" stroke-width="3.6"/>'
            '<circle cx="31" cy="32" r="2.2" fill="currentColor"/>'
            '<path d="M47 12a10 10 0 0 1 0 14M53 7a17 17 0 0 1 0 24" fill="none" stroke="var(--turquoise)" stroke-width="3.4" stroke-linecap="round"/>'
            '<path d="M15 12a10 10 0 0 0 0 14M9 7a17 17 0 0 0 0 24" fill="none" stroke="var(--turquoise)" stroke-width="3.4" stroke-linecap="round"/></svg>')


def page(titre, contenu, description="", canonique="/", extra_head="", actif="", titre_exact=None, index=True, sans_description=False):
    nav = f'<a href="/le-fil"{" class=actif" if actif == "fil" else ""}>Le fil</a>'
    nav += "".join(f'<a href="/rubrique/{s}"{" class=actif" if s == actif else ""}>{e(r.get("menu") or r["nom"])}</a>' for s, r in ACTU.items() if not r.get("secours"))
    if SECTIONS:
        nav += f'<a href="/conseils"{" class=actif" if actif == "guides" or actif in SECTIONS else ""}>Conseils</a>'
    titre_complet = titre_exact or (f"{titre} | {SITE['nom']}" if titre != SITE["nom"] else f"{SITE['nom']} : {SITE['slogan']}")
    robots = ('<meta name="robots" content="index, follow, max-image-preview:large, max-snippet:-1, max-video-preview:-1">\n'
              if index else '<meta name="robots" content="noindex, follow">\n')
    pied_guides = "".join(f'<a href="/conseils/{s}">{e(x["nom"])}</a>' for s, x in SECTIONS.items())
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titre_complet)}</title>
{"" if sans_description else f'<meta name="description" content="{e((description or SITE["slogan"])[:300])}">'}
<link rel="canonical" href="{e(absolu(canonique))}">
{robots}<link rel="alternate" type="application/rss+xml" title="{e(SITE['nom'])}" href="/rss.xml">
<link rel="stylesheet" href="/style.css?v={VERSION_CSS}">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png">
{tete_pub()}{extra_head}
</head>
<body>
<header class="bandeau">
  <div class="bandeau-haut">
    <a href="/" class="logo">{LOGO_SVG}<span>{e(SITE["nom"])}</span></a>
    <span class="slogan">{e(SITE['slogan'])}</span>
  </div>
  <nav class="rubriques"><a href="/"{" class=actif" if actif == "une" else ""}>À la une</a>{nav}</nav>
</header>
<main>
{contenu}
</main>
<footer class="pied">
  <div class="pied-grille">
    <div><a href="/" class="logo petit">{LOGO_SVG}<span>{e(SITE["nom"])}</span></a>
    <p>{e(SITE['nom'])} est un site d'information indépendant sur le téléphone mobile, vu côté utilisateur. Il n'est lié à aucun fabricant ni opérateur.</p></div>
    <nav><strong>Actualité</strong>{nav.replace('<a href="/conseils"', '<a hidden href="/conseils"')}</nav>
    {f'<nav><strong>Conseils</strong>{pied_guides}</nav>' if SECTIONS else ''}
    <nav><strong>Le site</strong><a href="/a-propos">Qui sommes-nous</a><a href="/charte-editoriale">Charte éditoriale</a><a href="/contact">Contact</a><a href="{SITE.get('url_mentions', '/mentions-legales')}">Mentions légales</a><a href="{SITE.get('url_confidentialite', '/politique-de-confidentialite')}">Confidentialité et cookies</a><a href="/conditions-generales-dutilisation">Conditions d'utilisation</a>{'<a href="/newsletter">Newsletter</a>' if NL.get("formulaire") else ""}<a href="/rss.xml">Flux RSS</a></nav>
  </div>
  <p class="copyright">© 2023-{maintenant().year} {e(SITE['nom'])}. Photos : Wikimedia Commons (licences libres).</p>
</footer>
{SCRIPT_NEWSLETTER if 'class="nl-form"' in contenu else ''}
</body>
</html>"""


def ecrire(chemin, contenu):
    """/x/ → x/index.html ; /x.php ou /x.html → tel quel ; /x (sans extension) → x.html (servi sans extension par .htaccess)."""
    rel = chemin.lstrip("/")
    if chemin.endswith("/"):
        f = SORTIE / rel / "index.html"
    elif re.search(r"\.[a-z0-9]{2,4}$", rel):
        f = SORTIE / rel
    else:
        f = SORTIE / (rel + ".html")
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(contenu, encoding="utf-8")


def jsonld(d):
    return f'<script type="application/ld+json">{json.dumps(d, ensure_ascii=False)}</script>\n'


def ld_article(type_, titre, description, url, date=None, maj=None, image=None, section=None, editeur=None):
    d = {"@context": "https://schema.org", "@type": type_, "headline": titre[:110], "description": description or "",
         "inLanguage": "fr", "mainEntityOfPage": absolu(url),
         "author": {"@type": "Organization", "name": f"La rédaction {SITE['nom']}", "url": absolu("/a-propos")},
         "publisher": {"@type": "Organization", "name": SITE["nom"],
                       "logo": {"@type": "ImageObject", "url": absolu("/logo-512.png")}}}
    if date:
        d["datePublished"] = date
        d["dateModified"] = maj or date
    if image:
        d["image"] = [image if image.startswith("http") else absolu(image)]
    if section:
        d["articleSection"] = section
    if type_ == "NewsArticle" and editeur:
        d["editor"] = {"@type": "Person", "name": editeur["nom"], **({"sameAs": [editeur["lien"]]} if editeur.get("lien") else {})}
    return jsonld(d)


def ld_ariane(elements):
    return jsonld({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": n, "item": absolu(u)} for i, (n, u) in enumerate(elements, 1)]})


def ariane(elements):
    return '<nav class="fil-ariane">' + " › ".join(f'<a href="{e(u)}">{e(n)}</a>' for n, u in elements) + "</nav>"


def og(titre, description, image=None, type_="article"):
    s = (f'<meta property="og:title" content="{e(titre)}">\n' + (f'<meta property="og:description" content="{e(description)}">\n' if description else "")
         + f'<meta property="og:type" content="{type_}">\n<meta property="og:site_name" content="{e(SITE["nom"])}">\n')
    if image:
        s += f'<meta property="og:image" content="{e(image if image.startswith("http") else absolu(image))}">\n'
    return s


def a_lire(x, tous, n=3):
    """Choix stable d'articles liés : même rubrique d'abord, puis le reste."""
    k = int(hashlib.md5(url_de(x).encode()).hexdigest(), 16)
    meme = [y for y in tous if y["rubrique"] == x["rubrique"] and url_de(y) != url_de(x)]
    autres = [y for y in tous if y["rubrique"] != x["rubrique"]]
    choix = meme[:n] if x.get("type", "actu") == "actu" else [meme[(k + i * 5) % len(meme)] for i in range(min(n, len(meme)))]
    if len(choix) < n and autres:
        choix += [autres[(k + i * 7) % len(autres)] for i in range(n - len(choix))]
    vus, res = set(), []
    for y in choix:
        if url_de(y) not in vus:
            vus.add(url_de(y))
            res.append(y)
    return res


def bloc_a_lire(titre, liste):
    if not liste:
        return ""
    return (f'<section class="bloc"><h2 class="titre-section">{e(titre)}</h2>'
            f'<div class="grille">{"".join(carte(y) for y in liste)}</div></section>')


NL = cfg.get("newsletter") or {}
# version de la feuille de style : change dès que le style change (les navigateurs rechargent alors la nouvelle)
VERSION_CSS = hashlib.md5((RACINE / "static" / "style.css").read_bytes()).hexdigest()[:8]


def bloc_newsletter(variante=""):
    """Formulaire d'inscription « La semaine mobile » (envoyé à Brevo, double confirmation par e-mail)."""
    if not NL.get("formulaire"):
        return ""
    titre = e(NL.get("nom", "Newsletter"))
    texte = ("Chaque lundi, l'essentiel de l'actualité du mobile dans votre boîte mail. "
             "Gratuit, sans publicité ajoutée, désinscription en un clic.")
    return f"""<section class="newsletter {variante}"><div class="nl-texte"><p class="nl-surtitre">Newsletter gratuite</p>
<h2>{titre}</h2><p>{texte}</p></div>
<form class="nl-form" method="POST" action="{e(NL['formulaire'])}" novalidate>
<label class="sr" for="nl-{variante or 'std'}">Votre adresse e-mail</label>
<input id="nl-{variante or 'std'}" type="email" name="EMAIL" placeholder="Votre adresse e-mail" autocomplete="email" required>
<input type="text" name="email_address_check" value="" tabindex="-1" autocomplete="off" class="nl-piege" aria-hidden="true">
<input type="hidden" name="locale" value="fr"><input type="hidden" name="html_type" value="simple">
<button type="submit">Je m'inscris</button>
<p class="nl-message" role="status"></p>
<p class="nl-mentions">Vous recevrez un e-mail pour confirmer votre inscription. Vos données restent confidentielles :
<a href="{SITE.get('url_confidentialite', '/politique-de-confidentialite')}">en savoir plus</a>.</p>
</form></section>"""


SCRIPT_NEWSLETTER = """<script>
document.querySelectorAll('form.nl-form').forEach(function (f) {
  f.addEventListener('submit', function (ev) {
    ev.preventDefault();
    var m = f.querySelector('.nl-message'), email = f.EMAIL.value.trim(), b = f.querySelector('button');
    m.className = 'nl-message';
    if (!email) { m.textContent = "Merci d'indiquer votre adresse e-mail."; m.classList.add('erreur'); return; }
    if (!/^[^@\\s]+@[^@\\s]+\\.[^@\\s]{2,}$/.test(email)) { m.textContent = 'Cette adresse e-mail ne semble pas valide.'; m.classList.add('erreur'); return; }
    if (f.email_address_check.value) { return; }
    b.disabled = true; b.textContent = 'Envoi…';
    var d = new FormData(f); d.append('isAjax', '1');
    fetch(f.action, { method: 'POST', mode: 'no-cors', body: d }).then(function () {
      f.EMAIL.value = '';
      m.textContent = "Merci ! Un e-mail de confirmation vient de vous être envoyé. Cliquez sur le lien qu'il contient pour valider votre inscription.";
      m.classList.add('ok');
    }).catch(function () {
      m.textContent = "Votre inscription n'a pas pu être enregistrée. Merci de réessayer dans quelques instants.";
      m.classList.add('erreur');
    }).finally(function () { b.disabled = false; b.textContent = "Je m'inscris"; });
  });
});
</script>"""


def pages_newsletter():
    if not NL.get("formulaire"):
        return
    contenu = (ariane([("Accueil", "/"), ("Newsletter", "/newsletter")]) + '<article class="article statique">'
               f'<h1>{e(NL.get("nom", "Newsletter"))}</h1>'
               '<p class="chapeau">Chaque lundi matin, recevez gratuitement l\'essentiel de l\'actualité du mobile : '
               'mises à jour, arnaques, forfaits, téléphones et applications.</p>'
               '<div class="texte"><h2>Ce que vous recevrez</h2><ul>'
               '<li>une sélection des informations les plus importantes de la semaine, résumées en quelques lignes ;</li>'
               '<li>les liens vers nos articles complets, avec leurs sources ;</li>'
               '<li>un seul e-mail par semaine, le lundi : jamais de publicité ajoutée ni de revente de votre adresse.</li></ul>'
               '<p>Vous pouvez vous désinscrire à tout moment, grâce au lien présent en bas de chaque newsletter.</p></div>'
               f'</article>{bloc_newsletter("page")}')
    ecrire("/newsletter", page("Newsletter", contenu, "Inscrivez-vous gratuitement à La semaine mobile : chaque lundi, l'essentiel de l'actualité du mobile dans votre boîte mail.", "/newsletter", actif=""))
    merci = ('<section class="vide"><h1>Votre inscription est confirmée</h1>'
             f'<p>Merci ! Vous recevrez <strong>{e(NL.get("nom", "la newsletter"))}</strong> chaque lundi matin.</p>'
             '<p><a href="/">Retour à l\'accueil</a> · <a href="/le-fil">Le fil de l\'actualité</a></p></section>')
    ecrire("/newsletter-confirmee", page("Inscription confirmée", merci, index=False))


# ── Pages ────────────────────────────────────────────────────────────────

def identite_site():
    return (jsonld({"@context": "https://schema.org", "@type": "WebSite", "name": SITE["nom"], "alternateName": DOMAINE,
                    "url": absolu("/"), "inLanguage": "fr"})
            + jsonld({"@context": "https://schema.org", "@type": "NewsMediaOrganization", "name": SITE["nom"],
                      "url": absolu("/"), "logo": {"@type": "ImageObject", "url": absolu("/logo-512.png"), "width": 512, "height": 512},
                      "publishingPrinciples": absolu("/charte-editoriale"), "ethicsPolicy": absolu("/charte-editoriale")}))


def charger_breves(jours=7):
    """Brèves du fil (content/breves/AAAA-MM-JJ.json), les plus récentes d'abord."""
    limite = maintenant() - timedelta(days=jours)
    tout = []
    for f in sorted((RACINE / "content" / "breves").glob("*.json"))[-(jours + 1):]:
        tout += lire_json(f, [])
    return sorted([b for b in tout if dt(b["publie_le"]) >= limite], key=lambda b: b["publie_le"], reverse=True)


def lignes_fil(actus, breves, n=None, avec_jour=False):
    elements = [(a["publie_le"], "article", a) for a in actus] + [(b["publie_le"], "breve", b) for b in breves]
    elements.sort(key=lambda x: x[0], reverse=True)
    lignes, jour_prec = [], None
    for quand, genre, x in elements[:n]:
        d = heure_locale(cfg, dt(quand))
        if avec_jour and d.date() != jour_prec:
            jour_prec = d.date()
            lignes.append(f'<li class="jour">{d.day} {MOIS[d.month - 1]} {d.year}</li>')
        h = f'<time datetime="{quand}">{d:%Hh%M}</time>'
        if genre == "article":
            lignes.append(f'<li>{h}<a href="{e(url_de(x))}">{e(x["titre"])}</a></li>')
        else:
            lignes.append(f'<li class="breve">{h}<details><summary>{e(x["titre"])}</summary><p>{e(x["texte"])}</p></details></li>')
    return "".join(lignes)


def page_fil(actus, breves):
    limite = maintenant() - timedelta(days=7)
    recents = [a for a in actus if dt(a["publie_le"]) >= limite]
    contenu = (ariane([("Accueil", "/"), ("Le fil", "/le-fil")]) + '<h1 class="titre-rubrique">Le fil en continu</h1>'
               '<p class="intro">Toute l\'actualité du mobile, au fil de l\'eau : nos articles et nos brèves des 7 derniers jours, mis à jour toutes les 30 minutes.</p>')
    contenu += (f'<ol class="fil-direct fil-complet">{lignes_fil(recents, breves, avec_jour=True)}</ol>' if recents or breves
                else "<p>Les premières brèves arrivent bientôt.</p>")
    ecrire("/le-fil", page("Le fil en continu", contenu, "Le fil d'information du mobile : brèves et articles, mis à jour toutes les 30 minutes.", "/le-fil", actif="fil"))


def page_accueil(actus, guides, breves=()):
    blocs = []
    breves = [b for b in breves if dt(b["publie_le"]) >= maintenant() - timedelta(hours=48)]
    fil = ""
    if actus or breves:
        fil = (f'<aside class="fil-direct"><h2 class="titre-section"><a href="/le-fil">Le fil</a></h2>'
               f'<ol>{lignes_fil(actus[:15], breves, 12)}</ol><p><a class="voir-tout" href="/le-fil">Tout le fil →</a></p></aside>')
    if actus:
        avec_photo = [a for a in actus[:6] if a.get("photo")] or actus[:1]
        une = avec_photo[0]
        suite = [a for a in actus if a is not une][:4]
        blocs.append(f'<section class="une-zone"><div class="une-principale">{carte(une, "une")}</div>'
                     f'<div class="une-secondaires">{"".join(carte(a, "compacte") for a in suite)}</div>{fil}</section>')
    elif breves:
        blocs.append('<section class="intro-accueil"><h1>L\'actualité du mobile : ce qui change pour vous</h1>'
                     '<p>Les premiers articles arrivent. Suivez déjà le fil de l\'actualité.</p></section>' + fil)
    else:
        blocs.append('<section class="intro-accueil"><h1>L\'actualité du mobile : ce qui change pour vous</h1>'
                     '<p>Les premières actualités arrivent. Revenez dans quelques minutes.</p></section>')
    blocs.append(bloc_newsletter("accueil"))
    phares = [g for g in guides if g.get("phare")][:6] or guides[:6]
    if phares:
        blocs.append('<section class="bloc"><h2 class="titre-section"><a href="/conseils">Nos guides pratiques</a></h2>'
                     f'<div class="grille">{"".join(carte(g) for g in phares)}</div></section>')
    deja = {url_de(a) for a in actus[:5]}   # déjà affichés dans la une
    reste = [a for a in actus if url_de(a) not in deja]
    for slug, r in ACTU.items():
        liste = [a for a in reste if a["rubrique"] == slug][:3]
        if len(liste) >= 3:   # un bloc par rubrique seulement quand il y a de quoi le remplir
            blocs.append(f'<section class="bloc"><h2 class="titre-section"><a href="/rubrique/{slug}">{e(r["nom"])}</a></h2>'
                         f'<div class="grille">{"".join(carte(a) for a in liste)}</div></section>')
    # tous les guides par thème : maillage interne vers les pages qui ont déjà du trafic
    themes = ""
    for s, sec in SECTIONS.items():
        lst = [g for g in guides if g["rubrique"] == s]
        if lst:
            themes += (f'<div><h3><a href="/conseils/{s}">{e(sec["nom"])}</a></h3><ul class="liste-simple">'
                       + "".join(f'<li><a href="{e(g["url"])}">{e(g["titre"])}</a></li>' for g in lst[:8]) + "</ul></div>")
    if themes:
        blocs.append(f'<section class="bloc themes"><h2 class="titre-section">Tous nos guides par thème</h2><div class="grille-themes">{themes}</div></section>')
    # Texte de l'ancien accueil WordPress, gardé mot pour mot en bas de l'accueil (il amène des visites Google)
    ft = RACINE / "content" / "accueil-texte.md"
    if ft.exists():
        t = lire_md(ft)
        blocs.append(f'<section class="bloc texte-accueil"><h2 class="titre-section">{e(t["titre"])}</h2>'
                     f'<div class="texte">{t["corps_html"]}</div></section>')
    h1 = "" if not actus else f'<h1 class="sr">{e(SITE["nom"])} : {e(SITE["slogan"])}</h1>'
    ecrire("/", page(SITE["nom"], h1 + "".join(blocs),
                     description=SITE.get("description_accueil", ""),
                     canonique="/", extra_head=identite_site(), actif="une", titre_exact=SITE.get("titre_accueil")))


def page_rubrique(slug, actus):
    r = ACTU[slug]
    liste = [a for a in actus if a["rubrique"] == slug]
    intro = r.get("intro") or f"Toute l'actualité « {r['nom']} » suivie par la rédaction d'{SITE['nom']}."
    contenu = (ariane([("Accueil", "/"), (r["nom"], f"/rubrique/{slug}")]) + f'<h1 class="titre-rubrique">{e(r["nom"])}</h1>'
               f'<p class="intro">{e(intro)}</p>')
    contenu += (f'<div class="grille grille-rubrique">{"".join(carte(a) for a in liste[:60])}</div>' if liste
                else "<p>Les premiers articles de cette rubrique arrivent bientôt.</p>")
    ecrire(f"/rubrique/{slug}", page(r["nom"], contenu, intro, f"/rubrique/{slug}", actif=slug, index=bool(liste)))


def _ancienne_actualite():
    """Ancienne page WordPress « Actualité » (/actualite/) : gardée à la même adresse, avec son title, sa description et son H1."""
    return lire_json(RACINE / "state" / "ancienne_actualite.json", None)


URL_ACTUALITE = "/actualite/" if (RACINE / "state" / "ancienne_actualite.json").exists() else "/actualite"


def page_actualite(actus):
    anc = _ancienne_actualite() or {}
    h1 = anc.get("h1") or "Toute l'actualité"
    contenu = (ariane([("Accueil", "/"), ("Actualité", URL_ACTUALITE)]) + f'<h1 class="titre-rubrique">{e(h1)}</h1>'
               '<p class="intro">Mises à jour, arnaques, forfaits, téléphones, applis : toutes nos informations, de la plus récente à la plus ancienne.</p>')
    contenu += '<div class="grille grille-rubrique">' + "".join(carte(a) for a in actus[:90]) + "</div>" if actus else "<p>Les premiers articles arrivent bientôt.</p>"
    if anc.get("html"):
        contenu += f'<section class="bloc texte-accueil"><div class="texte">{anc["html"]}</div></section>'
    desc = anc.get("description") if anc else "Toute l'actualité du mobile vue côté utilisateur : mises à jour iOS et Android, arnaques, forfaits, téléphones et applications."
    ecrire(URL_ACTUALITE, page("Actualité", contenu, desc, URL_ACTUALITE, titre_exact=anc.get("titre_exact"),
                               sans_description=bool(anc) and not anc.get("description")))


def page_guides(guides):
    contenu = ariane([("Accueil", "/"), ("Conseils", "/conseils")]) + '<h1 class="titre-rubrique">Nos conseils pratiques</h1>'
    contenu += '<p class="intro">Crédit, budget, démarches et recours : nos guides répondent aux questions les plus fréquentes.</p>'
    for s, sec in SECTIONS.items():
        lst = [g for g in guides if g["rubrique"] == s]
        if not lst:
            continue
        contenu += (f'<section class="bloc"><h2 class="titre-section"><a href="/conseils/{s}">{e(sec["nom"])}</a></h2>'
                    f'<div class="grille">{"".join(carte(g) for g in lst)}</div></section>')
        sc = (ariane([("Accueil", "/"), ("Conseils", "/conseils"), (sec["nom"], f"/conseils/{s}")])
              + f'<h1 class="titre-rubrique">{e(sec["nom"])}</h1>'
              + (f'<p class="intro">{e(sec["intro"])}</p>' if sec.get("intro") else "")
              + f'<div class="grille grille-rubrique">{"".join(carte(g) for g in lst)}</div>')
        ecrire(f"/conseils/{s}", page(sec["nom"], sc, sec.get("intro") or f"Nos guides : {sec['nom']}.", f"/conseils/{s}", actif=s))
    ecrire("/conseils", page("Conseils pratiques", contenu, f"Tous les guides pratiques de {SITE['nom']} : crédit, budget, démarches et recours.", "/conseils", actif="guides"))


def figure_photo(p, alt):
    if not p:
        return ""
    lic = ""
    if p.get("licence"):
        lic = f' · <a href="{e(p["licence_url"])}" rel="license nofollow">{e(p["licence"])}</a>' if p.get("licence_url") else f" · {e(p['licence'])}"
    src = f' · <a href="{e(p["page"])}" rel="nofollow noopener">{e(p.get("source", "Wikimedia Commons"))}</a>' if p.get("page") else ""
    return (f'<figure class="photo-article"><img src="{e(p["url"])}" alt="{e(alt)}" width="1200" height="750" fetchpriority="high">'
            f'<figcaption><span class="credit">Photo : {e(p.get("credit", ""))}{lic}{src}</span></figcaption></figure>')


def responsable_de(a):
    """Responsable éditorial d'un article : toujours le même pour un article donné."""
    liste = SITE.get("responsables") or []
    if not liste:
        return None
    return liste[int(hashlib.md5(a["slug"].encode()).hexdigest(), 16) % len(liste)]


def responsable_html(a):
    r = responsable_de(a)
    if not r:
        return ""
    nom = e(r["nom"])
    if r.get("lien"):
        nom = f'<a href="{e(r["lien"])}" rel="author noopener" target="_blank">{nom}</a>'
    de = "d'" if r["nom"][:1].upper() in "AEIOUHÉ" else "de "
    return f", sous la responsabilité éditoriale {de}{nom}"


def page_article(a, tous):
    rub = a["rubrique"]
    url = url_de(a)
    corps = markdown.markdown(html.escape(a["corps"], quote=False), extensions=["sane_lists"])
    sources = ""
    if SITE.get("afficher_sources") and a.get("sources"):
        sources = ('<aside class="sources"><h2>Sources</h2><ul>' + "".join(
            f'<li><a href="{e(s["url"])}" rel="nofollow noopener" target="_blank">{e(s["media"])}</a> : {e(s["titre"])}</li>'
            for s in a["sources"][:5]) + "</ul></aside>")
    chemin = [("Accueil", "/"), (nom_rub(rub), lien_rub(rub)), (a["titre"], url)]
    contenu = f"""{ariane(chemin[:2])}<article class="article"><header>
<a class="etiquette" href="{lien_rub(rub)}">{e(nom_rub(rub))}</a>
<h1>{e(a['titre'])}</h1><p class="chapeau">{e(a['chapeau'])}</p>
<p class="meta">Par <a href="/a-propos">la rédaction</a>{responsable_html(a)} · publié le <time datetime="{a['publie_le']}">{date_longue(a['publie_le'])}</time></p></header>
{figure_photo(a.get("photo"), a["titre"])}{pub("article_haut")}<div class="texte">{corps}</div>{pub("article_bas")}{sources}
<aside class="mention-ia">{e(SITE["mention_ia"])}</aside></article>{bloc_newsletter("article")}{bloc_a_lire("À lire aussi", a_lire(a, tous))}"""
    img = image_de(a)
    head = (ld_article("NewsArticle", a["titre"], a["chapeau"], url, a["publie_le"], None, img, nom_rub(rub), responsable_de(a))
            + ld_ariane(chemin) + og(a["titre"], a["chapeau"], img))
    ecrire(url, page(a["titre"], contenu, a["chapeau"], url, head, actif=rub))


def page_guide(g, tous):
    url = g["url"]
    rub = g["rubrique"]
    img = image_de(g)
    if g.get("figure") is False:
        figure = ""   # l'image est déjà dans le texte d'origine
    elif g.get("photo_url"):
        figure = figure_photo({"url": g["photo_url"], "credit": g.get("photo_credit", ""), "page": g.get("photo_page"),
                               "source": g.get("photo_source", "Pixabay")}, g["titre"])
    elif img:
        figure = f'<figure class="photo-article"><img src="{e(img)}" alt="{e(g.get("image_alt") or g["titre"])}"></figure>'
    else:
        figure = ""
    if g.get("maj"):
        meta = f'<p class="meta">Par <a href="/a-propos">la rédaction</a> · mis à jour le {date_longue(g["maj"], heure=False)}</p>'
    else:
        meta = f'<p class="meta">Par <a href="/a-propos">la rédaction</a> · publié le {date_longue(g["date"], heure=False)}</p>'
    chemin = [("Accueil", "/"), ("Conseils", "/conseils"), (nom_rub(rub), lien_rub(rub)), (g["titre"], url)]
    sommaire = ""
    titres = re.findall(r"<h2[^>]*>(.*?)</h2>", g["corps_html"], flags=re.S)
    corps = g["corps_html"]
    if url == SITE.get("url_mentions") and SITE.get("directeur_publication"):
        # ajout obligatoire (loi pour la confiance dans l'économie numérique) sous l'ancien texte, gardé tel quel
        corps += (f'<h2>Éditeur et directeur de publication</h2><p>Site édité par {e(SITE["nom"])}, site d\'information indépendant '
                  f'indépendant. Directeur de la publication : {e(SITE["directeur_publication"])}. '
                  f'Contact : {e(SITE.get("contact", ""))}.</p><p>Les articles d\'actualité sont rédigés par intelligence artificielle '
                  f'selon notre <a href="/charte-editoriale">charte éditoriale</a>.</p>')
    if len(titres) >= 3:
        items = []
        for i, t in enumerate(titres, 1):
            corps = corps.replace(f"<h2>{t}</h2>", f'<h2 id="s{i}">{t}</h2>', 1)
            items.append(f'<li><a href="#s{i}">{re.sub(r"<[^>]+>", "", t)}</a></li>')
        sommaire = f'<nav class="sommaire"><strong>Sommaire</strong><ol>{"".join(items)}</ol></nav>'
    faq = ""
    if g.get("faq"):
        faq = '<section class="faq"><h2>Questions fréquentes</h2>' + "".join(
            f'<details><summary>{e(q["q"])}</summary><p>{e(q["r"])}</p></details>' for q in g["faq"]) + "</section>"
    contenu = f"""{ariane(chemin[:3])}<article class="article guide"><header>
<a class="etiquette" href="{lien_rub(rub)}">{e(nom_rub(rub))} · Guide</a>
<h1>{e(g.get('h1') or g['titre'])}</h1>{f'<p class="chapeau">{e(g["chapeau"])}</p>' if g.get('chapeau') else ''}{meta}</header>
{figure}{sommaire}<div class="texte">{corps}</div>{faq}
{'<aside class="avertissement">' + e(g['avertissement']) + '</aside>' if g.get('avertissement') else ''}</article>
{bloc_newsletter("article")}{bloc_a_lire("À lire aussi", a_lire(g, tous))}"""
    head = (ld_article("Article", g["titre"], g.get("description") or g.get("chapeau", ""), url, g["date"], g.get("maj"), img, nom_rub(rub))
            + ld_ariane(chemin) + og(g.get("titre_exact") or g["titre"], g.get("description") or g.get("chapeau"), img))
    if g.get("faq"):
        head += jsonld({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": q["q"], "acceptedAnswer": {"@type": "Answer", "text": q["r"]}} for q in g["faq"]]})
    # pages reprises de WordPress : même title et même description qu'avant (aucune description si Yoast n'en avait pas)
    ancienne = g.get("origine") == "wordpress"
    ecrire(url, page(g["titre"], contenu, g.get("description") or g.get("chapeau", ""), url, head, actif=rub,
                     titre_exact=g.get("titre_exact"), sans_description=ancienne and not g.get("description")))


def pages_fixes(pages):
    for p in pages:
        for k in ("titre", "chapeau", "description"):
            if p.get(k):
                p[k] = str(p[k]).replace("{{nom}}", SITE["nom"]).replace("{{domaine}}", DOMAINE)
        contenu = f'<article class="article statique"><h1>{e(p["titre"])}</h1>'
        if p.get("chapeau"):
            contenu += f'<p class="chapeau">{e(p["chapeau"])}</p>'
        corps = (p["corps_html"].replace("{{contact}}", e(SITE.get("contact") or "[adresse e-mail à compléter]"))
                 .replace("{{nom}}", e(SITE["nom"])).replace("{{domaine}}", e(DOMAINE))
                 .replace("{{directeur}}", e(SITE.get("directeur_publication", ""))))
        contenu += f'<div class="texte">{corps}</div></article>'
        ecrire(p["url"], page(p["titre"], contenu, p.get("description", ""), p["url"], index=p.get("index", True)))
    ecrire("/404.html", page("Page introuvable", '<section class="vide"><h1>Page introuvable</h1><p>Cette page n\'existe pas ou plus. '
                             '<a href="/">Retour à l\'accueil</a> · <a href="/actualite">Toute l\'actualité</a></p></section>', index=False))
    ecrire("/410.html", page("Page supprimée", '<section class="vide"><h1>Cette page a été supprimée</h1><p>'
                             '<a href="/">Retour à l\'accueil</a> · <a href="/actualite">Toute l\'actualité</a></p></section>', index=False))


# ── .htaccess, flux, plans de site ───────────────────────────────────────

def htaccess():
    r = lire_json(RACINE / "state" / "redirections.json", {"301": [], "410": []})

    def q(s):
        return '"' + s.replace('"', '\\"') + '"'
    lignes = [
        "# Généré automatiquement par build.py : ne pas modifier à la main.",
        "DirectoryIndex index.html",
        "ErrorDocument 404 /404.html",
        "ErrorDocument 410 /410.html",
        "AddDefaultCharset UTF-8",
        "Options -Indexes",
        "DirectorySlash Off",
        "",
        "<IfModule mod_rewrite.c>",
        "RewriteEngine on",
        "# https et www (règle testée sur l'hébergement mutualisé OVH, sans boucle)",
        "RewriteCond %{SERVER_PORT} ^80$",
        f"RewriteRule .* https://{SITE['domaine']}%{{REQUEST_URI}} [R=301,L]",
        f"RewriteCond %{{HTTP_HOST}} !^{re.escape(SITE['domaine'])}$ [NC]",
        f"RewriteRule ^(.*)$ https://{SITE['domaine']}/$1 [R=301,L]",
        "",
        "# Ancien WordPress : administration et pages techniques fermées (le site n'utilise plus WordPress)",
        "RewriteRule ^(wp-login\\.php|xmlrpc\\.php|wp-admin|wp-cron\\.php|wp-signup\\.php|wp-trackback\\.php|readme\\.html|license\\.txt) - [G,L]",
        "RewriteRule ^(feed|comments/feed)/?$ /rss.xml [R=301,L]",
        "RewriteRule ^(author|category|tag)/ / [R=301,L]",
        f"RewriteRule ^actualite/page/[0-9]+/?$ {URL_ACTUALITE} [R=301,L]",
        "RewriteCond %{QUERY_STRING} (^|&)(p|page_id|cat|s)= [NC]",
        "RewriteRule ^(index\\.php)?$ /? [R=301,L]",
        "RewriteRule ^index\\.php$ / [R=301,L]",
        "# Anciennes adresses de l'accueil : /index.html -> / (seulement à la demande du visiteur, pas en interne)",
        "RewriteCond %{THE_REQUEST} \\s/index\\.html[\\s?] [NC]",
        "RewriteRule ^index\\.html$ / [R=301,L]",
        "",
        "# Adresses propres, sans extension ni barre finale : /actualite/mon-article est servie depuis actualite/mon-article.html",
        "RewriteCond %{DOCUMENT_ROOT}/$1/index.html !-f",
        "RewriteCond %{DOCUMENT_ROOT}/$1.html -f",
        "RewriteRule ^([a-z0-9/-]+?)/$ /$1 [R=301,L]",
        "# Anciennes pages WordPress gardées avec leur barre finale (dossier/index.html) : /page -> /page/",
        "RewriteCond %{DOCUMENT_ROOT}/$1/index.html -f",
        "RewriteCond %{DOCUMENT_ROOT}/$1.html !-f",
        "RewriteRule ^([a-z0-9/-]+[a-z0-9])$ /$1/ [R=301,L]",
        "RewriteCond %{DOCUMENT_ROOT}/$1.html -f",
        "RewriteRule ^([a-z0-9/-]+)$ /$1.html [L]",
        "</IfModule>",
        "",
        "# Fichiers .html servis sans extension : jamais d'accès direct à « page.html » en double",
        "<IfModule mod_rewrite.c>",
        "RewriteCond %{REQUEST_URI} !^/google[a-z0-9]+\\.html$",
        "RewriteCond %{THE_REQUEST} \\s/([a-z0-9/-]+)\\.html[\\s?] [NC]",
        "RewriteCond %{DOCUMENT_ROOT}/%1.html -f",
        "RewriteRule ^ /%1 [R=301,L]",
        "</IfModule>",
        "",
        "<IfModule mod_expires.c>",
        "ExpiresActive On",
        'ExpiresByType image/jpeg "access plus 1 year"',
        'ExpiresByType image/png "access plus 1 year"',
        'ExpiresByType image/webp "access plus 1 year"',
        'ExpiresByType text/css "access plus 1 week"',
        "</IfModule>",
        "",
        "# Anciennes pages fusionnées ou déplacées",
    ]
    lignes += [f"Redirect 301 {q(a)} {q(b)}" for a, b in r["301"]]
    lignes += ["", "# Anciennes pages supprimées"] + [f"Redirect gone {q(a)}" for a in r["410"]]
    (SORTIE / ".htaccess").write_text("\n".join(lignes) + "\n", encoding="utf-8")
    return len(r["301"]), len(r["410"])


def flux_et_sitemaps(actus, guides, pages):
    items = "".join(
        f"""<item><title>{e(a['titre'])}</title><link>{e(absolu(url_de(a)))}</link><guid>{e(absolu(url_de(a)))}</guid>
<pubDate>{format_datetime(dt(a['publie_le']))}</pubDate><category>{e(nom_rub(a['rubrique']))}</category>
<description>{e(a['chapeau'])}</description></item>""" for a in actus[:50])
    ecrire("/rss.xml", f"""<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom"><channel><title>{e(SITE['nom'])}</title><link>{e(absolu('/'))}</link>
<atom:link rel="hub" href="https://pubsubhubbub.appspot.com/"/><atom:link rel="self" type="application/rss+xml" href="{e(absolu('/rss.xml'))}"/>
<description>{e(SITE['slogan'])}</description><language>fr-fr</language>{items}</channel></rss>""")

    def url_xml(u, lastmod=None):
        lm = f"<lastmod>{lastmod}</lastmod>" if lastmod else ""
        return f"<url><loc>{e(absolu(u))}</loc>{lm}</url>"
    dernier = actus[0]["publie_le"] if actus else None
    urls = [url_xml("/", dernier), url_xml(URL_ACTUALITE, dernier), url_xml("/le-fil")] + ([url_xml("/conseils")] if SECTIONS else [])
    urls += [url_xml(f"/rubrique/{s}") for s in ACTU if any(a["rubrique"] == s for a in actus)]
    urls += [url_xml(f"/conseils/{s}") for s in SECTIONS if any(g["rubrique"] == s for g in guides)]
    urls += [url_xml(url_de(a), a["publie_le"]) for a in actus]
    urls += [url_xml(g["url"], g.get("maj") or g["date"]) for g in guides]
    urls += [url_xml(p["url"]) for p in pages if p.get("index", True)]
    ecrire("/sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           + "".join(urls) + "</urlset>")
    limite = maintenant() - timedelta(hours=48)
    news = "".join(
        f"""<url><loc>{e(absolu(url_de(a)))}</loc><news:news><news:publication><news:name>{e(SITE['nom'])}</news:name>
<news:language>fr</news:language></news:publication><news:publication_date>{a['publie_le']}</news:publication_date>
<news:title>{e(a['titre'])}</news:title></news:news></url>""" for a in actus if dt(a["publie_le"]) >= limite)
    ecrire("/news-sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
           'xmlns:news="http://www.google.com/schemas/sitemap-news/0.9">' + news + "</urlset>")
    ecrire("/robots.txt", f"User-agent: *\nAllow: /\nDisallow: /wp-admin/\n\nSitemap: {absolu('/sitemap.xml')}\n"
                          f"Sitemap: {absolu('/news-sitemap.xml')}\n")


def main():
    if SORTIE.exists():
        shutil.rmtree(SORTIE)
    SORTIE.mkdir()
    if (RACINE / "legacy").exists():
        shutil.copytree(RACINE / "legacy", SORTIE, dirs_exist_ok=True)
    for f in (RACINE / "static").iterdir():
        shutil.copy(f, SORTIE / f.name)

    actus = tous_les_articles()
    for a in actus:
        a["type"] = "actu"
    guides = charger_guides()
    visibles = [g for g in guides if not g.get("cache")]   # pages gardées en ligne mais absentes des menus et listes
    pages = charger_pages()
    tous = actus + visibles

    breves = charger_breves()
    page_accueil(actus, visibles, breves)
    page_fil(actus, breves)
    page_actualite(actus)
    for slug in ACTU:
        page_rubrique(slug, actus)
    if SECTIONS:
        page_guides(visibles)
    for a in actus:
        page_article(a, tous)
    for g in guides:
        page_guide(g, visibles)
    pages_fixes(pages)
    pages_newsletter()
    n301, n410 = htaccess()
    flux_et_sitemaps(actus, guides, pages)
    print(f"Site généré : {len(actus)} actus, {len(guides)} guides, {len(pages)} pages fixes, "
          f"{n301} redirections, {n410} suppressions → {SORTIE}")


if __name__ == "__main__":
    main()
