"""wanted.py - THE ROLES HE ASKED FOR BY NAME (28 Dec 2026, his account only). Pure, stdlib only, never raises.

His words: "all presale and sales engineering jobs need to pass qualification if their country is not low salary and if there are no indication that the salary is lower that 120k euro then they should be qualified as good to go",
"I'm good with any Director role in IT, Telecom, Cloud, Cyber Security", "any Innovation or not pure sales but Biz Dev roles but very senior like Director, Head of, VP", "all innovation roles in Cyber, AI, Cloud are good to go for me",
and about a rejected fibre rollout: he worked in Cogent, Colt, Bezeq International and Huawei (DWDM).

The models had called these "Presales management, not tech delivery" and "Telecom hardware rollout PM, not IT". So CODE decides them, after every rule of his that says no (level, country, salary, hybrid, consultant, his lessons).
  * The field must be shown: by the title, or by four different technology words in the posting ("Sales Engineer, pumps" is not his). Not shown or not readable = the models judge, as before. This file never rejects."""
from __future__ import annotations

import re

from .lowpay import PRESALES, SELLING, own_part

CORE = re.compile(r"\b(cloud|saas|paas|iaas|software|cyber\s?-?\s?security|cyber|information security|it security|network security|networks?|networking|telecom\w*|telekommunikation|telco|data ?cent(er|re)s?|artificial intelligence|machine learning|gen ?ai|llms?|agentic|"
                  r"kubernetes|devops|aws|azure|gcp|sase|sd-?wan|zero trust|siem|xdr|firewalls?|infrastructure as code|apis?|informatik|digital platforms?|edge computing|openstack|virtuali[sz]ation|fibre|fiber|dwdm|broadband)\b|(?-i:\b(IT|ICT|AI|KI|ISP|IoT|OT|SOC)\b)", re.I)
LEAD = re.compile(r"\b(director|direktor(in)?|head(?! (chef|coach|teacher|nurse))|(s|e)?vp|vice[- ]president|chief|cto|cio|ciso|managing director|general manager|leiter(in)?|bereichsleiter(in)?|abteilungsleiter(in)?)\b(?![\u2019\']s)", re.I)
VERY_SENIOR = re.compile(LEAD.pattern + r"|\bprincipal\b", re.I)
BIZDEV = re.compile(r"\b(business development|biz ?dev|partnerships?|partner (ecosystem|development|strategy|management)|alliances?|ecosystems?|go[- ]to[- ]market|gtm|strategy|strategic|ventures?|gesch\u00e4ftsentwicklung)\b", re.I)
INNOVATION = re.compile(r"\binnovations?\w*", re.I)
# selling only: he carried a quota, but "not pure sales". The models judge these.
PURE_SALES = re.compile(r"\b(sales|account|revenue|vertrieb\w*|commercial|customer success|inside sales|sdr|bdr)\b", re.I)
# a director of something that is not his field, whatever the company sells
OTHER = re.compile(r"\b(financ\w+|fp&a|accounting|controlling|tax|audit|treasury|actuar\w+|hr|human resources|people|talent|recruit\w+|legal|counsel|marketing|brand|communications|public relations|content|creative|design|ux|medical|clinical|nurs\w+|patient|pharmac\w+|"
                   r"biolog\w+|chemistry|laborator\w+|construction|real estate|facilit\w+|school|academic|student|admissions|fundraising|donor|philanthropy|event\w*|hotel|restaurant|merchandising|editorial|music|sports?|procurement|supply chain|manufacturing|plant|payroll|benefits|education\w*|assistant|assistenz|intern)\b", re.I)
TELECOM = re.compile(r"\b(fttx|ftth|fttb|fttc|glasfaser\w*|fib(er|re)([- ]?optics?)?|breitband\w*|broadband|telecom\w*|telekommunikation\w*|telco|dwdm|optical (network|transport)\w*|isp|carrier (network|services|ethernet)|dark fib(er|re)|5g|mobile networks?|mobilfunk\w*|sd-?wan|submarine cable|backbone)\b", re.I)
DELIVERY = re.compile(r"\b(projects?|program(me)?s?|projekt\w*|programm\w*|deliver\w*|rollout|roll-out|transition|deployment|implementation|pmo)\b", re.I)

AI = re.compile(r"(?-i:\b(AI|KI|GenAI|LLMs?)\b)|\bartificial intelligence|\bk\u00fcnstliche intelligenz|\bmachine learning\b|\bagentic\b|\bgenerative\b|\bautomation\b(?=.*\b(?-i:AI)\b)", re.I)
AI_ROLE = re.compile(r"\b(lead|leader|manager\w*|owner|strateg\w*|transformation|adoption|enablement|consulting|evangelist|advocate|officer|advis(o|e)r|solutions?|products?|governance|partner\w*)\b", re.I)
LABEL = {"ai": "AI role, you build AI products yourself", "presales": "Presales or sales engineering, you want these", "innovation": "Innovation role in your field, you want these", "director": "Director level in your field, you want these",
         "bizdev": "Senior business development, you want these", "telecom": "Telecom project, your field"}


def field(title: str, text: str = "") -> bool:
    """Is it IT, telecom, cloud, cyber or AI? Shown by the title, or by four different words of the posting itself."""
    if CORE.search(str(title or "")):
        return True
    return len({re.sub(r"[\s-]+|s$", "", m.group(0).lower()) for m in CORE.finditer(own_part(text)[:20000])}) >= 4


def kind(title: str, text: str = "") -> str:
    """'' or presales / telecom / innovation / bizdev / director."""
    t = re.sub(r"\s+", " ", str(title or ""))
    if not t.strip():
        return ""
    if TELECOM.search(t) and DELIVERY.search(t):
        return "telecom"
    if not field(t, text) and not re.search(r"\bpre-?\s?sales?\b", t, re.I):       # the word presales is an IT word; "sales engineer" can be pumps
        return ""
    if PRESALES.search(t):
        return "presales"
    if re.search(r"\b(solutions?|customer|partner|field) engineer\w*", t, re.I) and len({x.group(0).lower() for x in SELLING.finditer(own_part(text))}) >= 2:
        return "presales"                                   # the vendor's other name for a sales engineer; the posting has to say so
    core = bool(CORE.search(t))
    if OTHER.search(t) and not (core and not re.search(r"\b(marketing|recruit\w+|talent|legal|counsel|medical|clinical|education\w*|assistant|assistenz)\b", t, re.I)):
        return ""
    if AI.search(t) and (DELIVERY.search(t) or AI_ROLE.search(t) or LEAD.search(t)) and not PURE_SALES.search(t):
        return "ai"                                        # 28 Dec 2026, his words: "why I do not see AI in this list? what we are doing with AI is legendary"
    if INNOVATION.search(t):
        return "innovation"
    if VERY_SENIOR.search(t) and BIZDEV.search(t) and not re.search(r"\b(sales|account|vertrieb\w*)\b", t, re.I):
        return "bizdev"
    if LEAD.search(t) and not PURE_SALES.search(t):
        return "director"
    return ""


# what the models had written about a rejection that these words of his overrule: such a job is scored again, by the new rules
OLD_WHY = re.compile(r"(?-i:\bAI\b)|artificial intelligence|machine learning|pre-?sales|sales engineer|solutions? engineer|telecom|telekom|telco|fib(er|re)|glasfaser|network (roll|build|infra)|hardware rollout|innovation|business development|biz ?dev|partnership|alliance|director|head of|\bvp\b|leadership|executive|strategy|too senior|^far away: asia-pacific", re.I)
# these are decided by code from the posting; the same answer would come back
STAYS = re.compile(r"^(low pay: (?!consultant)|hybrid|posting in|too technical|like a job you rejected|must live|citizens only|security clearance|employees only|on-site in|duplicate of|no longer online|rejected by you|skipped by you|paused by you|contract)", re.I)


def again(title: str, location: str, why: str) -> bool:
    """Was this OLD rejection one that his new words overrule?"""
    from . import lowpay as LP
    if STAYS.search(str(why or "").strip()) or LP.reject(title, location, ""):
        return False
    t = str(title or "")
    named = bool(AI.search(t) and (DELIVERY.search(t) or AI_ROLE.search(t)) and not PURE_SALES.search(t) or PRESALES.search(t) or INNOVATION.search(t) or (TELECOM.search(t) and DELIVERY.search(t)) or (LEAD.search(t) and not OTHER.search(t) and not PURE_SALES.search(t)) or (VERY_SENIOR.search(t) and BIZDEV.search(t)))
    return named or bool(OLD_WHY.search(str(why or "")))


# HOW HE PRESENTS HIMSELF FOR SUCH A ROLE: the facts are his (candidate.md ## role_focus), only the choice is code
FACTS = {"ai": ("role_ai", "role_ai_stack", "role_founder"), "presales": ("role_presales", "role_quota", "role_ai"), "telecom": ("role_telecom",), "innovation": ("role_ai", "role_ai_stack", "role_founder"), "director": ("role_founder", "role_quota", "role_ai"), "bizdev": ("role_quota", "role_founder", "role_presales", "role_ai")}
AIM = {"ai": "somebody who builds AI products himself and runs them in production: name the products, the architecture and the tools", "presales": "a presales / sales engineering leader: discovery, solution design, demos and proofs of concept, bids, working with the sales team",
       "telecom": "a telecom programme manager: network rollouts, carriers, suppliers, field delivery", "innovation": "an innovation leader who builds new products and brings them into production",
       "director": "a director: strategy, budget, teams, results for the business", "bizdev": "a senior business developer: new markets, partners, revenue, not order taking"}


def focus(title: str, text: str, profile: str) -> tuple:
    """-> (kind, block for the writer). ('', '') when the job is none of these or he wrote no facts for it."""
    k = kind(title, text)
    if not k:
        return "", ""
    from . import usjob as US
    f = US.presence(profile, "role_focus")
    facts = [f[x] for x in FACTS[k] if f.get(x)]
    if not facts:
        return k, ""
    return k, ("## what counts for THIS role (facts from the candidate, use the ones that answer the posting)\n%s\n"
               "Aim the headline, the summary, the order of the bullets and the reasons of the letter at %s. Never change a job title, an employer or a date.\n\n" % ("\n".join("- " + x for x in facts), AIM[k]))
