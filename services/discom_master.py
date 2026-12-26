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

Some records are wrong on purpose, as some always are:
  wrong_pincode   the pincode of another district
  moved           an address in another town, still on this locality's DT
  vague           "same as above", a landmark alone, no pincode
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
    L("Bhubaneswar", "Chandrasekharpur", ("Chandrasekharpur", "Chandrashekharpur", "CS Pur"), "Bhubaneswar", BBSR, "Khordha", KHD, "751016", "CS"),
    L("Bhubaneswar", "Jaydev Vihar", ("Jaydev Vihar", "Jayadev Vihar", "Jaydev Bihar"), "Bhubaneswar", BBSR, "Khordha", KHD, "751013", "JV"),
    L("Bhubaneswar", "Rasulgarh", ("Rasulgarh", "Rasulgad"), "Bhubaneswar", BBSR, "Khordha", KHD, "751010", "RG"),
    L("Cuttack", "Badambadi", ("Badambadi", "Badam Badi", "Badambari"), "Cuttack", CTC, "Cuttack", CTC, "753012", "BB", lat=20.4584, lng=85.8768),
    L("Cuttack", "Tulsipur", ("Tulsipur", "Tulasipur"), "Cuttack", CTC, "Cuttack", CTC, "753008", "TP", lat=20.4867, lng=85.8616),
    L("Cuttack", "Buxi Bazar", ("Buxi Bazar", "Bakshi Bazar", "Buxibazar"), "Cuttack", CTC, "Cuttack", CTC, "753001", "BX"),
    L("Khordha Rural", "Jatni", ("Jatni", "Jatani"), "Jatni", ("Jatni", "Jatani"), "Khordha", KHD, "752050", "JT", rural=True, lat=20.1593, lng=85.7101),
    L("Khordha Rural", "Pipili", ("Pipili", "Pipli"), "Pipili", ("Pipili", "Pipli"), "Puri", ("Puri",), "752104", "PP", rural=True),
    L("Khordha Rural", "Balugaon", ("Balugaon", "Balugan"), "Balugaon", ("Balugaon",), "Khordha", KHD, "752030", "BG", rural=True),
    L("Berhampur", "Gandhi Nagar", ("Gandhi Nagar", "Gandhinagar", "Gandhi Ngr"), "Berhampur", BAM, "Ganjam", GJM, "760001", "GN", lat=19.3080, lng=84.7887),
    L("Berhampur", "Big Bazar", ("Big Bazar", "Bada Bazar", "Bada Bazaar"), "Berhampur", BAM, "Ganjam", GJM, "760002", "BZ", lat=19.3160, lng=84.7783),
    L("Berhampur", "Gosaninuagaon", ("Gosaninuagaon", "Gosani Nuagaon", "Gosaninuagam"), "Berhampur", BAM, "Ganjam", GJM, "760003", "GO"),
    L("Ganjam Rural", "Hinjilicut", ("Hinjilicut", "Hinjili", "Hinjilikatu"), "Hinjilicut", ("Hinjilicut", "Hinjili"), "Ganjam", GJM, "761102", "HJ", rural=True, lat=19.4857, lng=84.7443),
    L("Ganjam Rural", "Gopalpur", ("Gopalpur", "Gopalpur-on-Sea"), "Gopalpur", ("Gopalpur",), "Ganjam", GJM, "761002", "GP", rural=True, lat=19.2599, lng=84.9052),
    L("Ganjam Rural", "Chhatrapur", ("Chhatrapur", "Chatrapur"), "Chhatrapur", ("Chhatrapur", "Chatrapur"), "Ganjam", GJM, "761020", "CP", rural=True),
    L("Ganjam Rural", "Aska", ("Aska", "Asika"), "Aska", ("Aska", "Asika"), "Ganjam", GJM, "761110", "AS", rural=True),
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
    #: Wrong on purpose, for a demo: wrong_pincode | moved | vague | "".
    planted: str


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
            lat = lng = None
            if loc.lat is not None and not planted and rnd.random() < 0.15:
                lat = round(loc.lat + rnd.uniform(-0.003, 0.003), 6)
                lng = round(loc.lng + rnd.uniform(-0.003, 0.003), 6)
            out.append(Consumer(
                consumer_no=number, name=name, address=address, pincode=pincode, division=loc.division,
                subdivision=loc.name, feeder=feeder, dt=dts[k % 2],
                category=rnd.choice(("Domestic", "Domestic", "Domestic", "Domestic", "Commercial")),
                reader_lat=lat, reader_lng=lng, planted=planted,
            ))
    return tuple(out)


CONSUMERS: tuple[Consumer, ...] = _build()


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
