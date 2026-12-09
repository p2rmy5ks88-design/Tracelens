# SPDX-License-Identifier: GPL-3.0-or-later
"""GPS location."""
from ..core.models import Finding, Status, Strength
from .base import register, no_data


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


@register
class GpsCheck:
    id = "gps"
    title = "Location (GPS)"
    applies_to = None

    def run(self, ctx):
        m = ctx.meta
        lat = _num(m.get("Composite:GPSLatitude"))
        lon = _num(m.get("Composite:GPSLongitude"))
        if lat is None or lon is None:
            lat, lon = _num(m.get("GPS:GPSLatitude")), _num(m.get("GPS:GPSLongitude"))
            if lat is not None and str(m.get("GPS:GPSLatitudeRef", default="N")).upper().startswith("S"):
                lat = -lat
            if lon is not None and str(m.get("GPS:GPSLongitudeRef", default="E")).upper().startswith("W"):
                lon = -lon
        if lat is None or lon is None:
            return [no_data(self, "No GPS location is recorded in the file.", "No location data")]
        ev = {"lat": lat, "lon": lon, "alt": _num(m.get("Composite:GPSAltitude", "GPS:GPSAltitude")),
              "direction": _num(m.get("GPS:GPSImgDirection")), "datum": m.get("GPS:GPSMapDatum"),
              "osm_url": f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}#map=16/{lat:.6f}/{lon:.6f}"}
        if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
            return [Finding(self.id, "Implausible GPS coordinates", Status.SUSPICIOUS, Strength.MODERATE,
                            f"Coordinates {lat}, {lon} are out of range or exactly 0,0.",
                            "0,0 or out-of-range values usually come from a failed fix or edited data.", ev)]
        return [Finding(self.id, "Location recorded", Status.CONSISTENT, Strength.MODERATE,
                        f"Location recorded: {lat:.6f}, {lon:.6f}"
                        + (f", altitude {ev['alt']:.0f} m" if ev["alt"] is not None else "") + ".",
                        "GPS tags can be added or edited after capture; compare with the GPS time finding.",
                        ev)]
