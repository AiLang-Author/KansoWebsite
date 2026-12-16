# Kanso Depot REST API Specification (`v1`)

Base URL: `https://kansoos.com`

A lightweight, stateless JSON API for `.hpkg` package discovery, OS version compatibility checking, and direct binary downloads. Designed so the server can stay simple Python/FastAPI now and be rewritten in C later without changing client code.

---

## 1. OS Version & Compatibility Check

```http
GET /api/depot/v1/check?os_version=1.0.0&arch=x86_64
```

### Query Parameters
| Parameter | Default | Description |
|---|---|---|
| `os_version` | `1.0.0` | Installed KansoOS release (e.g. `1.0.0`, `1.5.0`) |
| `arch` | `x86_64` | Target CPU architecture |

### Response (`200 OK`)
```json
{
  "supported": true,
  "os_version": "1.0.0",
  "arch": "x86_64",
  "status": "active",
  "latest_os": "1.0.0",
  "abi_tag": "kanso-1",
  "package_count": 400,
  "catalog_etag": "\"a1b2c3d4e5f6...\"",
  "notes": "Initial KansoOS 1.0.0 x86_64 package channel."
}
```

- `status` is one of `"active"`, `"update_available"`, `"eol"`, or `"unsupported"`.
- Clients can compare `catalog_etag` locally before pulling `/api/depot/v1/packages`.

---

## 2. Package Catalog

```http
GET /api/depot/v1/packages?os_version=1.0.0&arch=x86_64&category=&q=
```

### Query Parameters
| Parameter | Default | Description |
|---|---|---|
| `os_version` | `1.0.0` | OS release channel |
| `arch` | `x86_64` | Target architecture |
| `category` | `""` | Optional category filter (exact match) |
| `q` | `""` | Optional case-insensitive search on `name` and `summary` |

### Caching
When `category` and `q` are omitted, sending `If-None-Match: <catalog_etag>` returns `304 Not Modified` with an empty body if the catalog has not changed.

### Response (`200 OK`)
```json
{
  "os_version": "1.0.0",
  "arch": "x86_64",
  "count": 1,
  "catalog_etag": "\"a1b2c3d4e5f6...\"",
  "packages": [
    {
      "name": "wget",
      "version": "1.24.5-1",
      "os_version": "1.0.0",
      "arch": "x86_64",
      "category": "Network",
      "summary": "GNU command-line file retriever",
      "description": "",
      "filename": "wget-1.24.5-1-x86_64.hpkg",
      "size_bytes": 542100,
      "sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "depends": ["glibc", "openssl"],
      "signature": "",
      "download_url": "/depot/files/1.0.0/x86_64/wget-1.24.5-1-x86_64.hpkg",
      "updated_at": "2026-12-15T19:45:00+00:00"
    }
  ]
}
```

---

## 3. Single Package Lookup

```http
GET /api/depot/v1/packages/{name}?os_version=1.0.0&arch=x86_64
```

- Returns `200 OK` with the single package JSON object above, or `404 Not Found` (`{"detail": "Package not found"}`).

---

## 4. Binary Package Download

```http
GET /depot/files/{os_version}/{arch}/{filename}
```

- Streams the raw `.hpkg` file with `application/octet-stream` and `Accept-Ranges: bytes`.
- Clients should always verify `sha256` after downloading.

---

## 5. Publishing Packages on the Server

1. Place `.hpkg` files (and optional `<file>.hpkg.json` sidecar metadata) in:
   `static/depot/<os_version>/<arch>/`
2. Sync to VPS: `bash deploy/push_to_vps.sh root@66.29.130.162`
3. Index into PostgreSQL:
   `ssh root@66.29.130.162 "sudo -u kansovcs bash -c 'cd /opt/kansovcs && set -a && source .env && set +a && PYTHONPATH=. .venv/bin/python deploy/depot_scan.py --os-version 1.0.0 --arch x86_64'"`
