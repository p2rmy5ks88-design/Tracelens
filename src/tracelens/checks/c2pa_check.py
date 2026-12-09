# SPDX-License-Identifier: GPL-3.0-or-later
"""C2PA Content Credentials verification."""
from __future__ import annotations

import json

from ..core.models import Finding, Status, Strength
from .base import register, no_data

# validation codes that concern trust in the signer rather than integrity of the content
SCAN_BLOCK = 4 * 1024 * 1024


def has_c2pa_data(path) -> bool:
    """True if the file contains a JUMBF superbox labelled c2pa (streamed; bounded memory)."""
    tail = b""
    seen_jumb = seen_c2pa = False
    with open(path, "rb") as f:
        while True:
            b = f.read(SCAN_BLOCK)
            if not b:
                return False
            buf = tail + b
            seen_jumb = seen_jumb or b"jumb" in buf
            seen_c2pa = seen_c2pa or b"c2pa" in buf
            if seen_jumb and seen_c2pa:
                return True
            tail = buf[-8:]


TRUST_ONLY = ("signingCredential.untrusted", "signingCredential.ocsp", "timeStamp.untrusted",
              "timeStamp.mismatch", "signingCredential.expired")


@register
class C2paCheck:
    id = "c2pa"
    title = "Content Credentials (C2PA)"
    applies_to = None

    def run(self, ctx):
        none = no_data(self, "No Content Credentials (C2PA) are embedded in this file.",
                       "No Content Credentials (C2PA)")
        if ctx.item.size == 0 or not has_c2pa_data(ctx.item.path):
            return [none]
        try:
            import c2pa
        except Exception:
            return [no_data(self, "C2PA library unavailable.", "C2PA library unavailable")]
        try:
            reader = c2pa.Reader(str(ctx.item.path))
        except Exception as e:
            text = f"{type(e).__name__} {e}".lower()
            if "notfound" in text or "no jumbf" in text or "unsupported" in text or "not supported" in text:
                return [none]
            return [Finding(self.id, "Content Credentials present but unreadable", Status.SUSPICIOUS,
                            Strength.MODERATE, f"C2PA data is present but could not be read ({e}).",
                            "The manifest may be damaged, truncated or in a version this tool cannot read. "
                            "A damaged manifest can mean the file was changed after signing.",
                            {"error": str(e)})]
        with reader:
            store = json.loads(reader.json())
            state = reader.get_validation_state() if hasattr(reader, "get_validation_state") else None
        active = store.get("manifests", {}).get(store.get("active_manifest", ""), {})
        statuses = store.get("validation_status") or []
        vr = store.get("validation_results", {}).get("activeManifest", {})
        failures = [s for s in (vr.get("failure") or statuses) if s.get("code")]
        integrity_fail = [s for s in failures if not s["code"].startswith(TRUST_ONLY)]
        gen = active.get("claim_generator") or ", ".join(
            g.get("name", "") for g in active.get("claim_generator_info", []))
        signer = (active.get("signature_info") or {}).get("issuer")
        actions = []
        for a in active.get("assertions", []):
            if a.get("label", "").startswith("c2pa.actions"):
                actions += [x.get("action") for x in a.get("data", {}).get("actions", [])]
        ev = {"state": state, "claim_generator": gen, "signer": signer, "actions": actions,
              "failures": [s["code"] for s in failures]}
        if integrity_fail:
            return [Finding(self.id, "Content Credentials do not validate", Status.MANIPULATION_INDICATED,
                            Strength.STRONG,
                            "The C2PA manifest fails validation: " + ", ".join(s["code"] for s in integrity_fail),
                            "Content Credentials are cryptographically bound to the image. A failed hash or "
                            "signature means the image or its manifest was changed after signing.", ev)]
        trust = "" if not failures else " The signer's certificate is not on a trust list."
        return [Finding(self.id, "Content Credentials valid", Status.CONSISTENT, Strength.STRONG,
                        f"Valid C2PA manifest signed by {signer or 'an unknown issuer'} "
                        f"using {gen or 'unknown software'}." + trust,
                        "The recorded actions describe how the image was produced or edited: "
                        + (", ".join(a for a in actions if a) or "none recorded") + ".", ev)]
