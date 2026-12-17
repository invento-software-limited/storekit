"""Hopkins Fittings SEO runtime helpers (storekit).

- Crawlable category URLs: /products/<slug> renders the Products Builder page for that Item Group.
- Legacy URL 301s from the old hopkinsfittings.co.uk site (/Catalogue/... and *.aspx).
- Breadcrumbs, page titles and meta descriptions for product and category pages.
- Pre-launch noindex: every host except the production domain gets X-Robots-Tag: noindex.
"""

import json
import re

import frappe
from frappe.utils import escape_html, strip_html

SITE_NAME = "Hopkins Fittings"
PRODUCTION_HOSTS = {"hopkinsfittings.co.uk", "www.hopkinsfittings.co.uk"}

# Holding / test groups that must never appear in menus, breadcrumbs, sitemap or category URLs.
HIDDEN_GROUPS = {
	"All Item Groups",
	"SORTING",
	"test category",
	"customer prodcuts",
	"cardboard",
	"plastic",
	"side",
	"guide",
}

# Groups merged into another group: old slug -> new group
RETIRED_GROUP_SLUGS = {"dummy-ends": "Dummy/Control Ends"}

PHONE = "+441213267733"

CACHE_KEY = "hopkins_seo_group_slugs"

# Old site pages that are not part of the catalogue (lower-case path without leading slash).
LEGACY_STATIC = {
	"default.aspx": "/",
	"index.aspx": "/",
	"home.aspx": "/",
	"sitemap.aspx": "/products",
	"contact/contact.aspx": "/contact-us",
	"contact/default.aspx": "/contact-us",
	"login/default.aspx": "/login",
	"login/recoverpassword.aspx": "/forgot-password",
	"retail/registration/default.aspx": "/register",
}

# Old /Catalogue/ category path (lower-case, after /Catalogue/) -> new Item Group name.
# Filled from the reviewed legacy mapping CSV; anything not listed falls back to slug matching.
LEGACY_CATEGORY_MAP = {
	# naming differences between the old and new category trees
	"rod": "Rods / Bars",
	"other-stuff": "Other Products",
	"security-locks-fittings": "Locks",
}


# ---------------------------------------------------------------- slugs


def slugify(text):
	text = (text or "").lower().replace("&", " and ")
	text = re.sub(r"[^a-z0-9]+", "-", text)
	return text.strip("-")


def _build_group_slugs():
	groups = frappe.get_all(
		"Item Group",
		filters={"custom_publish_to_website": 1},
		fields=["name", "parent_item_group", "lft", "rgt"],
		order_by="lft",
		ignore_permissions=True,
	)
	by_slug, by_name = {}, {}
	for g in groups:
		if g.name in HIDDEN_GROUPS:
			continue
		slug = slugify(g.name)
		if not slug:
			continue
		if slug in by_slug and g.parent_item_group and g.parent_item_group not in HIDDEN_GROUPS:
			slug = f"{slugify(g.parent_item_group)}-{slug}"
		n = 2
		base = slug
		while slug in by_slug:
			slug = f"{base}-{n}"
			n += 1
		by_slug[slug] = g.name
		by_name[g.name] = slug
	tree = {g.name: [g.lft, g.rgt] for g in groups if g.name in by_name}
	norm = {_norm(slug): name for slug, name in by_slug.items()}
	return {
		"by_slug": by_slug,
		"by_name": by_name,
		"order": [g.name for g in groups if g.name in by_name],
		"tree": tree,
		"norm": norm,
	}


def _norm(slug):
	"""Loose form for matching old category names: 'gearboxes-and-manual-override' == 'gearboxes-manual-override'."""
	return re.sub(r"[^a-z0-9]", "", re.sub(r"(^|-)and(-|$)", "-", slug or ""))


def group_slugs():
	return frappe.cache.get_value(CACHE_KEY, _build_group_slugs)


def clear_group_slug_cache(doc=None, method=None):
	frappe.cache.delete_value(CACHE_KEY)


def hidden_group_filter():
	"""Item filter that keeps products in unpublished internal groups (SORTING etc.) out of lists and search.

	Ticking "Publish to Website" on the Item Group brings its products back.
	"""
	hidden = [
		g.name
		for g in frappe.get_all(
			"Item Group",
			filters={"name": ["in", list(HIDDEN_GROUPS - {"All Item Groups"})]},
			fields=["name", "custom_publish_to_website"],
			ignore_permissions=True,
		)
		if not frappe.utils.cint(g.custom_publish_to_website)
	]
	return [["item_group", "not in", hidden]] if hidden else []


def category_url(group):
	slug = group_slugs()["by_name"].get(group)
	return f"/products/{slug}" if slug else "/products"


def _collapse(name):
	return " ".join((name or "").split())


# ---------------------------------------------------------------- legacy redirects


CODE_INDEX_KEY = "hopkins_seo_item_code_index"


def _code_index():
	idx = frappe.cache.get_value(CODE_INDEX_KEY)
	if idx is None:
		idx = {}
		for r in frappe.get_all(
			"Item",
			filters={"disabled": 0, "custom_publish_on_website": 1},
			fields=["item_code", "custom_route"],
			ignore_permissions=True,
		):
			if r.custom_route:
				idx.setdefault(re.sub(r"[^A-Z0-9]", "", (r.item_code or "").upper()), r.custom_route)
		frappe.cache.set_value(CODE_INDEX_KEY, idx, expires_in_sec=3600)
	return idx


def _route_from_slug(last):
	"""Old product slugs end in the item code, which may itself contain hyphens: try the longest suffix first."""
	idx = _code_index()
	tokens = [t for t in last.split("-") if t]
	for n in range(min(6, len(tokens)), 0, -1):
		key = re.sub(r"[^A-Z0-9]", "", "".join(tokens[-n:]).upper())
		if len(key) >= 3 and key in idx:
			return idx[key]
	return None


def _item_route(code):
	if not code or len(code) > 140:
		return None
	row = frappe.db.get_value(
		"Item",
		{"item_code": code, "disabled": 0},
		["custom_route", "custom_publish_on_website"],
		as_dict=True,
	)
	if row and row.custom_route and row.custom_publish_on_website:
		return row.custom_route
	return None


def _match_segment(prefix, seg):
	import difflib

	gs = group_slugs()
	if prefix in LEGACY_CATEGORY_MAP:
		return LEGACY_CATEGORY_MAP[prefix]
	slug = slugify(re.sub(r"-\d+$", "", seg))
	if slug in gs["by_slug"]:
		return gs["by_slug"][slug]
	n = _norm(slug)
	if n in gs["norm"]:
		return gs["norm"][n]
	close = difflib.get_close_matches(n, list(gs["norm"]), n=1, cutoff=0.9) if len(n) >= 6 else []
	return gs["norm"][close[0]] if close else None


def _is_within(child, parent):
	t = group_slugs()["tree"]
	return child in t and parent in t and t[parent][0] <= t[child][0] and t[child][1] <= t[parent][1]


def _group_from_legacy_segments(segments):
	"""Walk the old category path; a deeper match is only taken if it sits inside the match so far."""
	current = None
	for i, seg in enumerate(segments):
		cand = _match_segment("/".join(s.lower() for s in segments[: i + 1]), seg)
		if cand and (current is None or _is_within(cand, current)):
			current = cand
	return current


def legacy_redirect_target(path):
	"""Return the new URL for an old hopkinsfittings.co.uk URL, or None if the path is not legacy."""
	p = (path or "").strip("/ ")
	low = p.lower()
	if not low:
		return None

	if low in LEGACY_STATIC:
		return LEGACY_STATIC[low]

	if low == "catalogue" or low.startswith("catalogue/"):
		segments = [s for s in p.split("/")[1:] if s]
		if not segments:
			return "/products"
		last = segments[-1]
		# Product URLs end in "-<ITEMCODE>"; codes can themselves contain a hyphen.
		if len(segments) >= 2:
			route = _route_from_slug(last)
			if route:
				return route
		group = _group_from_legacy_segments(segments)
		if group:
			return category_url(group)
		group = _group_from_legacy_segments(segments[:-1]) if len(segments) > 1 else None
		return category_url(group) if group else "/products"

	if low.endswith(".aspx"):
		return "/"

	return None


# ---------------------------------------------------------------- routing


def resolve_path(path):
	"""website_path_resolver: legacy 301s, then /products/<slug>, then Builder's own resolver."""
	from builder.builder.doctype.builder_page.builder_page import resolve_path as builder_resolve_path

	target = legacy_redirect_target(path)
	if target:
		frappe.flags.redirect_location = target
		raise frappe.Redirect(301)

	p = (path or "").strip("/ ")

	m = re.fullmatch(r"products/([a-z0-9-]+)", p)
	if m:
		group = group_slugs()["by_slug"].get(m.group(1))
		if group:
			# rendered by HopkinsCategoryRenderer, which keeps this path (so canonical = /products/<slug>)
			frappe.form_dict["category"] = group
			return p
		target = _retired_category_target(m.group(1))
		if target:
			frappe.flags.redirect_location = target
			raise frappe.Redirect(301)
		return builder_resolve_path(path)

	# product pages: only published, enabled items exist on the storefront (anything else is a real 404)
	if p.startswith("shop/") and "/" not in p[5:]:
		if not frappe.db.exists(
			"Item", {"custom_route": "/" + p, "custom_publish_on_website": 1, "disabled": 0}
		):
			return "__hopkins_not_found__/" + p

	if p == "products":
		cat = frappe.form_dict.get("category")
		if cat:
			slug = group_slugs()["by_name"].get(cat) or group_slugs()["by_name"].get(
				next((n for n in group_slugs()["by_name"] if _collapse(n) == _collapse(cat)), None)
			)
			if slug:
				rest = {k: v for k, v in frappe.form_dict.items() if k != "category" and v}
				qs = ("?" + frappe.utils.urlencode(rest)) if rest else ""
				frappe.flags.redirect_location = f"/products/{slug}{qs}"
				raise frappe.Redirect(301)

	return builder_resolve_path(path)


# ---------------------------------------------------------------- noindex until launch


_HOME_CANONICAL = re.compile(
	r'(<link\b[^>]*\brel="canonical"[^>]*\bhref="[^"]*?)/home/?(")|(<link\b[^>]*\bhref="[^"]*?)/home/?("[^>]*\brel="canonical")'
)


def _fix_home_canonical(response, req):
	"""The home page is served at "/" but Builder writes its canonical as "/home". Point it at "/"."""
	if req is None or req.path not in ("/", "/home", "/home/"):
		return
	if response.status_code != 200 or response.mimetype != "text/html" or response.direct_passthrough:
		return
	html = response.get_data(as_text=True)
	fixed = _HOME_CANONICAL.sub(
		lambda m: (m.group(1) or m.group(3)) + "/" + (m.group(2) or m.group(4)), html, count=1
	)
	if fixed != html:
		response.set_data(fixed)


def add_noindex_header(response=None, request=None):
	"""after_request: keep staging / local copies out of search engines until the real domain is live,
	and give the home page a "/" canonical."""
	try:
		req = request or getattr(frappe.local, "request", None)
		host = (req.host if req else "").split(":")[0].lower()
		if response is not None and host not in PRODUCTION_HOSTS:
			response.headers["X-Robots-Tag"] = "noindex, nofollow"
		if response is not None:
			_fix_home_canonical(response, req)
	except Exception:
		pass


# ---------------------------------------------------------------- page data helpers (called from Builder data scripts)


def _meta_description(text, fallback):
	text = _collapse(strip_html(text or ""))
	if not text:
		text = fallback
	return text if len(text) <= 158 else text[:155].rsplit(" ", 1)[0] + "…"


@frappe.whitelist(allow_guest=True)
def category_context(category=None):
	gs = group_slugs()
	group = category if category in gs["by_name"] else None
	if not group and category:
		group = next((n for n in gs["by_name"] if _collapse(n) == _collapse(category)), None)

	slugs = {}
	for name, slug in gs["by_name"].items():
		slugs[name] = slug
		slugs[_collapse(name)] = slug

	categories = [{"name": n} for n in gs["order"]]

	if group:
		intro = frappe.db.get_value("Item Group", group, "custom_description") or ""
		intro = _collapse(strip_html(intro))
		heading = group
		title = f"{group} | {SITE_NAME}"
		description = _meta_description(
			intro, f"Shop {group} from {SITE_NAME} - blind and shutter components made in Britain."
		)
	else:
		intro = ""
		heading = "Products"
		title = f"Products | {SITE_NAME}"
		description = f"Browse blind, shutter and door gear components from {SITE_NAME}."

	return {
		"group": group,
		"heading": escape_html(heading),
		"intro": escape_html(intro),
		"title": title,
		"description": description,
		"categories": categories,
		"slugs": slugs,
		"hp_category": _collapse(group) if group else "",
	}


@frappe.whitelist(allow_guest=True)
def product_seo(item_code=None):
	item = frappe.db.get_value(
		"Item",
		{"item_code": item_code},
		["item_name", "item_group", "description", "custom_route"],
		as_dict=True,
	)
	if not item:
		return {}

	crumbs = [{"label": "Home", "url": "/"}, {"label": "Products", "url": "/products"}]
	group = item.item_group
	chain = []
	while group and group not in HIDDEN_GROUPS:
		if group in group_slugs()["by_name"]:
			chain.append(group)
		group = frappe.db.get_value("Item Group", group, "parent_item_group")
	for g in reversed(chain):
		crumbs.append({"label": g, "url": category_url(g)})
	crumbs.append({"label": item.item_name, "url": item.custom_route})

	base = frappe.utils.get_url()
	jsonld = {
		"@context": "https://schema.org",
		"@type": "BreadcrumbList",
		"itemListElement": [
			{"@type": "ListItem", "position": i + 1, "name": c["label"], "item": base + (c["url"] or "/")}
			for i, c in enumerate(crumbs)
		],
	}
	visible_group = item.item_group if item.item_group in group_slugs()["by_name"] else None
	return {
		"breadcrumbs": [{"label": escape_html(c["label"]), "url": c["url"]} for c in crumbs],
		"jsonld": json.dumps(jsonld).replace("</", "<\\/"),
		"title": f"{item.item_name} | {SITE_NAME}",
		"description": _meta_description(item.description, f"{item.item_name} from {SITE_NAME}."),
		"category_route": category_url(visible_group) if visible_group else "/products",
		"category_label": visible_group or "",
	}


def sitemap_category_links():
	from frappe.utils import get_url, nowdate

	return [{"loc": get_url(f"/products/{slug}"), "lastmod": nowdate()} for slug in group_slugs()["by_slug"]]


# ---------------------------------------------------------------- renderer for /products/<slug>

try:
	from builder.builder.doctype.builder_page.builder_page import BuilderPageRenderer as _BuilderPageRenderer
except Exception:  # builder not installed
	_BuilderPageRenderer = object

PRODUCTS_PAGE_ROUTE = "products"


class HopkinsCategoryRenderer(_BuilderPageRenderer):
	"""Render the Products Builder page at /products/<category-slug> (path kept, so canonical is the category URL)."""

	def can_render(self):
		m = re.fullmatch(r"products/([a-z0-9-]+)", (self.path or "").strip("/ "))
		if not m or m.group(1) not in group_slugs()["by_slug"]:
			return False
		name = frappe.db.get_value("Builder Page", {"route": PRODUCTS_PAGE_ROUTE, "published": 1}, "name")
		if not name:
			return False
		self.doctype = "Builder Page"
		self.docname = name
		self.validate_access()
		return True


def _retired_category_target(slug):
	"""A merged or hidden category slug -> 301 target (merged group, nearest visible parent, or /products)."""
	if slug in RETIRED_GROUP_SLUGS:
		return category_url(RETIRED_GROUP_SLUGS[slug])
	for g in frappe.get_all("Item Group", fields=["name", "parent_item_group"], ignore_permissions=True):
		if slugify(g.name) == slug:
			parent = g.parent_item_group
			while parent and parent not in group_slugs()["by_name"]:
				parent = frappe.db.get_value("Item Group", parent, "parent_item_group")
			return category_url(parent) if parent else "/products"
	return None


# ---------------------------------------------------------------- price guard (no £0.00 checkout)


def _guest_prices_hidden():
	try:
		return frappe.session.user == "Guest" and not frappe.db.get_single_value(
			"Webshop Settings", "show_price_for_guest"
		)
	except Exception:
		return frappe.session.user == "Guest"


def buy_fields(price):
	"""Card / page fields: can_buy and, when not buyable, the call-to-action that replaces Add to Cart."""
	if frappe.utils.flt(price) > 0:
		return {"can_buy": "yes", "cta_label": "", "cta_href": ""}
	if _guest_prices_hidden():
		return {
			"can_buy": "no",
			"cta_label": "Log in for Trade Price",
			"cta_href": "/login",
			"price_formatted": "",
		}
	return {"can_buy": "no", "cta_label": "Call for Price", "cta_href": f"tel:{PHONE}", "price_formatted": ""}


@frappe.whitelist(allow_guest=True)
def product_cta(price=None):
	return buy_fields(price)


def _current_price(item_code):
	from storekit.webshop_functions.items import ProductQuery

	row = frappe.db.get_value(
		"Item",
		item_code,
		[
			"item_code",
			"has_variants",
			"stock_uom",
			"image",
			"custom_route",
			"custom_publish_on_website",
			"disabled",
			"is_sales_item",
		],
		as_dict=True,
	)
	if not row or not row.custom_publish_on_website or row.disabled or not row.is_sales_item:
		return None
	ProductQuery().get_item_details(row)
	return frappe.utils.flt(row.price_list_rate)


def assert_can_add(item_code, qty):
	"""Server-side guard for update_cart: no hidden items, no unpriced items."""
	if frappe.utils.flt(qty) <= 0:
		return
	price = _current_price(item_code)
	if price is None:
		frappe.throw("This product is not available to order online.")
	if price <= 0:
		if _guest_prices_hidden():
			frappe.throw("Please log in to see trade prices and order online.")
		frappe.throw("This product is priced on request. Please call us on +44 121 326 7733.")


def block_zero_price_web_order(doc, method=None):
	"""Sales Order before_insert: a web order may not contain a £0.00 line."""
	if doc.get("order_type") != "Shopping Cart":
		return
	bad = [d.item_code for d in doc.get("items") or [] if frappe.utils.flt(d.rate) <= 0]
	if bad:
		frappe.throw(
			"These items have no price and cannot be ordered online: "
			+ ", ".join(bad)
			+ ". Please call us on +44 121 326 7733."
		)
