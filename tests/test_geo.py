from __future__ import annotations

import unittest
from unittest.mock import patch

from inky_bird_frame.errors import DataSourceError
from inky_bird_frame.geo import lookup_postal_code, normalize_postal_code, parse_zippopotam_response


class ZipParsingTests(unittest.TestCase):
    def test_parse_zip_response(self) -> None:
        location = parse_zippopotam_response(
            "12345",
            {
                "places": [
                    {
                        "place name": "Exampleville",
                        "state abbreviation": "XY",
                        "latitude": "38.25",
                        "longitude": "-77.50",
                    }
                ]
            },
        )

        self.assertEqual(location.zip_code, "12345")
        self.assertEqual(location.place_name, "Exampleville")
        self.assertEqual(location.state, "XY")
        self.assertEqual(location.latitude, 38.25)
        self.assertEqual(location.longitude, -77.50)
        self.assertEqual(location.label, "Exampleville, XY | ZIP 12345")

    def test_parse_zip_response_rejects_missing_places(self) -> None:
        with self.assertRaises(DataSourceError):
            parse_zippopotam_response("12345", {"places": []})


class NormalizePostalCodeTests(unittest.TestCase):
    def test_accepts_five_digit_us_zip(self) -> None:
        self.assertEqual(normalize_postal_code("12345"), ("us", "12345"))

    def test_accepts_canadian_postal_code_with_space(self) -> None:
        self.assertEqual(normalize_postal_code("M6E 1G7"), ("ca", "M6E 1G7"))

    def test_accepts_canadian_postal_code_without_space(self) -> None:
        self.assertEqual(normalize_postal_code("M6E1G7"), ("ca", "M6E 1G7"))

    def test_normalizes_lowercase_canadian_postal_code(self) -> None:
        self.assertEqual(normalize_postal_code("m6e 1g7"), ("ca", "M6E 1G7"))

    def test_strips_surrounding_whitespace(self) -> None:
        self.assertEqual(normalize_postal_code("  12345  "), ("us", "12345"))
        self.assertEqual(normalize_postal_code("  M6E 1G7  "), ("ca", "M6E 1G7"))

    def test_rejects_unrecognized_format(self) -> None:
        with self.assertRaises(ValueError):
            normalize_postal_code("local")

    def test_rejects_four_digit_zip(self) -> None:
        with self.assertRaises(ValueError):
            normalize_postal_code("1234")


class LookupPostalCodeTests(unittest.TestCase):
    def test_looks_up_us_zip_against_us_endpoint(self) -> None:
        response = {
            "places": [
                {
                    "place name": "Exampleville",
                    "state abbreviation": "XY",
                    "latitude": "38.25",
                    "longitude": "-77.50",
                }
            ]
        }
        with patch("inky_bird_frame.geo.get_json", return_value=response) as get_json:
            location = lookup_postal_code("12345")

        get_json.assert_called_once_with("https://api.zippopotam.us/us/12345", 10.0)
        self.assertEqual(location.zip_code, "12345")

    def test_looks_up_canadian_postal_code_by_forward_sortation_area(self) -> None:
        response = {
            "places": [
                {
                    "place name": "Toronto",
                    "state abbreviation": "ON",
                    "latitude": "43.6656",
                    "longitude": "-79.4222",
                }
            ]
        }
        with patch("inky_bird_frame.geo.get_json", return_value=response) as get_json:
            location = lookup_postal_code("M6E 1G7")

        get_json.assert_called_once_with("https://api.zippopotam.us/ca/M6E", 10.0)
        self.assertEqual(location.zip_code, "M6E 1G7")
        self.assertEqual(location.place_name, "Toronto")
        self.assertEqual(location.state, "ON")

    def test_normalizes_before_dispatching_lowercase_unspaced_canadian_code(self) -> None:
        with patch(
            "inky_bird_frame.geo.get_json",
            return_value={
                "places": [
                    {
                        "place name": "Toronto",
                        "state abbreviation": "ON",
                        "latitude": "43.6656",
                        "longitude": "-79.4222",
                    }
                ]
            },
        ) as get_json:
            lookup_postal_code("m6e1g7")

        get_json.assert_called_once_with("https://api.zippopotam.us/ca/M6E", 10.0)

    def test_rejects_invalid_postal_code_without_a_network_call(self) -> None:
        with (
            patch("inky_bird_frame.geo.get_json") as get_json,
            self.assertRaises(ValueError),
        ):
            lookup_postal_code("not-a-code")

        get_json.assert_not_called()


if __name__ == "__main__":
    unittest.main()
