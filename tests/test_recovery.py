from scripts.recover import recover
from tests.conftest import customer


def test_interrupted_execution_is_never_replayed(client):
    d = customer(client)
    user = {"sub": "demo-operator", "tenant": "demo-workspace"}
    store = client.app.state.store
    store.change(d["id"], user, d["version"], {"ready"}, lambda draft, db: draft.update(status="executing"))
    assert recover(store.path) == 1
    assert recover(store.path) == 0
    recovered = store.get(d["id"], user)
    assert recovered["status"] == "uncertain"
    response = client.post(f"/api/drafts/{d['id']}/confirm", json={"version": recovered["version"]})
    assert response.status_code == 409
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM records").fetchone()[0] == 0
