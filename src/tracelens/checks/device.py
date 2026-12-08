# SPDX-License-Identifier: GPL-3.0-or-later
"""Source device identification."""
from ..core.models import Finding, Status, Strength
from .base import register, no_data

MAKER_GROUPS = ("Apple", "Canon", "Nikon", "Sony", "Samsung", "Panasonic", "FujiFilm", "Olympus",
                "Pentax", "Ricoh", "Leica", "Sigma", "Kodak", "Casio", "Minolta", "DJI", "GoPro",
                "Google", "Huawei", "Motorola", "HP", "Sanyo", "Reconyx", "Nintendo", "Microsoft",
                "Qualcomm", "Samsung", "Xiaomi", "Hasselblad", "PhaseOne", "Phase One", "JVC",
                "GE", "FLIR", "Parrot", "MakerUnknown", "Kyocera", "Minolta", "Nikon Capture", "Sanyo", "Ricoh",
                "Lytro", "Insta360")


@register
class DeviceCheck:
    id = "device"
    title = "Source device"
    applies_to = None

    def run(self, ctx):
        m = ctx.meta
        ev = {
            "make": m.get("IFD0:Make", "*:Make"),
            "model": m.get("IFD0:Model", "*:Model", "*:UniqueCameraModel"),
            "serial": m.get("*:BodySerialNumber", "*:SerialNumber", "*:InternalSerialNumber"),
            "lens": m.get("*:LensModel", "*:LensID", "*:Lens"),
            "software": m.get("IFD0:Software", "*:Software"),
            "firmware": m.get("*:FirmwareVersion", "*:Firmware"),
            "owner": m.get("*:OwnerName", "*:CameraOwnerName", "*:Artist"),
        }
        ev = {k: (str(v) if v is not None else None) for k, v in ev.items()}
        if not ev["make"] and not ev["model"]:
            return [no_data(self, "No camera or phone information in the file.", "No camera information")]
        model = ev["model"] or ""
        name = model if ev["make"] and model.lower().startswith(ev["make"].lower()) else \
            " ".join(x for x in (ev["make"], model) if x)
        out = [Finding(self.id, f"Captured with {name}", Status.CONSISTENT, Strength.MODERATE,
                       f"Captured with {name}" + (f", serial {ev['serial']}" if ev["serial"] else "") + ".",
                       "Make and model are taken from EXIF. They can be edited, so they are "
                       "cross-checked by the maker-note, compression and timestamp checks.", ev)]
        if ev["make"]:
            has_mn = any(m.has_group(g) for g in MAKER_GROUPS) or \
                any(k.startswith("ExifIFD:MakerNote") for k in m.raw) or m.has_group("MakerNotes")
            if not has_mn:
                out.append(Finding(self.id, "Maker notes missing", Status.NOTE, Strength.MODERATE,
                                   "Maker notes missing — often removed by editing or re-saving software.",
                                   "Cameras and phones write a proprietary 'maker notes' block. Its absence "
                                   "in a file claiming to come from a camera suggests the file was rewritten "
                                   "by other software."))
        return out
