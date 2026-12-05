"""Disabled Ares backend scaffold. No Ares BO7 loader API is verified."""

class AresAdapterTemplate:
    api_version = 1
    backend_id = "ares_bo7_candidate"
    target = "bo7"

    def probe(self):
        return {
            "backend_id": self.backend_id,
            "target": self.target,
            "status": "disabled_unverified",
            "capabilities": {},
            "runtime_verified": False,
            "note": "No public authorized Ares asset/world registration API has been verified.",
        }

    def register_package(self, package_dir, registration_order):
        raise RuntimeError("Ares adapter is a disabled template; no verified BO7 registration API is available.")
