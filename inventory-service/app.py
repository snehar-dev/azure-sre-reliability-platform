import os
import logging
from datetime import datetime
from flask import Flask, jsonify, request
from opencensus.ext.azure.log_exporter import AzureLogHandler
from opencensus.ext.azure.trace_exporter import AzureExporter
from opencensus.ext.flask.flask_middleware import FlaskMiddleware
from opencensus.trace.samplers import ProbabilitySampler

app = Flask(__name__)

# ── Logging ───────────────────────────────────────────────────────────────────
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

# ── Seed inventory (demo data) ────────────────────────────────────────────────
inventory = {
    "item-001": {"item_id": "item-001", "name": "Widget Alpha", "stock": 100, "price": 9.99},
    "item-002": {"item_id": "item-002", "name": "Widget Beta",  "stock": 50,  "price": 19.99},
    "item-003": {"item_id": "item-003", "name": "Widget Gamma", "stock": 25,  "price": 49.99},
}


# ── Routes ────────────────────────────────────────────────────────────────────
@app.route("/health", methods=["GET"])
def health():
    """Liveness probe."""
    return jsonify({"status": "healthy", "service": "inventory-service", "timestamp": datetime.utcnow().isoformat()}), 200


@app.route("/ready", methods=["GET"])
def ready():
    """Readiness probe."""
    return jsonify({"status": "ready", "items_loaded": len(inventory)}), 200


@app.route("/inventory", methods=["GET"])
def list_inventory():
    logger.info("Listing inventory. total_items=%d", len(inventory))
    return jsonify({"inventory": list(inventory.values()), "total": len(inventory)}), 200


@app.route("/inventory/<item_id>", methods=["GET"])
def get_item(item_id):
    item = inventory.get(item_id)
    if not item:
        logger.warning("Item not found. item_id=%s", item_id)
        return jsonify({"error": f"Item {item_id} not found"}), 404
    return jsonify(item), 200


@app.route("/inventory/<item_id>/reserve", methods=["POST"])
def reserve_stock(item_id):
    """Decrement stock when an order is placed."""
    item = inventory.get(item_id)
    if not item:
        return jsonify({"error": "Item not found"}), 404

    data = request.get_json(silent=True) or {}
    quantity = int(data.get("quantity", 1))

    if item["stock"] < quantity:
        logger.warning("Insufficient stock. item_id=%s requested=%d available=%d", item_id, quantity, item["stock"])
        return jsonify({"error": "Insufficient stock", "available": item["stock"]}), 409

    item["stock"] -= quantity
    logger.info("Stock reserved. item_id=%s quantity=%d remaining=%d", item_id, quantity, item["stock"])
    return jsonify({"item_id": item_id, "reserved": quantity, "remaining_stock": item["stock"]}), 200


@app.route("/inventory/<item_id>/restock", methods=["POST"])
def restock(item_id):
    """Add stock — simulates a self-healing / restock event."""
    item = inventory.get(item_id)
    if not item:
        return jsonify({"error": "Item not found"}), 404

    data = request.get_json(silent=True) or {}
    quantity = int(data.get("quantity", 10))
    item["stock"] += quantity
    logger.info("Item restocked. item_id=%s added=%d new_total=%d", item_id, quantity, item["stock"])
    return jsonify({"item_id": item_id, "restocked": quantity, "new_stock": item["stock"]}), 200


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5001, debug=False)
