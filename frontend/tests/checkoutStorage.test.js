
import {
    test,
    beforeEach,
    afterEach,
} from "node:test";

import assert from "node:assert/strict";

import {
    normalizeCheckoutCart,
    loadCheckoutState,
    createPendingCheckout,
    completeCheckout,
    clearCompletedCheckout,
} from "../src/utils/checkoutStorage.js";

const STORAGE_KEY = "paysmart_checkout_v1";

let storage;

const originalStorageDescriptor =
    Object.getOwnPropertyDescriptor(
        globalThis,
        "localStorage"
    );

beforeEach(() => {
    storage = new Map();

    Object.defineProperty(globalThis, "localStorage", {
        configurable: true,
        writable: true,
        value: {
            getItem(key) {
                return storage.has(key)
                    ? storage.get(key)
                    : null;
            },

            setItem(key, value) {
                storage.set(key, String(value));
            },

            removeItem(key) {
                storage.delete(key);
            },

            clear() {
                storage.clear();
            },
        },
    });
});

afterEach(() => {
    if (originalStorageDescriptor) {
        Object.defineProperty(
            globalThis,
            "localStorage",
            originalStorageDescriptor
        );
    } else {
        delete globalThis.localStorage;
    }
});

function createCheckout() {
    return createPendingCheckout(
        { "1": 2, "2": 1, "3": 0 },
        "UPI",
        10
    );
}

function makeReceipt(checkoutId) {
    return {
        message: "checkout successful",
        checkout_id: checkoutId,
        total_amount: 417,
        total_items: 3,
        payment_method: "UPI",
        order_ids: [1, 2],
        total_savings: 0,
        replayed: false,
    };
}

test("returns null when no checkout exists", () => {
    assert.equal(loadCheckoutState(), null);
});

test("normalizes cart and removes zero quantities", () => {
    const result = normalizeCheckoutCart({
        "1": 2,
        "2": 1,
        "3": 0,
    });

    assert.deepEqual(result, {
        "1": 2,
        "2": 1,
    });
});

test("rejects invalid cart types", () => {
    for (const cart of [
        null,
        undefined,
        [],
        "invalid",
        123,
        true,
    ]) {
        assert.throws(
            () => normalizeCheckoutCart(cart),
            /Invalid checkout cart/
        );
    }
});

test("rejects empty carts", () => {
    for (const cart of [
        {},
        { "1": 0 },
        { "1": 0, "2": 0 },
    ]) {
        assert.throws(
            () => normalizeCheckoutCart(cart),
            /Checkout cart is empty/
        );
    }
});

test("rejects invalid quantities", () => {
    for (const quantity of [
        -1,
        101,
        1.5,
        "2",
        true,
        null,
        NaN,
        Infinity,
    ]) {
        assert.throws(
            () => normalizeCheckoutCart({
                "1": quantity,
            }),
            /Invalid checkout quantity/
        );
    }
});

test("allows maximum quantity of 100", () => {
    assert.deepEqual(
        normalizeCheckoutCart({ "1": 100 }),
        { "1": 100 }
    );
});

test("creates and persists a pending checkout", () => {
    const pending = createCheckout();

    assert.equal(pending.status, "pending");

    assert.match(
        pending.request.checkoutId,
        /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i
    );

    assert.equal(
        pending.request.paymentMethod,
        "UPI"
    );

    assert.deepEqual(
        pending.request.cartItems,
        { "1": 2, "2": 1 }
    );

    assert.deepEqual(
        loadCheckoutState(),
        pending
    );
});

test("preserves the original cart revision", () => {
    const pending = createCheckout();

    assert.equal(pending.cartRevision, 10);
    assert.equal(loadCheckoutState().cartRevision, 10);
});

test("rejects missing payment method", () => {
    for (const method of [
        "",
        "   ",
        null,
        undefined,
        123,
    ]) {
        assert.throws(
            () => createPendingCheckout(
                { "1": 1 },
                method
            ),
            /Select a payment method/
        );
    }

    assert.equal(loadCheckoutState(), null);
});

test("does not overwrite an existing pending checkout", () => {
    const pending = createCheckout();

    assert.throws(
        () => createPendingCheckout(
            { "1": 1 },
            "Credit Card"
        ),
        /existing checkout must be resolved/
    );

    assert.deepEqual(
        loadCheckoutState(),
        pending
    );
});

test("recovers the original saved checkout request", () => {
    const pending = createCheckout();

    const recovered = loadCheckoutState();

    assert.deepEqual(
        recovered.request,
        pending.request
    );

    assert.equal(
        recovered.request.checkoutId,
        pending.request.checkoutId
    );
});

test("does not clear an unresolved pending checkout", () => {
    const pending = createCheckout();

    assert.throws(
        () => clearCompletedCheckout(
            pending.request.checkoutId
        ),
        /Only a matching completed checkout/
    );

    assert.deepEqual(
        loadCheckoutState(),
        pending
    );
});

test("rejects a mismatched checkout ID", () => {
    const pending = createCheckout();

    assert.throws(
        () => completeCheckout(
            "different-checkout-id",
            makeReceipt(pending.request.checkoutId)
        ),
        /Checkout state does not match/
    );

    assert.deepEqual(
        loadCheckoutState(),
        pending
    );
});

test("rejects invalid receipts without losing pending state", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const receipt = makeReceipt(checkoutId);

    const invalidReceipts = [
        null,
        { ...receipt, message: "failed" },
        { ...receipt, checkout_id: "wrong-id" },
        { ...receipt, total_amount: 0 },
        { ...receipt, total_amount: NaN },
        { ...receipt, total_items: 0 },
        { ...receipt, total_items: 1.5 },
        { ...receipt, payment_method: "COD" },
        { ...receipt, order_ids: [] },
        { ...receipt, order_ids: null },
    ];

    for (const invalidReceipt of invalidReceipts) {
        assert.throws(
            () => completeCheckout(
                checkoutId,
                invalidReceipt
            ),
            /Invalid checkout receipt/
        );

        assert.deepEqual(
            loadCheckoutState(),
            pending
        );
    }
});

test("persists a completed checkout receipt", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const receipt = makeReceipt(checkoutId);

    const completed = completeCheckout(
        checkoutId,
        receipt
    );

    assert.equal(completed.status, "completed");

    assert.deepEqual(completed.receipt, receipt);

    assert.equal(completed.cartRevision, 10);

    assert.deepEqual(
        loadCheckoutState(),
        completed
    );
});

test("accepts a replayed checkout receipt", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const receipt = {
        ...makeReceipt(checkoutId),
        replayed: true,
    };

    const completed = completeCheckout(
        checkoutId,
        receipt
    );

    assert.equal(completed.status, "completed");
    assert.equal(completed.receipt.replayed, true);
});

test("does not overwrite a completed checkout", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const completed = completeCheckout(
        checkoutId,
        makeReceipt(checkoutId)
    );

    assert.throws(
        () => createPendingCheckout(
            { "1": 1 },
            "UPI"
        ),
        /existing checkout must be resolved/
    );

    assert.deepEqual(
        loadCheckoutState(),
        completed
    );
});

test("clears only the matching completed checkout", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    completeCheckout(
        checkoutId,
        makeReceipt(checkoutId)
    );

    assert.throws(
        () => clearCompletedCheckout("wrong-id"),
        /Only a matching completed checkout/
    );

    clearCompletedCheckout(checkoutId);

    assert.equal(loadCheckoutState(), null);
});

test("generates a new UUID for a new checkout", () => {
    const first = createCheckout();

    const firstId = first.request.checkoutId;

    completeCheckout(
        firstId,
        makeReceipt(firstId)
    );

    clearCompletedCheckout(firstId);

    const second = createCheckout();

    assert.notEqual(
        second.request.checkoutId,
        firstId
    );
});

test("rejects corrupted stored JSON", () => {
    storage.set(STORAGE_KEY, "{invalid json");

    assert.throws(
        () => loadCheckoutState(),
        SyntaxError
    );

    assert.equal(
        storage.get(STORAGE_KEY),
        "{invalid json"
    );
});

test("rejects invalid stored checkout state", () => {
    storage.set(
        STORAGE_KEY,
        JSON.stringify({
            status: "unknown",
            request: {},
        })
    );

    assert.throws(
        () => loadCheckoutState(),
        /Stored checkout state is invalid/
    );
});

test("rejects stored receipt with mismatched ID", () => {
    const pending = createCheckout();

    storage.set(
        STORAGE_KEY,
        JSON.stringify({
            ...pending,
            status: "completed",
            receipt: makeReceipt("wrong-id"),
        })
    );

    assert.throws(
        () => loadCheckoutState(),
        /Stored checkout receipt is invalid/
    );
});

test("prevents checkout when storage write fails", () => {
    globalThis.localStorage.setItem = () => {
        throw new Error("Storage unavailable");
    };

    assert.throws(
        () => createCheckout(),
        /Storage unavailable/
    );

    assert.equal(loadCheckoutState(), null);
});

test("detects unsuccessful storage persistence", () => {
    globalThis.localStorage.setItem = () => {
        // Simulate a storage write that saves nothing.
    };

    assert.throws(
        () => createCheckout(),
        /Checkout state could not be saved/
    );

    assert.equal(loadCheckoutState(), null);
});



test("rejects unknown product IDs", () => {
    for (const cart of [
        { "999": 1 },
        { "1": 1, "999": 2 },
        { "999": 0 },
        JSON.parse('{"1":1,"__proto__":2}'),
    ]) {
        assert.throws(
            () => normalizeCheckoutCart(cart),
            /Invalid checkout product/
        );
    }
});

test("rejects unsupported payment methods", () => {
    assert.throws(
        () => createPendingCheckout(
            { "1": 1 },
            "Unknown Method"
        ),
        /Invalid payment method/
    );

    assert.equal(loadCheckoutState(), null);
});

test("rejects invalid cart revisions", () => {
    for (const revision of [
        -1,
        1.5,
        "10",
        NaN,
        Infinity,
        true,
    ]) {
        assert.throws(
            () => createPendingCheckout(
                { "1": 1 },
                "UPI",
                revision
            ),
            /Invalid cart revision/
        );
    }

    assert.equal(loadCheckoutState(), null);
});

test("rejects receipt quantity mismatch", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    assert.throws(
        () => completeCheckout(checkoutId, {
            ...makeReceipt(checkoutId),
            total_items: 999,
        }),
        /Invalid checkout receipt/
    );

    assert.deepEqual(
        loadCheckoutState(),
        pending
    );
});

test("rejects invalid or duplicate order IDs", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    for (const orderIds of [
        [1, 1],
        [0, 2],
        [-1, 2],
        [1.5, 2],
        ["1", 2],
        [null, 2],
        [1],
        [1, 2, 3],
    ]) {
        assert.throws(
            () => completeCheckout(checkoutId, {
                ...makeReceipt(checkoutId),
                order_ids: orderIds,
            }),
            /Invalid checkout receipt/
        );
    }

    assert.deepEqual(
        loadCheckoutState(),
        pending
    );
});

test("rejects invalid receipt savings", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    for (const savings of [
        -1,
        NaN,
        Infinity,
        "10",
        null,
        undefined,
    ]) {
        assert.throws(
            () => completeCheckout(checkoutId, {
                ...makeReceipt(checkoutId),
                total_savings: savings,
            }),
            /Invalid checkout receipt/
        );
    }
});

test("fully validates restored completed receipts", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const receipt = makeReceipt(checkoutId);

    const invalidReceipts = [
        { ...receipt, total_amount: -1 },
        { ...receipt, total_items: 999 },
        { ...receipt, payment_method: "COD" },
        { ...receipt, order_ids: [1, 1] },
        { ...receipt, total_savings: -10 },
        { ...receipt, replayed: "false" },
    ];

    for (const invalidReceipt of invalidReceipts) {
        storage.set(
            STORAGE_KEY,
            JSON.stringify({
                ...pending,
                status: "completed",
                receipt: invalidReceipt,
            })
        );

        assert.throws(
            () => loadCheckoutState(),
            /Stored checkout receipt is invalid/
        );
    }
});

test("preserves an already completed receipt", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const original = completeCheckout(
        checkoutId,
        makeReceipt(checkoutId)
    );

    const repeated = completeCheckout(
        checkoutId,
        {
            ...makeReceipt(checkoutId),
            replayed: true,
        }
    );

    assert.deepEqual(repeated, original);

    assert.deepEqual(
        loadCheckoutState(),
        original
    );
});

test("detects unsuccessful checkout removal", () => {
    const pending = createCheckout();

    const checkoutId = pending.request.checkoutId;

    const completed = completeCheckout(
        checkoutId,
        makeReceipt(checkoutId)
    );

    globalThis.localStorage.removeItem = () => {
        // Simulate unsuccessful removal.
    };

    assert.throws(
        () => clearCompletedCheckout(checkoutId),
        /Completed checkout could not be cleared/
    );

    assert.deepEqual(
        loadCheckoutState(),
        completed
    );
});
