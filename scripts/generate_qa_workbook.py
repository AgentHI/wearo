#!/usr/bin/env python3
"""Create a QA execution workbook for the Wearo applications.

This module purposely uses only the Python standard library so it can run in
the repository's minimal development environment.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape
import zipfile


OUTPUT = Path("docs/qa/Wearo_QA_Test_Cases.xlsx")
STATUS_VALUES = ["Not Run", "PASS", "FAIL", "BLOCKED", "N/A"]
PRIORITIES = ["P0 - Critical", "P1 - High", "P2 - Medium", "P3 - Low"]

CASE_HEADERS = [
    "Test Case ID", "Module", "Feature", "Scenario / Test Case",
    "Preconditions / Test Data", "Test Steps", "Expected Result", "Priority",
    "Test Type", "Execution Status", "Actual Result", "Issue ID",
    "Evidence / Screenshot Link", "Tester", "Test Date", "Remarks",
]
ISSUE_HEADERS = [
    "Issue ID", "Linked Test Case ID", "Module", "Title / Summary", "Description / Steps to Reproduce",
    "Expected Result", "Actual Result", "Severity", "Priority", "Status", "Environment / Build",
    "Reported By", "Reported Date", "Assigned To", "Retest Result", "Evidence Link", "Remarks",
]


def tc(feature, scenario, expected, *, data="", steps="", priority="P1 - High", test_type="Functional"):
    return {
        "feature": feature,
        "scenario": scenario,
        "data": data,
        "steps": steps or f"1. Open the {feature} screen.\n2. Perform the action described in the scenario.\n3. Observe the result and refresh/reopen where relevant.",
        "expected": expected,
        "priority": priority,
        "type": test_type,
    }


BUSINESS = [
    tc("Business sign-up", "Open the create-workspace page from the public business landing page.", "The sign-up page loads with business name, email/mobile verification, profile, country, logo, invoice, terms and submit controls."),
    tc("Business sign-up", "Submit the form with every mandatory field blank.", "Inline validation prevents submission and identifies all mandatory inputs.", data="Blank form", priority="P0 - Critical", test_type="Negative"),
    tc("Business sign-up", "Enter an invalid work-email format and request an email OTP.", "The invalid email is rejected; no OTP request is sent.", data="invalid-email", test_type="Negative"),
    tc("Business sign-up", "Enter a valid email and request an email OTP.", "A verification challenge is created and the email-code input is enabled without exposing account existence."),
    tc("Business sign-up", "Verify the email with a valid, unexpired OTP.", "Email verification is recorded and the UI confirms the verified state."),
    tc("Business sign-up", "Verify email with an invalid, expired, reused, or rate-limited OTP.", "Verification fails safely with actionable feedback; no workspace is created.", data="Invalid / expired / reused OTP", priority="P0 - Critical", test_type="Negative"),
    tc("Business sign-up", "Request and verify the primary-mobile OTP using a valid mobile number.", "Mobile verification succeeds and is shown independently of email verification."),
    tc("Business sign-up", "Try to create a workspace when only one of email or mobile is verified.", "Creation is blocked until both required verification checks pass.", priority="P0 - Critical", test_type="Negative"),
    tc("Business sign-up", "Select each business type (Boutique, Clothing retailer, Jewellery retailer, Enterprise chain, Other).", "Relevant guidance changes and the chosen operating profile is saved with the workspace."),
    tc("Business sign-up", "Enter a country code outside the allowed two-character format.", "Validation prevents submission and preserves other entered values.", data="INX / blank", test_type="Negative"),
    tc("Business sign-up", "Upload a PNG, JPEG, and WebP logo within the stated size limit.", "Each supported logo uploads successfully and is available for QR poster branding."),
    tc("Business sign-up", "Upload an unsupported file type or a logo larger than 2 MB.", "The upload is rejected with a clear error and no invalid asset is retained.", data="PDF / GIF / >2 MB file", test_type="Negative"),
    tc("Business sign-up", "Select tax-ready invoices and complete invoice fields.", "Invoice fields appear; valid legal name, tax identifier/address details are included in the created billing profile."),
    tc("Business sign-up", "Select tax-ready invoices but omit required applicable invoice data.", "The form identifies missing information and cannot submit.", test_type="Negative"),
    tc("Business sign-up", "Attempt workspace creation without accepting beta terms/privacy commitments.", "Submission is blocked and consent is not assumed.", priority="P0 - Critical", test_type="Negative"),
    tc("Business sign-up", "Create a workspace with valid verified data.", "Exactly one business workspace is created, success confirmation is shown, and the user is directed to sign in."),
    tc("Business sign-in", "Sign in with the verified email, request OTP, then enter a valid code.", "Authenticated owner session opens the correct workspace."),
    tc("Business sign-in", "Sign in with the verified mobile and a valid OTP.", "Authenticated owner session opens the same workspace."),
    tc("Business sign-in", "Use a bad/expired OTP or submit before requesting a code.", "Sign-in is denied without creating a session.", priority="P0 - Critical", test_type="Negative"),
    tc("Workspace dashboard", "Open the dashboard while signed in.", "Usage, capacity, customer activity, customer-category and readiness panels load without exposing private customer images."),
    tc("Workspace dashboard", "Change reporting period to today, week, month and valid custom dates.", "Metrics update for the selected date range and labels reflect the selection."),
    tc("Workspace dashboard", "Use an invalid custom date range (from after to).", "The range is rejected or handled with clear feedback; incorrect metrics are not shown.", test_type="Negative"),
    tc("Workspace dashboard", "Filter lifetime audience by All stores and an individual store.", "Counts update for the selected store and the context label identifies the active scope."),
    tc("Customers", "Search customer activity using a known store-linked mobile number.", "Matching customer(s) show mobile, classification/age labels and successful try-on count only."),
    tc("Customers", "Search with an unknown/invalid mobile and clear search.", "A safe empty result message is shown; Clear restores the unfiltered paginated list.", test_type="Negative"),
    tc("Customers", "Navigate customer pagination at first, middle and final pages.", "Previous/Next are correctly enabled and rows/page label update without duplication."),
    tc("Store management", "Add a store with valid unique name, lowercase code, admin email and international mobile.", "Store is created, appears in directory with Active status and correct administrator details."),
    tc("Store management", "Add a store with duplicate/invalid code or malformed admin contacts.", "Creation is rejected with an actionable error and no partial store is created.", data="Duplicate code; uppercase/space code; invalid email/mobile", priority="P0 - Critical", test_type="Negative"),
    tc("Store management", "Edit a store's name and administrator contact details.", "The selected store loads correct existing values; saved values persist after refresh."),
    tc("Store management", "Cancel store creation/edit.", "The page returns to the directory without saving changes."),
    tc("Agent governance", "Open the business agent link panel and copy the business-specific agent URL.", "The URL is loaded, copied successfully, and is usable only for the corresponding workspace."),
    tc("Agent governance", "Move an existing agent to another store using the transfer dialog.", "Destination choices are valid; confirmation transfers the agent once and both store counts/listings update."),
    tc("Agent governance", "Close/cancel transfer or submit without a destination.", "No transfer occurs and the agent remains assigned to the original store.", test_type="Negative"),
    tc("Billing / plans", "Select Pilot, Launch and Scale plan actions.", "The selected/evaluation action is accurately disclosed; no payment method, subscription, or charge is created without server-verified checkout."),
    tc("Billing / plans", "Review plan usage, action rate and recredit policy with an authenticated business.", "Values load for the active tenant; unavailable data is clearly marked and does not imply debit."),
    tc("Billing / tokens", "Filter token transaction history by category and date range, then download CSV.", "Results and downloaded CSV match the filters and reconcile purchases, consumption, refunds and expiry."),
    tc("Billing / tokens", "Initiate a supported token top-up and complete payment provider confirmation.", "Tokens are credited only after verified gateway confirmation; duplicate/failed callbacks do not create duplicate credits.", priority="P0 - Critical", test_type="Integration"),
    tc("Billing / purchase confirmation", "Complete a successful platform-fee, prepaid try-on, or token purchase with a verified payment callback.", "The purchaser receives one Payment confirmed email with the correct payment amount, purchase description, receipt number and entitlement summary; the confirmed ledger/balance agrees with the email.", priority="P0 - Critical", test_type="Integration"),
    tc("Billing / purchase confirmation", "Cancel, fail, replay, or submit an unverified payment callback after a payment attempt.", "No purchase-confirmation email or entitlement is created for an unverified/failed payment; a duplicate confirmed callback retains one credit and queues at most one confirmation email.", priority="P0 - Critical", test_type="Negative"),
    tc("Billing / service lifecycle", "Use a subscription due in seven days, due today, one day overdue, three days overdue, and seven days overdue; run the daily billing scheduler for each date.", "The correct billing lifecycle email is queued at each milestone: expiry in a week, expiry today and suspension-in-a-week on the due date, existing overdue reminders, and suspended today at seven days overdue. Dates and amount variables are accurate.", priority="P1 - High", test_type="Integration"),
    tc("Billing / service lifecycle", "Run the billing scheduler repeatedly for the same UTC day, including after a process restart.", "Platform invoices and lifecycle notifications remain idempotent: each subscription/milestone/day has one durable queued notification and no duplicate invoice or customer email is created.", priority="P0 - Critical", test_type="Reliability"),
    tc("Billing / service lifecycle", "Settle a due invoice before the scheduler run, or use a subscription outside every lifecycle milestone.", "No incorrect expiry, suspension, or overdue email is queued for a paid/non-matching subscription; scheduled notifications remain scoped to the owning billing recipient.", priority="P1 - High", test_type="Negative"),
    tc("Billing / controls", "Pause try-ons, confirm, then resume them.", "New try-ons are blocked while paused and allowed after resume; existing data remains available."),
    tc("Billing / controls", "Cancel subscription from the confirmation dialog.", "New try-ons are permanently blocked; cancellation does not delete business/user/profile/result data."),
    tc("Business settings", "Save valid billing/tax profile changes with a reason.", "Changes persist and the sensitive-action audit records the change."),
    tc("Business settings", "Change operating profile, image retention and default try-on allowance with required reasons.", "Valid values save, settings are reflected after reload, and invalid limits/reason omissions are rejected.", data="Retention 1/7/14/30; allowance 0–100000", test_type="Boundary"),
    tc("Business settings", "Upload a supported company logo and check store QR poster branding.", "The new logo displays in settings and appears on store QR posters."),
    tc("Business security", "Update owner mobile by SMS OTP and reason.", "Only a valid OTP can update the verified owner mobile; audit history captures the sensitive action.", priority="P0 - Critical"),
    tc("Business security", "Change owner email using codes sent to current and new email.", "Both codes are required; on success email changes and all active admin sessions are signed out."),
    tc("Business support", "Submit Support, Payment dispute and Render quality cases.", "Each case receives a visible trackable record without exposing private media; case list updates."),
    tc("Business support", "Review support data-access grants.", "Only case-bound, time-limited, role-scoped access is displayed; private media is excluded from minimum-data views.", priority="P1 - High", test_type="Security"),
    tc("Business session", "Use Sign out then use browser back/refresh.", "The session is cleared and protected workspace content cannot be recovered without authentication.", priority="P0 - Critical", test_type="Security"),
]

STORE = [
    tc("Store sign-in", "Open /store and request an OTP with the assigned admin email.", "The code step becomes available and a valid OTP opens only that administrator's store workspace."),
    tc("Store sign-in", "Sign in using the assigned international mobile number.", "The store administrator is authenticated to the correct store."),
    tc("Store sign-in", "Use an unrelated email/mobile, invalid OTP, expired OTP, or reused OTP.", "Sign-in is denied safely; no store data or session is exposed.", priority="P0 - Critical", test_type="Negative"),
    tc("Store dashboard", "Open the dashboard for a populated store on the current India date.", "Daily try-on, attempt, provider token/cost, agent and active-agent metrics render for the correct store and date."),
    tc("Store dashboard", "Open the dashboard for a new store with no activity.", "Zero/empty values render gracefully with no broken metrics."),
    tc("Store customer link", "Load the customer URL, open it in a new browser, and copy it.", "The link is store-specific, opens customer onboarding, and Copy URL confirms success."),
    tc("Store customer link", "Download the QR poster and scan it with a device camera.", "The poster downloads and scan resolves to the correct store-linked customer URL."),
    tc("Store agents", "Open agent directory with no agents.", "Empty state provides an Add agent action and identifies the current store."),
    tc("Store agents", "Add an agent using a valid name and E.164 mobile number.", "A new agent appears in the store's agent list and can use the store's business agent link."),
    tc("Store agents", "Add an agent with blank name/mobile, malformed mobile, or duplicate mobile.", "Validation/error prevents an invalid or duplicate agent record.", priority="P1 - High", test_type="Negative"),
    tc("Store agents", "Edit an existing agent name and mobile.", "The editor preloads correct data; changes persist in the list after save/reload."),
    tc("Store agents", "Cancel add/edit form.", "No changes are saved and the directory remains intact."),
    tc("Store agents", "Remove an agent and accept the confirmation.", "The agent immediately loses store access and disappears from the list."),
    tc("Store agents", "Choose Keep agent / close the remove confirmation.", "No agent is removed.", test_type="Negative"),
    tc("Store authorization", "Attempt to access/edit another store's agents using altered routes or IDs.", "Access is denied; no cross-store agent names, mobile numbers, or edits are available.", priority="P0 - Critical", test_type="Security"),
    tc("Store advertisements", "Open Advertisement when advertisements are enabled for the store.", "Navigation is visible and cards, create forms and library load."),
    tc("Store advertisements", "Open a store where advertisements are disabled.", "Advertisement navigation and routes are not available to the store admin.", test_type="Authorization"),
    tc("Advertisement AI creation", "Generate a card using valid title, dates and prompt.", "A generated card is saved, carries AI-generated source label, and appears in the library."),
    tc("Advertisement AI creation", "Submit missing title/prompt/dates or end date before start date.", "Generation is prevented with clear validation; no generation try is consumed for invalid input.", test_type="Negative"),
    tc("Advertisement AI creation", "Regenerate an existing AI card until the three-generation limit.", "Remaining tries are accurately shown; regeneration cannot exceed three attempts."),
    tc("Advertisement upload", "Upload JPEG, PNG and WebP source images with valid title/dates.", "Each image is cropped to the advertised 3:4 output and card is saved with Uploaded and cropped source."),
    tc("Advertisement upload", "Upload unsupported/corrupt image or invalid dates.", "Upload is rejected safely and no incomplete card is listed.", test_type="Negative"),
    tc("Advertisement library", "Edit an AI card title/dates/prompt and save without regenerating.", "Metadata changes persist; the existing card image remains unchanged."),
    tc("Advertisement library", "Activate a valid card for today, then activate another card.", "Only the selected card is marked Active today and customer surface uses the active card."),
    tc("Advertisement library", "Deactivate the active card for today.", "No card is active for that day and no stale active label remains."),
    tc("Advertisement library", "Delete a card and confirm deletion.", "The correct card is permanently removed from library and no longer accessible from its image URL."),
    tc("Advertisement library", "Cancel/close delete confirmation.", "The card remains untouched.", test_type="Negative"),
    tc("Store session", "Sign out then revisit dashboard using Back/refresh.", "Session storage is cleared and protected store data requires sign-in.", priority="P0 - Critical", test_type="Security"),
]

AGENT = [
    tc("Agent launch", "Open an agent URL without required business/key parameters.", "A safe Invalid agent link screen is shown; no sign-in or business data is exposed.", priority="P0 - Critical", test_type="Negative"),
    tc("Agent sign-in", "Open a valid business-specific agent URL and request OTP with an assigned agent mobile.", "OTP request succeeds; code control appears and context remains scoped to the business."),
    tc("Agent sign-in", "Verify a valid OTP as an assigned agent.", "Agent dashboard opens with correct business name, logo/initial and agent greeting."),
    tc("Agent sign-in", "Enter an invalid, expired, reused, or another business's agent OTP.", "No session is created and no business context leaks.", priority="P0 - Critical", test_type="Negative"),
    tc("Agent sign-in", "Use Resend OTP before and after the visible cooldown.", "Resend is disabled/counts down during cooldown and works again after expiry; attempts are rate limited."),
    tc("Agent dashboard", "Open dashboard while business try-ons are ACTIVE.", "Customer QR is rendered, invitation copy is visible, and Manage try-ons opens customer-access screen."),
    tc("Agent dashboard", "Open dashboard when business try-ons are PAUSED or CANCELLED.", "QR/invites are locked with an accurate reason; existing balances may be viewed but granting controls are disabled."),
    tc("Agent dashboard", "Use Manage try-ons then Back.", "Screens switch correctly, focus/scroll are sensible, and no entered customer details are unexpectedly lost."),
    tc("Customer allowance", "Search a known customer's valid mobile number.", "Remaining, allotted and used try-ons display and match the customer account."),
    tc("Customer allowance", "Search an unknown/malformed mobile number.", "Safe validation/not-found feedback is shown; no unrelated customer identity or allowance is exposed.", priority="P1 - High", test_type="Negative"),
    tc("Customer allowance", "Add 1 try-on to a customer while business is ACTIVE.", "Remaining/allotted values update once and the customer app reflects updated allowance."),
    tc("Customer allowance", "Add minimum and maximum allowed amounts (1 and 100).", "Both boundary values are accepted and the addition is applied exactly once."),
    tc("Customer allowance", "Try to add 0, negative, decimal, >100, blank, or nonnumeric amount.", "Invalid values are rejected and allowance is unchanged.", test_type="Boundary"),
    tc("Customer allowance", "Submit Add multiple times or retry after a network interruption.", "The same action is not double-applied; final balance is authoritative."),
    tc("Agent authorization", "Modify URL business/key or call customer allowance for a different business/store.", "Request is denied; agent can access only its own workspace's permitted data.", priority="P0 - Critical", test_type="Security"),
    tc("Agent session", "Sign out and use Back/refresh.", "Local auth is cleared and the protected dashboard cannot be restored."),
    tc("PWA install", "Use Install when the browser offers installation, then launch installed app.", "Install control follows browser state and installed PWA opens valid agent experience."),
    tc("Accessibility", "Operate sign-in, QR invitation, customer search and add controls using keyboard and screen reader.", "All controls have discernible labels, status updates are announced and focus is visible/logical.", test_type="Accessibility"),
]

B2B2C = [
    tc("Store-linked entry", "Scan a valid store QR or open a valid /shop/business/store link with key.", "Store context, business name/logo/caption and private try-on entry load for the intended store."),
    tc("Store-linked entry", "Open a link with missing, invalid, expired, or modified store/business key.", "The shop is unavailable safely; no store branding, session, customer data, or try-on allowance is exposed.", priority="P0 - Critical", test_type="Security"),
    tc("Store-linked entry", "Switch between two different valid store links in the same browser.", "Old shop details and sponsored session are cleared; new store context is the only active context."),
    tc("Store-linked sign-up", "Create/sign in with valid email or mobile from a store-linked entry and provide required name.", "Account is verified, signed in, and remains attributed to the selected business/store session."),
    tc("Store-linked sign-up", "Submit store-linked sign-up without name, with invalid destination, or invalid/expired OTP.", "Sign-in is blocked; no user/session is created or attributed.", test_type="Negative"),
    tc("Sponsored session", "Start a valid store-linked customer session after sign-in.", "A sponsored session is created/reused for that business/store and server remains source of truth after refresh."),
    tc("Sponsored session", "Use a stale/unavailable sponsored-session ID.", "Stale client session is removed and a valid new session is created when permitted; no prior customer's data appears."),
    tc("B2B2C profile", "Create a profile with valid personal details/photo(s) and required consent.", "Private profile is saved and available for store-sponsored try-on."),
    tc("B2B2C profile", "Try a render with consent unchecked, under-age/permission condition false, or unsupported/incomplete profile.", "Render is rejected before provider invocation/allowance debit with clear correction guidance.", priority="P0 - Critical", test_type="Negative"),
    tc("B2B2C item upload", "Upload a supported wearable image from camera/gallery and submit a try-on.", "Image preflight succeeds; store-sponsored session/allowance is shown and generation starts once."),
    tc("B2B2C item upload", "Upload unsupported, multi-item, poor-quality, corrupt, or oversize image.", "Actionable preflight error is shown before any reservation/debit; customer can replace image.", priority="P0 - Critical", test_type="Negative"),
    tc("B2B2C allowance", "View allowance provided by store/business and consume a successful try-on.", "Remaining balance is visible and is decremented only when a result is successfully delivered."),
    tc("B2B2C allowance", "Run a failed/cancelled-before-processing generation or provider outage.", "No net allowance/credit is consumed; failure state and retry guidance are displayed."),
    tc("B2B2C allowance", "Try to generate when allowance is zero or business try-ons are paused/cancelled.", "Generation is blocked with accurate guidance; no attempt is charged."),
    tc("B2B2C rendering", "Follow queued, processing, quality-check and delivered states.", "Live status is understandable, refresh resumes status without duplicate generation, and delivered result is labelled AI-generated."),
    tc("B2B2C rendering", "Refresh, press back/forward, or double-submit Generate while a render is pending.", "Exactly one canonical job is used; there is no duplicate allowance reservation or result."),
    tc("B2B2C result", "Open a delivered result and inspect source person/item, generated preview, zoom and limitations.", "Original inputs and AI output are distinguishable; non-fit/approximation warning is visible."),
    tc("B2B2C result", "Provide thumbs-up/down feedback including a quality reason.", "Feedback attaches only to the correct result and shows confirmation without exposing result outside session."),
    tc("B2B2C result", "Report or delete a delivered preview.", "Correct preview is actioned; deleted/private media is no longer available through UI or prior URL."),
    tc("B2B2C privacy", "Finish/clear the customer flow, then use back, reload, cached URL and a previously copied result link.", "Prior customer's profile/image/result is unavailable and session is revoked; no-store private responses prevent recovery.", priority="P0 - Critical", test_type="Security"),
    tc("B2B2C privacy", "Leave the store-linked flow or open a direct consumer route.", "Store context and sponsored session are cleared and consumer app opens independently."),
    tc("Store advertising", "Visit customer home while store has an active current-date advertisement.", "Only the active, in-date store advertisement is displayed in the customer try-on area."),
    tc("Store advertising", "Visit customer home before start date, after end date, or after deactivation.", "The card is not shown and no stale/other-store creative leaks."),
    tc("Store attribution", "Complete tries from two stores using the same consumer account.", "Business dashboards attribute activity to the correct store, while customer history remains private to the account."),
    tc("B2B2C access", "Try guessing another store/business URL, API ID, profile ID, render ID or media URL.", "No cross-tenant customer content, usage, store identities, or signed media is returned.", priority="P0 - Critical", test_type="Security"),
    tc("Mobile/responsive", "Run sign-up, profile, capture, generation and result on 360 px phone portrait and tablet landscape.", "No horizontal scrolling; primary controls are reachable with 44 px targets and no critical content is obscured.", test_type="Compatibility"),
]

B2C = [
    tc("Consumer authentication", "Open /app/sign-in as a new user and request a code with valid email.", "A code challenge is created without revealing whether an email account already exists."),
    tc("Consumer authentication", "Sign in using a valid mobile number and OTP.", "User is signed in and directed to profile setup if no profile exists."),
    tc("Consumer authentication", "Use invalid destination, invalid/expired/reused OTP, or too many requests.", "Authentication is safely denied/rate-limited; no session is created.", priority="P0 - Critical", test_type="Negative"),
    tc("Consumer authentication", "Refresh after valid sign-in and after session expiration.", "Valid auth persists as designed; expired auth is cleared and protected pages return to sign-in."),
    tc("Consumer profile", "Complete first profile with valid required data, personal image and affirmative consent.", "Profile saves, hasProfile gate clears, and home try-on experience opens."),
    tc("Consumer profile", "Submit first profile without required consent/photo or with invalid fields.", "Profile/try-on cannot proceed; clear corrective validation is shown.", priority="P0 - Critical", test_type="Negative"),
    tc("Consumer profile", "Upload/capture valid profile photos until the 10-photo limit.", "Valid photos are stored in library; count updates and no more than 10 photos can be retained."),
    tc("Consumer profile", "Upload unsupported/corrupt/oversize profile media or deny camera permission.", "Invalid media is rejected; camera denial gives usable fallback to gallery without app failure.", test_type="Negative"),
    tc("Consumer profile", "Edit profile after setup.", "Existing values/photos load correctly, updates persist, and no consent is silently changed."),
    tc("Consumer home", "Open home with a complete profile.", "Try-on balance, product capture/upload controls, generate state and app navigation are displayed."),
    tc("Consumer home", "Refresh the try-on allowance.", "Displayed availability updates from the authoritative account balance."),
    tc("Wearable capture", "Capture wearable item via camera and select a supported item from gallery.", "Preview/selection shows correctly and Generate is enabled only after valid item data is ready."),
    tc("Wearable capture", "Close camera before capture or revoke permission.", "Camera stream is stopped, dialog closes safely, and existing selection remains unchanged."),
    tc("Wearable validation", "Submit unsupported category, multi-item, poor-light/cropped, or corrupt image.", "Preflight provides useful reason before a generation/credit is reserved or consumed.", priority="P0 - Critical", test_type="Negative"),
    tc("Try-on generation", "Generate with valid profile, item and available allowance/credits.", "Exactly one job is started; UI shows queued/processing/quality states and prevents duplicate submits."),
    tc("Try-on generation", "Double-click Generate, refresh during render, or retry a network-disconnected submit.", "Only one canonical job/reservation exists; UI resumes existing job and no duplicate credit is used.", priority="P0 - Critical", test_type="Reliability"),
    tc("Try-on generation", "Observe successful delivered result.", "Result is AI-labelled, completion sound/state is appropriate, credit is consumed once and history contains one look."),
    tc("Try-on generation", "Force model timeout, invalid output, quality rejection, or cancellation before processing.", "User sees a safe failed state with retry guidance; successful-credit balance is not consumed or is recredited exactly once.", priority="P0 - Critical", test_type="Reliability"),
    tc("Try-on result", "Open generated preview dialog and use zoom/close controls.", "Correct image loads with meaningful alt text; dialog is keyboard accessible and focus returns on close."),
    tc("Try-on result", "Review delivery limitation / representation disclaimer.", "UI makes no fit, size, colour, material or purchase guarantee."),
    tc("History", "Open Looks after multiple successful jobs.", "Only the signed-in customer's delivered private looks appear, with queue state separated and Load more pagination working."),
    tc("History", "Open a previously deleted/expired look from history, Back cache, or direct image URL.", "Deleted/expired private media is unavailable and is not restored from client cache.", priority="P0 - Critical", test_type="Security"),
    tc("Consumer payments", "Open Pricing and inspect packages before selection.", "Packages show accurate amounts/credits; Buy remains disabled until a package is selected."),
    tc("Consumer payments", "Select a package and complete a successful Razorpay checkout on an approved origin.", "Secure checkout receives correct prefill; payment remains verifying until server confirmation, then credits appear exactly once."),
    tc("Consumer payments", "Cancel/close checkout, use failed payment, duplicate payment callback or unapproved live origin.", "No credits are added before verified success; failure/cancellation feedback is accurate and retry is safe.", priority="P0 - Critical", test_type="Integration"),
    tc("Consumer payments", "Open payment history, paginate and download PDF billing history.", "Completed/failed/pending/refunded entries are accurate; PDF is downloadable only by the account owner."),
    tc("Consumer payments", "Confirm the policy cards for free credits, delivery charging, expiry, refunds, support and privacy.", "Policy wording is visible and consistent with the account behavior; no misleading checkout/payment claim is made."),
    tc("Google Drive backup", "Connect Google Drive and approve OAuth access.", "Connection state, account, destination and auto-sync preference are displayed; destination is Wearo.ai/Try-Ons."),
    tc("Google Drive backup", "Enable/disable auto-sync after connection.", "Setting persists; copy accurately confirms whether new completed looks will back up."),
    tc("Google Drive backup", "Simulate expired authorization/reconnect requirement.", "UI shows Reconnect needed and supports a safe reconnect without exposing another account."),
    tc("Google Drive backup", "Create failed syncs and select Retry failed syncs.", "Only failed syncs are requeued, count/status update, and original consumer try-ons remain unaffected."),
    tc("Google Drive backup", "Disconnect Drive and inspect existing Drive files.", "Auto-sync stops; existing Drive folder/files are preserved and app state shows Not connected."),
    tc("Account lifecycle", "Select Cancel subscription & delete account, choose Keep My Account, then confirm cancellation.", "Cancel choice changes nothing; confirmation sets DELETION_PENDING and shows scheduled deletion information."),
    tc("Account lifecycle", "Open account-status while deletion is pending and sign out.", "Only pending-deletion state/actions are shown; sign-out works and protected routes do not reveal data."),
    tc("Account lifecycle", "Reach scheduled deletion time and attempt sign-in/access to profile/history/media.", "Profile and try-on media are permanently unavailable according to retention policy; audit requirements remain protected."),
    tc("Consumer privacy", "Try to access another consumer's API/profile/render/media IDs and signed image URL.", "All cross-account access is denied without leaking account or media existence.", priority="P0 - Critical", test_type="Security"),
    tc("Consumer session", "Sign out and navigate with browser Back/refresh.", "Local auth and sensitive route state are cleared; app requires sign-in."),
    tc("PWA/responsive", "Install consumer app where supported; use sign-in, profile, camera, try-on and payments on 360 px, tablet and desktop.", "Install state follows browser behavior; layouts have no critical clipping/horizontal scroll and remain usable."),
    tc("Accessibility", "Navigate sign-in, consent, upload, generation, preview, payments and cancellation entirely by keyboard/screen reader at 200% zoom.", "Labels, live status, errors, dialogs, contrast and focus order meet the supported accessibility expectations.", test_type="Accessibility"),
]

SUPER_ADMIN = [
    tc("Super Admin login", "Open /admin while unauthenticated.", "Only the Super Admin sign-in screen is displayed; protected admin data is not rendered."),
    tc("Super Admin login", "Submit blank email and password.", "Required-field validation prevents the request and identifies missing inputs.", test_type="Negative"),
    tc("Super Admin login", "Use malformed email, incorrect password, or an unauthorized account.", "Authentication fails without revealing account validity or creating an admin session.", priority="P0 - Critical", test_type="Security"),
    tc("Super Admin login", "Sign in with valid authorized Super Admin credentials.", "A secure admin session is created and the platform dashboard loads."),
    tc("Super Admin session", "Sign out, then use browser Back, refresh, and a copied protected URL.", "The session is invalidated and all protected pages require sign-in.", priority="P0 - Critical", test_type="Security"),
    tc("Admin authorization", "Use a business, store, agent, or consumer session to access /admin APIs/routes.", "Access is denied and no platform-administration data or controls are exposed.", priority="P0 - Critical", test_type="Security"),
    tc("Platform dashboard", "Load dashboard for Today, Last 7 Days, This Month and a valid custom range.", "Platform metrics and business-activity data update for the selected period."),
    tc("Platform dashboard", "Set a custom From date later than To date or leave a required custom date blank.", "The filter is rejected or shows a clear error; no misleading metric is presented.", test_type="Negative"),
    tc("Platform dashboard", "Filter platform metrics by individual business and business type.", "All visible platform metrics and business rows use the selected scope only."),
    tc("Realtime dashboard", "Open Realtime and observe live try-on volume, generation time, and AI cost.", "Values load/refresh correctly and clearly distinguish loading, empty, and unavailable states."),
    tc("Businesses", "Open Businesses list with no filters and verify totals.", "Total, active and paused counts reconcile with the displayed/available organization data."),
    tc("Businesses", "Search by business name and filter by each business type and status.", "Only matching organizations appear and combined filters work together."),
    tc("Businesses", "Open a business detail from list.", "Correct organization profile, usage, tokens and operational data load without exposing another tenant."),
    tc("Businesses", "Change a business operational status using a reasoned control where available.", "Status change requires reason/confirmation, affects only new applicable actions, and produces an audit event."),
    tc("Businesses", "Try organization IDs from another/invalid UUID in a detail URL.", "A safe not-found/denied response is shown with no data leakage.", priority="P0 - Critical", test_type="Security"),
    tc("Support", "Search a known customer by verified email and then by phone.", "Correct account identity, balance and payment activity are displayed to Super Admin only."),
    tc("Support", "Search blank, malformed or unknown identity.", "Validation/not-found feedback is safe and does not leak account existence unnecessarily.", test_type="Negative"),
    tc("Support", "Add an audited token credit to an eligible customer account.", "Required authorization/reason is enforced; balance changes exactly once and audit/ledger record is retained."),
    tc("Enquiries", "Filter public contact enquiries by date/status/search values.", "Only matching enquiries display with correct current status."),
    tc("Enquiries", "Update/review an enquiry workflow action.", "Changes persist, invalid transition is rejected, and customer contact content remains access-controlled."),
    tc("Subscriptions", "Open subscription dashboard and apply each status filter.", "Summary counts and list filter for Active, Trial, Payment due, Paused, Cancelled and Expired subscriptions."),
    tc("Subscriptions", "Perform permitted plan/trial/billing/cancellation/renewal management action.", "Action targets the selected subscription once, confirms outcome, and records audit evidence."),
    tc("Payments B2C", "Open B2C payments and filter by period, custom range and payment status.", "Collected totals, outcome counts, credited tokens and transaction list reconcile with the selected filters."),
    tc("Payments B2B", "Open B2B payments and filter including Overdue status.", "B2B collections, invoices, credited tokens and overdue values are correctly scoped."),
    tc("Payments", "Inspect duplicate, failed, refunded and pending gateway transaction events.", "Each transaction has correct status; failed/pending callbacks do not credit tokens and duplicate callbacks remain exactly-once."),
    tc("Retail price", "Publish a valid B2C/B2B website try-on price with a reason.", "Required price (₹0.20–₹100000 in ₹0.20 steps), calculated token preview and audit entry are correct; price appears on eligible surfaces."),
    tc("Retail price", "Enter out-of-range, invalid-step or blank price/reason.", "Publishing is rejected and current price remains unchanged.", test_type="Boundary"),
    tc("Retail packages", "Create a consumer package with valid name, minimum amount, GST and reason.", "Automatic tokens/estimated try-ons calculation is correct and package becomes available as configured."),
    tc("Retail packages", "Edit/cancel package changes and try invalid amounts, GST or missing reason.", "Only confirmed valid changes persist; invalid values do not alter package or pricing history.", test_type="Negative"),
    tc("Platform pricing", "Publish business subscription pricing with valid plan, business type, fee, token/trial/grace/GST values and reason.", "Pricing is published with correct effective values and a durable audit record."),
    tc("Platform pricing", "Create/replace a business token package with valid purchased/bonus tokens, amount, discount, GST and reason.", "Package pricing/calculations are correct and replacement does not alter historical transactions."),
    tc("Revenue", "Apply valid date range and organization filter to revenue dashboard.", "Received/pending revenue, estimated/actual provider cost and margin values reconcile to the selected scope."),
    tc("Try-on controls", "Pause new try-ons at PLATFORM scope with a reason and explicit confirmation.", "New try-ons are blocked platform-wide; login, payments, history and existing results remain available."),
    tc("Try-on controls", "Pause/resume by BUSINESS_TYPE and individual ORGANIZATION scope.", "Only intended scope is impacted, status messaging is accurate, and audit events retain scope/reason."),
    tc("Try-on controls", "Submit control action without confirmation, target or reason.", "Potentially destructive control change is blocked.", priority="P0 - Critical", test_type="Negative"),
    tc("Try-on operations", "Filter operations by date, organization and business type; inspect failure reasons and request detail.", "Metrics/list reflect filters; request detail contains operational metadata only and never customer images."),
    tc("Service health", "Open Service Health and run Refresh status.", "API/workers/services show status, endpoint and response time; loading/error state is explicit and refresh does not persist fabricated results."),
    tc("Audit history", "Search audit history by action/organization/target/reason and date range.", "Matching immutable audit events are returned in correct chronological order."),
    tc("Audit history", "Attempt to edit/delete audit records through UI, altered request or direct route.", "Audit records are immutable; mutation is unavailable/denied and history is retained.", priority="P0 - Critical", test_type="Security"),
    tc("Notifications", "Create an Email, SMS and WhatsApp template as Draft with valid channel, purpose, name and body.", "A versioned draft is saved and appears under the correct filter."),
    tc("Notifications", "Generate notification drafts using valid AI brief and optional PNG/JPEG/WebP/GIF reference ≤5 MB.", "Draft generation returns editable content; reference preview/removal works and generation does not publish automatically."),
    tc("Notifications", "Try unsupported/oversize reference file, >max prompt/body/signature, or incomplete required fields.", "Invalid content is rejected and no malformed template version is saved.", test_type="Negative"),
    tc("Notifications", "Preview an email containing text/HTML and unsafe markup/URLs.", "Preview uses sample substitutions, removes scripts/iframes/event attributes/javascript URLs, and cannot execute active content.", priority="P0 - Critical", test_type="Security"),
    tc("Notifications", "Publish a template version, then activate another version for same channel/purpose.", "Only one active version is used for each channel/purpose; version history remains visible."),
    tc("Notifications", "Open the Payment confirmed and service-lifecycle billing templates; preview and send a test email for each.", "Payment and lifecycle templates are available under Billing and correctly substitute receipt number, payment amount, purchase description, entitlement, due date, amount due and suspension date without leaving unresolved placeholders.", priority="P1 - High", test_type="Integration"),
    tc("Notifications", "Make an active email template version a draft, then make that version active again.", "Deactivation requires confirmation, retains the same version/content as Draft, prevents it from being used for future notifications, and allows an explicit later reactivation; no unrelated channel/purpose template changes.", priority="P1 - High"),
    tc("Notifications", "Try to deactivate a draft/nonexistent template or call template deactivation without Super Admin authorization.", "The request is safely rejected or a no-op for an already-draft version; unauthorized callers cannot view or change template status.", priority="P0 - Critical", test_type="Security"),
    tc("Notifications", "Send test email, filter versions, delete draft/allowed template and use delete-all email templates.", "Actions require the correct confirmation/permission, affect intended records only, and provide accurate result feedback."),
    tc("AI Models & Cost", "Open production model/cost dashboard.", "Promoted models, pricing and provider-cost information load with source/audit context."),
    tc("AI Models & Cost", "Inspect model data when Cost Lab is unavailable or returns error.", "A clear unavailable state is shown; admin UI does not invent model/cost values."),
    tc("Admin accessibility", "Operate login, filters, pricing, pause controls, notification dialogs and health refresh via keyboard and screen reader.", "Labels, error/status announcements, dialog focus return and visible focus are available on all critical operations.", test_type="Accessibility"),
]

COST_LAB = [
    tc("Cost Lab authentication", "Open Cost Lab without a Cost Lab session.", "Cost Lab shows its independent sign-in flow; a Wearo Super Admin session is not accepted as Cost Lab authentication."),
    tc("Cost Lab authentication", "Sign in with valid COST_LAB_ADMIN_USERNAME and password.", "Independent authenticated session is created and Cost Lab overview loads."),
    tc("Cost Lab authentication", "Use wrong/blank credentials, brute-force attempts, logout, then Back/refresh.", "Login fails safely/rate limits as configured; logout invalidates independent session and protected data cannot be restored.", priority="P0 - Critical", test_type="Security"),
    tc("Cost Lab health", "Call/open health status when API and worker are healthy/unhealthy.", "Health response accurately reflects service state without disclosing credentials or internal secrets."),
    tc("Cost Lab overview", "Open overview with providers, models, datasets, benchmarks and releases populated.", "Counts/cost summaries are accurate; USD is retained as accounting value and INR is display-only."),
    tc("Providers", "Create a supported OpenAI-compatible provider using environment credential reference.", "Provider is created with valid type/base URL; secret reference is retained but never returned in API/UI."),
    tc("Providers", "Create BytePlus, BFL and Runware providers with valid provider-specific configuration.", "Each supported provider type validates its required endpoint/options and saves correctly."),
    tc("Providers", "Enter unsupported provider type, invalid URL, missing credential, malformed environment reference or raw invalid secret.", "Provider creation fails with actionable validation and does not expose/store unusable credentials.", test_type="Negative"),
    tc("Providers", "Edit a provider's non-secret configuration and validate it.", "Updated configuration persists; validation result reports success/failure without logging secret/base64 request data."),
    tc("Providers", "Attempt to retrieve/edit another provider ID or view stored secret through response/logs.", "Authorized scope is enforced and encrypted/pasted keys or environment secret values are never returned.", priority="P0 - Critical", test_type="Security"),
    tc("Models & pricing", "Create a model for a configured provider with valid identifier/capabilities.", "Model appears under its provider and is selectable only for compatible tests/benchmarks."),
    tc("Models & pricing", "Create model with initial effective pricing components.", "Model and price are created atomically; components/effective date are visible for cost calculation."),
    tc("Models & pricing", "Edit model-with-pricing and add a later effective pricing record.", "New effective pricing is used only for subsequent applicable runs; historical run costs remain unchanged."),
    tc("Models & pricing", "Submit duplicate/invalid model identifier, invalid price component/effective date or unsupported capability mapping.", "Validation rejects the change and no incomplete model/pricing state is created.", test_type="Negative"),
    tc("Model test", "Run a model test with authorized person/product inputs.", "Provider request uses correct ordered inputs and output/status/usage are recorded for the specific model."),
    tc("Model test", "Test Runware one-reference model, Runware 1–3 reference edit model, and FLUX.2 two/three-reference handling.", "Reference-count/order contract is enforced; deterministic jewellery classification/fallback metadata is recorded correctly."),
    tc("Model test", "Cause provider timeout, invalid output or upstream BFL error.", "Model test fails safely with sanitized diagnostic/status; credentials, base64 image data and raw secrets are not logged.", priority="P0 - Critical", test_type="Reliability"),
    tc("Model test", "Change test status and inspect test input/output image routes.", "Only permitted state changes work; images are accessible only to authenticated Cost Lab user and route correct input/output."),
    tc("Quality profiles", "List quality profiles and update Low/Medium/High profile values.", "Valid profile configuration persists and subsequent generated dataset/benchmark variants use matching quality."),
    tc("Quality profiles", "Map compatible models to quality profiles.", "Quality mapping persists and prevents unsupported model/quality benchmark paths."),
    tc("Knowledge", "Create text knowledge item with valid title/content.", "Item is stored, listed and its exact content is retrievable to authenticated user."),
    tc("Knowledge", "Upload valid PDF knowledge and inspect content extraction/storage.", "PDF is accepted, represented in list and protected content is accessible only through authenticated route."),
    tc("Knowledge", "Upload invalid/corrupt/oversize PDF or delete a knowledge item.", "Invalid upload is rejected without partial item; deletion removes item/content and audit/required metadata is retained.", test_type="Negative"),
    tc("Dataset assets", "Upload authorized person/product assets with correct category and metadata.", "Assets appear in dataset library and protected source content retrieves at requested allowed quality."),
    tc("Dataset assets", "Update asset complexity Low/Medium/High.", "Complexity change persists and affects dataset/benchmark selection as intended."),
    tc("Dataset assets", "Upload invalid type/corrupt file or request an unknown/deleted asset content URL.", "Request is rejected/not found safely; no other asset/media is disclosed.", test_type="Negative"),
    tc("Dataset assets", "Delete an asset not referenced by active work and an asset referenced by run/check.", "Safe deletion behavior follows references: eligible asset deletes; protected/referenced asset is blocked with clear reason."),
    tc("Dataset generation", "Start generation with configured model and valid requested dataset configuration.", "Job is accepted, worker creates one adult person plus jewellery/saree/dress originals and Low/Medium/High variants; generation cost is separately recorded."),
    tc("Dataset generation", "List dataset generation jobs through queued/running/completed/failed states.", "Progress/status is accurate and refresh does not create a duplicate generation job."),
    tc("Dataset generation", "Cancel a queued/running generation.", "Cancellation request is recorded; worker stops safely where possible and incomplete assets/cost are handled consistently."),
    tc("Dataset generation", "Start generation with model unavailable, invalid configuration or worker offline.", "Job fails/rejects with actionable status and does not report fictitious generated assets.", test_type="Reliability"),
    tc("Benchmarks", "Start benchmark on a configured model and generated dataset.", "Exactly 30 try-ons are queued: ten Low, ten Medium and ten High with reproducible prompt/seed and matching quality variants."),
    tc("Benchmarks", "Inspect benchmarks list/results while queued, running, completed, cancelled and failed.", "Status, attempt count, usage and cost are correct; completed data can be filtered/viewed without duplicate runs."),
    tc("Benchmarks", "Cancel a queued/running benchmark.", "Cancellation is honored safely; remaining queued work stops and recorded completed work/cost remain traceable."),
    tc("Benchmark results", "Open a result/run detail and output image/source asset links.", "Correct model/provider, input pair, output, quality, status, usage and cost data are shown; protected images require authentication."),
    tc("Benchmark results", "Recalculate aggregate result metrics after completed runs.", "Aggregates update deterministically from recorded run/usage data; original provider usage and history are not overwritten."),
    tc("Benchmark results", "Delete an eligible result run and try deleting active/referenced run.", "Eligible deletion cleans associated data safely; active/referenced runs are blocked or handled per retention/relationship rules."),
    tc("Model comparison", "Create comparison from valid completed candidate runs.", "Comparison is queued, list/detail show correct models, same source pairing and output-quality references."),
    tc("Model comparison", "Try comparison with missing/incompatible/non-completed runs.", "Creation is rejected with clear eligibility guidance and no invalid comparison is saved.", test_type="Negative"),
    tc("FX rates", "Refresh USD/INR exchange rate with configured source available.", "New rate/source/fetch time is saved; USD remains accounting basis and INR conversion uses the latest accepted rate."),
    tc("FX rates", "Refresh FX when upstream source fails but prior rate exists/no prior rate exists.", "System falls back to latest stored rate when available or returns safe unavailable state without fabricated conversion."),
    tc("Final checks", "Create final check for a model with completed benchmark and valid person image.", "Fixed suite creates 12 outputs: jewellery x2, saree x1 and dress x1 for Low/Medium/High; linked worker runs are traceable."),
    tc("Final checks", "Create final check for model/person without eligibility or with duplicate/invalid input.", "Creation is refused with clear eligibility error and no partial final check/runs are created.", test_type="Negative"),
    tc("Final checks", "Follow final check through queued/running/review pending/failed statuses.", "Status is derived from linked runs and reflects failure/review readiness accurately."),
    tc("Final checks", "Score each of the 12 outputs 1–10 and save reviews.", "All scores are stored for correct output; Low/Medium/High percentage summaries and quality price are accurate."),
    tc("Final checks", "Save incomplete, out-of-range or malformed review score set.", "Invalid reviews are rejected or remain incomplete; final check is not incorrectly considered ready."),
    tc("Final checks", "Delete a final check before and after promotion.", "Eligible unpromoted check deletes/cancels linked work safely; promoted/referenced check deletion is blocked to preserve release history."),
    tc("Production promotion", "Promote a fully reviewed candidate, choosing allowed Low/Medium/High quality levels.", "Auditable production release is created with selected qualities, recorded pricing and correct active state."),
    tc("Production promotion", "Promote a new release of the same model.", "Earlier active release is retired, history is preserved and priority position behavior matches configuration."),
    tc("Production models", "List production models and update priorities with unique values 1–20.", "Only active models are prioritized; values are unique/in range and routing order persists."),
    tc("Production models", "Submit duplicate, out-of-range, missing or inactive-release priority values.", "Invalid priority update is rejected without partial reorder.", test_type="Boundary"),
    tc("Production models", "Assign a valid production/advertisement model and update its effective pricing.", "Only eligible release/model can be selected; assignment/pricing change is audited and affects future applicable routing only."),
    tc("Production models", "Delete/retire a production model release.", "Release is removed/retired only when allowed, no longer routes new work, and historical final-check/release evidence remains."),
    tc("Cost Lab audit/security", "Review Cost Lab audit events after provider, model, generation, benchmark, final-check and promotion changes.", "Audit trail records actor/action/target/reason where applicable and cannot be edited/deleted through client requests.", priority="P0 - Critical", test_type="Security"),
    tc("Cost Lab resilience", "Restart/stop worker during queued job, then restore it.", "Job state recovers/presents accurate failure/cancellation; no duplicate provider generation or incorrect cost record is created."),
    tc("Cost Lab access", "Try direct API access to assets, results, runs, providers and production models without Cost Lab session or via guessed IDs.", "Every protected endpoint denies access; no secret, private input/output image or cross-record metadata is leaked.", priority="P0 - Critical", test_type="Security"),
]


def esc(value: object) -> str:
    return escape(str(value), {'"': '&quot;'})


def col_name(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def cell(ref: str, value: object, style: int = 0, formula: bool = False) -> str:
    if value is None or value == "":
        return f'<c r="{ref}" s="{style}"/>'
    if formula:
        return f'<c r="{ref}" s="{style}"><f>{esc(value)}</f></c>'
    return f'<c r="{ref}" s="{style}" t="inlineStr"><is><t>{esc(value)}</t></is></c>'


def worksheet_xml(rows, widths, *, tab_color="3B1746", validations=None, filter_ref=None, freeze="A5", header_row=4):
    columns = "".join(
        f'<col min="{i}" max="{i}" width="{width}" customWidth="1"/>'
        for i, width in enumerate(widths, 1)
    )
    body = []
    for row_num, row in enumerate(rows, 1):
        cells = []
        for col_num, value in enumerate(row, 1):
            style = 0
            if row_num == 1:
                style = 1
            elif row_num == header_row:
                style = 3
            elif row_num == 3:
                style = 2
            elif row_num >= 5:
                style = 4 if col_num in (4, 5, 6, 7, 11, 16) else 5
            is_formula = isinstance(value, str) and value.startswith("=")
            cells.append(cell(f"{col_name(col_num)}{row_num}", value[1:] if is_formula else value, style, is_formula))
        body.append(f'<row r="{row_num}">{"".join(cells)}</row>')
    validation_xml = ""
    if validations:
        entries = []
        for sqref, options in validations:
            entries.append(f'<dataValidation type="list" allowBlank="1" showErrorMessage="1" sqref="{sqref}"><formula1>"{esc(",".join(options))}"</formula1></dataValidation>')
        validation_xml = f'<dataValidations count="{len(entries)}">{"".join(entries)}</dataValidations>'
    filter_xml = f'<autoFilter ref="{filter_ref}"/>' if filter_ref else ""
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <sheetPr><tabColor rgb="FF{tab_color}"/></sheetPr>
  <dimension ref="A1:{col_name(len(widths))}{len(rows)}"/>
  <sheetViews><sheetView workbookViewId="0"><pane ySplit="{header_row}" topLeftCell="{freeze}" activePane="bottomLeft" state="frozen"/><selection pane="bottomLeft" activeCell="{freeze}" sqref="{freeze}"/></sheetView></sheetViews>
  <sheetFormatPr defaultRowHeight="18"/>
  <cols>{columns}</cols><sheetData>{"".join(body)}</sheetData>{filter_xml}{validation_xml}
</worksheet>'''


def case_rows(module_name, cases, prefix, app_url):
    app_link = f'=HYPERLINK("{app_url}","Open QA application")'
    rows = [
        [module_name, "QA execution sheet"],
        ["QA app URL", app_link],
        ["Execution guidance", "Set Execution Status and link every failure to the Issue Log. Replace placeholder business/store/key values in the entry URL before testing."],
        CASE_HEADERS,
    ]
    for index, item in enumerate(cases, 1):
        rows.append([
            f"{prefix}-{index:03d}", module_name, item["feature"], item["scenario"], item["data"], item["steps"],
            item["expected"], item["priority"], item["type"], "Not Run", "", "", "", "", "", "",
        ])
    return rows


def summary_rows(sheet_cases):
    rows = [
        ["Wearo QA Test Suite", "Generated from the current business, store, agent, B2B2C and consumer application flows."],
        [],
        ["Execution guidance", "1. Use the five execution tabs for testing. 2. Set Execution Status to PASS/FAIL/BLOCKED/N/A. 3. Log each failure in Issue Log and paste the Issue ID in its test case. 4. Attach evidence links where available."],
        [],
        ["QA Area", "Total", "Not Run", "PASS", "FAIL", "BLOCKED", "N/A", "Progress", "Owner / Notes"],
    ]
    for sheet, count in sheet_cases:
        max_row = count + 4
        rows.append([
            sheet, f"=COUNTA('{sheet}'!A5:A{max_row})", f'=COUNTIF(\'{sheet}\'!J5:J{max_row},"Not Run")',
            f'=COUNTIF(\'{sheet}\'!J5:J{max_row},"PASS")', f'=COUNTIF(\'{sheet}\'!J5:J{max_row},"FAIL")',
            f'=COUNTIF(\'{sheet}\'!J5:J{max_row},"BLOCKED")', f'=COUNTIF(\'{sheet}\'!J5:J{max_row},"N/A")',
            f'=IFERROR(D{len(rows)+1}/B{len(rows)+1},0)', "",
        ])
    rows.append([])
    rows.append(["Environment", "Build / URL", "QA Lead", "Execution Start", "Execution End", "Release decision", "", "", ""])
    rows.append(["", "", "", "", "", "", "", "", ""])
    return rows


def styles_xml():
    return '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
 <fonts count="3"><font><sz val="10"/><name val="Aptos"/></font><font><b/><sz val="15"/><color rgb="FFFFFFFF"/><name val="Aptos Display"/></font><font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Aptos"/></font></fonts>
 <fills count="5"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF3B1746"/><bgColor indexed="64"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FF715E75"/><bgColor indexed="64"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFFAF7F2"/><bgColor indexed="64"/></patternFill></fill></fills>
 <borders count="2"><border><left/><right/><top/><bottom/><diagonal/></border><border><left style="thin"><color rgb="FFE8DFE7"/></left><right style="thin"><color rgb="FFE8DFE7"/></right><top style="thin"><color rgb="FFE8DFE7"/></top><bottom style="thin"><color rgb="FFE8DFE7"/></bottom><diagonal/></border></borders>
 <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
 <cellXfs count="6">
  <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
  <xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFill="1" applyFont="1"><alignment vertical="center"/></xf>
  <xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyFill="1" applyBorder="1"><alignment wrapText="1" vertical="center"/></xf>
  <xf numFmtId="0" fontId="2" fillId="3" borderId="1" xfId="0" applyFill="1" applyFont="1" applyBorder="1"><alignment wrapText="1" vertical="center"/></xf>
  <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment wrapText="1" vertical="top"/></xf>
  <xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyBorder="1"><alignment wrapText="1" vertical="center"/></xf>
 </cellXfs>
 <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''


def content_types(sheet_count):
    overrides = "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, sheet_count + 1))
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
 <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>
 <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
 <Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>{overrides}
</Types>'''


def make_workbook():
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    execution_sheets = [
        ("Signup & Business", BUSINESS, "BUS", "http://127.0.0.1:5173/business/signup"),
        ("Store", STORE, "STR", "http://127.0.0.1:5173/store"),
        ("Store Agent", AGENT, "AGT", "http://127.0.0.1:5173/agent/<business-slug>?key=<agent-key>"),
        ("B2B2C", B2B2C, "B2B", "http://127.0.0.1:5173/shop/<business-slug>/<store-code>?key=<public-shop-key>"),
        ("B2C", B2C, "B2C", "http://127.0.0.1:5173/app/sign-in"),
        ("Super Admin", SUPER_ADMIN, "ADM", "http://127.0.0.1:5173/admin"),
        ("Cost Lab", COST_LAB, "CLB", "http://localhost:5173/admin/cost-lab"),
    ]
    sheet_names = ["QA Summary"] + [name for name, _, _, _ in execution_sheets] + ["Issue Log"]
    sheets = []
    summary = summary_rows([(name, len(cases)) for name, cases, _, _ in execution_sheets])
    sheets.append(("QA Summary", worksheet_xml(summary, [24, 72, 14, 14, 14, 14, 14, 14, 28], tab_color="C9A46B")))
    case_widths = [15, 19, 23, 42, 36, 58, 48, 15, 18, 16, 38, 15, 31, 18, 14, 28]
    for name, cases, prefix, app_url in execution_sheets:
        rows = case_rows(name, cases, prefix, app_url)
        sheets.append((name, worksheet_xml(rows, case_widths, validations=[(f"H5:H{len(rows)}", PRIORITIES), (f"J5:J{len(rows)}", STATUS_VALUES)], filter_ref=f"A4:P{len(rows)}")))
    issue_rows = [["Issue Log", "Record every failed test here, then enter the Issue ID in the relevant execution sheet."], [], ISSUE_HEADERS]
    for _ in range(100):
        issue_rows.append(["", "", "", "", "", "", "", "", "", "Open", "", "", "", "", "Not Retested", "", ""])
    issue_widths = [16, 18, 18, 32, 48, 36, 36, 15, 15, 18, 25, 18, 15, 18, 18, 30, 28]
    sheets.append(("Issue Log", worksheet_xml(issue_rows, issue_widths, tab_color="B91C1C", validations=[(f"H4:H{len(issue_rows)}", ["Critical", "High", "Medium", "Low"]), (f"I4:I{len(issue_rows)}", PRIORITIES), (f"J4:J{len(issue_rows)}", ["Open", "In Progress", "Ready for Retest", "Closed", "Rejected"]), (f"O4:O{len(issue_rows)}", ["Not Retested", "PASS", "FAIL"])], filter_ref=f"A3:Q{len(issue_rows)}", freeze="A4", header_row=3)))

    workbook_sheets = "".join(f'<sheet name="{esc(name)}" sheetId="{i}" r:id="rId{i}"/>' for i, name in enumerate(sheet_names, 1))
    workbook = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><bookViews><workbookView activeTab="0"/></bookViews><sheets>{workbook_sheets}</sheets><calcPr calcId="191029" fullCalcOnLoad="1"/></workbook>'''
    relationships = "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
    relationships += f'<Relationship Id="rId{len(sheets) + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    workbook_rels = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{relationships}</Relationships>'''
    root_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'''
    with zipfile.ZipFile(OUTPUT, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types(len(sheets)))
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/styles.xml", styles_xml())
        for index, (_, xml) in enumerate(sheets, 1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", xml)
    total = sum(len(cases) for _, cases, _, _ in execution_sheets)
    print(f"Created {OUTPUT} with {total} executable test cases and an Issue Log.")


if __name__ == "__main__":
    make_workbook()
