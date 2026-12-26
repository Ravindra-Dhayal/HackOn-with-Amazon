
export const CHECKOUT_LOCK_NAME =
  "paysmart_checkout_cart_lock_v1";

export class CheckoutLockBusyError extends Error {
  constructor() {
    super(
      "Another tab is currently processing a checkout or cart update."
    );

    this.name = "CheckoutLockBusyError";
  }
}

export class CheckoutLockUnavailableError extends Error {
  constructor() {
    super(
      "Secure checkout coordination is unavailable in this browser."
    );

    this.name = "CheckoutLockUnavailableError";
  }
}

export function supportsCheckoutLock() {
  return (
    typeof globalThis.navigator?.locks?.request ===
    "function"
  );
}

export async function withCheckoutLock(
  operation,
  { wait = false } = {}
) {
  if (typeof operation !== "function") {
    throw new TypeError(
      "A checkout operation function is required."
    );
  }

  if (!supportsCheckoutLock()) {
    throw new CheckoutLockUnavailableError();
  }

  const options = {
    mode: "exclusive",
  };

  if (!wait) {
    options.ifAvailable = true;
  }

  return globalThis.navigator.locks.request(
    CHECKOUT_LOCK_NAME,
    options,
    async (lock) => {
      if (!lock) {
        throw new CheckoutLockBusyError();
      }

      return await operation();
    }
  );
}
