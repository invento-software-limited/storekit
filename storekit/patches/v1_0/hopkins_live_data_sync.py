"""Hopkins pre-launch data changes that live in the database (not in fixtures or code).

Runs once per site on `bench migrate`. Every step only changes what is still different,
so it is safe on a site where some or all of it was already done by hand.
It does nothing on sites that are not the Hopkins Fittings shop.
"""

import json

import frappe

# Products that must never appear in the shop: labour rates, tool hire, timber planks,
# superseded "DO NOT USE" codes and test items (matches the local Hopkins copy, 14 Dec 2026).
INTERNAL_SKUS = (
	"ASS", "ASS2", "ASSYPULLEY", "ASSYPULLEY2", "BO551282", "CNC", "CNC2", "CUT", "CUT2", "DRILL", "DRILL2",
	"Hip329", "HZR120-TEST", "MILL", "MILL2", "PL15X9MMX2M", "PL42X9MMX2M", "PL60X13MMX2M", "SAW", "SAW2",
	"sdf", "SETTING", "SETTING2", "TAP", "TAP2", "TOOL", "TOOL2", "WELD", "WELD2", "WIND", "WIND2",
	"WP10X1", "WP11X1", "WP2X1", "WP3X1.5", "WP6X1.5", "WP7X1", "WP7X2", "WP8X1", "WWP2X1", "WWP7X1",
)  # fmt: skip

# Internal ERP item groups that must not show as shop categories.
HIDDEN_GROUPS = ("test category", "SORTING", "customer prodcuts", "cardboard", "plastic", "side", "guide")

# Pages and components copied from the Invento Wood Floors theme.
INVENTO_PAGES = (
	"page-5330135a", "page-85607458", "page-de86e00a", "page-1ccf0061", "page-7a878609", "page-7e959c7e",
	"page-90b08431", "page-f6076cc9", "page-c3b09dc5", "page-477a2b87", "page-811f4b34",
)  # fmt: skip
# f57559be06910705 is the unused "FAQ Component" holding wood-floor lacquer Q&A.
INVENTO_COMPONENTS = ("b14fb7f3071d0507", "9ad7f51661ce083a", "4fe37a2dd1c770ef", "f57559be06910705")
INVENTO_CLIENT_SCRIPT = "JavaScript-ab4a2"
# Pinned Builder component versions still holding the old theme's content.
STALE_MARKERS = (
	"Indian SC",
	"HARD WAX OIL",
	"invento_webshop",
	"Hitchmead",
	"erp_dev@invento",
	"Invento Wood Floors",
)

REDIRECTS = (("about", "/about-us"), ("contact", "/contact-us"))

# Placeholder text left in page templates by the old wood-flooring theme (the real value is filled at runtime).
PLACEHOLDER_TEXT = (("Wooden floor Strategies for High Net Worth", "Case study title"),)
FAQ_TOPICS = (
	"General",
	"Products",
	"Ordering",
	"Delivery",
	"Returns",
	"Trade Accounts",
	"Installation",
	"Technical",
)


def is_hopkins_site():
	return any("hopkins" in (c or "").lower() for c in frappe.get_all("Company", pluck="name"))


def execute():
	if not is_hopkins_site():
		return
	log = []
	setup_units_and_spec_tables(log)
	unpublish_internal_skus(log)
	tidy_categories(log)
	remove_invento_builder_records(log)
	add_redirects(log)
	unpublish_duplicate_testimonial(log)
	remove_wood_flooring_text(log)
	frappe.db.commit()
	frappe.clear_cache()
	if log:
		print("Hopkins live data sync:\n - " + "\n - ".join(log))


def setup_units_and_spec_tables(log):
	from storekit.hopkins_units import setup_spec_tables, setup_units

	before = frappe.db.count("Item", {"stock_uom": "Nos", "sales_uom": "Each"})
	setup_units(apply=1)
	setup_spec_tables(apply=1)
	after = frappe.db.count("Item", {"stock_uom": "Nos", "sales_uom": "Each"})
	if after != before:
		log.append(f"selling unit Each set on {after - before} items")


def unpublish_internal_skus(log):
	if not frappe.get_meta("Item").has_field("custom_publish_on_website"):
		return
	names = frappe.get_all(
		"Item", filters={"name": ["in", INTERNAL_SKUS], "custom_publish_on_website": 1}, pluck="name"
	)
	for name in names:
		frappe.db.set_value("Item", name, "custom_publish_on_website", 0, update_modified=False)
	if names:
		log.append(f"unpublished {len(names)} internal SKUs")


def tidy_categories(log):
	if frappe.db.exists("Item Group", "side") and frappe.db.exists("Item Group", "Pulleys"):
		items = frappe.get_all("Item", filters={"item_group": "side"}, pluck="name")
		for name in items:
			frappe.db.set_value("Item", name, "item_group", "Pulleys", update_modified=False)
		if items:
			log.append(f"moved {len(items)} items from 'side' to 'Pulleys'")

	target = "Dummy/Control Ends"
	if frappe.db.exists("Item Group", "Dummy Ends") and frappe.db.exists("Item Group", target):
		items = frappe.get_all("Item", filters={"item_group": "Dummy Ends"}, pluck="name")
		for name in items:
			frappe.db.set_value("Item", name, "item_group", target, update_modified=False)
		has_children = frappe.db.exists("Item Group", {"parent_item_group": "Dummy Ends"})
		if has_children:
			_hide_group("Dummy Ends")
		else:
			frappe.delete_doc("Item Group", "Dummy Ends", ignore_permissions=True, force=True)
		log.append(f"merged 'Dummy Ends' ({len(items)} items) into '{target}'")

	for group in HIDDEN_GROUPS:
		if _hide_group(group):
			log.append(f"hid category '{group}'")


def _hide_group(group):
	if not frappe.get_meta("Item Group").has_field("custom_publish_to_website"):
		return False
	if frappe.db.get_value("Item Group", group, "custom_publish_to_website") in (1, "1"):
		frappe.db.set_value("Item Group", group, "custom_publish_to_website", 0, update_modified=False)
		return True
	return False


def remove_invento_builder_records(log):
	for name in INVENTO_PAGES:
		if frappe.db.exists("Builder Page", name):
			frappe.delete_doc("Builder Page", name, ignore_permissions=True, force=True)
			log.append(f"deleted old theme page {name}")

	pages = frappe.get_all("Builder Page", fields=["name", "blocks", "draft_blocks"])
	for comp in INVENTO_COMPONENTS:
		if not frappe.db.exists("Builder Component", comp):
			continue
		if any(comp in ((p.blocks or "") + (p.draft_blocks or "")) for p in pages):
			continue  # still used by a page: keep
		frappe.delete_doc("Builder Component", comp, ignore_permissions=True, force=True)
		log.append(f"deleted old theme component {comp}")

	if frappe.db.exists("Builder Client Script", INVENTO_CLIENT_SCRIPT) and not frappe.get_all(
		"Builder Page Client Script", filters={"builder_script": INVENTO_CLIENT_SCRIPT}, limit=1
	):
		frappe.delete_doc("Builder Client Script", INVENTO_CLIENT_SCRIPT, ignore_permissions=True, force=True)
		log.append(f"deleted unused client script {INVENTO_CLIENT_SCRIPT}")

	if frappe.db.exists("DocType", "Builder Snapshot"):
		stale = []
		for row in frappe.get_all(
			"Builder Snapshot", filters={"snapshot_type": "Component Version"}, fields=["name", "data"]
		):
			if any(m in (row.data or "") for m in STALE_MARKERS):
				stale.append(row.name)
		for name in stale:
			frappe.delete_doc("Builder Snapshot", name, ignore_permissions=True, force=True)
		if stale:
			log.append(f"deleted {len(stale)} stale component versions with old theme content")

	frappe.db.sql(
		"delete from __global_search where doctype=%s and title like %s", ("Module Def", "%invento%")
	)


def add_redirects(log):
	ws = frappe.get_single("Website Settings")
	have = {(r.source or "").strip("/") for r in ws.get("route_redirects", [])}
	added = []
	for src, dst in REDIRECTS:
		if src not in have:
			ws.append("route_redirects", {"source": src, "target": dst, "redirect_http_status": 301})
			added.append(f"/{src} -> {dst}")
	if added:
		ws.flags.ignore_permissions = True
		ws.save()
		log.append("added redirects " + ", ".join(added))


def unpublish_duplicate_testimonial(log):
	if not frappe.db.exists("DocType", "Client Testimonial"):
		return
	names = frappe.get_all(
		"Client Testimonial",
		filters={"person_name": "John Smith", "trusted_client": "Lux Shading", "publish_to_website": 1},
		pluck="name",
	)
	for name in names:
		frappe.db.set_value("Client Testimonial", name, "publish_to_website", 0, update_modified=False)
	if names:
		log.append(f"hid {len(names)} duplicate testimonial(s)")


def remove_wood_flooring_text(log):
	for name, blocks, draft in frappe.db.sql("select name, blocks, draft_blocks from `tabBuilder Page`"):
		updates = {}
		for field, value in (("blocks", blocks), ("draft_blocks", draft)):
			new = value or ""
			for old, repl in PLACEHOLDER_TEXT:
				new = new.replace(old, repl)
			if value and new != value:
				updates[field] = new
		if updates:
			frappe.db.set_value("Builder Page", name, updates, update_modified=False)
			log.append(f"replaced old theme placeholder text on page {name}")
	if frappe.db.exists("DocType", "FAQ") and frappe.get_meta("FAQ").has_field("topic"):
		stale = frappe.get_all("FAQ", filters={"topic": ["not in", FAQ_TOPICS]}, fields=["name", "topic"])
		stale = [r for r in stale if r.topic]
		for r in stale:
			frappe.db.set_value("FAQ", r.name, "topic", "General", update_modified=False)
		if stale:
			log.append(f"moved {len(stale)} FAQs with wood-floor topics to General")


def report():
	"""Dry check: what would still change on this site (bench execute storekit.patches.v1_0.hopkins_live_data_sync.report)."""
	out = {"hopkins_site": is_hopkins_site()}
	meta_item = frappe.get_meta("Item")
	if meta_item.has_field("custom_publish_on_website"):
		out["internal_skus_still_published"] = frappe.get_all(
			"Item", filters={"name": ["in", INTERNAL_SKUS], "custom_publish_on_website": 1}, pluck="name"
		)
	out["items_in_side"] = frappe.db.count("Item", {"item_group": "side"})
	out["dummy_ends_exists"] = bool(frappe.db.exists("Item Group", "Dummy Ends"))
	if frappe.get_meta("Item Group").has_field("custom_publish_to_website"):
		out["groups_still_published"] = [
			g
			for g in HIDDEN_GROUPS
			if frappe.db.get_value("Item Group", g, "custom_publish_to_website") in (1, "1")
		]
	out["invento_pages_left"] = [n for n in INVENTO_PAGES if frappe.db.exists("Builder Page", n)]
	out["invento_components_left"] = [
		n for n in INVENTO_COMPONENTS if frappe.db.exists("Builder Component", n)
	]
	out["nos_items_without_each"] = frappe.db.sql(
		"select count(*) from `tabItem` where stock_uom='Nos' and ifnull(sales_uom,'') in ('','Nos')"
	)[0][0]
	out["spec_tables"] = [
		d for d in ("Item Technical Specification", "Item Download") if frappe.db.exists("DocType", d)
	]
	ws = frappe.get_single("Website Settings")
	have = {(r.source or "").strip("/") for r in ws.get("route_redirects", [])}
	out["missing_redirects"] = [s for s, _ in REDIRECTS if s not in have]
	out["pages_with_placeholder_text"] = [
		n
		for n, b, d in frappe.db.sql("select name, blocks, draft_blocks from `tabBuilder Page`")
		if any(old in (b or "") + (d or "") for old, _ in PLACEHOLDER_TEXT)
	]
	print(json.dumps(out, indent=1))
	return out
