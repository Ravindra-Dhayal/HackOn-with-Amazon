
import {
  test,
  beforeEach,
  afterEach,
} from "node:test";

import assert from "node:assert/strict";

import {
  CHECKOUT_LOCK_NAME,
  CheckoutLockBusyError,
  CheckoutLockUnavailableError,
  supportsCheckoutLock,
  withCheckoutLock,
} from "../src/utils/checkoutLock.js";

const originalNavigatorDescriptor =
  Object.getOwnPropertyDescriptor(
    globalThis,
    "navigator"
  );

let requests;
let locked;

function installNavigator(value) {
  Object.defineProperty(
    globalThis,
    "navigator",
    {
      configurable: true,
      writable: true,
      value,
    }
  );
}

beforeEach(() => {
  requests = [];
  locked = false;

  installNavigator({
    locks: {
      async request(name, options, callback) {
        requests.push({ name, options });

        if (locked && options.ifAvailable) {
          return callback(null);
        }

        if (locked) {
          throw new Error(
            "Unexpected queued request in test mock"
          );
        }

        locked = true;

        try {
          return await callback({
            name,
            mode: "exclusive",
          });
        } finally {
          locked = false;
        }
      },
    },
  });
});

afterEach(() => {
  if (originalNavigatorDescriptor) {
    Object.defineProperty(
      globalThis,
      "navigator",
      originalNavigatorDescriptor
    );
  } else {
    delete globalThis.navigator;
  }
});

test("detects Web Locks support", () => {
  assert.equal(
    supportsCheckoutLock(),
    true
  );
});

test("detects unsupported browsers", () => {
  installNavigator({});

  assert.equal(
    supportsCheckoutLock(),
    false
  );
});

test("executes operation under exclusive lock", async () => {
  const result = await withCheckoutLock(
    async () => {
      assert.equal(locked, true);
      return "completed";
    }
  );

  assert.equal(result, "completed");
  assert.equal(locked, false);

  assert.deepEqual(requests[0], {
    name: CHECKOUT_LOCK_NAME,
    options: {
      mode: "exclusive",
      ifAvailable: true,
    },
  });
});

test("rejects operation when lock is busy", async () => {
  locked = true;

  let executed = false;

  await assert.rejects(
    withCheckoutLock(() => {
      executed = true;
    }),
    CheckoutLockBusyError
  );

  assert.equal(executed, false);
});

test("releases lock after operation failure", async () => {
  await assert.rejects(
    withCheckoutLock(async () => {
      throw new Error("Simulated checkout failure");
    }),
    /Simulated checkout failure/
  );

  assert.equal(locked, false);

  const result = await withCheckoutLock(
    () => "retry successful"
  );

  assert.equal(result, "retry successful");
});

test("rejects checkout in unsupported browser", async () => {
  installNavigator({});

  let executed = false;

  await assert.rejects(
    withCheckoutLock(() => {
      executed = true;
    }),
    CheckoutLockUnavailableError
  );

  assert.equal(executed, false);
});

test("rejects invalid operation argument", async () => {
  await assert.rejects(
    withCheckoutLock(null),
    TypeError
  );

  assert.equal(requests.length, 0);
});

test("supports waiting lock request options", async () => {
  await withCheckoutLock(
    () => "completed",
    { wait: true }
  );

  assert.deepEqual(requests[0], {
    name: CHECKOUT_LOCK_NAME,
    options: {
      mode: "exclusive",
    },
  });
});

test("prevents overlapping checkout operations", async () => {
  let releaseFirst;

  const firstOperation = withCheckoutLock(
    () => new Promise((resolve) => {
      releaseFirst = resolve;
    })
  );

  assert.equal(locked, true);

  try {
    await assert.rejects(
      withCheckoutLock(
        () => "second checkout"
      ),
      CheckoutLockBusyError
    );
  } finally {
    releaseFirst("first checkout completed");
    await firstOperation;
  }

  assert.equal(locked, false);

  const nextOperation = await withCheckoutLock(
    () => "next checkout completed"
  );

  assert.equal(
    nextOperation,
    "next checkout completed"
  );
});
