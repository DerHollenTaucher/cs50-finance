import os

from cs50 import SQL
from flask import Flask, flash, redirect, render_template, request, session
from flask_session import Session
from werkzeug.security import check_password_hash, generate_password_hash

from helpers import apology, login_required, lookup, usd

# Configure application
app = Flask(__name__)

# Custom filter
app.jinja_env.filters["usd"] = usd

# Configure session to use filesystem (instead of signed cookies)
app.config["SESSION_PERMANENT"] = False
app.config["SESSION_TYPE"] = "filesystem"
Session(app)

# Configure CS50 Library to use SQLite database
db = SQL("sqlite:///finance.db")

db.execute("""
            CREATE TABLE IF NOT EXISTS transactions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                symbol TEXT NOT NULL,
                shares INTEGER NOT NULL,
                price REAL NOT NULL,
                timestamp DATETIME DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (user_id) REFERENCES users(id)
           )
""")

@app.route("/")
@login_required
def index():
    """Show portfolio of stocks"""
    holdings = db.execute("""
                          SELECT symbol, SUM(shares) AS total_shares
                          FROM transactions
                          WHERE user_id = ?
                          GROUP BY symbol
                          Having total_shares > 0
                          """, session["user_id"])
    total_value = 0
    for holding in holdings:
        quote = lookup(holding["symbol"])
        holding["name"] = quote["name"]
        holding["price"] = quote["price"]
        holding["value"] = holding["price"] * holding["total_shares"]
        total_value += holding["value"]

    cash = db.execute("SELECT cash FROM users WHERE id = ?", session["user_id"])[0]["cash"]
    grand_total = total_value + cash

    return render_template("index.html", holdings=holdings, cash=cash, grand_total=grand_total)


@app.route("/quote", methods=["GET", "POST"])
@login_required
def quote():
    """Get stock quote."""
    if request.method == "POST":
        symbol = request.form.get("symbol")
        quote = lookup(symbol)
        if not quote:
            return apology("invalid symbol", 400)
        if not quote:
            return apology("invalid stock symbol", 400)
        return render_template("quoted.html", quote=quote)
    else:
        return render_template("quote.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    session.clear()
    if request.method == "POST":
        username = request.form.get("username")
        if not username:
            return apology("must provide username", 400)
        password = request.form.get("password")
        if not password:
            return apology("must provide password", 400)
        confirmation = request.form.get("confirmation")
        if not confirmation:
            return apology("must provide confirmation", 400)
        if password != confirmation:
            return apology("passwords do not match", 400)

        try:
            hash = generate_password_hash(password)
            db.execute("INSERT INTO users (username, hash) VALUES (?, ?)", username, hash)
        except:
            return apology("username already taken", 400)

        rows = db.execute("SELECT * FROM users WHERE username = ?", username)
        session["user_id"] = rows[0]["id"]

        return redirect("/")

    else:
        return render_template("register.html")


@app.after_request
def after_request(response):
    """Ensure responses aren't cached"""
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Expires"] = 0
    response.headers["Pragma"] = "no-cache"
    return response
@app.route("/buy", methods=["GET", "POST"])
@login_required
def buy():
    """Buy shares of stock"""
    if request.method == "POST":
        symbol = request.form.get("symbol")
        shares = request.form.get("shares")

        if not symbol:
            return apology("must provide stock symbol", 400)
        if not shares or not shares.isdigit() or int(shares) <= 0:
            return apology("must provide positive integer for shares", 400)
        shares = int(shares)
        quote = lookup(symbol)
        if not quote:
            return apology("invalid stock symbol", 400)
        price = quote["price"]
        total_cost = price * shares
        user_cash = db.execute("SELECT cash FROM users WHERE id = ?", session["user_id"])[0]["cash"]
        if total_cost > user_cash:
            return apology("insufficient funds", 400)
        db.execute("UPDATE users SET cash = cash - ? WHERE id = ?", total_cost, session["user_id"])
        db.execute("INSERT INTO transactions (user_id, symbol, shares, price) VALUES (?, ?, ?, ?)", session["user_id"], quote["symbol"], shares, price)
        return redirect("/")
    else:
        return render_template("buy.html")

@app.route("/history")
@login_required
def history():
    """Show history of transactions"""
    transactions = db.execute("""
    SELECT symbol, shares, price, timestamp
    FROM transactions
    WHERE user_id = ?
    ORDER BY timestamp DESC
    """, session["user_id"])
    return render_template("history.html", transactions=transactions)


@app.route("/login", methods=["GET", "POST"])
def login():
    """Log user in"""

    # Forget any user_id
    session.clear()

    # User reached route via POST (as by submitting a form via POST)
    if request.method == "POST":
        # Ensure username was submitted
        if not request.form.get("username"):
            return apology("must provide username", 403)

        # Ensure password was submitted
        elif not request.form.get("password"):
            return apology("must provide password", 403)

        # Query database for username
        rows = db.execute(
            "SELECT * FROM users WHERE username = ?", request.form.get("username")
        )

        # Ensure username exists and password is correct
        if len(rows) != 1 or not check_password_hash(
            rows[0]["hash"], request.form.get("password")
        ):
            return apology("invalid username and/or password", 403)

        # Remember which user has logged in
        session["user_id"] = rows[0]["id"]

        # Redirect user to home page
        return redirect("/")

    # User reached route via GET (as by clicking a link or via redirect)
    else:
        return render_template("login.html")


@app.route("/logout")
def logout():
    """Log user out"""

    # Forget any user_id
    session.clear()

    # Redirect user to login form
    return redirect("/")
@app.route("/sell",methods=["GET","POST"])
@login_required
def sell():
     """Sell shares of stock"""
     # Get user's holdings for the dropdown
     holdings = db.execute("""
         SELECT symbol, SUM(shares) AS total_shares
         FROM transactions
         WHERE user_id = ?
         GROUP BY symbol
         HAVING total_shares > 0
     """, session["user_id"])
     if request.method == "POST":
         symbol = request.form.get("symbol")
         shares = request.form.get("shares")

         # Validate inputs
         if not symbol:
             return apology("must select a stock", 400)
         if not shares or not shares.isdigit() or int(shares) <= 0:
             return apology("must provide positive integer for shares", 400)
         shares = int(shares)
         # Check if user owns enough shares
         user_shares = db.execute("""
             SELECT SUM(shares) AS total_shares
             FROM transactions
             WHERE user_id = ? AND symbol = ?
             GROUP BY symbol
         """, session["user_id"], symbol)[0]["total_shares"]
         if shares > user_shares:
             return apology("not enough shares", 400)
         # Look up current price and calculate proceeds
         quote = lookup(symbol)
         price = quote["price"]
         proceeds = price * shares
         # Update user's cash and record transaction (negative shares = sell)
         db.execute("UPDATE users SET cash = cash + ? WHERE id = ?", proceeds, session["user_id"])
         db.execute("INSERT INTO transactions (user_id, symbol, shares, price) VALUES (?, ?, ?, ?)",
                    session["user_id"], symbol, -shares, price)

         return redirect("/")
     else:  # GET request: show sell form with dropdown
            return render_template("sell.html", holdings=holdings)
