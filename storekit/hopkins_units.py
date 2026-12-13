"""Hopkins trade units (Each / Pack / Meter) and product spec/download tables.

bench --site hopkins.localhost execute storekit.hopkins_units.setup_units --kwargs "{'apply': 1}"
bench --site hopkins.localhost execute storekit.hopkins_units.export_unit_candidates
bench --site hopkins.localhost execute storekit.hopkins_units.setup_spec_tables --kwargs "{'apply': 1}"
"""
import csv
import re

import frappe

# selling unit -> text shown after the price
UNIT_LABELS = {
    "Each": "each",
    "Nos": "each",
    "Unit": "each",
    "Pack": "per pack",
    "Box": "per box",
    "Meter": "per metre",
    "Metre": "per metre",
    "Kg": "per kg",
    "Pair": "per pair",
    "Set": "per set",
}


def unit_label(item_code=None, stock_uom=None):
    """Trade wording for a product's price: 'each', 'per pack', 'per metre'..."""
    uom = None
    if item_code:
        uom = frappe.db.get_value("Item", item_code, "sales_uom", cache=True)
    uom = uom or stock_uom or ""
    if not uom:
        return ""
    return UNIT_LABELS.get(uom, "per " + uom.lower())


def _ensure_uom(name, log, apply):
    if frappe.db.exists("UOM", name):
        log.append(f"UOM {name}: already exists")
        return
    log.append(f"UOM {name}: create")
    if apply:
        frappe.get_doc({"doctype": "UOM", "uom_name": name, "must_be_whole_number": 0 if name == "Meter" else 1, "enabled": 1}).insert(ignore_permissions=True)


def setup_units(apply=0):
    """Create Each and Pack, then give every 'Nos' product the selling unit Each (1 Nos = 1 Each)."""
    apply = int(apply)
    log = []
    for name in ("Each", "Pack", "Meter"):
        _ensure_uom(name, log, apply)
    items = frappe.db.sql(
        """select name from `tabItem` where stock_uom='Nos' and ifnull(sales_uom, '') in ('', 'Nos')""",
        pluck=True,
    )
    have_each = set(
        frappe.db.sql(
            """select parent from `tabUOM Conversion Detail` where parenttype='Item' and uom='Each'""",
            pluck=True,
        )
    )
    need_row = [i for i in items if i not in have_each]
    log.append(f"Items with stock unit Nos to switch selling unit to Each: {len(items)} (conversion rows to add: {len(need_row)})")
    if apply and items:
        max_idx = dict(
            frappe.db.sql(
                """select parent, max(idx) from `tabUOM Conversion Detail` where parenttype='Item' group by parent"""
            )
        )
        now = frappe.utils.now()
        user = frappe.session.user
        rows = [
            (frappe.generate_hash(length=10), now, now, user, user, 0, (max_idx.get(i) or 0) + 1,
             i, "uoms", "Item", "Each", 1.0)
            for i in need_row
        ]
        frappe.db.bulk_insert(
            "UOM Conversion Detail",
            fields=["name", "creation", "modified", "modified_by", "owner", "docstatus", "idx",
                    "parent", "parentfield", "parenttype", "uom", "conversion_factor"],
            values=rows,
            chunk_size=2000,
        )
        for chunk_start in range(0, len(items), 1000):
            chunk = items[chunk_start:chunk_start + 1000]
            frappe.db.sql(
                "update `tabItem` set sales_uom='Each' where name in %(names)s", {"names": tuple(chunk)}
            )
        frappe.db.commit()
        frappe.clear_cache()
    print(("APPLIED" if apply else "DRY RUN"))
    for line in log:
        print(" -", line)


PACK_RE = re.compile(r"(\b\d+\s*(pk|pkt|pack|packs)\b|\bpack of\b|\bbox of\b|\bbag of\b|\bx\s?\d{2,}\b|\bp\.?\s?pkt\b|\b\d+\s*per\s*(pack|pkt|box|bag)\b)", re.I)
METRE_RE = re.compile(r"(\bper\s*(m|mtr|metre|meter)\b|\bcut\s*to\s*length\b|\boff\s*the\s*roll\b|\bby\s*the\s*metre\b|/\s*(m|mtr|metre)\b)", re.I)


def export_unit_candidates():
    """CSV of products whose names suggest Pack or Meter, for Hopkins to confirm. Nothing is changed."""
    rows = frappe.db.sql("select name, item_name, item_group, stock_uom, sales_uom from `tabItem` order by item_name", as_dict=True)
    out = []
    for r in rows:
        name = r.item_name or ""
        m = PACK_RE.search(name)
        if m:
            out.append([r.name, name, r.item_group, r.sales_uom or r.stock_uom, "Pack", f"name contains '{m.group(0).strip()}'", ""])
            continue
        m = METRE_RE.search(name)
        if m:
            out.append([r.name, name, r.item_group, r.sales_uom or r.stock_uom, "Meter", f"name contains '{m.group(0).strip()}'", ""])
    path = frappe.get_site_path("public", "files", "hopkins-unit-candidates.csv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["Item Code", "Item Name", "Item Group", "Current Selling Unit", "Suggested Unit", "Why suggested", "Confirm (Each/Pack/Meter)"])
        w.writerows(out)
    print("candidates:", len(out), "pack:", sum(1 for o in out if o[4] == "Pack"), "meter:", sum(1 for o in out if o[4] == "Meter"), "->", path)


def setup_spec_tables(apply=0):
    """Child tables for Technical Specifications and Downloads, added to the Item form."""
    apply = int(apply)
    log = []
    specs = {
        "doctype": "DocType", "name": "Item Technical Specification", "module": "Stock", "custom": 1,
        "istable": 1, "editable_grid": 1,
        "fields": [
            {"fieldname": "specification", "label": "Specification", "fieldtype": "Data", "in_list_view": 1, "reqd": 1, "columns": 4,
             "description": "e.g. Dimensions, Material / Finish, Load rating"},
            {"fieldname": "value", "label": "Value", "fieldtype": "Data", "in_list_view": 1, "reqd": 1, "columns": 6},
        ],
    }
    downloads = {
        "doctype": "DocType", "name": "Item Download", "module": "Stock", "custom": 1,
        "istable": 1, "editable_grid": 1,
        "fields": [
            {"fieldname": "title", "label": "Title", "fieldtype": "Data", "in_list_view": 1, "reqd": 1, "columns": 4},
            {"fieldname": "file_type", "label": "Type", "fieldtype": "Select", "in_list_view": 1, "columns": 2,
             "options": "PDF Datasheet\nCAD Drawing\nInstallation Guide\nOther", "default": "PDF Datasheet"},
            {"fieldname": "file", "label": "File", "fieldtype": "Attach", "in_list_view": 1, "reqd": 1, "columns": 4},
        ],
    }
    for d in (specs, downloads):
        if frappe.db.exists("DocType", d["name"]):
            log.append(f"DocType {d['name']}: already exists")
        else:
            log.append(f"DocType {d['name']}: create (child table)")
            if apply:
                frappe.get_doc(d).insert(ignore_permissions=True)
    fields = [
        {"fieldname": "custom_technical_section", "label": "Technical Specifications & Downloads", "fieldtype": "Section Break",
         "insert_after": "custom_show_stock_quantity", "collapsible": 0},
        {"fieldname": "custom_technical_specifications", "label": "Technical Specifications", "fieldtype": "Table",
         "options": "Item Technical Specification", "insert_after": "custom_technical_section"},
        {"fieldname": "custom_downloads", "label": "Downloads (CAD / PDF datasheets)", "fieldtype": "Table",
         "options": "Item Download", "insert_after": "custom_technical_specifications"},
    ]
    for f in fields:
        if frappe.db.exists("Custom Field", {"dt": "Item", "fieldname": f["fieldname"]}):
            log.append(f"Item field {f['fieldname']}: already exists")
        else:
            log.append(f"Item field {f['fieldname']}: add ({f['fieldtype']})")
    if apply:
        from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
        create_custom_fields({"Item": fields}, update=True)
        frappe.db.commit()
        frappe.clear_cache(doctype="Item")
    print(("APPLIED" if apply else "DRY RUN"))
    for line in log:
        print(" -", line)


def tab_test(mode="add", item="NSJ43523"):
    """Temporary TEST rows on the test product to check the tabs; mode='remove' deletes them."""
    doc = frappe.get_doc("Item", item)
    if mode == "add":
        doc.set("custom_technical_specifications", [
            {"specification": "TEST Dimensions", "value": "TEST 20 x 10 mm"},
            {"specification": "TEST Material / Finish", "value": "TEST Brass"},
        ])
        doc.set("custom_downloads", [{"title": "TEST Datasheet", "file_type": "PDF Datasheet", "file": "/files/hopkins.webp"}])
    else:
        doc.set("custom_technical_specifications", [])
        doc.set("custom_downloads", [])
    doc.flags.ignore_validate = True
    doc.flags.ignore_permissions = True
    doc.save()
    frappe.db.commit()
    print(mode, "specs", len(doc.custom_technical_specifications), "downloads", len(doc.custom_downloads))
