import os
import uuid
import logging
import requests
from datetime import datetime
from flask import Flask, jsonify, request
from opencensus.ext.azure.log_exporter import AzureLogHandler
from opencensus.ext.azure.trace_exporter import AzureExporter
from opencensus.ext.flask.flask_middleware import FlaskMiddleware
from opencensus.trace.samplers import ProbabilitySampler

app = Flask(__name__)

# ── Logging ──────────────────────────────────────────────────────────────────
logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

APPINSIGHTS_KEY = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING", "")
if APPINSIGHTS_KEY:
    logger.addHandler(AzureLogHandler(connection_string=APPINSIGHTS_KEY))

# ── Distributed tracing ───────────────────────────────────────────────────────
if APPINSIGHTS_KEY:
    middleware = FlaskMiddleware(
        app,
        exporter=AzureExporter(connection_string=APPINSIGHTS_KEY),
        sampler=ProbabilitySampler(rate=1.0),
    )

INVENTORY_SERVICE_URL = os.getenv("INVENTORY_SERVICE_URL", "http://localhost:5001")

# ── In-memory store (demo only) ───────────────────────────────────────────────
orders = {}


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/health", methods=["GET"])
def health():
    """Liveness probe — Container Apps calls this."""
    return jsonify({"status": "healthy", "service": "order-service", "timestamp": datetime.utcnow().isoformat()}), 200


@app.route("/ready", methods=["GET"])
def ready():
    """Readiness probe — checks inventory-service reachability."""
    try:
        resp = requests.get(f"{INVENTORY_SERVICE_URL}/health", timeout=2)
        if resp.status_code == 200:
            return jsonify({"status": "ready"}), 200
        return jsonify({"status": "not ready", "reason": "inventory-service unhealthy"}), 503
    except Exception as e:
        logger.warning("Readiness check failed: %s", str(e))
        return jsonify({"status": "not ready", "reason": str(e)}), 503


@app.route("/orders", methods=["GET"])
def list_orders():
    logger.info("Listing all orders. count=%d", len(orders))
    return jsonify({"orders": list(orders.values()), "total": len(orders)}), 200


@app.route("/orders", methods=["POST"])
def create_order():
    data = request.get_json(silent=True) or {}
    item_id = data.get("item_id")
    quantity = data.get("quantity", 1)

    if not item_id:
        return jsonify({"error": "item_id is required"}), 400

    # Check inventory before placing order
    try:
        inv_resp = requests.get(f"{INVENTORY_SERVICE_URL}/inventory/{item_id}", timeout=3)
        if inv_resp.status_code == 404:
            return jsonify({"error": f"Item {item_id} not found in inventory"}), 404
        inv_data = inv_resp.json()
        if inv_data.get("stock", 0) < quantity:
            return jsonify({"error": "Insufficient stock"}), 409
    except requests.RequestException as e:
        logger.error("Failed to reach inventory-service: %s", str(e))
        return jsonify({"error": "Inventory service unavailable"}), 503

    order_id = str(uuid.uuid4())[:8]
    order = {
        "order_id": order_id,
        "item_id": item_id,
        "quantity": quantity,
        "status": "confirmed",
        "created_at": datetime.utcnow().isoformat(),
    }
    orders[order_id] = order
    logger.info("Order created. order_id=%s item_id=%s quantity=%d", order_id, item_id, quantity)
    return jsonify(order), 201


@app.route("/orders/<order_id>", methods=["GET"])
def get_order(order_id):
    order = orders.get(order_id)
    if not order:
        return jsonify({"error": "Order not found"}), 404
    return jsonify(order), 200


@app.route("/orders/<order_id>", methods=["DELETE"])
def cancel_order(order_id):
    order = orders.pop(order_id, None)
    if not order:
        return jsonify({"error": "Order not found"}), 404
    logger.info("Order cancelled. order_id=%s", order_id)
    return jsonify({"message": f"Order {order_id} cancelled"}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
