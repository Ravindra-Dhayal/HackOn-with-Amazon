
import { useContext, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ShopContext } from "../context/show-context";
import { PRODUCTS } from "../products";
import api from "../config/api";
import {
    loadCheckoutState,
    createPendingCheckout,
    completeCheckout,
    clearCompletedCheckout,
} from "../utils/checkoutStorage";
import {
    withCheckoutLock,
    CheckoutLockBusyError,
    CheckoutLockUnavailableError,
} from "../utils/checkoutLock.js";

const PAYMENT_METHODS = [
    { value: "UPI", label: "UPI", description: "Unified Payments Interface" },
    { value: "Credit Card", label: "Credit Card", description: "Credit card payment" },
    { value: "Debit Card", label: "Debit Card", description: "Debit card payment" },
    { value: "Net Banking", label: "Net Banking", description: "Online bank payment" },
    { value: "EMI", label: "EMI / Pay Later", description: "Installment payment option" },
    { value: "COD", label: "Cash on Delivery", description: "Payment upon delivery" },
];

const formatCurrency = (amount) =>
    new Intl.NumberFormat("en-US", {
        style: "currency",
        currency: "USD",
    }).format(amount);

const Payment = () => {
    const {
        cartItems,
        totalPrice,
        totalItems,
        cartRevision,
        getLatestCartState,
        reconcileCheckout,
    } = useContext(ShopContext);

    const navigate = useNavigate();

    const [paymentMethod, setPaymentMethod] = useState("");
    const [recommendation, setRecommendation] = useState(null);
    const [recommendationLoading, setRecommendationLoading] = useState(false);
    const [recommendationError, setRecommendationError] = useState("");
    const [retryCount, setRetryCount] = useState(0);

    const [isProcessing, setIsProcessing] = useState(false);
    const [checkoutError, setCheckoutError] = useState("");
    const [checkoutState, setCheckoutState] = useState(() => {
        try {
            return {
                saved: loadCheckoutState(),
                error: "",
            };
        } catch {
            return {
                saved: null,
                error: "Unable to recover saved checkout information.",
            };
        }
    });

    const pendingCheckout =
        checkoutState.saved?.status === "pending"
            ? checkoutState.saved
            : null;

    const completedCheckout =
        checkoutState.saved?.status === "completed"
            ? checkoutState.saved
            : null;

    const completedOrder = completedCheckout
        ? {
            amount: completedCheckout.receipt.total_amount,
            method: completedCheckout.receipt.payment_method,
            quantity: completedCheckout.receipt.total_items,
        }
        : null;

    const orderUncertain = Boolean(
        pendingCheckout || checkoutState.error
    );

    const checkoutInProgress = useRef(false);


    useEffect(() => {
        const synchronizeCheckout = () => {
            try {
                const saved = loadCheckoutState();

                setCheckoutState({
                    saved,
                    error: "",
                });

                if (!saved) {
                    setReconciliationStatus("");
                    setReconciliationError("");
                }
            } catch {
                setCheckoutState({
                    saved: null,
                    error:
                        "Unable to synchronize saved checkout information.",
                });
            }
        };

        const handleStorage = (event) => {
            if (
                event.storageArea === localStorage &&
                (
                    event.key === "paysmart_checkout_v1" ||
                    event.key === null
                )
            ) {
                synchronizeCheckout();
            }
        };

        window.addEventListener(
            "storage",
            handleStorage
        );

        window.addEventListener(
            "focus",
            synchronizeCheckout
        );

        synchronizeCheckout();

        return () => {
            window.removeEventListener(
                "storage",
                handleStorage
            );

            window.removeEventListener(
                "focus",
                synchronizeCheckout
            );
        };
    }, []);



    const [reconciliationStatus, setReconciliationStatus] =
        useState("");

    const [reconciliationError, setReconciliationError] =
        useState("");


    const handleContinueShopping = async () => {
        if (
            !completedCheckout ||
            checkoutInProgress.current
        ) {
            return;
        }

        checkoutInProgress.current = true;

        setIsProcessing(true);
        setReconciliationError("");

        try {
            await withCheckoutLock(() => {
                const latest = loadCheckoutState();

                if (!latest) {
                    // Another tab has already handled the receipt.
                    getLatestCartState();

                    setCheckoutState({
                        saved: null,
                        error: "",
                    });

                    navigate("/", {
                        replace: true,
                    });

                    return;
                }

                if (
                    latest.status !== "completed" ||
                    latest.request.checkoutId !==
                    completedCheckout.request.checkoutId
                ) {
                    setCheckoutState({
                        saved: latest,
                        error: "",
                    });

                    setReconciliationError(
                        "Checkout state changed in another tab. " +
                        "Please review the current checkout."
                    );

                    return;
                }

                const result = reconcileCheckout(
                    latest.request.checkoutId,
                    latest.request.cartItems,
                    latest.cartRevision
                );

                setReconciliationStatus(result.status);

                if (result.status === "cart_preserved") {
                    return;
                }

                clearCompletedCheckout(
                    latest.request.checkoutId
                );

                setCheckoutState({
                    saved: null,
                    error: "",
                });

                navigate("/", {
                    replace: true,
                });
            });

        } catch (error) {
            if (error instanceof CheckoutLockBusyError) {
                setReconciliationError(
                    "Another tab is updating the cart or receipt. " +
                    "Please retry Continue Shopping."
                );
            } else if (
                error instanceof CheckoutLockUnavailableError
            ) {
                setReconciliationError(
                    "Secure checkout coordination is unavailable. " +
                    "Please use a supported browser."
                );
            } else {
                setReconciliationError(
                    "Your order is confirmed, but the cart or receipt " +
                    "could not be updated. Please retry Continue Shopping."
                );
            }

        } finally {
            checkoutInProgress.current = false;
            setIsProcessing(false);
        }
    };



    const recommendedMethod =
        recommendation?.recommended_payment_method;

    useEffect(() => {
        if (totalItems === 0) {
            setRecommendation(null);
            setRecommendationLoading(false);
            return;
        }

        const controller = new AbortController();

        const fetchRecommendation = async () => {
            setRecommendationLoading(true);
            setRecommendationError("");
            setRecommendation(null);

            try {
                const response = await api.post(
                    "/predict",
                    { cartItems },
                    { signal: controller.signal }
                );

                if (!controller.signal.aborted) {
                    setRecommendation(response.data);
                }
            } catch (error) {
                if (!controller.signal.aborted) {
                    setRecommendationError(
                        "Payment recommendation is currently unavailable. " +
                        "You can still select a payment method manually."
                    );
                }
            } finally {
                if (!controller.signal.aborted) {
                    setRecommendationLoading(false);
                }
            }
        };

        fetchRecommendation();

        return () => controller.abort();
    }, [cartItems, totalItems, retryCount]);



    const handleCheckout = async () => {
        if (checkoutInProgress.current) {
            return;
        }

        checkoutInProgress.current = true;

        setIsProcessing(true);
        setCheckoutError("");

        try {
            await withCheckoutLock(async () => {
                let saved = loadCheckoutState();

                if (saved?.status === "completed") {
                    setCheckoutState({
                        saved,
                        error: "",
                    });

                    return;
                }

                // A stale recovery screen must not create
                // a new checkout after another tab clears it.
                if (checkoutState.saved && !saved) {
                    setCheckoutState({
                        saved: null,
                        error: "",
                    });

                    setCheckoutError(
                        "Checkout state changed in another tab. " +
                        "Please review your cart."
                    );

                    return;
                }

                if (
                    checkoutState.saved &&
                    saved &&
                    checkoutState.saved.request.checkoutId !==
                    saved.request.checkoutId
                ) {
                    setCheckoutState({
                        saved,
                        error: "",
                    });

                    setCheckoutError(
                        "A different checkout was found. " +
                        "Please review the saved request."
                    );

                    return;
                }

                if (!saved) {
                    const latestCart = getLatestCartState();

                    const cartChanged =
                        latestCart.revision !== cartRevision ||
                        PRODUCTS.some(
                            (product) =>
                                latestCart.items[product.id] !==
                                cartItems[product.id]
                        );

                    if (cartChanged) {
                        setCheckoutError(
                            "Your cart changed in another tab. " +
                            "Please review it before checkout."
                        );

                        return;
                    }

                    const latestTotalItems = Object.values(
                        latestCart.items
                    ).reduce(
                        (total, quantity) => total + quantity,
                        0
                    );

                    if (latestTotalItems === 0) {
                        setCheckoutError(
                            "Your cart is empty."
                        );

                        return;
                    }

                    if (
                        !PAYMENT_METHODS.some(
                            (method) =>
                                method.value === paymentMethod
                        )
                    ) {
                        setCheckoutError(
                            "Please select a payment method."
                        );

                        return;
                    }

                    saved = createPendingCheckout(
                        latestCart.items,
                        paymentMethod,
                        latestCart.revision
                    );
                }

                setCheckoutState({
                    saved,
                    error: "",
                });

                // Always submit the original persisted request.
                const response = await api.post(
                    "/checkout",
                    saved.request
                );

                const completed = completeCheckout(
                    saved.request.checkoutId,
                    response.data
                );

                setCheckoutState({
                    saved: completed,
                    error: "",
                });
            });

        } catch (error) {
            try {
                setCheckoutState({
                    saved: loadCheckoutState(),
                    error: "",
                });
            } catch {
                setCheckoutState({
                    saved: null,
                    error:
                        "Unable to access saved checkout information.",
                });
            }

            const status = error.response?.status;

            if (error instanceof CheckoutLockBusyError) {
                setCheckoutError(
                    "Another tab is processing a checkout " +
                    "or cart update. Please wait and retry."
                );
            } else if (
                error instanceof CheckoutLockUnavailableError
            ) {
                setCheckoutError(
                    "Secure checkout coordination is unavailable. " +
                    "Please use a supported browser."
                );
            } else if (status === 409) {
                setCheckoutError(
                    "Checkout conflict detected. Do not create " +
                    "another order until this checkout is verified."
                );
            } else if (status === 503) {
                setCheckoutError(
                    "Checkout is temporarily busy. Retry using " +
                    "the saved checkout request."
                );
            } else if (status === 400) {
                setCheckoutError(
                    error.response?.data?.error ||
                    "Checkout validation failed."
                );
            } else {
                setCheckoutError(
                    "Checkout could not be confirmed. Your saved " +
                    "request will be reused when available."
                );
            }

        } finally {
            checkoutInProgress.current = false;
            setIsProcessing(false);
        }
    };



    if (checkoutState.error || pendingCheckout) {
        return (
            <main className="max-w-xl mx-auto px-4 py-12">
                <div className="bg-white border rounded-xl p-6 shadow-sm">

                    <h1 className="text-2xl font-bold mb-3">
                        {checkoutState.error
                            ? "Checkout Recovery Required"
                            : "Pending Checkout"}
                    </h1>

                    <p className="text-gray-600 mb-5">
                        {checkoutState.error ||
                            "Your previous checkout has not been confirmed. " +
                            "Retry the original request to recover your order."}
                    </p>

                    {pendingCheckout && (
                        <div className="bg-gray-50 rounded-lg p-4 space-y-3 mb-5">

                            <div>
                                <p className="text-sm text-gray-500">
                                    Checkout reference
                                </p>

                                <p className="font-mono text-sm break-all">
                                    {pendingCheckout.request.checkoutId}
                                </p>
                            </div>

                            <div className="flex justify-between">
                                <span>Payment method</span>

                                <strong>
                                    {pendingCheckout.request.paymentMethod}
                                </strong>
                            </div>

                            <div className="flex justify-between">
                                <span>Total items</span>

                                <strong>
                                    {Object.values(
                                        pendingCheckout.request.cartItems
                                    ).reduce(
                                        (total, quantity) => total + quantity,
                                        0
                                    )}
                                </strong>
                            </div>

                        </div>
                    )}

                    {checkoutError && (
                        <div
                            role="alert"
                            className="bg-red-50 border border-red-200 rounded-lg p-3 text-red-700 mb-4"
                        >
                            {checkoutError}
                        </div>
                    )}

                    {pendingCheckout && (
                        <button
                            onClick={handleCheckout}
                            disabled={isProcessing}
                            className="w-full bg-[#ff9900] rounded-lg p-3 font-semibold disabled:opacity-50"
                        >
                            {isProcessing
                                ? "Recovering checkout..."
                                : "Retry Saved Checkout"}
                        </button>
                    )}

                    <p className="text-sm text-gray-500 mt-4">
                        Do not clear browser storage or submit a new
                        checkout while this request remains unresolved.
                        No real payment is processed.
                    </p>

                </div>
            </main>
        );
    }


    if (completedOrder) {
        const receipt = completedCheckout.receipt;

        return (
            <main className="max-w-xl mx-auto px-4 py-12">
                <div className="bg-white border rounded-xl p-6 sm:p-8 text-center shadow-sm">

                    <div className="text-green-600 text-4xl mb-4">
                        ✓
                    </div>

                    <h1 className="text-2xl font-bold mb-3">
                        Demo Order Successful
                    </h1>

                    <p className="text-gray-600 mb-6">
                        Your demo order has been recorded successfully.
                        No real payment was processed.
                    </p>

                    <div className="bg-gray-50 rounded-lg p-4 text-left space-y-4 mb-6">

                        <div>
                            <p className="text-sm text-gray-500 mb-1">
                                Checkout reference
                            </p>

                            <p className="font-mono text-sm break-all">
                                {receipt.checkout_id}
                            </p>
                        </div>

                        <div className="flex justify-between gap-4">
                            <span>Order IDs</span>

                            <strong className="text-right break-all">
                                {receipt.order_ids.join(", ")}
                            </strong>
                        </div>

                        <div className="flex justify-between">
                            <span>Payment method</span>
                            <strong>{completedOrder.method}</strong>
                        </div>

                        <div className="flex justify-between">
                            <span>Total items</span>
                            <strong>{completedOrder.quantity}</strong>
                        </div>

                        <div className="flex justify-between">
                            <span>Total savings</span>

                            <strong className="text-green-700">
                                {formatCurrency(
                                    receipt.total_savings ?? 0
                                )}
                            </strong>
                        </div>

                        <div className="border-t pt-4 flex justify-between items-center">
                            <span className="font-semibold">
                                Order total
                            </span>

                            <strong className="text-xl">
                                {formatCurrency(completedOrder.amount)}
                            </strong>
                        </div>

                    </div>

                    {receipt.replayed && (
                        <div className="bg-blue-50 border border-blue-200 rounded-lg p-3 text-sm text-blue-700 mb-4">
                            Your existing order was recovered successfully.
                            No duplicate order was created by this retry.
                        </div>
                    )}

                    {reconciliationStatus === "cart_preserved" && (
                        <div
                            role="status"
                            className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-sm text-amber-800 mb-4"
                        >
                            Your cart changed after the original checkout.
                            We preserved its contents to avoid removing
                            newly added products. Please review your cart
                            before placing another order.
                        </div>
                    )}

                    {reconciliationError && (
                        <div
                            role="alert"
                            className="bg-red-50 border border-red-200 rounded-lg p-3 text-sm text-red-700 mb-4"
                        >
                            {reconciliationError}
                        </div>
                    )}

                    <button
                        onClick={handleContinueShopping}
                        className="w-full bg-[#ff9900] rounded-lg p-3 font-semibold hover:bg-orange-500"
                    >
                        {reconciliationStatus === "cart_preserved"
                            ? "Continue With Preserved Cart"
                            : "Continue Shopping"}
                    </button>

                </div>
            </main>
        );
    }


    if (totalItems === 0) {
        return (
            <main className="max-w-xl mx-auto px-4 py-12">
                <div className="bg-white border rounded-xl p-8 text-center">
                    <h1 className="text-2xl font-bold mb-3">
                        Your cart is empty
                    </h1>

                    <p className="text-gray-600 mb-6">
                        Add products to your cart before proceeding
                        to checkout.
                    </p>

                    <button
                        onClick={() => navigate("/")}
                        className="bg-[#ff9900] rounded-lg px-6 py-3 font-semibold"
                    >
                        Continue Shopping
                    </button>
                </div>
            </main>
        );
    }

    const priceMismatch =
        recommendation?.transaction_amount != null &&
        recommendation.transaction_amount !== totalPrice;

    return (
        <main className="max-w-7xl mx-auto px-4 sm:px-6 py-8 pb-28">

            <button
                onClick={() => navigate("/cart")}
                disabled={isProcessing}
                className="text-sm text-gray-600 hover:text-black mb-5 disabled:opacity-50"
            >
                ← Back to Cart
            </button>

            <h1 className="text-3xl font-bold mb-2">
                Checkout
            </h1>

            <p className="text-gray-600 mb-6">
                Review your order and select a payment method.
            </p>

            <div className="bg-amber-50 border border-amber-200 rounded-lg p-4 mb-6">
                <p className="font-semibold text-amber-900">
                    Demo checkout
                </p>

                <p className="text-sm text-amber-800 mt-1">
                    No real payment will be processed. Do not enter
                    card numbers, CVV, banking credentials or UPI IDs.
                </p>
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-6 items-start">

                <section className="lg:col-span-2 space-y-6">

                    <div
                        className="bg-white border rounded-xl p-5 shadow-sm"
                        aria-live="polite"
                    >
                        <h2 className="text-xl font-semibold mb-3">
                            Smart Payment Recommendation
                        </h2>

                        {recommendationLoading ? (
                            <p className="text-gray-500">
                                Analyzing historical payment data...
                            </p>
                        ) : recommendationError ? (
                            <div className="space-y-3">
                                <p className="text-amber-700 text-sm">
                                    {recommendationError}
                                </p>

                                <button
                                    onClick={() => setRetryCount((count) => count + 1)}
                                    disabled={isProcessing}
                                    className="text-sm border rounded-md px-4 py-2"
                                >
                                    Retry Recommendation
                                </button>
                            </div>
                        ) : recommendation ? (
                            <div className="space-y-4">

                                {recommendedMethod ? (
                                    <>
                                        <div className="bg-green-50 border border-green-200 rounded-lg p-4">
                                            <p className="text-sm text-green-700">
                                                Recommended payment method
                                            </p>

                                            <h3 className="text-2xl font-bold text-green-800 mt-1">
                                                {recommendedMethod}
                                            </h3>

                                            <p className="text-sm text-green-800 mt-2">
                                                {recommendation.reason}
                                            </p>
                                        </div>

                                        <div className="grid grid-cols-2 gap-3">
                                            <div className="bg-gray-50 rounded-lg p-3">
                                                <p className="text-xs text-gray-500">
                                                    Smoothed historical rate
                                                </p>

                                                <p className="text-xl font-bold mt-1">
                                                    {(
                                                        recommendation.smoothed_success_rate * 100
                                                    ).toFixed(2)}%
                                                </p>
                                            </div>

                                            <div className="bg-gray-50 rounded-lg p-3">
                                                <p className="text-xs text-gray-500">
                                                    Historical sample size
                                                </p>

                                                <p className="text-xl font-bold mt-1">
                                                    {recommendation.sample_size}
                                                </p>
                                            </div>
                                        </div>

                                        <p className="text-xs text-gray-500">
                                            {recommendation.data_limitation}
                                        </p>

                                        <button
                                            onClick={() => {
                                                setPaymentMethod(recommendedMethod);
                                                setCheckoutError("");
                                            }}
                                            disabled={isProcessing || orderUncertain}
                                            className="border border-green-600 text-green-700 rounded-lg px-4 py-2 text-sm font-medium disabled:opacity-50"
                                        >
                                            Use Recommended Method
                                        </button>
                                    </>
                                ) : (
                                    <p className="text-gray-600">
                                        {recommendation.reason}
                                    </p>
                                )}

                                <div className="bg-gray-50 rounded-lg p-3">
                                    <p className="font-medium text-sm">
                                        Payment Offers
                                    </p>

                                    <p className="text-sm text-gray-600 mt-1">
                                        {recommendation.active_offer_count === 0
                                            ? "No active payment offers are currently available."
                                            : `${recommendation.active_offer_count} active offers found. Eligibility and savings are not yet verified.`}
                                    </p>
                                </div>

                                {recommendation.alternatives?.length > 0 && (
                                    <details className="border rounded-lg p-3">
                                        <summary className="cursor-pointer font-medium text-sm">
                                            Compare payment methods
                                        </summary>

                                        <div className="space-y-3 mt-4">
                                            {recommendation.alternatives.map((item) => (
                                                <div key={item.payment_method}>
                                                    <div className="flex justify-between text-sm gap-2">
                                                        <span>{item.payment_method}</span>

                                                        <span className="font-medium">
                                                            {(item.smoothed_success_rate * 100).toFixed(2)}%
                                                        </span>
                                                    </div>

                                                    <div className="bg-gray-200 rounded-full h-2 mt-1 overflow-hidden">
                                                        <div
                                                            className="bg-green-600 h-full rounded-full"
                                                            style={{
                                                                width: `${item.smoothed_success_rate * 100}%`,
                                                            }}
                                                        />
                                                    </div>

                                                    <p className="text-xs text-gray-500 mt-1">
                                                        {item.successful_transactions} successful
                                                        {" out of "}
                                                        {item.total_transactions} historical transactions
                                                    </p>
                                                </div>
                                            ))}
                                        </div>
                                    </details>
                                )}
                            </div>
                        ) : (
                            <p className="text-gray-500">
                                Preparing payment recommendation...
                            </p>
                        )}
                    </div>

                    <fieldset
                        disabled={isProcessing || orderUncertain}
                        className="bg-white border rounded-xl p-5 shadow-sm"
                    >
                        <legend className="text-xl font-semibold px-1">
                            Select Payment Method
                        </legend>

                        <div className="space-y-3 mt-2">
                            {PAYMENT_METHODS.map((method) => (
                                <label
                                    key={method.value}
                                    className={`flex items-center gap-3 border rounded-lg p-4 cursor-pointer transition-colors ${paymentMethod === method.value
                                        ? "border-orange-500 bg-orange-50"
                                        : "border-gray-200 hover:bg-gray-50"
                                        }`}
                                >
                                    <input
                                        type="radio"
                                        name="paymentMethod"
                                        value={method.value}
                                        checked={paymentMethod === method.value}
                                        onChange={() => {
                                            setPaymentMethod(method.value);
                                            setCheckoutError("");
                                        }}
                                        className="accent-orange-500"
                                    />

                                    <div className="flex-1">
                                        <p className="font-semibold">
                                            {method.label}
                                        </p>

                                        <p className="text-xs text-gray-500">
                                            {method.description}
                                        </p>
                                    </div>

                                    {recommendedMethod === method.value && (
                                        <span className="text-xs text-green-700 font-medium">
                                            Recommended
                                        </span>
                                    )}
                                </label>
                            ))}
                        </div>
                    </fieldset>
                </section>

                <aside className="bg-white border rounded-xl p-5 shadow-sm">
                    <h2 className="text-xl font-semibold mb-4">
                        Order Summary
                    </h2>

                    <div className="space-y-4">
                        {PRODUCTS.filter(
                            (product) => cartItems[product.id] > 0
                        ).map((product) => (
                            <div
                                key={product.id}
                                className="flex justify-between gap-3 border-b pb-3"
                            >
                                <div>
                                    <p className="font-medium text-sm">
                                        {product.name}
                                    </p>

                                    <p className="text-xs text-gray-500 mt-1">
                                        Quantity: {cartItems[product.id]}
                                    </p>
                                </div>

                                <p className="font-semibold text-sm">
                                    {formatCurrency(
                                        product.price * cartItems[product.id]
                                    )}
                                </p>
                            </div>
                        ))}
                    </div>

                    <div className="space-y-3 mt-5">
                        <div className="flex justify-between text-sm">
                            <span>Total items</span>
                            <span>{totalItems}</span>
                        </div>

                        <div className="flex justify-between font-bold text-lg border-t pt-3">
                            <span>Total</span>
                            <span>{formatCurrency(totalPrice)}</span>
                        </div>

                        <p className="text-xs text-gray-500">
                            Selected method: {paymentMethod || "Not selected"}
                        </p>

                        {priceMismatch && (
                            <p role="alert" className="text-red-600 text-sm">
                                Product prices have changed. Please review
                                your cart before placing an order.
                            </p>
                        )}

                        {checkoutError && (
                            <p
                                role="alert"
                                className="bg-red-50 border border-red-200 rounded-lg p-3 text-sm text-red-700"
                            >
                                {checkoutError}
                            </p>
                        )}

                        <button
                            onClick={handleCheckout}
                            disabled={
                                !paymentMethod ||
                                isProcessing ||
                                orderUncertain ||
                                priceMismatch
                            }
                            className="w-full bg-[#ff9900] rounded-lg p-3 font-semibold hover:bg-orange-500 disabled:bg-gray-300 disabled:cursor-not-allowed"
                        >
                            {isProcessing
                                ? "Processing Demo Order..."
                                : "Place Demo Order"}
                        </button>

                        <p className="text-center text-xs text-gray-500">
                            No real payment will be charged.
                        </p>
                    </div>
                </aside>
            </div>
        </main>
    );
};

export default Payment;
