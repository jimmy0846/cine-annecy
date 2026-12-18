import datetime
import json
import unittest

import cine


def seance(ident, debut, version, lien="https://billet.example/1", projection=("DIGITAL",), experience=None):
    return {"internalId": ident, "startsAt": debut, "diffusionVersion": version,
            "projection": list(projection), "experience": experience,
            "data": {"ticketing": [{"provider": "relay", "urls": ["https://relay.example"]},
                                   {"provider": "default", "urls": [lien]}]}}


def resultat(ident, titre, annee, seances, sorties=("Released",), affiche="/img/aa/bb.jpg", duree="2h 05min"):
    film = {"internalId": ident, "title": titre, "data": {"productionYear": annee}, "runtime": duree,
            "releases": [{"name": n} for n in sorties], "poster": {"path": affiche} if affiche else None,
            "credits": [{"person": {"firstName": "Agnès", "lastName": "Varda"}, "position": {"name": "DIRECTOR"}}]}
    return {"movie": film, "showtimes": {"original_st": seances, "multiple": []}}


class Assembler(unittest.TestCase):
    def test_seances_de_la_semaine(self):
        cleo = seance(10, "2026-12-18T20:30:00", "LOCAL")
        brut = {
            ("P9023", "2026-12-18"): [resultat(1, "Cléo de 5 à 7", 1962, [cleo])],
            ("P0996", "2026-12-18"): [resultat(2, "Dune", 2026, [
                seance(20, "2026-12-18T21:00:00", "ORIGINAL", projection=("F_3D",), experience=["E_4D_EMOTION"]),
                seance(21, "2026-12-18T14:00:00", "DUBBED", lien="javascript:alert(1)"),
            ], affiche=None, duree="0h 00min")],
            ("P0526", "2026-12-19"): [resultat(3, "Reprise récente", 2021, [seance(30, "2026-12-19T18:00:00", "ORIGINAL")],
                                              sorties=("Released", "ReRelease"), duree="0h 50min")],
            ("P9023", "2026-12-19"): [resultat(1, "Cléo de 5 à 7", 1962, [cleo])],  # même séance vue deux fois
        }
        d = cine.assembler(brut, datetime.date(2026, 12, 18))
        films = {f["titre"]: f for f in d["films"]}

        self.assertEqual({t: f["classique"] for t, f in films.items()},
                         {"Dune": False, "Cléo de 5 à 7": True, "Reprise récente": True})  # âge ou reprise
        self.assertEqual({t: f["duree"] for t, f in films.items()},
                         {"Dune": "", "Cléo de 5 à 7": "2\u202fh\u202f05", "Reprise récente": "50\u202fmin"})
        self.assertEqual(films["Dune"]["affiche"], "")
        self.assertEqual(films["Cléo de 5 à 7"]["affiche"], "https://fr.web.img6.acsta.net/c_210_280/img/aa/bb.jpg")
        self.assertEqual(films["Cléo de 5 à 7"]["real"], "Agnès Varda")
        lisible = [[d["films"][f]["titre"], d["salles"][s], *reste] for f, s, *reste in d["seances"]]
        self.assertEqual(lisible, [  # triées par heure, sans doublon
            ["Dune", "Pathé", "2026-12-18T14:00", "VF", "", ""],  # lien javascript: refusé
            ["Cléo de 5 à 7", "Le Mikado", "2026-12-18T20:30", "VF", "", "https://billet.example/1"],  # film français
            ["Dune", "Pathé", "2026-12-18T21:00", "VO", "3D 4D", "https://billet.example/1"],
            ["Reprise récente", "Les Nemours", "2026-12-19T18:00", "VO", "", "https://billet.example/1"],
        ])


class PageHtml(unittest.TestCase):
    def test_un_titre_piege_reste_dans_le_bloc(self):
        titre = "</script><!--<script>alert(1)</script>"
        html = cine.page_html('<script type="application/json">DONNEES</script>', {"films": [{"titre": titre}]})
        bloc = html.split(">", 1)[1].rsplit("</script>", 1)[0]
        self.assertNotIn("<", bloc)  # rien ne peut fermer le bloc ni le faire passer en mode « commentaire »
        self.assertEqual(json.loads(bloc)["films"][0]["titre"], titre)


if __name__ == "__main__":
    unittest.main()
