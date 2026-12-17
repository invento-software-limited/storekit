"""Hopkins staging review fixes (17 Dec 2026), shared by the migrate patch and the fixtures.

The fixture import skips a Builder record when the site's copy is newer, so the same changes are
applied to the site's own records by patches/v1_0/hopkins_live_data_sync_4. Everything here works on
plain block JSON and is safe to run twice.
"""

import json
import os
import re
import shutil

import frappe

MOBILE_NAV = "04fb3ff24cd74a5a"
FOOTER = "eb786f777423a644"
CART = "132256d20bc9f339"
PRODUCT_CARD = "2b4e5c9fd9ee06f3"
PRODUCT_PAGE_ROUTE = "shop/:route"

# ---------------------------------------------------------------- images

ASSETS = "/assets/storekit/builder_assets/"
BUILDER_FILES = "/assets/storekit/builder_files/assets/"
NEW_IMAGES = "/assets/storekit/hopkins_images/"

# theme image -> Hopkins' own file in /files (copied there by ensure_image_files)
MOVED_IMAGES = {
	ASSETS + "premium_photo-1683121771856-3c3964975777.avif": "hopkins-team-1.avif",
	ASSETS + "photo-1500648767791-00dcc994a43e.avif": "hopkins-team-2.avif",
	ASSETS + "christina-wocintechchat-com-m-0Zx1bDv5BNY-unsplash.webp": "hopkins-team-3.webp",
	ASSETS + "photo-1573497019940-1c28c88b4f3e.avif": "hopkins-team-4.avif",
	ASSETS + "photo-1648474484044-bb82df2f5a1f.avif": "hopkins-team-5.avif",
	ASSETS + "erdfgnh.webp": "hopkins-heritage-1.webp",
	ASSETS + "reg.webp": "hopkins-heritage-2.webp",
	ASSETS + "dfdf.webp": "hopkins-heritage-3.webp",
	ASSETS + "cgdfh.webp": "hopkins-heritage-4.webp",
	ASSETS + "sbcfdf.webp": "hopkins-heritage-5.webp",
	ASSETS + "dffgh.webp": "hopkins-heritage-6.webp",
	ASSETS + "hoplogo_180x37.webp": "hopkins-partner-logo.webp",
	ASSETS + "quote-marks.svg": "hopkins-quote-marks.svg",
	ASSETS + "product-placeholder.svg": "hopkins-product-placeholder.svg",
	BUILDER_FILES + "imagec62164.webp": "hopkins-icon-empty-cart.webp",
	BUILDER_FILES + "Vector.webp": "hopkins-icon-arrow.webp",
	BUILDER_FILES + "image1ddec0.webp": "hopkins-icon-address.webp",
	BUILDER_FILES + "imagead3f3d.webp": "hopkins-icon-address-2.webp",
	BUILDER_FILES + "imageb460c5.webp": "hopkins-icon-address-3.webp",
	BUILDER_FILES + "mark.webp": "hopkins-icon-order-placed.webp",
	BUILDER_FILES + "image52a78c.webp": "hopkins-icon-account-1.webp",
	BUILDER_FILES + "872.webp": "hopkins-icon-account-2.webp",
	BUILDER_FILES + "876.webp": "hopkins-icon-account-3.webp",
	BUILDER_FILES + "877.webp": "hopkins-icon-account-4.webp",
	BUILDER_FILES + "878.webp": "hopkins-icon-account-5.webp",
	BUILDER_FILES + "success.webp": "hopkins-icon-payment-success.webp",
	BUILDER_FILES + "failed.webp": "hopkins-icon-payment-failed.webp",
	NEW_IMAGES + "hopkins-roller.webp": "hopkins-roller.webp",
	NEW_IMAGES + "hopkins-spring-assembly-detail.webp": "hopkins-spring-assembly-detail.webp",
	NEW_IMAGES + "hopkins-shop-blind-arm.webp": "hopkins-shop-blind-arm.webp",
}

# "wmremove" stock photos and the old wood-floor product shot -> Hopkins photos
REPLACED_IMAGES = {
	ASSETS + "wmremove-transformed (1).webp": "/files/hopkins-roller.webp",
	ASSETS + "wmremove-transformed (2)2c5c37.webp": "/files/hopkins.webp",
	ASSETS + "wmremove-transformed (3)a7c316.webp": "/files/home-left-image.webp",
	ASSETS + "wmremove-transformed (4).webp": "/files/hopkins-shop-blind-arm.webp",
	ASSETS + "wmremove-transformed.webp": "/files/hopkins-spring-assembly-detail.webp",
	BUILDER_FILES + "imagecb54c5.webp": "/files/hopkins-product-placeholder.svg",
}
ALT_TEXT = {
	"Historic building with gardens": "Shop blind arm fitted to a blind box",
}

IMAGE_URLS = {
	**{src: "/files/" + name for src, name in MOVED_IMAGES.items()},
	**REPLACED_IMAGES,
}


def replace_images(text):
	for src, dst in IMAGE_URLS.items():
		text = text.replace(src, dst).replace(src.replace(" ", "%20"), dst)
	return text


def ensure_image_files():
	"""after_migrate: put Hopkins' images in the site's own public files, where the team can manage them."""
	if not frappe.db.exists("Builder Component", FOOTER):
		return
	app_public = frappe.get_app_path("storekit", "public")
	for src, name in MOVED_IMAGES.items():
		source = os.path.join(app_public, src.replace("/assets/storekit/", "", 1))
		target = frappe.get_site_path("public", "files", name)
		if not os.path.exists(target) and os.path.exists(source):
			shutil.copyfile(source, target)
		if os.path.exists(target) and not frappe.db.exists("File", {"file_url": f"/files/{name}"}):
			frappe.get_doc(
				{"doctype": "File", "file_name": name, "file_url": f"/files/{name}", "is_private": 0}
			).insert(ignore_permissions=True)


# ---------------------------------------------------------------- blocks

FOOTER_LINKS = {
	"Blind Components": "/products",
	"Shutter Parts": "/products/shutter-parts",
	"Motors & Automation": "/products/home-automation",  # until there is a Motors category
	"Traditional Shop Blinds": "/products/traditional-shop-blinds",
	"Brackets & Fittings": "/products/brackets",
	"Pulleys & Bearings": "/products/pulleys",
	"Tubes & Rods": "/products/tubes",
	"Complete Blind Systems": "/products/complete-blinds",
	"CNC & Fabrication": "/products/cnc-and-fabrication",
	"Custom Engineering": "/contact-us",
	"Home Automation": "/products/home-automation",
	"Customer Support": "/contact-us",
	"Trade Account": "/contact-us",
}
# In the shared footer but not shown on the site: there is no page behind them.
FOOTER_HIDDEN_REFS = {"za6bfepvi", "7vv44yr4l"}  # Product Catalogue, FAQs


def walk(node):
	if isinstance(node, list):
		for child in node:
			yield from walk(child)
	elif isinstance(node, dict):
		yield node
		yield from walk(node.get("children") or [])


def _text(block):
	text = re.sub(r"<[^>]+>", "", block.get("innerHTML") or "")
	return " ".join(text.replace("&amp;", "&").split())


def _drop_component(node, component):
	"""Remove every instance of a component from a block tree."""
	children = node if isinstance(node, list) else node.get("children")
	if not children:
		return
	children[:] = [c for c in children if c.get("extendedFromComponent") != component]
	for child in children:
		_drop_component(child, component)


def _fix_alt(block):
	attributes = block.get("attributes")
	if isinstance(attributes, dict) and attributes.get("alt") in ALT_TEXT:
		attributes["alt"] = ALT_TEXT[attributes["alt"]]


def _plain_footer(instance, footer_block):
	"""Make a page's footer an unmodified copy of the shared footer, so every page shows the same one."""

	def copy_children(source, parent_id):
		out = []
		for child in source.get("children") or []:
			ref = child["blockId"]
			if ref in FOOTER_HIDDEN_REFS:
				continue
			new = {
				"blockId": f"{parent_id[:4]}{ref}"[:16],
				"children": copy_children(child, parent_id),
				"isChildOfComponent": FOOTER,
				"referenceBlockId": ref,
				"isRepeaterBlock": False,
			}
			for key in ("blockName", "originalElement"):
				if child.get(key):
					new[key] = child[key]
			out.append(new)
		return out

	instance["children"] = copy_children(footer_block, instance["blockId"])
	for key in ("componentVersion", "baseStyles", "mobileStyles", "tabletStyles"):
		instance.pop(key, None)


# The home page shows footer headings in Rubik; a site-wide rule forces headings to Poppins elsewhere.
FOOTER_CLASS = "hp-footer"
FOOTER_FONT_CSS = (
	"/* Hopkins: same footer headings on every page */\n"
	"html body .hp-footer h3, html body .hp-footer h4 { font-family: Rubik, sans-serif !important; }\n"
)


def _same_footer_font(footer_block):
	classes = footer_block.setdefault("classes", [])
	if FOOTER_CLASS not in classes:
		classes.append(FOOTER_CLASS)
	for block in walk(footer_block):
		html = block.get("innerHTML") or ""
		if ".footer-bottom" in html and "<style>" in html and FOOTER_FONT_CSS not in html:
			block["innerHTML"] = html.replace("<style>", "<style>" + FOOTER_FONT_CSS, 1)


def fix_component(name, block_json):
	"""Return the fixed block JSON of a Builder Component."""
	tree = json.loads(replace_images(block_json))
	if name == FOOTER:
		_same_footer_font(tree)
	for block in walk(tree):
		_fix_alt(block)
		if name == FOOTER and _text(block) in FOOTER_LINKS and "href" in (block.get("attributes") or {}):
			block["attributes"]["href"] = FOOTER_LINKS[_text(block)]
	return json.dumps(tree)


def fix_blocks(blocks_json, footer_json, route=None):
	"""Return the fixed blocks JSON of a Builder Page."""
	tree = json.loads(replace_images(blocks_json))
	_drop_component(tree, MOBILE_NAV)
	footer_block = json.loads(footer_json)
	for block in list(walk(tree)):
		_fix_alt(block)
		component = block.get("extendedFromComponent")
		if component == FOOTER:
			_plain_footer(block, footer_block)
		elif component in (CART, PRODUCT_CARD):
			block.pop("componentVersion", None)  # use the fixed component, not a pinned older copy
		if route == PRODUCT_PAGE_ROUTE:
			_hide_missing_price(block)
	return json.dumps(tree)


def _hide_missing_price(block):
	"""Product page: no price row, "(Exc. VAT)" or empty Related Products heading when there is nothing to show."""
	classes = " ".join(c for c in block.get("classes") or [] if c).split()
	if "pdp-price" in classes:
		block["visibilityCondition"] = {"key": "show_price", "comesFrom": "dataScript"}
	elif "pdp-related" in classes:
		block["visibilityCondition"] = {"key": "related_items", "comesFrom": "dataScript"}
	elif block.get("isChildOfComponent") == PRODUCT_CARD and block.get("referenceBlockId") == "4ewmh49jn":
		block["visibilityCondition"] = {"key": "show_price", "comesFrom": "dataScript"}


SHOW_PRICE_LINE = "data.show_price = frappe.utils.flt(item.price_list_rate) > 0"


def fix_page_script(script, route):
	if route != PRODUCT_PAGE_ROUTE or SHOW_PRICE_LINE in (script or ""):
		return script
	return (
		(script or "").rstrip()
		+ "\n\n# --- Hopkins: no price row on unpriced products ---\n"
		+ SHOW_PRICE_LINE
		+ "\n"
	)
