"""Fixtures for Dalil tests: the 15 POC companies and a calendar shaped like the real one. No database."""
import datetime as dt

import pytest

from egx_mi.assistant.plan import Calendar
from egx_mi.assistant.resolve import Companies, CompanyRef

COMPANIES = [
    ("ABUK", "Abu Qir Fertilizers", "ابوقير للاسمدة والصناعات الكيماوية"),
    ("ASCM", "ASCOM for Mining", "اسيك للتعدين - اسكوم"),
    ("COMI", "Commercial International Bank", "البنك التجاري الدولي -مصر (سى اى بى )"),
    ("EAST", "Eastern Company", "الشرقية - ايسترن كومباني"),
    ("EGAL", "Egypt Aluminium", "مصر للالومنيوم"),
    ("ETEL", "Telecom Egypt", "المصرية للاتصالات"),
    ("GBCO", "GB Auto", "جى بى كوربوريشن"),
    ("HRHO", "EFG Hermes", "مجموعة اي اف جي القابضة"),
    ("ISPH", "Ibn Sina Pharma", "ابن سينا فارما"),
    ("MASR", "Madinet Masr", "مدينة مصر للاسكان والتعمير"),
    ("PHAR", "EIPICO", "المصرية الدولية للصناعات الدوائية - ايبيكو"),
    ("PHDC", "Palm Hills Developments", "بالم هيلز للتعمير"),
    ("SKPC", "Sidi Kerir Petrochemicals", "سيدى كرير للبتروكيماويات - سيدبك"),
    ("SUGR", "Delta Sugar", None),
    ("SWDY", "Elsewedy Electric", "السويدى اليكتريك"),
]


def _weekdays(a: dt.date, b: dt.date) -> list[dt.date]:
    out, d = [], a
    while d <= b:
        if d.weekday() in (6, 0, 1, 2, 3):  # EGX sessions Sun-Thu
            out.append(d)
        d += dt.timedelta(days=1)
    return out


@pytest.fixture
def companies() -> Companies:
    return Companies([CompanyRef(t, en, ar) for t, en, ar in COMPANIES])


@pytest.fixture
def calendar() -> Calendar:
    dev = _weekdays(dt.date(2021, 10, 27), dt.date(2022, 3, 16))
    unseen = _weekdays(dt.date(2022, 4, 17), dt.date(2022, 6, 22))
    after = _weekdays(dt.date(2022, 6, 23), dt.date(2022, 7, 31))
    shared = dev + unseen
    return Calendar(dates={"price": shared + after, "sentiment": shared, "analysis": shared, "newsOnly": shared},
                    study_start=dt.date(2021, 8, 1), study_end=dt.date(2022, 7, 31))
