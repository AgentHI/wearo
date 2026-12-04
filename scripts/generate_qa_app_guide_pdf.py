#!/usr/bin/env python3
"""Generate a lightweight, dependency-free QA application guide PDF."""

from __future__ import annotations

from datetime import date
from pathlib import Path


OUTPUT = Path("docs/qa/Wearo_QA_App_Guide.pdf")
PAGE_W, PAGE_H = 595, 842  # A4 portrait in PDF points


def pdf_escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class Page:
    def __init__(self) -> None:
        self.commands: list[str] = []

    def text(self, x: float, y: float, value: str, size: float = 10, font: str = "F1", color: tuple[float, float, float] = (0.15, 0.11, 0.16)) -> None:
        r, g, b = color
        self.commands.append(f"BT /{font} {size} Tf {r:.3f} {g:.3f} {b:.3f} rg 1 0 0 1 {x:.1f} {y:.1f} Tm ({pdf_escape(value)}) Tj ET")

    def rect(self, x: float, y: float, w: float, h: float, *, fill: tuple[float, float, float] | None = None, stroke: tuple[float, float, float] | None = None, width: float = 1) -> None:
        items = ["q"]
        if fill:
            items.append(f"{fill[0]:.3f} {fill[1]:.3f} {fill[2]:.3f} rg")
        if stroke:
            items.append(f"{stroke[0]:.3f} {stroke[1]:.3f} {stroke[2]:.3f} RG {width:.2f} w")
        action = "B" if fill and stroke else "f" if fill else "S"
        items.append(f"{x:.1f} {y:.1f} {w:.1f} {h:.1f} re {action} Q")
        self.commands.append(" ".join(items))

    def line(self, x1: float, y1: float, x2: float, y2: float, *, color=(0.23, 0.09, 0.27), width=1.2) -> None:
        self.commands.append(f"q {color[0]:.3f} {color[1]:.3f} {color[2]:.3f} RG {width:.2f} w {x1:.1f} {y1:.1f} m {x2:.1f} {y2:.1f} l S Q")

    def arrow(self, x1: float, y1: float, x2: float, y2: float, *, color=(0.23, 0.09, 0.27)) -> None:
        self.line(x1, y1, x2, y2, color=color)
        dx, dy = x2 - x1, y2 - y1
        length = max((dx * dx + dy * dy) ** 0.5, 1)
        ux, uy = dx / length, dy / length
        px, py = -uy, ux
        left = (x2 - 8 * ux + 3.5 * px, y2 - 8 * uy + 3.5 * py)
        right = (x2 - 8 * ux - 3.5 * px, y2 - 8 * uy - 3.5 * py)
        self.line(left[0], left[1], x2, y2, color=color)
        self.line(right[0], right[1], x2, y2, color=color)

    def content(self) -> bytes:
        return "\n".join(self.commands).encode("latin-1")


INK = (0.15, 0.11, 0.16)
PLUM = (0.23, 0.09, 0.27)
MAUVE = (0.44, 0.40, 0.46)
GOLD = (0.79, 0.64, 0.42)
IVORY = (0.98, 0.97, 0.95)
LILAC = (0.94, 0.91, 0.95)
GREEN = (0.12, 0.42, 0.26)


def wrap(value: str, max_chars: int) -> list[str]:
    words, lines, line = value.split(), [], ""
    for word in words:
        candidate = f"{line} {word}".strip()
        if line and len(candidate) > max_chars:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


def paragraph(page: Page, x: float, y: float, value: str, *, width: int = 78, size: float = 10, leading: float = 14, color=INK) -> float:
    for line in wrap(value, width):
        page.text(x, y, line, size=size, color=color)
        y -= leading
    return y


def heading(page: Page, title: str, subtitle: str, page_number: int) -> None:
    page.rect(0, 790, PAGE_W, 52, fill=PLUM)
    page.text(36, 810, title, size=19, font="F2", color=(1, 1, 1))
    page.text(36, 795, subtitle, size=8.5, color=(0.95, 0.91, 0.96))
    page.text(535, 795, f"{page_number} / 7", size=8.5, color=(0.95, 0.91, 0.96))


def box(page: Page, x: float, y: float, w: float, h: float, title: str, body: list[str], *, fill=LILAC, title_color=PLUM) -> None:
    page.rect(x, y, w, h, fill=fill, stroke=(0.80, 0.76, 0.81), width=0.7)
    page.text(x + 10, y + h - 19, title, size=10, font="F2", color=title_color)
    current = y + h - 34
    for line in body:
        page.text(x + 10, current, line, size=8.3, color=INK)
        current -= 11


def page_cover() -> Page:
    page = Page()
    page.rect(0, 0, PAGE_W, PAGE_H, fill=IVORY)
    page.rect(0, 628, PAGE_W, 214, fill=PLUM)
    page.text(46, 766, "Wearo QA", size=32, font="F2", color=(1, 1, 1))
    page.text(46, 726, "Application Guide", size=32, font="F2", color=(1, 1, 1))
    page.text(48, 691, "Read this before executing the QA workbook.", size=12, color=(0.95, 0.91, 0.96))
    page.rect(46, 647, 158, 5, fill=GOLD)
    page.text(46, 594, "Purpose", size=12, font="F2", color=PLUM)
    y = paragraph(page, 46, 573, "This guide explains the seven QA application surfaces, who uses each one, how sessions and data move between them, and the recommended test order.", width=76, size=11, leading=16)
    page.text(46, y - 20, "Included in the QA workbook", size=12, font="F2", color=PLUM)
    checklist = [
        "Signup & Business - business owner workspace and multi-store controls",
        "Store - store-administrator team, QR and campaign controls",
        "Store Agent - staff mobile workspace for customer allowances",
        "B2B2C and B2C - store-linked and direct consumer try-on flows",
        "Super Admin - platform operations, pricing, providers and governance",
        "Cost Lab - independent model evaluation and production promotion",
    ]
    current = y - 45
    for item in checklist:
        page.rect(48, current - 3, 6, 6, fill=GOLD)
        page.text(65, current - 2, item, size=10)
        current -= 25
    page.rect(46, 170, 503, 78, fill=(1, 1, 1), stroke=(0.85, 0.82, 0.86), width=0.8)
    page.text(62, 220, "QA start rule", size=11, font="F2", color=PLUM)
    paragraph(page, 62, 201, "First create the required test identities and business/store configuration. Then run the workbook in the order shown on page 4. Use the Entry URL at the top of each test-case tab, record a PASS/FAIL/BLOCKED status, and create an Issue Log row for every failure.", width=82, size=9.5, leading=13)
    page.text(46, 72, f"Generated {date.today().isoformat()}  |  Source: current Wearo web routes and Cost Lab service", size=8.5, color=MAUVE)
    return page


def page_system_map() -> Page:
    page = Page()
    heading(page, "How the applications fit together", "Role-based shells share platform services; Cost Lab has separate authentication.", 2)
    page.text(38, 758, "System map", size=12, font="F2", color=PLUM)
    # App boxes
    box(page, 36, 645, 160, 70, "Business Workspace", ["/business", "Owner: setup, stores, billing,", "settings and analytics"], fill=(1, 1, 1))
    box(page, 220, 645, 150, 70, "Store Admin", ["/store", "Store: agents, QR, ads,", "daily store metrics"], fill=(1, 1, 1))
    box(page, 394, 645, 160, 70, "Store Agent", ["/agent/{business}?key=...", "Staff: view/add customer", "try-on allowance"], fill=(1, 1, 1))
    box(page, 36, 500, 160, 76, "B2B2C Shop", ["/shop/{business}/{store}?key=...", "Customer enters from store", "QR / public shop link"], fill=(1, 1, 1))
    box(page, 220, 500, 150, 76, "Consumer PWA", ["/app", "Customer: profile, try-on,", "looks, payments, privacy"], fill=(1, 1, 1))
    box(page, 394, 500, 160, 76, "Super Admin", ["/admin", "Platform: businesses, pricing,", "payments, controls, audit"], fill=(1, 1, 1))
    box(page, 198, 305, 200, 88, "Wearo platform services", ["Identity and sessions | API | private media", "Try-on orchestration | payments | notifications", "Business / store attribution | audit records"], fill=(0.96, 0.92, 0.97), title_color=PLUM)
    box(page, 36, 165, 210, 88, "Cost Lab", ["/admin/cost-lab", "Independent login; providers, models,", "datasets, benchmarks, final checks"], fill=(1, 1, 1))
    box(page, 350, 165, 204, 88, "Production model releases", ["Promoted Cost Lab models and pricing", "feed the production routing / cost", "information shown to Super Admin"], fill=(1, 1, 1))
    # Relationships
    page.arrow(196, 680, 220, 680)
    page.arrow(370, 680, 394, 680)
    page.arrow(116, 645, 116, 576)
    page.arrow(196, 538, 220, 538)
    page.arrow(470, 645, 470, 576)
    for x, y in [(116, 500), (295, 500), (470, 500), (295, 645), (295, 393)]:
        page.arrow(x, y, 295, 393 if y > 400 else 393)
    page.arrow(246, 210, 350, 210)
    page.arrow(452, 253, 452, 500)
    page.text(54, 438, "Store QR launches B2B2C entry; customer identity/profile then continues in Consumer PWA.", size=8.5, color=MAUVE)
    page.text(54, 116, "Important: Super Admin can operate platform controls but does not use Cost Lab credentials. Cost Lab promotion is the controlled path for a model to become production-eligible.", size=8.5, color=MAUVE)
    return page


def app_detail(page: Page, x: float, y: float, w: float, h: float, title: str, role: str, purpose: str, actions: str, qa_focus: str) -> None:
    page.rect(x, y, w, h, fill=(1, 1, 1), stroke=(0.80, 0.76, 0.81), width=0.7)
    page.rect(x, y + h - 27, w, 27, fill=LILAC)
    page.text(x + 12, y + h - 18, title, size=11, font="F2", color=PLUM)
    cursor = y + h - 43
    fields = [("Who uses it", role), ("What it does", purpose), ("Key actions", actions), ("QA focus", qa_focus)]
    for label, value in fields:
        page.text(x + 12, cursor, f"{label}: ", size=8.1, font="F2", color=PLUM)
        lines = wrap(value, 74)
        for index, line in enumerate(lines):
            page.text(x + 76 if index == 0 else x + 12, cursor, line, size=8.1, color=INK)
            cursor -= 10.5
        cursor -= 2


def page_app_details_retail() -> Page:
    page = Page()
    heading(page, "What each retail app does", "These are the customer-facing and business-operation applications in the QA workbook.", 3)
    page.text(36, 758, "Read these descriptions before following the test sequence.", size=10, color=MAUVE)
    app_detail(page, 36, 602, 523, 128, "1. Signup & Business Workspace", "Business owner / organization administrator.", "Creates and manages the business workspace. It is the owner view for onboarding, operating profile, company logo, stores, agents, analytics, billing, policies and support cases.", "Verify owner contacts; create/edit stores; view customer and usage insights; manage business-level try-on availability and token/billing information.", "Owner-only authorization, OTP/contact changes, store isolation, billing audit trail, pause/cancel behavior and settings retention.")
    app_detail(page, 36, 450, 523, 128, "2. Store Admin", "Administrator of one physical store.", "Runs one store within a business. It provides the store's daily operational dashboard, customer QR/public URL, agent management and optional customer-area advertisements.", "Sign in by assigned email/mobile; add/edit/remove agents; download QR poster; manage active store advertisement cards.", "Store-scoped access, agent ownership, QR resolves to correct store, ad dates/activation and safe delete behavior.")
    app_detail(page, 36, 298, 523, 128, "3. Store Agent", "In-store staff member assigned to a business/store.", "A lightweight mobile workspace used while assisting shoppers. The agent shares the business QR and checks or adds a customer's allocated try-ons.", "OTP sign-in through a business-specific URL; show QR; look up a mobile; view used/remaining allowance; add a controlled number of try-ons.", "Business/key scope, OTP cooldown, invalid mobile handling, 1-100 allowance boundaries, no double-add and paused/cancelled business behavior.")
    app_detail(page, 36, 146, 523, 128, "4. B2B2C Store-linked Customer Experience", "Customer starting from a retailer's QR or public shop link.", "The same consumer product experience, but launched in store context. It creates a sponsored session so activity is correctly attributed to the business and store.", "Use QR/shop link; sign in; create/use private consumer profile; upload wearable; generate result; see store-approved ad; clear/leave the store context.", "Attribution to the right store, sponsored allowance, active ad date, session clear, stale URL/back-button privacy and cross-store isolation.")
    return page


def page_app_details_platform() -> Page:
    page = Page()
    heading(page, "What each platform app does", "These are the consumer, platform-operations and model-governance applications in the QA workbook.", 4)
    page.text(36, 758, "Consumer data is private; platform and model controls must stay fully auditable.", size=10, color=MAUVE)
    app_detail(page, 36, 565, 523, 155, "5. B2C Consumer PWA", "Direct consumer using Wearo outside a store link.", "A private personal try-on app. It holds the user's account, profile photos/consent, wearable upload, generated looks, purchased try-on balance, optional Google Drive backup and deletion lifecycle.", "Email/mobile OTP; profile/camera/gallery; upload wearable; start/resume a generation; inspect/delete looks; buy packages; connect Drive; cancel/delete account.", "Consent and preflight before charge, idempotent render/payment behavior, result privacy, failed-render recredit, history/media expiry and account deletion.")
    app_detail(page, 36, 382, 523, 155, "6. Super Admin", "Authorized Wearo platform administrator.", "Controls and observes the whole Wearo platform. It manages organization status, subscriptions, pricing, B2C/B2B payments, notifications, operational pause controls, service health and immutable audit history.", "Admin password sign-in; filter platform analytics; manage business/customer support; publish prices/packages; pause/resume scopes; review payments; publish templates; check services/audit.", "Strict administrator authorization, required reasons/confirmations, exact payment/credit reconciliation, safe HTML notification preview, no private customer images in operations, immutable audit events.")
    app_detail(page, 36, 199, 523, 155, "7. Cost Lab", "Separate Cost Lab administrator; independent login from Super Admin.", "Evaluates image-generation providers/models before they can be used by production. It records providers, pricing, dataset assets, benchmarks, human final checks and auditable production model releases.", "Configure/validate provider; register model/pricing; generate dataset; benchmark; review/score final checks; promote candidate; set production priority/pricing or retire release.", "Never expose provider secrets, protected assets or credentials; validate job state/cancellation/costs; complete all 12 final outputs; enforce promotion and priority history.")
    page.rect(36, 92, 523, 77, fill=LILAC, stroke=(0.80, 0.76, 0.81), width=0.7)
    page.text(52, 142, "How Super Admin and Cost Lab differ", size=10.5, font="F2", color=PLUM)
    paragraph(page, 52, 124, "Super Admin operates the live business platform. Cost Lab is the controlled technical evaluation path for providers and models. A Cost Lab promotion creates a production model release; Super Admin can view the resulting model/cost information but does not replace Cost Lab's approval workflow.", width=89, size=8.8, leading=12)
    return page


def page_app_matrix() -> Page:
    page = Page()
    heading(page, "Application guide", "Quick reference after reading each application's detailed description.", 5)
    page.text(36, 758, "Apps, roles and entry points", size=12, font="F2", color=PLUM)
    columns = [36, 135, 244, 385]
    widths = [96, 106, 138, 174]
    headers = ["App", "Primary role", "Entry point", "QA focus"]
    page.rect(36, 726, 523, 24, fill=PLUM)
    for x, title in zip(columns, headers):
        page.text(x + 5, 735, title, size=8.7, font="F2", color=(1, 1, 1))
    rows = [
        ("Signup & Business", "Business owner", "/business/signup", "Workspace registration, verification, stores, billing, settings, customer insights."),
        ("Store", "Store administrator", "/store", "Store team, QR/customer link, daily metrics and store advertisements."),
        ("Store Agent", "Store agent", "/agent/{business}?key=...", "Mobile OTP, QR invitation, customer balance and allowance additions."),
        ("B2B2C", "Store customer", "/shop/{business}/{store}?key=...", "Store-attributed consumer flow, sponsored session, ads and privacy isolation."),
        ("B2C", "Direct consumer", "/app/sign-in", "Account/profile, wearable upload, try-on, history, payment, Drive and deletion."),
        ("Super Admin", "Platform administrator", "/admin", "Platform metrics, businesses, pricing, payments, notifications, health and audit."),
        ("Cost Lab", "Cost Lab administrator", "/admin/cost-lab", "Provider/model setup, datasets, benchmarks, human checks and promotion."),
    ]
    y = 726
    for index, row in enumerate(rows):
        y -= 68
        page.rect(36, y, 523, 68, fill=(1, 1, 1) if index % 2 == 0 else IVORY, stroke=(0.87, 0.84, 0.88), width=0.5)
        values = [(row[0], 14), (row[1], 15), (row[2], 20), (row[3], 29)]
        for x, (value, chars) in zip(columns, values):
            ty = y + 50
            for line in wrap(value, chars):
                page.text(x + 5, ty, line, size=8.1, color=INK)
                ty -= 10
    page.rect(36, 180, 523, 72, fill=LILAC, stroke=(0.80, 0.76, 0.81), width=0.6)
    page.text(50, 230, "Session and data boundary reminders", size=10, font="F2", color=PLUM)
    paragraph(page, 50, 212, "Business, Store, Agent and Consumer sessions are separate role-based experiences. B2B2C starts from a business/store link and must not expose a previous shopper after clear, back or refresh. Cost Lab uses a separate login/cookie and is the controlled model-evaluation surface.", width=86, size=8.6, leading=11)
    return page


def page_test_order() -> Page:
    page = Page()
    heading(page, "Recommended QA execution flow", "Build the test environment first; then run flows that depend on it.", 6)
    page.text(36, 758, "Suggested sequence", size=12, font="F2", color=PLUM)
    steps = [
        ("1", "Prepare accounts and services", "Confirm API, worker, database and required provider/payment test setup. Create Super Admin and Cost Lab credentials. Use local OTP configuration only in the approved local environment."),
        ("2", "Establish platform and model controls", "Run Super Admin sign-in and core controls. In Cost Lab, configure providers/models only with non-production test credentials, then validate, benchmark and promote only approved test candidates."),
        ("3", "Create business and stores", "Complete Signup & Business. Create a business owner, at least two stores, store administrators, an agent per store, logo and QR/public shop links."),
        ("4", "Verify store and agent operations", "Test Store administration, agent CRUD, QR poster and ads. Test the Agent app with the business-specific agent URL and a known consumer mobile."),
        ("5", "Run B2B2C end-to-end", "Scan/open Store A link, sign in as a consumer, create profile/consent, complete a try-on and clear the flow. Verify attribution and that Store B / old links cannot reveal Store A session data."),
        ("6", "Run direct B2C end-to-end", "Use a separate consumer where possible. Test profile, preflight, generation, history, payment state, Google Drive behavior and account cancellation/deletion flow."),
        ("7", "Reconcile and report", "Use dashboard/admin reports to reconcile allowed actions, credits and results. Mark workbook status, capture evidence and log every failure in Issue Log."),
    ]
    y = 704
    for number, title, body in steps:
        page.rect(42, y - 9, 27, 27, fill=GOLD)
        page.text(52, y, number, size=12, font="F2", color=PLUM)
        page.text(84, y + 3, title, size=10.5, font="F2", color=PLUM)
        paragraph(page, 84, y - 12, body, width=77, size=8.7, leading=11)
        if number != "7":
            page.arrow(55, y - 42, 55, y - 59, color=GOLD)
        y -= 82
    page.rect(36, 98, 523, 53, fill=(1, 1, 1), stroke=(0.85, 0.82, 0.86), width=0.6)
    page.text(50, 130, "Do not treat a client success message as payment or credit proof.", size=9.5, font="F2", color=PLUM)
    page.text(50, 113, "For payments, allowances, render failure and cancellation, validate the final authoritative ledger/status after refresh.", size=8.7, color=INK)
    return page


def page_readiness() -> Page:
    page = Page()
    heading(page, "QA readiness checklist", "Use this page as the hand-off checklist before test execution begins.", 7)
    page.text(36, 758, "Required test setup", size=12, font="F2", color=PLUM)
    left = [
        "QA build URL and release/version recorded in workbook Summary.",
        "At least one Super Admin and one Cost Lab Admin account are available.",
        "A business owner with two stores is provisioned.",
        "Each store has a Store Admin and at least one Store Agent.",
        "Working Agent URL and public Shop/QR links are supplied with real values.",
        "At least two test consumers are available for cross-account/privacy checks.",
        "Test payment/provider credentials are approved and clearly isolated from production.",
        "Worker/background jobs and private-media cleanup are running or their known state is documented.",
    ]
    y = 723
    for item in left:
        page.rect(40, y - 3, 8, 8, stroke=PLUM, width=1)
        paragraph(page, 60, y, item, width=70, size=9.3, leading=12)
        y -= 54
    page.rect(332, 292, 227, 430, fill=IVORY, stroke=(0.85, 0.82, 0.86), width=0.7)
    page.text(348, 690, "How to use the workbook", size=11, font="F2", color=PLUM)
    guide = [
        ("1", "Open the matching tab and use the clickable QA application link at the top."),
        ("2", "Execute the defined steps with the stated role and test data."),
        ("3", "Set Execution Status to PASS, FAIL, BLOCKED or N/A."),
        ("4", "For every failure, add an Issue Log row and paste its Issue ID back into the test case."),
        ("5", "Attach a screenshot/video/log link as evidence. Do not attach raw customer media."),
        ("6", "Use QA Summary for live totals and release decision notes."),
    ]
    gy = 650
    for num, body in guide:
        page.rect(350, gy - 4, 18, 18, fill=PLUM)
        page.text(356, gy + 1, num, size=8.5, font="F2", color=(1, 1, 1))
        paragraph(page, 379, gy + 3, body, width=28, size=8.4, leading=11)
        gy -= 59
    page.rect(36, 102, 523, 88, fill=(1, 1, 1), stroke=(0.85, 0.82, 0.86), width=0.7)
    page.text(51, 164, "High-risk checks to complete before sign-off", size=10.5, font="F2", color=PLUM)
    high_risk = "Role/tenant isolation; OTP/session logout; duplicate render/payment protection; allowance/credit recredit; private-media deletion and stale-link denial; pause/cancel controls; provider secret handling; Cost Lab promotion and production-model priority audit."
    paragraph(page, 51, 145, high_risk, width=93, size=9, leading=12)
    page.text(36, 66, "Companion file: Wearo_QA_Test_Cases.xlsx", size=8.5, color=MAUVE)
    return page


def create_pdf(pages: list[Page]) -> None:
    objects: list[bytes] = []
    # 1 catalog, 2 pages, 3 Helvetica, 4 Helvetica-Bold
    objects.extend([b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"])
    page_object_ids: list[int] = []
    for page in pages:
        stream = page.content()
        content_id = len(objects) + 1
        objects.append(f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream")
        page_id = len(objects) + 1
        page_object_ids.append(page_id)
        objects.append(f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {PAGE_W} {PAGE_H}] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents {content_id} 0 R >>".encode("ascii"))
    kids = " ".join(f"{object_id} 0 R" for object_id in page_object_ids)
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R /PageLayout /SinglePage >>"
    objects[1] = f"<< /Type /Pages /Kids [{kids}] /Count {len(page_object_ids)} >>".encode("ascii")
    result = bytearray(b"%PDF-1.4\n% Wearo QA Guide\n")
    offsets = [0]
    for object_id, obj in enumerate(objects, 1):
        offsets.append(len(result))
        result.extend(f"{object_id} 0 obj\n".encode("ascii"))
        result.extend(obj)
        result.extend(b"\nendobj\n")
    xref = len(result)
    result.extend(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for offset in offsets[1:]:
        result.extend(f"{offset:010d} 00000 n \n".encode("ascii"))
    result.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_bytes(result)


if __name__ == "__main__":
    create_pdf([
        page_cover(), page_system_map(), page_app_details_retail(), page_app_details_platform(),
        page_app_matrix(), page_test_order(), page_readiness(),
    ])
    print(f"Created {OUTPUT}")
