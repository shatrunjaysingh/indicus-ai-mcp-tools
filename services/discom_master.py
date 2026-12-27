"""The consumer master: who each consumer is and the address on record.

What a utility's billing system holds for putting its customers on a map:
consumer number, name, the address as the meter reader wrote it, the pincode,
the distribution transformer (DT) and feeder that supply the premises, and —
where the reader's handheld recorded one — the GPS taken at the meter.

Odisha, in the style of Tata Power's four Odisha utilities: Bhubaneswar,
Cuttack and rural Khordha (central), Berhampur and rural Ganjam (southern).
The localities, towns, districts and pincodes are real; the people are not.
Addresses are written the way they are on real bills: "At-…, Po-…, Ps-…,
Dist-…" in villages, plot and quarter numbers and landmarks in towns,
spellings that vary (Sahid/Saheed Nagar, BBSR, Brahmapur, Khurda).

Each locality is fed by two DTs about a kilometre apart (TRANSFORMERS, with
their positions as the utility's GIS holds them), and the meter readers'
handhelds recorded GPS at most meters (~60%), within a couple of hundred
metres of the DT that feeds them.

Some records are wrong on purpose, as some always are:
  wrong_pincode   the pincode of another district
  moved           an address in another town, still on this locality's DT
                  (the reader's GPS, where there is one, is in that town)
  vague           "same as above", a landmark alone, no pincode
  wrong_dt        indexed to one DT, but the reader's GPS is beside the other
                  one: the consumer index is wrong
`planted` says which, so a demo can show they were caught.

Deterministic: the same seed gives the same consumers every time.
"""

from __future__ import annotations

import random
from dataclasses import asdict, dataclass

SEED = 20261228
PER_LOCALITY = 25


@dataclass(frozen=True)
class Locality:
    division: str
    name: str
    spellings: tuple[str, ...]
    town: str
    town_spellings: tuple[str, ...]
    district: str
    district_spellings: tuple[str, ...]
    pincode: str
    code: str
    rural: bool = False
    #: The locality's middle, where known: readers' GPS falls around it.
    lat: float | None = None
    lng: float | None = None


L = Locality
BBSR = ("Bhubaneswar", "BBSR", "Bhubaneshwar")
CTC = ("Cuttack", "CTC", "Katak")
BAM = ("Berhampur", "Brahmapur", "Berhampur (Gm)")
KHD = ("Khordha", "Khurda", "Khorda")
GJM = ("Ganjam",)

LOCALITIES: tuple[Locality, ...] = (
    L("Bhubaneswar", "Saheed Nagar", ("Saheed Nagar", "Sahid Nagar", "Shahid Nagar", "Saheednagar"), "Bhubaneswar", BBSR, "Khordha", KHD, "751007", "SN", lat=20.2887, lng=85.8488),
    L("Bhubaneswar", "Nayapalli", ("Nayapalli", "Nayapali", "Naya Palli"), "Bhubaneswar", BBSR, "Khordha", KHD, "751012", "NP", lat=20.2832, lng=85.8187),
    L("Bhubaneswar", "Old Town", ("Old Town", "Oldtown", "Puruna Sahar"), "Bhubaneswar", BBSR, "Khordha", KHD, "751002", "OT", lat=20.2383, lng=85.8317),
    L("Bhubaneswar", "Patia", ("Patia", "Patiya"), "Bhubaneswar", BBSR, "Khordha", KHD, "751024", "PT", lat=20.3605, lng=85.8248),
    L("Bhubaneswar", "Chandrasekharpur", ("Chandrasekharpur", "Chandrashekharpur", "CS Pur"), "Bhubaneswar", BBSR, "Khordha", KHD, "751016", "CS", lat=20.3260, lng=85.8180),
    L("Bhubaneswar", "Jaydev Vihar", ("Jaydev Vihar", "Jayadev Vihar", "Jaydev Bihar"), "Bhubaneswar", BBSR, "Khordha", KHD, "751013", "JV", lat=20.2970, lng=85.8180),
    L("Bhubaneswar", "Rasulgarh", ("Rasulgarh", "Rasulgad"), "Bhubaneswar", BBSR, "Khordha", KHD, "751010", "RG", lat=20.2930, lng=85.8620),
    L("Cuttack", "Badambadi", ("Badambadi", "Badam Badi", "Badambari"), "Cuttack", CTC, "Cuttack", CTC, "753012", "BB", lat=20.4584, lng=85.8768),
    L("Cuttack", "Tulsipur", ("Tulsipur", "Tulasipur"), "Cuttack", CTC, "Cuttack", CTC, "753008", "TP", lat=20.4867, lng=85.8616),
    L("Cuttack", "Buxi Bazar", ("Buxi Bazar", "Bakshi Bazar", "Buxibazar"), "Cuttack", CTC, "Cuttack", CTC, "753001", "BX", lat=20.4700, lng=85.8790),
    L("Khordha Rural", "Jatni", ("Jatni", "Jatani"), "Jatni", ("Jatni", "Jatani"), "Khordha", KHD, "752050", "JT", rural=True, lat=20.1593, lng=85.7101),
    L("Khordha Rural", "Pipili", ("Pipili", "Pipli"), "Pipili", ("Pipili", "Pipli"), "Puri", ("Puri",), "752104", "PP", rural=True, lat=20.1150, lng=85.8310),
    L("Khordha Rural", "Balugaon", ("Balugaon", "Balugan"), "Balugaon", ("Balugaon",), "Khordha", KHD, "752030", "BG", rural=True, lat=19.7370, lng=85.2120),
    L("Berhampur", "Gandhi Nagar", ("Gandhi Nagar", "Gandhinagar", "Gandhi Ngr"), "Berhampur", BAM, "Ganjam", GJM, "760001", "GN", lat=19.3080, lng=84.7887),
    L("Berhampur", "Big Bazar", ("Big Bazar", "Bada Bazar", "Bada Bazaar"), "Berhampur", BAM, "Ganjam", GJM, "760002", "BZ", lat=19.3160, lng=84.7783),
    L("Berhampur", "Gosaninuagaon", ("Gosaninuagaon", "Gosani Nuagaon", "Gosaninuagam"), "Berhampur", BAM, "Ganjam", GJM, "760003", "GO", lat=19.3240, lng=84.8010),
    L("Ganjam Rural", "Hinjilicut", ("Hinjilicut", "Hinjili", "Hinjilikatu"), "Hinjilicut", ("Hinjilicut", "Hinjili"), "Ganjam", GJM, "761102", "HJ", rural=True, lat=19.4857, lng=84.7443),
    L("Ganjam Rural", "Gopalpur", ("Gopalpur", "Gopalpur-on-Sea"), "Gopalpur", ("Gopalpur",), "Ganjam", GJM, "761002", "GP", rural=True, lat=19.2599, lng=84.9052),
    L("Ganjam Rural", "Chhatrapur", ("Chhatrapur", "Chatrapur"), "Chhatrapur", ("Chhatrapur", "Chatrapur"), "Ganjam", GJM, "761020", "CP", rural=True, lat=19.3560, lng=84.9840),
    L("Ganjam Rural", "Aska", ("Aska", "Asika"), "Aska", ("Aska", "Asika"), "Ganjam", GJM, "761110", "AS", rural=True, lat=19.6060, lng=84.6600),
)

DIVISIONS = tuple(dict.fromkeys(loc.division for loc in LOCALITIES))

FIRST = ("Sasmita", "Rajesh", "Pravat", "Mamata", "Bijay", "Sunita", "Ashok", "Lipsa", "Debasis", "Kalpana",
         "Gopinath", "Swati", "Manoj", "Anita", "Prasanna", "Rinki", "Sanjay", "Jyotirmayee", "Hemant", "Laxmi",
         "Bhagaban", "Kuni", "Trinath", "Saroj", "Pramila", "Ramakanta", "Santosh", "Sujata", "Niranjan", "Itishree",
         "Subrat", "Banita", "Dillip", "Smruti", "Akshaya", "Pinky", "Rabindra", "Nibedita", "Chittaranjan", "Sabita")
LAST = ("Pradhan", "Sahu", "Das", "Behera", "Nayak", "Mohanty", "Panda", "Swain", "Jena", "Rout", "Mishra",
        "Barik", "Samal", "Dash", "Sethi", "Parida", "Biswal", "Lenka", "Patnaik", "Panigrahi", "Gouda", "Sahoo",
        "Mallick", "Tripathy", "Satpathy", "Senapati", "Muduli", "Bhoi", "Reddy", "Padhy")
LANDMARKS = ("near Jagannath temple", "behind Govt. High School", "opp. SBI", "near water tank", "beside Durga mandap",
             "near Hanuman mandir", "behind panchayat office", "near bus stand", "opp. post office", "near Shiv mandir",
             "behind Anganwadi centre", "near weekly haat", "beside the pond", "near Maa Tarini temple")
URBAN = (
    "Plot No-{n}, {loc}, {lm}, {town}",
    "Qr No {q}, {loc}, {town}",
    "HIG-{n}, {loc}, {lm}, {dist}",
    "At-{loc}, Po-{loc}, {town}",
    "{n}/{m}, {loc} Lane {lane}, {lm}, {town}",
    "{loc}, Ward No {w}, {town}",
)
RURAL = (
    "At-{loc}, Po-{loc}, Ps-{loc}, Dist-{dist}",
    "At/Po-{loc}, Via-{town}, Dist-{dist}",
    "{loc}, {lm}, Dist-{dist}",
    "At-{sahi} Sahi, Po-{loc}, Dist-{dist}",
)
SAHIS = ("Bada", "Harijan", "Brahmin", "Gouda", "Bauri", "Teli", "Kumbhar", "Mali")
VAGUE = ("same as above", "near the old well, behind the school", "C/o local shop", "village road, near temple")


@dataclass(frozen=True)
class Consumer:
    consumer_no: str
    name: str
    address: str
    pincode: str
    division: str
    subdivision: str
    feeder: str
    dt: str
    category: str
    #: The meter reader's GPS at the meter, when the handheld recorded it.
    reader_lat: float | None
    reader_lng: float | None
    #: Wrong on purpose, for a demo: wrong_pincode | moved | vague | wrong_dt | "".
    planted: str


@dataclass(frozen=True)
class Transformer:
    dt: str
    feeder: str
    division: str
    locality: str
    lat: float
    lng: float
    capacity_kva: int


#: Share of meters whose reading handheld recorded GPS.
GPS_SHARE = 0.6
#: Share of consumers indexed to the wrong one of their locality's two DTs.
WRONG_DT_SHARE = 0.05
#: Where a locality's two DTs sit from its middle (degrees): about 1.2 km apart.
DT_OFFSETS = ((0.0040, -0.0030), (-0.0035, 0.0035))
#: How far a meter is from the DT feeding it, at most (degrees, ~200 m).
SPREAD = 0.0018


def _transformers() -> tuple[Transformer, ...]:
    out = []
    for li, loc in enumerate(LOCALITIES):
        for k, (dlat, dlng) in enumerate(DT_OFFSETS, start=1):
            out.append(Transformer(
                dt=f"DT-{loc.code}-{k:02d}", feeder=f"F-{li + 11:02d}-{loc.code}", division=loc.division,
                locality=loc.name, lat=round(loc.lat + dlat, 6), lng=round(loc.lng + dlng, 6),
                capacity_kva=(100, 160, 250)[(li + k) % 3] if not loc.rural else (25, 63, 100)[(li + k) % 3],
            ))
    return tuple(out)


TRANSFORMERS: tuple[Transformer, ...] = _transformers()
#: Localities that had a centre before the rest were mapped; the draws they
#: made are kept so no consumer's number or address changed when the rest were.
_FIRST_MAPPED = {"SN", "NP", "OT", "PT", "BB", "TP", "JT", "GN", "BZ", "HJ", "GP"}
_DT_AT = {t.dt: t for t in TRANSFORMERS}


def _near(g: random.Random, lat: float, lng: float) -> tuple[float, float]:
    return round(lat + g.uniform(-SPREAD, SPREAD), 6), round(lng + g.uniform(-SPREAD, SPREAD), 6)


def _address(rnd: random.Random, loc: Locality) -> str:
    pick = rnd.choice
    template = pick(RURAL if loc.rural else URBAN)
    return template.format(
        n=rnd.randint(1, 480), m=rnd.randint(1, 60), q=f"{pick('ABCDE')}{rnd.randint(1, 6)}/{rnd.randint(1, 90)}",
        lane=rnd.randint(1, 9), w=rnd.randint(1, 40), loc=pick(loc.spellings), town=pick(loc.town_spellings),
        dist=pick(loc.district_spellings), lm=pick(LANDMARKS), sahi=pick(SAHIS),
    )


def _build() -> tuple[Consumer, ...]:
    rnd = random.Random(SEED)
    out: list[Consumer] = []
    for li, loc in enumerate(LOCALITIES):
        dts = [f"DT-{loc.code}-{k:02d}" for k in (1, 2)]
        feeder = f"F-{li + 11:02d}-{loc.code}"
        for k in range(PER_LOCALITY):
            number = f"5{li + 11:02d}{k + 1:04d}{rnd.randint(10, 99)}"
            name = f"{rnd.choice(FIRST)} {rnd.choice(LAST)}"
            address, pincode, planted = _address(rnd, loc), loc.pincode, ""
            roll = rnd.random()
            if roll < 0.04:
                other = rnd.choice([o for o in LOCALITIES if o.district != loc.district])
                pincode, planted = other.pincode, "wrong_pincode"
            elif roll < 0.07:
                other = rnd.choice([o for o in LOCALITIES if o.town != loc.town])
                address, pincode, planted = _address(rnd, other), other.pincode, "moved"
            elif roll < 0.10:
                address, planted = rnd.choice(VAGUE), "vague"
                pincode = "" if rnd.random() < 0.5 else pincode
            # The original draws stay, so every consumer keeps their number and
            # address; where the reader's GPS falls comes from its own stream.
            if loc.code in _FIRST_MAPPED and not planted and rnd.random() < 0.15:
                rnd.uniform(-0.003, 0.003), rnd.uniform(-0.003, 0.003)
            dt = dts[k % 2]
            g = random.Random(f"{SEED}-{number}")
            if not planted and g.random() < WRONG_DT_SHARE:
                planted = "wrong_dt"
            lat = lng = None
            if g.random() < GPS_SHARE:
                if planted == "wrong_dt":
                    at = _DT_AT[dts[(k + 1) % 2]]
                elif planted == "moved":
                    at = next(o for o in LOCALITIES if o.pincode == pincode)
                else:
                    at = _DT_AT[dt]
                lat, lng = _near(g, at.lat, at.lng)
            out.append(Consumer(
                consumer_no=number, name=name, address=address, pincode=pincode, division=loc.division,
                subdivision=loc.name, feeder=feeder, dt=dt,
                category=rnd.choice(("Domestic", "Domestic", "Domestic", "Domestic", "Commercial")),
                reader_lat=lat, reader_lng=lng, planted=planted,
            ))
    return tuple(out)


CONSUMERS: tuple[Consumer, ...] = _build()


def transformers(division: str | None = None) -> dict:
    rows = [t for t in TRANSFORMERS if division is None or t.division.lower() == division.lower()]
    return {"total": len(rows), "divisions": list(DIVISIONS), "transformers": [asdict(t) for t in rows]}


def page(division: str | None, offset: int, limit: int) -> dict:
    rows = [c for c in CONSUMERS if division is None or c.division.lower() == division.lower()]
    shown = rows[max(0, offset): max(0, offset) + max(1, min(limit, 500))]
    return {
        "total": len(rows),
        "offset": offset,
        "returned": len(shown),
        "divisions": list(DIVISIONS),
        "consumers": [asdict(c) for c in shown],
    }
