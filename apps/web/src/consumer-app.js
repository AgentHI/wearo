import { compactBrandMarkup } from "./brand.js";
import { wearoConfirm } from "./wearo-dialog.js";
import { apiError, networkError, readApiBody } from "./api-messages.js";
import { optimizeImageForUpload } from "./image-optimizer.js";
import { razorpayCheckoutLogo } from "./razorpay-brand.js";
import { normalizeGalleryResponse } from "./gallery-response.js";

const API_BASE = "/api/v1";
const AUTH_KEY = "wearo_consumer_auth";
const AUTH_IDENTITY_VERSION = 2;
const SHOP_CONTEXT_KEY = "wearo_shop_context";
const SHOP_DETAILS_KEY = "wearo_shop_details";
const SHOP_DETAILS_VERSION = 6;
const SPONSORED_SESSION_KEY = "wearo_sponsored_session";
const PAYMENT_FLASH_KEY = "wearo_payment_flash";
const TRY_ON_COMPLETE_SOUND = "/wearo-tryon-complete.wav";
const LAST_HOME_CAPTION_KEY = "wearo_last_home_caption";
const HOME_CAPTION_FALLBACKS = [
  "Wear Confidence",
  "Radiate Elegance",
  "Own Beauty",
  "Feel Remarkable",
  "Look Limitless",
  "Glow Confidently",
  "Styled Boldly",
  "Beautifully You",
  "Confidence Shines",
  "Elegance Awaits",
  "Unapologetically You",
  "Own Today",
  "Shine Naturally",
  "Feel Fabulous",
  "Look Radiant",
  "Embrace Elegance",
  "Choose Confidence",
  "Boldly Beautiful",
  "Gracefully Confident",
  "Simply Stunning",
  "Endlessly Elegant",
  "Naturally Radiant",
  "Confidently You",
];

const TRY_ON_OPTIONS = [
  { key: "SINGLE_GARMENT", label: "Single garment", genders: ["male", "female"], slots: [{ key: "main", label: "Main garment", required: true }] },
  { key: "SAREE_OUTFIT", label: "Saree outfit", genders: ["female"], slots: [{ key: "saree", label: "Saree", required: true }, { key: "blouse", label: "Blouse" }, { key: "pallu", label: "Pallu" }] },
  { key: "TOP_BOTTOM", label: "Top and bottom", genders: ["female"], slots: [{ key: "top", label: "Top", required: true }, { key: "bottom", label: "Skirt or pants" }] },
  { key: "SHIRT_PANTS", label: "Shirt and pants", genders: ["male"], slots: [{ key: "shirt", label: "Shirt", required: true }, { key: "pants", label: "Pants" }] },
  { key: "KURTA_BOTTOM", label: "Kurta and bottom", genders: ["male"], slots: [{ key: "kurta", label: "Kurta", required: true }, { key: "bottom", label: "Bottom" }] },
  { key: "KURTA_PAJAMA", label: "Kurta and pajama", genders: ["male"], slots: [{ key: "kurta", label: "Kurta", required: true }, { key: "pajama", label: "Pajama" }] },
  { key: "SHERWANI_PAJAMA", label: "Sherwani wedding outfit", genders: ["male"], slots: [{ key: "sherwani", label: "Sherwani", required: true }, { key: "pajama", label: "Pajama" }, { key: "stole", label: "Stole" }] },
  { key: "JACKET_TROUSERS", label: "Jacket and trousers", genders: ["male", "female"], slots: [{ key: "jacket", label: "Jacket", required: true }, { key: "trousers", label: "Trousers" }] },
  { key: "LEHENGA_OUTFIT", label: "Lehenga outfit", genders: ["female"], slots: [{ key: "lehenga", label: "Lehenga", required: true }, { key: "choli", label: "Blouse / choli" }, { key: "dupatta", label: "Dupatta" }] },
  { key: "SALWAR_SUIT", label: "Salwar suit", genders: ["female"], slots: [{ key: "kameez", label: "Kurta / kameez", required: true }, { key: "salwar", label: "Salwar", }, { key: "dupatta", label: "Dupatta" }] },
  { key: "DRESS", label: "Dress", genders: ["female"], slots: [{ key: "dress", label: "Dress", required: true }] },
  { key: "JEWELLERY", label: "Jewellery", genders: ["male", "female"], slots: [{ key: "jewellery", label: "Jewellery", required: true }] },
];

function readLastHomeCaption() {
  try { return sessionStorage.getItem(LAST_HOME_CAPTION_KEY) || ""; }
  catch { return ""; }
}

function saveLastHomeCaption(caption) {
  try { sessionStorage.setItem(LAST_HOME_CAPTION_KEY, caption); }
  catch { /* The caption still works when browser storage is unavailable. */ }
}

function randomLocalHomeCaption(previousCaption = readLastHomeCaption()) {
  const choices = HOME_CAPTION_FALLBACKS.filter((caption) => caption !== previousCaption);
  return choices[Math.floor(Math.random() * choices.length)];
}

function captureShopContext(pathname) {
  const match = pathname.match(/^\/shop\/([^/]+)(?:\/([^/]+))?\/?$/);
  if (!match) return;
  const parameters = new URLSearchParams(window.location.search);
  const key = parameters.get("key");
  if (!key) return;
  const nextContext = {
    businessReference: decodeURIComponent(match[1]),
    storeReference: match[2] ? decodeURIComponent(match[2]) : null,
    key,
    smartAdToken: parameters.get("smart_ad"),
  };
  const previousContext = readShopContext();
  sessionStorage.setItem(SHOP_CONTEXT_KEY, JSON.stringify(nextContext));
  if (
    previousContext?.businessReference !== nextContext.businessReference
    || previousContext?.storeReference !== nextContext.storeReference
    || previousContext?.key !== nextContext.key
  ) {
    sessionStorage.removeItem(SHOP_DETAILS_KEY);
    sessionStorage.removeItem(SPONSORED_SESSION_KEY);
  }
}

function readShopContext() {
  try { return JSON.parse(sessionStorage.getItem(SHOP_CONTEXT_KEY) || "null"); }
  catch { return null; }
}

function readShopDetails() {
  try {
    const details = JSON.parse(sessionStorage.getItem(SHOP_DETAILS_KEY) || "null");
    return details?._cacheVersion === SHOP_DETAILS_VERSION ? details : null;
  }
  catch { return null; }
}

async function loadShopDetails() {
  const context = readShopContext();
  if (!context) return null;
  const shopPath = context.storeReference
    ? `/public/shops/${encodeURIComponent(context.businessReference)}/stores/${encodeURIComponent(context.storeReference)}`
    : `/public/shops/${encodeURIComponent(context.businessReference)}`;
  const details = await api(`${shopPath}?key=${encodeURIComponent(context.key)}`);
  let logoDataUrl = null;
  if (details.logo_url) {
    try {
      const logoResponse = await fetch(details.logo_url, { credentials: "same-origin", cache: "no-store" });
      if (!logoResponse.ok) throw new Error("Business logo unavailable.");
      const logoBlob = await logoResponse.blob();
      if (!logoBlob.type.startsWith("image/")) throw new Error("Invalid business logo response.");
      logoDataUrl = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.addEventListener("load", () => resolve(reader.result), { once: true });
        reader.addEventListener("error", () => reject(reader.error), { once: true });
        reader.readAsDataURL(logoBlob);
      });
    } catch {
      // The business initial remains a safe fallback when the logo cannot be loaded.
    }
  }
  const cachedDetails = { ...details, logo_data_url: logoDataUrl, _cacheVersion: SHOP_DETAILS_VERSION };
  sessionStorage.setItem(SHOP_DETAILS_KEY, JSON.stringify(cachedDetails));
  return cachedDetails;
}

function saveSponsoredSession(value) {
  sessionStorage.setItem(SPONSORED_SESSION_KEY, JSON.stringify(value));
}

function leaveBusinessExperience() {
  sessionStorage.removeItem(SHOP_CONTEXT_KEY);
  sessionStorage.removeItem(SHOP_DETAILS_KEY);
  sessionStorage.removeItem(SPONSORED_SESSION_KEY);
  window.location.assign("/app/");
}

function readSponsoredSession() {
  try { return JSON.parse(sessionStorage.getItem(SPONSORED_SESSION_KEY) || "null"); }
  catch { return null; }
}

async function ensureSponsoredSession(auth) {
  const context = readShopContext();
  if (!context) return null;
  const existing = readSponsoredSession();
  if (existing?.session_id) {
    try {
      const session = await api(
        `/sponsored-sessions/${encodeURIComponent(existing.session_id)}`,
        {},
        auth,
      );
      saveSponsoredSession(session);
      return session;
    } catch (error) {
      if (error.code !== "SESSION_UNAVAILABLE") throw error;
      sessionStorage.removeItem(SPONSORED_SESSION_KEY);
    }
  }
  const sessionPath = context.storeReference
    ? `/public/shops/${encodeURIComponent(context.businessReference)}/stores/${encodeURIComponent(context.storeReference)}/sessions`
    : `/public/shops/${encodeURIComponent(context.businessReference)}/sessions`;
  const session = await api(
    sessionPath,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ key: context.key }),
    },
    auth,
  );
  saveSponsoredSession(session);
  return session;
}

let installPrompt = null;
window.addEventListener("beforeinstallprompt", (event) => {
  event.preventDefault();
  installPrompt = event;
  document.querySelector("#install-app")?.removeAttribute("hidden");
});

function readAuth() {
  try {
    const persisted = localStorage.getItem(AUTH_KEY);
    const legacy = sessionStorage.getItem(AUTH_KEY);
    const auth = JSON.parse(persisted || legacy || "null");
    if (auth?.expiresAt && new Date(auth.expiresAt).getTime() <= Date.now()) {
      clearAuth();
      return null;
    }
    if (!persisted && legacy && auth?.csrfToken) {
      localStorage.setItem(AUTH_KEY, legacy);
      sessionStorage.removeItem(AUTH_KEY);
    }
    return auth?.csrfToken ? auth : null;
  } catch {
    clearAuth();
    return null;
  }
}

function saveAuth(auth) {
  localStorage.setItem(AUTH_KEY, JSON.stringify(auth));
  sessionStorage.removeItem(AUTH_KEY);
}

function clearAuth() {
  localStorage.removeItem(AUTH_KEY);
  sessionStorage.removeItem(AUTH_KEY);
}

function consumerRoute(pathname) {
  if (pathname.startsWith("/app/sign-in")) return "sign-in";
  if (pathname.startsWith("/app/account-status")) return "account-status";
  if (pathname.startsWith("/app/payments")) return "payments";
  if (pathname.startsWith("/app/designs")) return "designs";
  if (pathname.startsWith("/app/measurements")) return "measurements";
  if (pathname.startsWith("/app/history")) return "history";
  if (pathname.startsWith("/app/profile")) return "profile";
  if (pathname === "/shop" || pathname.startsWith("/shop/") || pathname.startsWith("/app/try-on")) return "home";
  return "home";
}

function resolvedRoute(pathname, auth) {
  let route = consumerRoute(pathname);
  if (!auth && route !== "sign-in") route = "sign-in";
  if (auth && route === "sign-in") route = auth.hasProfile ? "home" : "profile";
  if (auth?.accountStatus === "DELETION_PENDING") route = "account-status";
  if (auth && !auth.hasProfile && !["profile", "account-status"].includes(route)) route = "profile";
  const expectedPath = {
    "sign-in": "/app/sign-in",
    home: "/app/",
    history: "/app/history",
    payments: "/app/payments",
    designs: "/app/designs",
    measurements: "/app/measurements",
    profile: "/app/profile",
    "account-status": "/app/account-status",
  }[route];
  const isShopEntry = pathname.startsWith("/shop/");
  if (!isShopEntry && window.location.pathname !== expectedPath) window.history.replaceState({}, "", expectedPath);
  return route;
}

async function api(path, options = {}, auth = readAuth()) {
  const headers = new Headers(options.headers || {});
  if (auth?.csrfToken && options.method && !["GET", "HEAD"].includes(options.method)) {
    headers.set("X-CSRF-Token", auth.csrfToken);
  }
  let response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      credentials: "same-origin",
      ...options,
      headers,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === "AbortError") throw error;
    throw networkError();
  }
  const body = response.status === 204 ? {} : await readApiBody(response);
  if (!response.ok) throw apiError(response, body);
  return body;
}

function consumerFrame(route, content, authenticated, shopDetails = null) {
  const headerTitle = {
    home: "See It On You",
    history: "Your Style Gallery",
    payments: "Choose Your Balance",
    designs: "Design Studio",
    measurements: "My Measurements",
    profile: "Make It Yours",
    "account-status": "Your Account",
  }[route];
  const nav = [
    ["home", "/app/", "✦", "Try on"],
    ["history", "/app/history", "◫", "Looks"],
    ["payments", "/app/payments", "₹", "Pricing"],
    ["designs", "/app/designs", "✦", "Design"],
    ["profile", "/app/profile", "○", "Profile"],
  ]
    .map(
      ([id, href, icon, label]) => `
        <a href="${href}" ${route === id ? 'aria-current="page"' : ""}>
          <span aria-hidden="true">${icon}</span><small>${label}</small>
        </a>`,
    )
    .join("");
  return `
    <div class="consumer-app consumer-app--${route}${shopDetails ? " consumer-app--shop" : ""}">
      <header class="consumer-header">
        ${shopDetails ? `<div class="shop-brand">${shopDetails.logo_data_url ? `<img src="${escapeHtml(shopDetails.logo_data_url)}" alt="${escapeHtml(shopDetails.display_name)} logo" />` : `<span>${escapeHtml(shopDetails.display_name).slice(0, 1)}</span>`}<strong>${escapeHtml(shopDetails.display_name)}</strong><small>with Wearo.ai</small></div>` : compactBrandMarkup(authenticated ? "/app/" : "/app/sign-in")}
        ${authenticated && headerTitle ? `<span class="consumer-header__title" aria-hidden="true">${headerTitle}</span>` : ""}
        <div class="consumer-header__actions">
          <button id="install-app" class="icon-button install-button" type="button" hidden aria-label="Install Wearo app">↓</button>
          ${authenticated ? '<a class="avatar-button" href="/app/profile" aria-label="Open profile">M</a>' : ""}
        </div>
      </header>
      <main id="main" class="consumer-main consumer-main--${route}">${content}</main>
      ${authenticated && route !== "account-status" ? `<nav class="bottom-nav" aria-label="Consumer app">${nav}</nav>` : ""}
    </div>`;
}

function signInView(shopDetails = null) {
  const shopName = shopDetails?.display_name;
  return `
    <section class="consumer-auth">
      ${shopName ? `<div class="shop-welcome"><img class="shop-welcome__wearo-logo brand-white-bg" src="/wearo-brand_white_bg.png?v=20261108-white-2" alt="Wearo.ai" /><p class="eyebrow">Private virtual try-on</p><h1>Wearo.ai</h1><p>${escapeHtml(shopDetails.caption || "Try before you buy with your private Wearo profile.")}</p></div>` : ""}
      <p class="eyebrow">Private account</p>
      <h1>${shopName ? "Start your try-on" : "Sign up or sign in"}</h1>
      <p id="consumer-auth-intro" class="lede">Use your email or mobile number. New accounts are created automatically.</p>
      <form id="auth-form" class="consumer-card">
        ${shopName ? `<label>Your name
          <input name="name" type="text" autocomplete="name" minlength="2" maxlength="80" required placeholder="Enter your name" />
        </label>` : ""}
        <label>Email or mobile number
          <input name="destination" type="text" autocomplete="username" required placeholder="you@example.com or +91…" />
        </label>
        <button id="request-code" class="button button--primary button--full" type="button">Send sign-in code</button>
        <div id="code-step" class="code-step" hidden>
          <label>Sign-in code
            <input name="code" type="text" inputmode="numeric" autocomplete="one-time-code" minlength="4" maxlength="8" placeholder="Enter code" />
          </label>
          <button id="verify-code" class="button button--primary button--full" type="button">Continue</button>
        </div>
        <p class="field-help">Local test mode displays the fake code after you press Send.</p>
        <p id="auth-status" class="form-status status-panel" role="status" aria-live="polite"></p>
      </form>
      <div class="privacy-card"><span aria-hidden="true">⌾</span><div><strong>Private by design</strong><p>Your personal images are not authorised for model training.</p></div></div>
    </section>`;
}

function emptyTryOnPlaceholderMarkup() {
  return `
    <div class="tryon-placeholder tryon-placeholder--empty">
      <img src="/wearo-brand_white_bg.png?v=20261108-white-2" alt="" aria-hidden="true" />
      <span aria-hidden="true">✦</span>
      <strong>Your try-on will appear here</strong>
      <small>Available try-ons are shown automatically</small>
    </div>`;
}

function personPhotoPlaceholderMarkup() {
  return `<span class="person-photo-placeholder" aria-hidden="true"><img src="/wearo-brand_white_bg.png?v=20261108-white-2" alt="" /></span>`;
}

function homeView() {
  return `
    <header class="home-heading home-heading--modern">
      <div><h1 id="home-caption" class="home-caption" aria-live="polite">Wear Confidence</h1><p>What would you like to try on today?</p></div>
    </header>
    <section id="sponsored-session-card" class="notice sponsored-session-card" hidden aria-live="polite"></section>
    <section class="allowance-card allowance-card--modern" aria-label="Try-on balance"><div><span aria-hidden="true" class="allowance-sparkle">✦</span><div><strong><span id="allowance-copy">Loading</span> try-ons</strong><p id="allowance-note">Checking your available balance…</p></div></div><div class="allowance-actions"><a id="buy-more-tryons" class="allowance-buy" href="/app/payments" hidden>Buy try-ons</a><span id="allowance-count" class="allowance-count">—</span><button id="refresh-allowance" class="allowance-refresh" type="button" aria-label="Refresh try-on balance" title="Refresh try-on balance">↻</button></div></section>
    <section id="tryon-composer" class="tryon-studio tryon-composer--reference" aria-labelledby="tryon-title">
      <div class="tryon-studio__heading"><div><p class="eyebrow">Wearable item</p><h2 id="tryon-title">Choose what you want to wear</h2></div><span>Apparel + jewellery</span></div>
      <div class="tryon-workspace">
        <div id="preview-canvas" class="mobile-preview__canvas" role="img" aria-label="Try-on preview will appear here">
          ${emptyTryOnPlaceholderMarkup()}
        </div>
        <form id="try-on-form" class="wearable-dock" novalidate>
          <div class="person-photo-control">
            <div id="person-photo-selector" class="person-photo-selector" role="group" aria-label="Person photo"><strong class="person-photo-selector__legend">Use person photo</strong><p>Loading your saved photos…</p></div>
            <button id="open-photo-picker" class="model-choose-button" type="button" title="Choose another person photo" aria-label="Choose another person photo" disabled><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9" r="1.5"/><path d="m21 15-4.5-4.5L8 19"/></svg><span>Choose photo</span></button>
          </div>
          <div class="tryon-choice-fields">
            <fieldset class="tryon-gender-field">
              <legend>Gender <span class="field-optional">optional</span></legend>
              <div class="tryon-gender-options">
                <label class="tryon-gender-option"><input type="radio" name="gender" value="male" /><span>M</span></label>
                <label class="tryon-gender-option"><input type="radio" name="gender" value="female" /><span>F</span></label>
              </div>
            </fieldset>
            <label class="tryon-type-field">Try-on type
              <select id="tryon-type" name="tryon_type"></select>
            </label>
          </div>
          <div class="wearable-picker">
            <div id="item-previews" class="wearable-picker__previews" aria-live="polite"></div>
            <div class="wearable-source-actions">
              <label class="wearable-source"><span aria-hidden="true">↑</span> Upload images<input name="item_upload" type="file" accept="image/jpeg,image/png,image/webp" multiple /></label>
              <button id="open-camera" class="wearable-source wearable-source--camera" type="button"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4 16 7h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h3l1.5-3z"/><circle cx="12" cy="13" r="3.5"/></svg>Take photo</button>
            </div>
          </div>
          <div class="tryon-generation-actions">
            <button id="generate-button" class="button button--primary button--full start-tryon-button" type="submit" disabled><span aria-hidden="true">✦</span> Generate try-on</button>
            <button id="cancel-generation-button" class="button button--full tryon-cancel-button" type="button" hidden>Cancel try-on</button>
          </div>
          <p id="tryon-status" class="form-status status-panel" role="status" aria-live="polite"></p>
        </form>
      </div>
      <details class="tryon-disclaimer"><summary>About visual try-ons</summary><p>This is not a fit, size, measurement, material, or purchase guarantee.</p></details>
    </section>
    <dialog id="tryon-preview-dialog" class="look-preview-dialog" aria-labelledby="tryon-preview-title">
      <div class="look-preview-dialog__header"><div><p class="eyebrow">Generated look</p><h2 id="tryon-preview-title">Try-on preview</h2></div><button id="close-tryon-preview" type="button" aria-label="Close try-on preview">×</button></div>
      <img id="tryon-preview-image" alt="" />
    </dialog>
    <dialog id="photo-picker-dialog" class="photo-picker-dialog" aria-labelledby="photo-picker-title">
      <div class="photo-picker-dialog__panel">
        <header><div><p class="eyebrow">Your photo library</p><h2 id="photo-picker-title">Choose a photo</h2><p>Pick the angle that best matches this wearable.</p></div><button id="close-photo-picker" class="camera-dialog__close" type="button" aria-label="Close photo picker">×</button></header>
        <div id="photo-picker-grid" class="photo-picker-grid"></div>
      </div>
    </dialog>
    <dialog id="camera-dialog" class="camera-dialog" aria-labelledby="camera-title">
      <div class="camera-dialog__panel">
        <header><div><p class="eyebrow">Wearable camera</p><h2 id="camera-title">Take a photo</h2></div><button id="close-camera" class="camera-dialog__close" type="button" aria-label="Close camera">×</button></header>
        <div class="camera-dialog__view"><video id="camera-preview" autoplay muted playsinline aria-label="Live camera preview"></video></div>
        <p id="camera-status" class="camera-dialog__status" role="status" aria-live="polite">Preparing camera…</p>
        <button id="capture-photo" class="button button--primary button--full camera-dialog__capture" type="button" disabled>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/></svg>
          Capture photo
        </button>
      </div>
    </dialog>`;
}

function profileView(auth) {
  const setup = !auth.hasProfile;
  const shopContext = readShopContext();
  return `
    <header class="mobile-title profile-title">
      <p class="eyebrow">Personal profile</p>
      <h1>${setup ? "Create your profile" : "Update your profile"}</h1>
      <p>Add at least one photo. Use full-body for clothing and close-up for necklaces or earrings; adding both is optional.</p>
    </header>
    <form id="profile-form" class="profile-editor">
      <section class="consumer-card profile-photo-card">
        <div class="profile-photo-grid">
          <div class="profile-photo-slot">
            <div id="full-body-preview" class="person-preview"><span aria-hidden="true">◎</span><strong>${setup ? "Add a full-body photo" : "Loading…"}</strong></div>
            <div class="profile-photo-slot__copy"><strong>Full-body photo</strong><small>Best for clothing and full outfits</small></div>
            <div class="profile-photo-actions">
              <label class="profile-upload-button">
                <input name="full_body" type="file" accept="image/jpeg,image/png,image/webp" />
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4m-4 4 4-4 4 4"/><path d="M5 14v5h14v-5"/></svg>
                Upload
              </label>
              <button class="profile-camera-button" type="button" data-profile-camera="full_body" aria-label="Take full-body photo">
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4 16 7h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h3l1.5-3z"/><circle cx="12" cy="13" r="3.5"/></svg>
                <span>Camera</span>
              </button>
            </div>
          </div>
          <div class="profile-photo-slot">
            <div id="close-up-preview" class="person-preview"><span aria-hidden="true">◇</span><strong>Add a close-up photo</strong></div>
            <div class="profile-photo-slot__copy"><strong>Close-up face photo</strong><small>Best for face-level accessories</small></div>
            <div class="profile-photo-actions">
              <label class="profile-upload-button">
                <input name="close_up" type="file" accept="image/jpeg,image/png,image/webp" />
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4m-4 4 4-4 4 4"/><path d="M5 14v5h14v-5"/></svg>
                Upload
              </label>
              <button class="profile-camera-button" type="button" data-profile-camera="close_up" aria-label="Take close-up photo">
                <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14.5 4 16 7h3a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2h3l1.5-3z"/><circle cx="12" cy="13" r="3.5"/></svg>
                <span>Camera</span>
              </button>
            </div>
          </div>
        </div>
      </section>
      <fieldset id="consent-fields" class="consent-card consent-card--required" ${setup ? "" : "hidden"}>
        <legend>Required photo consent</legend>
        <label class="check"><input name="general_consent" type="checkbox" /> <span><strong>I agree and confirm</strong><small>I am at least 18, own or have permission to use this photo, and consent to AI transformation for virtual try-on. I understand profile and 30-day image retention, and that my images are not authorised for model training.</small></span></label>
      </fieldset>
      <div id="optional-consent" class="consent-card__optional profile-optional-consent" ${setup ? "" : "hidden"}><span>Optional</span><label class="check"><input name="marketing" type="checkbox" data-optional-consent /> <span><strong>Future collections and offers</strong><small>Send me new collection items and offers ${shopContext ? "from this store" : "from Wearo.ai"} by email.</small></span></label><small>You can create your profile and use virtual try-on without agreeing.</small></div>
      <button id="save-profile" class="button button--primary button--full profile-save-button" type="submit">${setup ? "Save photos and continue" : "Save photo changes"}</button>
      <p id="profile-status" class="form-status status-panel" role="status" aria-live="polite"></p>
      <section class="consumer-card profile-extras-card">
        <div class="profile-library">
          <div class="profile-library__heading">
            <div><strong>Your photo library</strong><small id="profile-photo-count">0 of 10 photos</small></div>
            <div class="profile-library__actions">
              <label class="profile-library__add"><span aria-hidden="true">＋</span> Upload
                <input name="additional_photos" type="file" accept="image/jpeg,image/png,image/webp" multiple />
              </label>
              <button id="capture-additional-photo" class="profile-library__add" type="button" data-profile-camera="additional"><span aria-hidden="true">◎</span> Capture</button>
            </div>
          </div>
          <div id="profile-photo-library" class="profile-library__grid" aria-live="polite"></div>
        </div>
        <p class="field-help profile-library__note">Up to 10 JPEG, PNG or WebP photos · 7 MB maximum each · Private visual guidance only, never used for sizing or measurements.</p>
      </section>
    </form>
    <dialog id="profile-camera-dialog" class="camera-dialog" aria-labelledby="profile-camera-title">
      <div class="camera-dialog__panel">
        <header><div><p class="eyebrow">Profile camera</p><h2 id="profile-camera-title">Take profile photo</h2></div><button id="close-profile-camera" class="camera-dialog__close" type="button" aria-label="Close camera">×</button></header>
        <div class="camera-dialog__view"><video id="profile-camera-preview" autoplay muted playsinline aria-label="Live camera preview"></video></div>
        <p id="profile-camera-status" class="camera-dialog__status" role="status" aria-live="polite">Preparing camera…</p>
        <button id="capture-profile-photo" class="button button--primary button--full camera-dialog__capture" type="button" disabled>
          <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3"/></svg>
          Capture photo
        </button>
      </div>
    </dialog>
    <section class="consumer-card drive-settings" aria-labelledby="drive-settings-title">
      <div class="drive-settings__heading">
        <div class="drive-settings__identity">
          <span class="drive-settings__mark" aria-hidden="true">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M7.5 18.5h9a4 4 0 0 0 .7-7.94A5.5 5.5 0 0 0 6.7 8.8 4.75 4.75 0 0 0 7.5 18.5Z"/><path d="M12 10.5v5m-2-2 2 2 2-2"/></svg>
          </span>
          <div><p class="eyebrow">Private cloud backup</p><h2 id="drive-settings-title">Google Drive</h2></div>
        </div>
        <span id="drive-connection-state" class="status-chip">Loading…</span>
      </div>
      <p class="drive-settings__intro">Keep your favourite new try-ons safely backed up in <strong>Wearo.ai/Try-Ons</strong>. Your existing looks stay exactly where they are.</p>
      <dl id="drive-details" class="drive-settings__details" hidden>
        <div><dt>Google account</dt><dd id="drive-account-email">—</dd></div>
        <div><dt>Destination</dt><dd id="drive-folder">Wearo.ai/Try-Ons</dd></div>
        <div><dt>Last successful sync</dt><dd id="drive-last-sync">Not yet</dd></div>
        <div><dt>Failed syncs</dt><dd id="drive-failed-count">0</dd></div>
      </dl>
      <label id="drive-auto-sync-control" class="drive-settings__toggle" hidden>
        <input id="drive-auto-sync" type="checkbox" />
        <span class="drive-settings__switch" aria-hidden="true"></span>
        <span class="drive-settings__toggle-copy"><strong>Automatically back up new try-ons</strong><small id="drive-auto-sync-note">Off · Enable whenever you’re ready</small></span>
      </label>
      <div class="drive-settings__actions">
        <button id="connect-google-drive" class="button button--primary" type="button" hidden>Connect Google Drive</button>
        <button id="reconnect-google-drive" class="button button--primary" type="button" hidden>Reconnect Google Drive</button>
        <button id="retry-google-drive" class="button button--quiet" type="button" hidden>Retry failed syncs</button>
        <button id="disconnect-google-drive" class="button button--quiet" type="button" hidden>Disconnect Google Drive</button>
      </div>
      <p id="drive-settings-status" class="form-status status-panel" role="status" aria-live="polite"></p>
    </section>
    <section class="mobile-menu account-menu">
      <div><span>◷</span><div><strong>Retention</strong><small>Product and accepted result media: 30 days</small></div></div>
      <div><span>⌾</span><div><strong>Privacy</strong><small>Not authorised for model training</small></div></div>
      <a href="/app/measurements"><span>↔</span><div><strong>My Measurements</strong><small>Save and share category-specific details</small></div></a>
      <button id="logout" type="button"><span>↗</span><div><strong>Sign out</strong><small>End this session on this device</small></div></button>
      <button id="open-cancellation" class="account-menu__danger" type="button"><span>⌫</span><div><strong>Cancel subscription &amp; delete account</strong><small>Account and photos remain recoverable for 30 days</small></div></button>
    </section>
    <dialog id="cancellation-dialog" class="cancellation-dialog" aria-labelledby="cancellation-title" aria-describedby="cancellation-description">
      <div class="cancellation-dialog__panel">
        <header><div><p class="eyebrow">Account settings</p><h2 id="cancellation-title">Cancel subscription and delete account?</h2></div><button id="close-cancellation" class="camera-dialog__close" type="button" aria-label="Close cancellation confirmation">×</button></header>
        <div id="cancellation-description" class="cancellation-dialog__details">
          <p>This will delete all your profile and try-on photos permanently after 30 days. Do you want to continue?</p>
          <p>Your account remains unchanged unless you explicitly select Yes, Cancel.</p>
        </div>
        <p id="cancellation-status" class="form-status status-panel" role="status" aria-live="polite"></p>
        <div class="cancellation-dialog__actions">
          <button id="keep-subscription" class="button button--quiet" type="button">No, Keep My Account</button>
          <button id="confirm-cancellation" class="button button--danger" type="button">Yes, Cancel</button>
        </div>
      </div>
    </dialog>`;
}

async function driveApi(path, options = {}, auth = readAuth()) {
  const headers = new Headers(options.headers || {});
  if (auth?.csrfToken && options.method && !["GET", "HEAD"].includes(options.method)) {
    headers.set("X-CSRF-Token", auth.csrfToken);
  }
  if (options.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  let response;
  try {
    response = await fetch(`/api/integrations/google-drive${path}`, {
      credentials: "same-origin",
      ...options,
      headers,
    });
  } catch {
    throw networkError();
  }
  const body = response.status === 204 ? {} : await readApiBody(response);
  if (!response.ok) throw apiError(response, body);
  return body;
}

function attachDriveIntegration(auth) {
  const state = document.querySelector("#drive-connection-state");
  const status = document.querySelector("#drive-settings-status");
  const details = document.querySelector("#drive-details");
  const control = document.querySelector("#drive-auto-sync-control");
  const toggle = document.querySelector("#drive-auto-sync");
  const connect = document.querySelector("#connect-google-drive");
  const reconnect = document.querySelector("#reconnect-google-drive");
  const retry = document.querySelector("#retry-google-drive");
  const disconnect = document.querySelector("#disconnect-google-drive");
  if (!state) return;

  const render = (value) => {
    const connected = Boolean(value.connected);
    const unavailable = value.status === "UNAVAILABLE";
    state.textContent = unavailable ? "Unavailable" : connected ? "Connected" : value.reconnect_required ? "Reconnect needed" : "Not connected";
    state.dataset.state = unavailable ? "unavailable" : connected ? "connected" : value.reconnect_required ? "reconnect" : "disconnected";
    details.hidden = !connected && !value.reconnect_required;
    control.hidden = !connected;
    connect.hidden = connected || value.reconnect_required || unavailable;
    reconnect.hidden = !value.reconnect_required;
    disconnect.hidden = !connected && !value.reconnect_required;
    retry.hidden = !connected || Number(value.failed_sync_count || 0) === 0;
    toggle.checked = connected && Boolean(value.auto_sync_enabled);
    toggle.disabled = !connected;
    document.querySelector("#drive-auto-sync-note").textContent = toggle.checked
      ? "On · New completed try-ons will be backed up"
      : "Off · Enable whenever you’re ready";
    document.querySelector("#drive-account-email").textContent = value.account_email || "—";
    document.querySelector("#drive-folder").textContent = value.destination_folder || "Wearo.ai/Try-Ons";
    document.querySelector("#drive-failed-count").textContent = String(value.failed_sync_count || 0);
    document.querySelector("#drive-last-sync").textContent = value.last_successful_sync_at
      ? new Date(value.last_successful_sync_at).toLocaleString("en-IN")
      : "Not yet";
    if (unavailable) setStatus(status, "Google Drive sync is not configured on this Wearo environment.");
    else if (value.reconnect_required) setStatus(status, "Authorization expired. Reconnect Google Drive to resume syncing.", "error");
    else if (connected && !value.auto_sync_enabled) setStatus(status, "Connected. Turn on automatic sync when you are ready.");
    else setStatus(status, "");
  };

  const load = () => driveApi("/status", {}, auth).then(render).catch((error) => setStatus(status, error.message, "error"));
  connect.addEventListener("click", () => window.location.assign("/api/integrations/google-drive/connect"));
  reconnect.addEventListener("click", () => window.location.assign("/api/integrations/google-drive/connect"));
  toggle.addEventListener("change", async () => {
    toggle.disabled = true;
    try {
      const value = await driveApi("/settings", { method: "PATCH", body: JSON.stringify({ auto_sync_enabled: toggle.checked }) }, auth);
      render(value);
      setStatus(status, toggle.checked ? "New completed try-ons will sync automatically." : "Automatic sync is off.", "success");
    } catch (error) {
      toggle.checked = !toggle.checked;
      setStatus(status, error.message, "error");
    } finally {
      toggle.disabled = false;
    }
  });
  retry.addEventListener("click", async () => {
    try {
      const value = await driveApi("/retry", { method: "POST" }, auth);
      setStatus(status, `${value.retried} failed sync${value.retried === 1 ? "" : "s"} queued for retry.`, "success");
      await load();
    } catch (error) {
      setStatus(status, error.message, "error");
    }
  });
  disconnect.addEventListener("click", async () => {
    if (!await wearoConfirm({
      eyebrow: "Google Drive",
      title: "Disconnect Google Drive?",
      message: "Wearo will stop syncing new try-ons.",
      note: "Existing files and folders in Google Drive will be preserved.",
      confirmLabel: "Disconnect",
      cancelLabel: "Keep connected",
    })) return;
    try {
      await driveApi("/disconnect", { method: "POST" }, auth);
      await load();
      setStatus(status, "Google Drive disconnected. Existing Drive files were preserved.", "success");
    } catch (error) {
      setStatus(status, error.message, "error");
    }
  });

  const driveParameters = new URLSearchParams(window.location.search);
  const driveResult = driveParameters.get("drive");
  if (driveResult === "connected") setStatus(status, "Google Drive connected. Automatic sync remains off until you enable it.", "success");
  if (driveResult === "cancelled") setStatus(status, "Google Drive connection was cancelled.");
  if (driveResult === "error") {
    const errorCode = driveParameters.get("drive_error") || "GOOGLE_DRIVE_CONNECTION_FAILED";
    setStatus(status, `Google Drive connection failed (${errorCode}). Select Connect Google Drive to try again.`, "error");
  }
  load();
}

function pendingDeletionView() {
  return `
    <section class="pending-deletion" aria-labelledby="pending-deletion-title">
      <div class="pending-deletion__icon" aria-hidden="true">◷</div>
      <p class="eyebrow">Cancellation confirmed</p>
      <h1 id="pending-deletion-title">Your account is scheduled for deletion</h1>
      <p id="pending-deletion-message" class="lede">Loading your deletion date…</p>
      <div class="notice" role="note">Your profile and try-on photos remain retained until the scheduled deletion date.</div>
      <button id="pending-logout" class="button button--quiet button--full" type="button">Sign out</button>
      <p id="pending-deletion-status" class="form-status status-panel" role="status" aria-live="polite"></p>
    </section>`;
}

function designsView() {
  return `
    <header class="mobile-title">
      <p class="eyebrow">Your wardrobe, imagined</p>
      <h1>Design Studio</h1>
      <p>Create a wearable design from garment photos and details. Blouse designs use 1 credit without a photo or with one photo, or 2 credits with both photos; each design is kept for one year.</p>
    </header>
    <section class="consumer-card" aria-label="Design credit balance">
      <strong id="design-credit-summary">Checking your design credits…</strong>
      <small id="design-credit-note">Blouse designs use 1 credit without a photo or with one photo, or 2 credits with both photos.</small>
      <a id="design-buy-credits" class="button button--quiet" href="/app/payments" hidden>Buy try-ons</a>
    </section>
    <form id="design-form" class="consumer-card">
      <label>Design category
        <select id="design-category" name="category">
          <option value="BLOUSE">Blouse</option><option value="LEHENGA">Lehenga</option>
        </select>
      </label>
      <div id="design-references" class="design-reference-grid"></div>
      <label>Describe your design <small>(optional)</small>
        <textarea name="prompt" maxlength="2000" placeholder="For example: a festive silk blouse with a boat neck, elbow sleeves, and antique gold embroidery"></textarea>
      </label>
      <div id="design-customization" class="profile-photo-grid"></div>
      <p id="design-presentation-note" class="field-help"></p>
      <button id="create-design" class="button button--primary button--full" type="submit" data-design-mode="STANDARD">Create design · 1 credit</button>
      <button id="create-blouse-varieties" class="button button--quiet button--full" type="submit" data-design-mode="BLOUSE_VARIETIES">Explore all blouse varieties · 1 credit</button>
      <p id="design-status" class="form-status status-panel" role="status" aria-live="polite"></p>
    </form>
    <section class="design-library-section" aria-labelledby="saved-designs-title">
      <div class="section-heading"><div><p class="eyebrow">My Designs</p><h2 id="saved-designs-title">Saved designs</h2></div></div>
      <div id="design-library" class="looks-gallery design-library" aria-live="polite">Loading your designs…</div>
    </section>`;
}

function attachDesignsFlow(auth) {
  const form = document.querySelector("#design-form");
  const category = document.querySelector("#design-category");
  const references = document.querySelector("#design-references");
  const customizationFields = document.querySelector("#design-customization");
  const presentationNote = document.querySelector("#design-presentation-note");
  const status = document.querySelector("#design-status");
  const summary = document.querySelector("#design-credit-summary");
  const note = document.querySelector("#design-credit-note");
  const buyCredits = document.querySelector("#design-buy-credits");
  const submit = document.querySelector("#create-design");
  const varietyButton = document.querySelector("#create-blouse-varieties");
  const library = document.querySelector("#design-library");
  let files = [];

  const designConfiguration = {
    BLOUSE: {
      references: [["Saree photo (optional)", "colour, border, and motif that your blouse should complement"], ["Blouse photo (optional)", "the blouse colour and base design to adapt"]],
      minimumPhotos: 0,
      fields: ["neck", "sleeves", "embroidery"],
      placeholder: "For example: turn this into a festive blouse that complements the saree border",
      presentationNote: "Saree and blouse photos are optional. Add either photo, both, or neither. Create design gives one blouse in four views: front, back, side, and a close-up detail. Explore all blouse varieties gives a larger six-look board with a name and details for every design; it uses your photos but ignores this brief and the selected options. If you have a saved full-body or close-up profile photo, we use it where the person is visible; otherwise, we use a generic adult model.",
    },
    LEHENGA: {
      references: [["Lehenga photo", "optional: silhouette, panels, colour, and embroidery inspiration"]],
      minimumPhotos: 0,
      fields: ["lehenga_colour", "dupatta_colour", "embroidery"],
      placeholder: "For example: a bridal lehenga with rich traditional embroidery and a contrasting dupatta",
      presentationNote: "Your lehenga result is shown as a product design image.",
    },
  };
  const selectOptions = {
    neck: ["Choose a neck style", "Round neck", "V-neck", "Boat neck", "Square neck", "Sweetheart neck", "High neck", "Collared neck", "Halter neck"],
    sleeves: ["Choose a sleeve style", "Sleeveless", "Cap sleeves", "Short sleeves", "Elbow sleeves", "Three-quarter sleeves", "Full sleeves", "Bell sleeves", "Puff sleeves"],
    embroidery: ["Choose embroidery", "No", "Threadwork", "Zardozi", "Sequin work", "Mirror work", "Beadwork", "Appliqué work"],
    lehenga_colour: ["Choose lehenga colour", "Red", "Maroon", "Pink", "Gold", "Ivory", "Green", "Blue", "Purple", "Black", "Use photo colours"],
    dupatta_colour: ["Choose dupatta colour", "Matching lehenga", "Contrasting red", "Contrasting pink", "Contrasting gold", "Contrasting green", "Contrasting blue", "Ivory", "Use photo colours"],
  };
  const fieldLabels = {
    neck: "Neck", sleeves: "Sleeves", embroidery: "Embroidery", lehenga_colour: "Lehenga colour", dupatta_colour: "Dupatta colour",
  };

  const configuration = () => designConfiguration[category.value];
  const referenceSlots = () => configuration().references;
  const minimumPhotos = () => configuration().minimumPhotos ?? referenceSlots().length;
  const selectedReferences = () => files
    .map((file, index) => file ? {
      file,
      role: category.value === "BLOUSE" ? (index === 0 ? "SAREE" : "BLOUSE") : "SAREE",
    } : null)
    .filter(Boolean);
  const creditCost = () => category.value === "BLOUSE"
    ? Math.max(selectedReferences().length, 1)
    : 3;
  const creditLabel = (designMode) => {
    const cost = creditCost();
    const suffix = `${cost} credit${cost === 1 ? "" : "s"}`;
    return designMode === "BLOUSE_VARIETIES"
      ? `Explore all blouse varieties · ${suffix}`
      : `Create design · ${suffix}`;
  };
  const updateCreditUi = () => {
    const cost = creditCost();
    const suffix = `${cost} credit${cost === 1 ? "" : "s"}`;
    if (category.value === "BLOUSE") {
      const photoDescription = selectedReferences().length > 1
        ? "both photos"
        : selectedReferences().length === 1
          ? "one photo"
          : "no photo";
      note.textContent = `This blouse design uses ${suffix} with ${photoDescription}.`;
    } else {
      note.textContent = "Lehenga designs use 3 try-on credits.";
    }
    submit.textContent = creditLabel("STANDARD");
    varietyButton.textContent = creditLabel("BLOUSE_VARIETIES");
  };
  const updateActionAvailability = (canGenerate = false) => {
    const hasRequiredPhotos = selectedReferences().length >= minimumPhotos();
    const canUseAction = category.value === "BLOUSE"
      ? hasRequiredPhotos
      : hasRequiredPhotos && canGenerate;
    submit.disabled = !canUseAction;
    varietyButton.disabled = category.value !== "BLOUSE" || !canUseAction;
  };

  const renderCustomization = () => {
    customizationFields.innerHTML = configuration().fields.map((field) => `
      <label>${fieldLabels[field]}<select name="${field}">${selectOptions[field].map((option, index) => `<option value="${index ? option : ""}">${option}</option>`).join("")}</select></label>`).join("");
    form.elements.prompt.placeholder = configuration().placeholder;
    presentationNote.textContent = configuration().presentationNote;
    varietyButton.hidden = category.value !== "BLOUSE";
    updateCreditUi();
    updateActionAvailability();
  };

  const renderReferences = () => {
    files = [];
    references.innerHTML = referenceSlots().map(([label, hint], index) => `
      <label class="design-reference-upload">
        <span class="design-reference-upload__icon" aria-hidden="true">↑</span>
        <span class="design-reference-upload__copy"><strong>${label}</strong><small>${hint}</small></span>
        <span class="design-reference-upload__action" data-design-reference-label="${index}">Choose photo</span>
        <input type="file" data-design-reference="${index}" accept="image/jpeg,image/png,image/webp" />
      </label>`).join("");
    references.querySelectorAll("[data-design-reference]").forEach((input) => {
      input.addEventListener("change", () => {
        const file = input.files?.[0] || null;
        const index = Number(input.dataset.designReference);
        files[index] = file;
        const slot = input.closest(".design-reference-upload");
        slot.classList.toggle("is-selected", Boolean(file));
        slot.querySelector(`[data-design-reference-label="${index}"]`).textContent = file?.name || "Choose photo";
        updateCreditUi();
        updateActionAvailability();
        loadAllowance();
      });
    });
  };

  const loadAllowance = async () => {
    try {
      const count = category.value === "BLOUSE" ? selectedReferences().length : 1;
      const allowance = await api(`/me/design-allowance?category=${encodeURIComponent(category.value)}&reference_count=${count}`, {}, auth);
      summary.textContent = allowance.unlimited
        ? "Unlimited local testing designs"
        : `${allowance.available_credits} try-on credit${allowance.available_credits === 1 ? "" : "s"} available`;
      note.textContent = allowance.notice;
      buyCredits.hidden = Boolean(allowance.can_generate);
      updateActionAvailability(allowance.can_generate);
    } catch (error) {
      setStatus(status, error.message, "error");
      updateActionAvailability();
    }
  };

  const loadDesigns = async () => {
    try {
      const designs = await api("/me/designs?page=1&page_size=12", {}, auth);
      library.innerHTML = designs.items?.length ? designs.items.map((design) => `
        <article class="look-card"><a class="look-card__image" href="${API_BASE}/assets/${encodeURIComponent(design.result_asset_id)}"><img src="${API_BASE}/assets/${encodeURIComponent(design.result_asset_id)}" alt="${escapeHtml(design.category)} design" loading="lazy" /></a>
          <div class="look-card__meta"><strong>${escapeHtml(design.category.replaceAll("_", " "))}</strong><small>Saved for one year</small>
          <div class="look-card__actions"><a class="icon-button" href="/app/?design_asset=${encodeURIComponent(design.result_asset_id)}" aria-label="Try this design on" title="Try on">✦</a><a class="icon-button" href="${API_BASE}/assets/${encodeURIComponent(design.result_asset_id)}" download aria-label="Download design" title="Download">↓</a>
          <button class="icon-button" type="button" data-delete-design="${escapeHtml(design.design_id)}" aria-label="Delete design" title="Delete">⌫</button></div></div></article>`).join("")
        : "<p class=\"field-help\">Your completed designs will appear here.</p>";
    } catch (error) {
      library.textContent = error.message;
    }
  };

  category.addEventListener("change", () => {
    renderReferences();
    renderCustomization();
    loadAllowance();
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const designMode = event.submitter?.dataset.designMode === "BLOUSE_VARIETIES"
      ? "BLOUSE_VARIETIES"
      : "STANDARD";
    const actionButton = designMode === "BLOUSE_VARIETIES" ? varietyButton : submit;
    const selected = selectedReferences();
    if (!form.reportValidity() || selected.length < minimumPhotos()) {
      setStatus(status, category.value === "BLOUSE"
        ? "Add a saree photo, a blouse photo, or continue without a photo."
        : "Upload every required design photo before creating your design.", "error");
      return;
    }
    submit.disabled = true;
    varietyButton.disabled = true;
    setButtonBusy(
      actionButton,
      true,
      designMode === "BLOUSE_VARIETIES" ? "Creating varieties…" : "Creating design…",
      creditLabel(designMode),
    );
    setStatus(status, "Uploading your private design photos…");
    try {
      const uploaded = await Promise.all(selected.map(({ file }) => upload("DESIGN_REFERENCE", file, auth)));
      const customization = designMode === "BLOUSE_VARIETIES"
        ? {}
        : Object.fromEntries(
          configuration().fields.map((name) => [name, form.elements[name].value.trim()]).filter(([, value]) => value),
        );
      const design = await api("/me/designs", {
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          category: category.value,
          design_mode: designMode,
          prompt: designMode === "BLOUSE_VARIETIES" ? "" : form.elements.prompt.value.trim(),
          customization,
          reference_asset_ids: uploaded.map((asset) => asset.asset_id),
          reference_roles: selected.map(({ role }) => role),
        }),
      }, auth);
      setStatus(status, "Your design is ready and saved for one year.", "success");
      form.reset();
      renderReferences();
      renderCustomization();
      await Promise.all([loadAllowance(), loadDesigns()]);
      window.location.hash = `design-${design.design_id}`;
    } catch (error) {
      setStatus(status, error.message, "error");
      if (error.code === "DESIGN_CREDITS_REQUIRED") buyCredits.hidden = false;
      await loadAllowance();
    } finally {
      setButtonBusy(
        actionButton,
        false,
        designMode === "BLOUSE_VARIETIES" ? "Creating varieties…" : "Creating design…",
        creditLabel(designMode),
      );
      await loadAllowance();
    }
  });
  library.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-delete-design]");
    if (!button || !await wearoConfirm({ eyebrow: "Saved design", title: "Delete this design?", message: "Its result and private references will be scheduled for deletion.", confirmLabel: "Delete", cancelLabel: "Keep design" })) return;
    try {
      await api(`/me/designs/${encodeURIComponent(button.dataset.deleteDesign)}`, { method: "DELETE" }, auth);
      await loadDesigns();
    } catch (error) { setStatus(status, error.message, "error"); }
  });
  renderReferences();
  renderCustomization();
  loadAllowance();
  loadDesigns();
}

const MEASUREMENT_FIELDS = {
  BLOUSE: ["bust", "shoulder", "armhole", "sleeve_length", "blouse_length"],
  SAREE: ["bust", "shoulder", "armhole", "sleeve_length", "blouse_length", "waist", "hips", "petticoat_length"],
  KURTI: ["bust", "waist", "hips", "shoulder", "sleeve_length", "kurti_length"],
  LEHENGA: ["bust", "waist", "hips", "lehenga_length", "blouse_length"],
  DRESS: ["bust", "waist", "hips", "shoulder", "sleeve_length", "dress_length"],
  T_SHIRT: ["bust", "waist", "shoulder", "sleeve_length", "top_length"],
  OTHER: ["bust", "waist", "hips", "shoulder", "length"],
};

const MEASUREMENT_LABELS = {
  bust: "Bust", shoulder: "Shoulder", armhole: "Armhole", sleeve_length: "Sleeve length",
  blouse_length: "Blouse length", waist: "Waist", hips: "Hips", petticoat_length: "Petticoat length",
  kurti_length: "Kurti length", lehenga_length: "Lehenga length", dress_length: "Dress length",
  top_length: "Top length", length: "Length",
};

function measurementsView() {
  return `
    <header class="mobile-title">
      <p class="eyebrow">Private sizing profile</p><h1>My Measurements</h1>
      <p>Save the measurements that match an apparel category. Share a clear Wearo.ai measurement card through any app on your device when you choose.</p>
    </header>
    <form id="measurement-form" class="consumer-card">
      <label>Garment category
        <select id="measurement-category" name="category">
          <option value="BLOUSE">Blouse</option><option value="SAREE">Saree</option>
          <option value="KURTI">Kurti</option><option value="LEHENGA">Lehenga</option>
          <option value="DRESS">Dress</option><option value="T_SHIRT">T-shirt</option><option value="OTHER">Other apparel</option>
        </select>
      </label>
      <label>Wearer name<input id="measurement-name" name="person_name" autocomplete="name" maxlength="120" required placeholder="Name for this measurement card" /></label>
      <p class="field-help">All values are in centimetres. They are private to your account unless you choose Share.</p>
      <div id="measurement-fields" class="profile-photo-grid"></div>
      <button id="save-measurements" class="button button--primary button--full" type="submit">Save measurements</button>
      <div class="profile-library__actions">
        <button id="share-measurements" class="button button--quiet" type="button" hidden>Share measurement card</button>
        <button id="delete-measurements" class="button button--quiet" type="button" hidden>Delete this category</button>
      </div>
      <p id="measurement-status" class="form-status status-panel" role="status" aria-live="polite"></p>
    </form>`;
}

function attachMeasurementsFlow(auth) {
  const form = document.querySelector("#measurement-form");
  const category = document.querySelector("#measurement-category");
  const fields = document.querySelector("#measurement-fields");
  const name = document.querySelector("#measurement-name");
  const status = document.querySelector("#measurement-status");
  const save = document.querySelector("#save-measurements");
  const share = document.querySelector("#share-measurements");
  const remove = document.querySelector("#delete-measurements");
  let savedProfile = null;

  const renderFields = (values = {}) => {
    fields.innerHTML = MEASUREMENT_FIELDS[category.value].map((field) => `
      <label>${MEASUREMENT_LABELS[field]} (cm)
        <input name="measurement_${field}" type="number" inputmode="decimal" min="10" max="300" step="0.1" required value="${values[field] ?? ""}" />
      </label>`).join("");
  };

  const load = async () => {
    savedProfile = null;
    share.hidden = true;
    remove.hidden = true;
    renderFields();
    try {
      const profile = await api(`/me/measurements/${encodeURIComponent(category.value)}`, {}, auth);
      savedProfile = profile;
      name.value = profile.person_name;
      renderFields(profile.measurements);
      share.hidden = false;
      remove.hidden = false;
      setStatus(status, `Saved ${new Date(profile.updated_at).toLocaleDateString("en-IN")}.`, "success");
    } catch (error) {
      if (error.code === "MEASUREMENT_UNAVAILABLE") return;
      setStatus(status, error.message, "error");
    }
  };

  category.addEventListener("change", load);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const measurements = Object.fromEntries(MEASUREMENT_FIELDS[category.value].map((field) => [
      field,
      Number(form.elements[`measurement_${field}`].value),
    ]));
    setButtonBusy(save, true, "Saving measurements…", "Save measurements");
    try {
      savedProfile = await api(`/me/measurements/${encodeURIComponent(category.value)}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ person_name: name.value.trim(), unit: "CM", measurements }),
      }, auth);
      share.hidden = false;
      remove.hidden = false;
      setStatus(status, "Measurements saved privately. You control when they are shared.", "success");
    } catch (error) {
      setStatus(status, error.message, "error");
    } finally {
      setButtonBusy(save, false, "Saving measurements…", "Save measurements");
    }
  });
  share.addEventListener("click", async () => {
    if (!savedProfile) return;
    const lines = [
      "Wearo.ai Measurement Card",
      `Name: ${savedProfile.person_name}`,
      `Category: ${savedProfile.category.replaceAll("_", " ")}`,
      "Measurements (cm):",
      ...savedProfile.fields.map((field) => `${MEASUREMENT_LABELS[field]}: ${savedProfile.measurements[field]} cm`),
    ];
    const text = lines.join("\n");
    try {
      if (navigator.share) await navigator.share({ title: "Wearo.ai measurements", text });
      else if (navigator.clipboard) {
        await navigator.clipboard.writeText(text);
        setStatus(status, "Measurement card copied. Paste it into any channel.", "success");
      } else {
        setStatus(status, text, "success");
      }
    } catch (error) {
      if (error.name !== "AbortError") setStatus(status, "Could not open sharing. Try again or copy the card.", "error");
    }
  });
  remove.addEventListener("click", async () => {
    if (!await wearoConfirm({ eyebrow: "Measurements", title: "Delete these measurements?", message: "This removes the saved details for the selected category.", confirmLabel: "Delete", cancelLabel: "Keep" })) return;
    try {
      await api(`/me/measurements/${encodeURIComponent(category.value)}`, { method: "DELETE" }, auth);
      name.value = "";
      savedProfile = null;
      share.hidden = true;
      remove.hidden = true;
      renderFields();
      setStatus(status, "Measurements deleted.", "success");
    } catch (error) { setStatus(status, error.message, "error"); }
  });
  load();
}

function historyView() {
  return `
    <header class="mobile-title looks-title"><p class="eyebrow">Your wardrobe</p><h1 class="sr-only">Your try-ons</h1><p>Completed try-ons remain available for up to 30 days.</p></header>
    <section id="queue-panel" class="queue-panel" hidden>
      <div class="queue-panel__heading"><div><p class="eyebrow">Generation activity</p><h2>Queue details</h2></div><span id="queue-count" class="status-chip"></span></div>
      <div id="queue-list" class="queue-list"></div>
    </section>
    <p id="looks-status" class="form-status status-panel" role="status" aria-live="polite">Loading your private try-ons…</p>
    <section id="looks-gallery" class="looks-gallery" aria-busy="true"></section>
    <button id="looks-more" class="looks-more" type="button" hidden>Load more looks</button>
    <dialog id="look-preview-dialog" class="look-preview-dialog" aria-labelledby="look-preview-title">
      <div class="look-preview-dialog__header"><div><p class="eyebrow">Saved look</p><h2 id="look-preview-title">Try-on preview</h2></div><button id="close-look-preview" type="button" aria-label="Close try-on preview">×</button></div>
      <img id="look-preview-image" alt="" />
    </dialog>`;
}

function paymentsView() {
  return `
    <section class="consumer-package-section" aria-labelledby="consumer-packages-title">
      <div class="section-heading"><h2 id="consumer-packages-title">Try-on packages</h2></div>
      <div id="consumer-package-list" class="consumer-package-grid" aria-live="polite" aria-label="Available try-on packages">Loading available packages…</div>
      <div id="consumer-package-purchase" class="consumer-package-purchase" hidden>
        <p id="consumer-package-selection-hint">Select one package to enable Buy.</p>
        <button id="consumer-buy-button" class="consumer-buy-button" type="button" disabled aria-describedby="consumer-package-selection-hint" aria-busy="false">${purchaseIcon}<span>Buy</span></button>
      </div>
      <p id="consumer-payment-status" class="form-status status-panel consumer-payment-status" role="status" aria-live="polite"></p>
    </section>
    <div class="consumer-billing-history-action">
      <button id="consumer-billing-history-toggle" class="consumer-billing-history-toggle" type="button" aria-label="View payment history" title="View payment history" aria-expanded="false" aria-controls="consumer-billing-history">
        <svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6M9 16h3"/></svg>
      </button>
    </div>
    <section id="consumer-billing-history" class="consumer-billing-history" aria-labelledby="consumer-billing-history-title" hidden>
      <div class="section-heading consumer-billing-history__heading"><div><p class="eyebrow">Your payments</p><h2 id="consumer-billing-history-title">Billing history</h2><p>Completed, failed, pending, and refunded purchases appear here.</p></div><a class="consumer-billing-history__download" href="/api/v1/me/billing-history.pdf" download="wearo-billing-history.pdf" aria-label="Download complete billing history as PDF" title="Download complete billing history as PDF"><svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v12m0 0 4-4m-4 4-4-4"/><path d="M5 18v3h14v-3"/></svg></a></div>
      <div id="consumer-billing-history-list" class="consumer-billing-history__list" aria-live="polite"></div>
      <button id="consumer-billing-history-more" class="consumer-billing-history__more" type="button" hidden>Load more</button>
    </section>
    <section class="consumer-policy-grid" aria-label="Consumer pricing and policy summary">
      <article class="consumer-policy-card consumer-policy-card--highlight">
        <span aria-hidden="true">05</span><div><h2>First five free</h2><p>Each eligible new individual account receives five free try-ons. Free credits have no cash value and cannot be transferred.</p></div>
      </article>
      <article class="consumer-policy-card">
        <span aria-hidden="true">✓</span><div><h2>Charged on delivery</h2><p>A credit is used only when a try-on is successfully delivered. Failures, pre-processing cancellations, and non-delivered results are automatically recredited.</p></div>
      </article>
      <article class="consumer-policy-card">
        <span aria-hidden="true">◷</span><div><h2>Credit validity</h2><p>Purchased credits do not expire while the account remains active. Any promotional expiry date will be shown before acceptance and in the wallet.</p></div>
      </article>
      <article class="consumer-policy-card">
        <span aria-hidden="true">↺</span><div><h2>Cancellation and refunds</h2><p>You can leave checkout before payment. Duplicate or incorrect payments and paid services Wearo cannot deliver are eligible for review. Approved cash refunds return to the original payment method.</p></div>
      </article>
      <article class="consumer-policy-card">
        <span aria-hidden="true">◇</span><div><h2>Digital service delivery</h2><p>Processing starts after images and consent are submitted. AI try-ons are visual representations—not guarantees of fit, size, colour, material, or purchase outcome.</p></div>
      </article>
      <article class="consumer-policy-card">
        <span aria-hidden="true">?</span><div><h2>Support and complaints</h2><p>Payment, credit, privacy, and quality issues will receive a trackable support reference. Consumer complaints are acknowledged within 48 hours and targeted for resolution within one month.</p></div>
      </article>
    </section>
    <section class="privacy-card consumer-payment-privacy" role="note"><span aria-hidden="true">⌾</span><div><strong>Private by design</strong><p>Personal images are used to provide the try-on and are not authorised for model training. Payment details are entered only in Razorpay's secure checkout.</p></div></section>`;
}

const purchaseIcon = `<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M6.5 8.5h11l-1 11h-9z"/><path d="M9 9V6.5a3 3 0 0 1 6 0V9"/><path d="m18.2 3 .5 1.3L20 4.8l-1.3.5-.5 1.3-.5-1.3-1.3-.5 1.3-.5z"/></svg>`;

function livePaymentOriginIsApproved(keyId) {
  if (!String(keyId).startsWith("rzp_live_")) return true;
  const host = window.location.hostname.toLowerCase();
  return host === "wearo.ai" || host.endsWith(".wearo.ai");
}

function razorpayCustomerOptions(auth) {
  const destination = String(auth?.destination || "").trim();
  const name = String(auth?.displayName || "").trim();
  if (!destination) return name ? { prefill: { name } } : {};
  if (destination.includes("@")) {
    return {
      prefill: { email: destination, ...(name ? { name } : {}) },
      hidden: { contact: true },
    };
  }
  const compactContact = destination.replace(/[\s()-]/g, "");
  const contact = /^\d{10}$/.test(compactContact)
    ? `+91${compactContact}`
    : /^91\d{10}$/.test(compactContact)
      ? `+${compactContact}`
      : compactContact;
  return {
    prefill: { contact, ...(name ? { name } : {}) },
    hidden: { contact: true },
  };
}

async function buyConsumerPackage(item, button, status, auth) {
  const idleMarkup = `${purchaseIcon}<span>Buy</span>`;
  button.disabled = true;
  button.setAttribute("aria-busy", "true");
  button.innerHTML = '<span class="consumer-buy-button__spinner" aria-hidden="true"></span><span>Preparing checkout…</span>';
  setStatus(status, "Creating your secure Razorpay checkout…");
  try {
    if (typeof window.Razorpay !== "function") {
      throw new Error("Secure checkout could not be loaded. Check your connection and retry.");
    }
    const order = await api("/me/topup-orders", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        retail_package_id: item.retail_package_id,
        idempotency_key: crypto.randomUUID(),
      }),
    }, auth);
    if (!livePaymentOriginIsApproved(order.key_id)) {
      throw new Error(
        "Live payments must be opened from the Razorpay-approved wearo.ai website. Use Test Mode locally or deploy this build to wearo.ai.",
      );
    }
    const checkoutLogo = await razorpayCheckoutLogo();
    let checkout;
    let paymentSettled = false;
    const resetButton = () => {
      button.disabled = false;
      button.setAttribute("aria-busy", "false");
      button.innerHTML = idleMarkup;
    };
    const closeCheckout = (message, tone) => {
      sessionStorage.setItem(PAYMENT_FLASH_KEY, JSON.stringify({ message, tone }));
      window.setTimeout(() => {
        checkout?.close();
        window.setTimeout(() => {
          const checkoutStillOpen = document.querySelector(
            '.razorpay-container, iframe[src*="razorpay.com"]',
          );
          if (checkoutStillOpen) window.location.reload();
          else sessionStorage.removeItem(PAYMENT_FLASH_KEY);
        }, 700);
      }, 150);
    };
    const showConfirmedPayment = async () => {
      if (paymentSettled) return;
      paymentSettled = true;
      const message = `${item.name} added — your tokens are ready to use.`;
      closeCheckout(message, "success");
      setStatus(status, message, "success");
      resetButton();
      if (!document.querySelector("#consumer-billing-history")?.hidden) {
        await loadConsumerBillingHistory(auth);
      }
    };
    checkout = new window.Razorpay({
      key: order.key_id,
      amount: order.amount_minor,
      currency: order.currency,
      name: "Wearo.ai",
      image: checkoutLogo,
      description: `${item.name} · ${Number(item.total_tokens).toLocaleString("en-IN")} tokens`,
      order_id: order.provider_order_id,
      ...razorpayCustomerOptions(auth),
      handler: async (payment) => {
        setStatus(status, "Payment received. Verifying it securely…");
        const verificationController = new AbortController();
        const verificationTimeout = window.setTimeout(
          () => verificationController.abort(),
          20_000,
        );
        try {
          const verification = await api("/me/verify-payment", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(payment),
            signal: verificationController.signal,
          }, auth);
          if (verification.pending) {
            setStatus(status, "Payment authorised. We are waiting for Razorpay to confirm capture.");
          } else {
            await showConfirmedPayment();
          }
        } catch (error) {
          const message = error.name === "AbortError"
            ? "Payment was received, but confirmation is taking longer than expected. Check Payment history shortly; do not pay again."
            : `Payment verification failed: ${error.message}`;
          setStatus(status, message, "error");
        } finally {
          window.clearTimeout(verificationTimeout);
        }
      },
      modal: { ondismiss: () => {
        if (paymentSettled) return;
        setStatus(status, "Checkout closed. You were not charged by Wearo.");
        resetButton();
      } },
      theme: { color: "#5b244f", backdrop_color: "#f4edf6" },
    });
    checkout.on("payment.failed", (response) => {
      paymentSettled = true;
      const message = response.error?.description || "Payment failed. Please try again.";
      closeCheckout(message, "error");
      setStatus(status, message, "error");
      resetButton();
    });
    checkout.open();
  } catch (error) {
    setStatus(status, error.message, "error");
    button.disabled = false;
    button.setAttribute("aria-busy", "false");
    button.innerHTML = idleMarkup;
  }
}

async function loadConsumerBillingHistory(auth, { page = 1, append = false } = {}) {
  const list = document.querySelector("#consumer-billing-history-list");
  const loadMore = document.querySelector("#consumer-billing-history-more");
  if (!list) return;
  if (append && loadMore) {
    loadMore.disabled = true;
    loadMore.textContent = "Loading…";
  } else {
    list.textContent = "Loading billing history…";
  }
  try {
    const query = new URLSearchParams({ page: String(page), page_size: "10" });
    const history = await api(`/me/billing-history?${query}`, {}, auth);
    const markup = history.items?.length
      ? history.items.map((item) => {
        const amount = new Intl.NumberFormat("en-IN", {
          style: "currency", currency: item.currency || "INR",
        }).format(Number(item.amount_minor) / 100);
        const state = String(item.state || "PENDING").toLowerCase();
        const date = new Date(item.paid_at || item.created_at).toLocaleString("en-IN", {
          dateStyle: "medium", timeStyle: "short",
        });
        const reference = item.receipt_number
          ? `<span>Receipt ${escapeHtml(item.receipt_number)}</span>`
          : "";
        return `<article class="consumer-billing-row"><div><strong>${escapeHtml(item.package_name || "Try-on credits")}</strong><span>${escapeHtml(date)}</span>${reference}</div><div><strong>${escapeHtml(amount)}</strong><span>${Number(item.tokens || 0).toLocaleString("en-IN")} tokens</span><b class="consumer-payment-state consumer-payment-state--${escapeHtml(state)}">${escapeHtml(state)}</b></div></article>`;
      }).join("")
      : append
        ? ""
        : '<p class="consumer-billing-history__empty">No payments yet. Your first purchase will appear here.</p>';
    if (append) list.insertAdjacentHTML("beforeend", markup);
    else list.innerHTML = markup;
    if (loadMore) {
      loadMore.hidden = !history.has_next;
      loadMore.disabled = false;
      loadMore.textContent = "Load more";
      loadMore.dataset.nextPage = String(Number(history.page || page) + 1);
    }
  } catch (error) {
    if (append && loadMore) {
      loadMore.disabled = false;
      loadMore.textContent = "Try again";
    } else {
      list.innerHTML = `<p class="consumer-billing-history__empty">${escapeHtml(error.message)}</p>`;
    }
  }
}

function attachConsumerBillingHistory(auth) {
  const button = document.querySelector("#consumer-billing-history-toggle");
  const section = document.querySelector("#consumer-billing-history");
  const loadMore = document.querySelector("#consumer-billing-history-more");
  if (!button || !section) return;
  let loaded = false;
  button.addEventListener("click", async () => {
    const opening = section.hidden;
    section.hidden = !opening;
    button.setAttribute("aria-expanded", String(opening));
    const label = opening ? "Hide payment history" : "View payment history";
    button.setAttribute("aria-label", label);
    button.title = label;
    button.classList.toggle("is-active", opening);
    if (opening && !loaded) {
      loaded = true;
      await loadConsumerBillingHistory(auth);
    }
  });
  loadMore?.addEventListener("click", async () => {
    const page = Number(loadMore.dataset.nextPage || "2");
    await loadConsumerBillingHistory(auth, { page, append: true });
  });
}

async function loadConsumerPricing(auth) {
  const packages = document.querySelector("#consumer-package-list");
  const purchase = document.querySelector("#consumer-package-purchase");
  const purchaseButton = document.querySelector("#consumer-buy-button");
  const selectionHint = document.querySelector("#consumer-package-selection-hint");
  if (!packages) return;
  try {
    const tryOn = await api("/public/try-on-pricing");
    if (tryOn.status !== "PUBLISHED") {
      packages.textContent = "Packages will appear after the try-on rate is published.";
      return;
    }
    const availablePackages = Array.isArray(tryOn.packages) ? tryOn.packages : [];
    packages.innerHTML = availablePackages.length
      ? availablePackages.map((item) => {
        const tier = String(item.name).trim().toLowerCase();
        const tierClass = tier === "silver" || tier === "gold" ? ` consumer-package-card--${tier}` : "";
        return `<button class="consumer-package-card${tierClass}" type="button" data-retail-package-id="${escapeHtml(item.retail_package_id)}" aria-pressed="false"><span class="consumer-package-card__name">${escapeHtml(item.name)}</span><strong>₹${(Number(item.final_amount_minor) / 100).toFixed(2)}</strong><span class="consumer-package-card__tax">Including GST ${(Number(item.gst_basis_points) / 100).toFixed(0)}%</span><b>${Number(item.total_tokens).toLocaleString("en-IN")} tokens · About ${Number(item.number_of_tryons).toLocaleString("en-IN")} try-ons</b><span class="consumer-package-card__selected" aria-hidden="true">✓</span></button>`;
      }).join("")
      : '<p class="consumer-package-empty">No packages are currently published.</p>';
    const items = new Map(availablePackages.map((item) => [String(item.retail_package_id), item]));
    const status = document.querySelector("#consumer-payment-status");
    let selectedItem = null;
    if (purchase && availablePackages.length) purchase.hidden = false;
    const paymentFlash = sessionStorage.getItem(PAYMENT_FLASH_KEY);
    if (status && paymentFlash) {
      sessionStorage.removeItem(PAYMENT_FLASH_KEY);
      try {
        const flash = JSON.parse(paymentFlash);
        setStatus(status, flash.message, flash.tone);
      } catch {
        // Ignore invalid transient UI state.
      }
    }
    packages.addEventListener("click", (event) => {
      const card = event.target instanceof Element
        ? event.target.closest("[data-retail-package-id]")
        : null;
      const item = card ? items.get(card.dataset.retailPackageId) : null;
      if (!card || !item || !purchaseButton) return;
      if (purchaseButton.getAttribute("aria-busy") === "true") return;
      packages.querySelectorAll("[data-retail-package-id]").forEach((packageCard) => {
        const selected = packageCard === card;
        packageCard.classList.toggle("is-selected", selected);
        packageCard.setAttribute("aria-pressed", String(selected));
      });
      selectedItem = item;
      purchaseButton.disabled = false;
      if (selectionHint) selectionHint.textContent = `${item.name} selected.`;
    });
    purchaseButton?.addEventListener("click", () => {
      if (selectedItem && status) buyConsumerPackage(selectedItem, purchaseButton, status, auth);
    });
  } catch (error) {
    packages.textContent = "Packages are temporarily unavailable.";
  }
}

function setButtonBusy(button, busy, busyLabel, idleLabel) {
  button.disabled = busy;
  button.setAttribute("aria-busy", String(busy));
  if (button.classList.contains("icon-button")) {
    button.setAttribute("aria-label", busy ? busyLabel : idleLabel);
    button.title = busy ? busyLabel : idleLabel;
    return;
  }
  button.textContent = busy ? busyLabel : idleLabel;
}

function setStatus(element, message, tone = "info") {
  element.textContent = message;
  element.dataset.tone = tone;
}

function attachCameraCapture({ dialog, video, cameraStatus, captureButton, closeButton, onCapture }) {
  let stream = null;
  let captureContext = null;
  let requestVersion = 0;

  const stop = () => {
    requestVersion += 1;
    stream?.getTracks().forEach((track) => track.stop());
    stream = null;
    video.srcObject = null;
    captureButton.disabled = true;
  };

  const open = async (context = null) => {
    captureContext = context;
    if (!dialog.open) dialog.showModal();
    cameraStatus.textContent = "Requesting camera access…";
    stop();
    const currentRequest = requestVersion;
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error("Camera access requires a supported browser opened through HTTPS or localhost.");
      }
      const nextStream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: { ideal: "environment" } },
      });
      if (currentRequest !== requestVersion || !dialog.open) {
        nextStream.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = nextStream;
      video.srcObject = stream;
      await video.play();
      captureButton.disabled = false;
      cameraStatus.textContent = "Center the subject in the frame, then capture the photo.";
    } catch (error) {
      stop();
      if (error.name === "NotAllowedError") {
        cameraStatus.textContent = "Camera permission was denied. Allow camera access in your browser settings and try again.";
      } else if (error.name === "NotFoundError") {
        cameraStatus.textContent = "No camera was found on this device.";
      } else if (error.name === "NotReadableError") {
        cameraStatus.textContent = "The camera is already being used by another application.";
      } else {
        cameraStatus.textContent = error.message || "The camera could not be started.";
      }
    }
  };

  captureButton.addEventListener("click", async () => {
    const width = video.videoWidth;
    const height = video.videoHeight;
    if (!width || !height) {
      cameraStatus.textContent = "The camera is not ready yet. Try again in a moment.";
      return;
    }
    captureButton.disabled = true;
    cameraStatus.textContent = "Capturing photo…";
    const canvas = document.createElement("canvas");
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext("2d");
    if (!context) {
      captureButton.disabled = false;
      cameraStatus.textContent = "The photo could not be captured. Please try again.";
      return;
    }
    context.drawImage(video, 0, 0, width, height);
    const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/jpeg", 0.92));
    if (!blob) {
      captureButton.disabled = false;
      cameraStatus.textContent = "The photo could not be captured. Please try again.";
      return;
    }
    try {
      await onCapture(
        new File([blob], `wearo-camera-${Date.now()}.jpg`, { type: "image/jpeg" }),
        captureContext,
      );
      dialog.close();
    } catch (error) {
      captureButton.disabled = false;
      cameraStatus.textContent = error.message || "The photo could not be saved.";
    }
  });

  closeButton.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", stop);
  window.addEventListener("pagehide", stop, { once: true });

  return { open, stop };
}

function attachInstallButton() {
  const button = document.querySelector("#install-app");
  if (installPrompt) button?.removeAttribute("hidden");
  button?.addEventListener("click", async () => {
    if (!installPrompt) return;
    await installPrompt.prompt();
    installPrompt = null;
    button.setAttribute("hidden", "");
  });
}

function attachSignInFlow() {
  const form = document.querySelector("#auth-form");
  const codeStep = document.querySelector("#code-step");
  const requestButton = document.querySelector("#request-code");
  const verifyButton = document.querySelector("#verify-code");
  const status = document.querySelector("#auth-status");
  let challengeId = null;
  let verifying = false;
  const shopContext = readShopContext();
  if (shopContext) {
    const intro = document.querySelector("#consumer-auth-intro");
    intro.textContent = "Use your existing email or mobile number to start this business-sponsored try-on session.";
  }

  requestButton.addEventListener("click", async () => {
    if (form.elements.name && !form.elements.name.reportValidity()) return;
    if (!form.elements.destination.reportValidity()) return;
    const destination = form.elements.destination.value.trim();
    challengeId = null;
    setStatus(status, "Requesting your sign-in code…");
    setButtonBusy(requestButton, true, "Sending…", "Send sign-in code");
    try {
      const result = await api("/auth/email-otp/request", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ destination, purpose: "SIGN_IN" }),
      });
      challengeId = result.challenge_id;
      codeStep.hidden = false;
      form.elements.code.required = true;
      setStatus(status, result.message, "success");
      form.elements.code.focus();
    } catch (error) {
      setStatus(status, error.message, "error");
    } finally {
      setButtonBusy(requestButton, false, "Sending…", "Send again");
    }
  });

  verifyButton.addEventListener("click", async () => {
    if (verifying) return;
    if (!challengeId) return setStatus(status, "Press Send sign-in code first.", "error");
    if (!form.elements.code.reportValidity()) return;
    verifying = true;
    setStatus(status, "Checking your code…");
    setButtonBusy(verifyButton, true, "Signing in…", "Continue");
    try {
      const result = await api("/auth/email-otp/verify", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ challenge_id: challengeId, code: form.elements.code.value.trim() }),
      });
      const auth = {
        csrfToken: result.csrf_token,
        hasProfile: result.has_person_profile,
        destination: form.elements.destination.value.trim(),
        displayName: form.elements.name?.value.trim() || "",
        identityVersion: AUTH_IDENTITY_VERSION,
        accountStatus: "ACTIVE",
        expiresAt: result.expires_at,
      };
      saveAuth(auth);
      if (shopContext) {
        try {
          await ensureSponsoredSession(auth);
        } catch (error) {
          if (!["TRYONS_PAUSED", "SUBSCRIPTION_CANCELLED"].includes(error.code)) throw error;
        }
      }
      const restorationDate = result.restored_from_deletion_at
        ? new Date(result.restored_from_deletion_at).toLocaleDateString()
        : null;
      setStatus(status, restorationDate
        ? `Account restored. It had been scheduled for permanent deletion on ${restorationDate}.`
        : auth.hasProfile
          ? "Signed in. Opening your fitting room…"
          : "Account ready. Let’s create your profile…", "success");
      const nextLocation = shopContext
        ? window.location.href
        : (auth.hasProfile ? "/app/" : "/app/profile");
      window.setTimeout(() => window.location.assign(nextLocation), restorationDate ? 1200 : 350);
    } catch (error) {
      setStatus(status, error.message, "error");
      verifying = false;
      setButtonBusy(verifyButton, false, "Signing in…", "Continue");
    }
  });
}

async function upload(kind, file, auth) {
  const preparedFile = await optimizeImageForUpload(file, kind);
  const data = new FormData();
  data.set("kind", kind);
  data.set("image", preparedFile);
  return api("/assets", { method: "POST", body: data }, auth);
}

function attachProfileFlow(auth) {
  const form = document.querySelector("#profile-form");
  const shopContext = readShopContext();
  const fullBodyInput = form.elements.namedItem("full_body");
  const closeUpInput = form.elements.namedItem("close_up");
  const additionalPhotosInput = form.elements.namedItem("additional_photos");
  const consentFields = document.querySelector("#consent-fields");
  const optionalConsent = document.querySelector("#optional-consent");
  const fullBodyPreview = document.querySelector("#full-body-preview");
  const closeUpPreview = document.querySelector("#close-up-preview");
  const submit = document.querySelector("#save-profile");
  const status = document.querySelector("#profile-status");
  const photoLibrary = document.querySelector("#profile-photo-library");
  const photoCount = document.querySelector("#profile-photo-count");
  let existingProfile = null;
  const previewUrls = new Map();
  const selectedProfileFiles = new Map();
  let additionalFiles = [];

  const cancellationDialog = document.querySelector("#cancellation-dialog");
  const cancellationStatus = document.querySelector("#cancellation-status");
  const confirmCancellation = document.querySelector("#confirm-cancellation");
  document.querySelector("#open-cancellation").addEventListener("click", () => {
    cancellationStatus.textContent = "";
    cancellationDialog.showModal();
  });
  const closeCancellation = () => {
    cancellationStatus.textContent = "";
    cancellationDialog.close();
  };
  document.querySelector("#close-cancellation").addEventListener("click", closeCancellation);
  document.querySelector("#keep-subscription").addEventListener("click", closeCancellation);
  cancellationDialog.addEventListener("cancel", () => {
    cancellationStatus.textContent = "";
  });
  confirmCancellation.addEventListener("click", async () => {
    setButtonBusy(
      confirmCancellation,
      true,
      "Cancelling subscription…",
      "Yes, Cancel",
    );
    setStatus(cancellationStatus, "Confirming your cancellation…");
    try {
      const lifecycle = await api("/me/account", { method: "DELETE" }, auth);
      auth.accountStatus = lifecycle.status;
      auth.deletionAt = lifecycle.deletion_at;
      saveAuth(auth);
      setStatus(
        cancellationStatus,
        `Subscription cancelled. Your account is scheduled for deletion on ${new Date(lifecycle.deletion_at).toLocaleDateString()}.`,
        "success",
      );
      window.setTimeout(() => window.location.assign("/app/account-status"), 500);
    } catch (error) {
      setStatus(cancellationStatus, error.message, "error");
      setButtonBusy(
        confirmCancellation,
        false,
        "Cancelling subscription…",
        "Yes, Cancel",
      );
    }
  });

  const setConsentRequired = (required) => {
    consentFields.hidden = !required;
    optionalConsent.hidden = !required;
    for (const checkbox of consentFields.querySelectorAll('input[type="checkbox"]')) {
      checkbox.required = required && !checkbox.hasAttribute("data-optional-consent");
    }
  };

  const showPersonImage = (preview, src, label) => {
    preview.innerHTML = `<img src="${src}" alt="${label}" />`;
  };

  const currentImages = () => {
    if (existingProfile?.images?.length) {
      return existingProfile.images.map((image) => ({
        person_asset_id: image.person_asset_id,
        consent_id: image.consent_id,
        photo_type: image.photo_type,
        label: image.label,
        is_primary: image.is_primary,
      }));
    }
    if (!existingProfile?.person_asset_id || !existingProfile?.consent_id) return [];
    return [{
      person_asset_id: existingProfile.person_asset_id,
      consent_id: existingProfile.consent_id,
      photo_type: "FULL_BODY",
      label: "Full body",
      is_primary: true,
    }];
  };

  const renderPhotoLibrary = () => {
    const replacedTypes = new Set([
      selectedProfileFiles.has("full_body") ? "FULL_BODY" : null,
      selectedProfileFiles.has("close_up") ? "CLOSE_UP" : null,
    ].filter(Boolean));
    const saved = currentImages().filter((image) => !replacedTypes.has(image.photo_type));
    const entries = [
      ...saved.map((image) => ({
        src: `${API_BASE}/assets/${encodeURIComponent(image.person_asset_id)}`,
        label: image.label,
        primary: image.is_primary,
        assetId: image.person_asset_id,
      })),
      ...Array.from(selectedProfileFiles.entries()).map(([name]) => ({
        src: previewUrls.get(name),
        label: name === "full_body" ? "New full-body photo" : "New close-up photo",
        pending: true,
        pendingName: name,
      })),
      ...additionalFiles.map((file, index) => ({
        src: previewUrls.get(`additional_${index}`),
        label: `New photo ${index + 1}`,
        pending: true,
        additionalIndex: index,
      })),
    ];
    photoCount.textContent = `${entries.length} of 10 photos`;
    photoLibrary.innerHTML = entries.length
      ? entries.map((entry) => `<figure class="profile-library__item"><img src="${entry.src}" alt="${escapeHtml(entry.label)}" /><button class="profile-library__delete" type="button" ${entry.assetId ? `data-delete-profile-asset="${escapeHtml(entry.assetId)}"` : entry.pendingName ? `data-delete-pending-photo="${escapeHtml(entry.pendingName)}"` : `data-delete-additional-photo="${entry.additionalIndex}"`} aria-label="Remove ${escapeHtml(entry.label)}" title="Remove photo">×</button><figcaption>${entry.primary ? "Primary" : entry.pending ? "Ready to save" : escapeHtml(entry.label)}</figcaption></figure>`).join("")
      : '<p class="profile-library__empty">Your saved photos will appear here.</p>';
    additionalPhotosInput.disabled = entries.length >= 10;
    document.querySelector("#capture-additional-photo").disabled = entries.length >= 10;
  };

  photoLibrary.addEventListener("click", async (event) => {
    const button = event.target instanceof Element
      ? event.target.closest(".profile-library__delete")
      : null;
    if (!button) return;
    if (!await wearoConfirm({
      eyebrow: "Profile photo",
      title: "Delete this photo?",
      message: "This photo will be removed from your profile and scheduled for permanent deletion.",
      note: "If it is your full-body, close-up, or primary photo, that association will also be removed.",
      confirmLabel: "Delete photo",
      cancelLabel: "Keep photo",
    })) return;

    const pendingName = button.dataset.deletePendingPhoto;
    if (pendingName) {
      selectedProfileFiles.delete(pendingName);
      if (previewUrls.has(pendingName)) URL.revokeObjectURL(previewUrls.get(pendingName));
      previewUrls.delete(pendingName);
      const target = pendingName === "full_body" ? fullBodyPreview : closeUpPreview;
      target.innerHTML = `<span aria-hidden="true">◎</span><strong>Add a ${pendingName === "full_body" ? "full-body" : "close-up"} photo</strong>`;
      renderPhotoLibrary();
      setStatus(status, "The unsaved photo was removed.", "success");
      return;
    }

    if (button.dataset.deleteAdditionalPhoto !== undefined) {
      const index = Number(button.dataset.deleteAdditionalPhoto);
      const urlKey = `additional_${index}`;
      if (previewUrls.has(urlKey)) URL.revokeObjectURL(previewUrls.get(urlKey));
      additionalFiles.splice(index, 1);
      for (const key of Array.from(previewUrls.keys())) {
        if (String(key).startsWith("additional_")) previewUrls.delete(key);
      }
      additionalFiles.forEach((file, nextIndex) => previewUrls.set(`additional_${nextIndex}`, URL.createObjectURL(file)));
      renderPhotoLibrary();
      setStatus(status, "The unsaved photo was removed.", "success");
      return;
    }

    const assetId = button.dataset.deleteProfileAsset;
    if (!assetId || !existingProfile) return;
    const remaining = currentImages().filter((image) => image.person_asset_id !== assetId);
    const hasRequiredPhoto = remaining.some((image) => ["FULL_BODY", "CLOSE_UP"].includes(image.photo_type));
    if (remaining.length && !hasRequiredPhoto) {
      setStatus(status, "Add another full-body or close-up photo before deleting this one.", "error");
      return;
    }

    button.disabled = true;
    setStatus(status, "Deleting your private profile photo…");
    try {
      if (remaining.length) {
        const primaryId = remaining.find((image) => image.is_primary)?.person_asset_id || remaining[0].person_asset_id;
        const images = remaining.map((image) => ({ ...image, is_primary: image.person_asset_id === primaryId }));
        existingProfile = await api("/me/person-profile", {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            images,
            height_cm: existingProfile.height_cm,
            weight_kg: existingProfile.weight_kg,
          }),
        }, auth);
      } else {
        await api("/me/person-profile", { method: "DELETE" }, auth);
        existingProfile = null;
        auth.hasProfile = false;
        saveAuth(auth);
      }
      await api(`/assets/${encodeURIComponent(assetId)}`, { method: "DELETE" }, auth);
      const fullBody = currentImages().find((image) => image.photo_type === "FULL_BODY");
      const closeUp = currentImages().find((image) => image.photo_type === "CLOSE_UP");
      if (!fullBody) fullBodyPreview.innerHTML = '<span aria-hidden="true">◎</span><strong>Add a full-body photo</strong>';
      if (!closeUp) closeUpPreview.innerHTML = '<span aria-hidden="true">◎</span><strong>Add a close-up photo</strong>';
      renderPhotoLibrary();
      setStatus(status, "The photo was deleted from your profile.", "success");
    } catch (error) {
      button.disabled = false;
      setStatus(status, error.message, "error");
    }
  });

  if (auth.hasProfile) {
    submit.disabled = true;
    submit.setAttribute("aria-busy", "true");
    setStatus(status, "Loading your saved profile…");
    api("/me/person-profile", {}, auth)
      .then((profile) => {
        existingProfile = profile;
        const fullBody = currentImages().find((image) => image.photo_type === "FULL_BODY");
        const closeUp = currentImages().find((image) => image.photo_type === "CLOSE_UP");
        if (fullBody) {
          showPersonImage(
            fullBodyPreview,
            `${API_BASE}/assets/${encodeURIComponent(fullBody.person_asset_id)}`,
            "Your saved full-body profile photo",
          );
        }
        if (closeUp) {
          showPersonImage(
            closeUpPreview,
            `${API_BASE}/assets/${encodeURIComponent(closeUp.person_asset_id)}`,
            "Your saved close-up profile photo",
          );
        }
        renderPhotoLibrary();
        submit.disabled = false;
        submit.setAttribute("aria-busy", "false");
        setStatus(status, "Your profile is ready to update.", "success");
      })
      .catch((error) => {
        if (error.code === "PROFILE_NOT_FOUND") {
          auth.hasProfile = false;
          saveAuth(auth);
          setConsentRequired(true);
          fullBodyPreview.innerHTML = '<span aria-hidden="true">◎</span><strong>Add a full-body photo</strong>';
          submit.disabled = false;
          submit.setAttribute("aria-busy", "false");
          setStatus(status, "Add a photo to finish your profile.");
        } else {
          setStatus(status, error.message, "error");
        }
      });
  } else {
    setConsentRequired(true);
    setStatus(status, "Add your photo and consent to continue.");
    renderPhotoLibrary();
  }

  const selectProfilePhoto = (input, file, preview, label) => {
    if (!file) return;
    selectedProfileFiles.set(input.name, file);
    setConsentRequired(selectedProfileFiles.size > 0 || !existingProfile);
    if (previewUrls.has(input.name)) URL.revokeObjectURL(previewUrls.get(input.name));
    const nextUrl = URL.createObjectURL(file);
    previewUrls.set(input.name, nextUrl);
    showPersonImage(preview, nextUrl, label);
    renderPhotoLibrary();
    setStatus(status, "Photo selected. Review consent, then save your profile.");
  };

  const attachPhotoPreview = (input, preview, label) => {
    input.addEventListener("change", () => {
      selectProfilePhoto(input, input.files?.[0], preview, label);
    });
  };
  attachPhotoPreview(fullBodyInput, fullBodyPreview, "Selected full-body profile photo");
  attachPhotoPreview(closeUpInput, closeUpPreview, "Selected close-up profile photo");

  additionalPhotosInput.addEventListener("change", () => {
    const replacedTypes = new Set([
      selectedProfileFiles.has("full_body") ? "FULL_BODY" : null,
      selectedProfileFiles.has("close_up") ? "CLOSE_UP" : null,
    ].filter(Boolean));
    const savedCount = currentImages().filter((image) => !replacedTypes.has(image.photo_type)).length;
    const available = Math.max(0, 10 - savedCount - selectedProfileFiles.size);
    const chosen = Array.from(additionalPhotosInput.files || []).slice(0, available);
    for (const url of previewUrls.entries()) {
      if (String(url[0]).startsWith("additional_")) URL.revokeObjectURL(url[1]);
    }
    additionalFiles = chosen;
    chosen.forEach((file, index) => previewUrls.set(`additional_${index}`, URL.createObjectURL(file)));
    setConsentRequired(chosen.length > 0 || selectedProfileFiles.size > 0 || !existingProfile);
    renderPhotoLibrary();
    setStatus(
      status,
      chosen.length < (additionalPhotosInput.files?.length || 0)
        ? `You can keep up to 10 photos. The first ${chosen.length} selected photos were added.`
        : `${chosen.length} photo${chosen.length === 1 ? "" : "s"} selected. Review consent, then save.`,
    );
  });

  const profilePhotoTargets = {
    full_body: {
      input: fullBodyInput,
      preview: fullBodyPreview,
      label: "Selected full-body profile photo",
      title: "Take a full-body photo",
    },
    close_up: {
      input: closeUpInput,
      preview: closeUpPreview,
      label: "Selected close-up profile photo",
      title: "Take a close-up photo",
    },
    additional: {
      title: "Capture another profile photo",
    },
  };
  const profileCameraTitle = document.querySelector("#profile-camera-title");
  const profileCamera = attachCameraCapture({
    dialog: document.querySelector("#profile-camera-dialog"),
    video: document.querySelector("#profile-camera-preview"),
    cameraStatus: document.querySelector("#profile-camera-status"),
    captureButton: document.querySelector("#capture-profile-photo"),
    closeButton: document.querySelector("#close-profile-camera"),
    onCapture: (file, photoType) => {
      const target = profilePhotoTargets[photoType];
      if (!target) throw new Error("Choose which profile photo you want to capture.");
      if (photoType === "additional") {
        const replacedTypes = new Set([
          selectedProfileFiles.has("full_body") ? "FULL_BODY" : null,
          selectedProfileFiles.has("close_up") ? "CLOSE_UP" : null,
        ].filter(Boolean));
        const savedCount = currentImages().filter(
          (image) => !replacedTypes.has(image.photo_type),
        ).length;
        if (savedCount + selectedProfileFiles.size + additionalFiles.length >= 10) {
          throw new Error("Your profile can keep up to 10 photos.");
        }
        const index = additionalFiles.length;
        additionalFiles.push(file);
        previewUrls.set(`additional_${index}`, URL.createObjectURL(file));
        setConsentRequired(true);
        renderPhotoLibrary();
        setStatus(status, "Photo captured. Review consent, then save your profile.");
        return;
      }
      target.input.value = "";
      selectProfilePhoto(target.input, file, target.preview, target.label);
    },
  });
  for (const button of document.querySelectorAll("[data-profile-camera]")) {
    button.addEventListener("click", () => {
      const photoType = button.dataset.profileCamera;
      const target = profilePhotoTargets[photoType];
      if (!target) return;
      profileCameraTitle.textContent = target.title;
      profileCamera.open(photoType);
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const fullBodyFile = selectedProfileFiles.get("full_body") || null;
    const closeUpFile = selectedProfileFiles.get("close_up") || null;
    const hasSavedRequiredPhoto = currentImages().some(
      (image) => image.photo_type === "FULL_BODY" || image.photo_type === "CLOSE_UP",
    );
    if (!fullBodyFile && !closeUpFile && !hasSavedRequiredPhoto) {
      setStatus(status, "Upload or take at least one full-body or close-up photo to create your profile.", "error");
      return;
    }
    if (!form.reportValidity()) return;
    setButtonBusy(submit, true, "Saving profile…", auth.hasProfile ? "Save profile changes" : "Save profile and continue");
    const newPhotos = [fullBodyFile, closeUpFile, ...additionalFiles].filter(Boolean);
    setStatus(status, newPhotos.length ? "Uploading your private profile photos…" : "Saving your profile details…");
    try {
      let images = currentImages().map((image) => ({ ...image }));
      const savePhoto = async (file, photoType, label, replaceSameType = true) => {
        if (!file) return;
        const person = await upload("PERSON", file, auth);
        setStatus(status, "Recording your photo consent…");
        const consent = await api(
          "/consents",
          {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              subject_asset_id: person.asset_id,
              adult_confirmed: form.elements.general_consent.checked,
              depicted_person_permission: form.elements.general_consent.checked,
              transformation_approved: form.elements.general_consent.checked,
              retention_notice_acknowledged: form.elements.general_consent.checked,
              no_training_notice_acknowledged: form.elements.general_consent.checked,
              marketing_approved: Boolean(form.elements.marketing?.checked),
              marketing_business_reference: form.elements.marketing?.checked
                ? shopContext?.businessReference
                : null,
              marketing_public_key: form.elements.marketing?.checked ? shopContext?.key : null,
            }),
          },
          auth,
        );
        if (replaceSameType) images = images.filter((image) => image.photo_type !== photoType);
        images.push({
          person_asset_id: person.asset_id,
          consent_id: consent.id,
          photo_type: photoType,
          label,
          is_primary: photoType === "FULL_BODY",
        });
      };
      await savePhoto(fullBodyFile, "FULL_BODY", "Full body");
      await savePhoto(closeUpFile, "CLOSE_UP", "Close-up");
      for (const [index, file] of additionalFiles.entries()) {
        await savePhoto(file, "OTHER", `Photo ${images.length + 1}`, false);
      }
      if (!images.some((image) => image.photo_type === "FULL_BODY" || image.photo_type === "CLOSE_UP")) {
        throw new Error("Choose at least one full-body or close-up photo to create your profile.");
      }
      const primaryImage = images.find((image) => image.photo_type === "FULL_BODY")
        || images.find((image) => image.is_primary)
        || images.find((image) => image.photo_type === "CLOSE_UP");
      const primaryAssetId = primaryImage?.person_asset_id;
      images = images.map((image) => ({
        ...image,
        is_primary: image.person_asset_id === primaryAssetId,
      }));
      await api(
        "/me/person-profile",
        {
          method: "PUT",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            images,
            height_cm: existingProfile?.height_cm ?? null,
            weight_kg: existingProfile?.weight_kg ?? null,
          }),
        },
        auth,
      );
      auth.hasProfile = true;
      saveAuth(auth);
      setStatus(status, "Profile saved. Opening your fitting room…", "success");
      window.setTimeout(
        () => window.location.assign(readShopContext() ? window.location.href : "/app/"),
        450,
      );
    } catch (error) {
      setStatus(status, error.message, "error");
      setButtonBusy(submit, false, "Saving profile…", auth.hasProfile ? "Save profile changes" : "Save profile and continue");
    }
  });

  document.querySelector("#logout")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    setButtonBusy(button, true, "Signing out…", "Sign out");
    try {
      await api("/auth/logout", { method: "POST" }, auth);
    } finally {
      clearAuth();
      window.location.assign("/app/sign-in");
    }
  });
}

function attachHomeFlow(auth) {
  const form = document.querySelector("#try-on-form");
  const itemUploadInput = form.elements.namedItem("item_upload");
  const openCameraButton = document.querySelector("#open-camera");
  const cameraDialog = document.querySelector("#camera-dialog");
  const cameraVideo = document.querySelector("#camera-preview");
  const cameraStatus = document.querySelector("#camera-status");
  const capturePhotoButton = document.querySelector("#capture-photo");
  const closeCameraButton = document.querySelector("#close-camera");
  const itemPreviews = document.querySelector("#item-previews");
  const tryonGenderOptions = [...document.querySelectorAll('input[name="gender"]')];
  const tryonType = document.querySelector("#tryon-type");
  const personPhotoSelector = document.querySelector("#person-photo-selector");
  const photoPickerDialog = document.querySelector("#photo-picker-dialog");
  const openPhotoPickerButton = document.querySelector("#open-photo-picker");
  const photoPickerGrid = document.querySelector("#photo-picker-grid");
  const closePhotoPicker = document.querySelector("#close-photo-picker");
  const preview = document.querySelector("#preview-canvas");
  const resultPreviewDialog = document.querySelector("#tryon-preview-dialog");
  const resultPreviewImage = document.querySelector("#tryon-preview-image");
  const closeResultPreview = document.querySelector("#close-tryon-preview");
  const submit = document.querySelector("#generate-button");
  const cancelGeneration = document.querySelector("#cancel-generation-button");
  const status = document.querySelector("#tryon-status");
  const allowanceCount = document.querySelector("#allowance-count");
  const allowanceCopy = document.querySelector("#allowance-copy");
  const allowanceNote = document.querySelector("#allowance-note");
  const allowanceRefresh = document.querySelector("#refresh-allowance");
  const buyMoreTryOns = document.querySelector("#buy-more-tryons");
  const homeCaption = document.querySelector("#home-caption");
  let itemPreviewUrls = [];
  let selectedItemFiles = [];
  let selectedItemIndex = 0;
  let selectedTryonType = "SINGLE_GARMENT";
  let generationActive = false;
  let activeRenderId = null;
  let selectedPersonAssetId = null;
  let sponsoredSession = null;
  let sponsoredAdvertisementUrl = null;
  let businessTryOnsAllowed = true;
  let personalTryOnsRemaining = null;
  const selectedItemCount = () => selectedItemFiles.filter(Boolean).length;
  const rebuildItemPreviewUrls = () => {
    itemPreviewUrls.forEach((url) => {
      if (url) URL.revokeObjectURL(url);
    });
    itemPreviewUrls = selectedItemFiles.map((file) => (file ? URL.createObjectURL(file) : null));
  };
  const AudioContextClass = window.AudioContext || window.webkitAudioContext;
  const completionAudioContext = AudioContextClass ? new AudioContextClass() : null;
  const fallbackCompletionSound = new Audio(TRY_ON_COMPLETE_SOUND);
  fallbackCompletionSound.preload = "auto";
  const completionSoundBuffer = completionAudioContext
    ? fetch(TRY_ON_COMPLETE_SOUND, { cache: "force-cache" })
      .then((response) => {
        if (!response.ok) throw new Error("Completion sound unavailable.");
        return response.arrayBuffer();
      })
      .then((data) => completionAudioContext.decodeAudioData(data))
      .catch(() => null)
    : Promise.resolve(null);

  const previousHomeCaption = readLastHomeCaption();
  const localHomeCaption = randomLocalHomeCaption(previousHomeCaption);
  homeCaption.textContent = localHomeCaption;
  saveLastHomeCaption(localHomeCaption);

  const updateSubmitAvailability = () => {
    const sponsoredLimitReached = sponsoredSession && sponsoredSession.try_ons_remaining <= 0;
    submit.disabled = Boolean(
      generationActive
      || !businessTryOnsAllowed
      || selectedItemCount() === 0
      || !selectedPersonAssetId
      || sponsoredLimitReached
      || (!sponsoredSession && personalTryOnsRemaining === 0),
    );
  };

  const selectedTryOnOption = () => TRY_ON_OPTIONS.find((option) => option.key === selectedTryonType) || TRY_ON_OPTIONS[0];
  const selectedTryonGender = () => document.querySelector('input[name="gender"]:checked')?.value || "";

  const renderTryOnTypes = () => {
    const gender = selectedTryonGender();
    const options = TRY_ON_OPTIONS.filter((option) => !gender || option.genders.includes(gender));
    if (!options.some((option) => option.key === selectedTryonType)) selectedTryonType = options[0].key;
    tryonType.innerHTML = options.map((option) => `<option value="${option.key}">${option.label}</option>`).join("");
    tryonType.value = selectedTryonType;
  };

  const updateCancellationAvailability = (job = null) => {
    if (job?.render_id) activeRenderId = job.render_id;
    const active = job && ["QUEUED", "PROCESSING"].includes(job.status);
    cancelGeneration.hidden = !(active && job.can_cancel);
    if (!cancelGeneration.hidden) cancelGeneration.disabled = false;
  };

  const clearActiveRender = () => {
    activeRenderId = null;
    cancelGeneration.hidden = true;
    cancelGeneration.disabled = false;
  };

  const loadHomeCaption = async () => {
    try {
      const result = await api("/me/home-caption", { cache: "no-store" }, auth);
      const caption = String(result.caption || "").trim();
      if (
        /^[A-Za-z][A-Za-z'’\-]* [A-Za-z][A-Za-z'’\-]*$/.test(caption)
        && caption !== previousHomeCaption
      ) {
        homeCaption.textContent = caption;
        saveLastHomeCaption(caption);
      }
    } catch {
      // Keep the randomized local fallback when the caption service is unavailable.
    }
  };

  openPhotoPickerButton.addEventListener("click", () => photoPickerDialog.showModal());

  const unlockCompletionSound = () => {
    completionAudioContext?.resume().catch(() => {});
  };

  const playCompletionSound = () => {
    completionSoundBuffer.then((buffer) => {
      if (buffer && completionAudioContext) {
        const source = completionAudioContext.createBufferSource();
        source.buffer = buffer;
        source.connect(completionAudioContext.destination);
        source.start(0);
        return;
      }
      fallbackCompletionSound.currentTime = 0;
      fallbackCompletionSound.play().catch(() => {
        // A browser or device sound policy may still prevent playback.
      });
    });
  };

  const setBusinessAvailability = (businessStatus) => {
    businessTryOnsAllowed = businessStatus === "ACTIVE";
    const card = document.querySelector("#sponsored-session-card");
    const studio = document.querySelector("#tryon-composer");
    const allowancePanel = allowanceCount.closest(".allowance-card");
    if (businessTryOnsAllowed) {
      card.hidden = true;
      studio.hidden = false;
      allowancePanel.hidden = false;
      updateSubmitAvailability();
      return;
    }
    const businessName = readShopDetails()?.display_name || "This business";
    const message = businessStatus === "PAUSED"
      ? "Try-ons are paused for this business."
      : "This business subscription is cancelled.";
    card.hidden = false;
    card.innerHTML = `<div class="business-tryon-lock"><span aria-hidden="true">⌑</span><div><small>${escapeHtml(businessName)}</small><strong>${message}</strong><p>Your profile, photos, saved data, and previous results remain available in Profile and Looks.</p></div></div><button id="open-personal-tryons" class="button button--primary button--full" type="button">Try on your app</button><p class="business-tryon-lock__note">Continue with your personal Wearo try-ons.</p>`;
    card.querySelector("#open-personal-tryons").addEventListener("click", leaveBusinessExperience);
    studio.hidden = true;
    allowancePanel.hidden = true;
    allowanceCount.textContent = "—";
    allowanceCopy.textContent = "Unavailable";
    allowanceNote.textContent = message;
    updateSubmitAvailability();
  };

  const refreshSponsoredSession = async () => {
    if (!readShopContext()) return null;
    try {
      sponsoredSession = await ensureSponsoredSession(auth);
    } catch (error) {
      if (error.code === "TRYONS_PAUSED") {
        setBusinessAvailability("PAUSED");
        return null;
      }
      if (error.code === "SUBSCRIPTION_CANCELLED") {
        setBusinessAvailability("CANCELLED");
        return null;
      }
      throw error;
    }
    const card = document.querySelector("#sponsored-session-card");
    const unavailable = sponsoredSession.business_try_on_status !== "ACTIVE";
    setBusinessAvailability(sponsoredSession.business_try_on_status);
    if (unavailable) return sponsoredSession;
    card.hidden = false;
    card.innerHTML = `<strong>${escapeHtml(sponsoredSession.business_name)} sponsored session</strong><div class="sponsored-session-stats"><span><small>Allotted</small><b>${sponsoredSession.try_ons_allotted}</b></span><span><small>Used</small><b>${sponsoredSession.try_ons_used}</b></span><span><small>Available</small><b>${sponsoredSession.try_ons_remaining}</b></span></div><p>Valid for 24 hours from verification.</p>`;
    allowanceCount.textContent = sponsoredSession.try_ons_remaining;
    allowanceCopy.textContent = sponsoredSession.try_ons_remaining;
    allowanceNote.textContent = `Sponsored by ${sponsoredSession.business_name} · Valid until ${new Date(sponsoredSession.expires_at).toLocaleString()}.`;
    updateSubmitAvailability();
    try {
      const advertisement = await fetch(
        `${API_BASE}/sponsored-sessions/${encodeURIComponent(sponsoredSession.session_id)}/advertisement`,
        { credentials: "same-origin", cache: "no-store" },
      );
      if (advertisement.ok && advertisement.status !== 204) {
        const image = await advertisement.blob();
        if (image.type.startsWith("image/")) {
          const previousUrl = sponsoredAdvertisementUrl;
          sponsoredAdvertisementUrl = URL.createObjectURL(image);
          if (previousUrl) URL.revokeObjectURL(previousUrl);
        }
      }
    } catch {
      // A missing advertisement must never block the sponsored try-on.
    }
    return sponsoredSession;
  };

  if (readShopContext()) {
    setBusinessAvailability(readShopDetails()?.try_on_status || "ACTIVE");
  }

  const replaceMissingPersonPhoto = (event) => {
    if (!event.target?.matches?.("[data-person-photo-image]")) return;
    event.target.outerHTML = personPhotoPlaceholderMarkup();
  };
  personPhotoSelector.addEventListener("error", replaceMissingPersonPhoto, true);
  photoPickerGrid.addEventListener("error", replaceMissingPersonPhoto, true);

  const loadProfilePhotos = async () => {
    submit.disabled = true;
    try {
      const profile = await api("/me/person-profile", {}, auth);
      const images = profile.images?.length
        ? profile.images
        : [{
            person_asset_id: profile.person_asset_id,
            photo_type: "FULL_BODY",
            label: "Full body",
            is_primary: true,
          }];
      const selected = images.find((image) => image.is_primary) || images[0];
      selectedPersonAssetId = selected?.person_asset_id || null;
      const photoLabel = (image) => image.label || (image.photo_type === "CLOSE_UP" ? "Close-up" : "Full body");
      const renderSelectedPhoto = () => {
        const current = images.find((image) => image.person_asset_id === selectedPersonAssetId) || images[0];
        const label = escapeHtml(photoLabel(current));
        personPhotoSelector.innerHTML = `<strong class="person-photo-selector__legend">Use person photo</strong><div class="selected-person-photo"><img src="${API_BASE}/assets/${encodeURIComponent(current.person_asset_id)}" alt="" data-person-photo-image /><div><small>Selected photo</small><strong>${label}</strong><span>${images.length} saved photo${images.length === 1 ? "" : "s"}</span></div></div>`;
        openPhotoPickerButton.disabled = false;
      };
      photoPickerGrid.innerHTML = images.map((image) => {
        const assetId = escapeHtml(image.person_asset_id);
        const label = escapeHtml(photoLabel(image));
        return `<button class="photo-picker-option${image.person_asset_id === selectedPersonAssetId ? " is-selected" : ""}" type="button" data-person-asset-id="${assetId}" aria-pressed="${image.person_asset_id === selectedPersonAssetId}"><img src="${API_BASE}/assets/${encodeURIComponent(image.person_asset_id)}" alt="" data-person-photo-image /><span><strong>${label}</strong><small>${image.is_primary ? "Primary photo" : "Tap to select"}</small></span><i aria-hidden="true">✓</i></button>`;
      }).join("");
      photoPickerGrid.querySelectorAll("[data-person-asset-id]").forEach((option) => {
        option.addEventListener("click", () => {
          selectedPersonAssetId = option.dataset.personAssetId;
          photoPickerGrid.querySelectorAll("[data-person-asset-id]").forEach((item) => {
            const active = item.dataset.personAssetId === selectedPersonAssetId;
            item.classList.toggle("is-selected", active);
            item.setAttribute("aria-pressed", String(active));
          });
          renderSelectedPhoto();
          photoPickerDialog.close();
          updateSubmitAvailability();
          setStatus(status, "Person photo selected. Add a wearable when ready.", "success");
        });
      });
      renderSelectedPhoto();
      updateSubmitAvailability();
    } catch (error) {
      setStatus(status, error.message, "error");
      if (error.code === "PROFILE_NOT_FOUND") {
        auth.hasProfile = false;
        saveAuth(auth);
        window.location.assign("/app/profile");
      }
    }
  };

  closePhotoPicker.addEventListener("click", () => photoPickerDialog.close());
  photoPickerDialog.addEventListener("click", (event) => {
    if (event.target === photoPickerDialog) photoPickerDialog.close();
  });

  const openResultPreview = () => {
    if (!preview.dataset.previewUrl) return;
    resultPreviewImage.src = preview.dataset.previewUrl;
    resultPreviewDialog.showModal();
  };

  closeResultPreview.addEventListener("click", () => resultPreviewDialog.close());
  resultPreviewDialog.addEventListener("click", (event) => {
    if (event.target === resultPreviewDialog) resultPreviewDialog.close();
  });
  preview.addEventListener("click", openResultPreview);
  preview.addEventListener("keydown", (event) => {
    if (!["Enter", " "].includes(event.key) || !preview.dataset.previewUrl) return;
    event.preventDefault();
    openResultPreview();
  });

  const resetPreviewInteraction = () => {
    delete preview.dataset.previewUrl;
    preview.removeAttribute("tabindex");
    preview.setAttribute("role", "img");
    if (resultPreviewDialog.open) resultPreviewDialog.close();
    resultPreviewImage.removeAttribute("src");
  };

  const showEmptyPreview = () => {
    resetPreviewInteraction();
    delete preview.dataset.state;
    delete preview.dataset.partial;
    delete preview.dataset.advertisement;
    preview.setAttribute("aria-label", "No saved try-on is available");
    preview.innerHTML = emptyTryOnPlaceholderMarkup();
  };

  preview.addEventListener("error", (event) => {
    if (event.target?.classList?.contains("tryon-result-image")) showEmptyPreview();
  }, true);
  resultPreviewImage.addEventListener("error", showEmptyPreview);

  const showGeneratedPreview = (assetId) => {
    if (!assetId) return;
    const assetUrl = `${API_BASE}/assets/${encodeURIComponent(assetId)}`;
    delete preview.dataset.state;
    delete preview.dataset.partial;
    delete preview.dataset.advertisement;
    preview.dataset.previewUrl = assetUrl;
    preview.setAttribute("role", "button");
    preview.setAttribute("tabindex", "0");
    preview.setAttribute("aria-label", "Open try-on preview");
    preview.innerHTML = `<img class="tryon-result-image" src="${assetUrl}" alt="" />`;
  };

  const showGeneratingPreview = () => {
    resetPreviewInteraction();
    delete preview.dataset.partial;
    preview.dataset.state = "generating";
    if (sponsoredAdvertisementUrl) preview.dataset.advertisement = "true";
    else delete preview.dataset.advertisement;
    preview.setAttribute("aria-label", "Wearo is creating your try-on");
    preview.innerHTML = sponsoredAdvertisementUrl
      ? `<div class="sponsored-advertisement-progress" role="status"><img src="${sponsoredAdvertisementUrl}" alt="Advertisement from ${escapeHtml(sponsoredSession?.business_name || "this store")}" /><div class="sponsored-advertisement-progress__shade"></div><strong>Try-on in progress…</strong></div>`
      : `<div class="tryon-generation" role="status"><div class="tryon-generation__sky" aria-hidden="true"><i class="tryon-generation__twinkle tryon-generation__twinkle--one">✦</i><i class="tryon-generation__twinkle tryon-generation__twinkle--two">✧</i><i class="tryon-generation__twinkle tryon-generation__twinkle--three">✦</i><i class="tryon-generation__twinkle tryon-generation__twinkle--four">✧</i><i class="tryon-generation__twinkle tryon-generation__twinkle--five">✦</i><i class="tryon-generation__twinkle tryon-generation__twinkle--six">✦</i><i class="tryon-generation__twinkle tryon-generation__twinkle--seven">✧</i></div><strong>Creating your Wearo look</strong><small>Fitting your selected wearable to your photo…</small><div class="tryon-generation__progress" aria-hidden="true"><i></i></div></div>`;
  };

  const waitForGeneratingPreviewPaint = () => new Promise((resolve) => {
    window.requestAnimationFrame(() => window.requestAnimationFrame(resolve));
  });

  const showGenerationFailure = () => {
    resetPreviewInteraction();
    delete preview.dataset.partial;
    delete preview.dataset.advertisement;
    preview.dataset.state = "failed";
    preview.setAttribute("aria-label", "Try-on could not be created");
    preview.innerHTML = `<span aria-hidden="true">✦</span><strong>Try-on not created</strong><small>Review the message below and try again</small>`;
  };

  const loadLatestPreview = async () => {
    try {
      const result = await api("/renders?page=1&page_size=1", {}, auth);
      const galleryResponse = normalizeGalleryResponse(result);
      const activeRender = galleryResponse.queue.find((item) => ["QUEUED", "PROCESSING"].includes(item.status));
      if (activeRender) {
        generationActive = true;
        updateCancellationAvailability(activeRender);
        showGeneratingPreview();
        setButtonBusy(submit, true, "Creating try-on…", "Generate try-on");
        setStatus(status, `Creating your try-on… ${activeRender.status.toLowerCase()}`);
        try {
          const completed = await waitForRender(activeRender.render_id);
          showGeneratedPreview(completed.result_asset_id);
          playCompletionSound();
          setStatus(status, "Your private try-on is ready.", "success");
          await refreshAllowance();
        } catch (error) {
          if (error.code === "RENDER_CANCELLED") {
            showEmptyPreview();
            setStatus(status, "Try-on cancelled.", "success");
          } else {
            showGenerationFailure();
            setStatus(status, error.message, "error");
          }
        } finally {
          generationActive = false;
          clearActiveRender();
          setButtonBusy(submit, false, "Creating try-on…", "Generate try-on");
          updateSubmitAvailability();
        }
        return;
      }
      const latest = galleryResponse.items[0];
      if (!generationActive && latest?.result_asset_id) {
        showGeneratedPreview(latest.result_asset_id);
      } else if (!generationActive) {
        showEmptyPreview();
      }
    } catch {
      if (!generationActive) showEmptyPreview();
    }
  };

  const refreshAllowance = async () => {
    try {
      if (readShopContext()) {
        buyMoreTryOns.hidden = true;
        await refreshSponsoredSession();
        return true;
      }
      const allowance = await api("/me/try-on-allowance", {}, auth);
      personalTryOnsRemaining = allowance.unlimited ? null : Number(allowance.remaining);
      const freeRemaining = Number(allowance.free_remaining);
      const purchasedRemaining = Number(allowance.purchased_try_ons_remaining);
      const offerExhausted = !allowance.unlimited
        && freeRemaining === 0
        && purchasedRemaining === 0;
      allowanceCount.textContent = allowance.unlimited ? "∞" : allowance.remaining;
      allowanceCopy.textContent = allowance.unlimited ? "Unlimited" : allowance.remaining;
      buyMoreTryOns.hidden = !offerExhausted;
      if (allowance.unlimited) {
        allowanceNote.textContent = `Local testing mode · ${allowance.successful_used} successful try-on${allowance.successful_used === 1 ? "" : "s"}.`;
      } else if (purchasedRemaining > 0) {
        allowanceNote.textContent = `${freeRemaining} free registration try-on${freeRemaining === 1 ? "" : "s"} + ${purchasedRemaining} purchased · ${Number(allowance.token_balance).toLocaleString("en-IN")} tokens.`;
      } else if (freeRemaining > 0) {
        allowanceNote.textContent = `${freeRemaining} free registration try-on${freeRemaining === 1 ? "" : "s"} remaining · One-time welcome offer.`;
      } else {
        allowanceNote.textContent = "You’ve used your 3 free try-ons. Buy more to keep creating new looks.";
      }
      updateSubmitAvailability();
      return true;
    } catch (error) {
      if (error.status === 401) {
        clearAuth();
        window.location.assign("/app/sign-in");
        return false;
      }
      setStatus(status, error.message, "error");
      return false;
    }
  };

  allowanceRefresh.addEventListener("click", async () => {
    allowanceRefresh.disabled = true;
    allowanceRefresh.setAttribute("aria-busy", "true");
    try {
      if (await refreshAllowance()) {
        setStatus(status, "Try-on balance refreshed.", "success");
      }
    } finally {
      allowanceRefresh.disabled = false;
      allowanceRefresh.removeAttribute("aria-busy");
    }
  });

  const waitForRender = async (renderId) => {
    // Image editing plus the quality gate can legitimately approach the five-minute worker lease.
    // Keep polling slightly beyond that lease so the UI receives the actual success/failure state.
    for (let attempt = 0; attempt < 165; attempt += 1) {
      const job = await api(`/renders/${renderId}`, {}, auth);
      updateCancellationAvailability(job);
      if (job.status === "SUCCEEDED") return job;
      if (job.status === "CANCELLED") {
        const cancellation = new Error("Try-on cancelled.");
        cancellation.code = "RENDER_CANCELLED";
        throw cancellation;
      }
      if (job.status === "FAILED") {
        throw new Error(`Generation stopped: ${job.error_code || "UNKNOWN"}.`);
      }
      setStatus(status, `Creating your try-on… ${job.status.toLowerCase()}`);
      await new Promise((resolve) => window.setTimeout(resolve, 2000));
    }
    throw new Error("Generation did not finish within 5 minutes. Please try again.");
  };

  const renderItemSelection = () => {
    const slots = selectedTryOnOption().slots;
    itemPreviews.innerHTML = slots.map((slot, index) => {
      const file = selectedItemFiles[index];
      const preview = file
        ? `<img src="${itemPreviewUrls[index]}" alt="${escapeHtml(file.name || slot.label)}" />`
        : `<span class="wearable-picker__slot-empty" aria-label="${escapeHtml(slot.label)} ${slot.required ? "required" : "optional"}">＋</span>`;
      const removeButton = file
        ? `<button class="wearable-picker__remove" type="button" data-remove-item-index="${index}" aria-label="Remove ${escapeHtml(slot.label)}" title="Remove ${escapeHtml(slot.label)}">×</button>`
        : "";
      const selected = selectedItemIndex === index;
      return `<span class="wearable-picker__preview${file ? " is-filled" : ""}${selected ? " is-selected" : ""}" role="button" tabindex="0" aria-pressed="${selected}" data-select-item-index="${index}" title="Select ${escapeHtml(slot.label)} slot">${preview}<span class="wearable-picker__slot-label">${escapeHtml(slot.label)}</span>${removeButton}</span>`;
    }).join("");
  };

  const selectItemSlot = (index, announce = true) => {
    const slots = selectedTryOnOption().slots;
    if (!Number.isInteger(index) || index < 0 || index >= slots.length) return;
    selectedItemIndex = index;
    renderItemSelection();
    if (announce) setStatus(status, `${slots[index].label} slot selected. Choose an image to add or replace it.`, "success");
  };

  itemPreviews.addEventListener("click", (event) => {
    const removeButton = event.target.closest("[data-remove-item-index]");
    if (removeButton) {
      const index = Number(removeButton.dataset.removeItemIndex);
      if (!Number.isInteger(index) || index < 0 || index >= selectedItemFiles.length) return;
      const removedSlot = selectedTryOnOption().slots[index];
      const removedUrl = itemPreviewUrls[index];
      if (removedUrl) URL.revokeObjectURL(removedUrl);
      selectedItemFiles[index] = null;
      itemPreviewUrls[index] = null;
      selectedItemIndex = index;
      renderItemSelection();
      updateSubmitAvailability();
      setStatus(status, `${removedSlot?.label || "Clothing image"} removed. Select an image to add it again.`, "success");
      return;
    }
    const slot = event.target.closest("[data-select-item-index]");
    if (slot) selectItemSlot(Number(slot.dataset.selectItemIndex));
  });

  itemPreviews.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") return;
    const slot = event.target.closest("[data-select-item-index]");
    if (!slot || event.target.closest("[data-remove-item-index]")) return;
    event.preventDefault();
    selectItemSlot(Number(slot.dataset.selectItemIndex));
  });

  const selectItemFiles = (files, sourceLabel, replace = true) => {
    const incoming = files.filter((file) => file?.type?.startsWith("image/"));
    const maximum = selectedTryOnOption().slots.length;
    const nextFiles = replace ? incoming.slice(0, maximum) : selectedItemFiles.slice(0, maximum);
    let availableSlots = maximum;
    if (!replace) {
      availableSlots = Number.isInteger(selectedItemIndex)
        ? 1 + nextFiles.filter((file, index) => index > selectedItemIndex && !file).length
        : nextFiles.filter((file) => !file).length;
      let targetIndex = Number.isInteger(selectedItemIndex)
        ? selectedItemIndex
        : nextFiles.findIndex((existingFile) => !existingFile);
      incoming.forEach((file) => {
        if (targetIndex < 0 || targetIndex >= maximum) return;
        nextFiles[targetIndex] = file;
        targetIndex = nextFiles.findIndex((existingFile, index) => index > targetIndex && !existingFile);
      });
    }
    if (incoming.length > maximum || (!replace && incoming.length > availableSlots)) {
      setStatus(status, `This try-on supports ${maximum} clothing image${maximum === 1 ? "" : "s"}.`, "error");
    }
    selectedItemFiles = nextFiles;
    if (replace) selectedItemIndex = maximum > 0 ? 0 : null;
    rebuildItemPreviewUrls();
    renderItemSelection();
    updateSubmitAvailability();
    setStatus(
      status,
      `${sourceLabel} selected (${selectedItemCount()}/${maximum}). Press Generate try-on when ready.`,
      "success",
    );
  };

  const applyTryOnChoice = () => {
    const maximum = selectedTryOnOption().slots.length;
    if (selectedItemFiles.length > maximum) {
      selectedItemFiles = selectedItemFiles.slice(0, maximum);
      rebuildItemPreviewUrls();
    }
    if (selectedItemIndex === null || selectedItemIndex >= maximum) selectedItemIndex = maximum > 0 ? 0 : null;
    renderItemSelection();
    updateSubmitAvailability();
  };

  tryonGenderOptions.forEach((input) => input.addEventListener("change", () => {
    renderTryOnTypes();
    applyTryOnChoice();
  }));
  tryonType.addEventListener("change", () => {
    selectedTryonType = tryonType.value;
    applyTryOnChoice();
  });
  renderTryOnTypes();
  renderItemSelection();

  const loadSmartAdItem = async () => {
    const token = readShopContext()?.smartAdToken;
    if (!token) return;
    setStatus(status, "Preparing this collection for your try-on…");
    try {
      const response = await fetch(
        `${API_BASE}/public/smart-ads/${encodeURIComponent(token)}/try-on-item`,
        { credentials: "same-origin", cache: "no-store" },
      );
      if (!response.ok) throw apiError(response, await readApiBody(response));
      const image = await response.blob();
      if (!image.type.startsWith("image/")) throw new Error("This collection image is unavailable.");
      const extension = image.type === "image/png" ? "png" : image.type === "image/webp" ? "webp" : "jpg";
      selectItemFiles([
        new File([image], `smart-ad-collection.${extension}`, { type: image.type }),
      ], "SmartAds collection");
      if (sponsoredSession?.try_ons_remaining <= 0) {
        setStatus(
          status,
          "This collection is ready, but no business-sponsored try-ons remain.",
          "error",
        );
      }
    } catch (error) {
      setStatus(status, error.message, "error");
    }
  };

  const loadDesignItem = async () => {
    const assetId = new URLSearchParams(window.location.search).get("design_asset");
    if (!assetId) return;
    setStatus(status, "Preparing your saved design for try-on…");
    try {
      const response = await fetch(`${API_BASE}/assets/${encodeURIComponent(assetId)}`, {
        credentials: "same-origin",
        cache: "no-store",
      });
      if (!response.ok) throw apiError(response, await readApiBody(response));
      const image = await response.blob();
      if (!image.type.startsWith("image/")) throw new Error("This saved design is unavailable.");
      const extension = image.type === "image/png" ? "png" : image.type === "image/webp" ? "webp" : "jpg";
      selectItemFiles([new File([image], `wearo-design.${extension}`, { type: image.type })], "Saved design");
      const url = new URL(window.location.href);
      url.searchParams.delete("design_asset");
      window.history.replaceState({}, "", `${url.pathname}${url.search}${url.hash}`);
    } catch (error) {
      setStatus(status, error.message, "error");
    }
  };

  itemUploadInput.addEventListener("change", () => {
    const files = Array.from(itemUploadInput.files || []);
    if (files.length) selectItemFiles(files, "Clothing images", false);
    itemUploadInput.value = "";
  });

  const itemCamera = attachCameraCapture({
    dialog: cameraDialog,
    video: cameraVideo,
    cameraStatus,
    captureButton: capturePhotoButton,
    closeButton: closeCameraButton,
    onCapture: (file) => {
      selectItemFiles([file], "Camera photo", false);
    },
  });
  openCameraButton.addEventListener("click", () => itemCamera.open());

  cancelGeneration.addEventListener("click", async () => {
    if (!activeRenderId) return;
    if (!await wearoConfirm({
      eyebrow: "Active try-on",
      title: "Cancel this try-on?",
      message: "The current try-on will stop and no generated look will be saved.",
      note: "Any reserved free or purchased try-on will be released.",
      confirmLabel: "Cancel try-on",
      cancelLabel: "Keep processing",
    })) return;
    const renderId = activeRenderId;
    setButtonBusy(cancelGeneration, true, "Cancelling…", "Cancel try-on");
    try {
      await api(`/renders/${encodeURIComponent(renderId)}`, { method: "DELETE" }, auth);
      clearActiveRender();
      showEmptyPreview();
      setStatus(status, "Try-on cancelled.", "success");
      await refreshAllowance();
    } catch (error) {
      setStatus(status, error.message, "error");
      setButtonBusy(cancelGeneration, false, "Cancelling…", "Cancel try-on");
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    unlockCompletionSound();
    if (selectedItemCount() === 0) {
      setStatus(status, "Upload or take at least one clothing photo before generating.", "error");
      itemUploadInput.focus();
      return;
    }
    if (!selectedPersonAssetId) {
      setStatus(status, "Choose a saved person photo before generating.", "error");
      return;
    }
    generationActive = true;
    setButtonBusy(submit, true, "Uploading wearable…", "Generate try-on");
    try {
      if (readShopContext()) {
        const activeSession = await refreshSponsoredSession();
        if (!businessTryOnsAllowed) {
          throw new Error("This business is not accepting new try-ons.");
        }
        if (!activeSession || activeSession.try_ons_remaining <= 0) {
          throw new Error("No try-ons remain in this 24-hour business session.");
        }
      }
      showGeneratingPreview();
      await waitForGeneratingPreviewPaint();
      const selectedItems = selectedItemFiles
        .map((file, index) => ({ file, index }))
        .filter(({ file }) => file);
      setStatus(status, `Uploading ${selectedItems.length} clothing image${selectedItems.length === 1 ? "" : "s"}…`);
      const items = [];
      for (const { file } of selectedItems) {
        items.push(await upload("PRODUCT", file, auth));
      }
      setButtonBusy(submit, true, "Checking item…", "Generate try-on");
      setStatus(status, "Understanding the uploaded item…");
      const quote = await api(
        "/quotes",
        {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            item_asset_ids: items.map((item) => item.asset_id),
            gender: selectedTryonGender() || null,
            tryon_type: selectedTryonType,
            item_roles: selectedItems.map(({ index }) => selectedTryOnOption().slots[index].key),
            person_asset_id: selectedPersonAssetId,
            sponsored_session_id: sponsoredSession?.session_id || null,
          }),
        },
        auth,
      );
      setButtonBusy(submit, true, "Creating try-on…", "Generate try-on");
      const generationKey = crypto.randomUUID();
      if (sponsoredSession) {
        sponsoredSession = {
          ...sponsoredSession,
          ...await api(
            `/sponsored-sessions/${encodeURIComponent(sponsoredSession.session_id)}/try-ons`,
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({ request_key: generationKey }),
            },
            auth,
          ),
        };
        saveSponsoredSession(sponsoredSession);
      }
      const job = await api(
        "/renders",
        {
          method: "POST",
          headers: { "Content-Type": "application/json", "Idempotency-Key": generationKey },
          body: JSON.stringify({ quote_id: quote.quote_id }),
        },
        auth,
      );
      updateCancellationAvailability(job);
      const result = await waitForRender(job.render_id);
      showGeneratedPreview(result.result_asset_id);
      playCompletionSound();
      setStatus(status, "Your private try-on is ready.", "success");
      await refreshAllowance();
    } catch (error) {
      if (error.code === "RENDER_CANCELLED") {
        showEmptyPreview();
        setStatus(status, "Try-on cancelled.", "success");
      } else {
        showGenerationFailure();
        setStatus(status, error.message, "error");
      }
    } finally {
      generationActive = false;
      clearActiveRender();
      setButtonBusy(submit, false, "Creating try-on…", "Generate try-on");
      updateSubmitAvailability();
    }
  });

  loadHomeCaption();
  loadLatestPreview();
  loadProfilePhotos().then(async () => {
    await refreshAllowance();
    await loadSmartAdItem();
    await loadDesignItem();
  });
}

function formatLookDate(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Date unavailable";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(date);
}

function formatRetentionCountdown(value, now = Date.now()) {
  const expiresAt = new Date(value).getTime();
  if (Number.isNaN(expiresAt)) return "Automatic deletion date unavailable";
  const daysRemaining = Math.max(0, Math.ceil((expiresAt - now) / (24 * 60 * 60 * 1000)));
  if (daysRemaining === 0) return "Auto-deletes today";
  if (daysRemaining === 1) return "Auto-deletes in 1 day";
  return `Auto-deletes in ${daysRemaining} days`;
}

function formatQueueTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "Time unavailable";
  return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(date);
}

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function queueMarkup(items) {
  const labels = {
    QUEUED: ["Queued", "Waiting for the render worker"],
    PROCESSING: ["Processing", "Creating and checking your try-on"],
    FAILED: ["Failed", "Generation did not complete"],
    CANCELLED: ["Cancelled", "Generation was cancelled"],
  };
  return items
    .map((item) => {
      const [label, description] = labels[item.status] || [item.status, "Generation update"];
      const error = item.error_code
        ? `<small class="queue-card__error">${escapeHtml(item.error_code)}</small>`
        : "";
      const remove = item.can_cancel
        ? `<button class="queue-card__remove" type="button" data-cancel-render-id="${escapeHtml(item.render_id)}">Cancel try-on</button>`
        : "";
      return `
        <article class="queue-card" data-status="${escapeHtml(item.status.toLowerCase())}">
          <span class="queue-card__indicator" aria-hidden="true"></span>
          <div>
            <strong>${escapeHtml(label)}</strong>
            <small>${escapeHtml(description)}</small>
            ${error}
          </div>
          <div class="queue-card__facts">
            <small>${formatQueueTime(item.created_at)}</small>
            <small>${item.attempts} ${item.attempts === 1 ? "attempt" : "attempts"}</small>
            ${remove}
          </div>
        </article>`;
    })
    .join("");
}

function lookPlaceholders(count) {
  return Array.from({ length: count }, () => `
    <article class="look-card look-card--placeholder look-card--filler" aria-hidden="true">
      <div class="look-placeholder__image">
        ${emptyTryOnPlaceholderMarkup()}
      </div>
      <div class="look-placeholder__meta"><i></i><i></i><i></i></div>
    </article>`).join("");
}

function lookCardsMarkup(items) {
  return items.map((look) => {
    const assetId = encodeURIComponent(look.result_asset_id);
    const assetUrl = `${API_BASE}/assets/${assetId}`;
    const roleLabels = {
      main: "Main",
      saree: "Saree",
      blouse: "Blouse",
      pallu: "Pallu",
      top: "Top",
      bottom: "Bottom",
      shirt: "Shirt",
      pants: "Pants",
      kurta: "Kurta",
      jacket: "Jacket",
      trousers: "Trousers",
      dress: "Dress",
      jewellery: "Jewellery",
    };
    const inputAssets = [
      look.person_asset_id ? { id: look.person_asset_id, label: "Person" } : null,
      ...(look.item_asset_ids || []).map((id, index) => ({
        id,
        label: roleLabels[look.item_roles?.[index]] || `Clothing ${index + 1}`,
      })),
    ].filter(Boolean);
    const inputMapping = inputAssets.length
      ? `<div class="look-card__inputs"><small>${escapeHtml(look.tryon_type?.replaceAll("_", " ") || "Try-on")}${look.gender ? ` · ${escapeHtml(look.gender)}` : ""}</small><div class="look-card__input-strip">${inputAssets.map((input) => `<span title="${escapeHtml(input.label)}"><img src="${API_BASE}/assets/${encodeURIComponent(input.id)}" alt="${escapeHtml(input.label)}" loading="lazy" /></span>`).join("")}</div><small>${inputAssets.map((input) => escapeHtml(input.label)).join(" · ")}</small></div>`
      : "";
    return `
      <article class="look-card">
        <a class="look-card__image" href="${assetUrl}" data-preview-title="Try-on from ${formatLookDate(look.created_at)}" aria-label="Preview try-on from ${formatLookDate(look.created_at)}">
          <img src="${assetUrl}" alt="" loading="lazy" data-look-image />
        </a>
        <div class="look-card__meta">
          <strong>${formatLookDate(look.created_at)}</strong>
          ${inputMapping}
          <div class="look-card__retention">
            <span>${formatRetentionCountdown(look.expires_at)}</span>
            <small>Download before ${formatLookDate(look.expires_at)}</small>
          </div>
          <div class="look-card__actions">
            <button class="icon-button" type="button" data-download-look data-asset-id="${escapeHtml(look.result_asset_id)}" data-created-at="${escapeHtml(look.created_at)}" aria-label="Download before automatic deletion" title="Download before automatic deletion"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3v12m0 0 5-5m-5 5-5-5M5 20h14" /></svg></button>
            <button class="icon-button" type="button" data-share-look data-asset-id="${escapeHtml(look.result_asset_id)}" data-created-at="${escapeHtml(look.created_at)}" aria-label="Share" title="Share"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="18" cy="5" r="2.5"/><circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="19" r="2.5"/><path d="m8.2 10.8 7.6-4.5M8.2 13.2l7.6 4.5" /></svg></button>
            <button class="icon-button" type="button" data-delete-look data-render-id="${escapeHtml(look.render_id)}" aria-label="Delete" title="Delete"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M9 3h6l1 4H8l1-4Zm-2 4 1 14h8l1-14M10 11v6m4-6v6" /></svg></button>
          </div>
        </div>
      </article>`;
  }).join("");
}

function attachHistoryFlow(auth) {
  const gallery = document.querySelector("#looks-gallery");
  const status = document.querySelector("#looks-status");
  const queuePanel = document.querySelector("#queue-panel");
  const queueList = document.querySelector("#queue-list");
  const queueCount = document.querySelector("#queue-count");
  const loadMore = document.querySelector("#looks-more");
  const previewDialog = document.querySelector("#look-preview-dialog");
  const previewImage = document.querySelector("#look-preview-image");
  const previewTitle = document.querySelector("#look-preview-title");
  const pageSize = 6;
  let loadedLookCount = 0;

  const showSavedLookCount = (count) => {
    if (count === null) {
      setStatus(status, "");
      return;
    }
    if (count === 0) {
      setStatus(status, "No saved looks.");
      return;
    }
    setStatus(status, `${count} saved ${count === 1 ? "look" : "looks"}.`, "success");
  };

  gallery.addEventListener("error", (event) => {
    if (!event.target?.matches?.("[data-look-image]")) return;
    const card = event.target.closest(".look-card");
    if (!card || card.classList.contains("look-card--placeholder")) return;
    card.className = "look-card look-card--placeholder look-card--missing";
    card.setAttribute("aria-hidden", "true");
    card.innerHTML = `<div class="look-placeholder__image">${emptyTryOnPlaceholderMarkup()}</div><div class="look-placeholder__meta"><i></i><i></i><i></i></div>`;
    gallery.append(card);
  }, true);

  document.querySelector("#close-look-preview").addEventListener("click", () => previewDialog.close());
  previewDialog.addEventListener("click", (event) => {
    if (event.target === previewDialog) previewDialog.close();
  });

  const prepareLookFile = async (assetId, createdAt) => {
    const response = await fetch(`${API_BASE}/assets/${encodeURIComponent(assetId)}`, {
      credentials: "same-origin",
    });
    if (!response.ok) throw new Error("The saved look could not be prepared for sharing.");
    const blob = await response.blob();
    const extension = { "image/jpeg": "jpg", "image/webp": "webp" }[blob.type] || "png";
    const date = new Date(createdAt);
    const stamp = Number.isNaN(date.getTime()) ? "saved" : date.toISOString().slice(0, 10);
    return new File([blob], `wearo-look-${stamp}.${extension}`, { type: blob.type });
  };

  const downloadLook = (file) => {
    const downloadUrl = URL.createObjectURL(file);
    const link = document.createElement("a");
    link.href = downloadUrl;
    link.download = file.name;
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
  };

  const shareLook = async (assetId, createdAt) => {
    const file = await prepareLookFile(assetId, createdAt);
    const payload = {
      title: "My Wearo look",
      text: "My virtual try-on from Wearo.ai",
      files: [file],
    };
    if (
      typeof navigator.share === "function" &&
      (typeof navigator.canShare !== "function" || navigator.canShare({ files: [file] }))
    ) {
      await navigator.share(payload);
      return "shared";
    }
    downloadLook(file);
    return "downloaded";
  };

  queueList.addEventListener("click", async (event) => {
    const button = event.target instanceof Element ? event.target.closest("[data-cancel-render-id]") : null;
    if (!button) return;
    const renderId = button.dataset.cancelRenderId;
    setButtonBusy(button, true, "Cancelling…", "Cancel try-on");
    setStatus(status, "Cancelling the active try-on…");
    try {
      await api(`/renders/${encodeURIComponent(renderId)}`, { method: "DELETE" }, auth);
      setStatus(status, "The try-on was cancelled.", "success");
      await loadLooks();
    } catch (error) {
      setStatus(status, error.message, "error");
      setButtonBusy(button, false, "Cancelling…", "Cancel try-on");
    }
  });

  gallery.addEventListener("click", async (event) => {
    const target = event.target instanceof Element ? event.target : null;
    const previewLink = target?.closest(".look-card__image");
    if (previewLink) {
      event.preventDefault();
      previewImage.src = previewLink.href;
      previewTitle.textContent = previewLink.dataset.previewTitle || "Try-on preview";
      previewDialog.showModal();
      return;
    }
    const downloadButton = target?.closest("[data-download-look]");
    if (downloadButton) {
      setButtonBusy(downloadButton, true, "Preparing…", "Download");
      try {
        const file = await prepareLookFile(
          downloadButton.dataset.assetId,
          downloadButton.dataset.createdAt,
        );
        downloadLook(file);
        setStatus(status, "Saved look downloaded.", "success");
      } catch (error) {
        setStatus(status, error.message, "error");
      } finally {
        setButtonBusy(downloadButton, false, "Preparing…", "Download");
      }
      return;
    }

    const shareButton = target?.closest("[data-share-look]");
    if (shareButton) {
      setButtonBusy(shareButton, true, "Preparing…", "Share");
      try {
        const outcome = await shareLook(
          shareButton.dataset.assetId,
          shareButton.dataset.createdAt,
        );
        setStatus(
          status,
          outcome === "shared"
            ? "The saved look was sent to your device share sheet."
            : "File sharing is unavailable in this browser, so the look was downloaded.",
          "success",
        );
      } catch (error) {
        if (error.name !== "AbortError") setStatus(status, error.message, "error");
      } finally {
        setButtonBusy(shareButton, false, "Preparing…", "Share");
      }
      return;
    }

    const deleteButton = target?.closest("[data-delete-look]");
    if (!deleteButton) return;
    if (!await wearoConfirm({ eyebrow: "Saved look", title: "Remove this look?", message: "This look will no longer be available to view or share.", note: "This action permanently removes the generated image from your saved looks.", confirmLabel: "Delete look", cancelLabel: "Keep look" })) {
      return;
    }
    setButtonBusy(deleteButton, true, "Deleting…", "Delete");
    setStatus(status, "Deleting the saved look…");
    try {
      await api(
        `/renders/${encodeURIComponent(deleteButton.dataset.renderId)}/result`,
        { method: "DELETE" },
        auth,
      );
      setStatus(status, "Saved look deleted.", "success");
      await loadLooks();
    } catch (error) {
      setStatus(status, error.message, "error");
      setButtonBusy(deleteButton, false, "Deleting…", "Delete");
    }
  });

  const loadLooks = async ({ page = 1, append = false } = {}) => {
    if (append) {
      loadMore.disabled = true;
      loadMore.textContent = "Loading…";
    } else {
      gallery.setAttribute("aria-busy", "true");
    }
    try {
      const query = new URLSearchParams({ page: String(page), page_size: String(pageSize) });
      const result = await api(`/renders?${query}`, {}, auth);
      const galleryResponse = normalizeGalleryResponse(result);
      const activeQueue = galleryResponse.queue.filter((item) => ["QUEUED", "PROCESSING"].includes(item.status));
      queuePanel.hidden = activeQueue.length === 0;
      queueCount.textContent = activeQueue.length ? `${activeQueue.length} active` : "Recent activity";
      queueList.innerHTML = queueMarkup(activeQueue);
      if (
        galleryResponse.items.length === 0
        && [null, 0].includes(galleryResponse.savedLookCount)
      ) {
        loadedLookCount = 0;
        gallery.innerHTML = lookPlaceholders(pageSize);
        showSavedLookCount(0);
      } else {
        gallery.querySelectorAll(".look-card--filler").forEach((card) => card.remove());
        const savedLooks = lookCardsMarkup(galleryResponse.items);
        if (append) {
          const firstMissingLook = gallery.querySelector(".look-card--missing");
          if (firstMissingLook) firstMissingLook.insertAdjacentHTML("beforebegin", savedLooks);
          else gallery.insertAdjacentHTML("beforeend", savedLooks);
        } else gallery.innerHTML = savedLooks;
        loadedLookCount = append
          ? loadedLookCount + galleryResponse.items.length
          : galleryResponse.items.length;
        if (!galleryResponse.hasNext) {
          const remainder = loadedLookCount % pageSize;
          gallery.insertAdjacentHTML(
            "beforeend",
            lookPlaceholders(remainder ? pageSize - remainder : 0),
          );
        }
        showSavedLookCount(galleryResponse.savedLookCount);
      }
      loadMore.hidden = !galleryResponse.hasNext;
      loadMore.dataset.nextPage = String(galleryResponse.page + 1);
      loadMore.disabled = false;
      loadMore.textContent = "Load more looks";
      if (activeQueue.length && !append) window.setTimeout(loadLooks, 3000);
    } catch (error) {
      if (error.status === 401) {
        clearAuth();
        window.location.assign("/app/sign-in");
        return;
      }
      if (append) {
        loadMore.disabled = false;
        loadMore.textContent = "Try again";
      } else {
        gallery.innerHTML = `
          <section class="mobile-empty looks-empty">
            <span aria-hidden="true">!</span>
            <h2>Looks unavailable</h2>
            <p>Your try-ons are still private. Try opening this page again.</p>
          </section>`;
      }
      setStatus(status, error.message, "error");
    } finally {
      gallery.setAttribute("aria-busy", "false");
    }
  };

  loadMore.addEventListener("click", () => {
    loadLooks({ page: Number(loadMore.dataset.nextPage || 2), append: true });
  });

  loadLooks();
}

function attachPendingDeletionFlow(auth) {
  const message = document.querySelector("#pending-deletion-message");
  const status = document.querySelector("#pending-deletion-status");
  api("/me/account", {}, auth)
    .then((lifecycle) => {
      if (lifecycle.status !== "DELETION_PENDING" || !lifecycle.deletion_at) {
        auth.accountStatus = lifecycle.status;
        delete auth.deletionAt;
        saveAuth(auth);
        window.location.assign("/app/");
        return;
      }
      auth.accountStatus = lifecycle.status;
      auth.deletionAt = lifecycle.deletion_at;
      saveAuth(auth);
      const deletionDate = new Date(lifecycle.deletion_at).toLocaleDateString();
      message.textContent = `Your account is scheduled for permanent deletion on ${deletionDate}. Signing in before this date will restore your account.`;
    })
    .catch((error) => setStatus(status, error.message, "error"));

  document.querySelector("#pending-logout").addEventListener("click", async () => {
    try {
      await api("/auth/logout", { method: "POST" }, auth);
    } finally {
      clearAuth();
      window.location.assign("/app/sign-in");
    }
  });
}

export function renderConsumerApp(root, pathname) {
  document.documentElement.dataset.experience = "consumer";
  captureShopContext(pathname);
  let auth = readAuth();
  const shopContext = readShopContext();
  const shopDetails = readShopDetails();
  if (shopContext && auth && auth.identityVersion !== AUTH_IDENTITY_VERSION) {
    clearAuth();
    auth = null;
  }
  const route = resolvedRoute(pathname, auth);
  const views = {
    "sign-in": () => signInView(shopDetails),
    home: homeView,
    history: historyView,
    payments: paymentsView,
    designs: designsView,
    measurements: measurementsView,
    profile: () => profileView(auth),
    "account-status": pendingDeletionView,
  };
  const titles = { "sign-in": "Sign in", home: "Try on", history: "Looks", payments: "Pricing", designs: "Design Studio", measurements: "My Measurements", profile: "Profile", "account-status": "Account status" };
  document.title = `${titles[route]} · Wearo`;
  root.innerHTML = consumerFrame(route, views[route](), Boolean(auth), shopDetails);
  attachInstallButton();
  if (route === "sign-in") attachSignInFlow();
  if (route === "profile") {
    attachProfileFlow(auth);
    attachDriveIntegration(auth);
  }
  if (route === "home") attachHomeFlow(auth);
  if (route === "history") attachHistoryFlow(auth);
  if (route === "payments") {
    loadConsumerPricing(auth);
    attachConsumerBillingHistory(auth);
  }
  if (route === "designs") attachDesignsFlow(auth);
  if (route === "measurements") attachMeasurementsFlow(auth);
  if (route === "account-status") attachPendingDeletionFlow(auth);
  if (auth && shopContext && route !== "home") {
    ensureSponsoredSession(auth).catch(() => { /* The home screen will show actionable errors. */ });
  }
  if (shopContext && !shopDetails) {
    loadShopDetails()
      .then(() => renderConsumerApp(root, window.location.pathname))
      .catch((error) => {
        const status = document.querySelector("#auth-status");
        if (status) setStatus(status, error.message, "error");
      });
  }
}

export { consumerRoute };
