from sophic_agent.location_intelligence import parse_location


def test_atlanta_city_and_state():
    result = parse_location("Atlanta, United States")
    assert result["City"] == "Atlanta"
    assert result["State"] == "Georgia"
    assert result["Country"] == "United States"
    assert result["Location Status"] == "Identified"


def test_georgia_is_state_not_city():
    result = parse_location("Georgia, United States")
    assert result["City"] == ""
    assert result["State"] == "Georgia"
    assert result["Country"] == "United States"
    assert result["Location Status"] == "Identified"


def test_new_york_city():
    result = parse_location("New York, United States")
    assert result["City"] == "New York"
    assert result["State"] == "New York"
    assert result["Country"] == "United States"


def test_sydney_australia():
    result = parse_location("Sydney, Australia")
    assert result["City"] == "Sydney"
    assert result["State"] == "New South Wales"
    assert result["Country"] == "Australia"


def test_sydney_canada():
    result = parse_location("Sydney, Canada")
    assert result["City"] == "Sydney"
    assert result["State"] == "Nova Scotia"
    assert result["Country"] == "Canada"


def test_unknown_city_is_not_invented():
    result = parse_location("Unknown City, Australia")
    assert result["City"] == ""
    assert result["State"] == ""
    assert result["Country"] == "Australia"
    assert result["Location Status"] == "Needs review"


def test_missing_location():
    result = parse_location("")
    assert result["Location Status"] == "Missing"
    assert result["City"] == ""
    assert result["State"] == ""
    assert result["Zip Code"] == ""


def test_unsupported_three_part_format_needs_review():
    result = parse_location("Atlanta, Georgia, United States")
    assert result["Location Status"] == "Needs review"
    assert result["City"] == ""
    assert result["State"] == ""
