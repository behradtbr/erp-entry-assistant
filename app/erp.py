import httpx


class ERPRejected(Exception):
    pass


class ERPUncertain(Exception):
    pass


async def write_entry(settings, client, token, draft, form):
    headers = {"Authorization": "Bearer " + token, "Idempotency-Key": draft["id"], "Accept": "application/json"}
    if settings.transport == "rest":
        url = settings.erp_url.rstrip("/") + form["path"]
        payload = draft["fields"]
    else:
        url = settings.erp_url.rstrip("/") + "/graphql"
        payload = {"query": form["mutation"], "variables": {"input": draft["fields"]}}
    try:
        response = await client.post(url, headers=headers, json=payload, timeout=settings.erp_timeout)
    except httpx.HTTPError as e:
        # Even a timeout may occur after an ERP commit. No automatic write retries.
        raise ERPUncertain("ERP outcome is unknown; reconcile using the entry idempotency key.") from e
    if response.status_code in {400, 401, 403, 404, 422}:
        raise ERPRejected("ERP rejected the entry. Check permissions and field rules.")
    if response.status_code >= 300:
        raise ERPUncertain("ERP did not acknowledge a successful write. Reconciliation is required.")
    try:
        result = response.json()
        if settings.transport == "graphql":
            if result.get("errors"):
                raise ERPUncertain("ERP reported GraphQL errors; reconcile before resubmitting.")
            result = result["data"][form["result_key"]]
        record_id = result["id"]
        if isinstance(record_id, bool) or not isinstance(record_id, (str, int)) or not str(record_id):
            raise ValueError("Invalid reference")
    except (KeyError, ValueError, TypeError) as e:
        raise ERPUncertain("ERP response did not include a record reference; reconcile before resubmitting.") from e
    return str(record_id)
