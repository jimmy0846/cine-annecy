"""Séances des cinémas d’Annecy, relevées sur AlloCiné, écrites dans site/index.html.

Usage : python cine.py
"""
import concurrent.futures
import datetime
import json
import pathlib
import re
import time
import urllib.request

SALLES = {  # code AlloCiné : nom affiché, dans l’ordre des filtres
    "P0996": "Pathé",
    "W7461": "Mégarama",
    "G0FRV": "Ciné de la Cité",
    "P9932": "La Turbine",
    "W0115": "Le Rabelais",
    "P0526": "Les Nemours",
    "P0697": "Auditorium Seynod",
    "P9023": "Le Mikado",
}
JOURS = 8  # AlloCiné publie environ une semaine
AGE_CLASSIQUE = 10  # un film de 10 ans et plus compte comme classique
FORMATS = {"F_3D": "3D", "E_4D_EMOTION": "4D", "IMAX": "IMAX"}  # ceux qui changent la séance (lunettes, prix)
MARQUE = "DONNEES"  # endroit de page.html où vont les séances
ICI = pathlib.Path(__file__).parent


def lire(url):
    requete = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for essai in range(3):
        try:
            with urllib.request.urlopen(requete, timeout=30) as reponse:
                donnees = json.load(reponse)
            break
        except OSError:  # réseau ou HTTP : on réessaie deux fois
            if essai == 2:
                raise
            time.sleep(3)
    # Un jour sans séance revient aussi en « erreur », avec l’un de ces deux messages.
    if donnees.get("error") and donnees.get("message") not in ("next.showtime.on", "no.showtime.error"):
        raise RuntimeError(f"AlloCiné renvoie une erreur pour {url} : {donnees.get('message')}")
    return donnees


def seances_du_jour(salle, jour):
    base = f"https://www.allocine.fr/_/showtimes/theater-{salle}/d-{jour}/"
    page = lire(base)
    resultats = page["results"]
    for numero in range(2, page["pagination"]["totalPages"] + 1):
        resultats += lire(f"{base}p-{numero}/")["results"]
    return resultats


def duree(texte):
    """'2h 05min' devient '2 h 05' (espaces fines insécables)."""
    trouve = re.fullmatch(r"(\d+)h (\d+)min", texte or "")
    if not trouve or trouve.group(0) == "0h 00min":
        return ""
    heures, minutes = int(trouve[1]), int(trouve[2])
    return f"{heures}\u202fh\u202f{minutes:02d}" if heures else f"{minutes}\u202fmin"


def film(m, annee_en_cours):
    annee = (m.get("data") or {}).get("productionYear")
    reprise = any(sortie.get("name") == "ReRelease" for sortie in m.get("releases") or [])
    real = next(
        (
            f"{c['person'].get('firstName') or ''} {c['person'].get('lastName') or ''}".strip()
            for c in m.get("credits") or []
            if (c.get("position") or {}).get("name") == "DIRECTOR" and c.get("person")
        ),
        "",
    )
    affiche = (m.get("poster") or {}).get("path") or ""
    return {
        "titre": m["title"],
        "annee": annee,
        "duree": duree(m.get("runtime")),
        "real": real,
        "affiche": f"https://fr.web.img6.acsta.net/c_210_280{affiche}" if affiche.startswith("/") else "",
        "classique": bool(annee and annee <= annee_en_cours - AGE_CLASSIQUE) or reprise,
    }


def reservation(seance):
    for billetterie in (seance.get("data") or {}).get("ticketing") or []:
        if billetterie.get("provider") == "default":
            url = (billetterie.get("urls") or [""])[0]
            return url if url.startswith("https://") else ""  # jamais de lien javascript: ou autre
    return ""


def assembler(brut, aujourdhui):
    """brut : {(code salle, 'AAAA-MM-JJ'): résultats AlloCiné}. Renvoie les données de la page."""
    films, index, seances, deja_vues = [], {}, [], set()
    codes = list(SALLES)
    for (salle, _jour), resultats in sorted(brut.items()):
        for resultat in resultats:
            m = resultat.get("movie")
            if not m:
                continue
            if m["internalId"] not in index:
                index[m["internalId"]] = len(films)
                films.append(film(m, aujourdhui.year))
            for liste in resultat["showtimes"].values():
                for s in liste or []:
                    if s["internalId"] in deja_vues:  # une séance peut figurer sous deux rubriques
                        continue
                    deja_vues.add(s["internalId"])
                    marques = [FORMATS[x] for x in (s.get("projection") or []) + (s.get("experience") or []) if x in FORMATS]
                    seances.append([
                        index[m["internalId"]],
                        codes.index(salle),
                        s["startsAt"][:16],
                        "VO" if s["diffusionVersion"] == "ORIGINAL" else "VF",  # VF = doublé ou film français
                        " ".join(marques),
                        reservation(s),
                    ])
    seances.sort(key=lambda s: (s[2], s[1]))
    return {"salles": list(SALLES.values()), "films": films, "seances": seances}


def page_html(modele, donnees):
    """Met les données dans la page. Tout « < » est échappé : un titre ne peut ni fermer ni piéger le bloc <script>."""
    assert modele.count(MARQUE) == 1, f"page.html doit contenir {MARQUE} une seule fois"
    texte = json.dumps(donnees, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    return modele.replace(MARQUE, texte)


def main():
    aujourdhui = datetime.date.today()
    jours = [(aujourdhui + datetime.timedelta(days=i)).isoformat() for i in range(JOURS)]
    taches = [(salle, jour) for salle in SALLES for jour in jours]
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        brut = dict(zip(taches, pool.map(lambda t: seances_du_jour(*t), taches)))
    donnees = assembler(brut, aujourdhui)
    donnees["maj"] = datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="minutes")

    sortie = ICI / "site" / "index.html"
    sortie.parent.mkdir(exist_ok=True)
    sortie.write_text(page_html((ICI / "page.html").read_text(encoding="utf-8"), donnees), encoding="utf-8")
    print(f"{len(donnees['films'])} films, {len(donnees['seances'])} séances, écrit dans {sortie}")


if __name__ == "__main__":
    main()
