-- Migration: 001_checkout_idempotency
-- Purpose: Persistent checkout idempotency
-- Existing order records are preserved.

CREATE TABLE IF NOT EXISTS checkout_requests (
    checkout_id VARCHAR(36)
        CHARACTER SET ascii COLLATE ascii_bin NOT NULL,

    request_hash CHAR(64)
        CHARACTER SET ascii COLLATE ascii_bin NOT NULL,

    user_id INT NOT NULL,

    payment_method VARCHAR(50) NOT NULL,

    total_amount DECIMAL(10, 2) NOT NULL,

    total_items INT NOT NULL,

    response_json JSON NOT NULL,

    created_at DATETIME NOT NULL
        DEFAULT CURRENT_TIMESTAMP,

    PRIMARY KEY (checkout_id),

    INDEX idx_checkout_user_created (
        user_id,
        created_at
    ),

    CONSTRAINT chk_checkout_amount
        CHECK (total_amount > 0),

    CONSTRAINT chk_checkout_items
        CHECK (total_items > 0)

) ENGINE=InnoDB;


ALTER TABLE orders
    ADD COLUMN checkout_id VARCHAR(36)
        CHARACTER SET ascii COLLATE ascii_bin NULL,

    ADD INDEX idx_orders_checkout_id (checkout_id),

    ADD CONSTRAINT fk_orders_checkout
        FOREIGN KEY (checkout_id)
        REFERENCES checkout_requests (checkout_id)
        ON DELETE RESTRICT
        ON UPDATE RESTRICT;