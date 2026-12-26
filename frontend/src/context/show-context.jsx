
import {
  createContext,
  useEffect,
  useState,
} from "react";

import { PRODUCTS } from "../products";

import {
  withCheckoutLock,
  CheckoutLockBusyError,
  CheckoutLockUnavailableError,
} from "../utils/checkoutLock.js";

export const ShopContext = createContext(null);

export const MAX_PRODUCT_QUANTITY = 100;

const CART_STORAGE_KEY = "paysmart_cart_v1";

const getDefaultCart = () =>
  Object.fromEntries(
    PRODUCTS.map((product) => [product.id, 0])
  );

const isValidProduct = (itemId) =>
  PRODUCTS.some(
    (product) =>
      String(product.id) === String(itemId)
  );

const normalizeCart = (cart) => {
  const normalized = getDefaultCart();

  if (
    !cart ||
    typeof cart !== "object" ||
    Array.isArray(cart)
  ) {
    return normalized;
  }

  PRODUCTS.forEach((product) => {
    const quantity = cart[product.id];

    if (
      Number.isSafeInteger(quantity) &&
      quantity >= 0
    ) {
      normalized[product.id] = Math.min(
        quantity,
        MAX_PRODUCT_QUANTITY
      );
    }
  });

  return normalized;
};

const createDefaultState = () => ({
  version: 2,
  items: getDefaultCart(),
  revision: 0,
  reconciledCheckoutIds: [],
});

const readCartState = () => {
  const raw = localStorage.getItem(
    CART_STORAGE_KEY
  );

  if (raw === null) {
    return createDefaultState();
  }

  const saved = JSON.parse(raw);

  if (
    !saved ||
    typeof saved !== "object" ||
    Array.isArray(saved)
  ) {
    throw new Error("Invalid saved cart.");
  }

  if (saved.version === 2) {
    if (
      !Number.isSafeInteger(saved.revision) ||
      saved.revision < 0 ||
      !Array.isArray(saved.reconciledCheckoutIds) ||
      !saved.items ||
      typeof saved.items !== "object" ||
      Array.isArray(saved.items)
    ) {
      throw new Error("Invalid saved cart state.");
    }

    return {
      version: 2,
      items: normalizeCart(saved.items),
      revision: saved.revision,
      reconciledCheckoutIds:
        saved.reconciledCheckoutIds.filter(
          (id) => typeof id === "string"
        ),
    };
  }

  if ("version" in saved) {
    throw new Error("Unsupported cart version.");
  }

  // Preserve carts saved using the original format.
  return {
    ...createDefaultState(),
    items: normalizeCart(saved),
  };
};

const loadCartState = () => {
  try {
    return readCartState();
  } catch (error) {
    console.warn(
      "Unable to restore saved cart:",
      error
    );

    return createDefaultState();
  }
};

const cartsMatch = (first, second) =>
  PRODUCTS.every(
    (product) =>
      (first[product.id] || 0) ===
      (second[product.id] || 0)
  );

export const ShopContextProvider = ({ children }) => {
  const [cartState, setCartState] =
    useState(loadCartState);

  const [cartError, setCartError] =
    useState("");

  // Synchronize changes made by other browser tabs.
  useEffect(() => {
    const synchronizeCart = () => {
      try {
        setCartState(readCartState());
        setCartError("");
      } catch (error) {
        console.warn(
          "Cart synchronization failed:",
          error
        );

        setCartError(
          "Unable to synchronize your saved cart."
        );
      }
    };

    const handleStorage = (event) => {
      if (
        event.storageArea === localStorage &&
        (
          event.key === CART_STORAGE_KEY ||
          event.key === null
        )
      ) {
        synchronizeCart();
      }
    };

    window.addEventListener(
      "storage",
      handleStorage
    );

    window.addEventListener(
      "focus",
      synchronizeCart
    );

    synchronizeCart();

    return () => {
      window.removeEventListener(
        "storage",
        handleStorage
      );

      window.removeEventListener(
        "focus",
        synchronizeCart
      );
    };
  }, []);

  const persistCartState = (nextState) => {
    const serialized = JSON.stringify(nextState);

    localStorage.setItem(
      CART_STORAGE_KEY,
      serialized
    );

    if (
      localStorage.getItem(CART_STORAGE_KEY) !==
      serialized
    ) {
      throw new Error(
        "Cart state could not be saved."
      );
    }

    setCartState(nextState);
  };

  // Used by Payment while it owns the shared lock.
  const getLatestCartState = () => {
    const latest = readCartState();

    setCartState(latest);

    return latest;
  };

  const setCartItems = async (value) => {
    setCartError("");

    try {
      return await withCheckoutLock(() => {
        // Never mutate a stale in-memory cart.
        const previous = readCartState();

        const nextItems = normalizeCart(
          typeof value === "function"
            ? value(previous.items)
            : value
        );

        if (
          cartsMatch(previous.items, nextItems)
        ) {
          setCartState(previous);

          return false;
        }

        persistCartState({
          ...previous,
          items: nextItems,
          revision: previous.revision + 1,
        });

        return true;
      });

    } catch (error) {
      if (error instanceof CheckoutLockBusyError) {
        setCartError(
          "Another tab is updating your cart or " +
          "processing checkout. Please try again."
        );
      } else if (
        error instanceof CheckoutLockUnavailableError
      ) {
        setCartError(
          "Secure cart coordination is unavailable. " +
          "Please use a supported browser."
        );
      } else {
        console.error("Cart update failed:", error);

        setCartError(
          "Your cart could not be updated. " +
          "Please try again."
        );
      }

      return false;
    }
  };

  const addToCart = (itemId) => {
    if (!isValidProduct(itemId)) {
      return;
    }

    return setCartItems((previous) => ({
      ...previous,
      [itemId]: Math.min(
        previous[itemId] + 1,
        MAX_PRODUCT_QUANTITY
      ),
    }));
  };

  const removeFromCart = (itemId) => {
    if (!isValidProduct(itemId)) {
      return;
    }

    return setCartItems((previous) => ({
      ...previous,
      [itemId]: Math.max(
        0,
        previous[itemId] - 1
      ),
    }));
  };

  const clearCart = () =>
    setCartItems(getDefaultCart());

  // The caller MUST already hold the shared lock.
  // Do not acquire another lock inside this function.
  const reconcileCheckout = (
    checkoutId,
    purchasedItems,
    originalRevision
  ) => {
    if (
      typeof checkoutId !== "string" ||
      !checkoutId
    ) {
      throw new Error("Invalid checkout ID.");
    }

    const previous = readCartState();

    if (
      previous.reconciledCheckoutIds.includes(
        checkoutId
      )
    ) {
      setCartState(previous);

      return {
        status: "already_reconciled",
      };
    }

    const unchanged =
      Number.isSafeInteger(originalRevision) &&
      previous.revision === originalRevision &&
      cartsMatch(
        previous.items,
        purchasedItems
      );

    const nextItems = unchanged
      ? getDefaultCart()
      : previous.items;

    persistCartState({
      ...previous,
      items: nextItems,
      revision: previous.revision + 1,
      reconciledCheckoutIds: [
        ...previous.reconciledCheckoutIds,
        checkoutId,
      ],
    });

    return {
      status: unchanged
        ? "reconciled"
        : "cart_preserved",
    };
  };

  const cartItems = cartState.items;

  const totalPrice = PRODUCTS.reduce(
    (total, product) =>
      total +
      product.price * cartItems[product.id],
    0
  );

  const totalItems = Object.values(
    cartItems
  ).reduce(
    (total, quantity) => total + quantity,
    0
  );

  const contextValue = {
    cartItems,
    cartRevision: cartState.revision,
    cartError,
    addToCart,
    removeFromCart,
    setCartItems,
    clearCart,
    getLatestCartState,
    reconcileCheckout,
    totalPrice,
    totalItems,
  };

  return (
    <ShopContext.Provider value={contextValue}>
      {cartError && (
        <div
          role="alert"
          className="fixed bottom-4 left-4 z-50 max-w-sm bg-red-50 border border-red-300 rounded-lg shadow-lg p-4 text-sm text-red-800"
        >
          <p>{cartError}</p>

          <button
            type="button"
            onClick={() => setCartError("")}
            className="mt-2 font-semibold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {children}
    </ShopContext.Provider>
  );
};
