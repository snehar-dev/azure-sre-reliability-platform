import os
import sys
from unittest.mock import MagicMock, patch

import pytest

# Belt-and-braces alongside conftest.py: make sure the service root (parent of
# tests/) is importable as `app` no matter how/where pytest is invoked from.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module  # noqa: E402  (import after sys.path fix-up is intentional)


@pytest.fixture(autouse=True)
def reset_orders():
    """Reset the module-level in-memory order store before every test so
    tests don't leak state into one another."""
    app_module.orders.clear()
    yield


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


def _mock_response(status_code=200, json_data=None):
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.json.return_value = json_data or {}
    return mock_resp


class TestHealth:
    def test_health_returns_200_and_healthy_status(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["status"] == "healthy"
        assert body["service"] == "order-service"
        assert "timestamp" in body


class TestReadiness:
    @patch("app.requests.get")
    def test_ready_returns_200_when_inventory_service_healthy(self, mock_get, client):
        mock_get.return_value = _mock_response(status_code=200)
        resp = client.get("/ready")
        assert resp.status_code == 200
        assert resp.get_json()["status"] == "ready"

    @patch("app.requests.get")
    def test_ready_returns_503_when_inventory_service_unhealthy(self, mock_get, client):
        mock_get.return_value = _mock_response(status_code=500)
        resp = client.get("/ready")
        assert resp.status_code == 503
        body = resp.get_json()
        assert body["status"] == "not ready"
        assert body["reason"] == "inventory-service unhealthy"

    @patch("app.requests.get", side_effect=ConnectionError("connection refused"))
    def test_ready_returns_503_when_inventory_service_unreachable(self, mock_get, client):
        resp = client.get("/ready")
        assert resp.status_code == 503
        body = resp.get_json()
        assert body["status"] == "not ready"
        assert "connection refused" in body["reason"]


class TestCreateOrder:
    @patch("app.requests.get")
    def test_create_order_succeeds_when_stock_available(self, mock_get, client):
        mock_get.return_value = _mock_response(
            status_code=200, json_data={"item_id": "item-001", "stock": 100}
        )
        resp = client.post("/orders", json={"item_id": "item-001", "quantity": 2})
        assert resp.status_code == 201
        body = resp.get_json()
        assert body["item_id"] == "item-001"
        assert body["quantity"] == 2
        assert body["status"] == "confirmed"
        assert "order_id" in body

    def test_create_order_missing_item_id_returns_400(self, client):
        resp = client.post("/orders", json={"quantity": 1})
        assert resp.status_code == 400
        assert "item_id is required" in resp.get_json()["error"]

    @patch("app.requests.get")
    def test_create_order_item_not_found_returns_404(self, mock_get, client):
        mock_get.return_value = _mock_response(status_code=404)
        resp = client.post("/orders", json={"item_id": "does-not-exist", "quantity": 1})
        assert resp.status_code == 404

    @patch("app.requests.get")
    def test_create_order_insufficient_stock_returns_409(self, mock_get, client):
        mock_get.return_value = _mock_response(
            status_code=200, json_data={"item_id": "item-003", "stock": 1}
        )
        resp = client.post("/orders", json={"item_id": "item-003", "quantity": 5})
        assert resp.status_code == 409
        assert "Insufficient stock" in resp.get_json()["error"]

    @patch("app.requests.get")
    def test_create_order_inventory_service_unavailable_returns_503(self, mock_get, client):
        mock_get.side_effect = app_module.requests.RequestException("timeout")
        resp = client.post("/orders", json={"item_id": "item-001", "quantity": 1})
        assert resp.status_code == 503
        assert "Inventory service unavailable" in resp.get_json()["error"]

    @patch("app.requests.get")
    def test_create_order_defaults_quantity_to_one(self, mock_get, client):
        mock_get.return_value = _mock_response(
            status_code=200, json_data={"item_id": "item-001", "stock": 100}
        )
        resp = client.post("/orders", json={"item_id": "item-001"})
        assert resp.status_code == 201
        assert resp.get_json()["quantity"] == 1


class TestGetAndCancelOrder:
    @patch("app.requests.get")
    def test_get_order_after_creation_returns_200(self, mock_get, client):
        mock_get.return_value = _mock_response(
            status_code=200, json_data={"item_id": "item-001", "stock": 100}
        )
        create_resp = client.post("/orders", json={"item_id": "item-001", "quantity": 1})
        order_id = create_resp.get_json()["order_id"]

        resp = client.get(f"/orders/{order_id}")
        assert resp.status_code == 200
        assert resp.get_json()["order_id"] == order_id

    def test_get_missing_order_returns_404(self, client):
        resp = client.get("/orders/does-not-exist")
        assert resp.status_code == 404

    @patch("app.requests.get")
    def test_cancel_order_removes_it(self, mock_get, client):
        mock_get.return_value = _mock_response(
            status_code=200, json_data={"item_id": "item-001", "stock": 100}
        )
        create_resp = client.post("/orders", json={"item_id": "item-001", "quantity": 1})
        order_id = create_resp.get_json()["order_id"]

        cancel_resp = client.delete(f"/orders/{order_id}")
        assert cancel_resp.status_code == 200
        assert order_id not in app_module.orders

        second_cancel = client.delete(f"/orders/{order_id}")
        assert second_cancel.status_code == 404

    def test_cancel_missing_order_returns_404(self, client):
        resp = client.delete("/orders/does-not-exist")
        assert resp.status_code == 404


class TestListOrders:
    @patch("app.requests.get")
    def test_list_orders_reflects_created_orders(self, mock_get, client):
        mock_get.return_value = _mock_response(
            status_code=200, json_data={"item_id": "item-001", "stock": 100}
        )
        client.post("/orders", json={"item_id": "item-001", "quantity": 1})
        client.post("/orders", json={"item_id": "item-002", "quantity": 3})

        resp = client.get("/orders")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["total"] == 2
        assert len(body["orders"]) == 2

    def test_list_orders_empty_when_none_created(self, client):
        resp = client.get("/orders")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["total"] == 0
        assert body["orders"] == []
