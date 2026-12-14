import pytest

from asli_core.domain.geo import (
    bounding_box,
    cluster_id,
    geohash_encode,
    haversine_km,
    round_coord,
)


@pytest.mark.parametrize(
    ("lat", "lng", "precision", "expected"),
    [
        (57.64911, 10.40744, 11, "u4pruydqqvj"),  # canonical geohash example
        (42.6, -5.6, 5, "ezs42"),
        (12.9716, 77.5946, 5, "tdr1v"),  # Bengaluru
        (28.6139, 77.2090, 5, "ttnfu"),  # New Delhi (cross-checked with pygeohash)
    ],
)
def test_geohash_known_values(lat: float, lng: float, precision: int, expected: str) -> None:
    assert geohash_encode(lat, lng, precision) == expected


def test_cluster_id_precision_5() -> None:
    assert len(cluster_id(19.07, 72.87)) == 5


@pytest.mark.parametrize(("lat", "lng", "p"), [(91, 0, 5), (0, 181, 5), (0, 0, 0)])
def test_geohash_rejects_bad_input(lat: float, lng: float, p: int) -> None:
    with pytest.raises(ValueError):
        geohash_encode(lat, lng, p)


def test_haversine() -> None:
    assert haversine_km(0, 0, 0, 0) == 0
    # Bengaluru -> Chennai is ~290 km great-circle
    assert 280 < haversine_km(12.9716, 77.5946, 13.0827, 80.2707) < 300


def test_round_coord() -> None:
    assert round_coord(12.93456789) == 12.935


def test_bounding_box_contains_radius() -> None:
    lo_lat, hi_lat, lo_lng, hi_lng = bounding_box(12.97, 77.59, 10)
    assert lo_lat < 12.97 < hi_lat and lo_lng < 77.59 < hi_lng
    assert haversine_km(12.97, 77.59, hi_lat, 77.59) == pytest.approx(10, rel=1e-3)
    assert haversine_km(12.97, 77.59, 12.97, hi_lng) == pytest.approx(10, rel=1e-2)
