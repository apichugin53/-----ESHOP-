from __future__ import annotations

import hashlib
import json
import logging
import secrets
import sys
from datetime import date, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

BASE_DIR = Path(__file__).resolve().parent
VENDOR_DIR = BASE_DIR / ".deps"
if VENDOR_DIR.exists():
    sys.path.insert(0, str(VENDOR_DIR))

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from werkzeug.datastructures import FileStorage
from werkzeug.utils import secure_filename

from database import SETTINGS, ensure_database_initialized, role_connection, serialize_row, serialize_rows


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")

ensure_database_initialized()

app = Flask(__name__, template_folder=str(BASE_DIR / "templates"))
app.secret_key = SETTINGS.secret_key
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024
app.config["JSON_AS_ASCII"] = False


def ensure_guest_session() -> None:
    if "role" not in session:
        session["role"] = "guest"
        session["username"] = "Гость"
        session["user_id"] = None


def page_context() -> dict[str, Any]:
    ensure_guest_session()
    return {
        "username": session.get("username", "Гость"),
        "role": session.get("role", "guest"),
        "user_id": session.get("user_id") or 0,
        "is_logged_in": session.get("role") not in (None, "guest"),
    }


def login_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        ensure_guest_session()
        if session.get("role") == "guest" or not session.get("user_id"):
            return redirect(url_for("login_page"))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view: Callable[..., Any]) -> Callable[..., Any]:
    @wraps(view)
    def wrapped(*args: Any, **kwargs: Any) -> Any:
        ensure_guest_session()
        if session.get("role") != "admin":
            return redirect(url_for("index_page"))
        return view(*args, **kwargs)

    return wrapped


def json_ok(**payload: Any):
    return jsonify({"success": True, **payload})


def json_error(message: str, status: int = 400, **payload: Any):
    return jsonify({"success": False, "message": message, **payload}), status


def fetch_all(query: str, params: tuple[Any, ...] = (), role: str = "user") -> list[dict[str, Any]]:
    with role_connection(role) as connection:
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(query, params)
            return serialize_rows(cursor.fetchall())
        finally:
            cursor.close()


def fetch_one(query: str, params: tuple[Any, ...] = (), role: str = "user") -> dict[str, Any] | None:
    with role_connection(role) as connection:
        cursor = connection.cursor(dictionary=True)
        try:
            cursor.execute(query, params)
            return serialize_row(cursor.fetchone())
        finally:
            cursor.close()


def save_upload(file_storage: FileStorage | None, directory: Path, web_prefix: str, default_path: str) -> str:
    if not file_storage or not file_storage.filename:
        return default_path
    directory.mkdir(parents=True, exist_ok=True)
    filename = secure_filename(file_storage.filename)
    unique_name = f"{uuid4().hex}-{filename}"
    target = directory / unique_name
    file_storage.save(target)
    return f"{web_prefix}/{unique_name}"


def password_hash(password: str, salt: str) -> str:
    return hashlib.sha256(f"{password}{salt}".encode("utf-8")).hexdigest()


def get_post_data() -> dict[str, Any]:
    if request.is_json:
        return request.get_json(silent=True) or {}
    return request.form.to_dict()


def require_fields(data: dict[str, Any], *fields: str) -> str | None:
    for field in fields:
        if not str(data.get(field, "")).strip():
            return field
    return None


def insert_user(
    *,
    username: str,
    password: str,
    role_name: str,
    phone: str,
    email: str,
    avatar_url: str,
) -> int:
    salt = secrets.token_hex(16)
    user_hash = password_hash(password, salt)
    with role_connection("admin") as connection:
        cursor = connection.cursor()
        try:
            cursor.execute(
                """
                INSERT INTO Users (username, hash, salt, role, phone, email, avatar_url)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (username, user_hash, salt, role_name, phone, email, avatar_url),
            )
            connection.commit()
            return cursor.lastrowid
        finally:
            cursor.close()


def user_exists(username: str, email: str, phone: str, exclude_id: int | None = None) -> str | None:
    clauses = []
    params: list[Any] = []
    if username:
        clauses.append("username = %s")
        params.append(username)
    if email:
        clauses.append("email = %s")
        params.append(email)
    if phone:
        clauses.append("phone = %s")
        params.append(phone)
    if not clauses:
        return None

    query = f"SELECT id, username, email, phone FROM Users WHERE {' OR '.join(clauses)}"
    rows = fetch_all(query, tuple(params), role="admin")
    for row in rows:
        if exclude_id and row["id"] == exclude_id:
            continue
        if username and row["username"] == username:
            return "username"
        if email and row.get("email") == email:
            return "email"
        if phone and row.get("phone") == phone:
            return "phone"
    return None


@app.before_request
def _before_request() -> None:
    ensure_guest_session()


@app.route("/")
@app.route("/catalog")
def index_page() -> str:
    return render_template("index.html", **page_context())


@app.route("/login")
def login_page() -> str:
    if session.get("role") not in (None, "guest"):
        return redirect(url_for("index_page"))
    return render_template("login.html", **page_context())


@app.route("/register")
def register_page() -> str:
    return render_template("register.html", **page_context())


@app.route("/cart")
@login_required
def cart_page() -> str:
    return render_template("cart.html", **page_context())


@app.route("/profile")
@login_required
def profile_page() -> str:
    return render_template("profile.html", **page_context())


@app.route("/admin")
@admin_required
def admin_panel_page() -> str:
    return render_template("admin_panel.html", **page_context())


@app.route("/logout")
def logout_page() -> Any:
    session.clear()
    ensure_guest_session()
    return redirect(url_for("login_page"))


@app.route("/login_user.php", methods=["POST"])
def login_user() -> Any:
    data = get_post_data()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", "")).strip()

    if not username or not password:
        flash("Введите логин и пароль.", "error")
        return redirect(url_for("login_page"))

    user = fetch_one(
        "SELECT id, username, hash, salt, role, phone, email FROM Users WHERE username = %s",
        (username,),
        role="guest",
    )
    if not user:
        flash("Пользователь не найден.", "error")
        return redirect(url_for("login_page"))

    if password_hash(password, user["salt"]) != user["hash"]:
        flash("Неверный пароль.", "error")
        return redirect(url_for("login_page"))

    session["user_id"] = user["id"]
    session["username"] = user["username"]
    session["role"] = user["role"]
    session["phone"] = user.get("phone")
    session["email"] = user.get("email")

    if user["role"] == "admin":
        return redirect(url_for("admin_panel_page"))
    return redirect(url_for("index_page"))


@app.route("/register_user.php", methods=["POST"])
def register_user() -> Any:
    data = get_post_data()
    username = str(data.get("username", "")).strip()
    password = str(data.get("password", "")).strip()
    phone = str(data.get("phone", "")).strip()
    email = str(data.get("email", "")).strip()

    missing = require_fields(data, "username", "password", "phone", "email")
    if missing:
        flash("Заполните все обязательные поля.", "error")
        return redirect(url_for("register_page"))

    duplicate = user_exists(username, email, phone)
    if duplicate == "username":
        flash("Пользователь с таким логином уже существует.", "error")
        return redirect(url_for("register_page"))
    if duplicate == "email":
        flash("Этот email уже используется.", "error")
        return redirect(url_for("register_page"))
    if duplicate == "phone":
        flash("Этот телефон уже используется.", "error")
        return redirect(url_for("register_page"))

    insert_user(
        username=username,
        password=password,
        role_name="user",
        phone=phone,
        email=email,
        avatar_url="/images/users/default.png",
    )
    flash("Регистрация завершена. Теперь можно войти.", "success")
    return redirect(url_for("login_page"))


@app.route("/css/<path:filename>")
def css_assets(filename: str) -> Any:
    return send_from_directory(BASE_DIR / "css", filename)


@app.route("/scripts/<path:filename>")
def script_assets(filename: str) -> Any:
    return send_from_directory(BASE_DIR / "scripts", filename)


@app.route("/images/<path:filename>")
def image_assets(filename: str) -> Any:
    return send_from_directory(BASE_DIR / "images", filename)


@app.route("/views/admin_panel/<path:filename>")
@admin_required
def admin_views(filename: str) -> Any:
    return send_from_directory(BASE_DIR / "views" / "admin_panel", filename)


def admin_list_args() -> tuple[str, int, int]:
    search = request.args.get("q", "").strip().lower()
    page = max(request.args.get("page", type=int) or 1, 1)
    page_size = request.args.get("pageSize", type=int) or 25
    page_size = min(max(page_size, 10), 100)
    return search, page, page_size


def paginated_admin_response(
    data_query: str,
    count_query: str,
    params: tuple[Any, ...] = (),
    *,
    role: str = "admin",
) -> Any:
    search, page, page_size = admin_list_args()
    count_row = fetch_one(count_query, params, role=role) or {}
    total = int(count_row.get("total") or 0)
    total_pages = max((total + page_size - 1) // page_size, 1)
    page = min(page, total_pages) if total else 1
    offset = (page - 1) * page_size
    items = fetch_all(f"{data_query} LIMIT %s OFFSET %s", params + (page_size, offset), role=role)
    return json_ok(
        items=items,
        pagination={
            "page": page,
            "pageSize": page_size,
            "total": total,
            "totalPages": total_pages,
            "hasPrev": page > 1,
            "hasNext": page < total_pages,
        },
        search=search,
    )


def option_args() -> tuple[str, int | None, int]:
    search = request.args.get("q", "").strip().lower()
    selected_id = request.args.get("selectedId", type=int)
    limit = request.args.get("limit", type=int) or 20
    return search, selected_id, min(max(limit, 5), 2000)


def admin_not_found(label: str) -> Any:
    return json_error(f"{label} не найден.", 404)


@app.route("/admin-api/dashboard", methods=["GET"])
@admin_required
def admin_api_dashboard() -> Any:
    snapshot = fetch_one(
        """
        SELECT
            (SELECT COUNT(*) FROM Products) AS products_total,
            (SELECT COUNT(*) FROM Categories) AS categories_total,
            (SELECT COUNT(*) FROM Users WHERE role = 'user') AS customers_total,
            (SELECT COUNT(*) FROM Users WHERE role = 'admin') AS admins_total,
            (SELECT COUNT(*) FROM Orders) AS orders_total,
            (SELECT COALESCE(SUM(total_price), 0) FROM Orders) AS revenue_total,
            (SELECT COALESCE(AVG(total_price), 0) FROM Orders) AS average_order_value,
            (SELECT COUNT(*) FROM UserCart) AS cart_rows_total,
            (SELECT COALESCE(SUM(quantity), 0) FROM UserCart) AS cart_units_total,
            (SELECT COUNT(*) FROM Products WHERE quantity <= 5) AS low_stock_total,
            (SELECT COUNT(*) FROM Products WHERE quantity = 0) AS out_of_stock_total,
            (SELECT MAX(order_date) FROM Orders) AS latest_order_date
        """,
        role="admin",
    ) or {}

    latest_date_value = snapshot.get("latest_order_date")
    latest_date = date.fromisoformat(latest_date_value) if latest_date_value else date(2026, 3, 30)
    window_start = latest_date - timedelta(days=29)

    daily_rows = fetch_all(
        """
        SELECT
            order_date,
            COUNT(*) AS orders_count,
            COALESCE(SUM(total_price), 0) AS revenue
        FROM Orders
        WHERE order_date BETWEEN %s AND %s
        GROUP BY order_date
        ORDER BY order_date
        """,
        (window_start.isoformat(), latest_date.isoformat()),
        role="admin",
    )
    daily_map = {row["order_date"]: row for row in daily_rows}
    daily_labels: list[str] = []
    daily_orders: list[int] = []
    daily_revenue: list[float] = []
    current_date = window_start
    while current_date <= latest_date:
        key = current_date.isoformat()
        row = daily_map.get(key, {})
        daily_labels.append(current_date.strftime("%d.%m"))
        daily_orders.append(int(row.get("orders_count") or 0))
        daily_revenue.append(float(row.get("revenue") or 0))
        current_date += timedelta(days=1)

    status_rows = fetch_all(
        """
        SELECT
            status,
            COUNT(*) AS orders_count,
            COALESCE(SUM(total_price), 0) AS revenue
        FROM Orders
        GROUP BY status
        ORDER BY orders_count DESC, status
        """,
        role="admin",
    )

    top_categories = fetch_all(
        """
        SELECT
            COALESCE(c.name, 'Без категории') AS category_name,
            COUNT(DISTINCT o.id) AS orders_count,
            COALESCE(SUM(od.quantity), 0) AS units_sold,
            COALESCE(SUM(od.quantity * od.price_per_item), 0) AS revenue
        FROM OrderDetails od
        INNER JOIN Orders o ON o.id = od.order_id
        INNER JOIN Products p ON p.id = od.product_id
        LEFT JOIN Categories c ON c.id = p.category_id
        GROUP BY category_name
        ORDER BY revenue DESC, units_sold DESC
        LIMIT 6
        """,
        role="admin",
    )

    top_products = fetch_all(
        """
        SELECT
            p.id,
            p.name,
            COALESCE(c.name, 'Без категории') AS category_name,
            COALESCE(SUM(od.quantity), 0) AS units_sold,
            COALESCE(SUM(od.quantity * od.price_per_item), 0) AS revenue
        FROM OrderDetails od
        INNER JOIN Products p ON p.id = od.product_id
        LEFT JOIN Categories c ON c.id = p.category_id
        GROUP BY p.id, p.name, c.name
        ORDER BY units_sold DESC, revenue DESC
        LIMIT 8
        """,
        role="admin",
    )

    recent_orders = fetch_all(
        """
        SELECT
            o.id,
            o.order_date,
            o.status,
            o.total_price,
            u.id AS user_id,
            u.username,
            COUNT(od.id) AS items_count
        FROM Orders o
        INNER JOIN Users u ON u.id = o.user_id
        LEFT JOIN OrderDetails od ON od.order_id = o.id
        GROUP BY o.id, o.order_date, o.status, o.total_price, u.id, u.username
        ORDER BY o.order_date DESC, o.id DESC
        LIMIT 8
        """,
        role="admin",
    )

    low_stock_products = fetch_all(
        """
        SELECT
            p.id,
            p.name,
            p.quantity,
            p.price,
            p.image_url,
            COALESCE(c.name, 'Без категории') AS category_name
        FROM Products p
        LEFT JOIN Categories c ON c.id = p.category_id
        WHERE p.quantity <= 5
        ORDER BY p.quantity ASC, p.id ASC
        LIMIT 8
        """,
        role="admin",
    )

    return json_ok(
        snapshot=snapshot,
        dailyDynamics={
            "labels": daily_labels,
            "orders": daily_orders,
            "revenue": daily_revenue,
            "rangeLabel": f"{window_start.strftime('%d.%m.%Y')} - {latest_date.strftime('%d.%m.%Y')}",
        },
        statusBreakdown=status_rows,
        topCategories=top_categories,
        topProducts=top_products,
        recentOrders=recent_orders,
        lowStockProducts=low_stock_products,
    )


@app.route("/admin-api/<entity>", methods=["GET"])
@admin_required
def admin_api_list(entity: str) -> Any:
    search, _, _ = admin_list_args()
    like = f"%{search}%"

    if entity == "categories":
        where = ""
        params: tuple[Any, ...] = ()
        if search:
            where = "WHERE LOWER(CONCAT_WS(' ', c.id, c.name)) LIKE %s"
            params = (like,)
        data_query = f"""
            SELECT
                c.id,
                c.name,
                COUNT(p.id) AS products_count
            FROM Categories c
            LEFT JOIN Products p ON p.category_id = c.id
            {where}
            GROUP BY c.id, c.name
            ORDER BY c.id
        """
        count_query = f"""
            SELECT COUNT(*) AS total
            FROM (
                SELECT c.id
                FROM Categories c
                {where}
                GROUP BY c.id
            ) counted
        """
        return paginated_admin_response(data_query, count_query, params)

    if entity == "products":
        where = ""
        params = ()
        if search:
            where = """
                WHERE LOWER(
                    CONCAT_WS(
                        ' ',
                        p.id,
                        p.name,
                        COALESCE(p.description, ''),
                        COALESCE(c.name, ''),
                        COALESCE(p.manufacturer, ''),
                        COALESCE(p.brand, ''),
                        COALESCE(p.color, '')
                    )
                ) LIKE %s
            """
            params = (like,)
        data_query = f"""
            SELECT
                p.id,
                p.name,
                p.description,
                p.price,
                p.quantity,
                p.image_url,
                p.category_id,
                COALESCE(c.name, 'Без категории') AS category_name,
                CONCAT('#', COALESCE(c.id, 0), ' • ', COALESCE(c.name, 'Без категории')) AS category_label,
                p.manufacturer,
                p.brand,
                p.energy_consumption,
                p.color,
                p.warranty,
                (SELECT COUNT(*) FROM UserCart uc WHERE uc.product_id = p.id) AS in_carts_count,
                (SELECT COUNT(*) FROM OrderDetails od WHERE od.product_id = p.id) AS order_lines_count
            FROM Products p
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
            ORDER BY p.id
        """
        count_query = f"""
            SELECT COUNT(*) AS total
            FROM Products p
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
        """
        return paginated_admin_response(data_query, count_query, params)

    if entity == "users":
        where = ""
        params = ()
        if search:
            where = """
                WHERE LOWER(
                    CONCAT_WS(
                        ' ',
                        u.id,
                        u.username,
                        u.role,
                        COALESCE(u.phone, ''),
                        COALESCE(u.email, '')
                    )
                ) LIKE %s
            """
            params = (like,)
        data_query = f"""
            SELECT
                u.id,
                u.username,
                u.role,
                u.phone,
                u.email,
                u.avatar_url,
                (SELECT COUNT(*) FROM UserAddresses ua WHERE ua.user_id = u.id) AS address_count,
                (SELECT COUNT(*) FROM UserCart uc WHERE uc.user_id = u.id) AS cart_count,
                (SELECT COUNT(*) FROM Orders o WHERE o.user_id = u.id) AS order_count
            FROM Users u
            {where}
            ORDER BY u.id
        """
        count_query = f"SELECT COUNT(*) AS total FROM Users u {where}"
        return paginated_admin_response(data_query, count_query, params)

    if entity == "user-addresses":
        where = ""
        params = ()
        if search:
            where = """
                WHERE LOWER(
                    CONCAT_WS(
                        ' ',
                        ua.id,
                        ua.user_id,
                        ua.address,
                        u.username,
                        COALESCE(u.email, '')
                    )
                ) LIKE %s
            """
            params = (like,)
        data_query = f"""
            SELECT
                ua.id,
                ua.user_id,
                ua.address,
                u.username,
                u.role,
                u.email,
                u.avatar_url,
                CONCAT('#', u.id, ' • ', u.username, ' • ', u.role) AS user_label
            FROM UserAddresses ua
            INNER JOIN Users u ON u.id = ua.user_id
            {where}
            ORDER BY ua.id
        """
        count_query = f"""
            SELECT COUNT(*) AS total
            FROM UserAddresses ua
            INNER JOIN Users u ON u.id = ua.user_id
            {where}
        """
        return paginated_admin_response(data_query, count_query, params)

    if entity == "user-carts":
        where = ""
        params = ()
        if search:
            where = """
                WHERE LOWER(
                    CONCAT_WS(
                        ' ',
                        uc.id,
                        uc.user_id,
                        uc.product_id,
                        u.username,
                        COALESCE(u.email, ''),
                        p.name,
                        COALESCE(c.name, ''),
                        COALESCE(p.brand, '')
                    )
                ) LIKE %s
            """
            params = (like,)
        data_query = f"""
            SELECT
                uc.id,
                uc.user_id,
                uc.product_id,
                uc.quantity,
                u.username,
                u.email,
                u.role,
                u.avatar_url,
                CONCAT('#', u.id, ' • ', u.username) AS user_label,
                p.name AS product_name,
                p.price AS product_price,
                p.quantity AS product_stock,
                p.image_url AS product_image_url,
                p.brand AS product_brand,
                COALESCE(c.name, 'Без категории') AS category_name,
                CONCAT('#', p.id, ' • ', p.name) AS product_label
            FROM UserCart uc
            INNER JOIN Users u ON u.id = uc.user_id
            INNER JOIN Products p ON p.id = uc.product_id
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
            ORDER BY uc.id
        """
        count_query = f"""
            SELECT COUNT(*) AS total
            FROM UserCart uc
            INNER JOIN Users u ON u.id = uc.user_id
            INNER JOIN Products p ON p.id = uc.product_id
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
        """
        return paginated_admin_response(data_query, count_query, params)

    if entity == "orders":
        where = ""
        params = ()
        if search:
            where = """
                WHERE LOWER(
                    CONCAT_WS(
                        ' ',
                        o.id,
                        o.user_id,
                        o.order_date,
                        o.status,
                        COALESCE(o.delivery_address, ''),
                        u.username,
                        COALESCE(u.email, '')
                    )
                ) LIKE %s
            """
            params = (like,)
        data_query = f"""
            SELECT
                o.id,
                o.user_id,
                o.order_date,
                o.status,
                o.total_price,
                o.delivery_address,
                u.username,
                u.email,
                u.role,
                u.avatar_url,
                CONCAT('#', u.id, ' • ', u.username) AS user_label,
                COUNT(od.id) AS items_count,
                COALESCE(SUM(od.quantity), 0) AS units_count
            FROM Orders o
            INNER JOIN Users u ON u.id = o.user_id
            LEFT JOIN OrderDetails od ON od.order_id = o.id
            {where}
            GROUP BY
                o.id,
                o.user_id,
                o.order_date,
                o.status,
                o.total_price,
                o.delivery_address,
                u.username,
                u.email,
                u.role,
                u.avatar_url
            ORDER BY o.id DESC
        """
        count_query = f"""
            SELECT COUNT(*) AS total
            FROM (
                SELECT o.id
                FROM Orders o
                INNER JOIN Users u ON u.id = o.user_id
                {where}
                GROUP BY o.id
            ) counted
        """
        return paginated_admin_response(data_query, count_query, params)

    if entity == "order-details":
        where = ""
        params = ()
        if search:
            where = """
                WHERE LOWER(
                    CONCAT_WS(
                        ' ',
                        od.id,
                        od.order_id,
                        od.product_id,
                        o.status,
                        o.order_date,
                        u.username,
                        p.name,
                        COALESCE(c.name, '')
                    )
                ) LIKE %s
            """
            params = (like,)
        data_query = f"""
            SELECT
                od.id,
                od.order_id,
                od.product_id,
                od.quantity,
                od.price_per_item,
                o.order_date,
                o.status AS order_status,
                o.total_price AS order_total_price,
                o.user_id,
                u.username,
                u.email,
                CONCAT('#', o.id, ' • ', u.username, ' • ', o.status) AS order_label,
                p.name AS product_name,
                p.image_url AS product_image_url,
                p.brand AS product_brand,
                COALESCE(c.name, 'Без категории') AS category_name,
                CONCAT('#', p.id, ' • ', p.name) AS product_label
            FROM OrderDetails od
            INNER JOIN Orders o ON o.id = od.order_id
            INNER JOIN Users u ON u.id = o.user_id
            INNER JOIN Products p ON p.id = od.product_id
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
            ORDER BY od.id DESC
        """
        count_query = f"""
            SELECT COUNT(*) AS total
            FROM OrderDetails od
            INNER JOIN Orders o ON o.id = od.order_id
            INNER JOIN Users u ON u.id = o.user_id
            INNER JOIN Products p ON p.id = od.product_id
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
        """
        return paginated_admin_response(data_query, count_query, params)

    return json_error("Неизвестный раздел админ-панели.", 404)


@app.route("/admin-api/<entity>/<int:item_id>", methods=["GET"])
@admin_required
def admin_api_detail(entity: str, item_id: int) -> Any:
    if entity == "categories":
        item = fetch_one(
            """
            SELECT
                c.id,
                c.name,
                COUNT(p.id) AS products_count
            FROM Categories c
            LEFT JOIN Products p ON p.category_id = c.id
            WHERE c.id = %s
            GROUP BY c.id, c.name
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Категория")
        related = {
            "products": fetch_all(
                """
                SELECT
                    p.id,
                    p.name,
                    p.price,
                    p.quantity,
                    p.image_url,
                    p.brand
                FROM Products p
                WHERE p.category_id = %s
                ORDER BY p.id
                LIMIT 12
                """,
                (item_id,),
                role="admin",
            )
        }
        return json_ok(item=item, related=related)

    if entity == "products":
        item = fetch_one(
            """
            SELECT
                p.id,
                p.name,
                p.description,
                p.price,
                p.quantity,
                p.image_url,
                p.category_id,
                COALESCE(c.name, 'Без категории') AS category_name,
                CONCAT('#', COALESCE(c.id, 0), ' • ', COALESCE(c.name, 'Без категории')) AS category_label,
                p.manufacturer,
                p.brand,
                p.energy_consumption,
                p.color,
                p.warranty,
                (SELECT COUNT(*) FROM UserCart uc WHERE uc.product_id = p.id) AS in_carts_count,
                (SELECT COUNT(*) FROM OrderDetails od WHERE od.product_id = p.id) AS order_lines_count
            FROM Products p
            LEFT JOIN Categories c ON c.id = p.category_id
            WHERE p.id = %s
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Товар")
        related = {
            "cart_items": fetch_all(
                """
                SELECT
                    uc.id,
                    uc.quantity,
                    u.id AS user_id,
                    u.username,
                    u.avatar_url
                FROM UserCart uc
                INNER JOIN Users u ON u.id = uc.user_id
                WHERE uc.product_id = %s
                ORDER BY uc.id DESC
                LIMIT 10
                """,
                (item_id,),
                role="admin",
            ),
            "order_details": fetch_all(
                """
                SELECT
                    od.id,
                    od.order_id,
                    od.quantity,
                    od.price_per_item,
                    o.order_date,
                    o.status,
                    u.id AS user_id,
                    u.username
                FROM OrderDetails od
                INNER JOIN Orders o ON o.id = od.order_id
                INNER JOIN Users u ON u.id = o.user_id
                WHERE od.product_id = %s
                ORDER BY od.id DESC
                LIMIT 10
                """,
                (item_id,),
                role="admin",
            ),
        }
        return json_ok(item=item, related=related)

    if entity == "users":
        item = fetch_one(
            """
            SELECT
                u.id,
                u.username,
                u.role,
                u.phone,
                u.email,
                u.avatar_url,
                (SELECT COUNT(*) FROM UserAddresses ua WHERE ua.user_id = u.id) AS address_count,
                (SELECT COUNT(*) FROM UserCart uc WHERE uc.user_id = u.id) AS cart_count,
                (SELECT COUNT(*) FROM Orders o WHERE o.user_id = u.id) AS order_count
            FROM Users u
            WHERE u.id = %s
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Пользователь")
        related = {
            "addresses": fetch_all(
                """
                SELECT id, address
                FROM UserAddresses
                WHERE user_id = %s
                ORDER BY id DESC
                LIMIT 10
                """,
                (item_id,),
                role="admin",
            ),
            "cart_items": fetch_all(
                """
                SELECT
                    uc.id,
                    uc.quantity,
                    p.id AS product_id,
                    p.name AS product_name,
                    p.image_url AS product_image_url,
                    COALESCE(c.name, 'Без категории') AS category_name
                FROM UserCart uc
                INNER JOIN Products p ON p.id = uc.product_id
                LEFT JOIN Categories c ON c.id = p.category_id
                WHERE uc.user_id = %s
                ORDER BY uc.id DESC
                LIMIT 10
                """,
                (item_id,),
                role="admin",
            ),
            "orders": fetch_all(
                """
                SELECT
                    o.id,
                    o.order_date,
                    o.status,
                    o.total_price,
                    COUNT(od.id) AS items_count
                FROM Orders o
                LEFT JOIN OrderDetails od ON od.order_id = o.id
                WHERE o.user_id = %s
                GROUP BY o.id, o.order_date, o.status, o.total_price
                ORDER BY o.id DESC
                LIMIT 10
                """,
                (item_id,),
                role="admin",
            ),
        }
        return json_ok(item=item, related=related)

    if entity == "user-addresses":
        item = fetch_one(
            """
            SELECT
                ua.id,
                ua.user_id,
                ua.address,
                u.username,
                u.role,
                u.email,
                u.avatar_url,
                CONCAT('#', u.id, ' • ', u.username, ' • ', u.role) AS user_label
            FROM UserAddresses ua
            INNER JOIN Users u ON u.id = ua.user_id
            WHERE ua.id = %s
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Адрес")
        related = {
            "other_addresses": fetch_all(
                """
                SELECT id, address
                FROM UserAddresses
                WHERE user_id = %s AND id <> %s
                ORDER BY id DESC
                LIMIT 8
                """,
                (item["user_id"], item_id),
                role="admin",
            ),
            "orders": fetch_all(
                """
                SELECT id, order_date, status, total_price
                FROM Orders
                WHERE user_id = %s
                ORDER BY id DESC
                LIMIT 8
                """,
                (item["user_id"],),
                role="admin",
            ),
        }
        return json_ok(item=item, related=related)

    if entity == "user-carts":
        item = fetch_one(
            """
            SELECT
                uc.id,
                uc.user_id,
                uc.product_id,
                uc.quantity,
                u.username,
                u.email,
                u.role,
                u.avatar_url,
                CONCAT('#', u.id, ' • ', u.username) AS user_label,
                p.name AS product_name,
                p.price AS product_price,
                p.quantity AS product_stock,
                p.image_url AS product_image_url,
                p.brand AS product_brand,
                COALESCE(c.name, 'Без категории') AS category_name,
                CONCAT('#', p.id, ' • ', p.name) AS product_label
            FROM UserCart uc
            INNER JOIN Users u ON u.id = uc.user_id
            INNER JOIN Products p ON p.id = uc.product_id
            LEFT JOIN Categories c ON c.id = p.category_id
            WHERE uc.id = %s
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Позиция корзины")
        related = {
            "user_cart_items": fetch_all(
                """
                SELECT
                    uc.id,
                    uc.quantity,
                    p.id AS product_id,
                    p.name AS product_name,
                    p.image_url AS product_image_url
                FROM UserCart uc
                INNER JOIN Products p ON p.id = uc.product_id
                WHERE uc.user_id = %s AND uc.id <> %s
                ORDER BY uc.id DESC
                LIMIT 8
                """,
                (item["user_id"], item_id),
                role="admin",
            )
        }
        return json_ok(item=item, related=related)

    if entity == "orders":
        item = fetch_one(
            """
            SELECT
                o.id,
                o.user_id,
                o.order_date,
                o.status,
                o.total_price,
                o.delivery_address,
                u.username,
                u.email,
                u.role,
                u.avatar_url,
                CONCAT('#', u.id, ' • ', u.username) AS user_label,
                COUNT(od.id) AS items_count,
                COALESCE(SUM(od.quantity), 0) AS units_count
            FROM Orders o
            INNER JOIN Users u ON u.id = o.user_id
            LEFT JOIN OrderDetails od ON od.order_id = o.id
            WHERE o.id = %s
            GROUP BY
                o.id,
                o.user_id,
                o.order_date,
                o.status,
                o.total_price,
                o.delivery_address,
                u.username,
                u.email,
                u.role,
                u.avatar_url
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Заказ")
        related = {
            "items": fetch_all(
                """
                SELECT
                    od.id,
                    od.product_id,
                    od.quantity,
                    od.price_per_item,
                    p.name AS product_name,
                    p.image_url AS product_image_url,
                    COALESCE(c.name, 'Без категории') AS category_name
                FROM OrderDetails od
                INNER JOIN Products p ON p.id = od.product_id
                LEFT JOIN Categories c ON c.id = p.category_id
                WHERE od.order_id = %s
                ORDER BY od.id
                """,
                (item_id,),
                role="admin",
            ),
            "other_orders": fetch_all(
                """
                SELECT id, order_date, status, total_price
                FROM Orders
                WHERE user_id = %s AND id <> %s
                ORDER BY id DESC
                LIMIT 8
                """,
                (item["user_id"], item_id),
                role="admin",
            ),
        }
        return json_ok(item=item, related=related)

    if entity == "order-details":
        item = fetch_one(
            """
            SELECT
                od.id,
                od.order_id,
                od.product_id,
                od.quantity,
                od.price_per_item,
                o.order_date,
                o.status AS order_status,
                o.total_price AS order_total_price,
                o.user_id,
                u.username,
                u.email,
                u.avatar_url,
                CONCAT('#', o.id, ' • ', u.username, ' • ', o.status) AS order_label,
                p.name AS product_name,
                p.image_url AS product_image_url,
                p.brand AS product_brand,
                COALESCE(c.name, 'Без категории') AS category_name,
                CONCAT('#', p.id, ' • ', p.name) AS product_label
            FROM OrderDetails od
            INNER JOIN Orders o ON o.id = od.order_id
            INNER JOIN Users u ON u.id = o.user_id
            INNER JOIN Products p ON p.id = od.product_id
            LEFT JOIN Categories c ON c.id = p.category_id
            WHERE od.id = %s
            """,
            (item_id,),
            role="admin",
        )
        if not item:
            return admin_not_found("Деталь заказа")
        related = {
            "order_items": fetch_all(
                """
                SELECT
                    od.id,
                    od.product_id,
                    od.quantity,
                    od.price_per_item,
                    p.name AS product_name,
                    p.image_url AS product_image_url
                FROM OrderDetails od
                INNER JOIN Products p ON p.id = od.product_id
                WHERE od.order_id = %s AND od.id <> %s
                ORDER BY od.id
                LIMIT 10
                """,
                (item["order_id"], item_id),
                role="admin",
            )
        }
        return json_ok(item=item, related=related)

    return json_error("Неизвестный раздел админ-панели.", 404)


@app.route("/admin-api/options/<option_type>", methods=["GET"])
@admin_required
def admin_api_options(option_type: str) -> Any:
    search, selected_id, limit = option_args()
    filters: list[str] = []
    params: list[Any] = []
    search_like = f"%{search}%"

    if option_type == "users":
        if search:
            filters.append(
                """
                LOWER(
                    CONCAT_WS(' ', u.id, u.username, u.role, COALESCE(u.email, ''), COALESCE(u.phone, ''))
                ) LIKE %s
                """
            )
            params.append(search_like)
        if selected_id:
            filters.append("u.id = %s")
            params.append(selected_id)
        where = f"WHERE {' OR '.join(filters)}" if filters else ""
        items = fetch_all(
            f"""
            SELECT DISTINCT
                u.id,
                CONCAT('#', u.id, ' • ', u.username, ' • ', u.role) AS label,
                CONCAT(COALESCE(u.email, 'email не указан'), ' • ', COALESCE(u.phone, 'телефон не указан')) AS subtitle,
                u.avatar_url AS image_url
            FROM Users u
            {where}
            ORDER BY u.id
            LIMIT %s
            """,
            tuple(params + [limit]),
            role="admin",
        )
        return json_ok(items=items)

    if option_type == "products":
        if search:
            filters.append(
                """
                LOWER(
                    CONCAT_WS(
                        ' ',
                        p.id,
                        p.name,
                        COALESCE(c.name, ''),
                        COALESCE(p.brand, ''),
                        COALESCE(p.manufacturer, '')
                    )
                ) LIKE %s
                """
            )
            params.append(search_like)
        if selected_id:
            filters.append("p.id = %s")
            params.append(selected_id)
        where = f"WHERE {' OR '.join(filters)}" if filters else ""
        items = fetch_all(
            f"""
            SELECT DISTINCT
                p.id,
                CONCAT('#', p.id, ' • ', p.name) AS label,
                CONCAT(COALESCE(c.name, 'Без категории'), ' • ', p.price, ' ₽ • остаток ', p.quantity) AS subtitle,
                p.image_url AS image_url
            FROM Products p
            LEFT JOIN Categories c ON c.id = p.category_id
            {where}
            ORDER BY p.id
            LIMIT %s
            """,
            tuple(params + [limit]),
            role="admin",
        )
        return json_ok(items=items)

    if option_type == "categories":
        if search:
            filters.append("LOWER(CONCAT_WS(' ', c.id, c.name)) LIKE %s")
            params.append(search_like)
        if selected_id:
            filters.append("c.id = %s")
            params.append(selected_id)
        where = f"WHERE {' OR '.join(filters)}" if filters else ""
        items = fetch_all(
            f"""
            SELECT
                c.id,
                CONCAT('#', c.id, ' • ', c.name) AS label,
                CONCAT('Товаров: ', COUNT(p.id)) AS subtitle
            FROM Categories c
            LEFT JOIN Products p ON p.category_id = c.id
            {where}
            GROUP BY c.id, c.name
            ORDER BY c.id
            LIMIT %s
            """,
            tuple(params + [limit]),
            role="admin",
        )
        return json_ok(items=items)

    if option_type == "orders":
        if search:
            filters.append(
                """
                LOWER(
                    CONCAT_WS(' ', o.id, o.order_date, o.status, u.username, COALESCE(u.email, ''))
                ) LIKE %s
                """
            )
            params.append(search_like)
        if selected_id:
            filters.append("o.id = %s")
            params.append(selected_id)
        where = f"WHERE {' OR '.join(filters)}" if filters else ""
        items = fetch_all(
            f"""
            SELECT DISTINCT
                o.id,
                CONCAT('#', o.id, ' • ', u.username, ' • ', o.status) AS label,
                CONCAT(o.order_date, ' • ', o.total_price, ' ₽') AS subtitle
            FROM Orders o
            INNER JOIN Users u ON u.id = o.user_id
            {where}
            ORDER BY o.id DESC
            LIMIT %s
            """,
            tuple(params + [limit]),
            role="admin",
        )
        return json_ok(items=items)

    if option_type == "addresses":
        user_id = request.args.get("userId", type=int)
        if user_id:
            filters.append("ua.user_id = %s")
            params.append(user_id)
        if search:
            filters.append("LOWER(CONCAT_WS(' ', ua.id, ua.address, u.username, COALESCE(u.email, ''))) LIKE %s")
            params.append(search_like)
        if selected_id:
            filters.append("ua.id = %s")
            params.append(selected_id)
        where = f"WHERE {' AND '.join(filters)}" if filters else ""
        items = fetch_all(
            f"""
            SELECT
                ua.id,
                ua.address AS label,
                CONCAT('#', u.id, ' • ', u.username) AS subtitle
            FROM UserAddresses ua
            INNER JOIN Users u ON u.id = ua.user_id
            {where}
            ORDER BY ua.id DESC
            LIMIT %s
            """,
            tuple(params + [limit]),
            role="admin",
        )
        return json_ok(items=items)

    return json_error("Неизвестный справочник.", 404)


@app.route("/DAO/category_DAO.php", methods=["GET", "POST"])
def category_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllCategoriesJson":
        return jsonify(fetch_all("SELECT id, name FROM Categories ORDER BY id", role="guest"))

    if request.method == "GET" and action == "getCategoryById":
        category_id = request.args.get("id", type=int)
        row = fetch_one("SELECT id, name FROM Categories WHERE id = %s", (category_id,), role="guest")
        if not row:
            return jsonify({"error": "Категория не найдена"})
        return jsonify(row)

    if request.method == "POST" and action == "deleteMultipleCategories":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM Categories WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Категории удалены.")

    if request.method == "POST" and action == "addCategory":
        name = request.form.get("name", "").strip()
        if not name:
            return json_error("Название категории обязательно.")
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("INSERT INTO Categories (name) VALUES (%s)", (name,))
                connection.commit()
                new_id = cursor.lastrowid
            finally:
                cursor.close()
        return json_ok(message="Категория добавлена.", newId=new_id)

    if request.method == "POST" and action == "updateCategory":
        category_id = request.form.get("id", type=int)
        name = request.form.get("name", "").strip()
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("UPDATE Categories SET name = %s WHERE id = %s", (name, category_id))
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Категория обновлена.")

    return json_error("Неподдерживаемое действие.")


@app.route("/DAO/product_DAO.php", methods=["GET", "POST"])
def product_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllProductsJson":
        query = "SELECT * FROM Products WHERE 1=1"
        params: list[Any] = []

        category_id = request.args.get("categoryId", type=int)
        search_text = request.args.get("searchText", "").strip().lower()
        price_min = request.args.get("priceMin", type=float)
        price_max = request.args.get("priceMax", type=float)
        color = request.args.get("color", "").strip()
        manufacturer = request.args.get("manufacturer", "").strip()
        brand = request.args.get("brand", "").strip()
        energy = request.args.get("energyConsumption", "").strip()
        warranty = request.args.get("warranty", type=int)

        if category_id:
            query += " AND category_id = %s"
            params.append(category_id)
        if search_text:
            query += " AND LOWER(name) LIKE %s"
            params.append(f"%{search_text}%")
        if price_min is not None:
            query += " AND price >= %s"
            params.append(price_min)
        if price_max is not None:
            query += " AND price <= %s"
            params.append(price_max)
        if color:
            query += " AND color = %s"
            params.append(color)
        if manufacturer:
            query += " AND manufacturer = %s"
            params.append(manufacturer)
        if brand:
            query += " AND brand = %s"
            params.append(brand)
        if energy:
            query += " AND energy_consumption = %s"
            params.append(energy)
        if warranty is not None:
            query += " AND warranty = %s"
            params.append(warranty)

        query += " ORDER BY id"
        return jsonify(fetch_all(query, tuple(params), role="guest"))

    if request.method == "GET" and action == "getFilterOptions":
        with role_connection("guest") as connection:
            cursor = connection.cursor(dictionary=True)
            try:
                result: dict[str, list[Any]] = {}
                mapping = {
                    "colors": "color",
                    "manufacturers": "manufacturer",
                    "brands": "brand",
                    "energyConsumptions": "energy_consumption",
                    "warranties": "warranty",
                }
                for key, column in mapping.items():
                    cursor.execute(
                        f"SELECT DISTINCT {column} AS value FROM Products WHERE {column} IS NOT NULL AND {column} <> '' ORDER BY {column}"
                    )
                    result[key] = [serialize_row(row)["value"] for row in cursor.fetchall()]
            finally:
                cursor.close()
        return jsonify(result)

    if request.method == "GET" and action == "getPriceRange":
        row = fetch_one("SELECT MIN(price) AS minPrice, MAX(price) AS maxPrice FROM Products", role="guest")
        return jsonify(row or {"minPrice": 0, "maxPrice": 0})

    if request.method == "GET" and action == "getProductById":
        product_id = request.args.get("id", type=int)
        row = fetch_one("SELECT * FROM Products WHERE id = %s", (product_id,), role="guest")
        if not row:
            return jsonify({"error": "Товар не найден"})
        return jsonify(row)

    if request.method == "POST" and action == "deleteMultipleProducts":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM Products WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Товары удалены.")

    if request.method == "POST" and action in {"addProduct", "updateProduct"}:
        image_path = save_upload(
            request.files.get("image_file"),
            BASE_DIR / "images" / "products",
            "/images/products",
            "/images/products/default.png",
        )
        product_id = request.form.get("id", type=int)
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        price = request.form.get("price", type=float)
        quantity = request.form.get("quantity", type=int)
        category_id = request.form.get("category_id", type=int)
        manufacturer = request.form.get("manufacturer", "").strip()
        brand = request.form.get("brand", "").strip()
        energy_consumption = request.form.get("energy_consumption", "").strip()
        color = request.form.get("color", "").strip()
        warranty = request.form.get("warranty", type=int)

        if action == "updateProduct":
            current = fetch_one("SELECT image_url FROM Products WHERE id = %s", (product_id,), role="admin")
            uploaded_file = request.files.get("image_file")
            if current and (uploaded_file is None or not uploaded_file.filename):
                image_path = current["image_url"]

        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if action == "addProduct":
                    cursor.execute(
                        """
                        INSERT INTO Products
                        (name, description, price, quantity, image_url, category_id, manufacturer, brand, energy_consumption, color, warranty)
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            name,
                            description,
                            price,
                            quantity,
                            image_path,
                            category_id,
                            manufacturer,
                            brand,
                            energy_consumption,
                            color,
                            warranty,
                        ),
                    )
                    new_id = cursor.lastrowid
                else:
                    cursor.execute(
                        """
                        UPDATE Products
                        SET name = %s, description = %s, price = %s, quantity = %s, image_url = %s,
                            category_id = %s, manufacturer = %s, brand = %s,
                            energy_consumption = %s, color = %s, warranty = %s
                        WHERE id = %s
                        """,
                        (
                            name,
                            description,
                            price,
                            quantity,
                            image_path,
                            category_id,
                            manufacturer,
                            brand,
                            energy_consumption,
                            color,
                            warranty,
                            product_id,
                        ),
                    )
                    new_id = product_id
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Товар сохранен.", newId=new_id)

    return json_error("Неподдерживаемое действие.")


@app.route("/DAO/user_DAO.php", methods=["GET", "POST"])
def user_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllUsersJson":
        rows = fetch_all("SELECT id, username, role, phone, email, avatar_url FROM Users ORDER BY id", role="admin")
        return jsonify(rows)

    if request.method == "GET" and action == "getUserById":
        user_id = request.args.get("id", type=int)
        row = fetch_one(
            "SELECT id, username, role, phone, email, avatar_url FROM Users WHERE id = %s",
            (user_id,),
            role="admin",
        )
        if not row:
            return jsonify({"error": "Пользователь не найден"})
        return jsonify(row)

    if request.method == "GET" and action == "getUserIdByUsername":
        username = request.args.get("username", "").strip()
        row = fetch_one("SELECT id FROM Users WHERE username = %s", (username,), role="user")
        if not row:
            return jsonify({"error": "Пользователь не найден"})
        return jsonify(row)

    if request.method == "GET" and action == "getUserByUsername":
        username = request.args.get("username", "").strip()
        row = fetch_one(
            "SELECT id, username, role, phone, email, avatar_url FROM Users WHERE username = %s",
            (username,),
            role="user",
        )
        if not row:
            return jsonify({"error": "Пользователь не найден"})
        return jsonify(row)

    if request.method == "POST" and action == "deleteMultipleUsers":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM Users WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Пользователи удалены.")

    if request.method == "POST" and action == "addUser":
        username = request.form.get("username", "").strip()
        role_name = request.form.get("role", "user").strip() or "user"
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        password = request.form.get("password", "").strip() or "changeme123"
        duplicate = user_exists(username, email, phone)
        if duplicate:
            return json_error("Пользователь с такими данными уже существует.")
        avatar_url = save_upload(
            request.files.get("avatar_file"),
            BASE_DIR / "images" / "users",
            "/images/users",
            "/images/users/default.png",
        )
        new_id = insert_user(
            username=username,
            password=password,
            role_name=role_name,
            phone=phone,
            email=email,
            avatar_url=avatar_url,
        )
        message = "Пользователь добавлен."
        if "password" not in request.form or not request.form.get("password", "").strip():
            message += " Временный пароль: changeme123."
        return json_ok(message=message, newId=new_id)

    if request.method == "POST" and action in {"updateUser", "updateProfile"}:
        user_id = request.form.get("id", type=int)
        username = request.form.get("username", "").strip()
        phone = request.form.get("phone", "").strip()
        email = request.form.get("email", "").strip()
        role_name = request.form.get("role", session.get("role", "user")).strip() or "user"
        duplicate = user_exists(username, email, phone, exclude_id=user_id)
        if duplicate:
            return json_error("Пользователь с такими данными уже существует.")

        current = fetch_one("SELECT avatar_url FROM Users WHERE id = %s", (user_id,), role="admin")
        if not current:
            return json_error("Пользователь не найден.", 404)
        avatar_url = current["avatar_url"]
        if request.files.get("avatar_file") and request.files["avatar_file"].filename:
            avatar_url = save_upload(
                request.files.get("avatar_file"),
                BASE_DIR / "images" / "users",
                "/images/users",
                current["avatar_url"],
            )

        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if action == "updateProfile":
                    cursor.execute(
                        """
                        UPDATE Users
                        SET username = %s, phone = %s, email = %s, avatar_url = %s
                        WHERE id = %s
                        """,
                        (username, phone, email, avatar_url, user_id),
                    )
                else:
                    cursor.execute(
                        """
                        UPDATE Users
                        SET username = %s, role = %s, phone = %s, email = %s, avatar_url = %s
                        WHERE id = %s
                        """,
                        (username, role_name, phone, email, avatar_url, user_id),
                    )
                connection.commit()
            finally:
                cursor.close()

        if session.get("user_id") == user_id:
            session["username"] = username
            session["phone"] = phone
            session["email"] = email
            if action != "updateProfile":
                session["role"] = role_name

        return json_ok(message="Пользователь сохранен.")

    return json_error("Неподдерживаемое действие.")


@app.route("/DAO/user_address_DAO.php", methods=["GET", "POST"])
def user_address_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllUserAddressesJson":
        return jsonify(fetch_all("SELECT id, user_id, address FROM UserAddresses ORDER BY id", role="admin"))

    if request.method == "GET" and action == "getUserAddressesByUserIdJson":
        user_id = request.args.get("userId", type=int)
        return jsonify(
            fetch_all(
                "SELECT id, user_id, address FROM UserAddresses WHERE user_id = %s ORDER BY id",
                (user_id,),
                role="user",
            )
        )

    if request.method == "GET" and action == "getUserAddressById":
        address_id = request.args.get("id", type=int)
        row = fetch_one("SELECT id, user_id, address FROM UserAddresses WHERE id = %s", (address_id,), role="user")
        if not row:
            return jsonify({"error": "Адрес не найден"})
        return jsonify(row)

    if request.method == "POST" and action == "deleteMultipleUserAddresses":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM UserAddresses WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Адреса удалены.")

    if request.method == "POST" and action in {
        "addUserAddress",
        "addNewUserAddress",
        "updateUserAddress",
        "updateExistingUserAddress",
        "deleteUserAddress",
    }:
        if action == "deleteUserAddress":
            address_id = request.form.get("id", type=int)
            with role_connection("user") as connection:
                cursor = connection.cursor()
                try:
                    cursor.execute("DELETE FROM UserAddresses WHERE id = %s", (address_id,))
                    connection.commit()
                finally:
                    cursor.close()
            return json_ok(message="Адрес удален.")

        user_id = request.form.get("user_id", type=int)
        address = request.form.get("address", "").strip()
        if action in {"addUserAddress", "addNewUserAddress"}:
            with role_connection("user") as connection:
                cursor = connection.cursor()
                try:
                    cursor.execute(
                        "INSERT INTO UserAddresses (user_id, address) VALUES (%s, %s)",
                        (user_id, address),
                    )
                    connection.commit()
                    new_id = cursor.lastrowid
                finally:
                    cursor.close()
            return json_ok(message="Адрес добавлен.", newId=new_id)

        address_id = request.form.get("id", type=int)
        with role_connection("user") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "UPDATE UserAddresses SET user_id = %s, address = %s WHERE id = %s",
                    (user_id, address, address_id),
                )
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Адрес обновлен.")

    return json_error("Неподдерживаемое действие.")


@app.route("/DAO/user_cart_DAO.php", methods=["GET", "POST"])
def user_cart_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllUserCartsJson":
        return jsonify(fetch_all("SELECT id, user_id, product_id, quantity FROM UserCart ORDER BY id", role="admin"))

    if request.method == "GET" and action == "getUserCartByUserIdJson":
        user_id = request.args.get("userId", type=int)
        return jsonify(
            fetch_all(
                "SELECT id, user_id, product_id, quantity FROM UserCart WHERE user_id = %s ORDER BY id",
                (user_id,),
                role="user",
            )
        )

    if request.method == "GET" and action == "getUserCartById":
        cart_id = request.args.get("id", type=int)
        row = fetch_one("SELECT id, user_id, product_id, quantity FROM UserCart WHERE id = %s", (cart_id,), role="user")
        if not row:
            return jsonify({"error": "Запись корзины не найдена"})
        return jsonify(row)

    if request.method == "GET" and action == "clearCartByUserId":
        user_id = request.args.get("userId", type=int)
        with role_connection("user") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("DELETE FROM UserCart WHERE user_id = %s", (user_id,))
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Корзина очищена.")

    if request.method == "GET" and action == "updateUserCartQuantity":
        cart_id = request.args.get("id", type=int)
        quantity = request.args.get("quantity", type=int)
        with role_connection("user") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("UPDATE UserCart SET quantity = %s WHERE id = %s", (quantity, cart_id))
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Количество обновлено.")

    if request.method == "POST" and request.args.get("action") == "deleteUserCart":
        cart_id = request.args.get("id", type=int)
        with role_connection("user") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute("DELETE FROM UserCart WHERE id = %s", (cart_id,))
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Товар удален из корзины.")

    if request.method == "POST" and action == "deleteMultipleUserCarts":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM UserCart WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Записи корзины удалены.")

    if request.method == "POST" and action in {"addUserCart", "addUserCartFromCatalog"}:
        user_id = request.form.get("user_id", type=int)
        product_id = request.form.get("product_id", type=int)
        quantity = request.form.get("quantity", type=int) or 1

        with role_connection("user") as connection:
            cursor = connection.cursor(dictionary=True)
            try:
                cursor.execute(
                    "SELECT id, quantity FROM UserCart WHERE user_id = %s AND product_id = %s",
                    (user_id, product_id),
                )
                existing = cursor.fetchone()
                if existing:
                    cursor.execute(
                        "UPDATE UserCart SET quantity = %s WHERE id = %s",
                        (existing["quantity"] + quantity, existing["id"]),
                    )
                    new_id = existing["id"]
                else:
                    cursor.execute(
                        "INSERT INTO UserCart (user_id, product_id, quantity) VALUES (%s, %s, %s)",
                        (user_id, product_id, quantity),
                    )
                    new_id = cursor.lastrowid
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Товар добавлен в корзину.", newId=new_id)

    if request.method == "POST" and action == "updateUserCart":
        cart_id = request.form.get("id", type=int)
        user_id = request.form.get("user_id", type=int)
        product_id = request.form.get("product_id", type=int)
        quantity = request.form.get("quantity", type=int)
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                cursor.execute(
                    "UPDATE UserCart SET user_id = %s, product_id = %s, quantity = %s WHERE id = %s",
                    (user_id, product_id, quantity, cart_id),
                )
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Запись корзины обновлена.")

    return json_error("Неподдерживаемое действие.")


@app.route("/DAO/order_DAO.php", methods=["GET", "POST"])
def order_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllOrdersJson":
        offset = request.args.get("offset", type=int) or 0
        limit = request.args.get("limit", type=int) or 25
        return jsonify(
            fetch_all(
                "SELECT id, user_id, order_date, status, total_price, delivery_address FROM Orders ORDER BY id LIMIT %s OFFSET %s",
                (limit, offset),
                role="admin",
            )
        )

    if request.method == "GET" and action == "getAllOrdersByUserIdJson":
        user_id = request.args.get("userId", type=int)
        return jsonify(
            fetch_all(
                "SELECT id, user_id, order_date, status, total_price, delivery_address FROM Orders WHERE user_id = %s ORDER BY id DESC",
                (user_id,),
                role="user",
            )
        )

    if request.method == "GET" and action == "getOrderById":
        order_id = request.args.get("id", type=int)
        row = fetch_one(
            "SELECT id, user_id, order_date, status, total_price, delivery_address FROM Orders WHERE id = %s",
            (order_id,),
            role="user",
        )
        if not row:
            return jsonify({"error": "Заказ не найден"})
        return jsonify(row)

    if request.method == "POST" and action == "deleteMultipleOrders":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM Orders WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Заказы удалены.")

    if request.method == "POST" and action in {"addOrder", "addOrderFromCart", "updateOrder"}:
        order_id = request.form.get("id", type=int)
        user_id = request.form.get("user_id", type=int)
        order_date = request.form.get("order_date", "").strip()
        status = request.form.get("status", "").strip() or "В ожидании"
        total_price = request.form.get("total_price", type=float)
        delivery_address = request.form.get("delivery_address", "").strip()

        with role_connection("user" if action == "addOrderFromCart" else "admin") as connection:
            cursor = connection.cursor()
            try:
                if action in {"addOrder", "addOrderFromCart"}:
                    if action == "addOrderFromCart":
                        status = "В ожидании"
                    cursor.execute(
                        """
                        INSERT INTO Orders (user_id, order_date, status, total_price, delivery_address)
                        VALUES (%s, %s, %s, %s, %s)
                        """,
                        (user_id, order_date, status, total_price, delivery_address),
                    )
                    connection.commit()
                    new_id = cursor.lastrowid
                    return json_ok(message="Заказ создан.", newId=new_id)

                cursor.execute(
                    """
                    UPDATE Orders
                    SET user_id = %s, order_date = %s, status = %s, total_price = %s, delivery_address = %s
                    WHERE id = %s
                    """,
                    (user_id, order_date, status, total_price, delivery_address, order_id),
                )
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Заказ обновлен.")

    return json_error("Неподдерживаемое действие.")


@app.route("/DAO/order_details_DAO.php", methods=["GET", "POST"])
def order_details_dao() -> Any:
    action = request.args.get("action") if request.method == "GET" else request.form.get("action")

    if request.method == "GET" and action == "getAllOrderDetailsJson":
        offset = request.args.get("offset", type=int) or 0
        limit = request.args.get("limit", type=int) or 25
        return jsonify(
            fetch_all(
                "SELECT id, order_id, product_id, quantity, price_per_item FROM OrderDetails ORDER BY id LIMIT %s OFFSET %s",
                (limit, offset),
                role="admin",
            )
        )

    if request.method == "GET" and action == "getAllOrderDetailsByOrderIdJson":
        order_id = request.args.get("orderId", type=int)
        return jsonify(
            fetch_all(
                "SELECT id, order_id, product_id, quantity, price_per_item FROM OrderDetails WHERE order_id = %s ORDER BY id",
                (order_id,),
                role="user",
            )
        )

    if request.method == "GET" and action == "getOrderDetailById":
        detail_id = request.args.get("id", type=int)
        row = fetch_one(
            "SELECT id, order_id, product_id, quantity, price_per_item FROM OrderDetails WHERE id = %s",
            (detail_id,),
            role="admin",
        )
        if not row:
            return jsonify({"error": "Деталь заказа не найдена"})
        return jsonify(row)

    if request.method == "POST" and action == "deleteMultipleOrderDetails":
        ids = [item.strip() for item in request.form.get("ids", "").split(",") if item.strip()]
        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if ids:
                    cursor.executemany("DELETE FROM OrderDetails WHERE id = %s", [(item,) for item in ids])
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Детали заказа удалены.")

    if request.method == "POST" and action == "addOrderDetailsFromCart":
        order_id = request.form.get("order_id", type=int)
        items = json.loads(request.form.get("cart_items", "[]"))
        with role_connection("user") as connection:
            cursor = connection.cursor()
            try:
                for item in items:
                    cursor.execute(
                        """
                        INSERT INTO OrderDetails (order_id, product_id, quantity, price_per_item)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (order_id, item["product_id"], item["quantity"], item["price"]),
                    )
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Детали заказа добавлены.")

    if request.method == "POST" and action in {"addOrderDetail", "updateOrderDetail"}:
        detail_id = request.form.get("id", type=int)
        order_id = request.form.get("order_id", type=int)
        product_id = request.form.get("product_id", type=int)
        quantity = request.form.get("quantity", type=int)
        price_per_item = request.form.get("price_per_item", type=float)

        with role_connection("admin") as connection:
            cursor = connection.cursor()
            try:
                if action == "addOrderDetail":
                    cursor.execute(
                        """
                        INSERT INTO OrderDetails (order_id, product_id, quantity, price_per_item)
                        VALUES (%s, %s, %s, %s)
                        """,
                        (order_id, product_id, quantity, price_per_item),
                    )
                    connection.commit()
                    new_id = cursor.lastrowid
                    return json_ok(message="Деталь заказа добавлена.", newId=new_id)

                cursor.execute(
                    """
                    UPDATE OrderDetails
                    SET order_id = %s, product_id = %s, quantity = %s, price_per_item = %s
                    WHERE id = %s
                    """,
                    (order_id, product_id, quantity, price_per_item, detail_id),
                )
                connection.commit()
            finally:
                cursor.close()
        return json_ok(message="Деталь заказа обновлена.")

    return json_error("Неподдерживаемое действие.")


if __name__ == "__main__":
    app.run(host=SETTINGS.host_bind, port=SETTINGS.port_bind, debug=SETTINGS.debug)
