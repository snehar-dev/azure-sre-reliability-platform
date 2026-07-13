import os
import sys

import pytest

# Belt-and-braces alongside conftest.py: make sure the service root (parent of
# tests/) is importable as `app` no matter how/where pytest is invoked from.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as app_module  # noqa: E402  (import after sys.path fix-up is intentional)


SEED_INVENTORY = {
    "item-001": {"item_id": "item-001", "name": "Widget Alpha", "stock": 100, "price": 9.99},
    "item-002": {"item_id": "item-002", "name": "Widget Beta", "stock": 50, "price": 19.99},
    "item-003": {"item_id": "item-003", "name": "Widget Gamma", "stock": 25, "price": 49.99},
}


@pytest.fixture(autouse=True)
def reset_inventory():
    """Reset the module-level in-memory inventory before every test.

    app.py stores inventory as a plain dict at module scope, so without this
    reset, stock mutations from one test (reserve/restock) would leak into
    the next test and make results order-dependent.
    """
    app_module.inventory.clear()
    app_module.inventory.update({k: dict(v) for k, v in SEED_INVENTORY.items()})
    yield


@pytest.fixture
def client():
    app_module.app.config["TESTING"] = True
    with app_module.app.test_client() as test_client:
        yield test_client


class TestHealthAndReadiness:
    def test_health_returns_200_and_healthy_status(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["status"] == "healthy"
        assert body["service"] == "inventory-service"
        assert "timestamp" in body

    def test_ready_returns_200_with_item_count(self, client):
        resp = client.get("/ready")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["status"] == "ready"
        assert body["items_loaded"] == 3


class TestListInventory:
    def test_list_inventory_returns_all_seeded_items(self, client):
        resp = client.get("/inventory")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["total"] == 3
        ids = {item["item_id"] for item in body["inventory"]}
        assert ids == {"item-001", "item-002", "item-003"}


class TestGetItem:
    def test_get_existing_item_returns_200(self, client):
        resp = client.get("/inventory/item-001")
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["item_id"] == "item-001"
        assert body["stock"] == 100

    def test_get_missing_item_returns_404(self, client):
        resp = client.get("/inventory/does-not-exist")
        assert resp.status_code == 404
        assert "not found" in resp.get_json()["error"]


class TestReserveStock:
    def test_reserve_decrements_stock(self, client):
        resp = client.post("/inventory/item-001/reserve", json={"quantity": 10})
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["reserved"] == 10
        assert body["remaining_stock"] == 90
        assert app_module.inventory["item-001"]["stock"] == 90

    def test_reserve_defaults_to_quantity_one(self, client):
        resp = client.post("/inventory/item-001/reserve", json={})
        assert resp.status_code == 200
        assert resp.get_json()["reserved"] == 1
        assert app_module.inventory["item-001"]["stock"] == 99

    def test_reserve_missing_item_returns_404(self, client):
        resp = client.post("/inventory/does-not-exist/reserve", json={"quantity": 1})
        assert resp.status_code == 404

    def test_reserve_insufficient_stock_returns_409(self, client):
        resp = client.post("/inventory/item-003/reserve", json={"quantity": 999})
        assert resp.status_code == 409
        body = resp.get_json()
        assert body["error"] == "Insufficient stock"
        assert body["available"] == 25
        # A rejected reservation must not mutate stock.
        assert app_module.inventory["item-003"]["stock"] == 25

    def test_reserve_exact_remaining_stock_succeeds(self, client):
        resp = client.post("/inventory/item-003/reserve", json={"quantity": 25})
        assert resp.status_code == 200
        assert app_module.inventory["item-003"]["stock"] == 0


class TestRestock:
    def test_restock_increments_stock(self, client):
        resp = client.post("/inventory/item-002/restock", json={"quantity": 20})
        assert resp.status_code == 200
        body = resp.get_json()
        assert body["restocked"] == 20
        assert body["new_stock"] == 70
        assert app_module.inventory["item-002"]["stock"] == 70

    def test_restock_defaults_to_quantity_ten(self, client):
        resp = client.post("/inventory/item-002/restock", json={})
        assert resp.status_code == 200
        assert resp.get_json()["restocked"] == 10
        assert app_module.inventory["item-002"]["stock"] == 60

    def test_restock_missing_item_returns_404(self, client):
        resp = client.post("/inventory/does-not-exist/restock", json={"quantity": 5})
        assert resp.status_code == 404

    def test_restock_after_depletion_simulates_self_healing(self, client):
        """Mirrors the scenario the self-healing Logic App's remediation is
        meant to represent: an item is fully depleted, then restored."""
        deplete = client.post("/inventory/item-003/reserve", json={"quantity": 25})
        assert deplete.status_code == 200
        assert app_module.inventory["item-003"]["stock"] == 0

        restore = client.post("/inventory/item-003/restock", json={"quantity": 25})
        assert restore.status_code == 200
        assert app_module.inventory["item-003"]["stock"] == 25
