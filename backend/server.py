from flask import Flask, request, jsonify
from flask_cors import CORS
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder
from backend.config import get_db_connection, get_email_config
from backend.ChatBot.chat_routes import chat_bp
import pandas as pd
import numpy as np
import mysql.connector
import os   
import datetime
from email.message import EmailMessage
import ssl
import smtplib

x = datetime.datetime.now()

app = Flask(__name__)
cors = CORS(app)
app.register_blueprint(chat_bp)

__amt = None
__transactionsdf=None
__offersdf=None
__pmdf=None
__model1=None
__model2=None
__le=None

PRODUCTS = [
    {
        'id': 1,
        'name': 'Travel BagPack',
        'price': 59,
        'category': 'Luggage'
    },
    {
        'id': 2,
        'name': 'Apple AirPods',
        'price': 299,
        'category': 'Electronics'
    },
    {
        'id': 3,
        'name': 'iPhone 15 Pro Max',
        'price': 1499,
        'category': 'Electronics'
    },
    {
        'id': 4,
        'name': 'MacBook M1 Air',
        'price': 1099,
        'category': 'Electronics'
    },
    {
        'id': 5,
        'name': 'Microwave Oven',
        'price': 299,
        'category': 'Electronics'
    },
    {
        'id': 6,
        'name': 'Sony PlayStation 5',
        'price': 599,
        'category': 'Electronics'
    },
    {
        'id': 7,
        'name': 'Nike Shoes',
        'price': 199,
        'category': 'Fashion'
    },
    {
        'id': 8,
        'name': 'Watch',
        'price': 399,
        'category': 'Fashion'
    }
]


def load_model():

    df_col=['user_id', 'transaction_amount', 'payment_method',  'date','success/failure']
    offers_df_col=['payment_method', 'start_date', 'end_date',  'cashbacks', 'charges']

    mydb = get_db_connection()
    mycursor = None

    try:
        mycursor = mydb.cursor()

        mycursor.execute("SELECT * FROM transaction")
        transaction_rows = mycursor.fetchall()

        mycursor.execute("SELECT * FROM offers")
        offer_rows = mycursor.fetchall()

    finally:
        if mycursor is not None:
            mycursor.close()

        mydb.close()

    df = pd.DataFrame(transaction_rows, columns=df_col)
    offers_df = pd.DataFrame(offer_rows, columns=offers_df_col)


    payment_method_counts = df.groupby(['user_id',  'payment_method']).size().reset_index(name='count')


    most_frequent_payment_method = payment_method_counts.loc    [payment_method_counts.groupby('user_id')['count'].idxmax()]


    user_payment_map = most_frequent_payment_method.set_index   ('user_id')['payment_method'].to_dict()

    df['frequently_used_payment_method'] = df['user_id'].map    (user_payment_map)
    transaction_df=df

    transaction_df['date'] = pd.to_datetime(transaction_df['date'])

    global __transactionsdf
    __transactionsdf=transaction_df

    offers_df['start_date'] = pd.to_datetime(offers_df['start_date'])
    offers_df['end_date'] = pd.to_datetime(offers_df['end_date'])
    
    global __offersdf
    __offersdf=offers_df


    merged_df = transaction_df.merge(offers_df, on='payment_method')
    merged_df = merged_df[(merged_df['date'] >= merged_df   ['start_date']) & (merged_df['date'] <= merged_df['end_date'])]
    merged_df=merged_df.drop(columns=['start_date','end_date'])


    le = LabelEncoder()
    global __le
    __le=le
    merged_df['net_benefit'] = merged_df['cashbacks'] - merged_df   ['charges']
    merged_df['success/failure']=le.fit_transform(merged_df['success/failure'])
    merged_df['success_rate'] = merged_df.groupby(['payment_method'])   ['success/failure'].transform(lambda x: x.sum() / x.count())


    merged_df['payment_method_encoded'] = le.fit_transform(merged_df    ['payment_method'])
    merged_df['frequently_used_payment_method_encoded'] = le.   fit_transform(merged_df['frequently_used_payment_method'])


    pm_df=merged_df[['payment_method','payment_method_encoded', 'net_benefit','success_rate']]
    pm_df.drop_duplicates(inplace=True)
    
    global __pmdf
    __pmdf=pm_df


    features = ['transaction_amount', 'net_benefit', 'success_rate',    'frequently_used_payment_method_encoded']
    X = merged_df[features]
    y = merged_df['payment_method_encoded']


    X_train, X_test, y_train, y_test = train_test_split(X, y,   test_size=0.2, random_state=42)


    global __model1
    __model1 = RandomForestClassifier(n_estimators=100,     random_state=42)
    __model1.fit(X_train, y_train)


    features2 = ['transaction_amount', 'net_benefit', 'success_rate']
    X2 = merged_df[features2]
    y2 = merged_df['payment_method_encoded']

    X_train, X_test, y_train, y_test = train_test_split(X2, y2,  test_size=0.2, random_state=42)


    global __model2
    __model2 = RandomForestClassifier(n_estimators=100,   random_state=42)
    __model2.fit(X_train, y_train)

def get_frequently_used_payment_method(user_id, transaction_df):
    user_transactions = transaction_df[transaction_df['user_id'] == user_id]
    user_transactions=user_transactions.sort_values(by=list(user_transactions.columns), ascending=[False] * len(user_transactions.columns))
    if not user_transactions.empty:
        return user_transactions['frequently_used_payment_method'].mode()[0]
    else:
        return None

def prediction_fun(transaction):
    
    load_model()
    
    transaction_df=__transactionsdf
    offers_df=__offersdf
    model1=__model1
    model2=__model2
    pm_df=__pmdf
    
    user_id = transaction['user_id']
    frequently_used_payment_method = get_frequently_used_payment_method(user_id, transaction_df)
    
    transaction = pd.DataFrame([transaction])
    transaction['date'] = pd.to_datetime(transaction['date'])
    transaction['success/failure'] = np.where(transaction['success/failure'] == 'success', 1, 0)

    if frequently_used_payment_method!=None:
        transaction['frequently_used_payment_method'] = frequently_used_payment_method
    
    current_offers = offers_df[(offers_df['start_date'] <= transaction['date'].values[0]) & (offers_df['end_date'] >= transaction['date'].values[0])]

    le = __le
    
    if frequently_used_payment_method:
        transaction['frequently_used_payment_method_encoded'] = le.transform([transaction['frequently_used_payment_method'].values[0]])

    repeated_row = pd.concat([transaction] * len(current_offers), ignore_index=True)
    transaction = pd.concat([current_offers, repeated_row], axis=1)
    
    transaction['net_benefit'] = transaction['cashbacks'] - transaction['charges']
    
    transaction['success_rate'] = transaction.groupby(['payment_method'])['success/failure'].transform(lambda x: x.sum() / x.count())

    if frequently_used_payment_method==None:
        features = ['transaction_amount', 'net_benefit', 'success_rate']
    else:
        features= ['transaction_amount', 'net_benefit', 'success_rate', 'frequently_used_payment_method_encoded']
    feature_values = transaction[features].values

    if frequently_used_payment_method!=None:
        predicted_payment_method_encoded = model1.predict(feature_values)
    else:
        predicted_payment_method_encoded = model2.predict(feature_values)
 
    filtered_df = pm_df[pm_df['payment_method_encoded'].isin(predicted_payment_method_encoded)]

    sorted_filtered_df = filtered_df.set_index('payment_method_encoded').loc[predicted_payment_method_encoded].reset_index()
    pred_df=sorted_filtered_df
    
    payment_method_counts = pred_df['payment_method'].value_counts()
    
    max_frequency = payment_method_counts.max()
    
    most_frequent_methods = payment_method_counts[payment_method_counts == max_frequency].index.tolist()

    filtered_df = pred_df[pred_df['payment_method'].isin(most_frequent_methods)]

    highest_success_rate = filtered_df['success_rate'].max()
    highest_success_methods = filtered_df[filtered_df['success_rate'] == highest_success_rate]

    if highest_success_methods.shape[0] > 1:
        highest_net_benefit = highest_success_methods['net_benefit'].max()
        final_method = highest_success_methods[highest_success_methods['net_benefit'] == highest_net_benefit]['payment_method'].iloc[0]
    else:
        final_method = highest_success_methods['payment_method'].iloc[0]

    return final_method

def send_email_notifications(notifications):
    email_config = get_email_config()

    email_sender = email_config["sender"]
    email_receiver = email_config["receiver"]
    email_password = email_config["password"]

    subject = 'Budget Notification'
    body = "\n".join(notifications)

    em = EmailMessage()
    em['From'] = email_sender
    em['To'] = email_receiver
    em['Subject'] = subject
    em.set_content(body)

    context = ssl.create_default_context()

    with smtplib.SMTP_SSL('smtp.gmail.com', 465, context=context) as smtp:
        smtp.login(email_sender, email_password)
        smtp.send_message(em)
# Function to check budget limit
def check_budget_limit(user_id):
    mydb = get_db_connection()
    mycursor = None
    notifications = []

    try:
        mycursor = mydb.cursor()

        mycursor.execute(
            "SELECT amount, spend_amount FROM budget WHERE user_id = %s",
            (user_id,)
        )

        budget_info = mycursor.fetchone()

        if budget_info:
            amount, spend_amount = budget_info

            if amount > 0:
                spend_percent = (spend_amount / amount) * 100
                remaining_budget = amount - spend_amount

                if spend_percent >= 100:
                    notifications.append(
                        "100% of the budget limit has been used. No remaining budget."
                    )

                elif spend_percent > 90:
                    notifications.append(
                        f"90% of the budget limit has been used. "
                        f"Remaining budget: ${remaining_budget:.2f}"
                    )

                elif spend_percent > 50:
                    notifications.append(
                        f"50% of the budget limit has been used. "
                        f"Remaining budget: ${remaining_budget:.2f}"
                    )

    finally:
        if mycursor is not None:
            mycursor.close()

        mydb.close()

    if notifications:
        send_email_notifications(notifications)
# Route to accept the total amount in the cart
@app.route('/api/data', methods=["POST","GET"])
def get_data():
    if( request.method == 'POST'):
        data = request.get_json()
        price = request.json['totalPrice']
        global __amt
        __amt = price
        return jsonify({'message' : 'data recieved'})
    else:
        return jsonify({'message' : 'data not recieved'})

#Route to send Payment Method Recommendation
@app.route('/predict', methods=['POST','GET'])
def predict_payment_method():
    today = datetime.date.today()
    transaction = {
        'user_id': 4,
        'transaction_amount': __amt,
        'date': today.strftime("%Y-%m-%d"),
        'success/failure': 'success'
    }
    recommended_method = prediction_fun(transaction)
    return jsonify({'recommended_payment_method': recommended_method})

# Route to fetch budget limit
@app.route('/getBudgetLimit', methods=['POST'])
def get_budget_limit():
    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')

    if user_id is None:
        return jsonify({'error': 'user_id is required'}), 400

    mydb = None
    mycursor = None

    try:
        mydb = get_db_connection()
        mycursor = mydb.cursor()

        mycursor.execute(
            "SELECT amount, spend_amount FROM budget WHERE user_id = %s",
            (user_id,)
        )

        budget_info = mycursor.fetchone()

        if budget_info:
            return jsonify({
                'budget_limit': budget_info[0],
                'spend_amount': budget_info[1]
            })

        return jsonify({'error': 'Budget limit not found'}), 404

    except Exception:
        app.logger.exception("Error fetching budget limit")
        return jsonify({'error': 'Unable to fetch budget limit'}), 500

    finally:
        if mycursor is not None:
            mycursor.close()

        if mydb is not None:
            mydb.close()

#Route to set/update budget limit
@app.route('/budgetLimit', methods=['POST'])
def setBudgetLimit():
    data = request.get_json(silent=True) or {}

    user_id = data.get('user_id')
    amount = data.get('amount')
    valid_till = data.get('valid_till')

    if user_id is None or amount is None or not valid_till:
        return jsonify({
            'error': 'user_id, amount and valid_till are required'
        }), 400

    try:
        amount = float(amount)

        if amount <= 0:
            return jsonify({'error': 'Budget amount must be positive'}), 400

    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid budget amount'}), 400

    mydb = None
    mycursor = None

    try:
        mydb = get_db_connection()
        mycursor = mydb.cursor()

        mycursor.execute(
            "SELECT * FROM budget WHERE user_id = %s",
            (user_id,)
        )

        existing_budget = mycursor.fetchone()

        if existing_budget:
            mycursor.execute(
                """
                UPDATE budget
                SET amount = %s, valid_till = %s
                WHERE user_id = %s
                """,
                (amount, valid_till, user_id)
            )
        else:
            mycursor.execute(
                """
                INSERT INTO budget (user_id, amount, valid_till)
                VALUES (%s, %s, %s)
                """,
                (user_id, amount, valid_till)
            )

        mydb.commit()

        return jsonify({'message': 'success'})

    except Exception:
        if mydb is not None:
            mydb.rollback()

        app.logger.exception("Error setting budget limit")
        return jsonify({'error': 'Unable to update budget limit'}), 500

    finally:
        if mycursor is not None:
            mycursor.close()

        if mydb is not None:
            mydb.close()

@app.route('/resetBudget', methods=['POST'])
def reset_budget():
    data = request.get_json(silent=True) or {}
    user_id = data.get('user_id')

    if user_id is None:
        return jsonify({'error': 'user_id is required'}), 400

    mydb = None
    mycursor = None

    try:
        mydb = get_db_connection()
        mycursor = mydb.cursor()

        mycursor.execute(
            "DELETE FROM budget WHERE user_id = %s",
            (user_id,)
        )

        mydb.commit()

        return jsonify({'message': 'success'})

    except Exception:
        if mydb is not None:
            mydb.rollback()

        app.logger.exception("Error resetting budget")
        return jsonify({'error': 'Unable to reset budget'}), 500

    finally:
        if mycursor is not None:
            mycursor.close()

        if mydb is not None:
            mydb.close()


@app.route('/checkout', methods=['POST'])
def checkout():
    data = request.get_json(silent=True) or {}

    items = data.get('cartItems')
    payment_method = data.get('paymentMethod')

    allowed_payment_methods = {
        'UPI',
        'EMI',
        'Debit Card',
        'Credit Card',
        'Net Banking',
        'COD'
    }

    if not isinstance(items, dict):
        return jsonify({'error': 'Invalid cart data'}), 400

    if not isinstance(payment_method, str) or payment_method not in allowed_payment_methods:
        return jsonify({'error': 'Invalid payment method'}), 400

    valid_product_ids = {str(product['id']) for product in PRODUCTS}

    if not set(items.keys()).issubset(valid_product_ids):
        return jsonify({'error': 'Cart contains unknown products'}), 400

    validated_items = []
    total_amount = 0

    for product in PRODUCTS:
        product_id = str(product['id'])
        quantity = items.get(product_id, 0)

        if isinstance(quantity, bool) or not isinstance(quantity, int):
            return jsonify({'error': 'Invalid product quantity'}), 400

        if quantity < 0:
            return jsonify({'error': 'Product quantity cannot be negative'}), 400

        if quantity > 0:
            line_total = product['price'] * quantity
            total_amount += line_total

            validated_items.append({
                'product': product,
                'quantity': quantity,
                'amount': line_total
            })

    if not validated_items:
        return jsonify({'error': 'Cart is empty'}), 400

    mydb = None
    mycursor = None
    lock_acquired = False

    try:
        mydb = get_db_connection()
        mycursor = mydb.cursor()

        # Prevent concurrent requests from generating duplicate order IDs.
        mycursor.execute(
            "SELECT GET_LOCK('hackonamazon_order_id_lock', 10)"
        )

        lock_result = mycursor.fetchone()

        if not lock_result or lock_result[0] != 1:
            return jsonify({'error': 'Checkout is busy. Please try again.'}), 503

        lock_acquired = True

        mycursor.execute("SELECT MAX(`Order ID`) FROM orders")
        last_order_id = mycursor.fetchone()[0] or 0

        current_date = datetime.datetime.now()

        for item in validated_items:
            last_order_id += 1

            product = item['product']

            mycursor.execute(
                """
                INSERT INTO orders (
                    `Order ID`,
                    `Product Name`,
                    `Category`,
                    `Purchase Date`,
                    `Amount (USD)`,
                    `Quantity`,
                    `Payment Method`,
                    `Savings (USD)`,
                    `Bank Name`,
                    `Card Type`
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    last_order_id,
                    product['name'],
                    product['category'],
                    current_date,
                    item['amount'],
                    item['quantity'],
                    payment_method,
                    10,
                    None,
                    None
                )
            )

        formatted_date = current_date.strftime("%Y-%m-%d")

        mycursor.execute(
            """
            UPDATE budget
            SET spend_amount = spend_amount + %s
            WHERE user_id = 1 AND valid_till >= %s
            """,
            (total_amount, formatted_date)
        )

        # Commit all order and budget changes together.
        mydb.commit()

    except Exception:
        if mydb is not None:
            mydb.rollback()

        app.logger.exception("Checkout failed")

        return jsonify({'error': 'Checkout failed. Please try again.'}), 500

    finally:
        if lock_acquired and mycursor is not None:
            try:
                mycursor.execute(
                    "SELECT RELEASE_LOCK('hackonamazon_order_id_lock')"
                )
                mycursor.fetchone()
            except Exception:
                app.logger.exception("Unable to release order ID lock")

        if mycursor is not None:
            mycursor.close()

        if mydb is not None:
            mydb.close()

    # Notifications happen after the transaction has committed.
    try:
        check_budget_limit(1)
    except Exception:
        app.logger.exception("Budget notification failed after checkout")

    return jsonify({
        'message': 'checkout successful',
        'total_amount': total_amount
    }), 200


if __name__ == '__main__':
	app.run(host = '0.0.0.0',debug=True)
