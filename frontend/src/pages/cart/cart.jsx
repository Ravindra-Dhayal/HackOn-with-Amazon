
import { useContext } from "react";
import { useNavigate } from "react-router-dom";
import { PRODUCTS } from "../../products";

import {
  ShopContext,
  MAX_PRODUCT_QUANTITY,
} from "../../context/show-context";

import "./cart.css";

export const Cart = () => {
  const {
    cartItems,
    addToCart,
    removeFromCart,
    totalPrice,
    totalItems,
  } = useContext(ShopContext);

  const navigate = useNavigate();

  const handleCheckout = () => {
    if (totalItems === 0) return;

    navigate("/pay");
  };

  return (
    <div className="cart">
      <div className="cart-title">
        <h1>Shopping Cart ({totalItems} items)</h1>
      </div>

      <div className="cart-main">
        <div className="cartItems">
          {totalItems === 0 ? (
            <div className="bg-white rounded-md p-6 text-center">
              <h2 className="text-xl font-semibold">
                Your cart is empty
              </h2>

              <p className="my-3 text-gray-600">
                Add products to your cart to continue shopping.
              </p>

              <button
                type="button"
                onClick={() => navigate("/")}
                className="bg-[#ff9900] rounded-md px-4 py-2"
              >
                Continue Shopping
              </button>
            </div>
          ) : (
            PRODUCTS.filter(
              (product) => cartItems[product.id] > 0
            ).map((product) => (
              <div className="cart-item" key={product.id}>
                <div>
                  <img
                    src={product.imgSrc}
                    alt={product.name}
                    className="product-img-cart"
                  />
                </div>

                <span className="prod-name-cart">
                  {product.name}
                </span>

                <div>
                  <div className="flex justify-between">
                    <button
                      type="button"
                      onClick={() => removeFromCart(product.id)}
                      aria-label={`Decrease ${product.name} quantity`}
                      className="bg-gray-300 w-5 rounded-sm cursor-pointer"
                    >
                      -
                    </button>

                    <input
                      className="quan"
                      value={cartItems[product.id]}
                      aria-label={`${product.name} quantity`}
                      readOnly
                    />

                    <button
                      type="button"
                      onClick={() => addToCart(product.id)}
                      disabled={
                        cartItems[product.id] >= MAX_PRODUCT_QUANTITY
                      }
                      aria-label={`Increase ${product.name} quantity`}
                      className="bg-gray-300 w-5 rounded-sm cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
                    >
                      +
                    </button>
                  </div>

                  {cartItems[product.id] >= MAX_PRODUCT_QUANTITY && (
                    <p className="text-xs text-gray-500 mt-2">
                      Maximum quantity reached
                    </p>
                  )}
                </div>

                <div className="flex justify-center">
                  <span>
                    $
                    {(
                      product.price * cartItems[product.id]
                    ).toFixed(2)}
                  </span>
                </div>
              </div>
            ))
          )}
        </div>

        <div className="cart-total space-y-10">
          <div className="flex gap-5">
            <h2>Subtotal:</h2>
            <span>${totalPrice.toFixed(2)}</span>
          </div>

          <button
            type="button"
            onClick={handleCheckout}
            disabled={totalItems === 0}
            className="w-full bg-[#ff9900] rounded-md min-h-9 text-lg disabled:opacity-50 disabled:cursor-not-allowed"
          >
            Proceed to Checkout
          </button>
        </div>
      </div>
    </div>
  );
};
