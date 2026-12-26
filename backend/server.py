from flask import Flask, request, jsonify
from flask_cors import CORS
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.preprocessing import LabelEncoder
from backend.config import get_db_connection, get_email_config
from backend.ChatBot.chat_routes import chat_bp
from backend.services.cart_service import validate_cart
from backend.services.payment_recommendation import (
    get_payment_recommendation,
    PAYMENT_METHODS,
)
from backend.services.checkout_service import (
    validate_checkout_id,
    execute_checkout,
    CheckoutConflictError,
    CheckoutBusyError,
)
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

@app.route("/predict", methods=["POST"])
def predict_payment_method():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid request body"
        }), 400

    try:
        cart = validate_cart(
            data.get("cartItems"),
            PRODUCTS
        )

    except ValueError as error:
        return jsonify({
            "error": str(error)
        }), 400

    try:
        result = get_payment_recommendation()

        result["transaction_amount"] = cart["total_amount"]
        result["total_quantity"] = cart["total_quantity"]
        result["currency"] = "USD"

        return jsonify(result), 200

    except Exception:
        app.logger.exception(
            "Payment recommendation failed"
        )

        return jsonify({
            "error": (
                "Unable to generate a payment recommendation. "
                "Please try again."
            )
        }), 500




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




@app.route("/checkout", methods=["POST"])
def checkout():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "error": "Invalid request body"
        }), 400

    payment_method = data.get("paymentMethod")

    if (
        not isinstance(payment_method, str)
        or payment_method not in PAYMENT_METHODS
    ):
        return jsonify({
            "error": "Invalid payment method"
        }), 400

    try:
        checkout_id = validate_checkout_id(
            data.get("checkoutId")
        )

        cart = validate_cart(
            data.get("cartItems"),
            PRODUCTS,
        )

    except ValueError as error:
        return jsonify({
            "error": str(error)
        }), 400

    # Current application uses a demo user.
    user_id = 1

    try:
        response, replayed = execute_checkout(
            checkout_id=checkout_id,
            user_id=user_id,
            payment_method=payment_method,
            validated_cart=cart,
        )

    except CheckoutConflictError as error:
        return jsonify({
            "error": str(error),
            "code": "CHECKOUT_CONFLICT",
        }), 409

    except CheckoutBusyError as error:
        return jsonify({
            "error": str(error),
            "code": "CHECKOUT_BUSY",
        }), 503

    except Exception:
        app.logger.exception("Checkout failed")

        return jsonify({
            "error": (
                "Checkout could not be confirmed. "
                "Retry using the same checkout ID."
            ),
            "code": "CHECKOUT_UNCONFIRMED",
        }), 500

    # Never send another notification for a replay.
    if not replayed:
        try:
            check_budget_limit(user_id)

        except Exception:
            app.logger.exception(
                "Budget notification failed after checkout"
            )

    return jsonify({
        **response,
        "replayed": replayed,
    }), 200



if __name__ == '__main__':
	app.run(host = '0.0.0.0',debug=True)
