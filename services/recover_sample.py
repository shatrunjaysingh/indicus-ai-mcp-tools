"""Sample remittances for the Dental AI demo: one fictional dental group, 90 days.

    .venv/bin/python services/recover_sample.py                 # writes data/recover/
    .venv/bin/python services/recover_sample.py --end 2027-03-05 --out /tmp/rc

"Bright Smile Dental", two offices, five fictional payers. Four have a contract
and a fee schedule; the fifth has none. Three send X12 835 files, one sends paper
EOBs (keyed into a remittance spreadsheet), and one sends 835s with no contract
on file. Every name, member id, NPI and tax id is made up: the NPIs start 1999
and the tax id is 99-9999901, which no one has been issued.

Known problems are planted and every one is listed in manifest.json with the
finding Dental AI should reach (kind and amount in cents):

    crown_underpayment   Summit Crest allows crowns (D2740/D2750) 7% below
                         contract for one calendar month             underpaid
    leased_network       Harborline prices a few claims at Keystone's
                         (lower) fee schedule                         underpaid
    srp_attachment       SRP (D4341/D4342) denied CO-252, remark N706
                         (perio charting missing)                     denied
    implant_auth         Implants (D6010) denied CO-197 (no
                         authorization)                               denied
    frequency            Prophylaxis (D1110) reduced CO-119
                         (frequency limit reached)                    reduced
    alternate_benefit    Posterior composite (D2391) paid at the
                         amalgam (D2140) rate, CO-169                 reduced
    short_payment        A paper EOB pays less than allowed minus the
                         patient's share, with no reason              underpaid
    no_contract          Copperleaf has no contract on file           unknown

Everything else is paid exactly at contract, with a CO-45 contractual write-off
and PR-1/PR-2/PR-3 patient shares. Each line balances (billed = paid + every
adjustment), claim totals are the sum of their lines and each 835's BPR total is
the sum of its claim payments. The one deliberate exception is the short
payment, which is the point of it; the manifest records it.

Deterministic: a fixed random seed, and every date counts back from --end (the
last payment Friday, 2026-12-04 by default), so the same arguments write the
same bytes.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import tempfile
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

SEED = 835
DEFAULT_END = date(2026, 12, 4)
OUT = Path(__file__).resolve().parents[1] / "data" / "recover"

PRACTICE = {
    "name": "Bright Smile Dental",
    "npi": "1999999901",
    "tax_id": "99-9999901",
    "locations": ["Elm Street", "Lakeside"],
    "providers": {
        "Dr. Anika Rao": "1999999919",
        "Dr. Marcus Lee": "1999999927",
        "Dr. Elena Ortiz": "1999999935",
    },
}

#: The practice's own charges (what it bills every payer), in dollars.
BILLED = {
    "D0120": 65, "D0150": 120, "D0210": 150, "D0274": 75, "D1110": 115, "D1120": 80,
    "D1206": 45, "D2140": 165, "D2330": 195, "D2391": 225, "D2740": 1350, "D2750": 1295,
    "D2950": 315, "D3330": 1250, "D4341": 285, "D4342": 210, "D4910": 155, "D7140": 210,
    "D7210": 365, "D6010": 2400,
}

#: Contracted allowances, in dollars, one column per payer key below.
#:          summit harbor keystone bayview
FEES = {
    "D0120": (48, 44, 36, 46),
    "D0150": (82, 76, 62, 79),
    "D0210": (112, 104, 86, 108),
    "D0274": (56, 52, 43, 54),
    "D1110": (84, 78, 64, 81),
    "D1120": (60, 55, 45, 57),
    "D1206": (34, 31, 26, 32),
    "D2140": (118, 110, 92, 114),
    "D2330": (141, 132, 109, 137),
    "D2391": (162, 151, 126, 156),
    "D2740": (905, 860, 745, 880),
    "D2750": (872, 828, 712, 845),
    "D2950": (228, 214, 178, 221),
    "D3330": (905, 846, 702, 874),
    "D4341": (208, 194, 162, 201),
    "D4342": (152, 141, 118, 146),
    "D4910": (112, 104, 87, 108),
    "D7140": (148, 138, 115, 143),
    "D7210": (262, 245, 204, 253),
    "D6010": (1680, 1590, 1340, 1625),
}
CONTRACTED = ("summit", "harbor", "keystone", "bayview")


@dataclass(frozen=True)
class Payer:
    key: str
    name: str
    code: str
    channel: str  # "835" or "paper"
    network: str
    contract: str  # "" when there is none
    appeal_window_days: int
    channels: tuple[str, ...]
    share: float  # of the practice's patients


PAYERS = {
    p.key: p
    for p in (
        Payer("summit", "Summit Crest Dental PPO", "SCD01", "835", "Summit Crest PPO",
              "Summit Crest PPO fee schedule", 180, ("portal",), 0.31),
        Payer("harbor", "Harborline Dental Plan", "HLD01", "835", "Harborline Select",
              "Harborline Select participating agreement", 90, ("portal", "fax"), 0.26),
        Payer("keystone", "Keystone Value Dental Network", "KVN01", "835", "Keystone Value",
              "Keystone Value network agreement", 90, ("portal",), 0.25),
        Payer("bayview", "Bayview Benefit Administrators", "BBA01", "paper", "Bayview TPA",
              "Bayview Benefit Administrators PPO", 120, ("mail", "fax"), 0.18),
        Payer("copper", "Copperleaf Health Plans", "CHP01", "835", "", "", 90, ("portal",), 0.0),
    )
}

PREVENTIVE = {"D0120", "D0150", "D0210", "D0274", "D1110", "D1120", "D1206"}
MAJOR = {"D2740", "D2750", "D2950", "D6010"}

FIRST = ["Avery", "Jordan", "Priya", "Mateo", "Hannah", "Owen", "Lucia", "Ethan", "Maya", "Caleb",
         "Nora", "Isaac", "Leah", "Gavin", "Rosa", "Theo", "Ines", "Wyatt", "Clara", "Jonah",
         "Talia", "Felix", "Aisha", "Rhys", "Mira", "Declan", "Sofia", "Emmett", "Yara", "Silas"]
LAST = ["Marlowe", "Quinlan", "Ashby", "Pellham", "Okafor", "Brandt", "Castell", "Ferris",
        "Halloran", "Iverson", "Kessler", "Lindqvist", "Moreau", "Navarre", "Ostrander",
        "Penrose", "Radley", "Sterling", "Thorne", "Underhill", "Vance", "Whitcombe", "Yardley",
        "Zeller", "Albright", "Benning", "Corliss", "Dunmore", "Ellery", "Fairbanks"]


def c(dollars: float | Decimal) -> int:
    return int((Decimal(str(dollars)) * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def pct(cents: int, rate: str) -> int:
    return int((Decimal(cents) * Decimal(rate)).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def money(cents: int) -> str:
    return f"{cents / 100:.2f}"


def fee(payer: str, code: str) -> int:
    return c(FEES[code][CONTRACTED.index(payer)])


# --- the data ---------------------------------------------------------------------------------


@dataclass
class Patient:
    id: int
    first: str
    last: str
    payer: str
    member_id: str
    child: bool
    deductible_met: set[int] = field(default_factory=set)  # years


@dataclass
class Line:
    code: str
    billed: int
    paid: int
    allowed: int | None  # AMT*B6; None when the payer sends none (a denial)
    adjustments: list[tuple[str, str, int]]
    remarks: list[str] = field(default_factory=list)
    expected_kind: str = "paid_correctly"
    expected_cents: int | None = 0
    case: str = ""
    note: str = ""

    @property
    def patient_share(self) -> int:
        return sum(a for g, _, a in self.adjustments if g == "PR")


@dataclass
class Claim:
    pcn: str
    payer: str
    patient: Patient
    location: str
    provider: str
    dos: date
    pay_date: date = DEFAULT_END
    status: str = "1"
    payer_claim: str = ""
    lines: list[Line] = field(default_factory=list)
    file: str = ""

    @property
    def billed(self) -> int:
        return sum(ln.billed for ln in self.lines)

    @property
    def paid(self) -> int:
        return sum(ln.paid for ln in self.lines)

    @property
    def patient_resp(self) -> int:
        return sum(ln.patient_share for ln in self.lines)


TEMPLATES = [
    # (weight, adult codes, child codes)
    (30, ["D0120", "D1110"], ["D0120", "D1120", "D1206"]),
    (12, ["D0120", "D1110", "D0274"], ["D0120", "D1120", "D0274"]),
    (8, ["D0150", "D0210", "D1110"], ["D0150", "D1120", "D1206"]),
    (14, ["D2391"], ["D2391"]),
    (6, ["D2391", "D2391"], ["D2391"]),
    (5, ["D2330"], ["D2330"]),
    (4, ["D2140"], ["D2140"]),
    (5, ["D2950", "D2740"], None),
    (3, ["D2750"], None),
    (3, ["D3330"], None),
    (5, ["D4341", "D4341"], None),
    (2, ["D4342"], None),
    (6, ["D4910"], None),
    (4, ["D7140"], ["D7140"]),
    (2, ["D7210"], None),
    (1, ["D6010"], None),
]


class Practice:
    def __init__(self, end: date):
        self.rng = random.Random(SEED)
        self.end = end
        self.dos_end = end - timedelta(days=7)
        self.dos_start = self.dos_end - timedelta(days=89)
        self.crown_month = self._crown_month()
        self.patients: list[Patient] = []
        self.claims: list[Claim] = []
        self._pcn = 0
        self._member = defaultdict(int)
        self._make_patients()

    # -- calendar --
    def _crown_month(self) -> tuple[date, date]:
        """The full calendar month inside the window nearest its middle."""
        mid = self.dos_start + (self.dos_end - self.dos_start) / 2
        months = []
        d = date(self.dos_start.year, self.dos_start.month, 1)
        while d <= self.dos_end:
            nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
            last = nxt - timedelta(days=1)
            if d >= self.dos_start and last <= self.dos_end:
                months.append((d, last))
            d = nxt
        return min(months, key=lambda m: abs((m[0] + (m[1] - m[0]) / 2 - mid).days))

    def business_days(self, start: date | None = None, end: date | None = None) -> list[date]:
        d, out = start or self.dos_start, []
        while d <= (end or self.dos_end):
            if d.weekday() < 5:
                out.append(d)
            d += timedelta(days=1)
        return out

    def pay_date(self, dos: date, lag: tuple[int, int] = (6, 16)) -> date:
        d = dos + timedelta(days=self.rng.randint(*lag))
        d += timedelta(days=(4 - d.weekday()) % 7)  # the next Friday
        return min(d, self.end)

    # -- people --
    def _make_patients(self) -> None:
        names = [(f, l_) for f in FIRST for l_ in LAST]
        self.rng.shuffle(names)
        keys = [k for k in CONTRACTED]
        weights = [PAYERS[k].share for k in keys]
        for i in range(120):
            payer = self.rng.choices(keys, weights)[0]
            self.patients.append(self._patient(i, names[i], payer))
        for i, payer in ((120, "copper"), (121, "copper")):
            self.patients.append(self._patient(i, names[i], payer, child=False))

    def _patient(self, i: int, name: tuple[str, str], payer: str, child: bool | None = None) -> Patient:
        self._member[payer] += 1
        member = f"ZZ{PAYERS[payer].code[:2]}{700000 + self._member[payer] * 37:07d}"
        p = Patient(i, name[0], name[1], payer, member,
                    self.rng.random() < 0.2 if child is None else child)
        if self.rng.random() < 0.45:
            p.deductible_met.add(self.dos_start.year)
        return p

    def patient_for(self, payer: str, *, adult: bool = False) -> Patient:
        pool = [p for p in self.patients if p.payer == payer and not (adult and p.child)]
        return self.rng.choice(pool)

    # -- claims --
    def claim(self, patient: Patient, dos: date, location: str | None = None) -> Claim:
        self._pcn += 1
        loc = location or self.rng.choice(PRACTICE["locations"])
        prov = self.rng.choice(list(PRACTICE["providers"]))
        cl = Claim(f"BSD{'EL' if loc == 'Elm Street' else 'LK'}{self._pcn:05d}", patient.payer,
                   patient, loc, prov, dos)
        cl.pay_date = self.pay_date(dos)
        cl.payer_claim = f"{PAYERS[patient.payer].code[:3]}{dos:%y%j}{self._pcn:05d}"
        self.claims.append(cl)
        return cl

    def shares(self, cl: Claim, code: str, base: int) -> list[tuple[str, str, int]]:
        """The patient's share of `base`: copay, deductible, coinsurance."""
        p = cl.patient
        if code in PREVENTIVE:
            if cl.payer == "keystone" and code in ("D0120", "D0150"):
                return [("PR", "3", min(1000, base))]
            return []
        out = []
        ded = 0
        if cl.dos.year not in p.deductible_met:
            ded = min(5000, base)
            p.deductible_met.add(cl.dos.year)
            out.append(("PR", "1", ded))
        coins = pct(base - ded, "0.50" if code in MAJOR else "0.20")
        if coins:
            out.append(("PR", "2", coins))
        return out

    def paid_line(self, cl: Claim, code: str, allowed: int, **kw) -> Line:
        billed = c(BILLED[code])
        pr = self.shares(cl, code, allowed)
        paid = allowed - sum(a for *_, a in pr)
        ln = Line(code, billed, paid, allowed, [("CO", "45", billed - allowed), *pr], **kw)
        cl.lines.append(ln)
        return ln

    def normal(self, cl: Claim, code: str) -> Line:
        if cl.payer == "copper":
            ln = self.paid_line(cl, code, c(round(BILLED[code] * 0.66)))
            ln.expected_kind, ln.expected_cents, ln.case = "unknown", None, "no_contract"
            return ln
        contract = fee(cl.payer, code)
        if cl.payer == "summit" and code in ("D2740", "D2750") and \
                self.crown_month[0] <= cl.dos <= self.crown_month[1]:
            allowed = pct(contract, "0.93")
            return self.paid_line(cl, code, allowed, expected_kind="underpaid",
                                  expected_cents=contract - allowed, case="crown_underpayment")
        return self.paid_line(cl, code, contract)


# --- building the 90 days -----------------------------------------------------------------------


def build(end: date = DEFAULT_END) -> Practice:
    pr = Practice(end)
    rng = pr.rng
    weights = [t[0] for t in TEMPLATES]

    # Ordinary days.
    for day in pr.business_days():
        for loc in PRACTICE["locations"]:
            for _ in range(rng.choice((1, 1, 2, 2, 2))):
                patient = rng.choice(pr.patients[:120])
                tmpl = rng.choices(TEMPLATES, weights)[0]
                codes = tmpl[2] if patient.child else tmpl[1]
                if codes is None:
                    patient = pr.patient_for(patient.payer, adult=True)
                    codes = tmpl[1]
                cl = pr.claim(patient, day, loc)
                for code in codes:
                    pr.normal(cl, code)

    days = pr.business_days()
    recent = pr.business_days(pr.dos_end - timedelta(days=42))
    crown_days = pr.business_days(*pr.crown_month)

    # crown_underpayment: make sure the month has enough Summit crowns to see a pattern.
    for _ in range(5):
        cl = pr.claim(pr.patient_for("summit", adult=True), rng.choice(crown_days))
        for code in rng.choice((["D2950", "D2740"], ["D2740"], ["D2750"])):
            pr.normal(cl, code)

    # leased_network: Harborline claims priced at Keystone's schedule.
    leased_days = pr.business_days(pr.dos_start + timedelta(days=35), pr.dos_end - timedelta(days=14))
    for codes in (["D0120", "D1110", "D0274"], ["D2950", "D2740"], ["D2391", "D2391"],
                  ["D3330"], ["D0150", "D0210", "D1110"]):
        cl = pr.claim(pr.patient_for("harbor", adult=True), rng.choice(leased_days))
        for code in codes:
            contract, priced = fee("harbor", code), fee("keystone", code)
            pr.paid_line(cl, code, priced, expected_kind="underpaid",
                         expected_cents=contract - priced, case="leased_network",
                         note=f"priced at {PAYERS['keystone'].name}'s fee {money(priced)}")

    # srp_attachment: scaling and root planing denied for missing perio charting.
    for payer, codes in (("summit", ["D4341", "D4341"]), ("harbor", ["D4341", "D4341"]),
                         ("harbor", ["D4342", "D4342"]), ("keystone", ["D4341"])):
        cl = pr.claim(pr.patient_for(payer, adult=True), rng.choice(recent))
        cl.status = "4"
        for code in codes:
            billed, contract = c(BILLED[code]), fee(payer, code)
            cl.lines.append(Line(code, billed, 0, None,
                                 [("CO", "45", billed - contract), ("CO", "252", contract)], ["N706"],
                                 "denied", contract, "srp_attachment"))

    # implant_auth: implants denied for no prior authorization.
    for payer in ("summit", "summit", "harbor"):
        cl = pr.claim(pr.patient_for(payer, adult=True), rng.choice(days[20:]))
        cl.status = "4"
        billed, contract = c(BILLED["D6010"]), fee(payer, "D6010")
        cl.lines.append(Line("D6010", billed, 0, None,
                             [("CO", "45", billed - contract), ("CO", "197", contract)], [],
                             "denied", contract, "implant_auth"))

    # frequency: a second prophylaxis inside the plan's period.
    for _ in range(4):
        cl = pr.claim(pr.patient_for("keystone", adult=True), rng.choice(days))
        pr.normal(cl, "D0120")
        billed, contract = c(BILLED["D1110"]), fee("keystone", "D1110")
        cl.lines.append(Line("D1110", billed, 0, contract,
                             [("CO", "45", billed - contract), ("CO", "119", contract)], [],
                             "reduced", contract, "frequency"))

    # alternate_benefit: posterior composite paid as an amalgam.
    for payer, n in (("bayview", 3), ("keystone", 1)):
        for _ in range(n):
            cl = pr.claim(pr.patient_for(payer, adult=True), rng.choice(days))
            billed, contract, amalgam = c(BILLED["D2391"]), fee(payer, "D2391"), fee(payer, "D2140")
            share = pr.shares(cl, "D2391", amalgam)
            paid = amalgam - sum(a for *_, a in share)
            cl.lines.append(Line("D2391", billed, paid, contract,
                                 [("CO", "45", billed - contract), ("CO", "169", contract - amalgam),
                                  *share], [], "reduced", contract - amalgam, "alternate_benefit",
                                 f"paid at the D2140 allowance {money(amalgam)}"))

    # short_payment: a paper EOB that pays $40.00 less than its own arithmetic.
    cl = pr.claim(pr.patient_for("bayview", adult=True), rng.choice(days[15:45]))
    ln = pr.paid_line(cl, "D3330", fee("bayview", "D3330"), expected_kind="underpaid",
                      expected_cents=4000, case="short_payment",
                      note="paid $40.00 less than allowed minus the patient's share, no reason given")
    ln.paid -= 4000

    # no_contract: two claims from a payer the practice has no agreement with.
    for codes in (["D0150", "D0210", "D1110"], ["D2391", "D2330"]):
        cl = pr.claim(pr.patients[120 + len([x for x in pr.claims if x.payer == "copper"])],
                      rng.choice(recent))
        for code in codes:
            pr.normal(cl, code)

    pr.claims.sort(key=lambda x: (x.pay_date, x.payer, x.dos, x.pcn))
    return pr


# --- writing ---------------------------------------------------------------------------------------


def _isa(ctrl: int, when: date, sender: str) -> str:
    return (f"ISA*00*{' ' * 10}*00*{' ' * 10}*ZZ*{sender:<15}*ZZ*{'BRIGHTSMILE':<15}"
            f"*{when:%y%m%d}*0800*^*00501*{ctrl:09d}*0*P*:~")


def _cas(group: str, adjs: list[tuple[str, str, int]]) -> str:
    parts = ["CAS", group]
    for _, reason, amount in adjs:
        parts += [reason, money(amount), ""]
    while parts[-1] == "":
        parts.pop()
    return "*".join(parts)


def write_835(payer: Payer, pay_date: date, claims: list[Claim], ctrl: int) -> str:
    total = sum(cl.paid for cl in claims)
    trace = f"{payer.code}{pay_date:%Y%m%d}{ctrl:03d}"
    method = ("I", "ACH") if total else ("H", "NON")
    body = [
        f"ST*835*{ctrl:04d}",
        f"BPR*{method[0]}*{money(total)}*C*{method[1]}*CCP*01*999999999*DA*000111222*1999999901"
        f"**01*999999998*DA*000333444*{pay_date:%Y%m%d}",
        f"TRN*1*{trace}*1999999901",
        f"DTM*405*{pay_date:%Y%m%d}",
        f"N1*PR*{payer.name.upper()}",
        f"REF*2U*{payer.code}",
        f"N1*PE*{PRACTICE['name'].upper()}*XX*{PRACTICE['npi']}",
        f"REF*TJ*{PRACTICE['tax_id'].replace('-', '')}",
        "LX*1",
    ]
    for cl in claims:
        body += [
            f"CLP*{cl.pcn}*{cl.status}*{money(cl.billed)}*{money(cl.paid)}*{money(cl.patient_resp)}"
            f"*12*{cl.payer_claim}",
            f"NM1*QC*1*{cl.patient.last.upper()}*{cl.patient.first.upper()}****MI*{cl.patient.member_id}",
            f"NM1*82*1*{cl.provider.split()[-1].upper()}*{cl.provider.split()[1].upper()}"
            f"****XX*{PRACTICE['providers'][cl.provider]}",
            f"DTM*232*{cl.dos:%Y%m%d}",
        ]
        for ln in cl.lines:
            body += [f"SVC*AD:{ln.code}*{money(ln.billed)}*{money(ln.paid)}**1",
                     f"DTM*472*{cl.dos:%Y%m%d}"]
            for group in ("CO", "PR", "OA", "PI"):
                adjs = [a for a in ln.adjustments if a[0] == group]
                if adjs:
                    body.append(_cas(group, adjs))
            if ln.allowed is not None:
                body.append(f"AMT*B6*{money(ln.allowed)}")
            body += [f"LQ*HE*{r}" for r in ln.remarks]
    body.append(f"SE*{len(body) + 1}*{ctrl:04d}")
    segs = [_isa(ctrl, pay_date, payer.code),
            f"GS*HP*{payer.code}*BRIGHTSMILE*{pay_date:%Y%m%d}*0800*{ctrl}*X*005010X221A1",
            *body, f"GE*1*{ctrl}", f"IEA*1*{ctrl:09d}"]
    return "\n".join(s if s.endswith("~") else s + "~" for s in segs) + "\n"


REMIT_COLUMNS = ["Payer", "Payer ID", "Claim", "Account", "Patient", "Member ID", "DOS", "Code",
                 "Units", "Billed", "Allowed", "Paid", "Patient Resp", "Adjustments", "Remarks",
                 "Status", "Remit Date", "Check", "Location", "Provider"]


def write_remit_csv(payer: Payer, claims: list[Claim]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(REMIT_COLUMNS)
    checks = {d: f"{700100 + i}" for i, d in enumerate(sorted({cl.pay_date for cl in claims}))}
    for cl in claims:
        for ln in cl.lines:
            w.writerow([
                payer.name, payer.code, cl.payer_claim, cl.pcn,
                f"{cl.patient.first} {cl.patient.last}", cl.patient.member_id,
                f"{cl.dos:%m/%d/%Y}", ln.code, "1", money(ln.billed),
                money(ln.allowed) if ln.allowed is not None else "", money(ln.paid),
                money(ln.patient_share),
                "; ".join(f"{g}-{r}:{money(a)}" for g, r, a in ln.adjustments),
                " ".join(ln.remarks), "denied" if cl.status == "4" else "paid",
                cl.pay_date.isoformat(), checks[cl.pay_date], cl.location, cl.provider,
            ])
    return buf.getvalue()


def write_fee_csv(payer: str) -> str:
    return "Code,Fee\n" + "".join(f"{code},{money(fee(payer, code))}\n" for code in FEES)


CASES = {
    "crown_underpayment": "Summit Crest allowed crowns 7% below the contracted fee for one month.",
    "leased_network": "Harborline priced these claims at Keystone's (leased network) fee schedule.",
    "srp_attachment": "SRP denied CO-252 with remark N706: periodontal charting was not attached.",
    "implant_auth": "Implant denied CO-197: no prior authorization on file.",
    "frequency": "Prophylaxis reduced CO-119: the plan's frequency limit was reached.",
    "alternate_benefit": "Posterior composite (D2391) paid at the amalgam (D2140) allowance, CO-169.",
    "short_payment": "Paper EOB paid less than allowed minus the patient's share, with no adjustment.",
    "no_contract": "Copperleaf Health Plans: no contract or fee schedule on file.",
}


#: Each payer's own clinical policy, as a practice would copy it from the payer's provider manual.
#: Invented wording for invented payers. `case` ties a policy to the planted problem it
#: answers; it is written for every payer in that case. Crowns have no planted denial: the
#: policy is there for "Before you send" and the X-ray check.
POLICIES = (
    {"key": "srp", "case": "srp_attachment", "number": "CP-112", "codes": ["D4341", "D4342"],
     "title": "Periodontal scaling and root planing",
     "excerpt": "Scaling and root planing is a covered benefit when periodontal charting taken within "
                "the last six months shows pocket depths of 5 mm or greater on the teeth treated and "
                "radiographs show bone loss. Charting must accompany the claim.",
     "criteria": ["Full-mouth periodontal charting taken within the last 6 months, attached",
                  "Pocket depths of 5 mm or more on each tooth treated",
                  "Radiographs showing bone loss in the quadrant"]},
    {"key": "implant", "case": "implant_auth", "number": "CP-301", "codes": ["D6010"],
     "title": "Endosteal implants",
     "excerpt": "Implants require prior authorization. The request must include a panoramic image, "
                "the date the tooth was lost, and the reason a fixed or removable prosthesis is not "
                "appropriate.",
     "criteria": ["Prior authorization number on the claim",
                  "Panoramic radiograph showing the site",
                  "Date the tooth was extracted or lost",
                  "Narrative on why a bridge or partial denture is not appropriate"]},
    {"key": "prophy", "case": "frequency", "number": "CP-020", "codes": ["D1110"],
     "title": "Adult prophylaxis frequency",
     "excerpt": "Two prophylaxis visits are covered per benefit year. A third is covered when the "
                "member has a documented medical condition that increases periodontal risk.",
     "criteria": ["Dates of the prior prophylaxis visits this benefit year",
                  "Documented condition that raises periodontal risk, when a third visit is billed"]},
    {"key": "composite", "case": "alternate_benefit", "number": "CP-145",
     "codes": ["D2391", "D2392", "D2393", "D2394"], "title": "Posterior composite restorations",
     "excerpt": "Posterior composite restorations are reimbursed at the amalgam allowance unless the "
                "tooth has a documented reason amalgam is contraindicated.",
     "criteria": ["Tooth and surfaces restored",
                  ("Documented reason amalgam is contraindicated (allergy, fracture risk, or a "
                   "bonded restoration needed)")]},
    {"key": "crowns", "case": "", "payers": ["summit", "harbor"], "number": "CP-204",
     "codes": ["D2740", "D2750"], "title": "Crowns",
     "excerpt": "Crowns are a covered benefit when the tooth cannot be restored with a direct "
                "restoration because decay or fracture involves more than half of the tooth "
                "structure. A pre-operative radiograph taken within 12 months is required.",
     "criteria": ["Pre-operative radiograph of the tooth, taken within 12 months",
                  "More than half of the tooth structure lost to decay or fracture",
                  "Narrative stating why a direct restoration will not do"]},
)

#: Committed sample images (services/recover_images.py) and what the X-ray check should say.
#: `claim` names the planted case whose first claim the image is checked against.
IMAGES = (
    {"file": "bw_19.jpg", "claim": "crown_underpayment", "code": "D2740", "tooth": "19",
     "kind": "radiograph", "expect": "ready", "check": "",
     "story": "A clean bitewing, exported from the imaging software and dated before treatment."},
    {"file": "bw_19_copy.jpg", "claim": "srp_attachment", "code": "D4341", "tooth": "UR",
     "kind": "radiograph", "expect": "risk", "check": "reused",
     "story": "The same bitewing sent again with another patient's SRP claim. Check bw_19.jpg first."},
    {"file": "pa_14_edited.jpg", "claim": "implant_auth", "code": "D6010", "tooth": "14",
     "kind": "radiograph", "expect": "risk", "check": "edited",
     "story": "A periapical saved by Photoshop after it was taken."},
    {"file": "fmx_2024.jpg", "claim": "srp_attachment", "code": "D4341", "tooth": "UR",
     "kind": "radiograph", "expect": "fix", "check": "too_old",
     "story": "A full-mouth series from March 2024, more than 12 months before treatment."},
    {"file": "pano_screenshot.png", "claim": "implant_auth", "code": "D6010", "tooth": "14",
     "kind": "radiograph", "expect": "fix", "check": "too_small",
     "story": "A 380 x 260 screenshot of a panoramic image instead of the export."},
    {"file": "intraoral_photo.jpg", "claim": "crown_underpayment", "code": "D2740", "tooth": "19",
     "kind": "radiograph", "expect": "fix", "check": "not_a_radiograph",
     "story": "An intraoral colour photo attached where the radiograph should be."},
)
IMAGE_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "recover-images"


def write_policies(case_payers: dict[str, list[str]], end: date) -> list[dict]:
    """Each policy for each payer it applies to. One is a year and more past its last check,
    so the demo shows "check again"."""
    out = []
    for pol in POLICIES:
        keys = pol.get("payers") or [k for k, p in PAYERS.items() if p.name in case_payers.get(pol["case"], [])]
        for key in keys:
            stale = pol["key"] == "srp" and key == "harbor"
            out.append({
                "payer": PAYERS[key].name,
                "payer_key": key,
                "title": pol["title"],
                "reference": f"{PAYERS[key].code[:3]}-{pol['number']}",
                "codes": pol["codes"],
                "criteria": pol["criteria"],
                "excerpt": pol["excerpt"],
                "source_url": "",
                "effective_from": date(end.year - (1 if stale else 0), 1, 1).isoformat(),
                "reviewed_on": (end - timedelta(days=420 if stale else 60)).isoformat(),
                "answers": pol["case"],
            })
    return out


def generate(out: Path = OUT, end: date = DEFAULT_END) -> dict:
    pr = build(end)
    out.mkdir(parents=True, exist_ok=True)
    for old in list(out.glob("*.835")) + list(out.glob("*.csv")):
        old.unlink()

    files: list[dict] = []
    ctrl = 0
    for key, payer in PAYERS.items():
        mine = [cl for cl in pr.claims if cl.payer == key]
        if payer.channel == "paper":
            name = f"remit_{key}_paper_eobs.csv"
            for cl in mine:
                cl.file = name
            (out / name).write_text(write_remit_csv(payer, mine))
            files.append({"file": name, "kind": "remit_csv", "payer": payer.name,
                          "claims": len(mine), "paid_cents": sum(cl.paid for cl in mine)})
            continue
        by_week: dict[date, list[Claim]] = defaultdict(list)
        for cl in mine:
            by_week[cl.pay_date].append(cl)
        for when in sorted(by_week):
            ctrl += 1
            name = f"{key}_{when:%Y-%m-%d}.835"
            for cl in by_week[when]:
                cl.file = name
            (out / name).write_text(write_835(payer, when, by_week[when], ctrl))
            files.append({"file": name, "kind": "x835", "payer": payer.name,
                          "claims": len(by_week[when]),
                          "paid_cents": sum(cl.paid for cl in by_week[when])})

    contract_from = date(pr.dos_start.year, 1, 1)
    contract_to = date(end.year, 12, 31)
    payers = []
    for key, payer in PAYERS.items():
        entry = {"key": key, "name": payer.name, "payer_code": payer.code,
                 "remittances": "paper EOBs keyed into a spreadsheet" if payer.channel == "paper"
                 else "X12 835", "appeal_window_days": payer.appeal_window_days,
                 "channels": list(payer.channels), "contract": None}
        if payer.contract:
            fname = f"fees_{key}.csv"
            (out / fname).write_text(write_fee_csv(key))
            entry["contract"] = {"name": payer.contract, "network": payer.network,
                                 "effective_from": contract_from.isoformat(),
                                 "effective_to": contract_to.isoformat(), "fee_schedule": fname}
        payers.append(entry)

    planted: dict[str, list[dict]] = defaultdict(list)
    kinds: dict[str, int] = defaultdict(int)
    for cl in pr.claims:
        for i, ln in enumerate(cl.lines, start=1):
            kinds[ln.expected_kind] += 1
            if ln.case:
                planted[ln.case].append({
                    "file": cl.file, "patient_control": cl.pcn, "payer_claim": cl.payer_claim,
                    "line": i, "code": ln.code, "service_date": cl.dos.isoformat(),
                    "paid_date": cl.pay_date.isoformat(), "billed_cents": ln.billed,
                    "allowed_cents": ln.allowed, "paid_cents": ln.paid,
                    "adjustments": [f"{g}-{r}:{money(a)}" for g, r, a in ln.adjustments],
                    "remarks": ln.remarks, "expected_kind": ln.expected_kind,
                    "expected_cents": ln.expected_cents, **({"note": ln.note} if ln.note else {}),
                })

    cases = []
    for key, desc in CASES.items():
        rows = planted.get(key, [])
        payer_names = sorted({PAYERS[cl.payer].name for cl in pr.claims
                              for ln in cl.lines if ln.case == key})
        amounts = [r["expected_cents"] for r in rows]
        cases.append({
            "case": key, "description": desc, "payers": payer_names,
            "expected_kind": rows[0]["expected_kind"] if rows else "",
            "lines": len(rows), "claims": len({r["patient_control"] for r in rows}),
            "expected_cents": None if any(a is None for a in amounts) else sum(amounts),
            "items": rows,
        })

    def total(kind: str) -> int:
        return sum(cs["expected_cents"] or 0 for cs in cases if cs["expected_kind"] == kind)

    lines = [ln for cl in pr.claims for ln in cl.lines]
    manifest = {
        "about": "Synthetic. Every person, payer, member id, NPI and tax id is fictional.",
        "generator": "services/recover_sample.py",
        "seed": SEED,
        "end": end.isoformat(),
        "practice": PRACTICE,
        "service_dates": {"from": pr.dos_start.isoformat(), "to": pr.dos_end.isoformat()},
        "crown_month": {"from": pr.crown_month[0].isoformat(), "to": pr.crown_month[1].isoformat()},
        "payers": payers,
        "files": files,
        "totals": {
            "claims": len(pr.claims), "lines": len(lines),
            "billed_cents": sum(ln.billed for ln in lines),
            "paid_cents": sum(ln.paid for ln in lines),
            "lines_by_expected_kind": dict(sorted(kinds.items())),
        },
        "expected_findings": {
            "underpaid_cents": total("underpaid"), "denied_cents": total("denied"),
            "reduced_cents": total("reduced"),
            "recoverable_cents": total("underpaid") + total("denied") + total("reduced"),
            "unknown_lines": kinds["unknown"],
            "note": "Matches the leak audit's underpaid/denied/reduced totals at the default "
                    "tolerance ($1.00), with the contracts and fee schedules in this folder loaded.",
        },
        "cases": cases,
    }
    case_payers = {cs["case"]: cs["payers"] for cs in cases}
    policies = write_policies(case_payers, end)
    (out / "policies.json").write_text(json.dumps(policies, indent=2) + "\n")
    manifest["policies"] = {"file": "policies.json", "count": len(policies),
                            "stale": [f"{p['payer']}: {p['title']}" for p in policies
                                      if (end - date.fromisoformat(p["reviewed_on"])).days > 365]}

    first = {cs["case"]: cs["items"][0] for cs in cases if cs["items"]}
    (out / "images").mkdir(exist_ok=True)
    images = []
    for img in IMAGES:
        src = IMAGE_DIR / img["file"]
        if src.is_file():
            (out / "images" / img["file"]).write_bytes(src.read_bytes())
        claim = first[img["claim"]]
        # The claim's own payer: its remittance file is named after the payer's key.
        payer = PAYERS[claim["file"].split("_")[0]]
        images.append({**{k: v for k, v in img.items() if k != "claim"},
                       "claim_ref": claim["patient_control"], "service_date": claim["service_date"],
                       "payer": payer.name})
    manifest["images"] = images
    (out / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return manifest


def ready(out: Path = OUT, end: date = DEFAULT_END) -> Path:
    """A folder holding the whole sample: `out` when it is complete, else written there, else
    (a read-only mount, as on a deployment) written to a temporary folder. Same bytes either way."""
    def complete(d: Path) -> bool:
        return (d / "manifest.json").is_file() and (d / "policies.json").is_file() and (
            not IMAGE_DIR.is_dir() or (d / "images").is_dir())

    if complete(out):
        return out
    for d in (out, Path(tempfile.gettempdir()) / f"recover-sample-{end:%Y%m%d}"):
        if complete(d):
            return d
        try:
            generate(d, end)
            return d
        except OSError:
            continue
    raise OSError(f"Could not write the Dental AI sample to {out} or a temporary folder.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", type=Path, default=OUT)
    ap.add_argument("--end", type=date.fromisoformat, default=DEFAULT_END,
                    help="the last payment date (a Friday); service dates are the 90 days before")
    args = ap.parse_args()
    m = generate(args.out, args.end)
    t, e = m["totals"], m["expected_findings"]
    print(f"Wrote {len(m['files'])} remittance files and {sum(1 for p in m['payers'] if p['contract'])} "
          f"fee schedules to {args.out}")
    print(f"  {t['claims']} claims, {t['lines']} lines, billed ${t['billed_cents'] / 100:,.2f}, "
          f"paid ${t['paid_cents'] / 100:,.2f}")
    for cs in m["cases"]:
        amt = "—" if cs["expected_cents"] is None else f"${cs['expected_cents'] / 100:,.2f}"
        print(f"  {cs['case']:<20} {cs['expected_kind']:<9} {cs['lines']:>3} lines  {amt:>11}")
    print(f"  {m['policies']['count']} payer policies, {len(m['images'])} sample images for the X-ray check")
    print(f"  recoverable ${e['recoverable_cents'] / 100:,.2f}  (underpaid ${e['underpaid_cents'] / 100:,.2f}, "
          f"denied ${e['denied_cents'] / 100:,.2f}, reduced ${e['reduced_cents'] / 100:,.2f})")


if __name__ == "__main__":
    main()
