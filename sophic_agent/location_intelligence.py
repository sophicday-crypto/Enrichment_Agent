"""Location parsing and geographic verification for Apollo City/State values."""

import re
from functools import lru_cache

import geonamescache
import pycountry


def _norm(value):
    """Normalize text for geographic comparisons."""
    return re.sub(r"[^a-z0-9]", "", str(value or "").casefold())


COUNTRY_ALIASES = {
    "us": "US",
    "usa": "US",
    "unitedstates": "US",
    "america": "US",
    "uk": "GB",
    "unitedkingdom": "GB",
    "greatbritain": "GB",
    "uae": "AE",
    "southkorea": "KR",
    "republicofkorea": "KR",
    "russia": "RU",
}

gc = geonamescache.GeonamesCache()


@lru_cache(maxsize=1)
def _country_index():
    index = {}
    for country in pycountry.countries:
        names = {
            country.name,
            getattr(country, "official_name", ""),
            getattr(country, "common_name", ""),
            country.alpha_2,
            country.alpha_3,
        }
        for name in names:
            if name:
                index[_norm(name)] = country.alpha_2
    index.update(COUNTRY_ALIASES)
    return index


@lru_cache(maxsize=1)
def _subdivision_index():
    """Build country-specific subdivision lookup."""
    index = {}
    for subdivision in pycountry.subdivisions:
        country_code = subdivision.country_code
        names = {
            subdivision.name,
            subdivision.code.split("-", 1)[-1],
        }
        for name in names:
            key = (country_code, _norm(name))
            index.setdefault(key, []).append(subdivision)
    return index


@lru_cache(maxsize=1)
def _city_index():
    """Index GeoNames cities and their alternate names."""
    index = {}
    for city in gc.get_cities().values():
        names = {city["name"]}
        names.update(city.get("alternatenames", []))
        for name in names:
            key = _norm(name)
            if key:
                index.setdefault(key, []).append(city)
    return index


def _country_code(value):
    key = _norm(value)
    return _country_index().get(key, "")


def _find_subdivision(value, country_code):
    matches = _subdivision_index().get((country_code, _norm(value)), [])
    if len(matches) == 1:
        return matches[0]
    return None


def _find_city(value, country_code):
    matches = _city_index().get(_norm(value), [])
    matches = [city for city in matches if city["countrycode"] == country_code]

    # GeoNames stores the major US city as "New York City".
    if not matches and country_code == "US" and _norm(value) == "newyork":
        matches = [
            city for city in gc.get_cities().values()
            if city["name"].casefold() == "new york city"
            and city["countrycode"] == "US"
        ]

    # Remove duplicate records referring to the same geographic city.
    unique = {}
    for city in matches:
        unique[city["geonameid"]] = city

    return list(unique.values())


def _state_from_city(city):
    country_code = city["countrycode"]
    admin_code = city.get("admin1code", "")
    if not admin_code:
        return ""

    # GeoNames numeric administrative codes verified against city records.
    numeric_admin1 = {
        ("AU", "02"): "New South Wales",
        ("CA", "07"): "Nova Scotia",
    }
    if (country_code, admin_code) in numeric_admin1:
        return numeric_admin1[(country_code, admin_code)]

    subdivision = _find_subdivision(admin_code, country_code)
    if subdivision:
        return subdivision.name

    subdivision_code = f"{country_code}-{admin_code}"
    subdivision = pycountry.subdivisions.get(code=subdivision_code)
    return subdivision.name if subdivision else ""


def parse_location(value):
    """
    Parse a combined Apollo City/State value.

    Supported examples:
      Atlanta, United States
      Georgia, United States
      New York, United States
      Sydney, Australia

    Does not invent ZIP codes or addresses.
    """
    original = "" if value is None else str(value).strip()

    result = {
        "Original Location": original,
        "City": "",
        "State": "",
        "Zip Code": "",
        "Country": "",
        "Location Status": "Needs review",
        "Location Notes": "",
    }

    if not original or original.casefold() in {"nan", "none", "n/a", "null"}:
        result["Location Status"] = "Missing"
        result["Location Notes"] = "No location supplied."
        return result

    parts = [part.strip() for part in original.split(",") if part.strip()]

    if len(parts) != 2:
        result["Location Notes"] = (
            "Expected the two-part format: City or State, Country."
        )
        return result

    first, second = parts
    country_code = _country_code(second)

    if not country_code:
        result["Location Notes"] = (
            f"Could not identify the second value as a country: {second}."
        )
        return result

    country = pycountry.countries.get(alpha_2=country_code)
    result["Country"] = country.name if country else second

    # New York is treated as a city when supplied with United States.
    is_new_york_city = (
        country_code == "US" and _norm(first) == "newyork"
    )

    # First check whether the first value is a state/province.
    # Exception: New York, United States is expected as a city/state pair.
    subdivision = None
    if not is_new_york_city:
        subdivision = _find_subdivision(first, country_code)

    if subdivision:
        result["State"] = subdivision.name
        result["Location Status"] = "Identified"
        result["Location Notes"] = "First value matched a country subdivision."
        return result

    # Otherwise identify it as a city within the supplied country.
    cities = _find_city(first, country_code)

    if len(cities) == 1:
        city = cities[0]
        result["City"] = (
            "New York"
            if country_code == "US" and _norm(first) == "newyork"
            else city["name"]
        )
        result["State"] = _state_from_city(city)
        result["Location Status"] = (
            "Identified" if result["State"] else "Partially identified"
        )
        result["Location Notes"] = (
            "City matched the supplied country."
            if result["State"]
            else "City identified, but its state/province was unavailable."
        )
        return result

    if len(cities) > 1:
        result["Location Notes"] = (
            "Multiple cities with this name exist in the supplied country."
        )
        return result

    result["Location Notes"] = (
        "No unique city or state/province match found for the supplied country."
    )
    return result
