"""ONE ROLE, MANY LANGUAGES - a fixed word list, never a model (2026-12-11).

"project manager" matched only English titles, so Stapply's EURES / Bundesagentur rows (written in
German, French, Dutch, ...) were invisible to it. When the Job title contains a role below, the title
filter becomes: (the English role) OR (any listed variant), plus every OTHER word the user typed
("senior project manager" still requires "senior"). The search log prints the exact list searched
and how many of the returned jobs each variant matched - nothing is hidden behind a translation.

A variant is a list of words that must ALL appear in the title (case-insensitive substrings), so
"projektmanager" also matches "Projektmanagerin" and "Projektmanager (m/w/d)".
Languages: English variants, de, fr, nl, es, it, pl, he, sv, da, no, fi.
"""
from __future__ import annotations

import re

ROLES = {
    "project manager": [
        "project lead", "project leader", "projektmanager", "projektleiter", "projektleitung",
        "chef de projet", "responsable de projet", "projectmanager", "projectleider", "jefe de proyecto",
        "gerente de proyecto", "director de proyecto", "responsabile di progetto", "project manager",
        "capo progetto", "kierownik projektu", "menedżer projektu", "מנהל פרויקט", "מנהלת פרויקט",
        "מנהל פרויקטים", "מנהלת פרויקטים", "projektledare", "projektchef", "projektleder", "prosjektleder",
        "projektipäällikkö"],
    "program manager": [
        "programme manager", "programmmanager", "programmleiter", "directeur de programme",
        "programmamanager", "director de programa", "responsabile di programma", "kierownik programu",
        "מנהל תוכנית", "programledare", "programleder", "ohjelmapäällikkö"],
    "product manager": [
        "product owner", "produktmanager", "chef de produit", "productmanager", "gerente de producto",
        "responsabile di prodotto", "menedżer produktu", "מנהל מוצר", "מנהלת מוצר", "produktchef",
        "produktansvarig", "produktleder", "tuotepäällikkö"],
    "software engineer": [
        "software developer", "softwareentwickler", "software-entwickler", "softwareingenieur",
        "ingénieur logiciel", "développeur", "softwareontwikkelaar", "ingeniero de software",
        "desarrollador", "sviluppatore software", "ingegnere del software", "programista",
        "inżynier oprogramowania", "מהנדס תוכנה", "מפתח תוכנה", "מפתחת תוכנה", "mjukvaruutvecklare",
        "systemutvecklare", "softwareudvikler", "systemutvikler", "ohjelmistokehittäjä"],
    "data engineer": [
        "datenengineer", "dateningenieur", "ingénieur données", "ingénieur data", "data-engineer",
        "ingeniero de datos", "ingegnere dei dati", "inżynier danych", "מהנדס נתונים", "dataingenjör",
        "dataingeniør"],
    "data scientist": [
        "datenwissenschaftler", "scientifique des données", "científico de datos", "data-scientist",
        "analityk danych", "מדען נתונים", "מדענית נתונים"],
    "devops engineer": [
        "devops", "site reliability", "plattformingenieur", "platform engineer", "ingénieur devops",
        "ingeniero devops", "inżynier devops", "מהנדס devops"],
    "cloud architect": [
        "cloud-architekt", "cloud architekt", "architecte cloud", "arquitecto cloud", "architetto cloud",
        "architekt chmury", "ארכיטקט ענן", "molnarkitekt"],
    "solution architect": [
        "solutions architect", "lösungsarchitekt", "solution-architekt", "architecte solution",
        "arquitecto de soluciones", "architetto di soluzioni", "architekt rozwiązań", "ארכיטקט פתרונות"],
    "business analyst": [
        "business-analyst", "geschäftsanalyst", "analyste métier", "analyste fonctionnel",
        "bedrijfsanalist", "analista de negocio", "analista funzionale", "analityk biznesowy",
        "אנליסט עסקי", "verksamhetsanalytiker", "forretningsanalytiker"],
    "account manager": [
        "key account manager", "account executive", "kundenbetreuer", "vertriebsmitarbeiter",
        "chargé de clientèle", "ingénieur commercial", "accountmanager", "ejecutivo de cuentas",
        "gestor de cuentas", "responsabile commerciale", "opiekun klienta", "מנהל לקוחות", "מנהלת לקוחות",
        "kundansvarig", "säljare", "kundeansvarlig", "myyntipäällikkö"],
    "sales manager": [
        "head of sales", "vertriebsleiter", "verkaufsleiter", "directeur commercial", "responsable commercial",
        "verkoopmanager", "director de ventas", "jefe de ventas", "direttore commerciale",
        "kierownik sprzedaży", "מנהל מכירות", "försäljningschef", "salgschef", "myyntijohtaja"],
    "qa engineer": [
        "test engineer", "quality assurance", "softwaretester", "testingenieur", "ingénieur test",
        "ingénieur qa", "testanalist", "ingeniero de pruebas", "ingegnere test", "tester", "inżynier testów",
        "בודק תוכנה", "מהנדס בדיקות", "testare", "testingeniør"],
    "security engineer": [
        "cyber security", "cybersecurity", "it-sicherheit", "informationssicherheit", "sicherheitsingenieur",
        "ingénieur sécurité", "cybersécurité", "ingeniero de seguridad", "ciberseguridad",
        "sicurezza informatica", "bezpieczeństwo it", "מהנדס אבטחה", "סייבר", "informationssäkerhet",
        "it-sikkerhed", "tietoturva"],
    "network engineer": [
        "netzwerkingenieur", "netzwerkadministrator", "ingénieur réseau", "netwerkbeheerder",
        "ingeniero de redes", "ingegnere di rete", "inżynier sieci", "מהנדס רשתות", "nätverkstekniker",
        "netværksingeniør", "verkkoasiantuntija"],
    "scrum master": ["agile coach", "agile master"],
    "marketing manager": [
        "marketingmanager", "marketing-manager", "responsable marketing", "chef de produit marketing",
        "gerente de marketing", "responsabile marketing", "kierownik marketingu", "מנהל שיווק",
        "marknadschef", "marketingchef", "markkinointipäällikkö"],
    "recruiter": [
        "talent acquisition", "personalreferent", "chargé de recrutement", "recruteur", "reclutador",
        "selezionatore", "rekruter", "מגייס", "מגייסת", "rekryterare", "rekrutteringskonsulent"],
    "accountant": [
        "buchhalter", "finanzbuchhalter", "comptable", "boekhouder", "contable", "contabile", "księgowy",
        "księgowa", "מנהל חשבונות", "מנהלת חשבונות", "redovisningsekonom", "bogholder", "regnskapsmedarbeider",
        "kirjanpitäjä"],
    "consultant": [
        "berater", "beraterin", "consultante", "adviseur", "consultor", "consulente", "konsultant", "יועץ",
        "יועצת", "konsult", "konsulent"],
}


def _norm(s) -> str:
    return re.sub(r"\s+", " ", str(s or "").strip().lower())


def expand(query: str, translate: bool = True) -> dict:
    """-> {"role": str|None, "alternatives": [[words...], ...], "extra": [words...]}.
    Without a known role (or translate=False) it is exactly the old rule: every typed word."""
    q = _norm(query)
    words = [w for w in q.replace(",", " ").split() if w]
    if translate:
        for role in sorted(ROLES, key=len, reverse=True):          # longest role first
            if re.search(r"(^|\s)" + re.escape(role) + r"(\s|$)", q):
                extra = [w for w in re.sub(r"(^|\s)" + re.escape(role) + r"(\s|$)", " ", q).split() if w]
                alts = [role.split()] + [_norm(v).split() for v in ROLES[role]]
                seen, uniq = set(), []
                for a in alts:
                    k = " ".join(a)
                    if k not in seen:
                        seen.add(k)
                        uniq.append(a)
                return {"role": role, "alternatives": uniq, "extra": extra[:8]}
    return {"role": None, "alternatives": [words[:8]] if words else [], "extra": []}


def sql(expansion: dict, like) -> tuple:
    """-> (where_fragments, args) for a `title` column; `like` turns a word into a LIKE pattern."""
    where, args = [], []
    alts = [a for a in expansion["alternatives"] if a]
    if alts:
        ors = []
        for a in alts:
            ors.append("(" + " AND ".join(["title LIKE ?"] * len(a)) + ")")
            args += [like(w) for w in a]
        where.append("(" + " OR ".join(ors) + ")")
    for w in expansion["extra"]:
        where.append("title LIKE ?")
        args.append(like(w))
    return where, args


def matches(expansion: dict, title) -> str:
    """The first variant the title matches ('' = none), extras required. PURE."""
    t = str(title or "").lower()
    if not all(w in t for w in expansion["extra"]):
        return ""
    alts = [a for a in expansion["alternatives"] if a]
    if not alts:
        return "*"
    for a in alts:
        if all(w in t for w in a):
            return " ".join(a)
    return ""


def describe(expansion: dict) -> str:
    if not expansion["role"]:
        return ""
    return "title searched as '%s' in %d forms: %s%s" % (
        expansion["role"], len(expansion["alternatives"]),
        " | ".join(" ".join(a) for a in expansion["alternatives"]),
        (" - and also required: " + " ".join(expansion["extra"])) if expansion["extra"] else "")
