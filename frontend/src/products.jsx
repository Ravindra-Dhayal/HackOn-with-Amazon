
import { PRODUCT_CATALOG } from "./data/productCatalog.js";

import bagImage from "./assets/products/bag.png";
import earbudsImage from "./assets/products/earbuds.png";
import iphoneImage from "./assets/products/iphone.png";
import macbookImage from "./assets/products/macbook.png";
import microwaveImage from "./assets/products/microwave.png";
import playstationImage from "./assets/products/playstation.png";
import shoesImage from "./assets/products/shoes.png";
import watchImage from "./assets/products/watch.png";

const PRODUCT_IMAGES = {
  1: bagImage,
  2: earbudsImage,
  3: iphoneImage,
  4: macbookImage,
  5: microwaveImage,
  6: playstationImage,
  7: shoesImage,
  8: watchImage,
};

export const PRODUCTS = PRODUCT_CATALOG.map(
  (product) => ({
    ...product,
    imgSrc: PRODUCT_IMAGES[product.id],
  })
);
