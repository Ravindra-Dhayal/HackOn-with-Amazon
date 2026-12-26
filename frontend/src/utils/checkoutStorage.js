
import { PRODUCT_CATALOG } from "../data/productCatalog.js";

const CHECKOUT_STORAGE_KEY = "paysmart_checkout_v1";

const UUID_V4_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

const VALID_PRODUCT_IDS = new Set(
  PRODUCT_CATALOG.map((product) => String(product.id))
);

const PAYMENT_METHODS = new Set([
  "UPI",
  "Credit Card",
  "Debit Card",
  "Net Banking",
  "EMI",
  "COD",
]);

function isValidCheckoutId(value) {
  return (
    typeof value === "string" &&
    UUID_V4_PATTERN.test(value)
  );
}

function isValidCartRevision(value) {
  return (
    value === null ||
    (
      Number.isSafeInteger(value) &&
      value >= 0
    )
  );
}

export function normalizeCheckoutCart(cartItems) {
  if (
    !cartItems ||
    typeof cartItems !== "object" ||
    Array.isArray(cartItems)
  ) {
    throw new Error("Invalid checkout cart.");
  }

  const normalized = {};

  for (const [productId, quantity] of Object.entries(cartItems)) {
    if (!VALID_PRODUCT_IDS.has(productId)) {
      throw new Error("Invalid checkout product.");
    }

    if (
      !Number.isSafeInteger(quantity) ||
      quantity < 0 ||
      quantity > 100
    ) {
      throw new Error("Invalid checkout quantity.");
    }

    if (quantity > 0) {
      normalized[productId] = quantity;
    }
  }

  if (Object.keys(normalized).length === 0) {
    throw new Error("Checkout cart is empty.");
  }

  return normalized;
}

function isValidReceipt(receipt, request) {
  if (
    !receipt ||
    typeof receipt !== "object" ||
    Array.isArray(receipt)
  ) {
    return false;
  }

  const normalizedCart = normalizeCheckoutCart(
    request.cartItems
  );

  const expectedQuantity = Object.values(
    normalizedCart
  ).reduce(
    (total, quantity) => total + quantity,
    0
  );

  const expectedOrderCount =
    Object.keys(normalizedCart).length;

  return (
    receipt.message === "checkout successful" &&

    receipt.checkout_id === request.checkoutId &&

    Number.isFinite(receipt.total_amount) &&
    receipt.total_amount > 0 &&

    Number.isSafeInteger(receipt.total_items) &&
    receipt.total_items === expectedQuantity &&

    receipt.payment_method === request.paymentMethod &&

    Number.isFinite(receipt.total_savings) &&
    receipt.total_savings >= 0 &&

    typeof receipt.replayed === "boolean" &&

    Array.isArray(receipt.order_ids) &&

    receipt.order_ids.length === expectedOrderCount &&

    receipt.order_ids.every(
      (id) => Number.isSafeInteger(id) && id > 0
    ) &&

    new Set(receipt.order_ids).size ===
      receipt.order_ids.length
  );
}

export function loadCheckoutState() {
  const raw = localStorage.getItem(
    CHECKOUT_STORAGE_KEY
  );

  if (raw === null) {
    return null;
  }

  const state = JSON.parse(raw);

  if (
    !state ||
    !["pending", "completed"].includes(state.status) ||
    !isValidCheckoutId(state.request?.checkoutId) ||
    !PAYMENT_METHODS.has(state.request?.paymentMethod) ||
    !isValidCartRevision(state.cartRevision ?? null)
  ) {
    throw new Error("Stored checkout state is invalid.");
  }

  normalizeCheckoutCart(state.request.cartItems);

  if (
    state.status === "completed" &&
    !isValidReceipt(state.receipt, state.request)
  ) {
    throw new Error("Stored checkout receipt is invalid.");
  }

  return state;
}

function saveCheckoutState(state) {
  const serialized = JSON.stringify(state);

  localStorage.setItem(
    CHECKOUT_STORAGE_KEY,
    serialized
  );

  if (
    localStorage.getItem(CHECKOUT_STORAGE_KEY) !==
    serialized
  ) {
    throw new Error(
      "Checkout state could not be saved."
    );
  }

  return state;
}

export function createPendingCheckout(
  cartItems,
  paymentMethod,
  cartRevision = null
) {
  const existing = loadCheckoutState();

  if (existing !== null) {
    throw new Error(
      "An existing checkout must be resolved first."
    );
  }

  if (
    typeof paymentMethod !== "string" ||
    !paymentMethod.trim()
  ) {
    throw new Error("Select a payment method.");
  }

  if (!PAYMENT_METHODS.has(paymentMethod)) {
    throw new Error("Invalid payment method.");
  }

  if (!isValidCartRevision(cartRevision)) {
    throw new Error("Invalid cart revision.");
  }

  const normalizedCart =
    normalizeCheckoutCart(cartItems);

  if (
    typeof globalThis.crypto?.randomUUID !== "function"
  ) {
    throw new Error(
      "Secure checkout ID generation is unavailable."
    );
  }

  const request = {
    checkoutId: globalThis.crypto.randomUUID(),
    cartItems: normalizedCart,
    paymentMethod,
  };

  return saveCheckoutState({
    status: "pending",
    request,
    cartRevision,
    createdAt: new Date().toISOString(),
  });
}

export function completeCheckout(
  checkoutId,
  receipt
) {
  const existing = loadCheckoutState();

  if (
    !existing ||
    existing.request.checkoutId !== checkoutId
  ) {
    throw new Error("Checkout state does not match.");
  }

  if (!isValidReceipt(receipt, existing.request)) {
    throw new Error("Invalid checkout receipt.");
  }

  if (existing.status === "completed") {
    return existing;
  }

  return saveCheckoutState({
    ...existing,
    status: "completed",
    receipt,
    completedAt: new Date().toISOString(),
  });
}

export function clearCompletedCheckout(checkoutId) {
  const existing = loadCheckoutState();

  if (
    !existing ||
    existing.status !== "completed" ||
    existing.request.checkoutId !== checkoutId
  ) {
    throw new Error(
      "Only a matching completed checkout can be cleared."
    );
  }

  localStorage.removeItem(CHECKOUT_STORAGE_KEY);

  if (
    localStorage.getItem(CHECKOUT_STORAGE_KEY) !== null
  ) {
    throw new Error(
      "Completed checkout could not be cleared."
    );
  }
}
