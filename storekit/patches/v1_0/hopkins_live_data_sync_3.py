"""Hopkins (14 Dec 2026): make sure the mobile menu has working links on existing sites.

The fixture import skips the "Mobile Nav" component when the site's copy is newer than the fixture,
so the broken links (/shop, /help-advice, /downloads\\, /contact\\) stayed on live. This sets the
component's block from the fixture file. Hopkins site only; does nothing if the links are already right.
"""

import json
import os

import frappe

from storekit.patches.v1_0.hopkins_live_data_sync import is_hopkins_site

MOBILE_NAV = "04fb3ff24cd74a5a"
BROKEN = ('"/shop"', '"/help-advice"', '"/downloads\\\\"', '"/contact\\\\"')


def execute():
	if not is_hopkins_site() or not frappe.db.exists("Builder Component", MOBILE_NAV):
		return
	current = frappe.db.get_value("Builder Component", MOBILE_NAV, "block") or ""
	if not any(b in current for b in BROKEN):
		return
	path = os.path.join(frappe.get_app_path("storekit"), "fixtures", "builder_component.json")
	with open(path, encoding="utf-8") as f:
		fixture = next((d for d in json.load(f) if d.get("name") == MOBILE_NAV), None)
	if not fixture or any(b in fixture["block"] for b in BROKEN):
		return
	frappe.db.set_value("Builder Component", MOBILE_NAV, "block", fixture["block"])
	frappe.db.commit()
	frappe.clear_cache()
	print("Hopkins live data sync 3: mobile menu links updated from the fixture")
