"""Hopkins staging review (17 Dec 2026): footer links, old hidden menu, images, price row, test review.

Runs once on bench migrate, only on the Hopkins site; safe to run again.
"""

import frappe
from frappe.website.utils import clear_website_cache

from storekit.hopkins_content_fixes import (
	FOOTER,
	MOBILE_NAV,
	ensure_image_files,
	fix_blocks,
	fix_component,
	fix_page_script,
)
from storekit.patches.v1_0.hopkins_live_data_sync import is_hopkins_site


def execute():
	if not is_hopkins_site() or not frappe.db.exists("Builder Component", FOOTER):
		return
	log = []
	ensure_image_files()
	fix_components(log)
	fix_pages(log)
	remove_old_menu(log)
	remove_test_review(log)
	frappe.db.commit()
	frappe.clear_cache()
	clear_website_cache()
	print("Hopkins live data sync 4:\n - " + "\n - ".join(log or ["nothing to change"]))


def fix_components(log):
	for row in frappe.get_all("Builder Component", fields=["name", "component_name", "block"]):
		if row.name == MOBILE_NAV or not row.block:
			continue
		new = fix_component(row.name, row.block)
		if frappe.parse_json(new) != frappe.parse_json(row.block):
			frappe.db.set_value("Builder Component", row.name, "block", new, update_modified=False)
			log.append(f"component updated: {row.component_name}")


def fix_pages(log):
	footer = frappe.db.get_value("Builder Component", FOOTER, "block")
	pages = frappe.get_all(
		"Builder Page", fields=["name", "route", "blocks", "draft_blocks", "page_data_script"]
	)
	for page in pages:
		updates = {}
		for field in ("blocks", "draft_blocks"):
			if not page[field]:
				continue
			new = fix_blocks(page[field], footer, page.route)
			if frappe.parse_json(new) != frappe.parse_json(page[field]):
				updates[field] = new
		script = fix_page_script(page.page_data_script, page.route)
		if script != page.page_data_script:
			updates["page_data_script"] = script
		if updates:
			frappe.db.set_value("Builder Page", page.name, updates, update_modified=False)
			log.append(f"page updated: {page.route} ({', '.join(updates)})")


def remove_old_menu(log):
	if not frappe.db.exists("Builder Component", MOBILE_NAV):
		return
	frappe.delete_doc("Builder Component", MOBILE_NAV, ignore_permissions=True, force=True)
	if frappe.db.exists("DocType", "Builder Snapshot"):
		frappe.db.delete(
			"Builder Snapshot", {"reference_doctype": "Builder Component", "reference_name": MOBILE_NAV}
		)
	log.append("old theme menu component deleted")


def remove_test_review(log):
	names = frappe.get_all(
		"Customer Review", filters={"user": "Administrator", "review": "sdfsdf"}, pluck="name"
	)
	for name in names:
		frappe.delete_doc("Customer Review", name, ignore_permissions=True, force=True)
	if names:
		log.append(f"deleted {len(names)} test review(s)")
