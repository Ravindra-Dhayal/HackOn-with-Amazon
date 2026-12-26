from datetime import date
from backend.config import get_db_connection


PAYMENT_METHODS = (
    "UPI",
    "Credit Card",
    "Debit Card",
    "Net Banking",
    "EMI",
    "COD",
)


def load_payment_history():
    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                payment_method,
                COUNT(*) AS total_transactions,
                SUM(
                    CASE
                        WHEN LOWER(TRIM(`success/failure`)) = 'success'
                        THEN 1
                        ELSE 0
                    END
                ) AS successful_transactions
            FROM `transaction`
            WHERE LOWER(TRIM(`success/failure`))
                IN ('success', 'failure')
            GROUP BY payment_method
        """)

        return cursor.fetchall()

    finally:
        if cursor is not None:
            cursor.close()

        connection.close()


def rank_payment_methods(history):
    history_map = {
        row["payment_method"]: row
        for row in history
    }

    candidates = []

    for method in PAYMENT_METHODS:
        row = history_map.get(method)

        if row is None:
            continue

        total = int(row["total_transactions"])
        successful = int(row["successful_transactions"])

        if total <= 0 or not 0 <= successful <= total:
            continue

        raw_success_rate = successful / total

        smoothed_success_rate = (
            (successful + 1) / (total + 2)
        )

        candidates.append({
            "payment_method": method,
            "total_transactions": total,
            "successful_transactions": successful,
            "success_rate": round(raw_success_rate, 4),
            "smoothed_success_rate": round(
                smoothed_success_rate, 4
            ),
        })

    candidates.sort(
        key=lambda item: (
            -item["smoothed_success_rate"],
            -item["total_transactions"],
            item["payment_method"],
        )
    )

    return candidates


def recommend_from_history(history):
    candidates = rank_payment_methods(history)

    if not candidates:
        return {
            "recommended_payment_method": None,
            "strategy": "insufficient_data",
            "reason": (
                "No usable historical payment data is available."
            ),
            "alternatives": [],
        }

    best = candidates[0]

    return {
        "recommended_payment_method": best["payment_method"],
        "strategy": "historical_reliability",
        "reason": (
            f"{best['payment_method']} has the highest "
            "smoothed historical success rate among "
            "the observed payment methods."
        ),
        "historical_success_rate": best["success_rate"],
        "smoothed_success_rate": best["smoothed_success_rate"],
        "sample_size": best["total_transactions"],
        "data_limitation": (
            "Historical results are based on available "
            "demo transaction data and do not guarantee "
            "future payment success."
        ),
        "alternatives": candidates,
    }


def load_active_offers(as_of=None):
    if as_of is None:
        as_of = date.today()

    connection = get_db_connection()
    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                payment_method,
                start_date,
                end_date,
                cashbacks,
                charges
            FROM offers
            WHERE start_date <= %s
              AND end_date >= %s
            ORDER BY payment_method
        """, (as_of, as_of))

        return cursor.fetchall()

    finally:
        if cursor is not None:
            cursor.close()

        connection.close()


def summarize_active_offers(offers):
    active_offers = []

    for offer in offers:
        method = offer["payment_method"]

        if method not in PAYMENT_METHODS:
            continue

        cashback = offer["cashbacks"]
        charges = offer["charges"]

        if cashback < 0 or charges < 0:
            continue

        active_offers.append({
            "payment_method": method,
            "start_date": offer["start_date"].isoformat(),
            "end_date": offer["end_date"].isoformat(),
            "cashback_value": float(cashback),
            "charge_value": float(charges),
            "net_benefit_value": float(cashback - charges),
        })

    active_offers.sort(
        key=lambda offer: (
            -offer["net_benefit_value"],
            offer["payment_method"],
        )
    )

    return {
        "active_offer_count": len(active_offers),
        "active_offers": active_offers,
        "offer_status": (
            "available" if active_offers
            else "no_active_offers"
        ),
        "offer_message": (
            "Active offers were found. Eligibility and "
            "value units must be verified before "
            "estimating actual savings."
            if active_offers
            else "No active payment offers are currently available."
        ),
    }



def get_payment_recommendation():
    as_of = date.today()

    history = load_payment_history()
    offers = load_active_offers(as_of)

    result = recommend_from_history(history)
    offer_summary = summarize_active_offers(offers)

    result.update(offer_summary)

    result["as_of"] = as_of.isoformat()

    return result
