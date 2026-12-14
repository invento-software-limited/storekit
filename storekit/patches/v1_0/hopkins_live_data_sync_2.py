"""Hopkins follow-up data change (14 Dec 2026): hide internal charge / labour lines found on the live audit.

Runs once on bench migrate, only on the Hopkins site; only changes what is still different.
"""

import frappe

from storekit.patches.v1_0.hopkins_live_data_sync import is_hopkins_site

# Packing estimate/final labour lines, postage, carriage and surcharge lines are not shop products.
INTERNAL_CHARGES = ("PACKING", "PACKING2", "POST", "CARRIAGE", "MSUR1")


def execute():
	if not is_hopkins_site() or not frappe.get_meta("Item").has_field("custom_publish_on_website"):
		return
	names = frappe.get_all(
		"Item", filters={"name": ["in", INTERNAL_CHARGES], "custom_publish_on_website": 1}, pluck="name"
	)
	for name in names:
		frappe.db.set_value("Item", name, "custom_publish_on_website", 0, update_modified=False)
	if names:
		frappe.db.commit()
		print(f"Hopkins live data sync 2: unpublished {len(names)} internal charge lines: {', '.join(names)}")
