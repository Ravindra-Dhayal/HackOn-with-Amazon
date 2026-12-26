
import { useContext } from "react";
import { PRODUCTS } from "../../products";

import {
  ShopContext,
  MAX_PRODUCT_QUANTITY,
} from "../../context/show-context";

import "./shop.css";

export const Shop = () => {
  const { addToCart, cartItems } = useContext(ShopContext);

  return (
    <div className="product-list">
      {PRODUCTS.map((product) => {
        const quantity = cartItems[product.id] || 0;

        const maximumReached =
          quantity >= MAX_PRODUCT_QUANTITY;

        return (
          <div
            className="product-card"
            key={product.id}
          >
            <div className="product-image">
              <img
                src={product.imgSrc}
                alt={product.name}
                className="product-img"
                loading="lazy"
              />
            </div>

            <div className="product-desc">
              <h2>{product.name}</h2>

              <div className="product-price-div">
                <div className="product-price">
                  ${product.price.toFixed(2)}
                </div>

                <button
                  type="button"
                  className="add-to-cart-button disabled:opacity-50 disabled:cursor-not-allowed"
                  onClick={() => addToCart(product.id)}
                  disabled={maximumReached}
                >
                  {maximumReached
                    ? "Maximum quantity reached"
                    : `Add to Cart${quantity > 0
                        ? ` (${quantity})`
                        : ""}`}
                </button>
              </div>
            </div>
          </div>
        );
      })}
    </div>
  );
};
