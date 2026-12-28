"""
storage.py
----------
Reads and writes files on the local disk, AWS S3 or Azure Blob Storage, chosen
with environment variables. Nothing in the pipeline calls it yet; it is here for
moving the data to a cloud bucket.

HEALTH_STORAGE_BACKEND picks the backend:
    local   (default)  -> files under ./data
    s3                 -> AWS S3      (needs boto3, HEALTH_S3_BUCKET)
    azure              -> Azure Blob  (needs azure-storage-blob,
                                        HEALTH_AZURE_CONTAINER + a connection
                                        string in AZURE_STORAGE_CONNECTION_STRING)

The cloud SDKs are imported only when their backend is selected.

Quick local test:
    python storage.py
"""

import os

LOCAL_ROOT = os.environ.get("HEALTH_LOCAL_ROOT", "data")


def _backend():
    return os.environ.get("HEALTH_STORAGE_BACKEND", "local").lower()


# ----------------------------------------------------------------------
# Local filesystem backend
# ----------------------------------------------------------------------
def _local_path(key):
    path = os.path.join(LOCAL_ROOT, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    return path


def _local_save(key, data: bytes):
    with open(_local_path(key), "wb") as f:
        f.write(data)
    return f"{LOCAL_ROOT}/{key}"


def _local_load(key) -> bytes:
    with open(os.path.join(LOCAL_ROOT, key), "rb") as f:
        return f.read()


# ----------------------------------------------------------------------
# AWS S3 backend (boto3 imported only when used)
# ----------------------------------------------------------------------
def _s3_client_and_bucket():
    try:
        import boto3
    except ImportError as e:
        raise RuntimeError(
            "The s3 backend needs boto3. Install it with: pip install boto3"
        ) from e
    bucket = os.environ.get("HEALTH_S3_BUCKET")
    if not bucket:
        raise RuntimeError("Set HEALTH_S3_BUCKET to the target S3 bucket name.")
    prefix = os.environ.get("HEALTH_S3_PREFIX", "health-dashboard")
    return boto3.client("s3"), bucket, prefix


def _s3_save(key, data: bytes):
    client, bucket, prefix = _s3_client_and_bucket()
    full = f"{prefix}/{key}"
    client.put_object(Bucket=bucket, Key=full, Body=data)
    return f"s3://{bucket}/{full}"


def _s3_load(key) -> bytes:
    client, bucket, prefix = _s3_client_and_bucket()
    obj = client.get_object(Bucket=bucket, Key=f"{prefix}/{key}")
    return obj["Body"].read()


# ----------------------------------------------------------------------
# Azure Blob backend (azure-storage-blob imported only when used)
# ----------------------------------------------------------------------
def _azure_container():
    try:
        from azure.storage.blob import BlobServiceClient
    except ImportError as e:
        raise RuntimeError(
            "The azure backend needs azure-storage-blob. Install it with: "
            "pip install azure-storage-blob"
        ) from e
    conn = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
    if not conn:
        raise RuntimeError("Set AZURE_STORAGE_CONNECTION_STRING for the azure backend.")
    container = os.environ.get("HEALTH_AZURE_CONTAINER", "health-dashboard")
    service = BlobServiceClient.from_connection_string(conn)
    client = service.get_container_client(container)
    try:
        client.create_container()
    except Exception:
        pass  # already exists
    return client


def _azure_save(key, data: bytes):
    client = _azure_container()
    client.upload_blob(name=key, data=data, overwrite=True)
    return f"azure://{client.container_name}/{key}"


def _azure_load(key) -> bytes:
    client = _azure_container()
    return client.download_blob(key).readall()


# ----------------------------------------------------------------------
# Public API
# ----------------------------------------------------------------------
_SAVERS = {"local": _local_save, "s3": _s3_save, "azure": _azure_save}
_LOADERS = {"local": _local_load, "s3": _s3_load, "azure": _azure_load}


def save_bytes(key, data: bytes):
    """Save bytes under `key` on the active backend. Returns a location string."""
    backend = _backend()
    if backend not in _SAVERS:
        raise ValueError(f"Unknown HEALTH_STORAGE_BACKEND: {backend}")
    return _SAVERS[backend](key, data)


def load_bytes(key) -> bytes:
    """Load bytes stored under `key` from the active backend."""
    backend = _backend()
    if backend not in _LOADERS:
        raise ValueError(f"Unknown HEALTH_STORAGE_BACKEND: {backend}")
    return _LOADERS[backend](key)


def save_text(key, text: str):
    return save_bytes(key, text.encode("utf-8"))


def load_text(key) -> str:
    return load_bytes(key).decode("utf-8")


def active_backend() -> str:
    return _backend()


if __name__ == "__main__":
    # Local round-trip test (no cloud account required)
    print(f"Active backend: {active_backend()}")
    loc = save_text("processed/_storage_test.txt", "hello from storage.py")
    print(f"Wrote: {loc}")
    print(f"Read back: {load_text('processed/_storage_test.txt')!r}")
    os.remove(os.path.join(LOCAL_ROOT, "processed/_storage_test.txt"))
    print("Local backend OK")
